import json
import unittest
from unittest.mock import Mock, patch

from src.cli import build_dispatcher, main
from src.communication.device_config import DeviceConfigError
from src.communication.errors import TransportTimeout
from src.communication.sony_tv import AudioInformation, SonyTVController
from src.core.command_parser import parse_command
from src.core.permissions import CommandOrigin
from src.core.persistent_session import restore_manager
from src.devices.sony_tv_device import SonyTVDevice


class RegistrationTests(unittest.TestCase):
    def setUp(self):
        self.controller = Mock(spec=SonyTVController)
        self.controller.power_status.return_value = "active"
        self.controller.audio_information.return_value = AudioInformation("external audio system", False)

    def build(self):
        with patch("src.cli.open_controller", return_value=self.controller):
            return build_dispatcher(sony_tv=True)

    def execute(self, dispatcher, text, **kwargs):
        return dispatcher.execute(parse_command(text), **kwargs)

    def test_default_does_not_load_config(self):
        with patch("src.cli.open_controller") as factory:
            dispatcher = build_dispatcher()
            factory.assert_not_called()
        self.assertEqual(len(json.loads(self.execute(dispatcher, "list").message)), 2)

    def test_opt_in_registration_no_io(self):
        dispatcher = self.build()
        self.assertIn("Physical devices", self.execute(dispatcher, "help").message)
        devices = json.loads(self.execute(dispatcher, "list").message)
        self.assertEqual([d["device_id"] for d in devices], ["demo-tv", "demo-light", "sony-tv"])
        self.assertIsNone(devices[2]["powered"])
        self.assertEqual(self.controller.mock_calls, [])

    def test_explicit_status_refresh(self):
        dispatcher = self.build()
        result = self.execute(dispatcher, "status sony-tv")
        self.assertTrue(result.ok)
        self.assertIs(json.loads(result.message)["powered"], True)
        self.controller.power_status.assert_called_once_with()
        self.controller.audio_information.assert_called_once_with()

    def test_virtual_alias_unchanged(self):
        dispatcher = self.build()
        self.assertTrue(self.execute(dispatcher, "turn on tv").ok)
        self.assertTrue(self.execute(dispatcher, "status tv").ok)
        self.assertEqual(self.controller.mock_calls, [])

    def test_physical_mutations_denied_all_origins(self):
        dispatcher = self.build()
        for origin in CommandOrigin:
            for text in ("turn on sony-tv", "turn off sony-tv", "mute sony-tv",
                         "unmute sony-tv", "volume up sony-tv", "volume down sony-tv",
                         "set sony-tv volume 10", "set sony-tv brightness 10"):
                self.assertFalse(self.execute(dispatcher, text, origin=origin).ok)
        self.assertEqual(self.controller.mock_calls, [])

    def test_automatic_status_denied(self):
        dispatcher = self.build()
        for origin in (CommandOrigin.AUTOMATION, CommandOrigin.SCHEDULE):
            self.assertFalse(self.execute(dispatcher, "status sony-tv", origin=origin).ok)
        self.assertEqual(self.controller.mock_calls, [])

    def test_refresh_failure_sanitized_and_virtual_available(self):
        dispatcher = self.build()
        self.controller.power_status.side_effect = TransportTimeout("private detail")
        result = self.execute(dispatcher, "status sony-tv")
        self.assertFalse(result.ok)
        self.assertNotIn("private detail", result.message)
        self.assertTrue(self.execute(dispatcher, "turn on light").ok)

    def test_invalid_config_exits_without_cli(self):
        with patch("src.cli.open_controller", side_effect=DeviceConfigError("private detail")), \
             patch("src.cli.run_cli") as run, patch("builtins.print") as output:
            self.assertEqual(main(["--sony-tv"]), 1)
            run.assert_not_called()
            self.assertNotIn("private detail", str(output.call_args))

    def test_persistent_registration_rejects_physical(self):
        manager = restore_manager([])
        with self.assertRaises(ValueError):
            manager.register(SonyTVDevice("sony-tv", "Sony TV", self.controller))
        self.assertEqual(len(manager.list_devices()), 2)
        self.assertEqual(self.controller.mock_calls, [])
