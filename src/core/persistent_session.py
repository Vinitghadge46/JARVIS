"""Restore simulated devices and persist CLI command outcomes."""
import sqlite3
from dataclasses import replace
from datetime import datetime, timezone
from time import monotonic
from src.core.permissions import CommandOrigin, origin_label
from src.core.event_bus import Event, EventBus
from src.core.command_dispatcher import CommandDispatcher, CommandResult, canonical_device_id
from src.core.command_outcome import CommandOutcome
from src.core.command_parser import (
    CommandSyntaxError, OverrideActivation, OverrideCancellation, parse_persistent_command,
)
from src.core.device_manager import DeviceManager
from src.core.manual_override import ManualOverrides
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
    def __init__(self, store, event_bus=None, policy=None, safety_policy=None, *,
                 wall_clock=lambda: datetime.now(timezone.utc), monotonic_clock=monotonic):
        self.store = store
        self.manager = restore_manager(store.load())
        self.dispatcher = CommandDispatcher(self.manager, policy, safety_policy)
        self.event_bus = event_bus if event_bus is not None else EventBus()
        self.last_event_failures = 0
        self._executing = False
        self._stopped = False
        self._overrides = ManualOverrides(store, self._override_key, wall_clock, monotonic_clock)

    def _override_key(self, target, field):
        device_id = canonical_device_id(target)
        try:
            device = self.manager.get(device_id)
        except KeyError:
            return None
        if field in device.status():
            return device_id, field
        return None

    def expire_overrides(self, *, origin=CommandOrigin.MANUAL):
        """Record due expirations before a command or an idle scheduler poll."""
        if not self._stopped:
            try:
                self._overrides.expire()
            except (sqlite3.Error, OSError, ValueError):
                return self._storage_failure("override.expire", origin_label(origin))
        return None

    def execute_text(self, text, *, origin=CommandOrigin.MANUAL, resolver=None):
        if self._executing:
            return CommandResult(False, "Nested commands are not supported")
        if self._stopped:
            return CommandResult(False, "Session stopped", True)
        self._executing = True
        self.last_event_failures = 0
        try:
            return self.expire_overrides(origin=origin) or self._execute(text, origin, resolver)
        finally:
            self._executing = False

    def _emit(self, event):
        self.last_event_failures += self.event_bus.publish(event)

    def _storage_failure(self, action, label):
        self._stopped = True
        self._emit(Event("storage.failed", action, False, origin=label))
        return CommandResult(False, "Database write failed; state may be unsaved. "
                             "Session stopped to prevent further changes.", True,
                             CommandOutcome.UNKNOWN)

    def _execute(self, text, origin, resolver):
        label = origin_label(origin)
        before = {d.device_id: d.status() for d in self.manager.list_devices()}
        mutation = None
        override_event = None
        deadline = None

        try:
            request = parse_persistent_command(text)
        except CommandSyntaxError as error:
            request = None
            result = CommandResult(False, str(error))
            action = "invalid"
        if isinstance(request, OverrideCancellation):
            action = "override.cancel"
            if origin is not CommandOrigin.MANUAL:
                result = CommandResult(False, "Permission denied")
            else:
                key = self._override_key(request.target, request.field)
                try:
                    override_event = self._overrides.cancellation(key)
                except ValueError as error:
                    return CommandResult(False, str(error))
                result = (CommandResult(True, "Manual override cancelled") if override_event
                          else CommandResult(False, "No active override for that device property"))
        elif request is not None:
            command = request.command if isinstance(request, OverrideActivation) else request
            action = command.action
            if isinstance(request, OverrideActivation) and origin is not CommandOrigin.MANUAL:
                result = CommandResult(False, "Permission denied")
                action = "override.activate"
            else:
                def check(candidate, current):
                    nonlocal mutation, override_event, deadline
                    mutation = candidate
                    if origin is not CommandOrigin.MANUAL:
                        disposition = self._overrides.check(candidate, current)
                        if disposition is not None:
                            return disposition
                    if resolver is not None:
                        disposition = resolver.check(candidate)
                        if disposition is not None:
                            return disposition
                    if isinstance(request, OverrideActivation):
                        override_event, deadline = self._overrides.activation(candidate, request.seconds)
                    return None

                result = self.dispatcher.execute(command, origin=origin, virtual_guard=check)
                if action == "help" and result.ok:
                    result = replace(result, message=result.message +
                                     "\nOverride: override <seconds> <absolute device command> (1-3600 seconds)"
                                     "\nCancel: cancel override <device> <powered|muted|volume|brightness>")
        if not result.ok:
            override_event = None
        try:
            if override_event is None:
                self.store.record(self.manager.list_devices(), action, result.ok)
            else:
                self.store.record(self.manager.list_devices(), action, result.ok, override_event=override_event)
        except (sqlite3.Error, OSError):
            return self._storage_failure(action, label)
        if override_event is not None:
            if deadline is None:
                self._overrides.committed_cancellation(override_event)
            else:
                self._overrides.committed_activation(override_event, deadline)
                result = replace(result, message=f"Manual override active for {request.seconds} seconds. "
                                                 + result.message)
        if resolver is not None and mutation is not None and result.ok and result.conflict is None:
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
