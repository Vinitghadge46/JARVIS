"""Single-owner polling scheduler; UTC instants, no background device writes."""
import sqlite3
from src.core.audit import AuditEvent
from src.core.permissions import CommandOrigin
from dataclasses import dataclass
from datetime import datetime, timezone, timedelta
from src.core.command_parser import parse_command
from src.core.command_dispatcher import canonical_device_id
from src.core.automation_rule import Condition
from src.core.automation_engine import AutomationOutcome
from src.core.condition_evaluator import conditions_match


def utc(value):
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise ValueError("Timezone-aware datetime required")
    return value.astimezone(timezone.utc)


def occurrence_subject(schedule_id, due):
    """Build an internal key for an occurrence before audit pseudonymization."""
    return utc(due).isoformat() + ":" + schedule_id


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
    correlation_id: str | None = None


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
            failure = self.engine.session.expire_overrides(origin=CommandOrigin.SCHEDULE,
                                                           correlation_id=self.engine.correlation_id)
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
            if self.engine.abort_deferred(audit=self.manual_fallback) is not None:
                self.manual_fallback = False
        else:
            self.stopped = self.engine.drain() is not None
        for index, schedule, due, chain in deferred:
            failed = any(outcome.status in ("failed", "execution_failed", "uncertain", "aborted", "storage_failed")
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
                self._stop_on_store_error(error, schedule, due)
                outcomes.append(ScheduledOutcome(schedule.schedule_id, "storage_failed",
                                                 correlation_id=self.engine.correlation_id))
                break
            if not conditions_match(schedule.conditions, self.engine.session.manager):
                outcomes.append(self._finish(schedule, due, "condition_skipped"))
            else:
                chain = self.engine.start_chain(schedule.action, CommandOrigin.SCHEDULE,
                                                occurrence_subject(schedule.schedule_id, due))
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
        event = self._audit_event(schedule, due, "schedule.claim", "claimed")
        if self.store is not None:
            self.store.claim(schedule.schedule_id, due, next_due, event)
        else:
            self.engine.session.store.record_audit((event,))
        if next_due is None:
            del self.next_due[schedule.schedule_id]
        else:
            self.next_due[schedule.schedule_id] = next_due

    def _finish(self, schedule, due, status, chain=None):
        operation_id = chain.result.operation_id if chain else None
        if not (self.manual_fallback or self.engine.session.storage_uncertain):
            try:
                event = self._audit_event(schedule, due, "schedule.result", status, operation_id)
                if self.store is not None:
                    self.store.finish(schedule.schedule_id, due, status, event)
                else:
                    self.engine.session.store.record_audit((event,))
            except (sqlite3.Error, OSError, ValueError) as error:
                self._stop_on_store_error(error, schedule, due)
                status = "storage_failed"
        return ScheduledOutcome(schedule.schedule_id, status,
                                tuple(chain.outcomes) if chain else (),
                                chain.queue.suppressed if chain else 0,
                                operation_id, self.engine.correlation_id)

    def _audit_event(self, schedule, due, event_type, status, operation_id=None):
        command = parse_command(schedule.action)
        target = canonical_device_id(command.target)
        known = any(device.device_id == target for device in self.engine.session.manager.list_devices())
        return AuditEvent(event_type, status, self.engine.correlation_id, "schedule", command.action,
                          target if known else None, operation_id, occurrence_subject(schedule.schedule_id, due))

    def _stop_on_store_error(self, error, schedule, due):
        self.stopped = True
        session = self.engine.session
        if isinstance(error, (sqlite3.IntegrityError, ScheduleStateError)):
            try:
                session.verify_committed_state()
                session.store.record_audit((self._audit_event(schedule, due, "schedule.result", "storage_failed"),))
            except (sqlite3.Error, OSError, ValueError, KeyError, TypeError):
                pass
            else:
                self.manual_fallback = True
                return
        session.storage_failure("schedule.storage", CommandOrigin.SCHEDULE.value)
