"""Cross-layer regression checks; no real hardware or network required."""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

from src.communication.sony_tv import SonyTVController, AudioInformation
from src.communication.errors import TransportTimeout
from src.core.command_dispatcher import CommandDispatcher
from src.core.command_parser import parse_command
from src.core.command_outcome import CommandOutcome
from src.core.device_manager import DeviceManager
from src.core.hardware_policy import HardwarePolicy
from src.core.hardware_recovery import HardwareRecoveryStore
from src.core.permissions import CommandOrigin
from src.core.safety_policy import DeviceLimits, DeviceSafetyPolicy
from src.devices.sony_tv_device import SonyTVDevice
from src.devices.virtual_tv import VirtualTV


class ReconciliationTests(unittest.TestCase):
    def setUp(self):
        self.controller = Mock(spec=SonyTVController)
        self.controller.power_status.return_value = "active"
        self.controller.audio_information.return_value = AudioInformation("external audio system", False)
        folder = self.enterContext(TemporaryDirectory())
        self.store = HardwareRecoveryStore(Path(folder) / "safety.sqlite3")
        with self.store.guard():
            self.store.clear()
        self.manager = DeviceManager()
        self.manager.register(VirtualTV("demo-tv", "Virtual TV"))
        self.manager.register(SonyTVDevice("sony-tv", "Sony TV", self.controller,
                                          recovery_store=self.store))
        self.dispatcher = CommandDispatcher(
            self.manager, safety_policy=DeviceSafetyPolicy((DeviceLimits("demo-tv", max_volume=30),)),
            allow_physical_reads=True, hardware_policy=HardwarePolicy(True))

    def execute(self, text, **kwargs):
        return self.dispatcher.execute(parse_command(text), **kwargs)

    def test_physical_limits_rejected_without_io(self):
        with self.assertRaises(ValueError):
            CommandDispatcher(self.manager, safety_policy=DeviceSafetyPolicy((DeviceLimits("sony-tv"),)))
        self.assertEqual(self.controller.mock_calls, [])

    def test_virtual_limit_and_physical_confirmation(self):
        self.assertFalse(self.execute("set tv volume 31").ok)
        self.assertFalse(self.execute("volume up sony-tv").ok)
        self.assertEqual(self.controller.mock_calls, [])
        self.assertTrue(self.execute("set tv volume 30").ok)
        self.assertIs(self.execute("volume up sony-tv", confirm=lambda: True).outcome,
                      CommandOutcome.ACKNOWLEDGED)
        self.controller.change_volume.assert_called_once_with("up")

    def test_automatic_physical_denial(self):
        confirm = Mock(return_value=True)
        for origin in (CommandOrigin.AUTOMATION, CommandOrigin.SCHEDULE):
            self.assertFalse(self.execute("turn on sony-tv", origin=origin, confirm=confirm).ok)
        confirm.assert_not_called()
        self.assertEqual(self.controller.mock_calls, [])

    def test_unknown_physical_outcome_preserves_virtual_safety(self):
        self.controller.change_volume.side_effect = TransportTimeout()
        self.assertIs(self.execute("volume down sony-tv").outcome, CommandOutcome.UNKNOWN)
        self.assertTrue(self.store.blocked())
        self.assertFalse(self.execute("turn on sony-tv", confirm=lambda: True).ok)
        self.controller.set_power.assert_not_called()
        self.assertFalse(self.execute("set tv volume 31").ok)
        self.assertTrue(self.execute("set tv volume 30").ok)
