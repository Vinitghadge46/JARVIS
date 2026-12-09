"""Interactive terminal adapter for the deterministic command engine."""
import argparse
import sys
from src.core.hardware_policy import HardwarePolicy
from src.core.hardware_recovery import HardwareRecoveryStore
from src.communication.device_config import DeviceConfigError
from src.sony_tv_console import open_controller
from src.devices.sony_tv_device import SonyTVDevice
from src.core.command_parser import CommandSyntaxError, parse_command
from src.core.command_dispatcher import CommandDispatcher
from src.core.device_manager import DeviceManager
from src.devices.virtual_tv import VirtualTV
from src.devices.virtual_light import VirtualLight


def build_dispatcher(*, sony_tv=False, allow_mutations=False, recovery_store=None) -> CommandDispatcher:
    if type(sony_tv) is not bool:
        raise ValueError("Invalid physical registration option")
    policy = HardwarePolicy(allow_mutations)
    if allow_mutations and not sony_tv:
        raise ValueError("Physical registration required")
    if allow_mutations and recovery_store is None:
        raise ValueError('Durable recovery storage required')
    manager = DeviceManager()
    manager.register(VirtualTV("demo-tv", "Virtual TV"))
    manager.register(VirtualLight("demo-light", "Virtual Light"))
    if sony_tv:
        manager.register(SonyTVDevice("sony-tv", "Sony TV", open_controller(), recovery_store=recovery_store))
    return CommandDispatcher(manager, allow_physical_reads=sony_tv, hardware_policy=policy)


def run_cli(dispatcher: CommandDispatcher, read=input, write=print) -> None:
    """Inject input/output functions so the loop can be tested without a terminal."""
    write("JARVIS ready. Type help for commands.")
    while True:
        try:
            text = read("You: ")
        except (EOFError, KeyboardInterrupt):
            write("JARVIS: Shutting down.")
            return
        try:
            command = parse_command(text)
        except CommandSyntaxError as error:
            write(f"JARVIS: Error: {error}")
            continue
        def confirm():
            write("Warning: audio may become loud; absolute volume is unknown. Check the physical device first.")
            try:
                return read("Type CONFIRM to execute this operation: ") == "CONFIRM"
            except (EOFError, KeyboardInterrupt):
                return False
        def recover_confirm(snapshot):
            write("Reported state: power=" + str(snapshot['powered']) + ", muted=" + str(snapshot['muted']))
            write("Inspect the TV and soundbar physically. Previous operation may have executed; no replay. Absolute volume is unknown.")
            try:
                return read("Type RECOVER to authorize new operations: ") == "RECOVER"
            except (EOFError, KeyboardInterrupt):
                return False
        result = dispatcher.execute(command, confirm=confirm, recover_confirm=recover_confirm)
        prefix = "JARVIS: " if result.ok else "JARVIS: Error: "
        write(prefix + result.message)
        if result.should_exit:
            return


def main(argv=None):
    parser = argparse.ArgumentParser(description="JARVIS interactive CLI")
    parser.add_argument("--sony-tv", action="store_true", help="Register Sony TV for read-only status")
    parser.add_argument("--allow-mutations", action="store_true", help="Enable supervised physical mutations")
    args = parser.parse_args(argv)
    if args.allow_mutations and (not args.sony_tv or not sys.stdin.isatty() or not sys.stdout.isatty()):
        parser.error("--allow-mutations requires --sony-tv and an interactive terminal")
    try:
        dispatcher = build_dispatcher(sony_tv=args.sony_tv, allow_mutations=args.allow_mutations,
                                      recovery_store=HardwareRecoveryStore() if args.sony_tv else None)
    except DeviceConfigError:
        print("JARVIS: Local TV configuration is missing, unreadable, or invalid. Start without --sony-tv for virtual control.")
        return 1
    try:
        run_cli(dispatcher)
    except KeyboardInterrupt:
        print("JARVIS: Interrupted. Inspect hardware before recovery.")
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
