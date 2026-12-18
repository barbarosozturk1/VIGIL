"""Exercise the public commands from a fresh copy, including a running HTTP server."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request


class CommandLine(unittest.TestCase):
    def setUp(self):
        area = tempfile.TemporaryDirectory()
        self.addCleanup(area.cleanup)
        self.root = Path(area.name) / "lab copy"
        project = Path(__file__).resolve().parents[1]
        shutil.copytree(project / "src", self.root / "src", ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copy(project / "vigil.py", self.root)
        self.cmd = [sys.executable, "-B", str(self.root / "vigil.py")]

    def command(self, *args):
        return subprocess.run(self.cmd + list(args), cwd=self.root.parent, text=True,
                              capture_output=True, timeout=12)

    def test_check_exit_codes_and_no_reset(self):
        self.assertEqual(self.command("check").returncode, 2)
        self.assertEqual(self.command("init", "--sample").returncode, 0)
        self.assertEqual(self.command("check").returncode, 0)
        (self.root / "monitored/notes.txt").write_bytes(b"new")
        self.assertEqual(self.command("init").returncode, 2)
        changed = self.command("check")
        self.assertEqual(changed.returncode, 1)
        self.assertIn("[ALERT]", changed.stdout)
        self.assertFalse((self.root / "runtime/vigil.db").exists())

    def test_live_escalation_on_disk(self):
        folder = self.root / "monitored"
        folder.mkdir()
        files = [folder / f"lab-{i}.txt" for i in range(10)]
        for path in files:
            path.write_bytes(b"original")
        self.assertEqual(self.command("init").returncode, 0)
        proc = subprocess.Popen(self.cmd + ["run", "--no-browser", "--port", "0"],
                                cwd=self.root.parent, text=True, stdout=subprocess.PIPE)
        try:
            banner = proc.stdout.readline()
            self.assertIn("127.0.0.1:", banner)
            url = banner.split("|")[1].strip() + "api/events"
            request = urllib.request.Request(url, headers={"X-Vigil": "dashboard"})
            client = urllib.request.build_opener(urllib.request.ProxyHandler({}))

            def wait_for(level):
                until = time.monotonic() + 6
                while time.monotonic() < until:
                    with client.open(request, timeout=3) as response:
                        data = json.load(response)
                    self.assertTrue(data["watch"]["ok"])
                    history = data["behavior"]["history"]
                    if history and history[0]["level"] == level:
                        self.assertEqual(len(history), 1)
                        return history[0]
                    time.sleep(0.05)
                self.fail("No " + level + " incident")

            for path in files:
                path.write_bytes(b"edited")
            first = wait_for("MEDIUM")
            for path in files:
                path.rename(path.with_suffix(".log"))
            final = wait_for("CRITICAL")
            self.assertEqual(first["id"], final["id"])
            self.assertEqual(len(final["paths"]), 10)
            self.assertEqual(final["previous"]["level"], "MEDIUM")
        finally:
            proc.terminate()
            proc.wait(timeout=5)
            proc.stdout.close()
