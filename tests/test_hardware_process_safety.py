"""No network: child processes exercise only temporary safety files."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from src.cli import build_dispatcher
from src.core.hardware_recovery import HardwareRecoveryStore, RecoveryError
from src.core.command_outcome import CommandOutcome
from src.devices.sony_tv_device import SonyTVDevice
from src.sony_tv_manual import run_session


class ProcessSafetyTests(unittest.TestCase):
    def setUp(self):
        self.folder = self.enterContext(tempfile.TemporaryDirectory())
        self.path = Path(self.folder) / "safety.sqlite3"
        self.store = HardwareRecoveryStore(self.path)

    def child(self, code):
        return subprocess.run([sys.executable, "-c", code, str(self.path)],
                              capture_output=True, timeout=15)

    def test_missing_read_does_not_create_files(self):
        self.assertTrue(self.store.blocked())
        self.assertEqual(list(Path(self.folder).iterdir()), [])

    def test_builder_requires_store(self):
        with patch("src.cli.open_controller") as opener:
            with self.assertRaises(ValueError):
                build_dispatcher(sony_tv=True, allow_mutations=True)
            opener.assert_not_called()

    def test_adapter_without_store_is_read_only(self):
        controller = Mock()
        device = SonyTVDevice("sony", "Sony", controller)
        self.assertTrue(device.status()["mutation_blocked"])
        self.assertIs(device.set_power(True), CommandOutcome.REJECTED)
        self.assertIs(device.set_muted(False), CommandOutcome.REJECTED)
        self.assertIs(device.change_volume("down"), CommandOutcome.REJECTED)
        self.assertEqual(controller.mock_calls, [])

    def test_console_requires_store(self):
        controller = Mock()
        with self.assertRaises(ValueError):
            run_session(controller, allow_mutations=True)
        self.assertEqual(controller.mock_calls, [])

    def test_console_respects_existing_pending_marker(self):
        with self.store.guard():
            self.store.mark_pending()
        controller = Mock()
        output = []
        commands = iter(["volume down", "power off", "quit"])
        self.assertEqual(run_session(controller, allow_mutations=True,
                                    recovery_store=self.store,
                                    read=lambda prompt: next(commands),
                                    write=output.append), 0)
        self.assertEqual(controller.mock_calls, [])
        self.assertTrue(self.store.blocked())

    def test_abrupt_child_exit_retains_marker(self):
        with self.store.guard():
            self.store.clear()
        result = self.child(
            "import os,sys; from src.core.hardware_recovery import HardwareRecoveryStore\n"
            "s=HardwareRecoveryStore(sys.argv[1])\n"
            "with s.guard():\n"
            " s.mark_pending()\n"
            " os._exit(23)\n")
        self.assertEqual(result.returncode, 23, result.stderr)
        self.assertTrue(self.store.blocked())
        with self.store.guard():
            self.assertTrue(self.store.blocked())

    def test_separate_process_cannot_acquire_held_lock(self):
        with self.store.guard():
            result = self.child(
                "import sys; from src.core.hardware_recovery import HardwareRecoveryStore, RecoveryError\n"
                "try:\n"
                " with HardwareRecoveryStore(sys.argv[1]).guard(): pass\n"
                "except RecoveryError: sys.exit(23)\n")
            self.assertEqual(result.returncode, 23, result.stderr)
        with self.store.guard():
            pass
