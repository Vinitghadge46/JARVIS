"""Interactive terminal adapter for the deterministic command engine."""
from src.core.command_parser import CommandSyntaxError, parse_command
from src.core.command_dispatcher import CommandDispatcher
from src.core.device_manager import DeviceManager
from src.devices.virtual_tv import VirtualTV
from src.devices.virtual_light import VirtualLight


def build_dispatcher() -> CommandDispatcher:
    manager = DeviceManager()
    manager.register(VirtualTV("demo-tv", "Virtual TV"))
    manager.register(VirtualLight("demo-light", "Virtual Light"))
    return CommandDispatcher(manager)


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


if __name__ == "__main__":
    run_cli(build_dispatcher())
