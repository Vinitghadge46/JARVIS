"""Persistent virtual-device terminal. Run python -m src.persistent_cli."""
import argparse
import sqlite3
from pathlib import Path
from src.core.state_store import StateStore
from src.core.persistent_session import PersistentSession


def run_cli(session, read=input, write=print):
    write("JARVIS persistent session ready. Type help for commands.")
    while True:
        try:
            text = read("You: ")
        except (EOFError, KeyboardInterrupt):
            write("JARVIS: Shutting down.")
            return 0
        result = session.execute_text(text)
        write(("JARVIS: " if result.ok else "JARVIS: Error: ") + result.message)
        if result.should_exit:
            return 0 if result.ok else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=Path("data/jarvis.sqlite3"))
    args = parser.parse_args()
    try:
        session = PersistentSession(StateStore(args.db))
    except (sqlite3.Error, OSError, ValueError, KeyError, TypeError):
        print("JARVIS: Cannot open or restore database. Existing data was not reset.")
        return 1
    return run_cli(session)


if __name__ == "__main__":
    raise SystemExit(main())
