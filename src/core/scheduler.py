"""Single-owner polling scheduler; UTC instants, no background device writes."""
import sqlite3
from src.core.permissions import CommandOrigin
from dataclasses import dataclass
from datetime import datetime, timezone, timedelta
from src.core.command_parser import parse_command
from src.core.automation_rule import Condition
from src.core.automation_engine import AutomationOutcome
from src.core.condition_evaluator import conditions_match


def utc(value):
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise ValueError("Timezone-aware datetime required")
    return value.astimezone(timezone.utc)


class ScheduleStateError(ValueError):
    """An occurrence or its cursor no longer matches the expected schedule state."""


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
    automation_outcomes: tuple[AutomationOutcome, ...] = ()
    suppressed_rules: int = 0
    operation_id: str | None = None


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
        self.interrupted_occurrences = ()
        if store is not None:
            saved = store.schedules()
            if tuple(s for s, _ in saved) != self.schedules:
                raise ValueError("Schedule definitions do not match storage")
            self.next_due = {s.schedule_id: due for s, due in saved if due is not None}
            self.interrupted_occurrences = store.incomplete_claims(saved)
        self.stopped = False
        self.manual_fallback = False
        self.active = False

    def tick(self):
        """Process a polling turn with no manual input."""
        return self.run_turn()[1]

    def run_turn(self, manual_command=None):
        """Run one ready manual command, due schedules, then their queued rules."""
        if self.active:
            raise RuntimeError("Nested scheduler tick")
        if self.stopped and (not self.manual_fallback or manual_command is None):
            return None, []
        self.active = True
        try:
            if self.stopped:
                result = self.engine.execute_manual_only(manual_command)
                self.manual_fallback = not self.engine.session.storage_uncertain
                return result, []
            with self.engine.turn():
                return self._run_turn(utc(self.clock()), manual_command)
        finally:
            self.active = False

    def _run_turn(self, now, manual_command):
        manual = None
        if manual_command is None:
            failure = self.engine.session.expire_overrides(origin=CommandOrigin.SCHEDULE)
            if failure is not None:
                self.stopped = True
                return failure, []
        else:
            manual = self.engine.start_chain(manual_command, CommandOrigin.MANUAL)
            if manual.result.should_exit:
                self.stopped = not manual.result.ok
                return manual.result, []

        outcomes, deferred = self._run_due(now)
        if self.stopped:
            self.engine.abort_deferred()
        else:
            self.stopped = self.engine.drain() is not None
        for index, schedule, due, chain in deferred:
            failed = any(outcome.status in ("failed", "execution_failed", "uncertain", "aborted")
                         for outcome in chain.outcomes)
            status = "partial_failure" if failed else chain.result.status
            outcomes[index] = self._finish(schedule, due, status, chain)
        if manual is not None:
            self.engine.show_chain(manual)
            return manual.terminal or manual.result, outcomes
        return None, outcomes

    def _run_due(self, now):
        outcomes = []
        deferred = []
        for schedule in self.schedules:
            due = self.next_due.get(schedule.schedule_id)
            if due is None or now < due:
                continue
            try:
                self._claim(schedule, due, now)
            except (sqlite3.Error, OSError, ValueError) as error:
                self._stop_on_store_error(error)
                outcomes.append(ScheduledOutcome(schedule.schedule_id, "storage_failed"))
                break
            if not conditions_match(schedule.conditions, self.engine.session.manager):
                outcomes.append(self._finish(schedule, due, "condition_skipped"))
            else:
                chain = self.engine.start_chain(schedule.action, CommandOrigin.SCHEDULE)
                self.stopped = chain.result.should_exit
                if chain.queue:
                    deferred.append((len(outcomes), schedule, due, chain))
                    outcomes.append(None)
                else:
                    outcomes.append(self._finish(schedule, due, chain.result.status, chain))
            if self.stopped:
                break
        return outcomes, deferred

    def _claim(self, schedule, due, now):
        # Consume before execution: no retries or backlog bursts.
        next_due = None if schedule.interval is None else due + schedule.interval * (
            (now - due) // schedule.interval + 1)
        if self.store is not None:
            self.store.claim(schedule.schedule_id, due, next_due)
        if next_due is None:
            del self.next_due[schedule.schedule_id]
        else:
            self.next_due[schedule.schedule_id] = next_due

    def _finish(self, schedule, due, status, chain=None):
        if self.store is not None and not (self.manual_fallback or self.engine.session.storage_uncertain):
            try:
                self.store.finish(schedule.schedule_id, due, status)
            except (sqlite3.Error, OSError, ValueError) as error:
                self._stop_on_store_error(error)
                status = "storage_failed"
        return ScheduledOutcome(schedule.schedule_id, status,
                                tuple(chain.outcomes) if chain else (),
                                chain.queue.suppressed if chain else 0,
                                chain.result.operation_id if chain else None)

    def _stop_on_store_error(self, error):
        self.stopped = True
        session = self.engine.session
        if isinstance(error, (sqlite3.IntegrityError, ScheduleStateError)):
            try:
                session.verify_committed_state()
            except (sqlite3.Error, OSError, ValueError, KeyError, TypeError):
                pass
            else:
                self.manual_fallback = True
                return
        session.storage_failure("schedule.storage", CommandOrigin.SCHEDULE.value)
