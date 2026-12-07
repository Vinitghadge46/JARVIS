import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from src.core.event_bus import EventBus
from src.core.persistent_session import PersistentSession
from src.core.state_store import StateStore


class SessionEventTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = StateStore(Path(temp.name) / "test.sqlite3")
        self.bus = EventBus()
        self.events = []
        for topic in ("device.changed", "command.completed", "storage.failed"):
            self.bus.subscribe(topic, self.events.append)
        self.session = PersistentSession(self.store, self.bus)

    def test_change_after_commit(self):
        observed = []
        self.bus.subscribe("device.changed", lambda e: observed.append(
            PersistentSession(self.store).manager.get("demo-tv").status()["volume"]))
        self.assertTrue(self.session.execute_text("set tv volume 7").ok)
        self.assertEqual(observed, [7])
        self.assertEqual([e.topic for e in self.events],
                         ["device.changed", "command.completed"])
        self.assertEqual(self.events[0].changes, (("volume", 20, 7),))

    def test_no_change_for_read_or_idempotent_command(self):
        self.session.execute_text("list")
        self.session.execute_text("turn off tv")
        self.assertEqual([e.topic for e in self.events], ["command.completed"] * 2)

    def test_invalid_command_is_sanitized(self):
        self.assertFalse(self.session.execute_text("private unknown text").ok)
        self.assertEqual(len(self.events), 1)
        self.assertEqual(self.events[0].action, "invalid")
        self.assertFalse(self.events[0].ok)
        self.assertNotIn("private", repr(self.events))

    def test_storage_failure_has_no_success_event(self):
        with closing(sqlite3.connect(self.store.path)) as db, db:
            db.execute("""CREATE TRIGGER reject_history BEFORE INSERT ON command_history
                          BEGIN SELECT RAISE(ABORT, 'test failure'); END""")
        result = self.session.execute_text("turn on tv")
        self.assertFalse(result.ok)
        self.assertTrue(result.should_exit)
        self.assertEqual([e.topic for e in self.events], ["storage.failed"])

    def test_handler_failure_does_not_change_result(self):
        def broken(event):
            raise ValueError("test")
        self.bus.subscribe("device.changed", broken)
        self.assertTrue(self.session.execute_text("turn on tv").ok)
        self.assertEqual(self.session.last_event_failures, 1)

    def test_reentrant_command_rejected(self):
        results = []
        self.bus.subscribe("device.changed", lambda e: results.append(
            self.session.execute_text("turn on light")))
        self.assertTrue(self.session.execute_text("turn on tv").ok)
        self.assertFalse(results[0].ok)
        self.assertFalse(self.session.manager.get("demo-light").status()["powered"])
        self.assertEqual(len(self.store.history()), 1)
