import json
from contextlib import closing
import sqlite3
import tempfile
import unittest
from pathlib import Path
from src.core.state_store import StateStore
from src.core.persistent_session import PersistentSession
from src.persistent_cli import run_cli


class PersistenceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "test.sqlite3"
        self.store = StateStore(self.path)
        self.session = PersistentSession(self.store)

    def test_restart_restores_settings(self):
        for command in ("turn on tv", "set tv volume 7", "mute tv",
                        "turn on light", "set light brightness 65"):
            self.assertTrue(self.session.execute_text(command).ok)
        restarted = PersistentSession(StateStore(self.path))
        tv = restarted.manager.get("demo-tv").status()
        light = restarted.manager.get("demo-light").status()
        self.assertEqual((tv["powered"], tv["volume"], tv["muted"]), (True, 7, True))
        self.assertEqual((light["powered"], light["brightness"]), (True, 65))

    def test_history_and_privacy(self):
        self.session.execute_text("set tv volume 150")
        self.session.execute_text("turn on tv")
        self.session.execute_text("unknown private text")
        self.assertEqual([(a, ok) for _, a, ok in self.store.history()],
                         [("invalid", 0), ("power", 1), ("invalid", 0)])
        self.assertNotIn("private text", str(self.store.history()))

    def test_failed_command_preserves_state(self):
        self.session.execute_text("set tv volume 7")
        self.assertFalse(self.session.execute_text("set tv volume 150").ok)
        restored = PersistentSession(StateStore(self.path))
        self.assertEqual(restored.manager.get("demo-tv").status()["volume"], 7)

    def test_availability_is_transient(self):
        self.session.manager.get("demo-tv").set_online(False)
        self.assertFalse(self.session.execute_text("turn on tv").ok)
        self.assertTrue(PersistentSession(self.store).manager.get("demo-tv").status()["online"])

    def test_transaction_rollback(self):
        self.session.execute_text("set tv volume 7")
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("""CREATE TRIGGER reject_history BEFORE INSERT ON command_history
                          BEGIN SELECT RAISE(ABORT, 'test failure'); END""")
        result = self.session.execute_text("set tv volume 9")
        self.assertFalse(result.ok)
        self.assertTrue(result.should_exit)
        self.assertEqual(PersistentSession(self.store).manager.get("demo-tv").status()["volume"], 7)
        self.assertEqual(len(self.store.history()), 1)

    def test_unsupported_schema(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("PRAGMA user_version = 99")
        with self.assertRaises(sqlite3.DatabaseError):
            StateStore(self.path)

    def test_invalid_snapshot_rejected(self):
        self.session.execute_text("list")
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE devices SET snapshot = ?", (json.dumps({"bad": True}),))
        with self.assertRaisesRegex(ValueError, "identity mismatch"):
            PersistentSession(self.store)

    def test_cli_exit_and_restart(self):
        commands = iter(["set tv volume 11", "exit"])
        output = []
        run_cli(self.session, lambda prompt: next(commands), output.append)
        self.assertEqual(output[-1], "JARVIS: Shutting down.")
        self.assertEqual(PersistentSession(self.store).manager.get("demo-tv").status()["volume"], 11)
