import json
import unittest
from src.core.command_dispatcher import CommandDispatcher
from src.core.command_parser import Command, parse_command
from src.core.device_manager import DeviceManager
from src.devices.virtual_tv import VirtualTV
from src.devices.virtual_light import VirtualLight


class DispatcherTests(unittest.TestCase):
    def setUp(self):
        manager = DeviceManager()
        self.tv = VirtualTV("demo-tv", "TV")
        self.light = VirtualLight("demo-light", "Light")
        manager.register(self.tv)
        manager.register(self.light)
        self.dispatcher = CommandDispatcher(manager)

    def run_command(self, text):
        return self.dispatcher.execute(parse_command(text))

    def test_power_and_status(self):
        self.assertTrue(self.run_command("turn on tv").ok)
        self.assertTrue(json.loads(self.run_command("status demo-tv").message)["powered"])
        self.assertTrue(self.run_command("turn off tv").ok)
        self.assertFalse(self.tv.status()["powered"])

    def test_device_specific_controls(self):
        for text in ("set tv volume 45", "mute tv", "set light brightness 70"):
            self.assertTrue(self.run_command(text).ok)
        self.assertEqual(self.tv.status()["volume"], 45)
        self.assertTrue(self.tv.status()["muted"])
        self.assertEqual(self.light.status()["brightness"], 70)
        self.assertTrue(self.run_command("unmute tv").ok)
        self.assertFalse(self.tv.status()["muted"])

    def test_unknown_device_and_unsupported_capability(self):
        before = self.light.status()
        self.assertFalse(self.run_command("turn on missing").ok)
        self.assertFalse(self.run_command("set light volume 20").ok)
        self.assertFalse(self.run_command("mute light").ok)
        self.assertEqual(self.light.status(), before)

    def test_offline_isolation_and_recovery(self):
        self.tv.set_online(False)
        before = self.tv.status()
        self.assertFalse(self.run_command("turn on tv").ok)
        self.assertFalse(self.run_command("set tv volume 50").ok)
        self.assertEqual(self.tv.status(), before)
        self.assertTrue(self.run_command("status tv").ok)
        self.assertTrue(self.run_command("turn on light").ok)
        self.tv.set_online(True)
        self.assertTrue(self.run_command("turn on tv").ok)

    def test_direct_command_validation(self):
        before = self.tv.status()
        for command in (Command("power", "tv", 1), Command("volume", "tv", True),
                        Command("volume", "tv", 101), Command("unknown", "tv"),
                        Command("status", "tv", 1), Command("exit", "tv"),
                        Command("power", None, True)):
            self.assertFalse(self.dispatcher.execute(command).ok)
        self.assertEqual(self.tv.status(), before)

    def test_global_commands(self):
        self.assertIn("Commands:", self.run_command("help").message)
        self.assertEqual(len(json.loads(self.run_command("list").message)), 2)
        self.assertTrue(self.run_command("exit").should_exit)
