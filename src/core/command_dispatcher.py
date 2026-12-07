"""Explicitly route validated commands to registered virtual devices."""
from dataclasses import dataclass
import json
from src.core.permissions import CommandOrigin, PermissionPolicy
from src.core.safety_policy import DeviceSafetyPolicy
from src.core.command_parser import Command
from src.core.device_manager import DeviceManager
from src.devices.base_device import DeviceOfflineError
from src.devices.virtual_tv import VirtualTV
from src.devices.virtual_light import VirtualLight


HELP = """Commands:
  help | list | exit
  status <device>
  turn on <device> | turn off <device>
  set tv volume <0-100>
  mute tv | unmute tv
  set light brightness <0-100>
Devices: tv, light (or demo-tv, demo-light)"""


@dataclass(frozen=True)
class CommandResult:
    ok: bool
    message: str
    should_exit: bool = False


class CommandDispatcher:
    """Execute allowlisted actions; no dynamic method or shell execution."""

    def __init__(self, manager: DeviceManager, policy=None, safety_policy=None):
        self._manager = manager
        self._policy = policy if policy is not None else PermissionPolicy()
        self._safety = safety_policy if safety_policy is not None else DeviceSafetyPolicy()
        if not isinstance(self._safety, DeviceSafetyPolicy):
            raise ValueError("Invalid device safety policy")
        for limits in self._safety.limits:
            try:
                self._manager.get(limits.device_id)
            except KeyError:
                raise ValueError("Unknown device in safety policy") from None

    def execute(self, command: Command, *, origin=CommandOrigin.MANUAL) -> CommandResult:
        action, target, value = command.action, command.target, command.value
        if not self._policy.allows(origin, action):
            return CommandResult(False, "Permission denied")
        if action in ("help", "list", "exit"):
            if target is not None or value is not None:
                return CommandResult(False, "Unexpected command arguments")
            if action == "help":
                return CommandResult(True, HELP)
            if action == "exit":
                return CommandResult(True, "Shutting down.", True)
            return CommandResult(True, json.dumps(
                [device.status() for device in self._manager.list_devices()],
                sort_keys=True))
        if action not in ("status", "power", "volume", "mute", "brightness"):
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
        device_id = {"tv": "demo-tv", "light": "demo-light"}.get(target, target)
        try:
            device = self._manager.get(device_id)
            if action == "status":
                return CommandResult(True, json.dumps(device.status(), sort_keys=True))
            if ((action in ("volume", "mute") and not isinstance(device, VirtualTV))
                    or (action == "brightness" and not isinstance(device, VirtualLight))):
                return CommandResult(False, "Action not supported by this device")
            reason = self._safety.denial_reason(device_id, action, value, origin)
            if reason is not None:
                return CommandResult(False, reason)
            if action == "power":
                if value:
                    fields = ("volume",) if isinstance(device, VirtualTV) else (
                        ("brightness",) if isinstance(device, VirtualLight) else ())
                    reason = self._safety.activation_denial_reason(
                        device_id, device.status(), fields)
                    if reason is not None:
                        return CommandResult(False, reason)
                device.set_power(value)
            elif action == "volume" and isinstance(device, VirtualTV):
                device.set_volume(value)
            elif action == "mute" and isinstance(device, VirtualTV):
                device.set_muted(value)
            elif action == "brightness" and isinstance(device, VirtualLight):
                device.set_brightness(value)
            else:
                return CommandResult(False, "Action not supported by this device")
            return CommandResult(True, json.dumps(device.status(), sort_keys=True))
        except KeyError:
            return CommandResult(False, "Unknown device")
        except (DeviceOfflineError, ValueError) as error:
            return CommandResult(False, str(error))
