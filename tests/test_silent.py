"""无期限漫画与本轮选角。写操作一律在临时工作区中进行。"""

import sys
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "studio"))
from catalog import build
from comics import new_context
from dispatch import fail, plan_request, read_json, reserve, write
from timing import MAX_WAIT, guard, in_dispatch_window, phase, utc, wait_seconds
from workflow import create, status


class Workspace(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.brief = self.root / "brief.md"
        self.brief.write_text("无期限测试，不调用工具")
        self.context = new_context("TEST", "A", "STYLE", "SQ")
        self.ledger = self.create()
        self.folder = self.root / "batches" / "sample"

    def create(self, untimed=True):
        return create("sample", self.brief, self.root, context=self.context, no_deadline=untimed)


class Untimed(Workspace):
    def test_start_and_horizon(self):
        self.assertEqual(self.ledger, self.create())
        with self.assertRaisesRegex(ValueError, "计时模式"):
            self.create(False)
        clock = self.ledger["clock"]
        start = utc(clock["t0"])
        before = start - timedelta(seconds=1)
        self.assertFalse(in_dispatch_window(clock, before))
        with self.assertRaises(ValueError):
            phase(clock, before)
        with self.assertRaises(ValueError):
            phase(dict(clock, hard=clock["t0"]), start)
        later = start + timedelta(days=365)
        self.assertTrue(in_dispatch_window(clock, later))
        self.assertEqual(wait_seconds(clock, later), MAX_WAIT)
        self.assertEqual(guard(self.ledger, later, "image", "A-01"), "PRODUCE")
        self.assertNotIn("snapshot_due", self.ledger)
        with self.assertRaisesRegex(ValueError, "倒退"):
            guard(self.ledger, start, "expand")
        self.assertEqual(build(self.folder)["clock"], clock)

    def test_pending_and_limits(self):
        path = self.folder / "project.json"
        obj = read_json(path)
        obj["scope"]["cast"] = ["A"]
        write(path, obj)
        (self.folder / "inputs/A-01.txt").write_text("isolated")
        plan_request(self.folder, "A-01", [])
        for number in range(1, 4):
            row = reserve("sample", "A-01", root=self.root)
            self.assertEqual(row["no"], number)
            with self.assertRaisesRegex(ValueError, "待核实"):
                reserve("sample", "A-01", root=self.root)
            fail(self.folder, number, "隔离测试")
        with self.assertRaisesRegex(ValueError, "最多三次"):
            reserve("sample", "A-01", root=self.root)
        self.assertEqual(status(self.folder)["calls"], 3)
        self.assertEqual(len(build(self.folder)["pending"]), 3)


class Casting(Workspace):
    def setUp(self):
        super().setUp()
        base = self.folder
        book = read_json(base / "book.json")
        project = read_json(base / "project.json")
        project["scope"].update(cast=["A", "B", "C"], stories=["E"], props=["P"])
        book.update(
            casting={
                k: dict(
                    group=g,
                    why="形态",
                    sign="轮廓",
                    can="动作",
                    limit="边界",
                    studies={k + "-01": "定妆"},
                )
                for k, g in zip("ABC", ("寻常动物", "拟人静物", "寻常动物"))
            },
            stories=[dict(id="S", series="T", cast=["A"])],
            series=[dict(id="T")],
            props=[dict(id="P", name="普通卷尺", passive=True)],
        )
        write(base / "project.json", project)
        self.book = book
        self.path = base / "book.json"
        write(self.path, book)
        self.ep = dict(cast=["A"], sourceStory="S", panels=[dict(id="E-01", cast=["A"])])
        self.story = base / "stories/E.json"
        write(self.story, self.ep)
        for key in ("A", "B", "C", "P", "E"):
            (base / f"inputs/{key}-01.txt").write_text("isolated")
            if key != "E":
                plan_request(base, key + "-01", [])

    def test_prop_vs_actor(self):
        with self.assertRaisesRegex(ValueError, "跨类"):
            plan_request(self.folder, "E-01", ["B-01"])
        with self.assertRaisesRegex(ValueError, "未选演员"):
            plan_request(self.folder, "E-01", ["C-01"])
        self.assertEqual(plan_request(self.folder, "E-01", ["A-01", "P-01"]), "已登记")
        self.book["props"][0]["passive"] = False
        write(self.path, self.book)
        with self.assertRaisesRegex(ValueError, "主动表演"):
            reserve("sample", "P-01", root=self.root)
        self.assertEqual(status(self.folder)["calls"], 0)

    def test_cutaway_and_indirect_source(self):
        write(self.story, dict(self.ep, cast=["A", "B"]))
        with self.assertRaisesRegex(ValueError, "跨类"):
            plan_request(self.folder, "E-01", ["A-01"])
        write(self.story, self.ep)
        # 向隔离账本插入被污染的普通道具计划，模拟间接引用。
        run = read_json(self.folder / "run.json")
        run["plan"]["P-01"]["refs"] = ["B-01"]
        write(self.folder / "run.json", run)
        with self.assertRaisesRegex(ValueError, "跨类"):
            plan_request(self.folder, "E-01", ["A-01", "P-01"])
        self.assertEqual(status(self.folder)["calls"], 0)

    def test_same_group(self):
        self.book["stories"][0]["cast"] = ["A", "C"]
        write(self.path, self.book)
        write(self.story, dict(self.ep, cast=["A", "C"], panels=[dict(id="E-01", cast=["A", "C"])]))
        self.assertEqual(plan_request(self.folder, "E-01", ["A-01", "C-01", "P-01"]), "已登记")


class Timing(unittest.TestCase):
    def setUp(self):
        from motion import compile_pose

        self.compile = compile_pose
        self.episode = dict(id="E", fps=24, cameras={"A": "侧", "B": "正"})
        self.beats = [
            dict(camera=c, stage=s, frames=f, action="动", sound="静")
            for c, s, f in [("A", "发力", 7), ("A", "停顿", 9), ("B", "反应", 8)]
        ]
        self.art = dict(item="P-11", offset=16, note="翻面")
        self.motion = dict(
            beats=self.beats,
            offset=7,
            gaze="指尖",
            vector="右",
            state="未落",
            bridge="起势",
            studies=[self.art],
        )
        self.panel = dict(id="E-01", start=1, sec=1, dialogue=[], cast=["P"], motion=self.motion)

    def test_key_and_extra_pose(self):
        from motion import check_silent

        self.assertEqual(self.compile(self.panel, self.episode, None, {"P-11": "A"}), "B")
        self.assertEqual([b["cut"] for b in self.beats], ["起镜", "接拍", "切入"])
        self.assertEqual(self.motion["keyFrame"], 31)
        self.assertEqual(
            (self.art["camera"], self.art["frame"], self.art["sha256"]), ("B", 40, "A")
        )
        self.assertEqual(self.beats[-1]["endFrameExclusive"], 48)
        pause = self.episode["pauseTest"] = dict(panel=1, beat=2, alternate=13)
        check_silent(self.episode, [self.panel])
        self.assertEqual(pause["delta"], 4)
        self.assertEqual(self.beats[1]["frames"], 9)
        pause["beat"] = 3
        with self.assertRaisesRegex(ValueError, "只可改变停顿"):
            check_silent(self.episode, [self.panel])

    def test_timing_errors(self):
        for bad in [dict(item="X-11"), dict(offset=7), dict(offset=24), dict(offset=-1)]:
            self.motion["studies"] = [dict(self.art, **bad)]
            with self.assertRaisesRegex(ValueError, "补姿"):
                self.compile(self.panel, self.episode, None)
        self.motion["studies"] = []
        with self.assertRaisesRegex(ValueError, "台词"):
            self.compile(dict(self.panel, dialogue=["字"]), self.episode, None)
        self.beats[-1]["frames"] += 1
        with self.assertRaisesRegex(ValueError, "格长"):
            self.compile(self.panel, self.episode, None)

    def test_delivery_and_readback(self):
        from motion import check_reading

        self.compile(self.panel, self.episode, None, {"P-11": "A"})
        self.panel["art"] = {"item": "E-01_r2"}
        fields = "chain risk keep gap page pace choice".split()
        report = dict.fromkeys(fields, "自检")
        session = dict(versions=["E-01"], text="初版盲读")
        report.update(versions=["E-01_r2"], blind=[session])
        self.episode.update(shots=[self.panel], reading=report)
        pics = {"P-11": dict(width=1254, height=1254, sha256="A"), "E-01": dict(target="E-01")}
        check_reading(self.episode, pics, set(), 1254)
        with self.assertRaisesRegex(ValueError, "过渡姿势"):
            check_reading(self.episode, pics, {"P-11"}, 1254)
        session["versions"] = ["X-01"]
        with self.assertRaisesRegex(ValueError, "盲读"):
            check_reading(self.episode, pics, set(), 1254)
        report["versions"] = ["E-01"]
        with self.assertRaisesRegex(ValueError, "目检"):
            check_reading(self.episode, pics, set(), 1254)


class Release(unittest.TestCase):
    """核对交付卷的只读派生结果。错误输入仅存于内存或临时目录。"""

    @classmethod
    def setUpClass(cls):
        cls.folder = ROOT / "batches/003"
        cls.data = build(cls.folder, strict=True)
        cls.ledger = read_json(cls.folder / "run.json")

    def test_working_record(self):
        from copy import deepcopy

        from casting import check_inputs, check_table
        from library import validate

        book = read_json(self.folder / "book.json")
        self.assertEqual(self.ledger["library"]["facts"], [])
        images = validate(self.folder, self.ledger)
        self.assertEqual(len(images), 32)
        for key in ("version", "sourceItem", "sourceBatch", "purpose", "sha256", "review"):
            with self.subTest(field=key):
                damaged = deepcopy(self.ledger)
                next(iter(damaged["library"]["assets"].values()))[key] = "changed"
                with self.assertRaisesRegex(ValueError, "临时参考"):
                    validate(self.folder, damaged)
        ref = next(k for k, x in images.items() if x["sourceItem"].startswith("M01-"))
        with self.assertRaisesRegex(ValueError, "跨类"):
            check_inputs(self.folder, self.ledger, book, "C01-03", [ref])
        book["casting"]["M01"]["group"] = "幻想生物"
        with self.assertRaisesRegex(ValueError, "已绑定选角表"):
            check_table(book, self.ledger)

    def test_generation_inputs(self):
        from dispatch import checksum

        assets = self.ledger["library"]["assets"]
        names = {k: x["file"] for k, x in assets.items()}
        self.assertEqual(len(self.ledger["attempts"]), 41)
        self.assertEqual(len({x["sha256"] for x in self.ledger["attempts"]}), 41)
        for receipt in self.ledger["attempts"]:
            key = receipt["item"]
            plan = self.ledger["plan"][key]
            prompt = self.folder / "inputs" / (key + ".txt")
            self.assertEqual(checksum(prompt), plan["input_sha256"])
            self.assertEqual(receipt["status"], "success")
            self.assertEqual((receipt["width"], receipt["height"]), (1254, 1254))
            self.assertEqual(receipt["refs"], [names[k] for k in plan["refs"]])
            self.assertTrue(set(plan["refs"]) & set(assets), key)
            names[key] = receipt["file"]

    def test_motion_tables(self):
        import csv
        import io

        import workbooks

        entries = workbooks.contents(self.folder, self.data)
        rows = list(csv.DictReader(io.StringIO(entries["motion.csv"].decode("utf-8-sig"))))
        self.assertEqual(len(rows), 110)
        self.assertEqual(sum(int(row["段长（帧）"]) for row in rows), 66 * 24)
        self.assertEqual(len([row for row in rows if row["本段关键帧"]]), 32)
        self.assertEqual(len([row for row in rows if row["备选停顿（帧）"]]), 4)
        self.assertEqual(
            sorted(
                int(x.split()[0]) for row in rows if (x := row["本段另画姿势（帧 / 图号 / 路径）"])
            ),
            [93, 124, 131, 159],
        )
        for ep in self.data["stories"]:
            at = 0
            for row in (r for r in rows if r["单集号"] == ep["id"]):
                self.assertEqual(int(row["首帧"]), at)
                at += int(row["段长（帧）"])
                self.assertEqual(at, int(row["止帧（不含）"]))
                self.assertEqual(
                    row["实传图号（依次）"].split(), self.ledger["plan"][row["原图版本"]]["refs"]
                )
            self.assertEqual(at, 24 * ep["seconds"])
            self.assertNotIn(b"-->", entries[ep["id"] + "/dialogue.vtt"])

    def test_pose_links_exclude_comic_page(self):
        from workflow import reviewed_versions

        with tempfile.TemporaryDirectory() as tmp:
            report = Path(tmp) / "empty.json"
            write(
                report,
                dict(
                    format="chaosheng.review.1",
                    batch="003",
                    brief=self.data["brief"],
                    context=self.data["project"]["comic"],
                    events=[],
                ),
            )
            _, events, _, links, uid, _, _ = reviewed_versions(self.folder, report)
        self.assertFalse(events)
        for ep in self.data["stories"]:
            for t in ep["shots"]:
                for extra in t["motion"].get("studies", []):
                    for kind, key in [
                        ("story", ep["id"]),
                        ("shot", t["id"]),
                        ("cast", t["cast"][0]),
                    ]:
                        self.assertIn(extra["item"], links[uid[kind, key]])
                    self.assertNotIn(extra["item"], links[uid["page", ep["pages"][0]["id"]]])

    def test_plate_selection(self):
        import character
        import handoff

        for ep in self.data["stories"]:
            a = ep["cast"][0]
            items = character.select(self.data, a)
            pack, files = handoff.contents(self.folder, self.data, ep["id"], True)
            self.assertEqual(items["review"], "AWAITING_HUMAN_REVIEW")
            self.assertEqual(pack["review"], items["review"])
            self.assertEqual(len(pack["timeline"]), 4)
            self.assertTrue(
                all(
                    ".." not in Path(p).parts and not Path(p).is_absolute()
                    for p in pack["assetPaths"].values()
                )
            )
            self.assertNotIn(b"/Users/", files["index.html"])
            for shot in ep["shots"]:
                for pose in shot["motion"].get("studies", []):
                    self.assertIn(pose["item"], items["studies"])
                    self.assertIn(pose["item"], pack["assetPaths"])
                    self.assertIn(pose["item"].encode(), files["index.html"])
