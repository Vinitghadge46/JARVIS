import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch
from uuid import UUID

from src.core.automation_engine import AutomationEngine
from src.core.automation_rule import Rule, Trigger
from src.core.automation_store import AutomationStore
from src.core.command_outcome import CommandOutcome
from src.core.permissions import CommandOrigin
from src.core.persistent_session import PersistentSession
from src.core.safety_policy import DeviceLimits, DeviceSafetyPolicy
from src.core.scheduler import Schedule, Scheduler
from src.core.state_store import StateStore


class VirtualRecoveryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "test.sqlite3"
        self.store = StateStore(self.path)
        self.session = PersistentSession(self.store)
        self.now = datetime(2026, 1, 1, tzinfo=timezone.utc)

    def observe(self, session):
        events = []
        for topic in ("device.changed", "command.completed", "storage.failed",
                      "operation.uncertain", "recovery.completed"):
            session.event_bus.subscribe(topic, events.append)
        return events

    def light(self, session=None):
        return (session or self.session).manager.get("demo-light")

    def scheduler(self, session, store, schedules, rules=()):
        engine = AutomationEngine(session, rules)
        self.addCleanup(engine.close)
        return Scheduler(engine, schedules, lambda: self.now, store=store)

    def execute_child(self, boundary):
        # os._exit bypasses cleanup and event delivery. This models process loss, not power loss.
        program = """
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from src.core.automation_engine import AutomationEngine
from src.core.automation_store import AutomationStore
from src.core.persistent_session import PersistentSession
from src.core.scheduler import Scheduler
from src.core.state_store import StateStore

state = StateStore(Path(sys.argv[1]))
store = AutomationStore(state)
session = PersistentSession(state)
session.event_bus.subscribe('device.changed', lambda event: print('change published', flush=True))
session.event_bus.subscribe('command.completed', lambda event: print('completion published', flush=True))
boundary = sys.argv[2]
commit = getattr(state, boundary)
def commit_and_exit(*args, **kwargs):
    commit(*args, **kwargs)
    os._exit(61)
setattr(state, boundary, commit_and_exit)
scheduler = Scheduler(AutomationEngine(session, []), [s for s, _ in store.schedules()],
                      lambda: datetime(2026, 1, 1, tzinfo=timezone.utc), store=store)
scheduler.tick()
"""
        return subprocess.run([sys.executable, "-c", program, str(self.path), boundary],
                              capture_output=True, text=True, timeout=15, check=False)

    def test_verified_id_is_persisted_before_setter_and_completion_precedes_events(self):
        light = self.light()
        setter = light.set_brightness
        intents_at_setter = []
        receipts_at_event = []
        events = self.observe(self.session)
        self.session.event_bus.subscribe("device.changed",
                                         lambda _: receipts_at_event.append(self.store.operation_rows()[-1][5]))

        def write(value):
            intents_at_setter.extend(self.store.operation_rows())
            setter(value)

        with patch.object(light, "set_brightness", side_effect=write):
            result = self.session.execute_text("set light brightness 25")
        self.assertIs(result.outcome, CommandOutcome.VERIFIED)
        self.assertEqual(UUID(result.operation_id).hex, result.operation_id)
        self.assertEqual(intents_at_setter[0][2:6], ("demo-light", "manual", "brightness", "pending"))
        self.assertEqual(intents_at_setter[0][0], result.operation_id)
        self.assertEqual(receipts_at_event, ["verified"])
        self.assertEqual([event.operation_id for event in events], [result.operation_id] * 2)
        other = self.session.execute_text("turn on light")
        self.assertNotEqual(other.operation_id, result.operation_id)

    def test_intent_write_failure_never_calls_setter(self):
        events = self.observe(self.session)
        with closing(self.store.connect()) as db, db:
            db.execute("CREATE TRIGGER reject_intent BEFORE INSERT ON operation_intents "
                       "BEGIN SELECT RAISE(ABORT, 'test'); END")
        with patch.object(self.light(), "set_brightness") as setter:
            result = self.session.execute_text("set light brightness 25")
            setter.assert_not_called()
        self.assertIs(result.outcome, CommandOutcome.UNKNOWN)
        self.assertTrue(result.should_exit)
        self.assertEqual(self.store.operation_rows(), [])
        self.assertEqual([event.topic for event in events], ["storage.failed"])
        self.assertEqual(events[0].operation_id, result.operation_id)

    def test_completion_failure_rolls_back_snapshot_and_override_retaining_intent(self):
        events = self.observe(self.session)
        with closing(self.store.connect()) as db, db:
            db.execute("CREATE TRIGGER reject_completion BEFORE UPDATE ON operation_intents "
                       "WHEN NEW.status='verified' BEGIN SELECT RAISE(ABORT, 'test'); END")
        result = self.session.execute_text("override 120 set light brightness 25")
        self.assertIs(result.outcome, CommandOutcome.UNKNOWN)
        self.assertEqual([event.topic for event in events], ["storage.failed"])
        self.assertEqual(self.store.operation_rows()[0][5], "pending")
        self.assertEqual(self.store.load_overrides(), [])
        self.assertEqual(self.store.override_history(), [])
        restored = PersistentSession(self.store)
        self.assertEqual(self.light(restored).status()["brightness"], 100)
        self.assertEqual(restored.blocked_devices, ("demo-light",))

    def test_ambiguous_intent_commit_does_not_attempt_mutation(self):
        begin = self.store.begin_operation

        def commit_then_raise(*args):
            begin(*args)
            raise sqlite3.OperationalError("simulated loss of intent commit response")

        with patch.object(self.store, "begin_operation", side_effect=commit_then_raise), \
                patch.object(self.light(), "set_brightness") as setter:
            result = self.session.execute_text("set light brightness 25")
            setter.assert_not_called()
        self.assertTrue(result.should_exit)
        self.assertIn("mutation was not attempted", result.message)
        self.assertEqual(self.store.operation_rows()[0][0], result.operation_id)
        self.assertEqual(PersistentSession(self.store).blocked_devices, ("demo-light",))

    def test_ambiguous_commit_keeps_verified_receipt_and_does_not_publish_success(self):
        events = self.observe(self.session)
        record = self.store.record

        def commit_then_raise(*args, **kwargs):
            record(*args, **kwargs)
            raise sqlite3.OperationalError("simulated loss of response")

        with patch.object(self.store, "record", side_effect=commit_then_raise):
            result = self.session.execute_text("override 120 set light brightness 25")
        self.assertIs(result.outcome, CommandOutcome.UNKNOWN)
        self.assertTrue(result.should_exit)
        self.assertEqual([event.topic for event in events], ["storage.failed"])
        self.assertEqual(self.store.operation_rows()[0][0], result.operation_id)
        self.assertEqual(self.store.operation_rows()[0][5], "verified")
        self.assertEqual(len(self.store.load_overrides()), 1)
        restored = PersistentSession(self.store)
        self.assertEqual(restored.blocked_devices, ())
        self.assertEqual(self.light(restored).status()["brightness"], 25)

    def test_policy_rejection_and_known_setter_failure_are_distinct(self):
        policy = DeviceSafetyPolicy((DeviceLimits("demo-light", max_brightness=50),))
        self.session = PersistentSession(self.store, safety_policy=policy)
        rejected = self.session.execute_text("set light brightness 75")
        self.assertIs(rejected.outcome, CommandOutcome.REJECTED)
        self.assertIsNone(rejected.operation_id)
        self.assertEqual(self.store.operation_rows(), [])
        with patch.object(self.light(), "set_brightness", side_effect=ValueError("simulated rejection")):
            failed = self.session.execute_text("set light brightness 20")
        self.assertIs(failed.outcome, CommandOutcome.FAILED)
        self.assertEqual(self.store.operation_rows()[0][5], "failed")
        self.assertTrue(self.session.execute_text("set light brightness 25").ok)

    def test_interrupt_after_intent_blocks_device_and_requires_explicit_recovery(self):
        store = AutomationStore(self.store)
        schedule = Schedule("due", self.now, "set light brightness 25")
        store.add_schedule(schedule)
        child = self.execute_child("begin_operation")
        self.assertEqual((child.returncode, child.stdout), (61, ""), child.stderr)
        restored = PersistentSession(self.store)
        self.assertEqual(self.light(restored).status()["brightness"], 100)
        self.assertEqual(restored.blocked_devices, ("demo-light",))
        scheduler = self.scheduler(restored, store, [schedule])
        self.assertEqual(scheduler.interrupted_occurrences, (("due", self.now),))
        self.assertEqual(scheduler.tick(), [])
        self.assertEqual(store.history()[0][2], "claimed")
        self.assertFalse(restored.execute_text("set light brightness 75").ok)
        self.assertTrue(restored.execute_text("set tv volume 42").ok)
        self.assertFalse(restored.execute_text("recover virtual light", origin=CommandOrigin.AUTOMATION).ok)
        events = self.observe(restored)
        self.assertTrue(restored.execute_text("recover virtual light").ok)
        self.assertTrue(restored.execute_text("recover virtual demo-light").ok)
        self.assertEqual([event.topic for event in events], ["recovery.completed"])
        self.assertEqual(events[0].operation_id, self.store.operation_rows()[0][0])
        self.assertEqual(self.store.operation_rows()[0][5], "recovered")
        self.assertEqual(restored.blocked_devices, ())
        self.assertEqual(self.light(restored).status()["brightness"], 100)
        self.assertEqual(scheduler.tick(), [])

    def test_interrupt_after_completion_commit_restores_state_without_replaying_claim(self):
        store = AutomationStore(self.store)
        schedule = Schedule("due", self.now, "set light brightness 25")
        store.add_schedule(schedule)
        child = self.execute_child("record")
        self.assertEqual((child.returncode, child.stdout), (61, ""), child.stderr)
        restored = PersistentSession(self.store)
        self.assertEqual(restored.blocked_devices, ())
        self.assertEqual(self.light(restored).status()["brightness"], 25)
        self.assertEqual(self.store.operation_rows()[0][5], "verified")
        scheduler = self.scheduler(restored, store, [schedule])
        self.assertEqual(scheduler.interrupted_occurrences, (("due", self.now),))
        self.assertEqual(scheduler.tick(), [])
        self.assertEqual(len(self.store.operation_rows()), 1)

    def test_unexpected_failure_isolated_without_undoing_earlier_rule(self):
        trigger = Trigger("demo-tv", "powered", True)
        rules = [Rule("earlier", trigger, (), "set tv volume 42"),
                 Rule("uncertain", trigger, (), "set light brightness 25"),
                 Rule("unrelated", trigger, (), "mute tv")]
        engine = AutomationEngine(self.session, rules)
        self.addCleanup(engine.close)
        light = self.light()
        setter = light.set_brightness

        def write_then_error(value):
            setter(value)
            raise RuntimeError("simulated unexpected setter failure")

        with patch.object(light, "set_brightness", side_effect=write_then_error):
            self.assertTrue(engine.execute_text("turn on tv").ok)
        self.assertEqual([outcome.status for outcome in engine.outcomes], ["applied", "uncertain", "applied"])
        self.assertEqual(self.session.blocked_devices, ("demo-light",))
        self.assertEqual(self.light().status()["brightness"], 100)
        tv = self.session.manager.get("demo-tv").status()
        self.assertEqual(tv["volume"], 42)
        self.assertTrue(tv["muted"])
        self.assertTrue(self.session.execute_text("set tv volume 50").ok)
        self.assertEqual(PersistentSession(self.store).blocked_devices, ("demo-light",))

    def test_collateral_state_change_causes_global_stop(self):
        def change_unrelated(_):
            self.session.manager.get("demo-tv").set_volume(70)
            raise RuntimeError("simulated collateral state change")

        with patch.object(self.light(), "set_brightness", side_effect=change_unrelated):
            result = self.session.execute_text("set light brightness 25")
        self.assertTrue(result.should_exit and self.session.storage_uncertain)
        self.assertTrue(self.session.execute_text("set tv volume 42").should_exit)
        self.assertEqual(PersistentSession(self.store).blocked_devices, ("demo-light",))

    def test_setter_return_without_requested_state_is_not_verified(self):
        events = self.observe(self.session)
        with patch.object(self.light(), "set_brightness"):
            result = self.session.execute_text("set light brightness 25")
        self.assertIs(result.outcome, CommandOutcome.UNKNOWN)
        self.assertFalse(result.should_exit)
        self.assertEqual(self.session.blocked_devices, ("demo-light",))
        self.assertEqual([event.topic for event in events], ["operation.uncertain"])
        self.assertEqual(self.store.operation_rows()[0][5], "pending")

    def test_recovery_refuses_snapshot_mismatch(self):
        store = AutomationStore(self.store)
        store.add_schedule(Schedule("due", self.now, "set light brightness 25"))
        child = self.execute_child("begin_operation")
        self.assertEqual(child.returncode, 61, child.stderr)
        restored = PersistentSession(self.store)
        self.light(restored).set_brightness(13)
        result = restored.execute_text("recover virtual light")
        self.assertIs(result.outcome, CommandOutcome.UNKNOWN)
        self.assertTrue(result.should_exit)
        self.assertEqual(restored.blocked_devices, ("demo-light",))
        self.assertEqual(self.store.operation_rows()[0][5], "pending")

    def test_local_schedule_failure_pauses_automation_but_leaves_manual_input(self):
        store = AutomationStore(self.store)
        schedule = Schedule("due", self.now, "set light brightness 25")
        store.add_schedule(schedule)
        rule = Rule("light", Trigger("demo-tv", "powered", True), (), "turn on light")
        scheduler = self.scheduler(self.session, store, [schedule], [rule])
        with closing(self.store.connect()) as db, db:
            db.execute("CREATE TRIGGER reject_claim BEFORE INSERT ON schedule_occurrences "
                       "BEGIN SELECT RAISE(ABORT, 'test'); END")
        self.assertEqual(scheduler.tick()[0].status, "storage_failed")
        self.assertTrue(scheduler.stopped and scheduler.manual_fallback)
        result, outcomes = scheduler.run_turn("turn on tv")
        self.assertTrue(result.ok)
        self.assertEqual(outcomes, [])
        self.assertFalse(self.light().status()["powered"])
        self.assertEqual(store.history(), [])

    def test_unverified_schedule_storage_failure_stops_manual_mutations(self):
        store = AutomationStore(self.store)
        schedule = Schedule("due", self.now, "set light brightness 25")
        store.add_schedule(schedule)
        scheduler = self.scheduler(self.session, store, [schedule])
        with patch.object(store, "claim", side_effect=sqlite3.OperationalError("unverified")):
            self.assertEqual(scheduler.tick()[0].status, "storage_failed")
        self.assertTrue(scheduler.stopped)
        self.assertFalse(scheduler.manual_fallback)
        self.assertTrue(self.session.execute_text("set tv volume 44").should_exit)
        self.assertEqual(self.store.operation_rows(), [])

    def test_local_schedule_finish_failure_leaves_verified_state_and_consumed_claim(self):
        store = AutomationStore(self.store)
        schedule = Schedule("due", self.now, "set light brightness 25")
        store.add_schedule(schedule)
        scheduler = self.scheduler(self.session, store, [schedule])
        with closing(self.store.connect()) as db, db:
            db.execute("CREATE TRIGGER reject_finish BEFORE UPDATE ON schedule_occurrences "
                       "BEGIN SELECT RAISE(ABORT, 'test'); END")
        outcome = scheduler.tick()[0]
        self.assertEqual(outcome.status, "storage_failed")
        self.assertTrue(scheduler.manual_fallback)
        self.assertEqual(self.store.operation_rows()[0][0], outcome.operation_id)
        restored = PersistentSession(self.store)
        self.assertEqual(self.light(restored).status()["brightness"], 25)
        self.assertEqual(restored.blocked_devices, ())
        restarted = self.scheduler(restored, store, [schedule])
        self.assertEqual(restarted.interrupted_occurrences, (("due", self.now),))
        self.assertEqual(restarted.tick(), [])

    def test_versioned_database_missing_table_is_not_recreated(self):
        with closing(self.store.connect()) as db, db:
            db.execute("DROP TABLE devices")
        with self.assertRaisesRegex(sqlite3.DatabaseError, "table is missing"):
            StateStore(self.path)
        with closing(self.store.connect()) as db:
            self.assertIsNone(db.execute("SELECT name FROM sqlite_master WHERE name='devices'").fetchone())

    def test_malformed_intent_and_incomplete_occurrence_fail_closed(self):
        self.session.execute_text("turn on light")
        with closing(self.store.connect()) as db, db:
            db.execute("UPDATE operation_intents SET status='pending', finished_at='bad'")
        with self.assertRaises(ValueError):
            PersistentSession(self.store)
        self.assertEqual(self.store.operation_rows()[0][5], "pending")
        with closing(self.store.connect()) as db, db:
            db.execute("DELETE FROM operation_intents")
            db.execute("INSERT INTO schedule_occurrences(schedule_id, due, status) VALUES ('due', ?, 'claimed')",
                       (self.now.isoformat(),))
        store = AutomationStore(self.store)
        schedule = Schedule("due", self.now, "set light brightness 25")
        store.add_schedule(schedule)
        with self.assertRaises(ValueError):
            self.scheduler(PersistentSession(self.store), store, [schedule])

    def test_recovers_schema_zero_through_four_with_existing_snapshots(self):
        for version in range(5):
            with self.subTest(version=version):
                path = self.path.with_name(f"legacy-{version}.sqlite3")
                old = StateStore(path)
                PersistentSession(old).execute_text("set light brightness 37")
                with closing(old.connect()) as db, db:
                    db.execute("DROP TABLE audit_events")
                    db.execute("DROP TABLE audit_identity")
                    if version < 4:
                        db.execute("DROP TABLE operation_intents")
                    else:
                        db.execute("ALTER TABLE operation_intents DROP COLUMN correlation_id")
                    if version < 3:
                        db.execute("DROP TABLE manual_overrides")
                    else:
                        db.execute("CREATE TABLE override_events (id INTEGER PRIMARY KEY, timestamp TEXT, "
                                   "device_id TEXT, property TEXT, kind TEXT)")
                    if version < 2:
                        db.execute("DROP TABLE automation_rules")
                        db.execute("DROP TABLE schedule_occurrences")
                        db.execute("DROP TABLE schedules")
                    else:
                        db.execute("ALTER TABLE schedule_occurrences DROP COLUMN correlation_id")
                    db.execute(f"PRAGMA user_version={version}")
                migrated = StateStore(path)
                self.assertEqual(self.light(PersistentSession(migrated)).status()["brightness"], 37)
                self.assertEqual(len(migrated.history()), 1)
                operations = migrated.operation_rows()
                if version == 4:
                    self.assertEqual(operations[0][0], operations[0][7])
                else:
                    self.assertEqual(operations, [])
                with closing(migrated.connect()) as db:
                    self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 5)
