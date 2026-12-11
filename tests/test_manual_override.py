import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from src.core.automation_engine import AutomationEngine
from src.core.automation_rule import Rule, Trigger
from src.core.automation_store import AutomationStore
from src.core.command_outcome import CommandOutcome
from src.core.permissions import CommandOrigin
from src.core.persistent_session import PersistentSession
from src.core.safety_policy import DeviceLimits, DeviceSafetyPolicy
from src.core.scheduler import Schedule, Scheduler
from src.core.state_store import StateStore


class ManualOverrideTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.state = StateStore(Path(directory.name) / "test.sqlite3")
        self.now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        self.tick = 100
        self.session = self.restart()

    def restart(self, **options):
        return PersistentSession(self.state, wall_clock=lambda: self.now,
                                 monotonic_clock=lambda: self.tick, **options)

    def manual(self, command):
        return self.session.execute_text(command)

    def automatic(self, command):
        return self.session.execute_text(command, origin=CommandOrigin.AUTOMATION)

    def brightness(self):
        return self.session.manager.get("demo-light").status()["brightness"]

    def events(self):
        return [(device, field, event) for _, device, field, event in self.state.override_history()]

    def test_strict_duration_validation_and_allowed_endpoints(self):
        for duration in ("-1", "+1", "0", "01", "3601", "1.5", "1s", "１２", "99999", ""):
            with self.subTest(duration=duration):
                self.assertFalse(self.manual(f"override {duration} set light brightness 20").ok)
        self.assertFalse(self.manual("override 10").ok)
        self.assertFalse(self.manual("override 10 status light").ok)
        self.assertFalse(self.manual("override 10 volume up tv").ok)
        self.assertEqual(self.state.load_overrides(), [])
        self.assertEqual(self.brightness(), 100)
        self.assertTrue(self.manual("override 1 set light brightness 20").ok)
        self.assertTrue(self.manual("override 3600 set light brightness 25").ok)
        self.assertEqual(self.state.load_overrides()[0][3], 3600)

    def test_manual_state_stays_protected_and_identical_automatic_write_is_coalesced(self):
        self.assertTrue(self.manual("override 30 set light brightness 20").ok)
        self.assertTrue(self.manual("set demo-light brightness 35").ok)
        light = self.session.manager.get("demo-light")
        with patch.object(light, "set_brightness", wraps=light.set_brightness) as setter:
            self.assertEqual(self.automatic("set light brightness 35").status, "coalesced")
            self.assertEqual(self.automatic("set demo-light brightness 20").status, "override_suppressed")
            setter.assert_not_called()
        self.assertTrue(self.automatic("turn on light").ok)
        self.assertTrue(self.automatic("set tv volume 44").ok)
        self.assertEqual(self.brightness(), 35)
        self.assertEqual(self.events(), [("demo-light", "brightness", "activated")])

    def test_cancellation_has_no_state_change_or_replay(self):
        self.manual("override 15 set light brightness 30")
        self.assertEqual(self.automatic("set light brightness 90").status, "override_suppressed")
        self.assertFalse(self.automatic("cancel override light brightness").ok)
        self.assertTrue(self.manual("cancel override demo-light brightness").ok)
        self.assertFalse(self.manual("cancel override light brightness").ok)
        self.assertEqual(self.brightness(), 30)
        self.assertEqual(self.state.load_overrides(), [])
        self.assertEqual([event[2] for event in self.events()], ["activated", "cancelled"])
        self.session = self.restart()
        self.assertEqual(self.brightness(), 30)
        self.assertTrue(self.automatic("set light brightness 55").ok)

    def test_replacement_resets_deadline_for_only_that_property(self):
        self.manual("override 10 set light brightness 25")
        self.manual("override 50 turn on light")
        self.tick += 8
        self.now += timedelta(seconds=8)
        self.assertTrue(self.manual("override 20 set demo-light brightness 45").ok)
        self.tick += 2
        self.assertEqual(self.automatic("set light brightness 65").status, "override_suppressed")
        self.tick += 18
        self.assertTrue(self.automatic("set light brightness 65").ok)
        self.assertEqual(self.automatic("turn off light").status, "override_suppressed")
        self.assertEqual(len(self.state.load_overrides()), 1)

    def test_monotonic_deadline_ignores_wall_jumps_until_exact_boundary(self):
        self.manual("override 10 set light brightness 20")
        self.tick += 9.999
        start = self.now
        for offset in (5, -5):
            self.now = start + timedelta(days=offset)
            self.assertEqual(self.automatic("set light brightness 70").status, "override_suppressed")
        self.tick = 110
        self.assertTrue(self.automatic("set light brightness 70").ok)
        self.assertEqual([event[2] for event in self.events()], ["activated", "expired"])

    def test_restart_restores_remaining_time_from_utc(self):
        self.manual("override 20 set light brightness 25")
        self.manual("set light brightness 46")
        self.now += timedelta(seconds=14)
        self.tick = 10000
        self.session = self.restart()
        self.assertEqual(self.brightness(), 46)
        self.tick += 5.999
        self.assertEqual(self.automatic("set light brightness 75").status, "override_suppressed")
        self.tick = 10006
        self.assertTrue(self.automatic("set light brightness 75").ok)

    def test_restart_with_backward_wall_clock_caps_remaining_at_original_duration(self):
        self.manual("override 10 set light brightness 25")
        self.now -= timedelta(hours=1)
        self.tick = 0
        self.session = self.restart()
        self.tick = 9.999
        self.assertEqual(self.automatic("set light brightness 75").status, "override_suppressed")
        self.tick = 10
        self.assertTrue(self.automatic("set light brightness 75").ok)

    def test_restart_with_forward_wall_clock_expires_without_restoring_state(self):
        self.manual("override 10 set light brightness 25")
        self.now += timedelta(hours=1)
        self.session = self.restart()
        self.assertEqual(self.brightness(), 25)
        self.assertEqual(self.state.load_overrides(), [])
        self.assertEqual(self.events()[-1], ("demo-light", "brightness", "expired"))

    def test_malformed_persisted_records_fail_startup_without_deleting_them(self):
        stamp = self.now.isoformat()
        rows = [("light", "brightness", stamp, 10), ("unknown", "powered", stamp, 10),
                ("demo-light", "muted", stamp, 10), ("demo-light", "online", stamp, 10),
                ("demo-light", "brightness", "invalid", 10),
                ("demo-light", "brightness", "2026-01-01T00:00:00", 10),
                ("demo-light", "brightness", "9999-12-31T23:59:59+00:00", 10),
                ("demo-light", "brightness", stamp, 0), ("demo-light", "brightness", stamp, 1.5),
                ("demo-light", "brightness", stamp, 3601)]
        for row in rows:
            with self.subTest(row=row):
                with closing(self.state.connect()) as db, db:
                    db.execute("DELETE FROM manual_overrides")
                    db.execute("INSERT INTO manual_overrides VALUES (?, ?, ?, ?)", row)
                with self.assertRaises(ValueError):
                    self.restart()
                self.assertEqual(self.state.load_overrides(), [row])
                self.assertEqual(self.events(), [])

    def test_permission_and_cross_property_safety_precede_override(self):
        policy = DeviceSafetyPolicy((DeviceLimits("demo-light", max_brightness=40),))
        self.session = self.restart(safety_policy=policy)
        self.assertFalse(self.manual("override 10 turn on light").ok)
        self.assertFalse(self.automatic("override 10 set light brightness 25").ok)
        self.assertFalse(self.manual("override 10 turn on sony-tv").ok)
        self.assertEqual(self.events(), [])
        self.assertTrue(self.manual("override 10 turn off light").ok)
        result = self.automatic("turn on light")
        self.assertEqual(result.status, "failed")
        self.assertIn("Existing brightness", result.message)
        self.assertTrue(self.automatic("set light brightness 25").ok)
        self.assertEqual(self.automatic("turn on light").status, "override_suppressed")

    def test_activation_failure_rolls_back_device_history_and_override(self):
        self.manual("set light brightness 52")
        with closing(self.state.connect()) as db, db:
            db.execute("CREATE TRIGGER reject_override BEFORE INSERT ON audit_events "
                       "WHEN NEW.event_type='override.lifecycle' BEGIN SELECT RAISE(ABORT, 'test'); END")
        result = self.manual("override 10 set light brightness 25")
        self.assertIs(result.outcome, CommandOutcome.UNKNOWN)
        self.assertTrue(result.should_exit)
        self.assertEqual(self.state.load_overrides(), [])
        self.assertEqual(len(self.state.history()), 1)
        self.session = self.restart()
        self.assertEqual(self.brightness(), 52)

    def test_failed_replacement_preserves_previous_protection_after_restart(self):
        self.manual("override 100 set light brightness 52")
        with closing(self.state.connect()) as db, db:
            db.execute("CREATE TRIGGER reject_replacement BEFORE UPDATE ON manual_overrides "
                       "BEGIN SELECT RAISE(ABORT, 'test'); END")
        self.assertIs(self.manual("override 10 set light brightness 25").outcome, CommandOutcome.UNKNOWN)
        self.session = self.restart()
        self.assertEqual(self.brightness(), 52)
        self.assertEqual(self.state.load_overrides()[0][3], 100)
        self.assertEqual(self.session.blocked_devices, ("demo-light",))
        self.assertTrue(self.manual("recover virtual light").ok)
        self.assertEqual(self.automatic("set light brightness 25").status, "override_suppressed")

    def test_setter_rejection_does_not_activate_override(self):
        light = self.session.manager.get("demo-light")
        with patch.object(light, "set_brightness", side_effect=ValueError("simulated rejection")):
            result = self.manual("override 10 set light brightness 25")
        self.assertIs(result.outcome, CommandOutcome.FAILED)
        self.assertEqual(self.brightness(), 100)
        self.assertEqual(self.state.load_overrides(), [])
        self.assertEqual(self.events(), [])

    def test_ambiguous_commit_preserves_atomicity_and_stops_follow_up(self):
        record = self.state.record

        def commit_then_fail(*args, **kwargs):
            record(*args, **kwargs)
            raise sqlite3.OperationalError("simulated lost commit response")

        with patch.object(self.state, "record", side_effect=commit_then_fail) as write:
            result = self.manual("override 10 set light brightness 25")
            self.assertIs(result.outcome, CommandOutcome.UNKNOWN)
            self.assertTrue(self.automatic("set light brightness 35").should_exit)
            write.assert_called_once()
        self.session = self.restart()
        self.assertEqual(self.brightness(), 25)
        self.assertEqual(self.events(), [("demo-light", "brightness", "activated")])
        self.assertEqual(self.automatic("set light brightness 35").status, "override_suppressed")

    def test_failed_cancellation_keeps_the_override_after_restart(self):
        self.manual("override 10 set light brightness 25")
        with closing(self.state.connect()) as db, db:
            db.execute("CREATE TRIGGER reject_cancellation BEFORE INSERT ON audit_events "
                       "WHEN NEW.outcome='cancelled' BEGIN SELECT RAISE(ABORT, 'test'); END")
        self.assertIs(self.manual("cancel override light brightness").outcome, CommandOutcome.UNKNOWN)
        self.session = self.restart()
        self.assertEqual(self.automatic("set light brightness 35").status, "override_suppressed")
        self.assertEqual(self.events(), [("demo-light", "brightness", "activated")])

    def test_version_two_migration_preserves_devices_and_consumed_schedules(self):
        self.manual("set light brightness 25")
        store = AutomationStore(self.state)
        schedule = Schedule("a", self.now, "turn on light")
        store.add_schedule(schedule)
        store.claim("a", self.now, None)
        store.finish("a", self.now, "failed")
        with closing(self.state.connect()) as db, db:
            db.execute("DROP TABLE manual_overrides")
            db.execute("DROP TABLE operation_intents")
            db.execute("DROP TABLE audit_events")
            db.execute("DROP TABLE audit_identity")
            db.execute("ALTER TABLE schedule_occurrences DROP COLUMN correlation_id")
            db.execute("PRAGMA user_version=2")
        self.state = StateStore(self.state.path)
        self.session = self.restart()
        self.assertEqual(self.brightness(), 25)
        self.assertEqual(self.state.load_overrides(), [])
        self.assertEqual(AutomationStore(self.state).schedules(), [(schedule, None)])
        self.assertEqual(AutomationStore(self.state).history()[0][2], "failed")

    def test_expiration_storage_failure_stops_before_due_schedule_claim(self):
        self.manual("override 10 set light brightness 20")
        store = AutomationStore(self.state)
        schedule = Schedule("due", self.now, "set light brightness 60")
        store.add_schedule(schedule)
        engine = AutomationEngine(self.session, [])
        self.addCleanup(engine.close)
        scheduler = Scheduler(engine, [schedule], lambda: self.now, store=store)
        with closing(self.state.connect()) as db, db:
            db.execute("CREATE TRIGGER reject_expiration BEFORE INSERT ON audit_events "
                       "WHEN NEW.outcome='expired' BEGIN SELECT RAISE(ABORT, 'test'); END")
        self.tick += 10
        result, outcomes = scheduler.run_turn()
        self.assertIs(result.outcome, CommandOutcome.UNKNOWN)
        self.assertTrue(scheduler.stopped)
        self.assertEqual(outcomes, [])
        self.assertEqual(store.history(), [])
        self.assertEqual(len(self.state.load_overrides()), 1)

    def test_schedule_and_rule_suppression_is_consumed_and_idle_expiration_is_recorded(self):
        store = AutomationStore(self.state)
        rule = Rule("dim", Trigger("demo-tv", "powered", True), (), "set light brightness 40")
        schedules = [Schedule("bright", self.now, "set demo-light brightness 60"),
                     Schedule("tv", self.now, "turn on tv")]
        for schedule in schedules:
            store.add_schedule(schedule)
        engine = AutomationEngine(self.session, [rule])
        self.addCleanup(engine.close)
        scheduler = Scheduler(engine, schedules, lambda: self.now, store=store)
        result, outcomes = scheduler.run_turn("override 10 set light brightness 25")
        self.assertTrue(result.ok)
        self.assertEqual(outcomes[0].status, "override_suppressed")
        self.assertEqual(outcomes[1].automation_outcomes[0].status, "override_suppressed")
        self.tick += 10
        self.assertEqual(scheduler.tick(), [])
        self.assertEqual(self.events()[-1][2], "expired")
        self.assertEqual(self.brightness(), 25)
        self.assertEqual([row[2] for row in store.history()], ["override_suppressed", "applied"])
        self.assertEqual(Scheduler(engine, schedules, lambda: self.now, store=store).tick(), [])
