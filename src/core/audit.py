"""Structured local audit records and deterministic SQLite retention."""
import hashlib
import hmac
import re
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from uuid import uuid4


EVENT_TYPES = frozenset({"command.result", "operation.intent", "operation.interrupted",
                         "rule.result", "schedule.claim", "schedule.result", "schedule.interrupted",
                         "override.lifecycle", "recovery.result"})
OUTCOMES = frozenset({"verified", "acknowledged", "rejected", "permission_denied", "safety_denied",
                      "execution_failed", "uncertain", "conflict_suppressed", "override_suppressed",
                      "coalesced", "condition_skipped", "aborted", "limit_suppressed", "applied",
                      "failed", "partial_failure", "storage_failed", "started", "claimed", "interrupted",
                      "activated", "cancelled", "expired", "recovered", "no_pending", "recovery_blocked"})
ORIGINS = frozenset({"manual", "schedule", "automation", "system", "unknown"})
ACTIONS = frozenset({"invalid", "power", "brightness", "volume", "mute", "relative_volume",
                     "powered", "muted", "help", "list", "exit", "status", "recover", "recover_virtual",
                     "override.activate", "override.cancel"})
BUILTIN_DEVICE_IDS = frozenset({"demo-tv", "demo-light"})
MAX_AUDIT_ROWS = 10_000
AUDIT_AGE = timedelta(days=30)
MAX_READ_ROWS = 200


class AuditWriteError(sqlite3.DatabaseError):
    """Required audit or retention evidence could not be recorded."""


def new_correlation_id():
    return uuid4().hex


def valid_id(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{32}", value) is not None


def valid_device_alias(value):
    return isinstance(value, str) and (value in BUILTIN_DEVICE_IDS or
                                      re.fullmatch(r"device-[0-9a-f]{32}", value) is not None)


def stamp(value):
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise ValueError("Audit clock requires a timezone-aware instant")
    return value.astimezone(timezone.utc).isoformat(timespec="microseconds")


@dataclass(frozen=True)
class AuditEvent:
    event_type: str
    outcome: str
    correlation_id: str
    origin: str
    action: str | None = None
    device_id: str | None = None
    operation_id: str | None = None
    subject: str | None = None

    def validate_codes(self):
        if (self.event_type not in EVENT_TYPES or self.outcome not in OUTCOMES or self.origin not in ORIGINS
                or (self.action is not None and self.action not in ACTIONS)
                or not valid_id(self.correlation_id)
                or (self.operation_id is not None and not valid_id(self.operation_id))):
            raise ValueError("Invalid structured audit event")


class AuditJournal:
    def __init__(self, clock=lambda: datetime.now(timezone.utc)):
        self.clock = clock

    @staticmethod
    def migrate(db):
        db.execute("CREATE TABLE audit_identity (id INTEGER PRIMARY KEY CHECK(id=1), salt BLOB NOT NULL)")
        db.execute("INSERT INTO audit_identity VALUES (1, randomblob(32))")
        db.execute("""CREATE TABLE audit_events (
            id INTEGER PRIMARY KEY, timestamp TEXT NOT NULL, event_type TEXT NOT NULL,
            outcome TEXT NOT NULL, correlation_id TEXT NOT NULL, origin TEXT NOT NULL,
            action TEXT, device_id TEXT, operation_id TEXT, subject_id TEXT)""")
        db.execute("CREATE INDEX audit_events_timestamp ON audit_events(timestamp)")
        db.execute("CREATE INDEX audit_events_correlation ON audit_events(correlation_id)")

    @staticmethod
    def _salt(db):
        row = db.execute("SELECT salt FROM audit_identity WHERE id=1").fetchone()
        if row is None or not isinstance(row[0], bytes) or len(row[0]) != 32:
            raise ValueError("Invalid audit identity")
        return row[0]

    @staticmethod
    def _opaque(salt, kind, value):
        return kind + "-" + hmac.new(salt, (kind + "\0" + value).encode(), hashlib.sha256).hexdigest()[:32]

    @classmethod
    def device_alias(cls, salt, device_id):
        return device_id if device_id in BUILTIN_DEVICE_IDS else cls._opaque(salt, "device", device_id)

    def _prune(self, db, now):
        db.execute("DELETE FROM audit_events WHERE timestamp < ?", (stamp(now - AUDIT_AGE),))
        db.execute("DELETE FROM audit_events WHERE id <= (SELECT id FROM audit_events "
                   "ORDER BY id DESC LIMIT 1 OFFSET ?)", (MAX_AUDIT_ROWS,))

    @classmethod
    def _insert(cls, db, salt, timestamp, event):
        event.validate_codes()
        device = cls.device_alias(salt, event.device_id) if event.device_id is not None else None
        subject = cls._opaque(salt, "subject", event.subject) if event.subject is not None else None
        db.execute("""INSERT INTO audit_events(timestamp, event_type, outcome, correlation_id,
            origin, action, device_id, operation_id, subject_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                   (timestamp, event.event_type, event.outcome, event.correlation_id, event.origin,
                    event.action, device, event.operation_id, subject))

    def migrate_override_history(self, db):
        """Import legacy lifecycle records without exposing their original device IDs."""
        salt = self._salt(db)
        rows = db.execute("SELECT timestamp, device_id, property, kind FROM override_events ORDER BY id").fetchall()
        for timestamp, device_id, field, kind in rows:
            if (kind not in ("activated", "cancelled", "expired") or field not in ("powered", "muted", "volume", "brightness")
                    or not isinstance(device_id, str) or not isinstance(timestamp, str)):
                raise ValueError("Invalid legacy override audit record")
            event = AuditEvent("override.lifecycle", kind, new_correlation_id(),
                               "system" if kind == "expired" else "manual", field, device_id)
            self._insert(db, salt, stamp(datetime.fromisoformat(timestamp)), event)
        db.execute("DROP TABLE override_events")

    def write(self, db, events=()):
        """Append and prune inside the caller's transaction, including startup pruning."""
        try:
            now = self.clock()
            timestamp = stamp(now)
            salt = self._salt(db)
            for event in events:
                self._insert(db, salt, timestamp, event)
            self._prune(db, now)
        except (sqlite3.Error, ValueError, TypeError, OverflowError) as error:
            raise AuditWriteError("Could not record or retain required audit evidence") from error


def inspect_rows(db, *, limit=50, device=None, origin=None, outcome=None, correlation_id=None, since=None):
    """Read at most 200 validated records with allowlisted filters and no database writes."""
    if (type(limit) is not int or not 1 <= limit <= MAX_READ_ROWS
            or (device is not None and not valid_device_alias(device))
            or (origin is not None and origin not in ORIGINS)
            or (outcome is not None and outcome not in OUTCOMES)
            or (correlation_id is not None and not valid_id(correlation_id))):
        raise ValueError("Invalid audit filters")
    filters = (("device_id = ?", device), ("origin = ?", origin), ("outcome = ?", outcome),
               ("correlation_id = ?", correlation_id), ("timestamp >= ?", stamp(since) if since else None))
    selected = [(clause, value) for clause, value in filters if value is not None]
    where = " WHERE " + " AND ".join(clause for clause, _ in selected) if selected else ""
    values = [value for _, value in selected]
    names = ("timestamp", "event_type", "outcome", "correlation_id", "origin", "action", "device_id",
             "operation_id", "subject_id")
    rows = db.execute("SELECT " + ", ".join(names) + " FROM audit_events" + where + " ORDER BY id DESC LIMIT ?",
                      (*values, limit)).fetchall()
    result = []
    for timestamp, event_type, status, correlation, source, action, device_id, operation_id, subject in rows:
        AuditEvent(event_type, status, correlation, source, action, operation_id=operation_id).validate_codes()
        if (not isinstance(timestamp, str) or stamp(datetime.fromisoformat(timestamp)) != timestamp
                or (device_id is not None and not valid_device_alias(device_id))
                or (subject is not None and (not isinstance(subject, str)
                                             or re.fullmatch(r"subject-[0-9a-f]{32}", subject) is None))):
            raise ValueError("Malformed stored audit record")
        result.append(dict(zip(names, (timestamp, event_type, status, correlation, source, action,
                                       device_id, operation_id, subject), strict=True)))
    return result
