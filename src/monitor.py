"""Keep integrity verdicts, raw changes and behavioral incidents separate."""
import copy
import sqlite3
import threading
import time

from . import integrity, storage
from .behavior import RULES, Window, demo_cases
from .dashboard import read_events


class Monitor:
    def __init__(self, root, interval=0.5):
        self.folder = root / "monitored"
        self.trusted = integrity.load(root)
        self.db = root / "runtime/vigil.db"
        storage.initialize(self.db)
        self.interval = interval
        self.window = Window()
        self.examples = demo_cases()
        self.lock = threading.Lock()
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self._run, name="vigil-scan", daemon=True)
        self.error = ""
        self.previous = integrity.scan(self.folder)
        # Startup differences are undated. Never count them as a live burst.
        checks = [(kind, name, "") for kind, name in integrity.compare(self.trusted, self.previous)]
        storage.record(self.db, checks, [])

    def tick(self):
        current = integrity.scan(self.folder)
        actions = list(integrity.changes(self.previous, current))
        with self.lock:
            if actions:
                events, updates = [], []
                # Roll back rule state too if the SQLite write fails.
                candidate = copy.deepcopy(self.window)
                now = time.monotonic()
                for kind, name, dest in actions:
                    events.append((kind, name, dest))
                    incident = candidate.add(now, kind.lower(), name, dest)
                    if incident:
                        updates.append(incident)
                    if kind != "DELETED":
                        target = dest or name
                        check = integrity.verdict(self.trusted, target, current[target])
                        events.append((check, target, ""))
                storage.record(self.db, events, updates)
                self.window = candidate
                for item in updates:
                    print("[BEHAVIOR] {} · {} · {} paths".format(
                        item["level"], item["name"], item["count"]), flush=True)
            else:
                self.window.expire(time.monotonic())
            self.previous = current
            self.error = ""
        return actions

    def _run(self):
        while not self.stop.wait(self.interval):
            try:
                self.tick()
            except (OSError, ValueError, sqlite3.Error) as exc:
                message = f"Incomplete scan ({type(exc).__name__}) · retrying"
                with self.lock:
                    if self.error != message:
                        print(message, flush=True)
                    self.error = message

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *_):
        self.stop.set()
        self.thread.join()

    def payload(self):
        with self.lock:
            result = read_events(self.db)
            ok = self.thread.is_alive() and not self.error
            label = self.error or ("Monitor online" if ok else "Monitor stopped")
            result["watch"] = dict(ok=ok, label=f"{label} · SHA-256 · Polling {self.interval:g} s")
            result["behavior"] = dict(counts=self.window.counts(time.monotonic()),
                                      history=storage.history(self.db),
                                      examples=self.examples, rules=RULES)
            return result
