import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import DEFAULT, patch

from src.core.automation_engine import AutomationEngine
from src.core.automation_rule import Condition, Rule, Trigger
from src.core.automation_store import AutomationStore
from src.core.command_outcome import CommandOutcome
from src.core.permissions import DEVICE_ACTIONS, PermissionPolicy
from src.core.persistent_session import PersistentSession
from src.core.safety_policy import DeviceLimits, DeviceSafetyPolicy
from src.core.scheduler import Schedule, Scheduler
from src.core.state_store import StateStore


class ConflictResolutionTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.state = StateStore(Path(directory.name) / "test.sqlite3")
        self.store = AutomationStore(self.state)
        self.session = PersistentSession(self.state)
        self.now = datetime(2026, 1, 1, tzinfo=timezone.utc)

    def scheduler(self, actions, rules=(), **limits):
        engine = AutomationEngine(self.session, rules, **limits)
        self.addCleanup(engine.close)
        schedules = tuple(Schedule(*action) for action in actions)
        for schedule in schedules:
            self.store.add_schedule(schedule)
        return Scheduler(engine, schedules, lambda: self.now, store=self.store)

    def light(self):
        return self.session.manager.get("demo-light")

    def test_manual_alias_wins_identical_write_coalesces_and_power_is_compatible(self):
        scheduler = self.scheduler([
            ("opposite", self.now, "set demo-light brightness 60"),
            ("same", self.now, "set demo-light brightness 30"),
            ("power", self.now, "turn on demo-light"),
        ])
        with patch.object(self.light(), "set_brightness", wraps=self.light().set_brightness) as write:
            result, outcomes = scheduler.run_turn("set light brightness 30")
        self.assertTrue(result.ok)
        self.assertEqual([outcome.status for outcome in outcomes],
                         ["conflict_suppressed", "coalesced", "applied"])
        write.assert_called_once_with(30)
        self.assertEqual(self.light().status()["brightness"], 30)
        self.assertTrue(self.light().status()["powered"])
        self.assertEqual([row[2] for row in self.store.history()],
                         ["conflict_suppressed", "coalesced", "applied"])
        restarted = Scheduler(scheduler.engine, scheduler.schedules, lambda: self.now, store=self.store)
        self.assertEqual(restarted.tick(), [])

    def test_schedule_definition_order_breaks_ties_and_next_turn_starts_fresh(self):
        interval = timedelta(seconds=5)
        scheduler = self.scheduler([
            ("z-first", self.now, "set tv volume 30"),
            ("a-second", self.now, "set demo-tv volume 75", interval),
        ])
        self.assertEqual([outcome.status for outcome in scheduler.tick()],
                         ["applied", "conflict_suppressed"])
        self.assertEqual(scheduler.tick(), [])
        self.now += timedelta(seconds=16)
        self.assertEqual([outcome.status for outcome in scheduler.tick()], ["applied"])
        self.assertEqual(scheduler.next_due["a-second"], self.now + timedelta(seconds=4))
        self.assertEqual(self.session.manager.get("demo-tv").status()["volume"], 75)

    def test_due_root_beats_a_rule_triggered_by_the_ready_manual_command(self):
        rule = Rule("dim", Trigger("demo-tv", "powered", True), (), "set light brightness 20")
        scheduler = self.scheduler([("bright", self.now, "set light brightness 65")], [rule])
        result, outcomes = scheduler.run_turn("turn on tv")
        self.assertTrue(result.ok)
        self.assertEqual(outcomes[0].status, "applied")
        self.assertEqual(scheduler.engine.outcomes[0].status, "conflict_suppressed")
        self.assertEqual(self.light().status()["brightness"], 65)

    def test_schedule_conditions_see_earlier_roots_and_rules_see_all_due_roots(self):
        trigger = Trigger("demo-tv", "powered", True)
        rules = [Rule("z-first", trigger, (Condition("demo-tv", "volume", 52),), "turn on light"),
                 Rule("a-second", trigger, (), "turn off demo-light")]
        scheduler = self.scheduler([
            ("tv-on", self.now, "turn on tv"),
            ("tv-volume", self.now, "set tv volume 52", None,
             (Condition("demo-tv", "powered", True),)),
            ("light-brightness", self.now, "set light brightness 40", None,
             (Condition("demo-light", "powered", True),)),
        ], rules)
        outcomes = scheduler.tick()
        self.assertEqual([outcome.status for outcome in outcomes],
                         ["applied", "applied", "condition_skipped"])
        self.assertEqual([(rule.rule_id, rule.status) for rule in outcomes[0].automation_outcomes],
                         [("z-first", "applied"), ("a-second", "conflict_suppressed")])
        self.assertTrue(self.light().status()["powered"])
        self.assertEqual(self.light().status()["brightness"], 100)

    def test_schedule_root_beats_rule_from_an_earlier_schedule(self):
        rule = Rule("dim", Trigger("demo-tv", "powered", True), (), "set light brightness 20")
        scheduler = self.scheduler([
            ("tv-on", self.now, "turn on tv"),
            ("brightness", self.now, "set light brightness 65"),
        ], [rule])
        outcomes = scheduler.tick()
        self.assertEqual(outcomes[0].automation_outcomes[0].status, "conflict_suppressed")
        self.assertEqual(self.light().status()["brightness"], 65)

    def test_rule_ties_follow_admission_order_across_roots_and_descendants(self):
        rules = [Rule("first", Trigger("demo-tv", "powered", True), (), "turn on light"),
                 Rule("descendant", Trigger("demo-light", "powered", True), (),
                      "set light brightness 20"),
                 Rule("other-root", Trigger("demo-tv", "muted", True), (),
                      "set light brightness 80")]
        scheduler = self.scheduler([("mute", self.now, "mute tv")], rules)
        _, outcomes = scheduler.run_turn("turn on tv")
        self.assertEqual(outcomes[0].automation_outcomes[0].status, "applied")
        self.assertEqual([(rule.rule_id, rule.status) for rule in scheduler.engine.outcomes],
                         [("first", "applied"), ("descendant", "conflict_suppressed")])
        self.assertEqual(self.light().status()["brightness"], 80)

    def test_denied_schedule_does_not_reserve_the_property(self):
        policy = PermissionPolicy(schedule_actions=DEVICE_ACTIONS - {"brightness"})
        self.session = PersistentSession(self.state, policy=policy)
        rule = Rule("dim", Trigger("demo-tv", "powered", True), (), "set light brightness 20")
        scheduler = self.scheduler([("denied", self.now, "set light brightness 60")], [rule])
        _, outcomes = scheduler.run_turn("turn on tv")
        self.assertEqual(outcomes[0].status, "failed")
        self.assertEqual(scheduler.engine.outcomes[0].status, "applied")
        self.assertEqual(self.light().status()["brightness"], 20)

    def test_power_on_rechecks_brightness_and_a_safety_rejection_does_not_reserve_power(self):
        policy = DeviceSafetyPolicy((DeviceLimits("demo-light", max_brightness=50),))
        self.session = PersistentSession(self.state, safety_policy=policy)
        scheduler = self.scheduler([
            ("too-bright", self.now, "set light brightness 60"),
            ("reduce", self.now, "set light brightness 30"),
            ("activate", self.now, "turn on light"),
        ])
        result, outcomes = scheduler.run_turn("turn on demo-light")
        self.assertFalse(result.ok)
        self.assertIn("Existing brightness", result.message)
        self.assertEqual([outcome.status for outcome in outcomes], ["failed", "applied", "applied"])
        self.assertTrue(self.light().status()["powered"])

    def test_power_on_safety_rejection_is_reported_even_if_power_is_reserved(self):
        policy = DeviceSafetyPolicy((DeviceLimits("demo-light", max_brightness=50),))
        self.session = PersistentSession(self.state, safety_policy=policy)
        scheduler = self.scheduler([("unsafe", self.now, "turn on light")])
        result, outcomes = scheduler.run_turn("turn off light")
        self.assertTrue(result.ok)
        self.assertEqual(outcomes[0].status, "failed")
        self.assertFalse(self.light().status()["powered"])

    def test_failed_setter_does_not_reserve_the_property(self):
        scheduler = self.scheduler([
            ("fails", self.now, "set light brightness 30"),
            ("succeeds", self.now, "set light brightness 60"),
        ])
        with patch.object(self.light(), "set_brightness", wraps=self.light().set_brightness,
                          side_effect=[ValueError("simulated rejection"), DEFAULT]):
            outcomes = scheduler.tick()
        self.assertEqual([outcome.status for outcome in outcomes], ["execution_failed", "applied"])
        self.assertEqual(self.light().status()["brightness"], 60)

    def test_manual_exit_leaves_due_occurrences_unclaimed(self):
        scheduler = self.scheduler([("due", self.now, "turn on tv")])
        result, outcomes = scheduler.run_turn("exit")
        self.assertTrue(result.ok and result.should_exit)
        self.assertEqual(outcomes, [])
        self.assertEqual(self.store.history(), [])
        self.assertEqual(scheduler.next_due["due"], self.now)
        self.assertFalse(self.session.manager.get("demo-tv").status()["powered"])

    def test_ambiguous_commit_stops_turn_without_claiming_other_mutations(self):
        scheduler = self.scheduler([("would-conflict", self.now, "set light brightness 60")])
        record = self.state.record

        def commit_then_raise(*args, **kwargs):
            record(*args, **kwargs)
            raise sqlite3.OperationalError("simulated loss of commit acknowledgement")

        with patch.object(self.state, "record", side_effect=commit_then_raise) as write:
            result, outcomes = scheduler.run_turn("set light brightness 30")
            write.assert_called_once()
        self.assertIs(result.outcome, CommandOutcome.UNKNOWN)
        self.assertTrue(result.should_exit and scheduler.stopped)
        self.assertEqual(outcomes, [])
        self.assertEqual(self.store.history(), [])
        restored = PersistentSession(self.state)
        self.assertEqual(restored.manager.get("demo-light").status()["brightness"], 30)

    def test_rolled_back_scheduled_root_aborts_previously_deferred_rules(self):
        rule = Rule("dim", Trigger("demo-tv", "powered", True), (), "set light brightness 20")
        scheduler = self.scheduler([
            ("first", self.now, "turn on tv"),
            ("fails", self.now, "set tv volume 45"),
            ("unclaimed", self.now, "turn on light"),
        ], [rule])
        with closing(self.state.connect()) as db, db:
            db.execute("CREATE TRIGGER reject_volume BEFORE INSERT ON command_history "
                       "WHEN NEW.action='volume' BEGIN SELECT RAISE(ABORT, 'test'); END")
        outcomes = scheduler.tick()
        self.assertEqual([outcome.status for outcome in outcomes], ["partial_failure", "uncertain"])
        self.assertEqual(outcomes[0].automation_outcomes[0].status, "aborted")
        self.assertTrue(scheduler.stopped)
        self.assertIn("unclaimed", scheduler.next_due)
        self.assertEqual(scheduler.tick(), [])
        restored = PersistentSession(self.state)
        self.assertTrue(restored.manager.get("demo-tv").status()["powered"])
        self.assertEqual(restored.manager.get("demo-light").status()["brightness"], 100)

    def test_turn_and_root_limits_bound_deferred_rule_admission(self):
        tv_on = Trigger("demo-tv", "powered", True)
        rules = [Rule("a", tv_on, (), "set light brightness 20"),
                 Rule("b", tv_on, (), "set tv volume 35"),
                 Rule("c", tv_on, (), "mute tv"),
                 Rule("d", Trigger("demo-light", "powered", True), (), "mute tv")]
        scheduler = self.scheduler([("light-on", self.now, "turn on light")], rules,
                                   limit=2, turn_limit=2)
        _, outcomes = scheduler.run_turn("turn on tv")
        self.assertEqual([outcome.rule_id for outcome in scheduler.engine.outcomes], ["a", "b"])
        self.assertEqual(scheduler.engine.queue.suppressed, 1)
        self.assertEqual(outcomes[0].suppressed_rules, 1)
        self.assertEqual(outcomes[0].automation_outcomes, ())
        scheduler.engine.execute_text("turn off light")
        scheduler.engine.execute_text("turn on light")
        self.assertEqual(scheduler.engine.outcomes[0].status, "applied")
