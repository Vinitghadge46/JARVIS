"""Authorization for trusted in-process callers, not user authentication."""
from enum import Enum
from dataclasses import dataclass


class CommandOrigin(Enum):
    MANUAL = "manual"
    AUTOMATION = "automation"
    SCHEDULE = "schedule"


MANUAL_ACTIONS = frozenset({"help", "list", "exit", "status", "power", "volume", "mute", "brightness", "relative_volume", "recover"})
DEVICE_ACTIONS = frozenset({"power", "volume", "mute", "brightness"})


@dataclass(frozen=True)
class PermissionPolicy:
    """Owner-configured restrictions on automatic actions; manual fallback remains."""
    automation_actions: frozenset = DEVICE_ACTIONS
    schedule_actions: frozenset = DEVICE_ACTIONS

    def __post_init__(self):
        for actions in (self.automation_actions, self.schedule_actions):
            if not isinstance(actions, frozenset) or not actions <= DEVICE_ACTIONS:
                raise ValueError("Invalid automatic action permissions")

    def allows(self, origin, action):
        if not isinstance(origin, CommandOrigin) or not isinstance(action, str):
            return False
        if origin is CommandOrigin.MANUAL:
            return action in MANUAL_ACTIONS
        if origin is CommandOrigin.AUTOMATION:
            return action in self.automation_actions
        if origin is CommandOrigin.SCHEDULE:
            return action in self.schedule_actions
        return False


def origin_label(origin):
    """Never log arbitrary caller-provided text."""
    return origin.value if isinstance(origin, CommandOrigin) else "unknown"
