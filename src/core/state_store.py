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
            if version not in (0, 1, 2):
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
                db.execute("PRAGMA user_version = 2")

    def connect(self):
        return sqlite3.connect(self.path, timeout=2)

    def load(self):
        with closing(self.connect()) as db:
            return [(kind, json.loads(snapshot)) for kind, snapshot in
                    db.execute("SELECT kind, snapshot FROM devices ORDER BY device_id")]

    def record(self, devices, action: str, ok: bool):
        """Commit snapshots and history together, or roll back both."""
        rows = [(d.device_id, type(d).__name__, json.dumps(d.status()))
                for d in devices]
        with closing(self.connect()) as db, db:
            db.execute("DELETE FROM devices")
            db.executemany("INSERT INTO devices VALUES (?, ?, ?)", rows)
            db.execute("INSERT INTO command_history(timestamp, action, ok) VALUES (?, ?, ?)",
                       (datetime.now(timezone.utc).isoformat(), action, int(ok)))

    def history(self):
        with closing(self.connect()) as db:
            return db.execute("SELECT timestamp, action, ok FROM command_history ORDER BY id").fetchall()
