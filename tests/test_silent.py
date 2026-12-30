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
