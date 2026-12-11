"""Run opt-in virtual automation outside synchronous event callbacks."""
from collections import deque
from contextlib import contextmanager
from dataclasses import dataclass, field
from src.core.audit import AuditEvent, new_correlation_id
from src.core.permissions import CommandOrigin
from src.core.action_queue import ActionQueue
from src.core.automation_rule import Rule, Trigger, Condition
from src.core.condition_evaluator import conditions_match
from src.core.conflict_resolver import ConflictResolver
from src.core.command_dispatcher import CommandResult, canonical_device_id
from src.core.command_parser import parse_command


@dataclass(frozen=True)
class AutomationOutcome:
    rule_id: str
    status: str
    operation_id: str | None = None


@dataclass
class CommandChain:
    queue: ActionQueue
    result: CommandResult | None = None
    outcomes: list[AutomationOutcome] = field(default_factory=list)
    event_failures: int = 0
    terminal: CommandResult | None = None


class AutomationEngine:
    def __init__(self, session, rules, limit=16, *, turn_limit=None):
        self.session = session
        self.rules = tuple(rules)
        if not all(isinstance(rule, Rule) for rule in self.rules):
            raise ValueError("Expected Rule objects")
        if len({rule.rule_id for rule in self.rules}) != len(self.rules):
            raise ValueError("Duplicate rule ID")
        self.queue = ActionQueue(limit)
        self.limit = limit
        self.turn_limit = max(256, limit) if turn_limit is None else turn_limit
        if type(self.turn_limit) is not int or self.turn_limit < limit:
            raise ValueError("Turn limit must cover at least one root's limit")
        self.outcomes = []
        self.active = False
        self.event_failures = 0
        self._chain = None
        self._resolver = None
        self._remaining = 0
        self._pending = deque()
        self.correlation_id = None
        self._limit_suppressed = False
        session.event_bus.subscribe("device.changed", self._on_event)

    def _on_event(self, event):
        if self._chain is None:
            return
        queue = self._chain.queue
        for rule in self.rules:
            if rule.enabled and rule.trigger.matches(event):
                if not self._remaining:
                    queue.suppressed += 1
                    self._limit_suppressed = True
                elif queue.offer(rule):
                    self._remaining -= 1
                    self._pending.append(self._chain)
                else:
                    self._limit_suppressed = True

    @contextmanager
    def turn(self):
        """Share one conflict resolver and admission budget across ordered roots."""
        if self.active:
            raise RuntimeError("Nested automation chain")
        self.active = True
        self._resolver = ConflictResolver()
        self._remaining = self.turn_limit
        self.correlation_id = new_correlation_id()
        self._limit_suppressed = False
        try:
            yield
        finally:
            self.abort_deferred()
            self.active = False
            self._resolver = None
            self.correlation_id = None

    def _execute(self, chain, text, origin, subject=None):
        if not self.active or self._chain is not None:
            raise RuntimeError("Command execution requires an active turn without a running chain")
        self._chain = chain
        try:
            result = self.session.execute_text(text, origin=origin, resolver=self._resolver,
                                               correlation_id=self.correlation_id, subject=subject)
            chain.event_failures += self.session.last_event_failures
            return result
        finally:
            self._chain = None

    def start_chain(self, text, origin, subject=None):
        """Execute the root now and collect rules for later FIFO processing."""
        chain = CommandChain(ActionQueue(self.limit))
        chain.result = self._execute(chain, text, origin, subject)
        self.show_chain(chain)
        return chain

    def drain(self):
        """Run deferred rules in admission order across all roots in the turn."""
        while self._pending:
            chain = self._pending.popleft()
            rule = chain.queue.pop()
            if not conditions_match(rule.conditions, self.session.manager):
                failure = self.session.audit_only((self._rule_audit(rule, "condition_skipped"),),
                                                  "automation.rule", "automation")
                if failure is not None:
                    chain.terminal = failure
                    chain.outcomes.append(AutomationOutcome(rule.rule_id, "storage_failed"))
                    self.abort_deferred()
                    return failure
                chain.outcomes.append(AutomationOutcome(rule.rule_id, "condition_skipped"))
                continue
            outcome = self._execute(chain, rule.action, CommandOrigin.AUTOMATION, rule.rule_id)
            chain.outcomes.append(AutomationOutcome(rule.rule_id, outcome.status, outcome.operation_id))
            if outcome.should_exit:
                chain.terminal = outcome
                self.abort_deferred()
                return outcome
        if self._limit_suppressed:
            return self.session.audit_only((AuditEvent("rule.result", "limit_suppressed", self.correlation_id,
                                                       "automation"),), "automation.rule", "automation")
        return None

    def _rule_audit(self, rule, status):
        command = parse_command(rule.action)
        target = canonical_device_id(command.target)
        known = any(device.device_id == target for device in self.session.manager.list_devices())
        return AuditEvent("rule.result", status, self.correlation_id, "automation",
                          command.action, target if known else None, subject=rule.rule_id)

    def abort_deferred(self, *, audit=False):
        events = []
        while self._pending:
            chain = self._pending.popleft()
            rule = chain.queue.pop()
            chain.outcomes.append(AutomationOutcome(rule.rule_id, "aborted"))
            if audit:
                events.append(self._rule_audit(rule, "aborted"))
        return self.session.audit_only(events, "automation.rule", "automation") if events else None

    def show_chain(self, chain):
        self.queue = chain.queue
        self.outcomes = chain.outcomes
        self.event_failures = chain.event_failures

    def execute_text(self, text, *, origin=CommandOrigin.MANUAL):
        with self.turn():
            chain = self.start_chain(text, origin)
            return self.drain() or chain.result

    def execute_manual_only(self, text):
        """Keep manual controls available while the scheduler and rules are paused."""
        self.show_chain(CommandChain(ActionQueue(self.limit)))
        result = self.session.execute_text(text)
        self.event_failures = self.session.last_event_failures
        return result

    def close(self):
        self.session.event_bus.unsubscribe("device.changed", self._on_event)


def movie_mode_rule():
    return Rule("movie-mode", Trigger("demo-tv", "powered", True),
                (Condition("demo-light", "powered", True),),
                "set light brightness 20")
