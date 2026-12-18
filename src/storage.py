"""Write each scan and its incident updates as a single SQLite transaction."""
import json
import sqlite3
import time
from contextlib import closing
from datetime import datetime, timezone

from .risk import calculate_risk


def initialize(db):
    if db.is_symlink():
        raise ValueError("The database cannot be a symbolic link.")
    with closing(sqlite3.connect(db)) as con, con:
        con.executescript("""
            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY, timestamp TEXT NOT NULL,
                event_type TEXT NOT NULL, file_path TEXT NOT NULL,
                risk_score INTEGER NOT NULL, risk_level TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS incidents (
                id INTEGER PRIMARY KEY, incident_key TEXT UNIQUE NOT NULL,
                opened REAL NOT NULL, seen REAL NOT NULL, evidence TEXT NOT NULL
            );
        """)


def record(db, events, alerts):
    now = time.time()
    stamp = datetime.fromtimestamp(now, timezone.utc).isoformat(timespec="milliseconds")
    rows = []
    for kind, name, dest in events:
        path = f"{name} → {dest}" if dest else name
        score, level = calculate_risk(kind, dest or name)
        rows.append((stamp, kind, path, score, level))
    with closing(sqlite3.connect(db, timeout=2)) as con, con:
        con.executemany("""
            INSERT INTO events(timestamp, event_type, file_path, risk_score, risk_level)
            VALUES (?, ?, ?, ?, ?)
        """, rows)
        con.executemany("""
            INSERT INTO incidents(incident_key, opened, seen, evidence) VALUES (?, ?, ?, ?)
            ON CONFLICT(incident_key) DO UPDATE SET seen=excluded.seen, evidence=excluded.evidence
        """, [(a["key"], now, now, json.dumps(a)) for a in alerts])


def history(db):
    with closing(sqlite3.connect(db.resolve().as_uri()+"?mode=ro", uri=True)) as con:
        rows = con.execute("""
            SELECT id, opened, seen, evidence FROM incidents
            ORDER BY seen DESC, id DESC LIMIT 20
        """)
        return [dict(json.loads(data), id=key, opened=opened, seen=seen)
                for key, opened, seen, data in rows]
