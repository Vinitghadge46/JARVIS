import tempfile
import unittest
import queue
from datetime import datetime, timezone, timedelta
from pathlib import Path
from src.core.scheduler import Schedule, Scheduler
from src.core.automation_engine import AutomationEngine, movie_mode_rule
from src.core.automation_rule import Condition
from src.core.persistent_session import PersistentSession
from src.core.state_store import StateStore
from src.scheduler_cli import run_loop


class SchedulerTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.session = PersistentSession(StateStore(Path(temp.name) / "test.sqlite3"))
        self.engine = AutomationEngine(self.session, [movie_mode_rule()])
        self.addCleanup(self.engine.close)
        self.now = datetime(2026, 1, 1, tzinfo=timezone.utc)

    def scheduler(self, *schedules):
        return Scheduler(self.engine, schedules, lambda: self.now)

    def test_one_time(self):
        s = self.scheduler(Schedule("a", self.now + timedelta(seconds=5), "turn on tv"))
        self.assertEqual(s.tick(), [])
        self.now += timedelta(seconds=5)
        self.assertEqual(s.tick()[0].status, "applied")
        self.assertEqual(s.tick(), [])
        self.assertTrue(self.session.manager.get("demo-tv").status()["powered"])

    def test_recurrence_and_missed_ticks(self):
        s = self.scheduler(Schedule("a", self.now, "turn on light", timedelta(seconds=10)))
        self.assertEqual(len(s.tick()), 1)
        self.now += timedelta(seconds=35)
        self.assertEqual(len(s.tick()), 1)
        self.assertEqual(s.tick(), [])
        self.now += timedelta(seconds=5)
        self.assertEqual(len(s.tick()), 1)

    def test_backward_clock(self):
        s = self.scheduler(Schedule("a", self.now, "turn on tv", timedelta(seconds=10)))
        s.tick()
        self.now -= timedelta(seconds=20)
        self.assertEqual(s.tick(), [])
        self.now += timedelta(seconds=20)
        self.assertEqual(s.tick(), [])

    def test_automation_integration(self):
        self.engine.execute_text("turn on light")
        s = self.scheduler(Schedule("a", self.now, "turn on tv"))
        self.assertEqual(s.tick()[0].status, "applied")
        restored = PersistentSession(self.session.store)
        self.assertEqual(restored.manager.get("demo-light").status()["brightness"], 20)

    def test_condition_skipped(self):
        s = self.scheduler(Schedule("a", self.now, "turn on tv",
            conditions=(Condition("demo-light", "powered", True),)))
        self.assertEqual(s.tick()[0].status, "condition_skipped")
        self.assertEqual(s.tick(), [])

    def test_failure_isolated(self):
        s = self.scheduler(Schedule("a", self.now, "turn on fan"),
                           Schedule("b", self.now, "turn on light"))
        self.assertEqual([o.status for o in s.tick()], ["failed", "applied"])

    def test_storage_failure_stops(self):
        import sqlite3
        from contextlib import closing
        with closing(self.session.store.connect()) as db, db:
            db.execute("CREATE TRIGGER reject_history BEFORE INSERT ON command_history "
                       "BEGIN SELECT RAISE(ABORT, 'test'); END")
        s = self.scheduler(Schedule("a", self.now, "turn on tv"),
                           Schedule("b", self.now, "turn on light"))
        self.assertEqual([o.status for o in s.tick()], ["uncertain"])
        self.assertTrue(s.stopped)
        self.assertEqual(s.tick(), [])

    def test_timezone(self):
        offset = timezone(timedelta(hours=5, minutes=30))
        s = self.scheduler(Schedule("a", self.now.astimezone(offset), "turn on tv"))
        self.assertEqual(len(s.tick()), 1)

    def test_validation(self):
        with self.assertRaises(ValueError):
            Schedule("a", self.now.replace(tzinfo=None), "turn on tv")
        with self.assertRaises(ValueError):
            Schedule("a", self.now, "exit")
        with self.assertRaises(ValueError):
            Schedule("a", self.now, "turn on tv", timedelta(0))
        a = Schedule("a", self.now, "turn on tv")
        with self.assertRaises(ValueError):
            self.scheduler(a, a)

    def test_loop_manual_exit(self):
        s = self.scheduler(Schedule("a", self.now, "turn on light"))
        commands = queue.Queue()
        commands.put("status light")
        commands.put("exit")
        output = []
        self.assertEqual(run_loop(self.engine, s, commands, output.append), 0)
        self.assertIn("SCHEDULE: a: applied", output)
        self.assertTrue(any("Shutting down" in line for line in output))
