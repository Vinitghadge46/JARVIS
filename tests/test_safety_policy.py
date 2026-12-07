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

    def test_activation_volume_all_origins(self):
        self.session().execute_text("set tv volume 90")
        session = self.session(DeviceLimits("demo-tv", max_volume=60))
        for origin in CommandOrigin:
            result = session.execute_text("turn on tv", origin=origin)
            self.assertEqual(result.message, "Existing volume exceeds absolute limit")
            self.assertFalse(result.ok)
        self.assertFalse(session.manager.get("demo-tv").status()["powered"])
        self.assertEqual(session.manager.get("demo-tv").status()["volume"], 90)
        self.assertTrue(session.execute_text("set tv volume 60").ok)
        self.assertTrue(session.execute_text("turn on tv").ok)

    def test_activation_brightness_all_origins(self):
        session = self.session(DeviceLimits("demo-light", max_brightness=80))
        for origin in CommandOrigin:
            result = session.execute_text("turn on light", origin=origin)
            self.assertEqual(result.message, "Existing brightness exceeds absolute limit")
            self.assertFalse(result.ok)
        self.assertFalse(session.manager.get("demo-light").status()["powered"])
        self.assertTrue(session.execute_text("set light brightness 80").ok)
        self.assertTrue(session.execute_text("turn on light").ok)

    def test_restored_powered_state_manual_recovery(self):
        session = self.session()
        session.execute_text("set tv volume 90")
        session.execute_text("turn on tv")
        session = self.session(DeviceLimits("demo-tv", max_volume=60,
                                            protect_automatic=True))
        self.assertTrue(session.manager.get("demo-tv").status()["powered"])
        self.assertFalse(session.execute_text("turn on tv").ok)
        self.assertTrue(session.execute_text("turn off tv").ok)
        self.assertTrue(session.execute_text("set tv volume 60").ok)
        self.assertTrue(session.execute_text("turn on tv").ok)

    def test_activation_automatic_only_limit_not_rechecked(self):
        session = self.session(DeviceLimits("demo-tv", max_volume=70,
                                            automatic_max_volume=10))
        for origin in (CommandOrigin.AUTOMATION, CommandOrigin.SCHEDULE):
            self.assertTrue(session.execute_text("turn on tv", origin=origin).ok)
            self.assertTrue(session.execute_text("turn off tv").ok)

    def test_activation_protection_and_permission_precedence(self):
        session = self.session(DeviceLimits("demo-light", max_brightness=80,
                                            protect_automatic=True),
                               policy=PermissionPolicy(schedule_actions=frozenset()))
        self.assertEqual(session.execute_text("turn on light", origin=CommandOrigin.SCHEDULE).message,
                         "Permission denied")
        self.assertEqual(session.execute_text("turn on light", origin=CommandOrigin.AUTOMATION).message,
                         "Device protected from automatic changes")

    def test_activation_alias_and_events(self):
        session = self.session(DeviceLimits("demo-light", max_brightness=80))
        events = []
        session.event_bus.subscribe("command.completed", events.append)
        session.event_bus.subscribe("device.changed", events.append)
        self.assertFalse(session.dispatcher.execute(parse_command("turn on demo-light")).ok)
        self.assertFalse(session.execute_text("turn on demo-light").ok)
        self.assertEqual([(e.topic, e.ok) for e in events], [("command.completed", False)])
        self.assertEqual(self.store.history()[-1][1:], ("power", 0))

    def test_activation_schedule_denied(self):
        session = self.session(DeviceLimits("demo-light", max_brightness=80))
        engine = AutomationEngine(session, [])
        self.addCleanup(engine.close)
        now = datetime.now(timezone.utc)
        scheduler = Scheduler(engine, [Schedule("unsafe-on", now, "turn on light")], lambda: now)
        self.assertEqual(scheduler.tick()[0].status, "failed")
        self.assertEqual(scheduler.tick(), [])
        self.assertFalse(session.manager.get("demo-light").status()["powered"])

    def test_activation_invalid_snapshot(self):
        policy = DeviceSafetyPolicy((DeviceLimits("demo-tv"),))
        for snapshot in ({}, {"volume": True}, {"volume": 101}, {"volume": -1}):
            self.assertEqual(policy.activation_denial_reason("demo-tv", snapshot, ("volume",)),
                             "Cannot verify existing volume")
        self.assertIsNone(policy.activation_denial_reason("demo-tv", {"volume": 100}, ("volume",)))
