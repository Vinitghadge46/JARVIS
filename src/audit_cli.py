"""Inspect bounded, structured audit records from a local JARVIS database."""
import argparse
import json
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

from src.core.audit import MAX_READ_ROWS, ORIGINS, OUTCOMES, inspect_rows


def read_audit(path, **filters):
    """Open an existing database in read-only mode and never migrate it."""
    uri = Path(path).resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True, timeout=2)) as db:
        db.execute("PRAGMA query_only=ON")
        return inspect_rows(db, **filters)


def main(argv=None, *, write=print):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--limit", type=int, default=50, help=f"Recent rows to show (max {MAX_READ_ROWS})")
    parser.add_argument("--hours", type=int, help="Only show records from the past 1 to 720 hours")
    parser.add_argument("--device", help="Canonical audit device ID from a previous query")
    parser.add_argument("--origin", choices=sorted(ORIGINS))
    parser.add_argument("--outcome", choices=sorted(OUTCOMES))
    parser.add_argument("--correlation-id")
    args = parser.parse_args(argv)
    if args.hours is not None and not 1 <= args.hours <= 720:
        parser.error("--hours must be 1 to 720")
    since = datetime.now(timezone.utc) - timedelta(hours=args.hours) if args.hours else None
    try:
        rows = read_audit(args.db, limit=args.limit, device=args.device, origin=args.origin,
                          outcome=args.outcome, correlation_id=args.correlation_id, since=since)
    except (OSError, sqlite3.Error, ValueError, TypeError):
        write("JARVIS: Cannot read audit records or filters are invalid.")
        return 1
    for row in rows:
        write(json.dumps(row, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
