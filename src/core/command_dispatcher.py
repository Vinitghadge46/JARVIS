"""Explicitly route validated commands to registered device capabilities."""
from dataclasses import dataclass
import json
from src.communication.errors import TransportError, ProtocolError
from src.core.permissions import CommandOrigin, PermissionPolicy
from src.core.command_parser import Command
from src.core.command_outcome import CommandOutcome
from src.core.device_manager import DeviceManager
from src.devices.base_device import DeviceOfflineError, VirtualDevice
from src.devices.capabilities import (
    AbsoluteVolumeControl, BrightnessControl, MuteControl, RelativeVolumeControl, PhysicalStateReader,
)


HELP = """Commands:
  help | list | exit
  status <device>
  turn on <device> | turn off <device>
  set tv volume <0-100>
  volume up <device> | volume down <device>
  mute tv | unmute tv
  set light brightness <0-100>
Devices: tv, light (or demo-tv, demo-light)"""


@dataclass(frozen=True)
class CommandResult:
    ok: bool
    message: str
    should_exit: bool = False
    outcome: CommandOutcome | None = None

    def __post_init__(self):
        # Preserve legacy construction for deterministic virtual commands.
        if type(self.ok) is not bool or type(self.should_exit) is not bool:
            raise ValueError("Invalid command result flags")
        outcome = self.outcome
        if outcome is None:
            outcome = CommandOutcome.VERIFIED if self.ok else CommandOutcome.REJECTED
            object.__setattr__(self, "outcome", outcome)
        if not isinstance(outcome, CommandOutcome):
            raise ValueError("Invalid command outcome")
        if self.ok != (outcome in (CommandOutcome.VERIFIED, CommandOutcome.ACKNOWLEDGED)):
            raise ValueError("Command result conflicts with outcome")


class CommandDispatcher:
    """Execute allowlisted actions; no dynamic method or shell execution."""

    def __init__(self, manager: DeviceManager, policy=None, *, allow_physical_reads=False):
        if type(allow_physical_reads) is not bool:
            raise ValueError("Invalid physical read policy")
        self._allow_physical_reads = allow_physical_reads
        self._manager = manager
        self._policy = policy if policy is not None else PermissionPolicy()

    def execute(self, command: Command, *, origin=CommandOrigin.MANUAL) -> CommandResult:
        action, target, value = command.action, command.target, command.value
        if not self._policy.allows(origin, action):
            return CommandResult(False, "Permission denied")
        if action in ("help", "list", "exit"):
            if target is not None or value is not None:
                return CommandResult(False, "Unexpected command arguments")
            if action == "help":
                return CommandResult(True, HELP + (
                    "\nPhysical devices: use list for IDs; status refreshes hardware; mutations disabled."
                    if self._allow_physical_reads else ""))
            if action == "exit":
                return CommandResult(True, "Shutting down.", True)
            return CommandResult(True, json.dumps(
                [device.status() for device in self._manager.list_devices()],
                sort_keys=True))
        if action not in ("status", "power", "volume", "mute", "brightness", "relative_volume"):
            return CommandResult(False, "Unsupported action")
        if not isinstance(target, str) or not target:
            return CommandResult(False, "Device target required")
        if action == "status" and value is not None:
            return CommandResult(False, "Status takes no value")
        if action in ("power", "mute") and type(value) is not bool:
            return CommandResult(False, "Expected a boolean")
        if action in ("volume", "brightness") and (
            type(value) is not int or not 0 <= value <= 100
        ):
            return CommandResult(False, "Expected an integer from 0 to 100")
        if action == "relative_volume" and (type(value) is not str or value not in ("up", "down")):
            return CommandResult(False, "Expected up or down")
        device_id = {"tv": "demo-tv", "light": "demo-light"}.get(target, target)
        try:
            device = self._manager.get(device_id)
            if action == "status":
                if isinstance(device, PhysicalStateReader):
                    if not self._allow_physical_reads or origin is not CommandOrigin.MANUAL:
                        return CommandResult(False, "Physical reads are not enabled")
                    try:
                        snapshot = device.refresh_status()
                    except (TransportError, ProtocolError):
                        return CommandResult(False, "Physical status refresh failed; cached state may be stale")
                    return CommandResult(True, json.dumps(snapshot, sort_keys=True))
                return CommandResult(True, json.dumps(device.status(), sort_keys=True))
            if not isinstance(device, VirtualDevice):
                return CommandResult(False, "Physical device dispatch is not enabled")
            if action == "power":
                device.set_power(value)
            elif action == "volume" and isinstance(device, AbsoluteVolumeControl):
                device.set_volume(value)
            elif action == "mute" and isinstance(device, MuteControl):
                device.set_muted(value)
            elif action == "brightness" and isinstance(device, BrightnessControl):
                device.set_brightness(value)
            elif action == "relative_volume" and isinstance(device, RelativeVolumeControl):
                device.change_volume(value)
            else:
                return CommandResult(False, "Action not supported by this device")
            return CommandResult(True, json.dumps(device.status(), sort_keys=True))
        except KeyError:
            return CommandResult(False, "Unknown device")
        except (DeviceOfflineError, ValueError) as error:
            return CommandResult(False, str(error))
