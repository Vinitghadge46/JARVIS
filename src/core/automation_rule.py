"""Validated, immutable event-condition-action rules for virtual devices."""
from dataclasses import dataclass
from src.core.command_parser import parse_command

FIELDS = {"powered", "muted", "volume", "brightness", "online"}


def validate_value(field, value):
    if field not in FIELDS:
        raise ValueError("Unsupported state field")
    if field in ("powered", "muted", "online"):
        if type(value) is not bool:
            raise ValueError("Expected boolean")
    elif type(value) is not int or not 0 <= value <= 100:
        raise ValueError("Expected percentage")


@dataclass(frozen=True)
class Trigger:
    device_id: str
    field: str
    value: bool | int

    def __post_init__(self):
        if not isinstance(self.device_id, str) or not self.device_id:
            raise ValueError("Device ID required")
        validate_value(self.field, self.value)

    def matches(self, event):
        return (event.topic == "device.changed" and event.ok
                and event.device_id == self.device_id
                and any(key == self.field and type(new) is type(self.value)
                        and new == self.value for key, old, new in event.changes))


@dataclass(frozen=True)
class Condition:
    device_id: str
    field: str
    value: bool | int

    def __post_init__(self):
        if not isinstance(self.device_id, str) or not self.device_id:
            raise ValueError("Device ID required")
        validate_value(self.field, self.value)


@dataclass(frozen=True)
class Rule:
    rule_id: str
    trigger: Trigger
    conditions: tuple[Condition, ...]
    action: str
    enabled: bool = True

    def __post_init__(self):
        if not isinstance(self.rule_id, str) or not self.rule_id:
            raise ValueError("Rule ID required")
        if not isinstance(self.trigger, Trigger) or type(self.enabled) is not bool:
            raise ValueError("Invalid trigger or enabled flag")
        if not isinstance(self.conditions, tuple) or not all(
                isinstance(c, Condition) for c in self.conditions):
            raise ValueError("Conditions must be a tuple of Condition objects")
        if parse_command(self.action).action not in ("power", "volume", "mute", "brightness"):
            raise ValueError("Automation action must change a device")
