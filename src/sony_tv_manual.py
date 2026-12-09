"""Supervised Sony TV controls. Run with python -m src.sony_tv_manual."""

import argparse
import sys
from functools import partial

from .communication.device_config import DeviceConfigError
from .communication.sony_tv import UnsupportedTVOperation
from .sony_tv_console import CHECKS, DEVICE_ERRORS, format_device_error, open_controller


def run_session(controller, *, allow_mutations=False, read=input, write=print) -> int:
    """Process explicit operator commands. End on quit, EOF or interruption."""
    mutations = {
        "power on": partial(controller.set_power, True),
        "power off": partial(controller.set_power, False),
        "mute": partial(controller.set_muted, True),
        "unmute": partial(controller.set_muted, False),
        "volume up": partial(controller.change_volume, "up"),
        "volume down": partial(controller.change_volume, "down"),
    }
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
                try:
                    mutations[command]()
                except DEVICE_ERRORS as error:
                    write(format_device_error(error))
                    if not isinstance(error, UnsupportedTVOperation):
                        write("Physical outcome is unverified. Check the TV before another command.")
                else:
                    write("TV acknowledged the request. Check the physical outcome.")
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
    if not sys.stdin.isatty():
        print("An interactive terminal is required.")
        return 2
    try:
        controller = open_controller()
    except DeviceConfigError as error:
        print(format_device_error(error))
        return 2
    return run_session(controller, allow_mutations=args.allow_mutations)


if __name__ == "__main__":
    raise SystemExit(main())
