"""SQLite definitions and at-most-once occurrence claims for a single owner."""
import json
from contextlib import closing
from dataclasses import asdict
from datetime import datetime, timedelta
from src.core.audit import AuditEvent, new_correlation_id, valid_id
from src.core.automation_rule import Rule, Trigger, Condition
from src.core.scheduler import Schedule, ScheduleStateError, occurrence_subject, utc


def stamp(value):
    return utc(value).isoformat() if value is not None else None


def instant(value):
    return utc(datetime.fromisoformat(value)) if value is not None else None


class AutomationStore:
    def __init__(self, state_store):
        self.store = state_store

    def add_rule(self, rule):
        if not isinstance(rule, Rule):
            raise ValueError("Expected Rule")
        with closing(self.store.connect()) as db, db:
            db.execute("INSERT INTO automation_rules VALUES (?, ?)",
                       (rule.rule_id, json.dumps(asdict(rule))))

    def seed_demo(self, rule, schedule):
        """Insert both demo definitions atomically; never overwrite existing IDs."""
        if not isinstance(rule, Rule) or not isinstance(schedule, Schedule):
            raise ValueError("Invalid definitions")
        data = asdict(schedule)
        data["first"] = stamp(schedule.first)
        data["interval"] = (schedule.interval // timedelta(microseconds=1)
                            if schedule.interval is not None else None)
        with closing(self.store.connect()) as db, db:
            db.execute("INSERT INTO automation_rules VALUES (?, ?)",
                       (rule.rule_id, json.dumps(asdict(rule))))
            db.execute("INSERT INTO schedules VALUES (?, ?, ?)",
                       (schedule.schedule_id, json.dumps(data), stamp(schedule.first)))

    def rules(self):
        with closing(self.store.connect()) as db:
            rows = db.execute("SELECT rule_id, definition FROM automation_rules ORDER BY rowid").fetchall()
        result = []
        for key, raw in rows:
            data = json.loads(raw)
            data["trigger"] = Trigger(**data["trigger"])
            data["conditions"] = tuple(Condition(**c) for c in data["conditions"])
            rule = Rule(**data)
            if rule.rule_id != key:
                raise ValueError("Rule identity mismatch")
            result.append(rule)
        return result

    def add_schedule(self, schedule):
        if not isinstance(schedule, Schedule):
            raise ValueError("Expected Schedule")
        data = asdict(schedule)
        data["first"] = stamp(schedule.first)
        data["interval"] = (schedule.interval // timedelta(microseconds=1)
                            if schedule.interval is not None else None)
        with closing(self.store.connect()) as db, db:
            db.execute("INSERT INTO schedules VALUES (?, ?, ?)",
                       (schedule.schedule_id, json.dumps(data), stamp(schedule.first)))

    def schedules(self):
        with closing(self.store.connect()) as db:
            rows = db.execute("SELECT schedule_id, definition, next_due FROM schedules ORDER BY rowid").fetchall()
        result = []
        for key, raw, due in rows:
            data = json.loads(raw)
            data["first"] = instant(data["first"])
            interval = data["interval"]
            if interval is not None and type(interval) is not int:
                raise ValueError("Invalid interval")
            data["interval"] = timedelta(microseconds=interval) if interval is not None else None
            data["conditions"] = tuple(Condition(**c) for c in data["conditions"])
            schedule = Schedule(**data)
            next_due = instant(due)
            if schedule.schedule_id != key:
                raise ValueError("Schedule identity mismatch")
            if next_due is not None:
                if next_due < schedule.first or (schedule.interval is None and next_due != schedule.first):
                    raise ValueError("Invalid next occurrence")
                if schedule.interval is not None and (next_due - schedule.first) % schedule.interval:
                    raise ValueError("Invalid recurrence alignment")
            elif schedule.interval is not None:
                raise ValueError("Recurring schedule missing next occurrence")
            result.append((schedule, next_due))
        return result

    def claim(self, schedule_id, due, next_due, audit_event=None):
        """Advance cursor and reserve occurrence atomically before execution."""
        with closing(self.store.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            changed = db.execute("UPDATE schedules SET next_due=? WHERE schedule_id=? AND next_due=?",
                                 (stamp(next_due), schedule_id, stamp(due))).rowcount
            if not changed:
                raise ScheduleStateError("Schedule cursor changed; restart required")
            event = audit_event or AuditEvent("schedule.claim", "claimed", new_correlation_id(), "schedule",
                                              subject=occurrence_subject(schedule_id, due))
            db.execute("INSERT INTO schedule_occurrences VALUES (?, ?, 'claimed', ?)",
                       (schedule_id, stamp(due), event.correlation_id))
            self.store.audit.write(db, (event,))

    def finish(self, schedule_id, due, status, audit_event=None):
        if status not in ("applied", "failed", "execution_failed", "uncertain", "partial_failure", "condition_skipped",
                          "conflict_suppressed", "override_suppressed", "coalesced"):
            raise ValueError("Invalid occurrence status")
        with closing(self.store.connect()) as db, db:
            row = db.execute("SELECT correlation_id FROM schedule_occurrences WHERE schedule_id=? AND due=?",
                             (schedule_id, stamp(due))).fetchone()
            if row is None or not valid_id(row[0]):
                raise ScheduleStateError("Occurrence correlation not found")
            event = audit_event or AuditEvent("schedule.result", status, row[0], "schedule",
                                              subject=occurrence_subject(schedule_id, due))
            if event.correlation_id != row[0]:
                raise ScheduleStateError("Occurrence correlation changed")
            changed = db.execute("UPDATE schedule_occurrences SET status=? WHERE schedule_id=? AND due=? AND status='claimed'",
                                 (status, schedule_id, stamp(due))).rowcount
            if not changed:
                raise ScheduleStateError("Occurrence not claimed")
            self.store.audit.write(db, (event,))

    def incomplete_claims(self, schedules):
        """Inspect claimed occurrences without altering their cursors or replaying them."""
        definitions = {schedule.schedule_id: (schedule, next_due) for schedule, next_due in schedules}
        with closing(self.store.connect()) as db:
            rows = db.execute("SELECT schedule_id, due, correlation_id FROM schedule_occurrences "
                              "WHERE status='claimed' ORDER BY rowid").fetchall()
        result = []
        events = []
        for schedule_id, raw_due, correlation_id in rows:
            if schedule_id not in definitions:
                raise ValueError("Incomplete occurrence has no schedule definition")
            schedule, next_due = definitions[schedule_id]
            due = instant(raw_due)
            if due is None or stamp(due) != raw_due or due < schedule.first or not valid_id(correlation_id):
                raise ValueError("Invalid incomplete schedule occurrence")
            if schedule.interval is None:
                if due != schedule.first or next_due is not None:
                    raise ValueError("Unconsumed incomplete one-shot occurrence")
            elif next_due is None or due >= next_due or (due - schedule.first) % schedule.interval:
                raise ValueError("Unconsumed incomplete recurring occurrence")
            result.append((schedule_id, due))
            events.append(AuditEvent("schedule.interrupted", "interrupted", correlation_id, "schedule",
                                     subject=occurrence_subject(schedule_id, due)))
        if events:
            self.store.record_audit(events)
        return tuple(result)

    def history(self):
        with closing(self.store.connect()) as db:
            return db.execute("SELECT schedule_id, due, status FROM schedule_occurrences ORDER BY rowid").fetchall()
