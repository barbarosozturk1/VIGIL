"""End-to-end checks use only isolated temporary lab files."""
import hashlib
import http.client
import json
import sqlite3
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from src import dashboard, integrity, risk, storage
from src.monitor import Monitor


class Scoring(unittest.TestCase):
    def test_score_table(self):
        for kind, base in {"VERIFIED": 0, "CREATED": 10, "MODIFIED": 10, "MOVED": 15,
                           "UNTRACKED": 25, "DELETED": 40, "ALERT": 60}.items():
            for path, increment in {"a.txt": 0, "a.JSON": 10, "b.py": 15, "c.sh": 20,
                                    ".env": 25, "local.env": 25, "key.pem": 30}.items():
                with self.subTest(kind=kind, path=path):
                    score = 0 if kind == "VERIFIED" else base + increment
                    self.assertEqual(risk.calculate_risk(kind, path)[0], score)

    def test_cutoffs(self):
        self.assertEqual([risk.level(n) for n in [0,19,20,39,40,69,70,100]],
                         ["LOW","LOW","MEDIUM","MEDIUM","HIGH","HIGH","CRITICAL","CRITICAL"])


class Lab(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.folder = self.root / "monitored"
        self.folder.mkdir()

    def prepare(self, count):
        files = [self.folder / f"case-{i:02}.txt" for i in range(count)]
        for file in files:
            file.write_bytes(b"old")
        integrity.init(self.root)
        return Monitor(self.root), files

    def test_multi_chunk_hash_and_hidden_subfolder(self):
        path = self.folder / ".lab" / "demo.txt"
        path.parent.mkdir()
        path.write_bytes(b"XYZ" * 50000)
        integrity.init(self.root)
        self.assertEqual(integrity.load(self.root)["monitored/.lab/demo.txt"],
                         hashlib.sha256(path.read_bytes()).hexdigest())

    def test_refuse_overwrite(self):
        self.assertEqual(integrity.init(self.root, True), 5)
        original = integrity.load(self.root)
        (self.folder / "config.json").write_bytes(b"edited")
        with self.assertRaises(ValueError):
            integrity.init(self.root)
        self.assertEqual(original, integrity.load(self.root))

    def test_sample_requires_empty_folder(self):
        (self.folder / "existing.txt").touch()
        with self.assertRaises(ValueError):
            integrity.init(self.root, True)
        self.assertEqual(len(list(self.folder.iterdir())), 1)

    def test_link_skipped(self):
        target = self.root / "outside.txt"
        target.write_bytes(b"outside")
        try:
            (self.folder / "link").symlink_to(target)
            (self.folder / "loop").symlink_to(self.root, target_is_directory=True)
        except OSError:
            self.skipTest("Symlinks unavailable")
        self.assertEqual(integrity.scan(self.folder), {})
        with self.assertRaises(ValueError):
            integrity.scan(self.folder / "loop")

    def test_corrupt_reference_rejected(self):
        integrity.init(self.root)
        (self.root / "runtime/baseline.json").write_text('{"monitored/a":"invalid"}')
        with self.assertRaises(ValueError):
            Monitor(self.root)

    def test_change_then_restore(self):
        integrity.init(self.root, True)
        m = Monitor(self.root)
        cfg = self.folder / "config.json"
        original = cfg.read_bytes()
        cfg.write_bytes(b'{"version": 2}')
        m.tick()
        alert, action = dashboard.read_events(m.db)["events"][:2]
        self.assertEqual((action["event_type"], action["risk_score"]), ("MODIFIED", 20))
        self.assertEqual((alert["event_type"], alert["risk_score"], alert["risk_level"]),
                         ("ALERT", 70, "CRITICAL"))
        cfg.write_bytes(original)
        m.tick()
        verified = dashboard.read_events(m.db)["events"][0]
        self.assertEqual((verified["event_type"], verified["risk_score"]), ("VERIFIED", 0))

    def test_added_untracked_then_deleted(self):
        m, _ = self.prepare(0)
        p = self.folder / "notes.txt"
        p.touch()
        m.tick()
        p.unlink()
        m.tick()
        self.assertEqual([r["event_type"] for r in dashboard.read_events(m.db)["events"]],
                         ["DELETED","UNTRACKED","CREATED"])

    def test_persistent_upgrade(self):
        m, files = self.prepare(10)
        for p in files:
            p.write_bytes(b"new")
        m.tick()
        before, = storage.history(m.db)
        self.assertEqual(before["level"], "MEDIUM")
        for p in files:
            p.rename(p.with_suffix(".log"))
        m.tick()
        after, = storage.history(Monitor(self.root).db)
        for field in ("id", "key", "opened"):
            self.assertEqual(before[field], after[field])
        self.assertEqual((after["level"], after["previous"]["level"]), ("CRITICAL","MEDIUM"))
        self.assertEqual(set(before["paths"]), set(after["previous"]["paths"]))

    def test_25_removed(self):
        m, files = self.prepare(25)
        for p in files:
            p.unlink()
        m.tick()
        alert, = storage.history(m.db)
        self.assertEqual((alert["count"], alert["level"]), (25,"HIGH"))

    def test_missed_offline_changes_do_not_fake_a_burst(self):
        _, files = self.prepare(10)
        for p in files:
            p.write_bytes(b"offline edit")
        m = Monitor(self.root)
        self.assertEqual(storage.history(m.db), [])
        self.assertEqual(sum(e["event_type"] == "ALERT" for e in m.payload()["events"]), 10)

    def test_failed_scan_keeps_state(self):
        m, _ = self.prepare(2)
        self.folder.rename(self.root / "missing")
        with self.assertRaises(OSError):
            m.tick()
        self.assertEqual(len(m.previous), 2)
        self.assertFalse(any(e["event_type"] == "DELETED" for e in m.payload()["events"]))

    def test_failed_transaction_can_retry(self):
        m, files = self.prepare(10)
        for path in files:
            path.write_bytes(b"new")
        with patch.object(storage, "record", side_effect=sqlite3.OperationalError):
            with self.assertRaises(sqlite3.OperationalError):
                m.tick()
        m.tick()
        self.assertEqual(len(storage.history(m.db)), 1)

    def test_demo_isolation(self):
        m, _ = self.prepare(0)
        payload = m.payload()
        self.assertEqual([len(x["alerts"]) for x in payload["behavior"]["examples"]], [0,1,0,1,1])
        self.assertEqual(list(self.folder.iterdir()), [])
        self.assertEqual(payload["events"], [])
        self.assertEqual(storage.history(m.db), [])

    def test_http_scope_and_feed(self):
        m, _ = self.prepare(1)
        with m, dashboard.create_server(m, 0) as server:
            task = threading.Thread(target=server.serve_forever, args=(0.02,))
            task.start()
            def get(path, headers=None):
                conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=4)
                try:
                    conn.request("GET", path, headers=headers or {})
                    resp = conn.getresponse()
                    return resp.status, resp.read()
                finally:
                    conn.close()
            try:
                self.assertIn(b"Behavior alerts", get("/")[1])
                self.assertIn(b"function showBehavior", get("/dashboard.js")[1])
                self.assertIn(b"#meters", get("/dashboard.css")[1])
                for path in ["/runtime/vigil.db", "/runtime/baseline.json", "/monitored/case-00.txt", "/../vigil.py"]:
                    self.assertEqual(get(path)[0], 404)
                self.assertEqual(get("/", {"Host":"invalid.invalid"})[0], 403)
                self.assertEqual(get("/api/events")[0], 403)
                status, data = get("/api/events", {"X-Vigil":"dashboard"})
                self.assertEqual(status, 200)
                self.assertTrue(json.loads(data)["watch"]["ok"])
            finally:
                server.shutdown()
                task.join()
