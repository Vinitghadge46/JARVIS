"""Explicitly route validated commands to registered device capabilities."""
from dataclasses import dataclass
import json
from src.communication.errors import TransportError, ProtocolError
from src.core.permissions import CommandOrigin, PermissionPolicy
from src.core.command_parser import Command
from src.core.command_outcome import CommandOutcome
from src.core.conflict_resolver import ConflictDisposition, VirtualMutation
from src.core.hardware_policy import HardwarePolicy
from src.core.safety_policy import DeviceSafetyPolicy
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


def canonical_device_id(target):
    return {"tv": "demo-tv", "light": "demo-light"}.get(target, target)


@dataclass(frozen=True)
class CommandResult:
    ok: bool
    message: str
    should_exit: bool = False
    outcome: CommandOutcome | None = None
    conflict: ConflictDisposition | None = None
    operation_id: str | None = None
    correlation_id: str | None = None
    audit_code: str | None = None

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

    @property
    def status(self):
        if self.conflict is not None:
            return self.conflict.value
        if self.outcome is CommandOutcome.UNKNOWN:
            return "uncertain"
        if self.outcome is CommandOutcome.FAILED:
            return "execution_failed"
        return "applied" if self.ok else "failed"


class CommandDispatcher:
    """Execute allowlisted actions; no dynamic method or shell execution."""

    def __init__(self, manager: DeviceManager, policy=None, safety_policy=None, *, allow_physical_reads=False, hardware_policy=None):
        if type(allow_physical_reads) is not bool:
            raise ValueError("Invalid physical read policy")
        self._allow_physical_reads = allow_physical_reads
        self._hardware_policy = hardware_policy if hardware_policy is not None else HardwarePolicy()
        if not isinstance(self._hardware_policy, HardwarePolicy):
            raise ValueError("Invalid hardware policy")
        if self._hardware_policy.enabled and not allow_physical_reads:
            raise ValueError("Physical reads required for supervised control")
        self._manager = manager
        self._policy = policy if policy is not None else PermissionPolicy()
        self._safety = safety_policy if safety_policy is not None else DeviceSafetyPolicy()
        if not isinstance(self._safety, DeviceSafetyPolicy):
            raise ValueError("Invalid device safety policy")
        for limits in self._safety.limits:
            try:
                device = manager.get(limits.device_id)
            except KeyError:
                raise ValueError("Unknown device in safety policy") from None
            if not isinstance(device, VirtualDevice):
                raise ValueError("Device safety limits require a virtual device")

    def execute(self, command: Command, *, origin=CommandOrigin.MANUAL, confirm=None,
                recover_confirm=None, virtual_guard=None) -> CommandResult:
        action, target, value = command.action, command.target, command.value
        if not self._policy.allows(origin, action):
            return CommandResult(False, "Permission denied", audit_code="permission_denied")
        if action in ("help", "list", "exit"):
            if target is not None or value is not None:
                return CommandResult(False, "Unexpected command arguments")
            if action == "help":
                return CommandResult(True, HELP + (
                    "\nPhysical devices: use list for IDs; status refreshes hardware; mutations require explicit opt-in."
                    if self._allow_physical_reads else "") + (
                    "\nSupervised physical mutations enabled; audio exposure confirmation required. Use recover sony-tv for supervised recovery."
                    if self._hardware_policy.enabled else ""))
            if action == "exit":
                return CommandResult(True, "Shutting down.", True)
            return CommandResult(True, json.dumps(
                [device.status() for device in self._manager.list_devices()],
                sort_keys=True))
        if action not in ("status", "power", "volume", "mute", "brightness", "relative_volume", "recover"):
            return CommandResult(False, "Unsupported action")
        if not isinstance(target, str) or not target:
            return CommandResult(False, "Device target required")
        if action in ("status", "recover") and value is not None:
            return CommandResult(False, "Status takes no value")
        if action in ("power", "mute") and type(value) is not bool:
            return CommandResult(False, "Expected a boolean")
        if action in ("volume", "brightness") and (
            type(value) is not int or not 0 <= value <= 100
        ):
            return CommandResult(False, "Expected an integer from 0 to 100")
        if action == "relative_volume" and (type(value) is not str or value not in ("up", "down")):
            return CommandResult(False, "Expected up or down")
        device_id = canonical_device_id(target)
        try:
            device = self._manager.get(device_id)
            if action == "recover":
                from src.devices.sony_tv_device import SonyTVDevice
                if (not self._hardware_policy.enabled or origin is not CommandOrigin.MANUAL
                        or not isinstance(device, SonyTVDevice)):
                    return CommandResult(False, "Physical recovery not authorized")
                if device.recover(recover_confirm):
                    return CommandResult(True, "Recovery authorized; no operation replayed")
                return CommandResult(False, "Recovery not completed; physical protection retained")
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
                return self._execute_physical(device, action, value, origin, confirm)
            capabilities = {"volume": AbsoluteVolumeControl, "mute": MuteControl,
                            "brightness": BrightnessControl}
            if action in capabilities and not isinstance(device, capabilities[action]):
                return CommandResult(False, "Action not supported by this device")
            if action == "relative_volume":
                if any(item.device_id == device_id for item in self._safety.limits):
                    return CommandResult(False, "Relative volume incompatible with configured safety limits",
                                         audit_code="safety_denied")
                reason = None
            else:
                reason = self._safety.denial_reason(device_id, action, value, origin)
            if reason is not None:
                return CommandResult(False, reason, audit_code="safety_denied")
            if action == "power":
                if value:
                    fields = tuple(field for field, capability in (
                        ("volume", AbsoluteVolumeControl), ("brightness", BrightnessControl)
                    ) if isinstance(device, capability))
                    reason = self._safety.activation_denial_reason(device_id, device.status(), fields)
                    if reason is not None:
                        return CommandResult(False, reason, audit_code="safety_denied")
                operation = device.set_power
            elif action == "volume" and isinstance(device, AbsoluteVolumeControl):
                operation = device.set_volume
            elif action == "mute" and isinstance(device, MuteControl):
                operation = device.set_muted
            elif action == "brightness" and isinstance(device, BrightnessControl):
                operation = device.set_brightness
            elif action == "relative_volume" and isinstance(device, RelativeVolumeControl):
                operation = device.change_volume
            else:
                return CommandResult(False, "Action not supported by this device")
            if virtual_guard is not None:
                snapshot = device.status()
                if not snapshot["online"]:
                    raise DeviceOfflineError(f"{device_id} is offline")
                mutation = VirtualMutation(device_id, action, value)
                conflict = virtual_guard(mutation, snapshot.get(mutation.property_key[1]))
                if isinstance(conflict, CommandResult):
                    return conflict
                if conflict is ConflictDisposition.SUPPRESSED:
                    return CommandResult(False, "Conflicting write suppressed for this turn",
                                         conflict=conflict)
                if conflict is ConflictDisposition.OVERRIDE_SUPPRESSED:
                    return CommandResult(False, "Conflicting write suppressed by active manual override",
                                         conflict=conflict)
                if conflict is ConflictDisposition.COALESCED:
                    return CommandResult(True, "Identical write already satisfied",
                                         conflict=conflict)
            operation(value)
            return CommandResult(True, json.dumps(device.status(), sort_keys=True))
        except KeyError:
            return CommandResult(False, "Unknown device")
        except (DeviceOfflineError, ValueError) as error:
            return CommandResult(False, str(error))

    def _execute_physical(self, device, action, value, origin, confirm):
        if not self._hardware_policy.allows(origin, action, value):
            return CommandResult(False, "Physical mutation not authorized")
        if not isinstance(device, PhysicalStateReader):
            return CommandResult(False, "Unsupported physical device")
        if action == "power":
            operation = device.set_power
        elif action == "mute" and isinstance(device, MuteControl):
            operation = device.set_muted
        elif action == "relative_volume" and isinstance(device, RelativeVolumeControl):
            operation = device.change_volume
        else:
            return CommandResult(False, "Action not supported by this device")
        if device.status().get("mutation_blocked") is not False:
            return CommandResult(False, "Physical mutations blocked; supervised recovery required")
        if self._hardware_policy.requires_confirmation(action, value):
            if not callable(confirm) or confirm() is not True:
                return CommandResult(False, "Physical operation not confirmed")
        outcome = operation(value)
        if not isinstance(outcome, CommandOutcome):
            return CommandResult(False, "Physical outcome unknown; stop physical control",
                                 outcome=CommandOutcome.UNKNOWN)
        messages = {
            CommandOutcome.VERIFIED: "Verified TV-reported state; physical audio effect not independently verified",
            CommandOutcome.ACKNOWLEDGED: "Acknowledged; physical effect not verified",
            CommandOutcome.REJECTED: "Physical operation rejected",
            CommandOutcome.FAILED: "Physical operation failed",
            CommandOutcome.UNKNOWN: "Physical outcome unknown; do not retry",
        }
        return CommandResult(
            outcome in (CommandOutcome.VERIFIED, CommandOutcome.ACKNOWLEDGED),
            messages[outcome] + "; " + json.dumps(device.status(), sort_keys=True),
            outcome=outcome)
