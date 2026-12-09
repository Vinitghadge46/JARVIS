"""Unit tests of the controller and both console entry points."""

import contextlib
import io
import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from src.core.hardware_recovery import HardwareRecoveryStore
from unittest.mock import Mock, call, patch

from src.communication.errors import InvalidResponse, TransportTimeout
from src.communication.sony_tv import AudioInformation, SonyTVController, UnsupportedTVOperation
from src.sony_tv_diagnostic import main as diagnostic_main
from src.sony_tv_manual import main as manual_main, run_session


class SonyTVControllerTests(unittest.TestCase):
    def setUp(self):
        self.rpc = Mock()
        self.ircc = Mock()
        self.controller = SonyTVController(self.rpc, self.ircc)

    def test_system_information_omits_unique_fields(self):
        self.rpc.call.return_value = [{"model": "KDL-50W800D", "serial": "fixture-secret"}]
        self.assertEqual(self.controller.system_information(), "KDL-50W800D")
        self.rpc.call.assert_called_once_with("system", "getSystemInformation")
        self.rpc.call.return_value = [{"model": "fixture-secret"}]
        self.assertEqual(self.controller.system_information(), "unrecognized model")

    def test_power_status_and_invalid_reply(self):
        self.rpc.call.return_value = [{"status": "standby"}]
        self.assertEqual(self.controller.power_status(), "standby")
        self.rpc.call.return_value = [{"status": []}]
        with self.assertRaises(InvalidResponse):
            self.controller.power_status()

    def test_audio_reports_output_and_mute_without_volume(self):
        self.rpc.call.side_effect = [
            [[{"target": "outputTerminal", "currentValue": "audioSystem"}]],
            [[{"target": "speaker", "mute": True, "volume": 23},
              {"target": "headphone", "mute": True, "volume": 7}]],
        ]
        self.assertEqual(self.controller.audio_information(),
                         AudioInformation("external audio system", True))
        self.assertEqual(self.rpc.call.call_args_list, [
            call("audio", "getSoundSettings", [{"target": "outputTerminal"}], version="1.1"),
            call("audio", "getVolumeInformation"),
        ])

    def test_disagreeing_mute_flags_report_unknown(self):
        self.rpc.call.side_effect = [
            [[{"target": "outputTerminal", "currentValue": "unrecognized"}]],
            [[{"target": "speaker", "mute": True}, {"target": "headphone", "mute": False}]],
        ]
        self.assertEqual(self.controller.audio_information(),
                         AudioInformation("unrecognized output", None))

    def test_invalid_audio_result(self):
        self.rpc.call.side_effect = [
            [[{"target": "outputTerminal", "currentValue": "audioSystem"}]],
            [[{"target": "speaker", "mute": "false"}]],
        ]
        with self.assertRaises(InvalidResponse):
            self.controller.audio_information()

    def test_power_and_mute_send_once_each(self):
        self.rpc.call.side_effect = [[], [], [0], [0]]
        self.controller.set_power(True)
        self.controller.set_power(False)
        self.controller.set_muted(True)
        self.controller.set_muted(False)
        self.assertEqual(self.rpc.call.call_args_list, [
            call("system", "setPowerStatus", [{"status": True}]),
            call("system", "setPowerStatus", [{"status": False}]),
            call("audio", "setAudioMute", [{"status": True}]),
            call("audio", "setAudioMute", [{"status": False}]),
        ])

    def test_invalid_acknowledgements_do_not_retry(self):
        self.rpc.call.side_effect = [[0], [False]]
        with self.assertRaises(InvalidResponse):
            self.controller.set_power(False)
        with self.assertRaises(InvalidResponse):
            self.controller.set_muted(True)
        self.assertEqual(self.rpc.call.call_count, 2)

    def test_invalid_mutation_input_sends_nothing(self):
        for operation, argument in ((self.controller.set_power, 1),
                                    (self.controller.set_muted, "yes"),
                                    (self.controller.change_volume, "maximum")):
            with self.assertRaises(ValueError):
                operation(argument)
        self.rpc.call.assert_not_called()
        self.ircc.send.assert_not_called()

    def test_advertised_relative_commands_and_dispatch(self):
        self.rpc.call.return_value = [{}, [
            {"name": "OtherCommand", "value": "unused"},
            {"name": "VolumeUp", "value": "AQ=="},
            {"name": "VolumeDown", "value": "Ag=="},
        ]]
        self.assertEqual(self.controller.remote_capabilities(), ("VolumeDown", "VolumeUp"))
        self.ircc.send.assert_not_called()
        self.controller.change_volume("down")
        self.ircc.send.assert_called_once_with("VolumeDown", "Ag==")

    def test_missing_capability_never_sends_ircc(self):
        self.rpc.call.return_value = [{}, [{"name": "VolumeDown", "value": "Ag=="}]]
        with self.assertRaises(UnsupportedTVOperation):
            self.controller.change_volume("up")
        self.ircc.send.assert_not_called()

    def test_ambiguous_or_invalid_discovery_never_sends_ircc(self):
        samples = (
            [{}, [{"name": "VolumeUp", "value": "fixture-secret"}]],
            [{}, [{"name": "VolumeUp", "value": "Ag=="}] * 2],
            [{}, [{"name": name, "value": "Ag=="} for name in ("VolumeUp", "VolumeDown")]],
        )
        for result in samples:
            self.rpc.call.return_value = result
            with self.assertRaises(InvalidResponse) as caught:
                self.controller.change_volume("up")
            self.assertNotIn("fixture-secret", str(caught.exception))
        self.ircc.send.assert_not_called()


class SonyTVConsoleTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(TemporaryDirectory())
        self.store = HardwareRecoveryStore(Path(folder) / 'safety.sqlite3')
        with self.store.guard():
            self.store.clear()
        self.controller = Mock()
        self.controller.system_information.return_value = "KDL-50W800D"
        self.controller.power_status.return_value = "active"
        self.controller.audio_information.return_value = AudioInformation(
            "external audio system", False
        )
        self.controller.remote_capabilities.return_value = ("VolumeDown", "VolumeUp")

    def test_diagnostic_has_only_four_fixed_reads(self):
        output = io.StringIO()
        with (patch("sys.argv", ["diagnostic"]),
              patch("src.sony_tv_diagnostic.open_controller", return_value=self.controller),
              contextlib.redirect_stdout(output)):
            self.assertEqual(diagnostic_main(), 0)
        self.assertEqual(self.controller.mock_calls, [
            call.system_information(), call.power_status(),
            call.audio_information(), call.remote_capabilities(),
        ])
        self.assertIn("external audio system", output.getvalue())

    def test_diagnostic_timeout_sanitizes_and_stops(self):
        self.controller.power_status.side_effect = TransportTimeout("fixture-secret")
        output = io.StringIO()
        with (patch("sys.argv", ["diagnostic"]),
              patch("src.sony_tv_diagnostic.open_controller", return_value=self.controller),
              contextlib.redirect_stdout(output)):
            self.assertEqual(diagnostic_main(), 1)
        self.assertEqual(self.controller.mock_calls, [call.system_information(), call.power_status()])
        self.assertIn("timed out", output.getvalue())
        self.assertNotIn("fixture-secret", output.getvalue())

    def test_manual_mutations_disabled_by_default(self):
        read = Mock(side_effect=["power on", "mute", "volume down", "status", "quit"])
        output = []
        self.assertEqual(run_session(self.controller, read=read, write=output.append), 0)
        self.assertEqual(self.controller.mock_calls, [call.power_status()])

    def test_explicit_action_reports_acknowledgement(self):
        read = Mock(side_effect=[" Volume  Down ", "quit"])
        output = []
        self.assertEqual(run_session(self.controller, allow_mutations=True, recovery_store=self.store,
                                     read=read, write=output.append), 0)
        self.assertEqual(self.controller.mock_calls, [call.change_volume("down")])
        self.assertIn("acknowledged", output[-1].lower())
        self.assertIn("physical effect not verified", output[-1])

    def test_manual_failed_mutation_is_not_retried(self):
        self.controller.set_muted.side_effect = TransportTimeout("fixture-secret")
        read = Mock(side_effect=["mute", "quit"])
        output = []
        self.assertEqual(run_session(self.controller, allow_mutations=True, recovery_store=self.store,
                                     read=read, write=output.append), 0)
        self.assertEqual(self.controller.mock_calls, [call.set_muted(True)])
        self.assertIn("Physical outcome unknown", output[-1])
        self.assertNotIn("fixture-secret", "\n".join(output))

    def test_manual_cli_rejects_piped_input_before_loading_config(self):
        with (patch("sys.argv", ["manual", "--allow-mutations"]),
              patch("sys.stdin.isatty", return_value=False),
              patch("src.sony_tv_manual.open_controller") as opener,
              contextlib.redirect_stdout(io.StringIO())):
            self.assertEqual(manual_main(), 2)
        opener.assert_not_called()
