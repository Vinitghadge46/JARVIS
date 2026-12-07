"""Opt-in scheduled demo; one thread owns all device and database operations."""
import argparse
import queue
import threading
import sqlite3
from datetime import datetime, timezone, timedelta
from pathlib import Path
from src.core.automation_engine import AutomationEngine, movie_mode_rule
from src.core.scheduler import Schedule, Scheduler
from src.core.state_store import StateStore
from src.core.persistent_session import PersistentSession


def run_loop(engine, scheduler, commands, write=print):
    write("JARVIS scheduler ready. Type help or exit.")
    while True:
        for outcome in scheduler.tick():
            write(f"SCHEDULE: {outcome.schedule_id}: {outcome.status}")
        if scheduler.stopped:
            write("JARVIS: Scheduler stopped after command failure.")
            return 1
        try:
            command = commands.get(timeout=0.2)
        except queue.Empty:
            continue
        if command is None:
            return 0
        result = engine.execute_text(command)
        write(("JARVIS: " if result.ok else "JARVIS: Error: ") + result.message)
        for outcome in engine.outcomes:
            write(f"AUTOMATION: {outcome.rule_id}: {outcome.status}")
        if result.should_exit:
            return 0 if result.ok else 1


def read_commands(commands):
    try:
        while True:
            command = input("You: ")
            commands.put(command)
            if command.strip().lower() == "exit":
                return
    except (EOFError, KeyboardInterrupt):
        commands.put(None)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=Path("data/jarvis.sqlite3"))
    parser.add_argument("--demo-after", type=int, required=True)
    parser.add_argument("--movie-mode", action="store_true")
    args = parser.parse_args()
    if not 1 <= args.demo_after <= 86400:
        parser.error("--demo-after must be 1 to 86400 seconds")
    try:
        session = PersistentSession(StateStore(args.db))
    except (sqlite3.Error, OSError, ValueError, KeyError, TypeError):
        print("JARVIS: Cannot open or restore database. Existing data was not reset.")
        return 1
    engine = AutomationEngine(session, [movie_mode_rule()] if args.movie_mode else [])
    scheduler = Scheduler(engine, [Schedule("demo-light-on",
        datetime.now(timezone.utc) + timedelta(seconds=args.demo_after), "turn on light")])
    commands = queue.Queue(maxsize=32)
    threading.Thread(target=read_commands, args=(commands,), daemon=True).start()
    try:
        return run_loop(engine, scheduler, commands)
    except KeyboardInterrupt:
        return 0
    finally:
        engine.close()


if __name__ == "__main__":
    raise SystemExit(main())
