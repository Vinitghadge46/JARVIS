"""Opt-in scheduled demo; one thread owns all device and database operations."""
import argparse
import queue
import threading
import sqlite3
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path
from src.core.automation_engine import AutomationEngine, movie_mode_rule
from src.core.scheduler import Schedule, Scheduler
from src.core.state_store import StateStore
from src.core.automation_store import AutomationStore
from src.core.persistent_session import PersistentSession


def _report_turn(engine, scheduler, command, write):
    was_stopped = scheduler.stopped
    result, scheduled = scheduler.run_turn(command)
    for outcome in scheduled:
        write(f"SCHEDULE: {outcome.schedule_id}: {outcome.status}")
        for rule in outcome.automation_outcomes:
            write(f"AUTOMATION: {rule.rule_id}: {rule.status}")
        if outcome.suppressed_rules:
            write("JARVIS: Warning: automation loop or limit suppressed actions.")
    if result is not None:
        write(("JARVIS: " if result.ok else "JARVIS: Error: ") + result.message)
    if result is not None and command is not None:
        for outcome in engine.outcomes:
            write(f"AUTOMATION: {outcome.rule_id}: {outcome.status}")
        if engine.queue.suppressed:
            write("JARVIS: Warning: automation loop or limit suppressed actions.")
        if engine.event_failures:
            write("JARVIS: Warning: event handler failed.")
    if scheduler.stopped:
        if not scheduler.manual_fallback:
            write("JARVIS: Scheduler stopped after command failure.")
            return 1
        if not was_stopped:
            write("JARVIS: Automation paused after a schedule storage error. Manual control is available.")
    if result is not None and result.should_exit:
        return 0 if result.ok else 1
    return None


def run_loop(engine, scheduler, commands, write=print, acknowledged=None):
    write("JARVIS scheduler ready. Type help or exit.")
    while True:
        try:
            command = commands.get(timeout=0.2)
        except queue.Empty:
            command = None
        else:
            if command is None:
                write("JARVIS: Shutting down.")
                return 0
        exit_code = _report_turn(engine, scheduler, command, write)
        if exit_code is not None:
            return exit_code
        if command is not None and acknowledged is not None:
            acknowledged.set()


class WindowsConsole:
    """Nonblocking Windows console input; main thread owns rendering and editing."""

    def __init__(self, keyboard, write=None):
        self.keyboard = keyboard
        self.write = write or self._write
        self.buffer = ""
        self.prompt_visible = False
        self.skip_extended = False
        self.discarding = False

    @staticmethod
    def _write(text):
        print(text, end="", flush=True)

    def prompt(self):
        if not self.prompt_visible:
            self.write("You: " + self.buffer)
            self.prompt_visible = True

    def message(self, text):
        if self.prompt_visible:
            self.write("\r" + " " * (5 + len(self.buffer)) + "\r")
        self.write(text + "\n")
        if self.prompt_visible:
            self.write("You: " + self.buffer)

    def poll(self):
        self.prompt()
        # Bound work per tick so pasted input cannot starve scheduling.
        for _ in range(128):
            if not self.keyboard.kbhit():
                break
            char = self.keyboard.getwch()
            if self.skip_extended:
                self.skip_extended = False
                continue
            if char in ("\x00", "\xe0"):
                self.skip_extended = True
            elif char in ("\x03", "\x1a"):
                raise KeyboardInterrupt
            elif self.discarding:
                if char in ("\r", "\n"):
                    self.discarding = False
                    self.write("\n")
                    self.prompt_visible = False
                    return ""
            elif char in ("\r", "\n"):
                command = self.buffer
                self.buffer = ""
                self.write("\n")
                self.prompt_visible = False
                return command
            elif char == "\b":
                if self.buffer:
                    self.buffer = self.buffer[:-1]
                    self.write("\b \b")
            elif char.isprintable() and not char.isascii():
                self.discarding = True
                self.buffer = ""
                self.write("\nJARVIS: Error: Only ASCII commands supported.\n")
                self.prompt_visible = False
                return None
            elif char.isascii() and char.isprintable():
                # Keep the editable line bounded; reject rather than truncate.
                if len(self.buffer) >= 256:
                    self.buffer = ""
                    self.write("\nJARVIS: Error: Command too long.\n")
                    self.prompt_visible = False
                    # Discard the remainder of this line on later polls.
                    self.discarding = True
                    return None
                self.buffer += char
                self.write(char)
        return None


def run_windows(engine, scheduler, console, sleep):
    console.message("JARVIS scheduler ready. Type help or exit.")
    while True:
        command = console.poll()
        exit_code = _report_turn(engine, scheduler, command, console.message)
        if exit_code is not None:
            return exit_code
        if command is None:
            sleep(0.05)


def read_commands(commands, acknowledged, stopped, read=input):
    """Portable fallback: one outstanding command; wait for its response."""
    try:
        while not stopped.is_set():
            command = read("You: ")
            acknowledged.clear()
            commands.put(command)
            if command.strip().lower() == "exit":
                return
            while not stopped.is_set():
                if acknowledged.wait(0.1):
                    break
    except (EOFError, KeyboardInterrupt):
        commands.put(None)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=Path("data/jarvis.sqlite3"))
    parser.add_argument("--demo-after", type=int)
    parser.add_argument("--saved", action="store_true")
    parser.add_argument("--seed-demo", action="store_true")
    parser.add_argument("--movie-mode", action="store_true")
    args = parser.parse_args()
    if args.saved == (args.demo_after is not None) and not args.seed_demo:
        parser.error("Choose --saved or --demo-after")
    if args.seed_demo and (args.saved or args.demo_after is None or args.movie_mode):
        parser.error("--seed-demo requires --demo-after only")
    if args.saved and args.movie_mode:
        parser.error("Saved mode uses saved rules only")
    if args.demo_after is not None and not 1 <= args.demo_after <= 86400:
        parser.error("--demo-after must be 1 to 86400 seconds")
    try:
        session = PersistentSession(StateStore(args.db))
    except (sqlite3.Error, OSError, ValueError, KeyError, TypeError):
        print("JARVIS: Cannot open or restore database. Existing data was not reset.")
        return 1
    store = AutomationStore(session.store)
    try:
        if args.seed_demo:
            store.seed_demo(movie_mode_rule(), Schedule("saved-light-on",
                datetime.now(timezone.utc) + timedelta(seconds=args.demo_after), "turn on light"))
            print("JARVIS: Saved demo definitions. Start with --saved to enable.")
            return 0
        if args.saved:
            rules = store.rules()
            schedules = [s for s, _ in store.schedules()]
            engine = AutomationEngine(session, rules)
            scheduler = Scheduler(engine, schedules, store=store)
        else:
            engine = AutomationEngine(session, [movie_mode_rule()] if args.movie_mode else [])
            scheduler = Scheduler(engine, [Schedule("demo-light-on",
                datetime.now(timezone.utc) + timedelta(seconds=args.demo_after), "turn on light")])
    except (sqlite3.Error, OSError, ValueError, KeyError, TypeError, OverflowError):
        print("JARVIS: Cannot restore or save automation definitions. No actions executed.")
        return 1
    stopped = threading.Event()
    acknowledged = threading.Event()
    try:
        if session.blocked_devices:
            print("JARVIS: Pending virtual operations block " + ", ".join(session.blocked_devices)
                  + ". Use recover virtual <device> after checking status.")
        if scheduler.interrupted_occurrences:
            print(f"JARVIS: Found {len(scheduler.interrupted_occurrences)} incomplete schedule occurrences.")
        if sys.platform == "win32" and sys.stdin.isatty() and sys.stdout.isatty():
            import msvcrt
            from time import sleep
            return run_windows(engine, scheduler, WindowsConsole(msvcrt), sleep)
        commands = queue.Queue(maxsize=1)
        print("JARVIS: Portable input mode; scheduled messages may interrupt the prompt.")
        threading.Thread(target=read_commands, args=(commands, acknowledged, stopped),
                         daemon=True).start()
        return run_loop(engine, scheduler, commands, acknowledged=acknowledged)
    except KeyboardInterrupt:
        print("\nJARVIS: Shutting down.")
        return 0
    finally:
        stopped.set()
        acknowledged.set()
        engine.close()


if __name__ == "__main__":
    raise SystemExit(main())
