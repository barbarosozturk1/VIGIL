"""Rolling detection rules and isolated in-memory examples."""
import heapq
import secrets
from pathlib import Path

WINDOW = 10.0
# These are review thresholds for a small lab. They are not attack probabilities.
RULES = {
    "modified": (10, "MEDIUM", "Batch modification"),
    "deleted": (25, "HIGH", "Batch removal"),
    "renamed": (10, "CRITICAL", "Modifications with extension changes"),
}


class Window:
    """Each path keeps its most recent time. Active interval: (now - 10, now]."""

    def __init__(self):
        self.recent = {key: {} for key in RULES}
        self.expirations = []
        self.destinations = {}
        self.active = set()
        self.pending = None  # (original paths, earliest write, incident key, initial span)

    def expire(self, now):
        if self.pending and self.pending[1] <= now - WINDOW:
            self.pending = None
        # The earlier write in a write+rename pair determines its expiry.
        # A heap handles pairs arriving in a different order to their writes.
        while self.expirations and self.expirations[0][0] <= now - WINDOW:
            stamp, rule, path = heapq.heappop(self.expirations)
            paths = self.recent[rule]
            if paths.get(path) != stamp:
                continue  # A newer write refreshed this path.
            del paths[path]
            if rule == "renamed":
                self.destinations.pop(path, None)
            if len(paths) < RULES[rule][0]:
                self.active.discard(rule)

    def add(self, now, kind, path, dest=""):
        """Process one raw file notification in arrival order, returning an incident update or None."""
        self.expire(now)
        if kind == "modified" or kind == "deleted":
            rule, stamp = kind, now
        elif kind == "moved" and dest and Path(path).suffix.casefold() != Path(dest).suffix.casefold():
            # Only pair a rename with a prior write to that SAME source path.
            # Use the write time to expire the pair when either half leaves the window.
            stamp = self.recent["modified"].get(path)
            if stamp is None:
                return None
            rule = "renamed"
            self.destinations[path] = dest
        else:
            return None

        paths = self.recent[rule]
        paths[path] = stamp
        heapq.heappush(self.expirations, (stamp, rule, path))
        limit, level, name = RULES[rule]
        if len(paths) < limit or rule in self.active:
            return None

        # One alert when this rule crosses its threshold. Rearm below the limit.
        self.active.add(rule)
        evidence = [p + " → " + self.destinations[p] if rule == "renamed" else p for p in paths]
        earliest = min(paths.values())
        span = round(now - earliest, 3)
        key = secrets.token_hex(16)
        previous = None
        if rule == "modified":
            self.pending = (frozenset(paths), earliest, key, span)
        elif rule == "renamed" and self.pending and self.pending[0] == paths.keys():
            # Same ten source paths within the original window. Keep the first ID.
            originals, _, key, initial_span = self.pending
            previous = dict(level="MEDIUM", paths=sorted(originals), span=initial_span)
            self.pending = None
        return dict(key=key, rule=rule, name=name, level=level, count=len(paths),
                    span=span, paths=evidence, previous=previous)

    def counts(self, now):
        self.expire(now)
        return {key: len(paths) for key, paths in self.recent.items()}


def demo_cases():
    """Feed the very same detector synthetic timestamps and paths in memory."""
    cases = []
    for title, mode, n in [("10 saves of one file", "repeat", 10),
                           ("10 different files", "modified", 10),
                           ("10 files over 18 s", "slow", 10),
                           ("25 removals", "deleted", 25),
                           ("10 writes then renames", "renamed", 10)]:
        engine = Window()
        alerts = {}
        for i in range(n):
            path = "demo/report-{:02}.txt".format(1 if mode == "repeat" else i+1)
            stamp = i * (2.0 if mode == "slow" else 0.25)
            kind = "deleted" if mode == "deleted" else "modified"
            alert = engine.add(stamp, kind, path)
            if alert:
                alerts[alert["key"]] = alert
            if mode == "renamed":
                alert = engine.add(stamp + 0.1, "moved", path, path[:-4] + ".log")
                if alert:
                    alerts[alert["key"]] = alert
        cases.append(dict(title=title, alerts=list(alerts.values()), counts=engine.counts(stamp + 0.1)))
    return cases
