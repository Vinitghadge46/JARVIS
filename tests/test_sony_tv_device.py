import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from src.core.hardware_recovery import HardwareRecoveryStore
from unittest.mock import Mock

from src.communication.errors import TransportTimeout
from src.communication.sony_tv import AudioInformation, SonyTVController, UnsupportedTVOperation
from src.core.command_outcome import CommandOutcome
from src.core.command_dispatcher import CommandDispatcher
from src.core.command_parser import parse_command
from src.core.device_manager import DeviceManager
from src.devices.capabilities import AbsoluteVolumeControl, MuteControl, RelativeVolumeControl
from src.devices.sony_tv_device import SonyTVDevice


class SonyDeviceTests(unittest.TestCase):
    def setUp(self):
        self.now = 100
        self.controller = Mock(spec=SonyTVController)
        self.controller.power_status.return_value = "active"
        self.controller.audio_information.return_value = AudioInformation("external audio system", False)
        folder = self.enterContext(TemporaryDirectory())
        store = HardwareRecoveryStore(Path(folder) / 'safety.sqlite3')
        with store.guard():
            store.clear()
        self.device = SonyTVDevice("sony", "Sony TV", self.controller, clock=lambda: self.now, recovery_store=store)

    def test_initial_state_no_io(self):
        state = self.device.status()
        self.assertIsNone(state["online"])
        self.assertIsNone(state["powered"])
        self.assertIsNone(state["muted"])
        self.assertEqual(state["observations"]["volume"]["quality"], "unsupported")
        self.assertEqual(self.controller.mock_calls, [])

    def test_capabilities(self):
        self.assertIsInstance(self.device, MuteControl)
        self.assertIsInstance(self.device, RelativeVolumeControl)
        self.assertNotIsInstance(self.device, AbsoluteVolumeControl)

    def test_refresh_and_expiration(self):
        state = self.device.refresh_status()
        self.assertIs(state["powered"], True)
        self.assertIs(state["muted"], False)
        self.now += 10
        state = self.device.status()
        self.assertIsNone(state["powered"])
        self.assertIs(state["observations"]["powered"]["last_known"], True)
        self.controller.power_status.assert_called_once_with()

    def test_remote_change(self):
        self.device.refresh_status()
        self.controller.power_status.return_value = "standby"
        self.assertIs(self.device.refresh_status()["powered"], False)

    def test_failed_refresh_invalidates(self):
        self.device.refresh_status()
        self.controller.audio_information.side_effect = TransportTimeout()
        with self.assertRaises(TransportTimeout):
            self.device.refresh_status()
        self.assertIsNone(self.device.status()["online"])
        self.assertIsNone(self.device.status()["powered"])

    def test_power_verified(self):
        self.assertIs(self.device.set_power(True), CommandOutcome.VERIFIED)
        self.controller.set_power.assert_called_once_with(True)

    def test_mute_verified(self):
        self.controller.audio_information.return_value = AudioInformation("TV speakers", True)
        self.assertIs(self.device.set_muted(True), CommandOutcome.VERIFIED)
        self.controller.set_muted.assert_called_once_with(True)

    def test_relative_acknowledged(self):
        self.assertIs(self.device.change_volume("down"), CommandOutcome.ACKNOWLEDGED)
        self.controller.change_volume.assert_called_once_with("down")
        self.assertIsNone(self.device.status()["volume"])

    def test_unsupported_relative_rejected(self):
        self.controller.change_volume.side_effect = UnsupportedTVOperation()
        self.assertIs(self.device.change_volume("up"), CommandOutcome.REJECTED)

    def test_unknown_mutation_blocks_next(self):
        self.controller.set_power.side_effect = TransportTimeout()
        self.assertIs(self.device.set_power(True), CommandOutcome.UNKNOWN)
        self.assertIs(self.device.set_power(False), CommandOutcome.REJECTED)
        self.controller.set_power.assert_called_once_with(True)
        self.assertTrue(self.device.status()["mutation_blocked"])

    def test_readback_failure_acknowledged_and_blocked(self):
        self.controller.power_status.side_effect = TransportTimeout()
        self.assertIs(self.device.set_power(True), CommandOutcome.ACKNOWLEDGED)
        self.assertTrue(self.device.status()["mutation_blocked"])
        self.controller.set_power.assert_called_once_with(True)

    def test_readback_mismatch_blocks(self):
        self.assertIs(self.device.set_power(False), CommandOutcome.ACKNOWLEDGED)
        self.assertTrue(self.device.status()["mutation_blocked"])

    def test_invalid_values_no_io(self):
        for method, value in ((self.device.set_power, 1), (self.device.set_muted, 0),
                              (self.device.change_volume, "sideways")):
            with self.assertRaises(ValueError):
                method(value)
        self.assertEqual(self.controller.mock_calls, [])

    def test_dispatch_cannot_mutate_adapter_yet(self):
        manager = DeviceManager()
        manager.register(self.device)
        dispatcher = CommandDispatcher(manager)
        for command in ("turn on sony", "mute sony", "volume up sony"):
            self.assertFalse(dispatcher.execute(parse_command(command)).ok)
        self.assertEqual(self.controller.mock_calls, [])
