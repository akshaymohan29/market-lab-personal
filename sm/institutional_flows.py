"""Daily cash-market activity from Upstox's API or its public cash report."""

import os
import sqlite3
from contextlib import closing
from datetime import date, datetime, time
from decimal import Decimal, InvalidOperation
from html.parser import HTMLParser
from math import ceil
from urllib.parse import urlencode

from . import data_control as DC
from . import market as M
from . import upstox_live as UP

CACHE = DC.DATA / "institutional-flows.sqlite3"
GROUPS = ("FII", "DII")
SEGMENT = "NSE_EQ|CASH"
PUBLIC_REPORT = "https://upstox.com/fii-dii-data/"
PUBLIC_RETRY_SECONDS = 300
PUBLIC_CASH_HEADINGS = (
    "date", "fii gross purchase (cr.)", "fii gross sales (cr.)", "fii net purchase/sales (cr.)",
    "dii net purchase (cr.)", "dii gross sales (cr.)", "dii net purchase/sales (cr.)",
)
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


class _PublicCashTable(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows = []
        self.in_table = False
        self.cash_table = False
        self.row = None
        self.cell = None

    def handle_starttag(self, tag, _attrs):
        if tag == "table":
            self.in_table = True
            self.cash_table = False
        if self.in_table and tag == "tr":
            self.row = []
        if self.row is not None and tag in ("th", "td"):
            self.cell = []

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)

    def handle_endtag(self, tag):
        if tag in ("th", "td") and self.cell is not None:
            self.row.append(" ".join("".join(self.cell).split()))
            self.cell = None
        elif tag == "tr" and self.row is not None:
            if self.cash_table:
                self.rows.append(self.row)
            else:
                headings = tuple(cell.casefold().replace("dii gross purchase", "dii net purchase")
                                 for cell in self.row)
                self.cash_table = headings == PUBLIC_CASH_HEADINGS
            self.row = None
        elif tag == "table":
            self.in_table = self.cash_table = False


def _public_records(body):
    parser = _PublicCashTable()
    parser.feed(body.decode("utf-8"))
    records = []
    for cells in parser.rows:
        try:
            session = datetime.strptime(cells[0], "%d-%m-%Y").date()
            amounts = [Decimal(cell.replace("₹", "").replace(",", "").replace("−", "-")) for cell in cells[1:]]
            fii_buy, fii_sell, fii_net, dii_buy, dii_sell, dii_net = amounts
            if any(not amount.is_finite() or abs(amount) >= 10**15 for amount in amounts):
                continue
            if min(fii_buy, fii_sell, dii_buy, dii_sell) < 0:
                continue
            if fii_buy - fii_sell != fii_net or dii_buy - dii_sell != dii_net:
                continue
            records.extend((group, session.isoformat(), int(round(buy * CRORE_SCALE)), int(round(sell * CRORE_SCALE)))
                           for group, buy, sell in (("FII", fii_buy, fii_sell), ("DII", dii_buy, dii_sell)))
        except (IndexError, ValueError, InvalidOperation):
            continue
    if not records:
        raise ValueError("No valid public cash reports.")
    return records


def _refresh_public(db, eligible, now):
    stamp = now.timestamp()
    with db:
        claimed = db.execute("""
            INSERT INTO public_refresh VALUES (?, ?, NULL)
            ON CONFLICT(session) DO UPDATE SET requested_at=excluded.requested_at, error=NULL
            WHERE public_refresh.requested_at <= ?
        """, (eligible, stamp, stamp - PUBLIC_RETRY_SECONDS)).rowcount
    if not claimed:
        return db.execute("SELECT error FROM public_refresh WHERE session=?", (eligible,)).fetchone()[0]
    try:
        records = _public_records(M.get(PUBLIC_REPORT, timeout=12))
    except (OSError, ValueError):
        error = "Upstox's public cash report is temporarily unavailable."
        with db:
            db.execute("UPDATE public_refresh SET error=? WHERE session=? AND requested_at=?",
                       (error, eligible, stamp))
        return error
    with db:
        db.executemany("INSERT OR IGNORE INTO flows VALUES (?, ?, ?, ?)",
                       (record for record in records if HISTORY_START.isoformat() <= record[1] <= eligible))
    return None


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


def _report_dates(now):
    expected = _expected_session(now)
    eligible = expected
    if now.time() < PUBLISH_AFTER and expected == now.date().isoformat():
        eligible = _expected_session(now.replace(hour=0, minute=0))
    return expected, eligible


def cached_report():
    """Read the saved cash report without refreshing or using a provider token."""
    expected, eligible = _report_dates(datetime.now(DC.IST))
    rows = dict.fromkeys(GROUPS)
    if CACHE.exists():
        with closing(sqlite3.connect(CACHE.resolve().as_uri() + "?mode=ro", uri=True, timeout=2)) as db:
            rows = {group: _latest(db, group, eligible) for group in GROUPS}
    return {"expected": expected, "eligible": eligible, "unit": "INR crore", "rows": rows}


def report(at=None):
    if at is not None:
        at = at.astimezone(DC.IST) if at.tzinfo else at.replace(tzinfo=DC.IST)

    def clock():
        return at if at is not None else datetime.now(DC.IST)

    now = clock()
    expected, eligible = _report_dates(now)
    token = os.environ.get(UP.TOKEN_NAME, "").strip()
    result = {
        "configured": bool(token), "expected": expected, "eligible": eligible,
        "source": "api" if token else "public",
        "refresh_after": PUBLISH_AFTER.strftime("%H:%M"), "paused": False,
        "rows": dict.fromkeys(GROUPS), "attempted": [], "failed": [],
    }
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
            CREATE TABLE IF NOT EXISTS public_refresh (
                session TEXT PRIMARY KEY, requested_at REAL, error TEXT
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
        elif not token and date.fromisoformat(eligible) >= HISTORY_START and any(
                row is None or row["session"] < eligible for row in rows.values()):
            error = _refresh_public(db, eligible, now)
            if error:
                result["error"] = error
            rows = {group: _latest(db, group, eligible) for group in GROUPS}
        failed = {row[0] for row in db.execute("SELECT category FROM failures WHERE day=?", today)}
        if token and failed:
            result["failed"] = [group for group in GROUPS if group in failed]
            names = " / ".join(result["failed"])
            result["error"] = f"{names} refresh failed. Check Upstox access and connection."
        result["rows"] = rows
        result["attempted"] = sorted(attempted)
    return result
