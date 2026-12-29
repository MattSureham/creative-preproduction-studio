"""漫画分支与首辑隔离测试。所有写操作使用临时批次，不触及真实的审阅记录。"""

import sys
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "studio"))
from catalog import build
from comics import new_context
from dispatch import plan_request, read_json, reserve, write
from timing import comic_schedule, guard, phase, utc
from workflow import create, status


class NewComic(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(dir=ROOT)
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.ctx = new_context("BAY", "test", "STY", "SQ4")
        self.brief = self.root / "brief.md"
        self.brief.write_text("isolated test")
        self.ledger = create("sample", self.brief, self.root, context=self.ctx)
        self.folder = self.root / "batches" / "sample"

    def plan(self):
        project = read_json(self.folder / "project.json")
        project["scope"]["cast"].append("A1")
        write(self.folder / "project.json", project)
        (self.folder / "inputs" / "A1-01.txt").write_text("not sent")
        (self.folder / "inputs" / "A1-02.txt").write_text("not sent")
        plan_request(self.folder, "A1-01", [])

    def test_fresh_and_idempotent(self):
        data = build(self.folder)
        self.assertEqual(data["book"]["canonicalFacts"], [])
        self.assertEqual(data["images"], [])
        self.assertEqual(data["stories"], [])
        self.assertEqual(data["cast"], [])
        self.assertEqual(self.ledger, create("sample", self.brief, self.root, context=self.ctx))
        for key in ["universe", "branch", "style", "production"]:
            with self.assertRaises(ValueError):
                create("sample", self.brief, self.root, context={**self.ctx, key: "other"})

    def test_binding_checked_before_claim(self):
        self.plan()
        with self.assertRaises(ValueError):
            plan_request(self.folder, "A1-02", ["M01-01"])
        with self.assertRaises(ValueError):
            plan_request(self.folder, "A1-02", ["../001/sample"])
        source = read_json(self.folder / "book.json")
        for key in ("style", "production", "universe", "branch"):
            b = read_json(self.folder / "book.json")
            if key == "branch":
                b["universe"]["branch"] = "other"
            else:
                b[key]["id"] = "other"
            write(self.folder / "book.json", b)
            with self.assertRaises(ValueError):
                reserve("sample", "A1-01", root=self.root)
            write(self.folder / "book.json", source)
        self.assertEqual(status(self.folder)["calls"], 0)
        self.assertEqual(status(self.folder)["queue"], ["A1-01"])

    def test_profile_contents_are_frozen_on_first_plan(self):
        self.plan()
        path = self.folder / "book.json"
        b = read_json(path)
        run = read_json(self.folder / "run.json")
        self.assertEqual(run["profile_binding"]["prior_calls"], 0)
        for name, changed in (
            ("style", {"principles": ["扁平剪纸"]}),
            ("production", {"fps": 30}),
            ("production", {"width": 2048, "height": 2048}),
        ):
            write(path, {**b, name: {**b[name], **changed}})
            with self.assertRaisesRegex(ValueError, "视觉原则或制作规格"):
                reserve("sample", "A1-01", root=self.root)
            with self.assertRaisesRegex(ValueError, "视觉原则或制作规格"):
                build(self.folder)
            self.assertEqual(status(self.folder)["calls"], 0)
        b["production"]["rationale"] = "补一句构图说明"
        write(path, b)
        self.assertEqual(plan_request(self.folder, "A1-01", []), "已在清单")

    def test_no_promotions_in_book(self):
        b = read_json(self.folder / "book.json")
        for key in ("canonicalAssets", "canonicalFacts"):
            write(self.folder / "book.json", {**b, key: ["generated"]})
            with self.assertRaises(ValueError):
                build(self.folder)

    def test_schedule(self):
        run = self.ledger
        start = utc(run["clock"]["t0"])
        self.assertEqual(comic_schedule(start), run["clock"])
        for minute, name in (
            (1019, "PRODUCE"),
            (1020, "FREEZE"),
            (1050, "DRAIN"),
            (1065, "WRAP"),
            (1075, "EXIT"),
            (1080, "HARD_STOP"),
        ):
            self.assertEqual(phase(run["clock"], start + timedelta(minutes=minute)), name)
        with self.assertRaises(TimeoutError):
            guard(run, start + timedelta(hours=17), "expand")
        with self.assertRaises(TimeoutError):
            guard(run, start + timedelta(hours=18), "wrap")


class Productions(unittest.TestCase):
    """将真实交付数据作为只读测试输入，破坏性测试只在内存副本执行。"""

    @classmethod
    def setUpClass(cls):
        cls.folder = ROOT / "batches/002"
        cls.graph = build(cls.folder)
        cls.ledger = read_json(cls.folder / "run.json")
        cls.notes = read_json(cls.folder / "notes.json")

    def test_cannot_pass_missing_actors_square_or_reused_frames(self):
        import copy

        from comics import inspect_comic

        for problem in ("references", "size", "reuse", "binding"):
            with self.subTest(problem=problem), self.assertRaises(ValueError):
                data = copy.deepcopy(self.graph)
                picture = next(i for i in data["images"] if i["item"] == "E01-01")
                if problem == "references":
                    picture["refs"] = []
                if problem == "size":
                    picture["height"] -= 1
                if problem == "reuse":
                    data["stories"][0]["pages"][0]["panels"][2] = "E01-01"
                if problem == "binding":
                    picture["context"]["branch"] = "broken"
                inspect_comic(data, self.ledger, self.notes, False)

    def test_scale_labels_and_hero_choice(self):
        from copy import deepcopy

        from comics import inspect_comic

        for m in (
            [],
            [{"label": "头", "mm": False}],
            [{"label": "头", "mm": -1}],
            [{"label": "头", "mm": 40}] * 2,
            [{"label": " ", "mm": 40}],
        ):
            g = deepcopy(self.graph)
            g["cast"][0]["measurements"] = m
            with self.assertRaisesRegex(ValueError, "角色比例"):
                inspect_comic(g, self.ledger, self.notes, False)
        g = deepcopy(self.graph)
        g["project"]["alternates"].append(g["cast"][0]["ref"])
        with self.assertRaisesRegex(ValueError, "定妆参考"):
            inspect_comic(g, self.ledger, self.notes, False)

    def test_shelf_accepts_only_unique_complete_episodes(self):
        import copy

        from comics import inspect_comic

        for featured in (
            [],
            ["E01"],
            ["E01", "E01"],
            ["E01-01"],
            ["NONE"],
            "E01",
            ["E01", "E02", "E03", "E04", "E05", "E06"],
        ):
            data = copy.deepcopy(self.graph)
            data["project"]["featured"] = featured
            if featured in ([], ["E01"]):
                inspect_comic(data, self.ledger, self.notes, False)
            else:
                with self.assertRaises(ValueError):
                    inspect_comic(data, self.ledger, self.notes, False)
        data = copy.deepcopy(self.graph)
        data["project"]["featured"] = ["E01"]
        data["project"]["display"]["E01-04"] = "E01-04_r3"
        with self.assertRaisesRegex(ValueError, "书架推荐"):
            inspect_comic(data, self.ledger, self.notes, False)

    def test_performance_requires_in_frame_actor_and_active_panel(self):
        import copy

        from comics import inspect_comic

        for actor, picks in (
            ("M01", ["E01-01"]),
            ("D03", ["E01-01"]),
            ("M01", ["E01-01", "E01-01"]),
            ("M01", ["M01-01"]),
            ("M01", ["NONE"]),
        ):
            data = copy.deepcopy(self.graph)
            data["book"]["performances"] = {
                actor: [dict(panel=key, label="姿势", direction="动作") for key in picks]
            }
            if actor == "M01" and picks == ["E01-01"]:
                inspect_comic(data, self.ledger, self.notes, False)
            else:
                with self.assertRaises(ValueError):
                    inspect_comic(data, self.ledger, self.notes, False)

    def test_change_to_active_image_versions_all_parents(self):
        from comics import episode_data

        images = {r["item"]: r["sha256"] for r in self.graph["images"]}
        base = self.graph["project"]["display"]
        path = self.folder / "stories" / "E03.json"

        def assemble(pick):
            return episode_data(
                path,
                self.graph["book"],
                self.ledger["context"],
                rendered=images,
                display={**base, "E03-01": pick},
            )

        a = assemble("E03-01")
        b = assemble("E03-01_r2")
        self.assertNotEqual(a["shots"][0]["revision"], b["shots"][0]["revision"])
        self.assertEqual(a["shots"][1]["revision"], b["shots"][1]["revision"])
        self.assertNotEqual(a["pages"][0]["revision"], b["pages"][0]["revision"])
        self.assertNotEqual(a["revision"], b["revision"])

    def test_count_direct_actors_separately_from_insert_and_revision(self):
        import copy

        from comics import reference_usage

        data = copy.deepcopy(self.graph)
        counts = reference_usage(data)
        self.assertGreaterEqual(counts["no_cast"], 1)
        self.assertGreaterEqual(counts["by_actor"]["M01"]["direct"], 1)
        self.assertGreaterEqual(counts["by_actor"]["D03"]["panels"], 4)
        img = next(i for i in data["images"] if i["item"] == "E01-01")
        img["refs"] = []
        changed = reference_usage(data)
        self.assertEqual(counts["direct_all"] - 1, changed["direct_all"])
        self.assertEqual(counts["indirect_needed"] + 1, changed["indirect_needed"])

    def test_linked_pitches_require_a_shared_instant(self):
        from copy import deepcopy

        from comics import check_timelines

        baseline = self.graph["book"]
        check_timelines(baseline)
        for who, change in (
            ("S25", {"start": 1}),
            ("S26", {"cue": 17}),
            ("S27", {"cue": 23}),
            ("S27", {"place": "   "}),
            ("S28", {"cue": True}),
            ("S28", {"match": None}),
        ):
            book = deepcopy(baseline)
            row = next(x for x in book["stories"] if x["id"] == who)
            row["viewpoint"].update(change)
            with self.assertRaises(ValueError):
                check_timelines(book)

    def test_reader_check_detects_an_earlier_edition_without_updating_it(self):
        from catalog import reader_current
        from reader import reader

        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            folder = Path(tmp)
            p = folder / "reader.html"
            self.assertFalse(reader_current(folder, self.graph))
            self.assertFalse(p.exists())
            text = reader(self.graph)
            p.write_text(text)
            self.assertTrue(reader_current(folder, self.graph))
            previous = text.replace("E03-01-v02.png", "E03-01-v01.png")
            self.assertNotEqual(previous, text)
            p.write_text(previous)
            self.assertFalse(reader_current(folder, self.graph))
            self.assertEqual(p.read_text(), previous)

    def test_missing_selected_revision_does_not_count_the_old_panel(self):
        import copy

        from comics import stats

        data = copy.deepcopy(self.graph)
        complete = stats(data)
        # 模拟组装中的第三版。前两版仍在，可能还被后续画格用作参考。
        story = next(s for s in data["stories"] if s["id"] == "E03")
        data["project"]["display"]["E03-01"] = "E03-01_r3"
        story["shots"][0]["art"] = {"item": "E03-01_r3", "sha256": None}
        part = stats(data)
        for key in ("complete_episodes", "pages", "panels"):
            self.assertEqual(part[key], complete[key] - 1)
        self.assertEqual(part["panel_files"], complete["panel_files"])
        self.assertEqual(sum(part["panel_resolutions"].values()), part["panels"])
        self.assertEqual(complete["planned_panels"], part["planned_panels"])

    def test_reader_has_four_independent_targets_per_page(self):
        from reader import reader

        html = reader(self.graph)
        rendered = {i["item"] for i in self.graph["images"]}
        ready = [
            s
            for s in self.graph["stories"]
            if all(t["art"]["item"] in rendered for t in s["shots"])
        ]
        self.assertTrue(all(len(page["panels"]) == 4 for s in ready for page in s["pages"]))
        self.assertEqual(html.count("<figure "), sum(len(s["shots"]) for s in ready))
        self.assertIn("E03-01-v02.png", html)
        self.assertNotIn("E03-01-v01.png", html)
        self.assertIn('type="checkbox"', html)

    def test_suggested_comparison_uses_two_distinct_in_range_panels(self):
        from comics import episode_data

        story = read_json(self.folder / "stories/E01.json")
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            path = Path(tmp) / "E01.json"
            for chosen in ([1, 1], [0, 2], [4, 5], [1], [False, 2]):
                write(path, dict(story, pair={"shots": chosen, "note": "试比"}))
                with self.assertRaisesRegex(ValueError, "推荐对照"):
                    episode_data(path, self.graph["book"], self.ledger["context"])

    def test_intentional_short_last_page_never_pads_or_loses_a_panel(self):
        from comics import episode_data
        from reader import reader

        def assemble(path):
            return episode_data(path, self.graph["book"], self.ledger["context"])

        template = read_json(self.folder / "stories/E09.json")
        template.pop("pair", None)
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            path = Path(tmp) / "E09.json"
            for n in (1, 2, 3):
                panels = template["panels"][: 4 + n]
                sample = {**template, "panels": panels, "seconds": sum(p["sec"] for p in panels)}
                for wrong in (None, 4, False, n + 1):
                    write(path, sample if wrong is None else dict(sample, lastPageSize=wrong))
                    with self.assertRaisesRegex(ValueError, "lastPageSize"):
                        assemble(path)
                write(path, dict(sample, lastPageSize=n))
                story = assemble(path)
                self.assertEqual([len(pg["panels"]) for pg in story["pages"]], [4, n])
                html = reader({**self.graph, "stories": [story]})
                self.assertEqual(html.count("<figure "), 4 + n)
                self.assertIn(f"{n} 格</small>", html)
                for panel in panels:
                    self.assertEqual(html.count(f'data-panel="{panel["id"]}"'), 1)

    def test_character_pack_matches_active_studies_and_performances(self):
        import copy
        import json
        import zipfile
        from unittest.mock import patch

        import character
        from handoff import add_paths

        graph = copy.deepcopy(self.graph)
        data = character.select(graph, "D03")
        self.assertEqual(data["studies"][0], "D03-02")
        self.assertFalse(set(graph["project"]["alternates"]) & set(data["assets"]))
        self.assertNotIn("E03-02", set(data["studies"]))
        self.assertIn("E03-01_r2", data["assets"])
        self.assertTrue(all("D03" in x["cast"] for x in data["performances"]))
        self.assertTrue(
            all(ref in data["sources"] for img in data["assets"].values() for ref in img["refs"])
        )
        add_paths(self.folder, data, False)
        data["actor"]["quote"] = "<em>原样</em>"
        page = character.render(data)
        self.assertIn("&lt;em&gt;", page)
        self.assertIn("../../../batches/002/originals/D03-02-v01.png", page)
        self.assertEqual(page.count("<img "), len(data["assets"]))
        with self.assertRaises(ValueError):
            character.select(graph, "NONE")
        with (
            tempfile.TemporaryDirectory(dir=ROOT) as tmp,
            patch.object(character, "build", return_value=graph),
        ):
            bundle = character.export(self.folder, "D03", True, Path(tmp))
            self.assertEqual(bundle, character.export(self.folder, "D03", True, Path(tmp)))
            with zipfile.ZipFile(bundle) as z:
                package = json.loads(z.read("character.json"))
                self.assertEqual(package["review"], "AWAITING_HUMAN_REVIEW")
                self.assertEqual(
                    set(z.namelist()),
                    {"index.html", "character.json"} | set(package["assetPaths"].values()),
                )
                self.assertNotIn(b"../", z.read("index.html"))
                self.assertEqual(
                    z.read("originals/D03-02-v01.png"),
                    (self.folder / "originals/D03-02-v01.png").read_bytes(),
                )

    def test_cut_sheet_is_separate_and_frame_accurate(self):
        import csv
        import io

        from handoff import materials, ms

        self.assertEqual(ms(3723064), "01:02:03.064")
        for story in self.graph["stories"]:
            if not story.get("quality"):
                continue
            hand, csv_data, vtt = materials(self.graph, story["id"])
            self.assertEqual(hand["review"], "AWAITING_HUMAN_REVIEW")
            rows = list(csv.reader(io.StringIO(csv_data.decode("utf-8-sig"))))
            self.assertEqual(len(rows), 1 + len(story["shots"]))
            self.assertEqual(set(map(len, rows)), {len(rows[0])})
            self.assertTrue(vtt.startswith(b"WEBVTT"))
            lines = sum(len(t["dialogue"]) for t in story["shots"])
            self.assertEqual(vtt.count(b" --> "), lines)
            timing = hand["timeline"]
            self.assertEqual(timing[0]["startFrame"], 0)
            self.assertEqual(timing[-1]["endFrameExclusive"], story["fps"] * story["seconds"])
            for i, t in enumerate(timing):
                if i:
                    self.assertEqual(t["startFrame"], timing[i - 1]["endFrameExclusive"])
                self.assertTrue(set(t["inputs"]) <= set(hand["assets"]))
                self.assertIn(t["image"], hand["assets"])

    def test_storyboard_shows_chosen_images_real_inputs_and_inclusive_last_frame(self):
        from copy import deepcopy

        from handoff import add_paths, materials
        from storyboard import render

        hand, *_ = materials(deepcopy(self.graph), "E03")
        add_paths(self.folder, hand, False)
        hand["story"]["direction"] = "起点 <i>止</i>"
        hand["assets"]["E03-01_r2"]["prompt"] = "<script>test</script>"
        markup = render(hand)
        self.assertIn("起点 &lt;i&gt;止&lt;/i&gt;", markup)
        self.assertIn("&lt;script&gt;test&lt;/script&gt;", markup)
        self.assertNotIn("<script>", markup)
        self.assertIn("../../../batches/002/originals/E03-01-v02.png", markup)
        self.assertEqual(len(hand["timeline"]), markup.count("<img "))
        self.assertIn(f"至 {hand['timeline'][-1]['endFrameExclusive'] - 1} 帧", markup)
        for cue in hand["timeline"]:
            self.assertIn(f'id="{cue["panel"]}"', markup)
            self.assertIn(f'data-image="{cue["image"]}"', markup)
            for k in cue["inputs"]:
                self.assertIn(f'/batches/002/{hand["assets"][k]["file"]}"', markup)
        add_paths(self.folder, hand, True)
        movable = render(hand)
        self.assertNotIn("../", movable)
        self.assertIn('src="originals/E03-01-v02.png"', movable)

    def test_empty_cues_and_unknown_episode(self):
        from handoff import materials

        with self.assertRaises(ValueError):
            materials(self.graph, "MISSING")
