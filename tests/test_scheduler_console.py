import queue
import threading
import unittest
from collections import deque
from types import SimpleNamespace
from src.scheduler_cli import WindowsConsole, run_windows, read_commands


class Keyboard:
    def __init__(self, text=""):
        self.keys = deque(text)

    def kbhit(self):
        return bool(self.keys)

    def getwch(self):
        return self.keys.popleft()


class ConsoleTests(unittest.TestCase):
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
        def execute(command):
            calls.append(command)
            return SimpleNamespace(ok=True, message=command, should_exit=command == "exit")
        engine.execute_text = execute
        ticks = []
        def tick():
            ticks.append(1)
            return [SimpleNamespace(schedule_id="demo", status="applied")] if len(ticks) == 2 else []
        scheduler = SimpleNamespace(tick=tick, stopped=False)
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
