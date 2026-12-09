import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from src.core.hardware_recovery import HardwareRecoveryStore
from unittest.mock import Mock, patch

from src.cli import build_dispatcher, main, run_cli
from src.communication.errors import TransportTimeout
from src.communication.sony_tv import AudioInformation, SonyTVController
from src.core.command_outcome import CommandOutcome
from src.core.command_parser import parse_command
from src.core.permissions import CommandOrigin
from src.core.hardware_policy import HardwarePolicy


class HardwareTests(unittest.TestCase):
    def setUp(self):
        self.controller = Mock(spec=SonyTVController)
        self.controller.power_status.return_value = "active"
        self.controller.audio_information.return_value = AudioInformation("external audio system", False)
        folder = self.enterContext(TemporaryDirectory())
        store = HardwareRecoveryStore(Path(folder) / 'safety.sqlite3')
        with store.guard():
            store.clear()
        with patch("src.cli.open_controller", return_value=self.controller):
            self.dispatcher = build_dispatcher(sony_tv=True, allow_mutations=True, recovery_store=store)

    def execute(self, text, **kwargs):
        return self.dispatcher.execute(parse_command(text), **kwargs)

    def test_startup_no_io(self):
        self.execute("help")
        self.execute("list")
        self.assertEqual(self.controller.mock_calls, [])

    def test_confirmation_required(self):
        for text in ("turn on sony-tv", "unmute sony-tv", "volume up sony-tv"):
            for confirm in (None, lambda: False, lambda: 1):
                self.assertFalse(self.execute(text, confirm=confirm).ok)
        self.assertEqual(self.controller.mock_calls, [])

    def test_confirmed_power(self):
        result = self.execute("turn on sony-tv", confirm=lambda: True)
        self.assertIs(result.outcome, CommandOutcome.VERIFIED)
        self.controller.set_power.assert_called_once_with(True)

    def test_confirmed_unmute(self):
        result = self.execute("unmute sony-tv", confirm=lambda: True)
        self.assertIs(result.outcome, CommandOutcome.VERIFIED)
        self.controller.set_muted.assert_called_once_with(False)

    def test_confirmed_relative_up(self):
        result = self.execute("volume up sony-tv", confirm=lambda: True)
        self.assertIs(result.outcome, CommandOutcome.ACKNOWLEDGED)
        self.controller.change_volume.assert_called_once_with("up")

    def test_down_no_confirmation(self):
        self.assertIs(self.execute("volume down sony-tv").outcome, CommandOutcome.ACKNOWLEDGED)
        self.controller.change_volume.assert_called_once_with("down")

    def test_off_and_mute_no_confirmation(self):
        self.controller.power_status.return_value = "standby"
        self.controller.audio_information.return_value = AudioInformation("external audio system", True)
        self.assertTrue(self.execute("turn off sony-tv").ok)
        self.assertTrue(self.execute("mute sony-tv").ok)
        self.controller.set_power.assert_called_once_with(False)
        self.controller.set_muted.assert_called_once_with(True)

    def test_automatic_denied_even_with_confirmation(self):
        confirm = Mock(return_value=True)
        for origin in (CommandOrigin.AUTOMATION, CommandOrigin.SCHEDULE, "manual"):
            for text in ("turn on sony-tv", "mute sony-tv", "volume up sony-tv"):
                self.assertFalse(self.execute(text, origin=origin, confirm=confirm).ok)
        confirm.assert_not_called()
        self.assertEqual(self.controller.mock_calls, [])

    def test_unsupported_denied(self):
        self.assertFalse(self.execute("set sony-tv volume 20").ok)
        self.assertFalse(self.execute("set sony-tv brightness 20").ok)
        self.assertEqual(self.controller.mock_calls, [])

    def test_uncertain_blocks_and_preserves_virtual(self):
        self.controller.change_volume.side_effect = TransportTimeout()
        self.assertIs(self.execute("volume down sony-tv").outcome, CommandOutcome.UNKNOWN)
        confirm = Mock(return_value=True)
        self.assertFalse(self.execute("turn on sony-tv", confirm=confirm).ok)
        confirm.assert_not_called()
        self.controller.set_power.assert_not_called()
        self.assertTrue(self.execute("turn on tv").ok)

    def test_cli_confirmation_per_operation(self):
        commands = iter(["volume up sony-tv", "no", "volume up sony-tv", "CONFIRM", "exit"])
        output = []
        run_cli(self.dispatcher, lambda prompt: next(commands), output.append)
        self.controller.change_volume.assert_called_once_with("up")
        self.assertTrue(any("not confirmed" in line for line in output))

    def test_noninteractive_rejected_before_config(self):
        with patch("src.cli.sys.stdin.isatty", return_value=False), patch("src.cli.open_controller") as factory:
            with self.assertRaises(SystemExit) as error:
                main(["--sony-tv", "--allow-mutations"])
            self.assertEqual(error.exception.code, 2)
            factory.assert_not_called()

    def test_flag_requires_registration(self):
        with self.assertRaises(ValueError):
            build_dispatcher(allow_mutations=True)
        with self.assertRaises(ValueError):
            HardwarePolicy(1)
