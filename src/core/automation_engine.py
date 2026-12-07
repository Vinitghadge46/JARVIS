"""Run opt-in virtual automation outside synchronous event callbacks."""
from dataclasses import dataclass
from src.core.permissions import CommandOrigin
from src.core.action_queue import ActionQueue
from src.core.automation_rule import Rule, Trigger, Condition
from src.core.condition_evaluator import conditions_match


@dataclass(frozen=True)
class AutomationOutcome:
    rule_id: str
    status: str


class AutomationEngine:
    def __init__(self, session, rules, limit=16):
        self.session = session
        self.rules = tuple(rules)
        if not all(isinstance(rule, Rule) for rule in self.rules):
            raise ValueError("Expected Rule objects")
        if len({rule.rule_id for rule in self.rules}) != len(self.rules):
            raise ValueError("Duplicate rule ID")
        self.queue = ActionQueue(limit)
        self.outcomes = []
        self.active = False
        self.event_failures = 0
        session.event_bus.subscribe("device.changed", self._on_event)

    def _on_event(self, event):
        if not self.active:
            return
        for rule in self.rules:
            if rule.enabled and rule.trigger.matches(event):
                self.queue.offer(rule)

    def execute_text(self, text, *, origin=CommandOrigin.MANUAL):
        if self.active:
            raise RuntimeError("Nested automation chain")
        self.queue.reset()
        self.outcomes = []
        self.event_failures = 0
        self.active = True
        try:
            result = self.session.execute_text(text, origin=origin)
            self.event_failures += self.session.last_event_failures
            if result.should_exit or not result.ok:
                return result
            while self.queue:
                rule = self.queue.pop()
                if not conditions_match(rule.conditions, self.session.manager):
                    self.outcomes.append(AutomationOutcome(rule.rule_id, "condition_skipped"))
                    continue
                outcome = self.session.execute_text(rule.action, origin=CommandOrigin.AUTOMATION)
                self.event_failures += self.session.last_event_failures
                self.outcomes.append(AutomationOutcome(rule.rule_id,
                                                       "applied" if outcome.ok else "failed"))
                if outcome.should_exit:
                    return outcome
            return result
        finally:
            self.active = False
            self.queue.pending.clear()

    def close(self):
        self.session.event_bus.unsubscribe("device.changed", self._on_event)


def movie_mode_rule():
    return Rule("movie-mode", Trigger("demo-tv", "powered", True),
                (Condition("demo-light", "powered", True),),
                "set light brightness 20")
