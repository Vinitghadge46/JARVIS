import tempfile
import unittest
from pathlib import Path
from src.core.automation_rule import Rule, Trigger, Condition
from src.core.automation_engine import AutomationEngine, movie_mode_rule
from src.core.persistent_session import PersistentSession
from src.core.state_store import StateStore


class AutomationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.session = PersistentSession(StateStore(Path(temp.name) / "test.sqlite3"))

    def engine(self, rules, limit=16):
        engine = AutomationEngine(self.session, rules, limit)
        self.addCleanup(engine.close)
        return engine

    def test_movie_mode(self):
        engine = self.engine([movie_mode_rule()])
        engine.execute_text("turn on light")
        self.assertTrue(engine.execute_text("turn on tv").ok)
        self.assertEqual(self.session.manager.get("demo-light").status()["brightness"], 20)
        self.assertEqual(engine.outcomes[0].status, "applied")
        restored = PersistentSession(self.session.store)
        self.assertEqual(restored.manager.get("demo-light").status()["brightness"], 20)

    def test_condition_false(self):
        engine = self.engine([movie_mode_rule()])
        engine.execute_text("turn on tv")
        self.assertEqual(engine.outcomes[0].status, "condition_skipped")
        self.assertEqual(self.session.manager.get("demo-light").status()["brightness"], 100)

    def test_disabled(self):
        rule = Rule("disabled", Trigger("demo-tv", "powered", True), (),
                    "turn on light", False)
        engine = self.engine([rule])
        engine.execute_text("turn on tv")
        self.assertEqual(engine.outcomes, [])

    def test_idempotent_and_invalid(self):
        engine = self.engine([movie_mode_rule()])
        engine.execute_text("turn on tv")
        engine.execute_text("turn on tv")
        self.assertEqual(engine.outcomes, [])
        self.assertFalse(engine.execute_text("set tv volume 150").ok)
        self.assertEqual(engine.outcomes, [])

    def test_loop_prevention(self):
        rules = [
            Rule("a", Trigger("demo-tv", "powered", True), (), "turn on light"),
            Rule("b", Trigger("demo-light", "powered", True), (), "turn off tv"),
            Rule("c", Trigger("demo-tv", "powered", False), (), "turn on tv"),
        ]
        engine = self.engine(rules)
        engine.execute_text("turn on tv")
        self.assertEqual([(o.rule_id, o.status) for o in engine.outcomes],
                         [("a", "applied"), ("b", "conflict_suppressed")])
        self.assertTrue(self.session.manager.get("demo-tv").status()["powered"])

    def test_execution_limit(self):
        rules = [
            Rule("a", Trigger("demo-tv", "powered", True), (), "turn on light"),
            Rule("b", Trigger("demo-light", "powered", True), (), "turn off tv"),
        ]
        engine = self.engine(rules, 1)
        engine.execute_text("turn on tv")
        self.assertEqual(len(engine.outcomes), 1)
        self.assertEqual(engine.queue.suppressed, 1)

    def test_failed_action_isolated(self):
        rules = [
            Rule("a", Trigger("demo-tv", "powered", True), (), "turn on fan"),
            Rule("b", Trigger("demo-tv", "powered", True), (), "turn on light"),
        ]
        engine = self.engine(rules)
        self.assertTrue(engine.execute_text("turn on tv").ok)
        self.assertEqual([o.status for o in engine.outcomes], ["failed", "applied"])

    def test_validation(self):
        with self.assertRaises(ValueError):
            Trigger("demo-tv", "powered", 1)
        with self.assertRaises(ValueError):
            Condition("demo-light", "brightness", 101)
        with self.assertRaises(ValueError):
            Rule("bad", Trigger("demo-tv", "powered", True), (), "exit")
        with self.assertRaises(ValueError):
            self.engine([movie_mode_rule(), movie_mode_rule()])

    def test_conditions_rechecked_in_fifo_order(self):
        rules = [
            Rule("a", Trigger("demo-tv", "powered", True), (), "turn off light"),
            movie_mode_rule(),
        ]
        engine = self.engine(rules)
        engine.execute_text("turn on light")
        engine.execute_text("turn on tv")
        self.assertEqual([o.status for o in engine.outcomes],
                         ["applied", "condition_skipped"])

    def test_chain_resets(self):
        engine = self.engine([movie_mode_rule()])
        engine.execute_text("turn on light")
        engine.execute_text("turn on tv")
        engine.execute_text("turn off tv")
        engine.execute_text("set light brightness 75")
        engine.execute_text("turn on tv")
        self.assertEqual(engine.outcomes[0].status, "applied")
        self.assertEqual(self.session.manager.get("demo-light").status()["brightness"], 20)
