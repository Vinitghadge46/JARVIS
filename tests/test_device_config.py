"""Unit tests for local settings. Temporary files hold dummy data only."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from src.communication.device_config import DeviceConfigError, load_tv_settings


class DeviceConfigTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.path = Path(directory) / "tv.json"
        self.values = {"host": "10.0.0.1", "psk": "test-only-psk"}

    def write_config(self):
        self.path.write_text(json.dumps(self.values), encoding="utf-8")

    def test_valid_settings_and_existing_transport(self):
        self.write_config()
        with patch("src.communication.device_config.HTTPTransport") as transport:
            settings = load_tv_settings(self.path)
            transport.assert_not_called()
            self.assertIs(settings.create_transport(), transport.return_value)
            transport.assert_called_once_with("10.0.0.1", "test-only-psk", timeout=5.0)
        self.assertNotIn("10.0.0.1", repr(settings))
        self.assertNotIn("test-only-psk", repr(settings))

    def test_timeout_override(self):
        self.values["timeout"] = 1.25
        self.write_config()
        self.assertEqual(load_tv_settings(self.path).timeout, 1.25)

    def test_missing_file_omits_path(self):
        with self.assertRaises(DeviceConfigError) as caught:
            load_tv_settings(self.path)
        self.assertIn("missing", str(caught.exception))
        self.assertNotIn(str(self.path), str(caught.exception))
        self.assertIsNone(caught.exception.__context__)

    def test_unreadable_file(self):
        self.path.mkdir()
        with self.assertRaisesRegex(DeviceConfigError, "could not be read"):
            load_tv_settings(self.path)

    def test_malformed_duplicate_oversized_and_unknown_fields(self):
        samples = (
            b'{"psk":"test-only-psk",', b"\xff", b" " * 4097, b"[]",
            b'{"host":"10.0.0.1","psk":"x","psk":"test-only-psk"}',
            b'{"host":"10.0.0.1","psk":"test-only-psk","mac":"test"}',
        )
        for payload in samples:
            with self.subTest(payload_size=len(payload)):
                self.path.write_bytes(payload)
                with self.assertRaises(DeviceConfigError) as caught:
                    load_tv_settings(self.path)
                self.assertNotIn("test-only-psk", str(caught.exception))

    def test_invalid_values(self):
        replacements = {
            "host": [None, "example.invalid", "8.8.8.8", "REPLACE_WITH_PRIVATE_IPV4"],
            "psk": [None, "", "x\nx", "x" * 129, "REPLACE_WITH_TV_PSK"],
            "timeout": [True, "5", 0, 31, float("nan"), float("inf")],
        }
        for field, invalid_values in replacements.items():
            original = self.values.get(field)
            for index, value in enumerate(invalid_values):
                with self.subTest(field=field, case=index):
                    self.values[field] = value
                    self.write_config()
                    with self.assertRaises(DeviceConfigError):
                        load_tv_settings(self.path)
            if field in ("host", "psk"):
                self.values[field] = original
            else:
                self.values.pop(field)

    def test_missing_required_field(self):
        del self.values["psk"]
        self.write_config()
        with self.assertRaises(DeviceConfigError):
            load_tv_settings(self.path)
