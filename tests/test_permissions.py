import tempfile
import unittest
from pathlib import Path
from datetime import datetime, timezone
from src.core.permissions import CommandOrigin, PermissionPolicy
from src.core.command_parser import parse_command
from src.core.persistent_session import PersistentSession
from src.core.state_store import StateStore
from src.core.automation_engine import AutomationEngine, movie_mode_rule
from src.core.scheduler import Scheduler, Schedule


class PermissionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = StateStore(Path(temp.name) / "test.sqlite3")

    def session(self, policy=None):
        session = PersistentSession(self.store, policy=policy)
        events = []
        session.event_bus.subscribe("command.completed", events.append)
        session.event_bus.subscribe("device.changed", events.append)
        return session, events

    def test_manual_fallback(self):
        session, events = self.session(PermissionPolicy(frozenset(), frozenset()))
        self.assertTrue(session.execute_text("turn on tv").ok)
        self.assertTrue(session.execute_text("list").ok)
        self.assertTrue(session.execute_text("exit").should_exit)
        self.assertTrue(all(e.origin == "manual" for e in events))

    def test_unknown_origin_denied(self):
        session, events = self.session()
        self.assertFalse(session.execute_text("turn on tv", origin="private").ok)
        self.assertFalse(session.manager.get("demo-tv").status()["powered"])
        self.assertEqual(events[0].origin, "unknown")
        self.assertNotIn("private", repr(events))

    def test_automatic_exit_denied(self):
        session, _ = self.session()
        for origin in (CommandOrigin.AUTOMATION, CommandOrigin.SCHEDULE):
            result = session.execute_text("exit", origin=origin)
            self.assertFalse(result.ok)
            self.assertFalse(result.should_exit)
        self.assertTrue(session.execute_text("status tv").ok)

    def test_direct_dispatcher_enforces_policy(self):
        session, _ = self.session(PermissionPolicy(frozenset(), frozenset()))
        result = session.dispatcher.execute(parse_command("turn on tv"),
                                            origin=CommandOrigin.AUTOMATION)
        self.assertFalse(result.ok)
        self.assertFalse(session.manager.get("demo-tv").status()["powered"])

    def test_denied_rule_no_change(self):
        session, events = self.session(PermissionPolicy(frozenset(), frozenset()))
        engine = AutomationEngine(session, [movie_mode_rule()])
        self.addCleanup(engine.close)
        engine.execute_text("turn on light")
        self.assertTrue(engine.execute_text("turn on tv").ok)
        self.assertEqual(engine.outcomes[0].status, "failed")
        self.assertEqual(session.manager.get("demo-light").status()["brightness"], 100)
        self.assertEqual((events[-1].origin, events[-1].ok), ("automation", False))
        self.assertEqual(self.store.history()[-1][1:], ("brightness", 0))

    def test_schedule_and_rule_origins_distinct(self):
        session, events = self.session()
        engine = AutomationEngine(session, [movie_mode_rule()])
        self.addCleanup(engine.close)
        engine.execute_text("turn on light")
        now = datetime.now(timezone.utc)
        scheduler = Scheduler(engine, [Schedule("a", now, "turn on tv")], lambda: now)
        self.assertEqual(scheduler.tick()[0].status, "applied")
        self.assertEqual([e.origin for e in events if e.topic == "command.completed"],
                         ["manual", "schedule", "automation"])

    def test_denied_schedule(self):
        session, events = self.session(PermissionPolicy(schedule_actions=frozenset()))
        engine = AutomationEngine(session, [])
        self.addCleanup(engine.close)
        now = datetime.now(timezone.utc)
        scheduler = Scheduler(engine, [Schedule("a", now, "turn on light")], lambda: now)
        self.assertEqual(scheduler.tick()[0].status, "failed")
        self.assertEqual(scheduler.tick(), [])
        self.assertFalse(session.manager.get("demo-light").status()["powered"])
        self.assertEqual(events[-1].origin, "schedule")

    def test_invalid_policy_rejected(self):
        for actions in ({"power"}, frozenset({"exit"})):
            with self.assertRaises(ValueError):
                PermissionPolicy(automation_actions=actions)

    def test_origin_not_in_command_grammar(self):
        session, events = self.session()
        self.assertFalse(session.execute_text("manual turn on tv",
                                             origin=CommandOrigin.AUTOMATION).ok)
        self.assertEqual(events[-1].origin, "automation")
        self.assertEqual(events[-1].action, "invalid")
