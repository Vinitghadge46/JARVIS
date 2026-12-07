"""Bounded FIFO queue with at-most-once rule admission per command chain."""
from collections import deque


class ActionQueue:
    def __init__(self, limit=16):
        if type(limit) is not int or limit < 1:
            raise ValueError("Positive integer limit required")
        self.limit = limit
        self.reset()

    def reset(self):
        self.pending = deque()
        self.seen = set()
        self.suppressed = 0

    def offer(self, rule):
        if rule.rule_id in self.seen or len(self.seen) >= self.limit:
            self.suppressed += 1
            return False
        self.seen.add(rule.rule_id)
        self.pending.append(rule)
        return True

    def pop(self):
        return self.pending.popleft()

    def __bool__(self):
        return bool(self.pending)
