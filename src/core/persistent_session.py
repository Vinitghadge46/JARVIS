"""Restore simulated devices and persist CLI command outcomes."""
import sqlite3
from src.core.command_dispatcher import CommandDispatcher, CommandResult
from src.core.command_parser import CommandSyntaxError, parse_command
from src.core.device_manager import DeviceManager
from src.devices.virtual_tv import VirtualTV
from src.devices.virtual_light import VirtualLight


def restore_manager(rows):
    """Rebuild only supported virtual device types; never contact hardware."""
    manager = DeviceManager()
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
    def __init__(self, store):
        self.store = store
        self.manager = restore_manager(store.load())
        self.dispatcher = CommandDispatcher(self.manager)

    def execute_text(self, text):
        try:
            command = parse_command(text)
        except CommandSyntaxError as error:
            result = CommandResult(False, str(error))
            action = "invalid"
        else:
            action = command.action
            result = self.dispatcher.execute(command)
        try:
            self.store.record(self.manager.list_devices(), action, result.ok)
        except (sqlite3.Error, OSError):
            # RAM changes may already have occurred. Never claim durable success.
            return CommandResult(False, "Database write failed; state may be unsaved. "
                                 "Session stopped to prevent further changes.", True)
        return result
