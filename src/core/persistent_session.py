"""Restore simulated devices and persist CLI command outcomes."""
import sqlite3
from dataclasses import replace
from datetime import datetime, timezone
from time import monotonic
from src.core.audit import AuditEvent, new_correlation_id, valid_id
from src.core.permissions import CommandOrigin, origin_label
from src.core.event_bus import Event, EventBus
from src.core.command_dispatcher import CommandDispatcher, CommandResult, canonical_device_id
from src.core.command_outcome import CommandOutcome
from src.core.command_parser import (
    CommandSyntaxError, OverrideActivation, OverrideCancellation, parse_persistent_command,
)
from src.core.conflict_resolver import VirtualMutation
from src.core.device_manager import DeviceManager
from src.core.manual_override import ManualOverrides
from src.core.operation_intent import OperationIntent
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
        store.verify_integrity()
        rows = store.load()
        self.manager = restore_manager(rows)
        self.dispatcher = CommandDispatcher(self.manager, policy, safety_policy)
        self.event_bus = event_bus if event_bus is not None else EventBus()
        self.last_event_failures = 0
        self._executing = False
        self._stopped = False
        self.storage_uncertain = False
        self._blocked = self._pending_operations(self.manager)
        if self._blocked and not rows:
            raise ValueError("Pending operations require committed virtual snapshots")
        self._overrides = ManualOverrides(store, self._override_key, wall_clock, monotonic_clock)
        if self._blocked:
            store.record_audit(AuditEvent("operation.interrupted", "interrupted", row[7], row[3], row[4], row[2], row[0])
                               for row in store.operation_rows() if row[5] == "pending")

    @property
    def blocked_devices(self):
        return tuple(sorted(self._blocked))

    def _pending_operations(self, manager):
        pending = {}
        for row in self.store.operation_rows():
            intent = OperationIntent.restore(*row)
            if row[5] != "pending":
                continue
            device = manager.get(intent.device_id)
            field = VirtualMutation(intent.device_id, intent.action, False).property_key[1]
            if canonical_device_id(intent.device_id) != intent.device_id or field not in device.status():
                raise ValueError("Invalid pending operation target")
            pending.setdefault(intent.device_id, []).append(intent.operation_id)
        return pending

    @staticmethod
    def _snapshots(manager):
        return {device.device_id: device.status() for device in manager.list_devices()}

    @staticmethod
    def _matches_mutation(mutation, before, after):
        device_id, field = mutation.property_key
        value = mutation.value
        if mutation.action == "relative_volume":
            old = before[device_id].get(field)
            value = after[device_id].get(field)
            if type(old) is not int or type(value) is not int or not 0 <= value <= 100:
                return False
            if mutation.value == "up" and not (value > old or value == old == 100):
                return False
            if mutation.value == "down" and not (value < old or value == old == 0):
                return False
        expected = {**before, device_id: {**before[device_id], field: value}}
        return type(after[device_id].get(field)) is type(value) and after == expected

    def verify_committed_state(self, *, expected=None, pending_operation=None):
        """Validate the database and compare durable settings with trusted in-memory state."""
        self.store.verify_integrity()
        restored = restore_manager(self.store.load())
        durable = self._snapshots(restored)
        current = self._snapshots(self.manager)
        excluded_device = pending_operation.device_id if pending_operation else None

        def settings(snapshots, exclude):
            return {device_id: {field: value for field, value in snapshot.items() if field != "online"}
                    for device_id, snapshot in snapshots.items() if device_id != exclude}

        if (settings(durable, excluded_device) != settings(current, excluded_device)
                or (expected is not None and settings(durable, None) != settings(expected, None))):
            raise ValueError("Current virtual state does not match committed snapshots")
        self._overrides.verify_storage()
        expected_pending = dict(self._blocked)
        if pending_operation is not None:
            expected_pending[pending_operation.device_id] = [pending_operation.operation_id]
        if self._pending_operations(restored) != expected_pending:
            raise ValueError("Pending operation records changed outside the session")
        return restored

    def _override_key(self, target, field):
        device_id = canonical_device_id(target)
        try:
            device = self.manager.get(device_id)
        except KeyError:
            return None
        if field in device.status():
            return device_id, field
        return None

    def expire_overrides(self, *, origin=CommandOrigin.MANUAL, correlation_id=None):
        """Record due expirations before a command or an idle scheduler poll."""
        if not self._stopped:
            try:
                self._overrides.expire(correlation_id, origin_label(origin))
            except (sqlite3.Error, OSError, ValueError):
                return self.storage_failure("override.expire", origin_label(origin))
        return None

    def execute_text(self, text, *, origin=CommandOrigin.MANUAL, resolver=None, correlation_id=None, subject=None):
        if self._executing:
            return CommandResult(False, "Nested commands are not supported")
        if self._stopped:
            return CommandResult(False, "Session stopped", True)
        correlation = new_correlation_id() if correlation_id is None else correlation_id
        if not valid_id(correlation):
            return CommandResult(False, "Invalid audit correlation")
        self._executing = True
        self.last_event_failures = 0
        try:
            result = (self.expire_overrides(origin=origin, correlation_id=correlation)
                      or self._execute(text, origin, resolver, correlation, subject))
            return replace(result, correlation_id=correlation)
        finally:
            self._executing = False

    def _emit(self, event):
        self.last_event_failures += self.event_bus.publish(event)

    def audit_only(self, events, action, origin):
        """Record decisions with no accompanying state transaction."""
        try:
            self.store.record_audit(events)
        except (sqlite3.Error, OSError):
            return self.storage_failure(action, origin)
        return None

    def storage_failure(self, action, label, operation_id=None, *,
                        reason="Database write failed; state may be unsaved."):
        self._stopped = True
        self.storage_uncertain = True
        self._emit(Event("storage.failed", action, False, origin=label, operation_id=operation_id))
        return CommandResult(False, reason + " Session stopped to prevent further changes.", True,
                             CommandOutcome.UNKNOWN, operation_id=operation_id)

    def _isolate_operation(self, operation, before):
        """Discard only uncommitted simulated state after verifying unrelated snapshots."""
        target = operation.device_id
        try:
            restored = self.verify_committed_state(expected=before, pending_operation=operation)
            device = restored.get(target)
            device.set_online(before[target]["online"])
            self.manager.restore_virtual(device)
        except (sqlite3.Error, OSError, ValueError, KeyError, TypeError):
            return self.storage_failure(operation.action, operation.origin, operation.operation_id,
                                        reason="Could not reconcile virtual state with the database.")
        self._blocked[target] = [operation.operation_id]
        failure = self.audit_only((AuditEvent("operation.interrupted", "uncertain", operation.correlation_id,
                                             operation.origin, operation.action, target, operation.operation_id),),
                                  operation.action, operation.origin)
        if failure is not None:
            return replace(failure, operation_id=operation.operation_id)
        self._emit(Event("operation.uncertain", operation.action, False, target,
                         origin=operation.origin, operation_id=operation.operation_id,
                         correlation_id=operation.correlation_id))
        return CommandResult(False, "Virtual operation uncertain. Device blocked until explicit recovery.",
                             outcome=CommandOutcome.UNKNOWN, operation_id=operation.operation_id)

    def _recover_virtual(self, target, origin, correlation):
        canonical = canonical_device_id(target)
        device_id = canonical if any(d.device_id == canonical for d in self.manager.list_devices()) else None
        operation_ids = self._blocked.get(device_id)
        label = origin_label(origin)
        if origin is not CommandOrigin.MANUAL:
            result = CommandResult(False, "Permission denied", audit_code="permission_denied")
        elif device_id is None:
            result = CommandResult(False, "Unknown virtual device", audit_code="rejected")
        elif not operation_ids:
            result = CommandResult(True, "No pending operation for this virtual device", audit_code="no_pending")
        else:
            result = None
        if result is not None:
            event = AuditEvent("recovery.result", result.audit_code, correlation, label, "recover_virtual", device_id)
            return self.audit_only((event,), "recover_virtual", label) or result
        try:
            self.verify_committed_state()
            events = [AuditEvent("recovery.result", "recovered", row[7], label, "recover_virtual", device_id, row[0])
                      for row in self.store.operation_rows() if row[0] in operation_ids]
            if all(event.correlation_id != correlation for event in events):
                events.append(AuditEvent("recovery.result", "recovered", correlation, label,
                                         "recover_virtual", device_id, operation_ids[0]))
            self.store.recover_operations(operation_ids, events)
        except (sqlite3.Error, OSError, ValueError, KeyError, TypeError):
            return self.storage_failure("recover_virtual", origin_label(origin),
                                        reason="Could not verify committed state or confirm recovery.")
        del self._blocked[device_id]
        for operation_id in operation_ids:
            self._emit(Event("recovery.completed", "recover_virtual", True, device_id,
                             origin=label, operation_id=operation_id, correlation_id=correlation))
        return CommandResult(True, "Virtual device recovered from its committed snapshot")

    def _execute(self, text, origin, resolver, correlation, subject):
        label = origin_label(origin)
        before = self._snapshots(self.manager)
        mutation = None
        operation = None
        intent_confirmed = False
        override_event = None
        deadline = None
        target = None

        try:
            request = parse_persistent_command(text)
        except CommandSyntaxError as error:
            request = None
            result = CommandResult(False, str(error))
            action = "invalid"
        if isinstance(request, OverrideCancellation):
            action = "override.cancel"
            target = canonical_device_id(request.target)
            if origin is not CommandOrigin.MANUAL:
                result = CommandResult(False, "Permission denied", audit_code="permission_denied")
            else:
                key = self._override_key(request.target, request.field)
                try:
                    override_event = self._overrides.cancellation(key)
                except ValueError:
                    result = CommandResult(False, "Override clock could not be validated")
                else:
                    result = (CommandResult(True, "Manual override cancelled") if override_event
                              else CommandResult(False, "No active override for that device property"))
        elif request is not None:
            command = request.command if isinstance(request, OverrideActivation) else request
            action = command.action
            target = canonical_device_id(command.target) if command.target is not None else None
            if action == "recover_virtual":
                return self._recover_virtual(command.target, origin, correlation)
            if isinstance(request, OverrideActivation) and origin is not CommandOrigin.MANUAL:
                result = CommandResult(False, "Permission denied", audit_code="permission_denied")
                action = "override.activate"
            else:
                def check(candidate, current):
                    nonlocal mutation, operation, intent_confirmed, override_event, deadline
                    mutation = candidate
                    if candidate.device_id in self._blocked:
                        return CommandResult(False, "Virtual device blocked. Use recover virtual <device>.",
                                             audit_code="recovery_blocked")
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
                    operation = OperationIntent.create(candidate, origin, correlation)
                    self.store.begin_operation(operation, self.manager.list_devices())
                    intent_confirmed = True
                    return None

                try:
                    result = self.dispatcher.execute(command, origin=origin, virtual_guard=check)
                except (sqlite3.Error, OSError):
                    failure = self.storage_failure(action, label, operation.operation_id if operation else None)
                    if operation is not None and not intent_confirmed:
                        return replace(failure, message="Operation intent could not be confirmed. "
                                       "Device mutation was not attempted. Session stopped.")
                    return failure
                except Exception:
                    if not intent_confirmed:
                        raise
                    return self._isolate_operation(operation, before)
                if operation is not None:
                    after = self._snapshots(self.manager)
                    verified = self._matches_mutation(mutation, before, after) if result.ok else after == before
                    if not verified:
                        return self._isolate_operation(operation, before)
                    result = replace(result, operation_id=operation.operation_id,
                                     outcome=CommandOutcome.VERIFIED if result.ok else CommandOutcome.FAILED)
                if action == "help" and result.ok:
                    result = replace(result, message=result.message +
                                     "\nOverride: override <seconds> <absolute device command> (1-3600 seconds)"
                                     "\nCancel: cancel override <device> <powered|muted|volume|brightness>"
                                     "\nRecovery: recover virtual <device>")
        if not result.ok:
            override_event = None
        try:
            changes = {}
            if override_event is not None:
                changes["override_event"] = override_event
            if operation is not None:
                changes["operation_id"] = operation.operation_id
            status = result.audit_code or (result.status if result.conflict else
                     {CommandOutcome.UNKNOWN: "uncertain", CommandOutcome.FAILED: "execution_failed"}
                     .get(result.outcome, result.outcome.value))
            changes["audit_event"] = AuditEvent("rule.result" if origin is CommandOrigin.AUTOMATION else "command.result",
                                                status, correlation, label, action, target if target in before else None,
                                                result.operation_id, subject)
            self.store.record(self.manager.list_devices(), action, result.ok, **changes)
        except (sqlite3.Error, OSError):
            return self.storage_failure(action, label, result.operation_id)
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
                    self._emit(Event("device.changed", action, True, device.device_id, changes,
                                     origin=label, operation_id=result.operation_id, correlation_id=correlation))
        self._emit(Event("command.completed", action, result.ok,
                         device_id=mutation.device_id if mutation else None, origin=label,
                         operation_id=result.operation_id, correlation_id=correlation))
        if result.should_exit:
            self._stopped = True
        return result
