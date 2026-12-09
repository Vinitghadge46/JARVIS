"""Supervised Sony TV controls. Run with python -m src.sony_tv_manual."""

import argparse
import sys
from .core.hardware_recovery import HardwareRecoveryStore
from .core.hardware_policy import HardwarePolicy
from .core.device_manager import DeviceManager
from .core.command_dispatcher import CommandDispatcher
from .core.command_parser import parse_command
from .devices.sony_tv_device import SonyTVDevice

from .communication.device_config import DeviceConfigError
from .sony_tv_console import CHECKS, DEVICE_ERRORS, format_device_error, open_controller


def run_session(controller, *, allow_mutations=False, recovery_store=None, read=input, write=print) -> int:
    """Process explicit operator commands. End on quit, EOF or interruption."""
    mutations = {
        "power on": "turn on sony-tv",
        "power off": "turn off sony-tv",
        "mute": "mute sony-tv",
        "unmute": "unmute sony-tv",
        "volume up": "volume up sony-tv",
        "volume down": "volume down sony-tv",
        "recover": "recover sony-tv",
    }
    if allow_mutations and recovery_store is None:
        raise ValueError("Durable recovery storage required")
    manager = DeviceManager()
    manager.register(SonyTVDevice("sony-tv", "Sony TV", controller, recovery_store=recovery_store))
    dispatcher = CommandDispatcher(manager, allow_physical_reads=True,
                                   hardware_policy=HardwarePolicy(allow_mutations))
    def confirm():
        write("Audio may become loud; inspect the TV and soundbar.")
        return read("Type CONFIRM: ") == "CONFIRM"
    def recover_confirm(snapshot):
        write("Reported power=" + str(snapshot["powered"]) + ", muted=" + str(snapshot["muted"]))
        write("Inspect physical audio and power. Absolute volume unknown; no replay.")
        return read("Type RECOVER: ") == "RECOVER"
    allowed = ", ".join(CHECKS)
    if allow_mutations:
        allowed += ", " + ", ".join(mutations)
    write(f"Commands are {allowed}, quit.")
    while True:
        try:
            command = " ".join(read("TV > ").lower().split())
            if command == "quit":
                return 0
            if command in CHECKS:
                write(CHECKS[command](controller))
            elif allow_mutations and command in mutations:
                result = dispatcher.execute(parse_command(mutations[command]),
                                            confirm=confirm, recover_confirm=recover_confirm)
                write(result.message)
            else:
                write("Unsupported command for this session.")
        except DEVICE_ERRORS as error:
            write(format_device_error(error))
        except EOFError:
            return 0
        except KeyboardInterrupt:
            write("Session interrupted. Check the TV if a command was in progress.")
            return 130


def main() -> int:
    """Allow live controls only in an explicitly enabled interactive terminal."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--allow-mutations", action="store_true",
                        help="enable explicit manual changes in an interactive terminal")
    args = parser.parse_args()
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        print("An interactive terminal is required.")
        return 2
    try:
        controller = open_controller()
    except DeviceConfigError as error:
        print(format_device_error(error))
        return 2
    return run_session(controller, allow_mutations=args.allow_mutations,
                       recovery_store=HardwareRecoveryStore())


if __name__ == "__main__":
    raise SystemExit(main())
