"""Fail-closed authorization for the initial supervised physical control mode."""
from dataclasses import dataclass
from src.core.permissions import CommandOrigin


@dataclass(frozen=True)
class HardwarePolicy:
    enabled: bool = False

    def __post_init__(self):
        if type(self.enabled) is not bool:
            raise ValueError("Invalid hardware policy")

    def allows(self, origin, action, value):
        if not self.enabled or origin is not CommandOrigin.MANUAL:
            return False
        if action in ("power", "mute"):
            return type(value) is bool
        return action == "relative_volume" and type(value) is str and value in ("up", "down")

    @staticmethod
    def requires_confirmation(action, value):
        return ((action == "power" and value is True)
                or (action == "mute" and value is False)
                or (action == "relative_volume" and value == "up"))
