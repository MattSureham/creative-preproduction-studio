"""隔离测试。只复用两份已验真的文件作为字节样本，绝不向生图服务发送请求。"""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "studio"))
from catalog import build
from dispatch import checksum, fail, plan_request, reserve, write
from ingest import finish
from timing import guard, iso, now, phase, schedule, tick, utc, wait_seconds
from workflow import (
    archive,
    checkpoint,
    close,
    create,
    refresh,
    status,
    verify_seal,
)


class Timings(unittest.TestCase):
    def setUp(self):
        self.t = utc("2026-04-30T23:10:12Z")
        self.clock = schedule(self.t)
        self.state = dict(
            clock=self.clock,
            limit=100,
            count=0,
            state="ACTIVE",
            attempts=[],
            completed=[],
            plan={"A-01": dict(refs=[]), "B-01": dict(refs=[])},
        )

    def after(self, m, s=0):
        return self.t + timedelta(minutes=m, seconds=s)

    def test_boundaries(self):
        for m, v in [
            (0, "PRODUCE"),
            (209, "PRODUCE"),
            (210, "FREEZE"),
            (239, "FREEZE"),
            (240, "DRAIN"),
            (284, "DRAIN"),
            (285, "WRAP"),
            (295, "EXIT"),
            (300, "HARD_STOP"),
        ]:
            self.assertEqual(phase(self.clock, self.after(m)), v)
        self.assertEqual(wait_seconds(self.clock, self.after(0)), 120)
        self.assertEqual(wait_seconds(self.clock, self.after(209, 57)), 3)
        self.assertEqual(wait_seconds(self.clock, self.after(299, 59)), 1)
        self.assertEqual(wait_seconds(self.clock, self.after(300)), 0)

    def test_freeze_minimum_and_cancel(self):
        r = self.state
        with self.assertRaises(TimeoutError):
            guard(r, self.after(210), "expand")
        with self.assertRaises(TimeoutError):
            guard(r, self.after(210), "image", "Z-01")
        self.assertEqual(guard(r, self.after(211), "image", "A-01"), "FREEZE")
        r["attempts"] = [
            dict(item="A-01", status="unknown", called_at=iso(self.after(239, 10)), no=1)
        ]
        r["count"] = 1
        with self.assertRaises(TimeoutError):
            guard(r, self.after(240), "image", "B-01")
        self.assertEqual(r["queue"], [])
        self.assertEqual(r["cancelled"], ["B-01"])
        self.assertEqual(guard(r, self.after(244), "finish", "A-01"), "DRAIN")
        with self.assertRaises(ValueError):
            guard(r, self.after(244), "finish", "B-01")
        with self.assertRaises(TimeoutError):
            guard(r, self.after(285), "finish", "A-01")
        self.assertEqual(set(r["gaps"]), {"A-01", "B-01"})
        self.assertEqual(guard(r, self.after(299, 58), "wrap"), "EXIT")
        with self.assertRaises(TimeoutError):
            tick(r, self.after(300))

    def test_non_image_work(self):
        r = self.state
        r["active_unit"] = {"id": "S-12"}
        self.assertEqual(guard(r, self.after(240), "finish", "S-12"), "DRAIN")
        with self.assertRaises(TimeoutError):
            guard(r, self.after(240), "complete", "S-13")
        tick(r, self.after(286))
        tick(r, self.after(287))
        self.assertIn("S-12", r["gaps"])
        self.assertNotIn("active_unit", r)
        with self.assertRaises(ValueError):
            tick(r, self.after(1))

    def test_global_budget_counts_failures(self):
        r = self.state
        r.update(
            count=100, attempts=[dict(item=f"T-{k}", status="failed", no=k + 1) for k in range(100)]
        )
        with self.assertRaises(ValueError):
            guard(r, self.t, "image", "A-01")
        self.assertEqual(r["queue"], [])
        self.assertEqual(guard(r, self.t, "complete", "A-01"), "PRODUCE")

    def test_revisions_share_limit(self):
        r = self.state
        r.update(
            count=3,
            attempts=[
                dict(item=k, status="failed", no=i + 1)
                for i, k in enumerate(["X-1", "X-1_r2", "X-1_r2"])
            ],
        )
        with self.assertRaises(ValueError):
            guard(r, self.t, "image", "X-1_r3")


class LocalBatch(unittest.TestCase):
    def setUp(self):
        self.rootdir = ROOT / ".tmp"
        self.rootdir.mkdir(exist_ok=True)
        self.sandbox = tempfile.TemporaryDirectory(dir=self.rootdir)
        self.root = Path(self.sandbox.name)
        self.source = self.root / "brief.md"
        self.source.write_text("# 隔离演练\n测试用，非真实候选。")
        shutil.copy2(ROOT / "index.html", self.root)
        shutil.copytree(ROOT / "web", self.root / "web")
        self.a = create("demo", self.source, self.root)
        self.f = self.root / "batches/demo"
        self.originals = ROOT / "batches/001/originals"
        self.one = self.originals / "C01-01-v01.png"
        self.two = self.originals / "C01-02-v01.png"

    def tearDown(self):
        self.sandbox.cleanup()

    def plan(self, k, refs=()):
        (self.f / "inputs" / (k + ".txt")).write_text("仅在测试目录模拟登记 " + k)
        return plan_request(self.f, k, refs)

    def reserve(self, k):
        return reserve("demo", k, root=self.root)

    def test_cli_recovery_in_isolation(self):
        """实际从临时副本执行命令，每次启动都是新进程。"""
        shutil.copy2(ROOT / "run.py", self.root)
        shutil.copytree(
            ROOT / "studio", self.root / "studio", ignore=shutil.ignore_patterns("__pycache__")
        )

        def cli(*args, ok=True):
            answer = subprocess.run(
                [sys.executable, "run.py", *args],
                cwd=self.root,
                capture_output=True,
                text=True,
                timeout=10,
            )
            self.assertEqual(answer.returncode == 0, ok, answer.stderr)
            return answer.stdout.strip() if ok else answer.stderr

        # 独立测试委托，所有原图只作已有字节样本。
        new = json.loads(cli("new", "cli", self.source.name))
        folder = self.root / "batches/cli"
        for key in ("T-01", "T-02"):
            (folder / "inputs" / (key + ".txt")).write_text("模拟登记 " + key)
        cli("plan", "cli", "T-01")
        cli("plan", "cli", "T-02", "T-01")
        self.assertEqual(json.loads(cli("status", "cli"))["awaiting_refs"], {"T-02": ["T-01"]})
        claim = json.loads(cli("claim", "cli", "T-01"))
        self.assertEqual(claim["request"], 1)
        self.assertLessEqual(claim["max_wait_seconds"], 120)
        self.assertEqual(json.loads(cli("resume", "cli"))["unresolved"], [1])
        self.assertIn("不得盲发", cli("claim", "cli", "T-01", ok=False))
        cli("ingest", "cli", "1", str(self.one))
        self.assertFalse(json.loads(cli("check", "cli"))["index_current"])
        cli("publish", "cli")
        self.assertTrue(json.loads(cli("check", "cli"))["index_current"])
        after = json.loads(cli("new", "cli", self.source.name))
        self.assertEqual(after["calls"], 1)
        self.assertEqual(after["clock"], new["clock"])
        self.assertEqual(after["queue"], ["T-02"])
        self.assertIn("跳过", cli("claim", "cli", "T-01", ok=False))
        self.assertIn("其他名字", cli("snapshot", "cli", "review", ok=False))
        self.assertEqual(cli("snapshot", "cli", "before"), "snapshots/cli-before.html")
        cli("claim", "cli", "T-02")
        cli("failed", "cli", "2", "演练确认受限", "--hold")
        result = json.loads(cli("close", "cli", "PARTIAL", "演练已完成"))
        self.assertEqual(result["gaps"], ["T-02"])
        self.assertTrue(json.loads(cli("check", "cli"))["sealed"])
        before = checksum(folder / "run.json")
        self.assertEqual(json.loads(cli("resume", "cli"))["calls"], 2)
        self.assertEqual(checksum(folder / "run.json"), before)

    def test_repeat_and_unknown_resume(self):
        self.plan("X-01")
        self.plan("X-02", ["X-01"])
        x = self.reserve("X-01")
        self.assertEqual(x["status"], "unknown")
        again = create("demo", self.source, self.root)
        self.assertEqual(again["clock"], self.a["clock"])
        self.assertEqual(again["count"], 1)
        refresh(self.f, self.root)
        self.assertEqual(status(self.f)["unresolved"], [1])
        for item in ("X-01", "X-02"):
            with self.assertRaises(ValueError):
                self.reserve(item)
        row = finish(self.f, 1, self.one, now())
        self.assertEqual(row["sha256"], checksum(self.one))
        self.assertEqual(finish(self.f, 1, self.one, now()), row)
        self.assertEqual(status(self.f)["queue"], ["X-02"])
        with self.assertRaises(ValueError):
            self.reserve("X-01")
        self.assertEqual(self.reserve("X-02")["refs"], [row["file"]])
        with self.assertRaises(ValueError):
            finish(self.f, 2, self.one, now())
        finish(self.f, 2, self.two, now())
        c1 = refresh(self.f, self.root)
        c2 = refresh(self.f, self.root)
        self.assertEqual(c1, c2)
        self.assertEqual(len(c2["images"]), 2)
        self.assertEqual(status(self.f)["calls"], 2)
        self.assertFalse(status(self.f)["queue"])
        self.assertTrue(
            (self.root / "index.html").read_text().count("batches/demo/catalog.js") == 1
        )
        self.source.write_text("不同委托")
        with self.assertRaises(ValueError):
            create("demo", self.source, self.root)

    def test_concurrent_lock(self):
        self.plan("X-01")

        def submit(_):
            try:
                return self.reserve("X-01")["no"]
            except ValueError:
                return None

        with ThreadPoolExecutor(max_workers=4) as pool:
            self.assertEqual(list(pool.map(submit, range(4))).count(1), 1)
        self.assertEqual(status(self.f)["calls"], 1)

    def test_permission_hold(self):
        self.plan("X-01")
        self.reserve("X-01")
        fail(self.f, 1, "模拟工具不可用", hold=True)
        self.assertEqual(status(self.f)["queue"], [])
        with self.assertRaises(ValueError):
            self.reserve("X-01")
        self.assertEqual(status(self.f)["calls"], 1)

    def test_real_attempt_limit(self):
        self.plan("X-01")
        for n in range(1, 4):
            self.assertEqual(self.reserve("X-01")["no"], n)
            fail(self.f, n, "明确失败的隔离样例")
        with self.assertRaises(ValueError):
            self.reserve("X-01")
        self.assertIn("X-01", status(self.f)["blocked"])

    def test_unknown_file_cannot_overwrite(self):
        self.plan("X-01")
        self.reserve("X-01")
        dest = self.f / "originals/X-01-v01.png"
        shutil.copy2(self.one, dest)
        with self.assertRaises(ValueError):
            finish(self.f, 1, self.two, now())
        self.assertEqual(checksum(dest), checksum(self.one))
        finish(self.f, 1, self.one, now())
        self.assertEqual(status(self.f)["calls"], 1)

    def test_snapshot_and_seal(self):
        self.plan("X-01")
        self.reserve("X-01")
        finish(self.f, 1, self.one, now())
        self.plan("X-01_r2", ["X-01"])
        self.reserve("X-01_r2")
        finish(self.f, 2, self.two, now())
        d = refresh(self.f, self.root)
        self.assertEqual([x["version"] for x in d["images"]], [1, 2])
        self.assertEqual(d["images"][1]["file"], "originals/X-01-v02.png")
        seal = close(self.f, "PARTIAL", "隔离测试", self.root)
        self.assertTrue((self.root / "snapshots/demo-review.html").is_file())
        self.assertEqual(seal, verify_seal(self.f))
        refresh(self.f, self.root)
        with self.assertRaises(ValueError):
            self.reserve("X-01")
        (self.f / "notes.json").write_text('{"change":true}')
        with self.assertRaises(ValueError):
            verify_seal(self.f)

    def test_snapshot_on_simulated_freeze(self):
        self.plan("X-01")
        t = utc(self.a["clock"]["freeze"]) + timedelta(seconds=5)
        with patch("dispatch.now", return_value=iso(t)), patch("workflow.now", return_value=iso(t)):
            checkpoint(self.f, self.root)
            self.assertTrue((self.root / "snapshots/demo-freeze.html").is_file())
            with self.assertRaises(TimeoutError):
                self.plan("X-02")
            self.reserve("X-01")
        t = utc(self.a["clock"]["stop"])
        with patch("dispatch.now", return_value=iso(t)), patch("workflow.now", return_value=iso(t)):
            checkpoint(self.f, self.root)
            self.assertEqual(status(self.f)["phase"], "DRAIN")

    def test_only_manual_archive_with_links(self):
        self.plan("X-01")
        self.plan("X-02", ["X-01"])
        for n, p in enumerate([self.one, self.two], 1):
            self.reserve(f"X-0{n}")
            finish(self.f, n, p, now())
        d = build(self.f)
        before = checksum(self.f / "run.json")
        doc = {"format": "chaosheng.review.1", "batch": "demo", "brief": d["brief"], "events": []}
        for j, i in enumerate(d["images"]):
            doc["events"].append(
                {
                    "uid": "image/" + i["item"] + "@v01@" + i["revision"],
                    "status": 1 if not j else 3,
                    "at": now(),
                }
            )
        path = self.root / "test-review.json"
        write(path, doc)
        with self.assertRaises(ValueError):
            archive(self.f, path, self.root)
        doc["events"][1]["manualArchive"] = True
        write(path, doc)
        out = archive(self.f, path, self.root)
        with zipfile.ZipFile(out) as z:
            man = json.loads(z.read("manifest.json"))
            self.assertEqual(len(man["archived"]), 1)
            self.assertEqual(man["archived"][0]["content"]["item"], "X-02")
            self.assertEqual(
                man["archived"][0]["related"], ["image/X-01@v01@" + d["images"][0]["revision"]]
            )
            self.assertEqual(set(man["references"]), {"X-01", "X-02"})
            self.assertEqual(z.read("originals/X-01-v01.png"), self.one.read_bytes())
        self.assertEqual(checksum(self.f / "run.json"), before)
        self.assertEqual(archive(self.f, path, self.root), out)
        out.write_bytes(b"invalid isolated archive")
        with self.assertRaises(ValueError):
            archive(self.f, path, self.root)
        self.assertEqual(out.read_bytes(), b"invalid isolated archive")
        doc["events"].append(dict(doc["events"][-1], status=0, at=now()))
        write(path, doc)
        with self.assertRaises(ValueError):
            archive(self.f, path, self.root)


if __name__ == "__main__":
    unittest.main()
