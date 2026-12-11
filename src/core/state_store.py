"""Local SQLite storage for virtual device snapshots and sanitized command history."""
import json
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from src.core.audit import AuditEvent, AuditJournal, new_correlation_id


class StateStore:
    def __init__(self, path: Path, *, audit_clock=None):
        self.path = Path(path)
        self.audit = AuditJournal() if audit_clock is None else AuditJournal(audit_clock)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version not in (0, 1, 2, 3, 4, 5):
                raise sqlite3.DatabaseError("Unsupported database schema version")
            self._verify_schema_tables(db, version)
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
            if version < 4:
                db.execute("""CREATE TABLE operation_intents (
                    operation_id TEXT PRIMARY KEY NOT NULL, started_at TEXT NOT NULL,
                    device_id TEXT NOT NULL, origin TEXT NOT NULL, action TEXT NOT NULL,
                    status TEXT NOT NULL, finished_at TEXT)""")
            if version < 5:
                self.audit.migrate(db)
                db.execute("ALTER TABLE operation_intents ADD COLUMN correlation_id TEXT")
                db.execute("UPDATE operation_intents SET correlation_id=operation_id")
                db.execute("ALTER TABLE schedule_occurrences ADD COLUMN correlation_id TEXT")
                db.execute("UPDATE schedule_occurrences SET correlation_id=lower(hex(randomblob(16)))")
                if version >= 3:
                    self.audit.migrate_override_history(db)
                db.execute("PRAGMA user_version = 5")
            self.audit.write(db)

    @staticmethod
    def _verify_schema_tables(db, version):
        tables = {name for (name,) in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        introduced = (
            {"devices", "command_history"},
            {"automation_rules", "schedules", "schedule_occurrences"},
            {"manual_overrides"},
            {"operation_intents"},
            {"audit_identity", "audit_events"},
        )
        if (any(not required <= tables for required in introduced[:version])
                or (3 <= version < 5 and "override_events" not in tables)):
            raise sqlite3.DatabaseError("Required virtual database table is missing")

    def connect(self):
        return sqlite3.connect(self.path, timeout=2)

    def load(self):
        with closing(self.connect()) as db:
            rows = db.execute("SELECT device_id, kind, snapshot FROM devices ORDER BY device_id").fetchall()
        result = []
        for device_id, kind, snapshot in rows:
            state = json.loads(snapshot)
            if not isinstance(state, dict) or state.get("device_id") != device_id:
                raise ValueError("Saved device identity mismatch")
            result.append((kind, state))
        return result

    @staticmethod
    def _device_rows(devices):
        return [(d.device_id, type(d).__name__, json.dumps(d.status())) for d in devices]

    def verify_integrity(self):
        with closing(self.connect()) as db:
            if db.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
                raise sqlite3.DatabaseError("Virtual database integrity check failed")

    def begin_operation(self, intent, devices):
        """Commit a pending intent before invoking a virtual device setter."""
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM devices LIMIT 1").fetchone() is None:
                # Establish the initial simulated baseline even if the first command is interrupted.
                db.executemany("INSERT INTO devices VALUES (?, ?, ?)", self._device_rows(devices))
            if db.execute("SELECT 1 FROM devices WHERE device_id=?", (intent.device_id,)).fetchone() is None:
                raise sqlite3.DatabaseError("Missing committed device snapshot")
            db.execute("INSERT INTO operation_intents VALUES (?, ?, ?, ?, ?, 'pending', NULL, ?)",
                       (intent.operation_id, intent.started_at, intent.device_id, intent.origin, intent.action,
                        intent.correlation_id))
            self.audit.write(db, (AuditEvent("operation.intent", "started", intent.correlation_id,
                                             intent.origin, intent.action, intent.device_id, intent.operation_id),))

    def operation_rows(self):
        with closing(self.connect()) as db:
            return db.execute("SELECT operation_id, started_at, device_id, origin, action, status, finished_at, correlation_id "
                              "FROM operation_intents ORDER BY rowid").fetchall()

    @staticmethod
    def _finish_operations(db, operation_ids, status):
        now = datetime.now(timezone.utc).isoformat()
        for operation_id in operation_ids:
            changed = db.execute("UPDATE operation_intents SET status=?, finished_at=? "
                                 "WHERE operation_id=? AND status='pending'",
                                 (status, now, operation_id)).rowcount
            if changed != 1:
                raise sqlite3.DatabaseError("Missing pending virtual operation")
        db.execute("DELETE FROM operation_intents WHERE status<>'pending' AND rowid IN "
                   "(SELECT rowid FROM operation_intents WHERE status<>'pending' "
                   "ORDER BY rowid DESC LIMIT -1 OFFSET 2048)")

    def recover_operations(self, operation_ids, audit_events):
        with closing(self.connect()) as db, db:
            self._finish_operations(db, operation_ids, "recovered")
            self.audit.write(db, audit_events)

    def record(self, devices, action: str, ok: bool, *, override_event=None, operation_id=None, audit_event=None):
        """Commit snapshots, history, override changes and operation outcome together."""
        if override_event is not None and not ok:
            raise ValueError("Override changes require a successful command")
        rows = self._device_rows(devices)
        with closing(self.connect()) as db, db:
            db.execute("DELETE FROM devices")
            db.executemany("INSERT INTO devices VALUES (?, ?, ?)", rows)
            db.execute("INSERT INTO command_history(timestamp, action, ok) VALUES (?, ?, ?)",
                       (datetime.now(timezone.utc).isoformat(), action, int(ok)))
            if override_event is not None:
                self._apply_override_events(db, (override_event,))
            if operation_id is not None:
                self._finish_operations(db, (operation_id,), "verified" if ok else "failed")
            audit_events = [audit_event] if audit_event is not None else []
            if override_event is not None:
                correlation = audit_event.correlation_id if audit_event else new_correlation_id()
                audit_events.append(self._override_audit(override_event, correlation, "manual", operation_id))
            if audit_events:
                self.audit.write(db, audit_events)

    def load_overrides(self):
        with closing(self.connect()) as db:
            return db.execute("SELECT device_id, property, started_at, seconds FROM manual_overrides "
                              "ORDER BY device_id, property").fetchall()

    def record_override_events(self, events, correlation_id=None, origin="system"):
        with closing(self.connect()) as db, db:
            self._apply_override_events(db, events)
            correlation = correlation_id or new_correlation_id()
            self.audit.write(db, (self._override_audit(event, correlation, origin) for event in events))

    def record_audit(self, events):
        with closing(self.connect()) as db, db:
            self.audit.write(db, events)

    @staticmethod
    def _override_audit(event, correlation_id, origin, operation_id=None):
        return AuditEvent("override.lifecycle", event.kind, correlation_id, origin,
                          event.override.field, event.override.device_id, operation_id)

    @staticmethod
    def _apply_override_events(db, events):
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

    def override_history(self):
        with closing(self.connect()) as db:
            return db.execute("SELECT timestamp, device_id, action, outcome FROM audit_events "
                              "WHERE event_type='override.lifecycle' ORDER BY id").fetchall()

    def history(self):
        with closing(self.connect()) as db:
            return db.execute("SELECT timestamp, action, ok FROM command_history ORDER BY id").fetchall()
