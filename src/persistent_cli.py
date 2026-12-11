"""Persistent virtual-device terminal. Run python -m src.persistent_cli."""
import argparse
import sqlite3
from pathlib import Path
from src.core.automation_engine import AutomationEngine, movie_mode_rule
from src.core.state_store import StateStore
from src.core.persistent_session import PersistentSession


def run_cli(session, read=input, write=print, automation=None):
    write("JARVIS persistent session ready. Type help for commands.")
    if session.blocked_devices:
        write("JARVIS: Pending virtual operations block " + ", ".join(session.blocked_devices)
              + ". Use recover virtual <device> after checking status.")
    while True:
        try:
            text = read("You: ")
        except (EOFError, KeyboardInterrupt):
            write("JARVIS: Shutting down.")
            return 0
        result = (automation.execute_text(text) if automation is not None
                  else session.execute_text(text))
        write(("JARVIS: " if result.ok else "JARVIS: Error: ") + result.message)
        if automation is not None:
            for outcome in automation.outcomes:
                write(f"AUTOMATION: {outcome.rule_id}: {outcome.status}")
            if automation.queue.suppressed:
                write("JARVIS: Warning: automation loop or limit suppressed actions.")
        if (automation.event_failures if automation is not None else session.last_event_failures):
            write("JARVIS: Warning: event handler failed.")
        if result.should_exit:
            return 0 if result.ok else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=Path("data/jarvis.sqlite3"))
    parser.add_argument("--trace-events", action="store_true")
    parser.add_argument("--movie-mode", action="store_true")
    args = parser.parse_args()
    try:
        session = PersistentSession(StateStore(args.db))
    except (sqlite3.Error, OSError, ValueError, KeyError, TypeError):
        print("JARVIS: Cannot open or restore database. Existing data was not reset.")
        return 1
    if args.trace_events:
        for topic in ("device.changed", "command.completed", "storage.failed"):
            session.event_bus.subscribe(topic, lambda event: print(f"EVENT: {event}"))
    automation = AutomationEngine(session, [movie_mode_rule()]) if args.movie_mode else None
    try:
        return run_cli(session, automation=automation)
    finally:
        if automation is not None:
            automation.close()


if __name__ == "__main__":
    raise SystemExit(main())
