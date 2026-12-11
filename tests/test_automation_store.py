import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timezone, timedelta
from pathlib import Path
from src.core.state_store import StateStore
from src.core.automation_store import AutomationStore
from src.core.automation_engine import AutomationEngine, movie_mode_rule
from src.core.automation_rule import Rule, Condition
from src.core.persistent_session import PersistentSession
from src.core.scheduler import Schedule, Scheduler


class AutomationStoreTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "test.sqlite3"
        self.state = StateStore(self.path)
        self.store = AutomationStore(self.state)
        self.now = datetime(2026, 1, 1, tzinfo=timezone.utc)

    def scheduler(self):
        session = PersistentSession(StateStore(self.path))
        engine = AutomationEngine(session, self.store.rules())
        self.addCleanup(engine.close)
        return Scheduler(engine, [s for s, _ in self.store.schedules()],
                         lambda: self.now, store=self.store)

    def test_migration_preserves_state(self):
        PersistentSession(self.state).execute_text("set tv volume 7")
        with closing(self.state.connect()) as db, db:
            for table in ("automation_rules", "schedules", "schedule_occurrences"):
                db.execute("DROP TABLE " + table)
            db.execute("DROP TABLE manual_overrides")
            db.execute("DROP TABLE operation_intents")
            db.execute("DROP TABLE audit_events")
            db.execute("DROP TABLE audit_identity")
            db.execute("PRAGMA user_version=1")
        migrated = StateStore(self.path)
        self.assertEqual(PersistentSession(migrated).manager.get("demo-tv").status()["volume"], 7)
        self.assertEqual(len(migrated.history()), 1)
        with closing(migrated.connect()) as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 5)

    def test_rule_roundtrip_disabled(self):
        rule = movie_mode_rule()
        disabled = Rule(rule.rule_id, rule.trigger, rule.conditions, rule.action, False)
        self.store.add_rule(disabled)
        self.assertEqual(self.store.rules(), [disabled])

    def test_schedule_roundtrip(self):
        schedule = Schedule("a", self.now, "turn on tv", timedelta(seconds=3, microseconds=5),
                            (Condition("demo-light", "powered", True),))
        self.store.add_schedule(schedule)
        self.assertEqual(self.store.schedules(), [(schedule, self.now)])

    def test_one_shot_not_replayed(self):
        self.store.add_schedule(Schedule("a", self.now, "turn on light"))
        self.assertEqual(self.scheduler().tick()[0].status, "applied")
        self.assertEqual(self.scheduler().tick(), [])
        self.assertEqual(self.store.history()[0][2], "applied")

    def test_recurrence_restart(self):
        self.store.add_schedule(Schedule("a", self.now, "turn on light", timedelta(seconds=10)))
        self.scheduler().tick()
        self.now += timedelta(seconds=35)
        self.assertEqual(len(self.scheduler().tick()), 1)
        self.assertEqual(self.scheduler().tick(), [])
        self.assertEqual(len(self.store.history()), 2)
        self.assertEqual(self.store.schedules()[0][1], self.now + timedelta(seconds=5))

    def test_interrupted_claim_not_replayed(self):
        self.store.add_schedule(Schedule("a", self.now, "turn on light"))
        self.store.claim("a", self.now, None)
        scheduler = self.scheduler()
        self.assertEqual(scheduler.tick(), [])
        self.assertFalse(scheduler.engine.session.manager.get("demo-light").status()["powered"])
        self.assertEqual(self.store.history()[0][2], "claimed")

    def test_stale_cursor_stops(self):
        self.store.add_schedule(Schedule("a", self.now, "turn on light"))
        first, stale = self.scheduler(), self.scheduler()
        first.tick()
        self.assertEqual(stale.tick()[0].status, "storage_failed")
        self.assertTrue(stale.stopped)
        self.assertEqual(len(self.store.history()), 1)

    def test_claim_rollback(self):
        self.store.add_schedule(Schedule("a", self.now, "turn on light"))
        with closing(self.state.connect()) as db, db:
            db.execute("CREATE TRIGGER reject_claim BEFORE INSERT ON schedule_occurrences "
                       "BEGIN SELECT RAISE(ABORT, 'test'); END")
        scheduler = self.scheduler()
        self.assertEqual(scheduler.tick()[0].status, "storage_failed")
        self.assertFalse(scheduler.engine.session.manager.get("demo-light").status()["powered"])
        self.assertEqual(self.store.schedules()[0][1], self.now)

    def test_corrupt_rule_rejected(self):
        self.store.add_rule(movie_mode_rule())
        with closing(self.state.connect()) as db, db:
            db.execute("UPDATE automation_rules SET definition='{}'")
        with self.assertRaises(KeyError):
            self.scheduler()

    def test_seed_atomic(self):
        schedule = Schedule("a", self.now, "turn on light")
        self.store.add_schedule(schedule)
        with self.assertRaises(sqlite3.IntegrityError):
            self.store.seed_demo(movie_mode_rule(), schedule)
        self.assertEqual(self.store.rules(), [])

    def test_saved_rule_integration(self):
        self.store.add_rule(movie_mode_rule())
        self.store.add_schedule(Schedule("a", self.now, "turn on tv"))
        scheduler = self.scheduler()
        scheduler.engine.execute_text("turn on light")
        scheduler.tick()
        self.assertEqual(PersistentSession(self.state).manager.get("demo-light").status()["brightness"], 20)

    def test_condition_skip_durable(self):
        self.store.add_schedule(Schedule("a", self.now, "turn on tv",
            conditions=(Condition("demo-light", "powered", True),)))
        self.assertEqual(self.scheduler().tick()[0].status, "condition_skipped")
        self.assertEqual(self.scheduler().tick(), [])
        self.assertEqual(self.store.history()[0][2], "condition_skipped")
