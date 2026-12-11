"""Local SQLite storage for virtual device snapshots and sanitized command history."""
import json
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path


class StateStore:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version not in (0, 1, 2, 3):
                raise sqlite3.DatabaseError("Unsupported database schema version")
            db.execute("""CREATE TABLE IF NOT EXISTS devices (
                device_id TEXT PRIMARY KEY, kind TEXT NOT NULL,
                snapshot TEXT NOT NULL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS command_history (
                id INTEGER PRIMARY KEY, timestamp TEXT NOT NULL,
                action TEXT NOT NULL, ok INTEGER NOT NULL CHECK(ok IN (0,1)))""")
            if version < 2:
                db.execute("""CREATE TABLE automation_rules (
                    rule_id TEXT PRIMARY KEY, definition TEXT NOT NULL)""")
                db.execute("""CREATE TABLE schedules (
                    schedule_id TEXT PRIMARY KEY, definition TEXT NOT NULL,
                    next_due TEXT)""")
                db.execute("""CREATE TABLE schedule_occurrences (
                    schedule_id TEXT NOT NULL, due TEXT NOT NULL,
                    status TEXT NOT NULL, PRIMARY KEY(schedule_id, due))""")
            if version < 3:
                db.execute("""CREATE TABLE manual_overrides (
                    device_id TEXT NOT NULL, property TEXT NOT NULL, started_at TEXT NOT NULL,
                    seconds INTEGER NOT NULL, PRIMARY KEY(device_id, property))""")
                db.execute("""CREATE TABLE override_events (
                    id INTEGER PRIMARY KEY, timestamp TEXT NOT NULL, device_id TEXT NOT NULL,
                    property TEXT NOT NULL, kind TEXT NOT NULL)""")
                db.execute("PRAGMA user_version = 3")

    def connect(self):
        return sqlite3.connect(self.path, timeout=2)

    def load(self):
        with closing(self.connect()) as db:
            return [(kind, json.loads(snapshot)) for kind, snapshot in
                    db.execute("SELECT kind, snapshot FROM devices ORDER BY device_id")]

    def record(self, devices, action: str, ok: bool, *, override_event=None):
        """Commit snapshots, history and an optional override event together."""
        if override_event is not None and not ok:
            raise ValueError("Override changes require a successful command")
        rows = [(d.device_id, type(d).__name__, json.dumps(d.status()))
                for d in devices]
        with closing(self.connect()) as db, db:
            db.execute("DELETE FROM devices")
            db.executemany("INSERT INTO devices VALUES (?, ?, ?)", rows)
            db.execute("INSERT INTO command_history(timestamp, action, ok) VALUES (?, ?, ?)",
                       (datetime.now(timezone.utc).isoformat(), action, int(ok)))
            if override_event is not None:
                self._write_override_events(db, (override_event,))

    def load_overrides(self):
        with closing(self.connect()) as db:
            return db.execute("SELECT device_id, property, started_at, seconds FROM manual_overrides "
                              "ORDER BY device_id, property").fetchall()

    def record_override_events(self, events):
        with closing(self.connect()) as db, db:
            self._write_override_events(db, events)

    @staticmethod
    def _write_override_events(db, events):
        for event in events:
            override = event.override
            if event.kind == "activated":
                db.execute("""INSERT INTO manual_overrides VALUES (?, ?, ?, ?)
                    ON CONFLICT(device_id, property) DO UPDATE SET
                    started_at=excluded.started_at, seconds=excluded.seconds""",
                           (*override.key, override.started_at.isoformat(), override.seconds))
            else:
                changed = db.execute("DELETE FROM manual_overrides WHERE device_id=? AND property=? "
                                     "AND started_at=? AND seconds=?",
                                     (*override.key, override.started_at.isoformat(), override.seconds))
                if changed.rowcount != 1:
                    raise sqlite3.DatabaseError("Override changed outside the session")
            db.execute("INSERT INTO override_events(timestamp, device_id, property, kind) VALUES (?, ?, ?, ?)",
                       (event.timestamp.isoformat(), *override.key, event.kind))
        db.execute("DELETE FROM override_events WHERE id <= (SELECT MAX(id) - 1024 FROM override_events)")

    def override_history(self):
        with closing(self.connect()) as db:
            return db.execute("SELECT timestamp, device_id, property, kind FROM override_events "
                              "ORDER BY id").fetchall()

    def history(self):
        with closing(self.connect()) as db:
            return db.execute("SELECT timestamp, action, ok FROM command_history ORDER BY id").fetchall()
