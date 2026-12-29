"""Two-slot swing experiment. Decisions use completed closes, never broker orders."""
import json
import threading
from collections import defaultdict
from decimal import Decimal

import numpy as np
import pandas as pd

from sm import data_control as DC, market as M
from . import bars, capital, swing

RSI = "Sector + RSI(2)"
VCP = "Sector + VCP"
BREAKOUT = "Relative strength + volume breakout"
WEEKLY = "Weekly momentum"
RULES = (RSI, VCP, BREAKOUT, WEEKLY)
INITIAL = 100_000
COMPOUND_INITIAL = 300_000
EXTRA = Decimal("52")
ACCOUNT = M.DATA / "swing-opportunities.json"
COMPOUND_ACCOUNT = M.DATA / "swing-compound.json"
LOCK = threading.Lock()
LIMIT = 20


def breakout(sym, f, sector, latest=False):
    """The same breakout predicate and initial stop for research and Radar."""
    for i, stop in swing.entry_candidates(f, "20-day breakout", market_only=True):
        if latest and i != f["n"] - 1:
            continue
        rs = f["rs63"][i]
        if not np.isfinite(rs) or rs <= 0 or not swing.entry_risk(f["c"][i], stop):
            continue
        volume = f["v"][i] / f["vavg"][i] if f["vavg"][i] > 0 else 0
        if np.isfinite(volume) and volume >= 1.5:
            yield dict(sym=sym, date=str(f["date"][i]), sector=sector, rs=float(rs),
                       volume=float(volume), close=float(f["c"][i]), stop=float(stop))


def signals(nifty, frames, sectors, rules=RULES):
    """Return close-time candidates in descending 63-session relative strength."""
    close = pd.DataFrame({s: pd.Series(df.close.to_numpy(), index=df.index.date)
                          for s, df in frames.items()}, index=nifty.index)
    ret = close.pct_change(21, fill_method=None) * 100
    groups = ret.T.groupby(sectors)
    strength = groups.median().where(groups.count() >= 5).T
    benchmark = nifty.c.pct_change(21) * 100
    week = pd.DatetimeIndex(nifty.index).to_period("W-FRI")
    weekly = set(nifty.index[~week.duplicated()])
    result = {rule: defaultdict(list) for rule in rules}
    for sym, df in frames.items():
        if len(df) <= 260:
            continue
        f = swing.features(df, nifty)
        sector = sectors.get(sym)
        for rule in rules:
            if rule == BREAKOUT:
                for row in breakout(sym, f, sector):
                    result[rule][pd.Timestamp(row["date"]).date()].append(row)
                continue
            if rule == WEEKLY:
                candidates = [(i, f["c"][i] - 2 * f["atr"][i])
                              for i in range(260, len(df))
                              if f["date"][i] in weekly and f["uptrend"][i]
                              and np.max(np.abs(f["chg"][i-5:i+1])) <= 35]
            else:
                name = {RSI: "RSI(2) dip", VCP: swing.PORTFOLIO_RULE[0]}[rule]
                candidates = swing.entry_candidates(f, name, market_only=True)
            for i, stop in candidates:
                day = f["date"][i]
                rs = f["rs63"][i]
                if not f["mkt_up"][i] or not np.isfinite(rs) or rs <= 0 or not swing.entry_risk(f["c"][i], stop):
                    continue
                volume = f["v"][i] / f["vavg"][i] if f["vavg"][i] > 0 else 0
                sector_return = strength.at[day, sector] if sector in strength.columns else np.nan
                if rule in (RSI, VCP) and not (sector_return > 0 and sector_return > benchmark.at[day]
                                               and ret.at[day, sym] > sector_return):
                    continue
                result[rule][day].append(dict(sym=sym, date=str(day), sector=sector,
                    sector_pct=float(sector_return) if np.isfinite(sector_return) else None,
                    rs=float(rs), volume=float(volume), close=float(f["c"][i]), stop=float(stop)))
    for days in result.values():
        for rows in days.values():
            rows.sort(key=lambda x: (-x["rs"], x["sym"]))
    return result


def account(mode="withdraw"):
    if mode not in ("withdraw", "compound"):
        raise ValueError("Unknown paper account mode.")
    initial = COMPOUND_INITIAL if mode == "compound" else INITIAL
    book = dict(mode=mode, initial=initial, cash=initial, equity=initial, held={}, pending=[],
                exits=[], as_of=None, withdrawn=0, realized=0, skipped=0)
    if mode == "compound":
        book.update(peak=initial, max_drawdown=0, monthly={})
    return book


def settle(book):
    """Remove only free, realised surplus above starting equity at month end."""
    if book.get("mode") == "compound":
        return 0
    amount = max(0, min(book["cash"], book["equity"] - book.get("initial", INITIAL),
                        book["realized"] - book["withdrawn"]))
    book["withdrawn"] = round(book["withdrawn"] + amount, 2)
    for key in ("cash", "equity"):
        book[key] = round(book[key] - amount, 2)
    return round(amount, 2)


def plan(book, rows, split):
    slots = [i for i in range(2) if i not in {p["slot"] for p in book["held"].values()}]
    picks = [r for r in rows if r["sym"] not in book["held"]]
    remaining = book["cash"]
    base = book["equity"]
    if book.get("mode") != "compound":
        base = min(book.get("initial", INITIAL), base)
    orders = []
    for slot, row in zip(slots, picks):
        budget = min(remaining, base * (split if slot == 0 else 100-split) / 100)
        if budget < row["close"] * (1 + swing.VARIABLE_COST) + float(EXTRA) + swing.FIXED_COST:
            continue
        orders.append(dict(row, slot=slot, budget=round(budget, 2)))
        remaining -= budget
    return orders


def advance(book, day, bars, limit, slip=0):
    """Execute yesterday's queue before today's exits. Bars are (O, H, L, C)."""
    held = book["held"]
    cash = Decimal(str(book["cash"]))
    extra = Decimal(str(slip))
    for row in book["pending"]:
        sym, stop = row["sym"], row["stop"]
        candle = bars.get(sym)
        if candle is None:
            book["skipped"] += 1
            continue
        price = Decimal(str(candle[0])) * (1 + extra)
        risk = swing.entry_risk(float(price), stop)
        budget = min(cash, Decimal(str(row["budget"])))
        qty, debit = capital.position(max(Decimal(0), budget - EXTRA), price)
        if not risk or not qty:
            book["skipped"] += 1
            continue
        cash -= debit + EXTRA
        held[sym] = dict(row, entry=float(price), qty=qty, debit=float(debit + EXTRA),
                         opened=str(day), age=0, target=float(price) + 3 * risk, mark=float(price))
    book["pending"] = []
    value = Decimal(0)
    for sym, p in list(held.items()):
        candle = bars.get(sym)
        px = None
        if candle is not None:
            op, high, low, close = candle
            p["age"] += 1
            stop, target = p["stop"], p["target"]
            if op <= stop:
                px, reason = op, "gap stop"
            elif op >= target:
                px, reason = target, "target"
            elif low <= stop:
                px, reason = stop, "stop"
            elif high >= target:
                px, reason = target, "target"
            elif p["age"] >= limit:
                px, reason = close, "time"
            p["mark"] = float(close)
        if px is None:
            value += capital.money(Decimal(str(p["mark"])) * p["qty"])
            continue
        fill = Decimal(str(px)) * (1 - extra)
        credit = capital.money(fill * p["qty"])
        cash += credit
        pnl = credit - Decimal(str(p["debit"]))
        book["realized"] = round(book["realized"] + float(pnl), 2)
        book["exits"].append(dict(p, closed=str(day), exit=float(fill), reason=reason, pnl=float(pnl)))
        del held[sym]
    book.update(cash=float(cash), equity=float(cash + value), as_of=str(day))
    if book.get("mode") == "compound":
        book["peak"] = max(book["peak"], book["equity"])
        book["max_drawdown"] = max(book["max_drawdown"], 1 - book["equity"] / book["peak"])
        book["monthly"][str(day)[:7]] = book["equity"]


def _daily_value(book):
    # A monthly withdrawal moves cash out of the account without creating a loss.
    return round(book["equity"] + book["withdrawn"], 2)


def _backfill_daily(book, dates):
    """Value older paper trades at cached closes without replaying orders or exits."""
    start, end = book["started"], book["as_of"]
    initial = book.get("initial", INITIAL)
    daily = book["daily"] = {start: initial}
    if start == end:
        return
    if start not in dates or end not in dates:
        # Without the session calendar we cannot attribute the entire change
        # since inception to a single trading day.
        book["daily"] = {end: _daily_value(book)}
        return
    book["reconstructed_through"] = end
    days = [day for day in dates if start < day < end]
    trades = [*book["exits"], *book["held"].values()]
    closes = {}
    for p in trades:
        sym = p["sym"]
        if sym in closes or not any(p["opened"] <= d < p.get("closed", end) for d in days):
            continue
        closes[sym] = {}
        try:
            df = bars.load(sym, "1d")
            if df is not None:
                closes[sym] = {str(t.date()): Decimal(str(c)) for t, c, v in
                               df[["close", "volume"]].itertuples()
                               if v > 0 and np.isfinite(c) and c > 0}
        except (OSError, ValueError, KeyError, EOFError):
            # A missing past price should not pause a current scan.
            continue
    for day in days:
        value = Decimal(str(initial))
        for p in trades:
            if day < p["opened"]:
                continue
            if "closed" in p and day >= p["closed"]:
                value += Decimal(str(p["pnl"]))
                continue
            close = closes[p["sym"]].get(day)
            if close is None:
                daily[day] = None
                break
            value += capital.money(close * p["qty"]) - Decimal(str(p["debit"]))
        else:
            daily[day] = float(value)
    daily[end] = _daily_value(book)


def _catch_up(book, dates):
    """Replay only previously saved orders. Never recreate a missed shortlist."""
    if book["as_of"] not in dates:
        raise ValueError("Paper paused. Refresh missing Nifty history.")
    symbols = set(book["held"]) | {p["sym"] for p in book["pending"]}
    history = {}
    for sym in symbols:
        df = bars.load(sym, "1d")
        if df is None:
            raise ValueError(f"Paper paused. Refresh {sym} daily history.")
        history[sym] = {str(t.date()): (o, h, l, c)
                        for t, o, h, l, c, v in df[["open","high","low","close","volume"]].itertuples()
                        if v > 0 and np.isfinite([o, h, l, c]).all() and 0 < l <= min(o,c) <= max(o,c) <= h}
    for day in dates[dates.index(book["as_of"])+1:]:
        if day[:7] != book["as_of"][:7] and book.get("mode") != "compound":
            settle(book)
            book["pending"] = plan(book, book["pending"], book["split"])
        needed = set(book["held"]) | {r["sym"] for r in book["pending"]}
        for sym in needed:
            if day not in history[sym]:
                raise ValueError(f"Paper paused. Missing {sym} candle for {day}.")
        advance(book, day, {s: history[s][day] for s in needed}, LIMIT)
        book["daily"][day] = _daily_value(book)


def track(scan, split=None, *, mode="withdraw"):
    """Starting is explicit. A repeated scan or button press cannot change a saved decision."""
    if mode not in ("withdraw", "compound"):
        raise ValueError("Unknown paper account mode.")
    path = COMPOUND_ACCOUNT if mode == "compound" else ACCOUNT
    with LOCK:
        book = json.loads(path.read_text()) if path.exists() else None
        if book and book.get("mode", "withdraw") != mode:
            raise ValueError("Paper account mode does not match the saved file.")
        if not book and split is None:
            return None
        market = DC.market_info()
        if not scan or scan["session"] != market["expected_daily"]:
            raise ValueError("Paper paused. Wait for the current daily scan.")
        session = scan["session"]
        if book:
            if book["as_of"] == session and "daily" in book:
                return book
            dates = list(map(str, swing.nifty_table().index))
            if "daily" not in book:
                _backfill_daily(book, dates)
            if book["as_of"] == session:
                return book
            if not dates or dates[-1] != session:
                raise ValueError("Wait for the next completed Radar scan.")
            _catch_up(book, dates)
        else:
            if split not in (50, 70):
                raise ValueError("Choose 50/50 or 70/30.")
            book = dict(account(mode), started=session, as_of=session, split=split)
            book["daily"] = {session: book["initial"]}
            if mode == "compound":
                book["monthly"][session[:7]] = book["equity"]
        if market["status"] == "closed":
            book["pending"] = plan(book, scan["rows"], book["split"])
        # During the next session, never queue a trade for an open already passed.
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(book, allow_nan=False))
        tmp.replace(path)
        return book


def snapshot(session, rows, scanned):
    rows.sort(key=lambda r: (-r["rs"], r["sym"]))
    scan = dict(session=session, rows=rows[:4], scanned=scanned, qualified=len(rows),
                initial=INITIAL, compound=dict(initial=COMPOUND_INITIAL))
    for mode, state in (("withdraw", scan), ("compound", scan["compound"])):
        try:
            state["book"] = track(scan, mode=mode)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            state["error"] = str(exc)
    return scan
