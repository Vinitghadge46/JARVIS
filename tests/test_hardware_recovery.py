import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from src.cli import build_dispatcher
from src.communication.errors import TransportTimeout
from src.communication.sony_tv import AudioInformation, SonyTVController
from src.core.command_parser import parse_command
from src.core.command_outcome import CommandOutcome
from src.core.hardware_recovery import HardwareRecoveryStore, RecoveryError
from src.core.permissions import CommandOrigin


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "safety.sqlite3"
        self.store = HardwareRecoveryStore(self.path)
        self.controller = Mock(spec=SonyTVController)
        self.controller.power_status.return_value = "active"
        self.controller.audio_information.return_value = AudioInformation("external audio system", False)
        self.dispatcher = self.build()

    def build(self):
        with patch("src.cli.open_controller", return_value=self.controller):
            return build_dispatcher(sony_tv=True, allow_mutations=True,
                                    recovery_store=HardwareRecoveryStore(self.path))

    def execute(self, text, **kwargs):
        return self.dispatcher.execute(parse_command(text), **kwargs)

    def recover(self):
        return self.execute("recover sony-tv", recover_confirm=lambda snapshot: True)

    def test_first_use_blocked(self):
        self.assertFalse(self.execute("volume down sony-tv").ok)
        self.assertEqual(self.controller.mock_calls, [])

    def test_recovery_reads_only(self):
        self.assertTrue(self.recover().ok)
        self.assertFalse(self.store.blocked())
        self.controller.change_volume.assert_not_called()
        self.controller.set_power.assert_not_called()
        self.controller.set_muted.assert_not_called()

    def test_declined_recovery(self):
        self.assertFalse(self.execute("recover sony-tv", recover_confirm=lambda snapshot: False).ok)
        self.assertTrue(self.store.blocked())

    def test_failed_readback_recovery(self):
        self.controller.power_status.side_effect = TransportTimeout()
        self.assertFalse(self.recover().ok)
        self.assertTrue(self.store.blocked())

    def test_unknown_mute_prevents_recovery(self):
        self.controller.audio_information.return_value = AudioInformation("external audio system", None)
        self.assertFalse(self.recover().ok)
        self.assertTrue(self.store.blocked())

    def test_pending_before_mutation_and_clear_after(self):
        self.assertTrue(self.recover().ok)
        self.controller.change_volume.side_effect = lambda direction: self.assertTrue(self.store.blocked())
        self.assertIs(self.execute("volume down sony-tv").outcome, CommandOutcome.ACKNOWLEDGED)
        self.assertFalse(self.store.blocked())

    def test_timeout_survives_restart(self):
        self.assertTrue(self.recover().ok)
        self.controller.change_volume.side_effect = TransportTimeout()
        self.assertIs(self.execute("volume down sony-tv").outcome, CommandOutcome.UNKNOWN)
        self.dispatcher = self.build()
        self.assertTrue(self.execute("status sony-tv").ok)
        self.assertFalse(self.execute("volume down sony-tv").ok)
        self.controller.change_volume.assert_called_once_with("down")
        self.assertTrue(self.recover().ok)
        self.controller.change_volume.assert_called_once_with("down")

    def test_interrupted_operation_retains_pending(self):
        self.assertTrue(self.recover().ok)
        self.controller.change_volume.side_effect = KeyboardInterrupt()
        with self.assertRaises(KeyboardInterrupt):
            self.execute("volume down sony-tv")
        self.assertTrue(HardwareRecoveryStore(self.path).blocked())

    def test_corrupt_storage_blocks(self):
        self.path.write_bytes(b"not sqlite")
        self.assertFalse(self.execute("volume down sony-tv").ok)
        self.assertFalse(self.recover().ok)
        self.controller.change_volume.assert_not_called()

    def test_automatic_recovery_denied(self):
        self.assertFalse(self.execute("recover sony-tv", origin=CommandOrigin.AUTOMATION,
                                      recover_confirm=lambda snapshot: True).ok)
        self.assertEqual(self.controller.mock_calls, [])

    def test_guard_excludes_other_handle(self):
        with self.store.guard():
            with self.assertRaises(RecoveryError):
                with HardwareRecoveryStore(self.path).guard():
                    self.fail("Second guard acquired")

    def test_missing_marker_blocks_again(self):
        self.assertTrue(self.recover().ok)
        self.path.unlink()
        self.assertTrue(self.store.blocked())
        self.assertFalse(self.execute("volume down sony-tv").ok)

    def test_unexpected_mutation_exception_is_unknown(self):
        self.assertTrue(self.recover().ok)
        self.controller.change_volume.side_effect = RuntimeError("private detail")
        result = self.execute("volume down sony-tv")
        self.assertIs(result.outcome, CommandOutcome.UNKNOWN)
        self.assertNotIn("private detail", result.message)
        self.assertTrue(self.store.blocked())

    def test_expired_recovery_confirmation(self):
        from src.devices.sony_tv_device import SonyTVDevice
        now = [100]
        device = SonyTVDevice("sony-tv", "Sony TV", self.controller,
                              clock=lambda: now[0], recovery_store=self.store)
        def confirm(snapshot):
            now[0] += 11
            return True
        self.assertFalse(device.recover(confirm))
        self.assertTrue(self.store.blocked())
        self.controller.set_power.assert_not_called()

    def test_pending_write_failure_prevents_mutation(self):
        self.assertTrue(self.recover().ok)
        with patch.object(HardwareRecoveryStore, "mark_pending", side_effect=RecoveryError()):
            self.assertIs(self.execute("volume down sony-tv").outcome, CommandOutcome.REJECTED)
        self.controller.change_volume.assert_not_called()

    def test_clear_failure_after_mutation_is_unknown(self):
        self.assertTrue(self.recover().ok)
        with patch.object(HardwareRecoveryStore, "clear", side_effect=RecoveryError()):
            self.assertIs(self.execute("volume down sony-tv").outcome, CommandOutcome.UNKNOWN)
        self.assertTrue(self.store.blocked())
        self.controller.change_volume.assert_called_once_with("down")
