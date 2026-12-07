"""Single-owner polling scheduler; UTC instants, no background device writes."""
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
    def __init__(self, engine, schedules, clock=lambda: datetime.now(timezone.utc)):
        self.engine = engine
        self.clock = clock
        self.schedules = tuple(schedules)
        if not all(isinstance(s, Schedule) for s in self.schedules):
            raise ValueError("Expected schedules")
        if len({s.schedule_id for s in self.schedules}) != len(self.schedules):
            raise ValueError("Duplicate schedule ID")
        self.next_due = {s.schedule_id: s.first for s in self.schedules}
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
                if s.interval is None:
                    del self.next_due[s.schedule_id]
                else:
                    self.next_due[s.schedule_id] = due + s.interval * (
                        (now - due) // s.interval + 1)
                if not conditions_match(s.conditions, self.engine.session.manager):
                    outcomes.append(ScheduledOutcome(s.schedule_id, "condition_skipped"))
                    continue
                result = self.engine.execute_text(s.action)
                status = "applied" if result.ok else "failed"
                if any(o.status == "failed" for o in self.engine.outcomes):
                    status = "partial_failure" if result.ok else "failed"
                outcomes.append(ScheduledOutcome(s.schedule_id, status))
                if result.should_exit:
                    self.stopped = True
                    break
            return outcomes
        finally:
            self.active = False
