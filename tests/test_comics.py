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
        self.run = create("sample", self.brief, self.root, context=self.ctx)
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
        self.assertEqual(self.run, create("sample", self.brief, self.root, context=self.ctx))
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

    def test_no_promotions_in_book(self):
        b = read_json(self.folder / "book.json")
        for key in ("canonicalAssets", "canonicalFacts"):
            write(self.folder / "book.json", {**b, key: ["generated"]})
            with self.assertRaises(ValueError):
                build(self.folder)

    def test_schedule(self):
        run = self.run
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
