"""Exercise routing through a non-TV simulated capability implementation."""
import unittest

from src.core.command_parser import Command, CommandSyntaxError, parse_command
from src.core.command_dispatcher import CommandDispatcher
from src.core.device_manager import DeviceManager
from src.core.permissions import CommandOrigin, PermissionPolicy
from src.devices.base_device import VirtualDevice
from src.devices.capabilities import (
    AbsoluteVolumeControl, BrightnessControl, MuteControl, RelativeVolumeControl,
)


class TestDevice(VirtualDevice, AbsoluteVolumeControl, BrightnessControl,
                 MuteControl, RelativeVolumeControl):
    def __init__(self):
        super().__init__("test-device", "Test device")
        self.calls = []

    def set_volume(self, value):
        self.calls.append(("volume", value))

    def set_brightness(self, value):
        self.calls.append(("brightness", value))

    def set_muted(self, value):
        self.calls.append(("mute", value))

    def change_volume(self, direction):
        self.calls.append(("relative_volume", direction))


class CapabilityDispatchTests(unittest.TestCase):
    def setUp(self):
        manager = DeviceManager()
        self.device = TestDevice()
        manager.register(self.device)
        manager.register(VirtualDevice("basic", "Basic"))
        self.dispatcher = CommandDispatcher(manager)

    def test_non_concrete_device_routing(self):
        for text in ("set test-device volume 25", "set test-device brightness 60",
                     "mute test-device", "unmute test-device"):
            self.assertTrue(self.dispatcher.execute(parse_command(text)).ok)
        self.assertEqual(self.device.calls, [
            ("volume", 25), ("brightness", 60), ("mute", True), ("mute", False)])

    def test_relative_parser(self):
        self.assertEqual(parse_command(" VOLUME UP TEST-DEVICE "),
                         Command("relative_volume", "test-device", "up"))
        self.assertEqual(parse_command("volume down test-device"),
                         Command("relative_volume", "test-device", "down"))

    def test_relative_invalid_grammar(self):
        for text in ("volume up", "volume sideways test-device",
                     "volume up test-device twice", "volume 2 test-device"):
            with self.subTest(text=text), self.assertRaises(CommandSyntaxError):
                parse_command(text)

    def test_relative_manual_dispatch(self):
        for direction in ("up", "down"):
            result = self.dispatcher.execute(
                Command("relative_volume", "test-device", direction))
            self.assertTrue(result.ok)
        self.assertEqual(self.device.calls, [
            ("relative_volume", "up"), ("relative_volume", "down")])

    def test_relative_invalid_direct_values(self):
        for value in (None, True, 1, "UP", "sideways", [], ""):
            with self.subTest(value=value):
                self.assertFalse(self.dispatcher.execute(
                    Command("relative_volume", "test-device", value)).ok)
        self.assertEqual(self.device.calls, [])

    def test_relative_automatic_denied(self):
        command = parse_command("volume up test-device")
        for origin in (CommandOrigin.AUTOMATION, CommandOrigin.SCHEDULE, "manual"):
            self.assertFalse(self.dispatcher.execute(command, origin=origin).ok)
        self.assertEqual(self.device.calls, [])

    def test_relative_cannot_be_added_to_automatic_policy(self):
        for field in ("automation_actions", "schedule_actions"):
            with self.assertRaises(ValueError):
                PermissionPolicy(**{field: frozenset({"relative_volume"})})

    def test_unsupported_capabilities(self):
        for text in ("volume up basic", "set basic volume 25",
                     "set basic brightness 60", "mute basic"):
            self.assertFalse(self.dispatcher.execute(parse_command(text)).ok)
        self.assertEqual(self.device.calls, [])
