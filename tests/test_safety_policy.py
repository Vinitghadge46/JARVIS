import tempfile
import unittest
from pathlib import Path
from datetime import datetime, timezone
from src.core.safety_policy import DeviceLimits, DeviceSafetyPolicy
from src.core.permissions import CommandOrigin, PermissionPolicy
from src.core.persistent_session import PersistentSession
from src.core.state_store import StateStore
from src.core.command_parser import parse_command
from src.core.automation_engine import AutomationEngine, movie_mode_rule
from src.core.scheduler import Schedule, Scheduler


class SafetyTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = StateStore(Path(temp.name) / "test.sqlite3")

    def session(self, *limits, policy=None):
        return PersistentSession(self.store, policy=policy,
                                 safety_policy=DeviceSafetyPolicy(limits))

    def test_absolute_volume_all_origins(self):
        session = self.session(DeviceLimits("demo-tv", max_volume=70))
        for origin in CommandOrigin:
            self.assertTrue(session.execute_text("set tv volume 70", origin=origin).ok)
            self.assertFalse(session.execute_text("set tv volume 71", origin=origin).ok)
        self.assertEqual(session.manager.get("demo-tv").status()["volume"], 70)

    def test_absolute_brightness_all_origins(self):
        session = self.session(DeviceLimits("demo-light", max_brightness=80))
        for origin in CommandOrigin:
            self.assertTrue(session.execute_text("set light brightness 80", origin=origin).ok)
            self.assertFalse(session.execute_text("set light brightness 81", origin=origin).ok)
        self.assertEqual(session.manager.get("demo-light").status()["brightness"], 80)

    def test_automatic_limits_manual_fallback(self):
        session = self.session(DeviceLimits("demo-tv", automatic_max_volume=40),
                               DeviceLimits("demo-light", automatic_max_brightness=50))
        for origin in (CommandOrigin.AUTOMATION, CommandOrigin.SCHEDULE):
            self.assertTrue(session.execute_text("set tv volume 40", origin=origin).ok)
            self.assertFalse(session.execute_text("set tv volume 41", origin=origin).ok)
            self.assertTrue(session.execute_text("set light brightness 50", origin=origin).ok)
            self.assertFalse(session.execute_text("set light brightness 51", origin=origin).ok)
        self.assertTrue(session.execute_text("set tv volume 90").ok)
        self.assertTrue(session.execute_text("set light brightness 90").ok)

    def test_protected_device(self):
        session = self.session(DeviceLimits("demo-tv", protect_automatic=True))
        for origin in (CommandOrigin.AUTOMATION, CommandOrigin.SCHEDULE):
            for command in ("turn on tv", "mute tv", "set tv volume 10"):
                self.assertFalse(session.execute_text(command, origin=origin).ok)
            self.assertTrue(session.execute_text("turn on light", origin=origin).ok)
        self.assertTrue(session.execute_text("turn on tv").ok)
        self.assertTrue(session.execute_text("mute tv").ok)
        self.assertTrue(session.execute_text("status tv").ok)

    def test_alias_and_direct_dispatch(self):
        session = self.session(DeviceLimits("demo-tv", max_volume=30))
        for target in ("tv", "demo-tv"):
            result = session.dispatcher.execute(parse_command(f"set {target} volume 31"))
            self.assertFalse(result.ok)
        self.assertEqual(session.manager.get("demo-tv").status()["volume"], 20)

    def test_denial_history_and_events(self):
        session = self.session(DeviceLimits("demo-tv", max_volume=30))
        events = []
        session.event_bus.subscribe("command.completed", events.append)
        session.event_bus.subscribe("device.changed", events.append)
        result = session.execute_text("set tv volume 31")
        self.assertEqual(result.message, "Absolute volume limit exceeded")
        self.assertEqual([(e.topic, e.ok) for e in events], [("command.completed", False)])
        self.assertEqual(self.store.history()[-1][1:], ("volume", 0))

    def test_permission_precedes_safety(self):
        session = self.session(DeviceLimits("demo-tv", max_volume=30),
                               policy=PermissionPolicy(automation_actions=frozenset()))
        result = session.execute_text("set tv volume 31", origin=CommandOrigin.AUTOMATION)
        self.assertEqual(result.message, "Permission denied")

    def test_rule_denied(self):
        session = self.session(DeviceLimits("demo-light", protect_automatic=True))
        engine = AutomationEngine(session, [movie_mode_rule()])
        self.addCleanup(engine.close)
        engine.execute_text("turn on light")
        self.assertTrue(engine.execute_text("turn on tv").ok)
        self.assertEqual(engine.outcomes[0].status, "failed")
        self.assertEqual(session.manager.get("demo-light").status()["brightness"], 100)

    def test_schedule_denied(self):
        session = self.session(DeviceLimits("demo-tv", max_volume=30))
        engine = AutomationEngine(session, [])
        self.addCleanup(engine.close)
        now = datetime.now(timezone.utc)
        scheduler = Scheduler(engine, [Schedule("loud", now, "set tv volume 31")], lambda: now)
        self.assertEqual(scheduler.tick()[0].status, "failed")
        self.assertEqual(scheduler.tick(), [])
        self.assertEqual(session.manager.get("demo-tv").status()["volume"], 20)

    def test_invalid_configuration(self):
        for kwargs in ({"max_volume": True}, {"max_brightness": -1},
                       {"automatic_max_volume": 101}, {"protect_automatic": 1}):
            with self.assertRaises(ValueError):
                DeviceLimits("demo-tv", **kwargs)
        with self.assertRaises(ValueError):
            DeviceSafetyPolicy((DeviceLimits("demo-tv"), DeviceLimits("demo-tv")))
        with self.assertRaises(ValueError):
            DeviceSafetyPolicy([])
        with self.assertRaises(ValueError):
            self.session(DeviceLimits("tv"))

    def test_default_compatibility(self):
        session = self.session()
        for origin in CommandOrigin:
            self.assertTrue(session.execute_text("set tv volume 100", origin=origin).ok)
            self.assertTrue(session.execute_text("set light brightness 100", origin=origin).ok)

    def test_existing_state_not_silently_changed(self):
        session = self.session()
        session.execute_text("set tv volume 90")
        session = self.session(DeviceLimits("demo-tv", max_volume=60))
        self.assertEqual(session.manager.get("demo-tv").status()["volume"], 90)
        self.assertTrue(session.execute_text("turn off tv").ok)
        self.assertTrue(session.execute_text("set tv volume 60").ok)
