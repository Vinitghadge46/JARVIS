import queue
import tempfile
import threading
import unittest
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

from src.core.automation_engine import AutomationEngine
from src.core.automation_store import AutomationStore
from src.core.persistent_session import PersistentSession
from src.core.scheduler import Schedule, Scheduler
from src.core.state_store import StateStore
from src.scheduler_cli import WindowsConsole, read_commands, run_loop, run_windows


class Keyboard:
    def __init__(self, text=""):
        self.keys = deque(text)

    def kbhit(self):
        return bool(self.keys)

    def getwch(self):
        return self.keys.popleft()


class ConsoleTests(unittest.TestCase):
    def test_console_modes_use_the_same_conflict_cutoff(self):
        for windows in (False, True):
            for ready in (False, True):
                with self.subTest(windows=windows, ready=ready), tempfile.TemporaryDirectory() as directory:
                    state = StateStore(Path(directory) / "test.sqlite3")
                    session = PersistentSession(state)
                    store = AutomationStore(state)
                    engine = AutomationEngine(session, [])
                    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
                    schedule = Schedule("due", now, "set demo-light brightness 80")
                    store.add_schedule(schedule)
                    keyboard, output, console = self.console()
                    commands = queue.Queue()
                    sampled = False

                    def supply_commands():
                        if windows:
                            keyboard.keys.extend("set light brightness 25\rexit\r")
                        else:
                            commands.put("set light brightness 25")
                            commands.put("exit")

                    def clock():
                        nonlocal sampled
                        if not sampled and not ready:
                            supply_commands()
                        sampled = True
                        return now

                    if ready:
                        supply_commands()
                    scheduler = Scheduler(engine, [schedule], clock, store=store)
                    try:
                        if windows:
                            code = run_windows(engine, scheduler, console, lambda _: None)
                        else:
                            code = run_loop(engine, scheduler, commands, output.append)
                    finally:
                        engine.close()
                    self.assertEqual(code, 0)
                    self.assertEqual(store.history()[0][2], "conflict_suppressed" if ready else "applied")
                    self.assertEqual(session.manager.get("demo-light").status()["brightness"], 25)

    def console(self, text=""):
        keyboard = Keyboard(text)
        output = []
        return keyboard, output, WindowsConsole(keyboard, output.append)

    def test_notification_preserves_partial_input(self):
        keyboard, output, console = self.console("turn on ")
        self.assertIsNone(console.poll())
        console.message("SCHEDULE: demo: applied")
        self.assertTrue("".join(output).endswith("You: turn on "))
        keyboard.keys.extend("tv\r")
        self.assertEqual(console.poll(), "turn on tv")

    def test_pasted_commands_are_separate(self):
        _, output, console = self.console("turn on tv\rstatus tv\rexit\r")
        self.assertEqual(console.poll(), "turn on tv")
        console.message("JARVIS: done")
        self.assertEqual(console.poll(), "status tv")
        self.assertEqual(console.poll(), "exit")
        self.assertIn("JARVIS: done\nYou: status tv", "".join(output))

    def test_backspace_and_extended_key(self):
        _, _, console = self.console("exix\bt\xe0K\r")
        self.assertEqual(console.poll(), "exit")

    def test_overlong_input_not_executed(self):
        _, _, console = self.console("x" * 257 + "turn on tv\rexit\r")
        results = [console.poll() for _ in range(5)]
        self.assertNotIn("turn on tv", results)
        self.assertIn("", results)
        self.assertIn("exit", results)

    def test_interrupt(self):
        _, _, console = self.console("\x03")
        with self.assertRaises(KeyboardInterrupt):
            console.poll()

    def test_idle_scheduler_and_manual_order(self):
        keyboard, output, console = self.console()
        calls = []
        engine = SimpleNamespace(outcomes=[], queue=SimpleNamespace(suppressed=0),
                                 event_failures=0)
        ticks = []
        def run_turn(command):
            ticks.append(1)
            result = None
            if command is not None:
                calls.append(command)
                result = SimpleNamespace(ok=True, message=command, should_exit=command == "exit")
            outcome = SimpleNamespace(schedule_id="demo", status="applied",
                                      automation_outcomes=(), suppressed_rules=0)
            return result, [outcome] if len(ticks) == 2 else []
        scheduler = SimpleNamespace(run_turn=run_turn, stopped=False)
        def sleep(_):
            keyboard.keys.extend("status tv\rexit\r")
        self.assertEqual(run_windows(engine, scheduler, console, sleep), 0)
        self.assertEqual(calls, ["status tv", "exit"])
        self.assertIn("SCHEDULE: demo: applied", "".join(output))
        self.assertGreaterEqual(len(ticks), 3)

    def test_fallback_waits_for_acknowledgement(self):
        commands = queue.Queue()
        ack = threading.Event()
        stopped = threading.Event()
        reads = []
        def read(prompt):
            reads.append(prompt)
            return "status tv" if len(reads) == 1 else "exit"
        worker = threading.Thread(target=read_commands,
                                  args=(commands, ack, stopped, read), daemon=True)
        worker.start()
        try:
            self.assertEqual(commands.get(timeout=2), "status tv")
            self.assertEqual(len(reads), 1)
            ack.set()
            self.assertEqual(commands.get(timeout=2), "exit")
            worker.join(2)
            self.assertFalse(worker.is_alive())
        finally:
            stopped.set()
            ack.set()
