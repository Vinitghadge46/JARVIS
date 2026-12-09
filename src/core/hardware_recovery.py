"""Local safety marker; no credentials, commands or device observations stored."""
from contextlib import contextmanager
from pathlib import Path
import os
import sqlite3

DEFAULT_RECOVERY_PATH = Path(__file__).resolve().parents[2] / "data" / "sony-safety.sqlite3"


class RecoveryError(RuntimeError):
    pass


class HardwareRecoveryStore:
    def __init__(self, path=DEFAULT_RECOVERY_PATH):
        self.path = Path(path).resolve()

    @contextmanager
    def guard(self):
        """Serialize mutation and recovery across cooperating local processes."""
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            lock = open(str(self.path) + ".lock", "a+b")
        except OSError:
            raise RecoveryError("Hardware safety storage unavailable") from None
        with lock:
            try:
                if os.name == "nt":
                    import msvcrt
                    lock.seek(0)
                    msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                raise RecoveryError("Hardware safety storage busy or unavailable") from None
            # Closing the handle releases the OS lock even after an exception.
            yield

    def _access(self, blocked=None):
        try:
            connection = sqlite3.connect(self.path, timeout=1)
            try:
                connection.execute("PRAGMA synchronous=FULL")
                with connection:
                    connection.execute("CREATE TABLE IF NOT EXISTS safety (id INTEGER PRIMARY KEY CHECK(id=1), blocked INTEGER NOT NULL CHECK(blocked IN (0,1)))")
                    connection.execute("INSERT OR IGNORE INTO safety VALUES (1,1)")
                    rows = connection.execute("SELECT id, blocked FROM safety").fetchall()
                    if rows not in ([(1, 0)], [(1, 1)]):
                        raise RecoveryError("Invalid hardware safety record")
                    if blocked is not None:
                        connection.execute("UPDATE safety SET blocked=? WHERE id=1", (int(blocked),))
                    return bool(rows[0][1])
            finally:
                connection.close()
        except (OSError, sqlite3.Error):
            raise RecoveryError("Hardware safety storage unavailable") from None

    def blocked(self):
        try:
            connection = sqlite3.connect(self.path.as_uri() + '?mode=ro', uri=True, timeout=1)
            try:
                rows = connection.execute('SELECT id, blocked FROM safety').fetchall()
                return rows != [(1, 0)]
            finally:
                connection.close()
        except (OSError, sqlite3.Error):
            return True

    def mark_pending(self):
        self._access(True)

    def clear(self):
        self._access(False)
