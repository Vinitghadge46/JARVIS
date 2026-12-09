"""Read-only Sony TV diagnostics. Run with python -m src.sony_tv_diagnostic."""

import argparse

from .communication.device_config import DeviceConfigError
from .sony_tv_console import CHECKS, DEVICE_ERRORS, format_device_error, open_controller


def main() -> int:
    """Report the four fixed read checks and return a process exit status."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    try:
        controller = open_controller()
    except DeviceConfigError as error:
        print(format_device_error(error))
        return 2
    try:
        for check in CHECKS.values():
            print(check(controller))
    except DEVICE_ERRORS as error:
        print(format_device_error(error))
        return 1
    except KeyboardInterrupt:
        print("Diagnostic interrupted.")
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
