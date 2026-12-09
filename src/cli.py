"""Interactive terminal adapter for the deterministic command engine."""
import argparse
from src.communication.device_config import DeviceConfigError
from src.sony_tv_console import open_controller
from src.devices.sony_tv_device import SonyTVDevice
from src.core.command_parser import CommandSyntaxError, parse_command
from src.core.command_dispatcher import CommandDispatcher
from src.core.device_manager import DeviceManager
from src.devices.virtual_tv import VirtualTV
from src.devices.virtual_light import VirtualLight


def build_dispatcher(*, sony_tv=False) -> CommandDispatcher:
    if type(sony_tv) is not bool:
        raise ValueError("Invalid physical registration option")
    manager = DeviceManager()
    manager.register(VirtualTV("demo-tv", "Virtual TV"))
    manager.register(VirtualLight("demo-light", "Virtual Light"))
    if sony_tv:
        manager.register(SonyTVDevice("sony-tv", "Sony TV", open_controller()))
    return CommandDispatcher(manager, allow_physical_reads=sony_tv)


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
        result = dispatcher.execute(command)
        prefix = "JARVIS: " if result.ok else "JARVIS: Error: "
        write(prefix + result.message)
        if result.should_exit:
            return


def main(argv=None):
    parser = argparse.ArgumentParser(description="JARVIS interactive CLI")
    parser.add_argument("--sony-tv", action="store_true", help="Register Sony TV for read-only status")
    args = parser.parse_args(argv)
    try:
        dispatcher = build_dispatcher(sony_tv=args.sony_tv)
    except DeviceConfigError:
        print("JARVIS: Local TV configuration is missing, unreadable, or invalid. Start without --sony-tv for virtual control.")
        return 1
    run_cli(dispatcher)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
