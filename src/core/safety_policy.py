"""Command-time restrictions for trusted local device control."""
from dataclasses import dataclass
from src.core.permissions import CommandOrigin, DEVICE_ACTIONS


@dataclass(frozen=True)
class DeviceLimits:
    device_id: str
    max_volume: int = 100
    max_brightness: int = 100
    automatic_max_volume: int = 100
    automatic_max_brightness: int = 100
    protect_automatic: bool = False

    def __post_init__(self):
        if not isinstance(self.device_id, str) or not self.device_id.strip():
            raise ValueError("Device ID required")
        for limit in (self.max_volume, self.max_brightness,
                      self.automatic_max_volume, self.automatic_max_brightness):
            if type(limit) is not int or not 0 <= limit <= 100:
                raise ValueError("Safety limits must be integers from 0 to 100")
        if type(self.protect_automatic) is not bool:
            raise ValueError("Automatic protection must be boolean")


@dataclass(frozen=True)
class DeviceSafetyPolicy:
    """An immutable collection of restrictions keyed by canonical device ID."""
    limits: tuple[DeviceLimits, ...] = ()

    def __post_init__(self):
        if not isinstance(self.limits, tuple) or not all(
            isinstance(item, DeviceLimits) for item in self.limits
        ):
            raise ValueError("Expected a tuple of DeviceLimits")
        ids = [item.device_id for item in self.limits]
        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate device safety limits")

    def denial_reason(self, device_id, action, value, origin):
        """Return a fixed rejection reason or None for a validated mutation."""
        if not isinstance(origin, CommandOrigin) or action not in DEVICE_ACTIONS:
            return "Invalid safety request"
        if action in ("volume", "brightness"):
            if type(value) is not int or not 0 <= value <= 100:
                return "Invalid safety request"
        elif type(value) is not bool:
            return "Invalid safety request"
        for limits in self.limits:
            if limits.device_id != device_id:
                continue
            if action == "volume" and value > limits.max_volume:
                return "Absolute volume limit exceeded"
            if action == "brightness" and value > limits.max_brightness:
                return "Absolute brightness limit exceeded"
            if origin is not CommandOrigin.MANUAL:
                if limits.protect_automatic:
                    return "Device protected from automatic changes"
                if action == "volume" and value > limits.automatic_max_volume:
                    return "Automatic volume limit exceeded"
                if action == "brightness" and value > limits.automatic_max_brightness:
                    return "Automatic brightness limit exceeded"
            break
        return None

    def activation_denial_reason(self, device_id, snapshot, fields):
        """Check existing absolute settings before a power-on request.

        Fields identify the numeric capabilities of the registered device.
        No state is changed and automatic-only limits are not applied here.
        """
        for limits in self.limits:
            if limits.device_id != device_id:
                continue
            for field in fields:
                maximum = {"volume": limits.max_volume,
                           "brightness": limits.max_brightness}[field]
                value = snapshot.get(field)
                if type(value) is not int or not 0 <= value <= 100:
                    return "Cannot verify existing " + field
                if value > maximum:
                    return "Existing " + field + " exceeds absolute limit"
            break
        return None
