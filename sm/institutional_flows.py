"""Daily cash-market activity from Upstox, with a persistent per-report request limit."""

import os
import sqlite3
from contextlib import closing
from datetime import date, datetime, time
from decimal import Decimal, InvalidOperation
from math import ceil
from urllib.parse import urlencode

from . import data_control as DC
from . import upstox_live as UP

CACHE = DC.DATA / "institutional-flows.sqlite3"
GROUPS = ("FII", "DII")
SEGMENT = "NSE_EQ|CASH"
PUBLISH_AFTER = time(18, 30)
HISTORY_START = date(2026, 4, 1)
# NSE/CMTR/76941. The regular holiday list includes this Sunday despite Muhurat trading.
SPECIAL_CLOSES = (datetime(2026, 11, 8, 15, 40, tzinfo=DC.IST),)
# The cash responses already use crore rupees. The cache stores each
# response amount multiplied by 100, including rows saved by older builds.
CRORE_SCALE = 100


def _expected_session(at):
    regular = DC.market_info(at=at)["expected_daily"]
    return max([regular] + [close.date().isoformat() for close in SPECIAL_CLOSES if close <= at])


class _Deferred(Exception):
    """The shared budget declined the request before any HTTP call."""


class _ReportBudget:
    """Keep local reservation failures distinct from errors after sending a request."""

    def __init__(self, store, day, clock):
        self.store = store
        self.day = day
        self.clock = clock
        self.cooldown = store.cooldown

    def reserve(self, *, for_exit=False):
        now = self.clock()
        if now.date() != self.day:
            raise _Deferred
        try:
            self.store.reserve(now=now.timestamp(), for_exit=for_exit)
        except ValueError as exc:
            # The shared adapter otherwise reports both kinds of failure as ValueError.
            raise _Deferred from exc


def _records(rows):
    for row in rows:
        try:
            session = datetime.fromtimestamp(row["time_stamp"] / 1000, DC.IST).date()
            amounts = [Decimal(str(row[key])) for key in ("buy_amount", "sell_amount")]
            if any(not amount.is_finite() or not 0 <= amount < 10**15 for amount in amounts):
                continue
            yield (session, *(int(round(amount * CRORE_SCALE)) for amount in amounts))
        except (KeyError, TypeError, ValueError, OSError, OverflowError, InvalidOperation):
            continue


def _refresh(db, groups, token, at, latest, clock):
    """A committed claim prevents tabs, processes and restarts from retrying a report."""
    budget = UP.store()
    provider, _ = UP.adapter()
    market = provider["UpstoxMarket"](token, _ReportBudget(budget, at.date(), clock))
    day = at.date().isoformat()
    for group in groups:
        now = clock()
        if now.date() != at.date():
            break
        usage = budget.usage(now=now.timestamp())
        policy = usage["policy"]
        if not policy or policy["budget"] > budget.daily_limit:
            policy = budget.ensure_daily_budget(now=now.timestamp())
        if policy["stopped"] or usage["cooldownUntil"] > now.timestamp():
            return True
        with db:
            claim = db.execute(
                "INSERT OR IGNORE INTO attempts (day, category) VALUES (?, ?)", (day, group)
            )
        if not claim.rowcount:
            continue
        query = urlencode({"data_type": SEGMENT, "interval": "1D"})
        try:
            payload = market.get(f"/v2/market/{group.lower()}?{query}")
        except _Deferred:
            with db:
                db.execute("DELETE FROM attempts WHERE day=? AND category=?", (day, group))
            return True
        except ValueError:
            payload = None
        raw = payload.get(SEGMENT) if isinstance(payload, dict) else None
        records = list(_records(raw)) if isinstance(raw, list) else None
        if records is None or (raw and not records):
            # Retain the claim and a safe failure flag across tabs, polls and restarts.
            with db:
                db.execute("INSERT OR IGNORE INTO failures (day, category) VALUES (?, ?)", (day, group))
            continue
        with db:
            db.executemany(
                "INSERT INTO flows (category, session, buy, sell) VALUES (?, ?, ?, ?) "
                "ON CONFLICT(category, session) DO UPDATE SET buy=excluded.buy, sell=excluded.sell",
                ((group, session.isoformat(), buy, sell) for session, buy, sell in records
                 if HISTORY_START <= session <= latest),
            )
    return False


def _latest(db, group, through):
    rows = db.execute(
        "SELECT session, buy, sell FROM flows WHERE category=? AND session<=? ORDER BY session DESC LIMIT 61",
        (group, through),
    ).fetchall()
    if not rows:
        return None
    session, buy, sell = rows[0]
    previous = sorted(abs(b - s) for _, b, s in rows[1:])
    net = buy - sell
    high = bool(net and len(previous) >= 20 and abs(net) >= previous[ceil(.9 * len(previous)) - 1])
    return {
        "session": session, "buy": buy / CRORE_SCALE, "sell": sell / CRORE_SCALE,
        "net": net / CRORE_SCALE, "high": high, "history": len(previous),
    }


def report(at=None):
    if at is not None:
        at = at.astimezone(DC.IST) if at.tzinfo else at.replace(tzinfo=DC.IST)

    def clock():
        return at if at is not None else datetime.now(DC.IST)

    now = clock()
    expected = _expected_session(now)
    eligible = expected
    if now.time() < PUBLISH_AFTER and expected == now.date().isoformat():
        eligible = _expected_session(now.replace(hour=0, minute=0))
    token = os.environ.get(UP.TOKEN_NAME, "").strip()
    result = {
        "configured": bool(token), "expected": expected, "eligible": eligible,
        "refresh_after": PUBLISH_AFTER.strftime("%H:%M"), "paused": False,
        "rows": dict.fromkeys(GROUPS), "attempted": [], "failed": [],
    }
    if not token and not CACHE.is_file():
        return result
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(CACHE, timeout=8)) as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS flows (
                category TEXT, session TEXT, buy INTEGER, sell INTEGER, PRIMARY KEY(category, session)
            );
            CREATE TABLE IF NOT EXISTS attempts (
                day TEXT, category TEXT, PRIMARY KEY(day, category)
            );
            CREATE TABLE IF NOT EXISTS failures (
                day TEXT, category TEXT, PRIMARY KEY(day, category)
            );
        """)
        rows = {group: _latest(db, group, eligible) for group in GROUPS}
        today = (now.date().isoformat(),)
        attempts = "SELECT category FROM attempts WHERE day=?"
        attempted = {row[0] for row in db.execute(attempts, today)}
        missing = [group for group, row in rows.items()
                   if (row is None or row["session"] < eligible) and group not in attempted]
        if token and missing and date.fromisoformat(eligible) >= HISTORY_START:
            try:
                result["paused"] = _refresh(db, missing, token, now, date.fromisoformat(eligible), clock)
            except ValueError:
                result["error"] = "Upstox access or the shared request budget is unavailable."
            rows = {group: _latest(db, group, eligible) for group in GROUPS}
            attempted = {row[0] for row in db.execute(attempts, today)}
        failed = {row[0] for row in db.execute("SELECT category FROM failures WHERE day=?", today)}
        if failed:
            result["failed"] = [group for group in GROUPS if group in failed]
            names = " / ".join(result["failed"])
            result["error"] = f"{names} refresh failed. Check Upstox access and connection."
        result["rows"] = rows
        result["attempted"] = sorted(attempted)
    return result
