"""Restore simulated devices and persist CLI command outcomes."""
import sqlite3
from src.core.permissions import CommandOrigin, origin_label
from src.core.event_bus import Event, EventBus
from src.core.command_dispatcher import CommandDispatcher, CommandResult
from src.core.command_outcome import CommandOutcome
from src.core.command_parser import CommandSyntaxError, parse_command
from src.core.device_manager import DeviceManager
from src.devices.virtual_tv import VirtualTV
from src.devices.virtual_light import VirtualLight


def restore_manager(rows):
    """Rebuild only supported virtual device types; never contact hardware."""
    manager = DeviceManager(virtual_only=True)
    if not rows:
        manager.register(VirtualTV("demo-tv", "Virtual TV"))
        manager.register(VirtualLight("demo-light", "Virtual Light"))
        return manager
    for kind, state in rows:
        if kind == "VirtualTV":
            device = VirtualTV(state["device_id"], state["name"])
            device.set_volume(state["volume"])
            device.set_muted(state["muted"])
        elif kind == "VirtualLight":
            device = VirtualLight(state["device_id"], state["name"])
            device.set_brightness(state["brightness"])
        else:
            raise ValueError("Unsupported saved device type")
        device.set_power(state["powered"])
        # Availability is transient; start each simulated device online.
        manager.register(device)
    return manager


class PersistentSession:
    def __init__(self, store, event_bus=None, policy=None, safety_policy=None):
        self.store = store
        self.manager = restore_manager(store.load())
        self.dispatcher = CommandDispatcher(self.manager, policy, safety_policy)
        self.event_bus = event_bus if event_bus is not None else EventBus()
        self.last_event_failures = 0
        self._executing = False
        self._stopped = False

    def execute_text(self, text, *, origin=CommandOrigin.MANUAL, resolver=None):
        if self._executing:
            return CommandResult(False, "Nested commands are not supported")
        if self._stopped:
            return CommandResult(False, "Session stopped", True)
        self._executing = True
        self.last_event_failures = 0
        try:
            return self._execute(text, origin, resolver)
        finally:
            self._executing = False

    def _emit(self, event):
        self.last_event_failures += self.event_bus.publish(event)

    def _execute(self, text, origin, resolver):
        label = origin_label(origin)
        before = {d.device_id: d.status() for d in self.manager.list_devices()}
        mutation = None

        def check(candidate):
            nonlocal mutation
            mutation = candidate
            return resolver.check(candidate)

        try:
            command = parse_command(text)
        except CommandSyntaxError as error:
            result = CommandResult(False, str(error))
            action = "invalid"
        else:
            action = command.action
            result = self.dispatcher.execute(command, origin=origin,
                                             virtual_guard=check if resolver is not None else None)
        try:
            self.store.record(self.manager.list_devices(), action, result.ok)
        except (sqlite3.Error, OSError):
            self._stopped = True
            self._emit(Event("storage.failed", action, False, origin=label))
            return CommandResult(False, "Database write failed; state may be unsaved. "
                                 "Session stopped to prevent further changes.", True,
                                 CommandOutcome.UNKNOWN)
        if mutation is not None and result.ok and result.conflict is None:
            resolver.committed(mutation)
        if result.ok:
            for device in self.manager.list_devices():
                old = before[device.device_id]
                new = device.status()
                changes = tuple((key, old[key], new[key])
                                for key in ("powered", "volume", "muted", "brightness")
                                if key in old and key in new and old[key] != new[key])
                if changes:
                    self._emit(Event("device.changed", action, True, device.device_id, changes, origin=label))
        self._emit(Event("command.completed", action, result.ok, origin=label))
        if result.should_exit:
            self._stopped = True
        return result
