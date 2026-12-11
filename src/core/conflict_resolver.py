"""Resolve virtual writes within one owner-thread polling turn."""
from dataclasses import dataclass
from enum import Enum


class ConflictDisposition(str, Enum):
    SUPPRESSED = "conflict_suppressed"
    OVERRIDE_SUPPRESSED = "override_suppressed"
    COALESCED = "coalesced"


@dataclass(frozen=True)
class VirtualMutation:
    device_id: str
    action: str
    value: bool | int | str

    @property
    def property_key(self):
        field = {"power": "powered", "mute": "muted",
                 "relative_volume": "volume"}.get(self.action, self.action)
        return self.device_id, field


class ConflictResolver:
    """Accept requests in priority order and remember only committed writes."""

    def __init__(self):
        self._writes = {}

    def check(self, mutation):
        first = self._writes.get(mutation.property_key)
        if first is None:
            return None
        if first == mutation and mutation.action != "relative_volume":
            return ConflictDisposition.COALESCED
        return ConflictDisposition.SUPPRESSED

    def committed(self, mutation):
        """Reserve an eligible property after the session commits its write."""
        self._writes.setdefault(mutation.property_key, mutation)
