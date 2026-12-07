"""Single-owner polling scheduler; UTC instants, no background device writes."""
import sqlite3
from src.core.permissions import CommandOrigin
from dataclasses import dataclass
from datetime import datetime, timezone, timedelta
from src.core.command_parser import parse_command
from src.core.automation_rule import Condition
from src.core.condition_evaluator import conditions_match


def utc(value):
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise ValueError("Timezone-aware datetime required")
    return value.astimezone(timezone.utc)


@dataclass(frozen=True)
class Schedule:
    schedule_id: str
    first: datetime
    action: str
    interval: timedelta | None = None
    conditions: tuple[Condition, ...] = ()

    def __post_init__(self):
        if not isinstance(self.schedule_id, str) or not self.schedule_id:
            raise ValueError("Schedule ID required")
        object.__setattr__(self, "first", utc(self.first))
        if self.interval is not None and (
                not isinstance(self.interval, timedelta) or self.interval < timedelta(seconds=1)):
            raise ValueError("Interval must be at least one second")
        if parse_command(self.action).action not in ("power", "volume", "mute", "brightness"):
            raise ValueError("Scheduled action must change a device")
        if not isinstance(self.conditions, tuple) or not all(
                isinstance(c, Condition) for c in self.conditions):
            raise ValueError("Invalid conditions")


@dataclass(frozen=True)
class ScheduledOutcome:
    schedule_id: str
    status: str


class Scheduler:
    def __init__(self, engine, schedules, clock=lambda: datetime.now(timezone.utc), store=None):
        self.engine = engine
        self.clock = clock
        self.schedules = tuple(schedules)
        if not all(isinstance(s, Schedule) for s in self.schedules):
            raise ValueError("Expected schedules")
        if len({s.schedule_id for s in self.schedules}) != len(self.schedules):
            raise ValueError("Duplicate schedule ID")
        self.next_due = {s.schedule_id: s.first for s in self.schedules}
        self.store = store
        if store is not None:
            saved = store.schedules()
            if tuple(s for s, _ in saved) != self.schedules:
                raise ValueError("Schedule definitions do not match storage")
            self.next_due = {s.schedule_id: due for s, due in saved if due is not None}
        self.stopped = False
        self.active = False

    def tick(self):
        if self.active:
            raise RuntimeError("Nested scheduler tick")
        if self.stopped:
            return []
        self.active = True
        try:
            now = utc(self.clock())
            outcomes = []
            for s in self.schedules:
                due = self.next_due.get(s.schedule_id)
                if due is None or now < due:
                    continue
                # Consume before execution: no retries or backlog bursts.
                next_due = None if s.interval is None else due + s.interval * (
                    (now - due) // s.interval + 1)
                if self.store is not None:
                    try:
                        self.store.claim(s.schedule_id, due, next_due)
                    except (sqlite3.Error, OSError, ValueError):
                        self.stopped = True
                        outcomes.append(ScheduledOutcome(s.schedule_id, "storage_failed"))
                        break
                if next_due is None:
                    del self.next_due[s.schedule_id]
                else:
                    self.next_due[s.schedule_id] = next_due
                if not conditions_match(s.conditions, self.engine.session.manager):
                    status = "condition_skipped"
                    stop = False
                else:
                    result = self.engine.execute_text(s.action, origin=CommandOrigin.SCHEDULE)
                    status = "applied" if result.ok else "failed"
                    if any(o.status == "failed" for o in self.engine.outcomes):
                        status = "partial_failure" if result.ok else "failed"
                    stop = result.should_exit
                if self.store is not None:
                    try:
                        self.store.finish(s.schedule_id, due, status)
                    except (sqlite3.Error, OSError, ValueError):
                        self.stopped = True
                        outcomes.append(ScheduledOutcome(s.schedule_id, "storage_failed"))
                        break
                outcomes.append(ScheduledOutcome(s.schedule_id, status))
                if stop:
                    self.stopped = True
                    break
            return outcomes
        finally:
            self.active = False
