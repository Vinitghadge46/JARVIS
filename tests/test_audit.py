import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from src.audit_cli import main, read_audit
from src.core.audit import AUDIT_AGE, MAX_AUDIT_ROWS, AuditEvent, new_correlation_id, stamp
from src.core.automation_engine import AutomationEngine
from src.core.automation_rule import Condition, Rule, Trigger
from src.core.automation_store import AutomationStore
from src.core.command_outcome import CommandOutcome
from src.core.conflict_resolver import VirtualMutation
from src.core.operation_intent import OperationIntent
from src.core.permissions import CommandOrigin, PermissionPolicy
from src.core.persistent_session import PersistentSession
from src.core.safety_policy import DeviceLimits, DeviceSafetyPolicy
from src.core.scheduler import Schedule, Scheduler
from src.core.state_store import StateStore
from src.devices.virtual_light import VirtualLight


class AuditTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "test.sqlite3"
        self.now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        self.state = StateStore(self.path, audit_clock=lambda: self.now)
        self.session = PersistentSession(self.state)

    def log(self, **filters):
        return read_audit(self.path, **filters)

    def audit_trigger(self, condition, operation="INSERT"):
        with closing(self.state.connect()) as db, db:
            db.execute(f"CREATE TRIGGER reject_audit BEFORE {operation} ON audit_events "
                       f"WHEN {condition} BEGIN SELECT RAISE(ABORT, 'synthetic'); END")

    def scheduler(self, schedules, rules=()):
        store = AutomationStore(self.state)
        for schedule in schedules:
            store.add_schedule(schedule)
        engine = AutomationEngine(self.session, rules)
        self.addCleanup(engine.close)
        return Scheduler(engine, schedules, lambda: self.now, store=store), store

    def test_policy_and_safety_denials_preserve_structured_target_and_codes(self):
        policy = PermissionPolicy(automation_actions=frozenset())
        safety = DeviceSafetyPolicy((DeviceLimits("demo-light", max_brightness=45),))
        session = PersistentSession(self.state, policy=policy, safety_policy=safety)
        denied = session.execute_text("turn on light", origin=CommandOrigin.AUTOMATION)
        unsafe = session.execute_text("turn on DEMO-LIGHT")
        self.assertFalse(denied.ok or unsafe.ok)
        self.assertEqual(self.state.operation_rows(), [])
        self.assertEqual([item["outcome"] for item in self.log(device="demo-light")],
                         ["safety_denied", "permission_denied"])
        self.assertEqual(self.log(origin="automation")[0]["action"], "power")

    def test_turn_correlation_spans_manual_schedule_rule_and_conflict(self):
        schedules = [Schedule("bright", self.now, "set light brightness 80"),
                     Schedule("tv", self.now, "turn on tv")]
        rule = Rule("dim", Trigger("demo-tv", "powered", True), (), "set light brightness 45")
        scheduler, _ = self.scheduler(schedules, [rule])
        manual, outcomes = scheduler.run_turn("set demo-light brightness 25")
        records = self.log(correlation_id=manual.correlation_id)
        self.assertTrue(manual.ok)
        self.assertEqual({entry["origin"] for entry in records}, {"manual", "schedule", "automation"})
        self.assertTrue(all(outcome.correlation_id == manual.correlation_id for outcome in outcomes))
        self.assertTrue(any(row["event_type"] == "rule.result" and row["outcome"] == "conflict_suppressed"
                            for row in records))
        self.assertEqual(len({row["subject_id"] for row in records if row["event_type"] == "schedule.claim"}), 2)
        claim_subjects = {row["subject_id"] for row in records if row["event_type"] == "schedule.claim"}
        self.assertEqual({row["subject_id"] for row in records if row["event_type"] == "command.result"
                          and row["origin"] == "schedule"}, claim_subjects)
        associated = [row for row in records if row["operation_id"] == manual.operation_id]
        self.assertEqual({row["outcome"] for row in associated}, {"started", "verified"})

    def test_override_lifecycle_and_automatic_outcomes(self):
        session = self.session
        result = session.execute_text("override 120 set light brightness 25")
        self.assertEqual({row["outcome"] for row in self.log(correlation_id=result.correlation_id)},
                         {"started", "verified", "activated"})
        session.execute_text("set light brightness 50", origin=CommandOrigin.SCHEDULE)
        session.execute_text("set demo-light brightness 25", origin=CommandOrigin.SCHEDULE)
        self.assertEqual({row["outcome"] for row in self.log(origin="schedule")},
                         {"override_suppressed", "coalesced"})
        result = session.execute_text("cancel override light brightness")
        self.assertEqual({row["outcome"] for row in self.log(correlation_id=result.correlation_id)},
                         {"verified", "cancelled"})

    def test_failed_intent_audit_prevents_mutation_and_rolls_back_intent(self):
        self.audit_trigger("NEW.event_type='operation.intent'")
        device = self.session.manager.get("demo-light")
        with patch.object(device, "set_brightness") as setter:
            result = self.session.execute_text("set light brightness 25")
            setter.assert_not_called()
        self.assertIs(result.outcome, CommandOutcome.UNKNOWN)
        self.assertTrue(result.should_exit)
        self.assertEqual(self.state.operation_rows(), [])
        self.assertEqual(self.log(), [])

    def test_failed_completion_audit_rolls_back_snapshot_and_override(self):
        self.audit_trigger("NEW.event_type='command.result' AND NEW.action='brightness'")
        events = []
        self.session.event_bus.subscribe("device.changed", events.append)
        self.session.event_bus.subscribe("command.completed", events.append)
        result = self.session.execute_text("override 120 set light brightness 25")
        self.assertTrue(result.should_exit)
        self.assertIs(result.outcome, CommandOutcome.UNKNOWN)
        self.assertEqual(self.state.load_overrides(), [])
        self.assertEqual(self.state.override_history(), [])
        self.assertEqual(self.state.operation_rows()[0][5], "pending")
        self.assertEqual(events, [])
        restored = PersistentSession(self.state)
        self.assertEqual(restored.manager.get("demo-light").status()["brightness"], 100)
        self.assertEqual(restored.blocked_devices, ("demo-light",))
        self.assertEqual(self.log(correlation_id=result.correlation_id)[0]["outcome"], "interrupted")

    def test_schedule_claim_audit_failure_preserves_cursor_and_prevents_mutation(self):
        scheduler, store = self.scheduler([Schedule("light-on", self.now, "turn on light")])
        self.audit_trigger("NEW.event_type='schedule.claim'")
        outcomes = scheduler.tick()
        self.assertEqual(outcomes[0].status, "storage_failed")
        self.assertFalse(scheduler.manual_fallback)
        self.assertEqual(store.history(), [])
        self.assertEqual(store.schedules()[0][1], self.now)
        self.assertFalse(self.session.manager.get("demo-light").status()["powered"])

    def test_schedule_finish_audit_failure_leaves_claim_and_committed_command(self):
        scheduler, store = self.scheduler([Schedule("light-on", self.now, "turn on light")])
        self.audit_trigger("NEW.event_type='schedule.result'")
        self.assertEqual(scheduler.tick()[0].status, "storage_failed")
        self.assertEqual(store.history()[0][2], "claimed")
        restored = PersistentSession(self.state)
        self.assertTrue(restored.manager.get("demo-light").status()["powered"])
        engine = AutomationEngine(restored, [])
        self.addCleanup(engine.close)
        restarted = Scheduler(engine, [schedule for schedule, _ in store.schedules()], lambda: self.now, store)
        self.assertEqual(restarted.tick(), [])
        self.assertEqual(self.log(outcome="interrupted")[0]["event_type"], "schedule.interrupted")

    def test_recovery_correlation_survives_restart(self):
        correlation = new_correlation_id()
        intent = OperationIntent.create(VirtualMutation("demo-light", "brightness", 25), CommandOrigin.MANUAL,
                                        correlation)
        self.state.begin_operation(intent, self.session.manager.list_devices())
        restored = PersistentSession(StateStore(self.path, audit_clock=lambda: self.now))
        result = restored.execute_text("recover virtual light")
        self.assertTrue(result.ok)
        rows = self.log(correlation_id=correlation)
        self.assertEqual([row["outcome"] for row in rows], ["recovered", "interrupted", "started"])
        self.assertTrue(all(row["operation_id"] == intent.operation_id for row in rows))
        self.assertEqual(self.log(correlation_id=result.correlation_id)[0]["operation_id"], intent.operation_id)

    def test_recovery_requires_audit_commit_to_release_scope(self):
        intent = OperationIntent.create(VirtualMutation("demo-light", "brightness", 25), CommandOrigin.MANUAL,
                                        new_correlation_id())
        self.state.begin_operation(intent, self.session.manager.list_devices())
        restored = PersistentSession(self.state)
        self.audit_trigger("NEW.event_type='recovery.result'")
        result = restored.execute_text("recover virtual light")
        self.assertTrue(result.should_exit)
        self.assertEqual(self.state.operation_rows()[0][5], "pending")
        self.assertEqual(restored.blocked_devices, ("demo-light",))

    def test_age_and_count_retention_preserve_pending_intents_and_claimed_occurrences(self):
        intent = OperationIntent.create(VirtualMutation("demo-light", "brightness", 25), CommandOrigin.MANUAL,
                                        new_correlation_id())
        self.state.begin_operation(intent, self.session.manager.list_devices())
        store = AutomationStore(self.state)
        schedule = Schedule("due", self.now, "turn on light")
        store.add_schedule(schedule)
        store.claim(schedule.schedule_id, schedule.first, None)
        equal = new_correlation_id()
        older = new_correlation_id()
        with closing(self.state.connect()) as db, db:
            fields = "INSERT INTO audit_events(timestamp,event_type,outcome,correlation_id,origin) VALUES (?, 'command.result', 'verified', ?, 'manual')"
            db.executemany(fields, [(stamp(self.now - AUDIT_AGE), equal),
                                    (stamp(self.now - AUDIT_AGE - timedelta(microseconds=1)), older)])
        self.state.record_audit(())
        self.assertEqual(len(self.log(correlation_id=equal)), 1)
        self.assertEqual(self.log(correlation_id=older), [])
        with closing(self.state.connect()) as db, db:
            db.executemany(fields, [(stamp(self.now), new_correlation_id()) for _ in range(MAX_AUDIT_ROWS + 2)])
        newest = new_correlation_id()
        self.state.record_audit((AuditEvent("command.result", "verified", newest, "manual"),))
        with closing(self.state.connect()) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM audit_events").fetchone()[0], MAX_AUDIT_ROWS)
        self.assertEqual(self.log()[0]["correlation_id"], newest)
        self.assertEqual(self.log(correlation_id=equal), [])
        self.assertEqual(self.state.operation_rows()[0][5], "pending")
        self.assertEqual(store.history()[0][2], "claimed")

    def test_retention_failure_rolls_back_required_audit_and_intent(self):
        self.session.execute_text("status light")
        self.now += AUDIT_AGE + timedelta(seconds=1)
        self.audit_trigger("1", "DELETE")
        with patch.object(self.session.manager.get("demo-light"), "set_brightness") as setter:
            self.assertTrue(self.session.execute_text("set light brightness 25").should_exit)
            setter.assert_not_called()
        self.assertEqual(self.state.operation_rows(), [])
        self.assertEqual(len(self.log()), 1)

    def test_privacy_alias_is_stable_and_read_only_filters_are_bounded(self):
        private = "person-ssid-192.168.1.10"
        device = VirtualLight(private, "Private household name")
        self.state.record((device,), "list", True)
        first = PersistentSession(self.state).execute_text(f"override 120 set {private} brightness 25")
        restarted = PersistentSession(self.state)
        second = restarted.execute_text(f"status {private}")
        self.assertFalse(restarted.execute_text("unrestricted sentence with synthetic-psk").ok)
        self.assertTrue(first.ok and second.ok)
        alias = self.log(correlation_id=first.correlation_id)[0]["device_id"]
        self.assertRegex(alias, r"^device-[0-9a-f]{32}$")
        self.assertEqual(self.log(correlation_id=second.correlation_id)[0]["device_id"], alias)
        text = json.dumps(self.log(device=alias)) + json.dumps(self.state.override_history())
        self.assertNotIn(private, text)
        self.assertNotIn("Private household name", text)
        self.assertNotIn("override 120", text)
        self.assertNotIn("synthetic-psk", json.dumps(self.log()))
        output = []
        self.assertEqual(main(["--db", str(self.path), "--device", alias, "--limit", "1"], write=output.append), 0)
        self.assertEqual(len(output), 1)
        with self.assertRaises(ValueError):
            self.log(limit=201)
        missing = self.path.with_name("missing.sqlite3")
        self.assertEqual(main(["--db", str(missing)], write=output.append), 1)
        self.assertFalse(missing.exists())

    def test_malformed_stored_event_is_not_displayed(self):
        self.session.execute_text("status light")
        with closing(self.state.connect()) as db, db:
            db.execute("UPDATE audit_events SET action='unrestricted secret'")
        output = []
        self.assertEqual(main(["--db", str(self.path)], write=output.append), 1)
        self.assertNotIn("secret", "\n".join(output))

    def test_rule_condition_skip_audits_action_without_running_it(self):
        rule = Rule("private-room-rule", Trigger("demo-tv", "powered", True),
                    (Condition("demo-light", "powered", True),), "set light brightness 45")
        engine = AutomationEngine(self.session, [rule])
        self.addCleanup(engine.close)
        result = engine.execute_text("turn on tv")
        row = self.log(correlation_id=result.correlation_id, outcome="condition_skipped")[0]
        self.assertEqual((row["action"], row["device_id"], row["event_type"]),
                         ("brightness", "demo-light", "rule.result"))
        self.assertNotIn(rule.rule_id, json.dumps(row))

    def test_version_four_migration_preserves_pending_and_claimed_records(self):
        intent = OperationIntent.create(VirtualMutation("demo-light", "brightness", 25), CommandOrigin.MANUAL,
                                        new_correlation_id())
        self.state.begin_operation(intent, self.session.manager.list_devices())
        store = AutomationStore(self.state)
        schedule = Schedule("due", self.now, "turn on light")
        store.add_schedule(schedule)
        store.claim(schedule.schedule_id, schedule.first, None)
        with closing(self.state.connect()) as db, db:
            db.execute("DROP TABLE audit_events")
            db.execute("DROP TABLE audit_identity")
            db.execute("ALTER TABLE operation_intents DROP COLUMN correlation_id")
            db.execute("ALTER TABLE schedule_occurrences DROP COLUMN correlation_id")
            db.execute("CREATE TABLE override_events (id INTEGER PRIMARY KEY, timestamp TEXT, "
                       "device_id TEXT, property TEXT, kind TEXT)")
            db.execute("INSERT INTO override_events VALUES (1, ?, 'private-name', 'brightness', 'expired')",
                       (self.now.isoformat(),))
            db.execute("PRAGMA user_version=4")
        self.state = StateStore(self.path, audit_clock=lambda: self.now)
        restored = PersistentSession(self.state)
        self.assertEqual(restored.blocked_devices, ("demo-light",))
        self.assertEqual(self.log(correlation_id=intent.operation_id)[0]["outcome"], "interrupted")
        store = AutomationStore(self.state)
        engine = AutomationEngine(restored, [])
        self.addCleanup(engine.close)
        scheduler = Scheduler(engine, [schedule], lambda: self.now, store)
        self.assertEqual(scheduler.interrupted_occurrences, (("due", self.now),))
        self.assertEqual(scheduler.tick(), [])
        self.assertEqual(store.history()[0][2], "claimed")
        self.assertRegex(self.state.override_history()[0][1], r"^device-[0-9a-f]{32}$")
        self.assertNotIn("private-name", json.dumps(self.log()))
