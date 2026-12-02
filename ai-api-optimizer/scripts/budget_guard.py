#!/usr/bin/env python3
"""Reserve USD cost before dispatch using a persistent SQLite ledger.

No network calls are made. Every billable adapter must explicitly call reserve
before dispatch, and settle only when the actual charge is authoritative.
Uncertain charges retain their full reservation.
"""

from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import json
from pathlib import Path
import sqlite3
import sys


NANOS_PER_USD = 1_000_000_000
MAX_NANOS = (1 << 63) - 1
SCHEMA_VERSION = 1


class BudgetError(Exception):
    """Invalid input or ledger state; do not dispatch the request."""


class BudgetDenied(BudgetError):
    """A reservation was denied; do not dispatch the request."""


def to_nanos(value: str | int | Decimal, *, round_up: bool = True) -> int:
    """Convert exact USD values to integer nanoUSD, rounding positive fractions up.

    Floats and booleans are intentionally rejected. Tuple/integer arithmetic
    avoids dependence on Decimal's ambient precision and rounding settings.
    """
    if isinstance(value, bool) or not isinstance(value, (str, int, Decimal)):
        raise BudgetError("USD amounts must be decimal strings, integers or Decimal values; floats and booleans are not accepted.")
    try:
        amount = Decimal(value)
    except (InvalidOperation, ValueError):
        raise BudgetError("USD amount must be a nonnegative finite decimal.") from None
    if not amount.is_finite() or amount < 0:
        raise BudgetError("USD amount must be a nonnegative finite decimal.")
    if amount == 0:
        return 0
    parts = amount.as_tuple()
    integer_places = len(parts.digits) + parts.exponent + 9
    if integer_places <= 0:
        return 1 if round_up else 0
    if integer_places > 19:
        raise BudgetError("USD amount exceeds the ledger's integer storage limit.")
    integer_digits = parts.digits[:integer_places]
    nanos = 0
    for digit in integer_digits:
        nanos = nanos * 10 + digit
    if integer_places > len(parts.digits):
        nanos *= 10 ** (integer_places - len(parts.digits))
    elif round_up and any(parts.digits[integer_places:]):
        nanos += 1
    if nanos > MAX_NANOS:
        raise BudgetError("USD amount exceeds the ledger's integer storage limit.")
    return nanos


def usd(nanos: int) -> str:
    sign = "-" if nanos < 0 else ""
    whole, fraction = divmod(abs(nanos), NANOS_PER_USD)
    return sign + (f"{whole}.{fraction:09d}".rstrip("0").rstrip(".") if fraction else str(whole))


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def request_id(value: str) -> str:
    if not isinstance(value, str) or not value or len(value) > 200 or value != value.strip() or not value.isprintable():
        raise BudgetError("Request ID must be 1–200 printable characters without leading or trailing whitespace.")
    return value


@contextmanager
def transaction(path: Path, *, initialize: bool = False, write: bool = True):
    connection = None
    try:
        if initialize:
            path.parent.mkdir(parents=True, exist_ok=True)
            connection = sqlite3.connect(str(path), timeout=30, isolation_level=None)
        else:
            # mode=rw refuses to create a missing ledger.
            connection = sqlite3.connect(path.resolve().as_uri() + "?mode=rw", uri=True, timeout=30, isolation_level=None)
        connection.row_factory = sqlite3.Row
        connection.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        yield connection
        connection.commit()
    except sqlite3.Error as exc:
        if connection is not None:
            connection.rollback()
        raise BudgetError("Cannot use the budget ledger; check that it is initialized, writable, valid and not locked by a long transaction. No dispatch is authorized.") from exc
    except BaseException:
        if connection is not None:
            connection.rollback()
        raise
    finally:
        if connection is not None:
            connection.close()


class BudgetLedger:
    """An existing per-run ledger. Operations use cross-process transactions."""

    def __init__(self, path: str | Path):
        self.path = Path(path).expanduser().resolve()

    @classmethod
    def initialize(cls, path: str | Path, cap_usd: str | int | Decimal) -> "BudgetLedger":
        ledger = cls(path)
        # Never increase authorized spend through rounding. Reservations/charges
        # round up; the available cap rounds down to the ledger's unit.
        cap = to_nanos(cap_usd, round_up=False)
        with transaction(ledger.path, initialize=True) as db:
            names = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
            if names:
                if names != {"budget_meta", "budget_requests"}:
                    raise BudgetError("Existing database is not a compatible budget ledger; use a different run path.")
                meta = ledger._meta(db)
                if meta["cap_nanos"] != cap:
                    raise BudgetError("Ledger cap is fixed after initialization and cannot be changed.")
            else:
                db.execute("CREATE TABLE budget_meta (singleton INTEGER PRIMARY KEY CHECK(singleton=1), version INTEGER NOT NULL, cap_nanos INTEGER NOT NULL CHECK(cap_nanos>=0), created_at TEXT NOT NULL)")
                db.execute("CREATE TABLE budget_requests (id TEXT PRIMARY KEY NOT NULL, bound_nanos INTEGER NOT NULL CHECK(bound_nanos>=0), actual_nanos INTEGER CHECK(actual_nanos>=0), created_at TEXT NOT NULL, settled_at TEXT)")
                db.execute("INSERT INTO budget_meta VALUES (1, ?, ?, ?)", (SCHEMA_VERSION, cap, now()))
        return ledger

    @staticmethod
    def _meta(db: sqlite3.Connection) -> sqlite3.Row:
        meta = db.execute("SELECT version, cap_nanos, created_at FROM budget_meta WHERE singleton=1").fetchone()
        if meta is None or meta["version"] != SCHEMA_VERSION:
            raise BudgetError("Budget ledger is not initialized with a supported schema version.")
        return meta

    def _status(self, db: sqlite3.Connection) -> dict:
        meta = self._meta(db)
        rows = list(db.execute("SELECT id, bound_nanos, actual_nanos, created_at, settled_at FROM budget_requests ORDER BY created_at, id"))
        # Sum in Python: persisted overruns can exceed SQLite's SUM integer range.
        reserved = sum(row["bound_nanos"] for row in rows if row["actual_nanos"] is None)
        settled = sum(row["actual_nanos"] for row in rows if row["actual_nanos"] is not None)
        overrun = any(row["actual_nanos"] is not None and row["actual_nanos"] > row["bound_nanos"] for row in rows)
        committed = reserved + settled
        return {
            "currency": "USD", "accounting_unit": "nanoUSD",
            "rounding": "bounds_and_charges_ceiling_cap_floor",
            "cap_usd": usd(meta["cap_nanos"]),
            "reserved_usd": usd(reserved), "settled_usd": usd(settled),
            "committed_usd": usd(committed), "remaining_usd": usd(meta["cap_nanos"] - committed),
            "overrun": overrun,
            "dispatch_blocked": overrun or committed > meta["cap_nanos"],
            "request_count": len(rows),
            "outstanding_count": sum(row["actual_nanos"] is None for row in rows),
            "requests": [
                {
                    "id": row["id"], "bound_usd": usd(row["bound_nanos"]),
                    "actual_usd": usd(row["actual_nanos"]) if row["actual_nanos"] is not None else None,
                    "state": "reserved" if row["actual_nanos"] is None else "settled",
                    "created_at": row["created_at"], "settled_at": row["settled_at"],
                }
                for row in rows
            ],
        }

    def status(self) -> dict:
        with transaction(self.path, write=False) as db:
            return self._status(db)

    def reserve(self, id: str, bound_usd: str | int | Decimal) -> dict:
        id = request_id(id)
        bound = to_nanos(bound_usd)
        with transaction(self.path) as db:
            status = self._status(db)
            if db.execute("SELECT 1 FROM budget_requests WHERE id=?", (id,)).fetchone():
                raise BudgetError("Request ID already exists; use a new unique ID for every dispatch, including retries.")
            if status["dispatch_blocked"]:
                raise BudgetDenied("Ledger has a recorded overrun; further dispatch is blocked. Inspect the ledger and reconcile the experiment.")
            remaining = to_nanos(status["remaining_usd"])
            if bound > remaining:
                raise BudgetDenied(f"Reservation needs ${usd(bound)} but only ${usd(remaining)} remains. Request was not reserved; do not dispatch.")
            db.execute("INSERT INTO budget_requests (id, bound_nanos, created_at) VALUES (?, ?, ?)", (id, bound, now()))
            result = self._status(db)
            result["reserved_id"] = id
        return result

    def settle(self, id: str, actual_usd: str | int | Decimal) -> dict:
        id = request_id(id)
        actual = to_nanos(actual_usd)
        with transaction(self.path) as db:
            self._meta(db)
            row = db.execute("SELECT bound_nanos, actual_nanos FROM budget_requests WHERE id=?", (id,)).fetchone()
            if row is None:
                raise BudgetError("No reservation exists for this request ID.")
            if row["actual_nanos"] is not None:
                raise BudgetError("Request ID was already settled; inspect status instead of overwriting its charge.")
            # Always persist an authoritative charge, even if it exceeds the bound.
            # Report the overrun after commit instead of raising and rolling it back.
            db.execute("UPDATE budget_requests SET actual_nanos=?, settled_at=? WHERE id=?", (actual, now(), id))
            result = self._status(db)
            result["settled_id"] = id
            result["settlement_overrun"] = actual > row["bound_nanos"]
        return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subcommands = parser.add_subparsers(dest="command", required=True)
    init = subcommands.add_parser("init", help="Create a ledger with a fixed USD cap, or verify its existing cap.")
    init.add_argument("path", type=Path)
    init.add_argument("--cap-usd", required=True)
    reserve = subcommands.add_parser("reserve", help="Atomically reserve a full maximum charge before dispatch.")
    reserve.add_argument("path", type=Path)
    reserve.add_argument("--id", required=True)
    reserve.add_argument("--bound-usd", required=True)
    settle = subcommands.add_parser("settle", help="Record the authoritative actual charge; unknown charges stay reserved.")
    settle.add_argument("path", type=Path)
    settle.add_argument("--id", required=True)
    settle.add_argument("--actual-usd", required=True)
    status = subcommands.add_parser("status", help="Read ledger status and all outstanding/settled charges.")
    status.add_argument("path", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "init":
            result = BudgetLedger.initialize(args.path, args.cap_usd).status()
        elif args.command == "reserve":
            result = BudgetLedger(args.path).reserve(args.id, args.bound_usd)
        elif args.command == "settle":
            result = BudgetLedger(args.path).settle(args.id, args.actual_usd)
        else:
            result = BudgetLedger(args.path).status()
        print(json.dumps(result, indent=2, allow_nan=False))
        return 4 if result.get("settlement_overrun") else 0
    except BudgetDenied as exc:
        print(f"Budget denied: {exc}", file=sys.stderr)
        return 3
    except (BudgetError, OSError) as exc:
        print(f"Budget error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
