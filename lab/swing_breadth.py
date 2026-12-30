"""Market-wide dip in an uptrend. Daily close screen, independent of the paper accounts."""

import numpy as np
import pandas as pd

from . import swing

NAME = "Market-wide dip in an uptrend"
MIN_STOCKS = 200
MAX_BREADTH = 0.10
SLOTS = 10
STOP_ATR = 2.0
GOAL_PCT = 10
TARGET_PCT = 10.5  # Allow for the modeled round trip. Score the actual net result separately.
SESSIONS = 30
EXIT = "breadth_run30"
PRICE_EXIT = "breadth_price30"
ATR_EXIT = "breadth_atr"
GROWTH_EXIT = "breadth_growth30"
GROWTH_TARGET = 20.5
GROWTH_BREADTH = .8
GROWTH_STRENGTH = 10
GROWTH_SLOTS = 5
GROWTH_RISK = .02
EXIT_LABELS = {
    EXIT: f"+{TARGET_PCT}% price or {SESSIONS} sessions",
    PRICE_EXIT: f"+{GOAL_PCT}% price or {SESSIONS} sessions",
    ATR_EXIT: "1 ATR or 10 sessions (original)",
    GROWTH_EXIT: "Experimental · +20.5% price or 30 sessions",
}


def session_limit(mode):
    if mode in (EXIT, PRICE_EXIT, GROWTH_EXIT):
        return SESSIONS
    return swing.EXIT_SESSION_LIMITS["time10" if mode == ATR_EXIT else mode]


def target_price(entry, unit, mode):
    if mode in (EXIT, PRICE_EXIT, GROWTH_EXIT):
        pct = GROWTH_TARGET if mode == GROWTH_EXIT else TARGET_PCT if mode == EXIT else GOAL_PCT
        # Avoid multiplying by 1.1, which can put a ₹110 touch above the high.
        return entry + entry * pct / 100
    if mode == ATR_EXIT:
        return entry + unit
    multiple = swing.EXIT_TARGET_R.get(mode)
    return entry + multiple * STOP_ATR * unit if multiple is not None else None


def meets_goal(pct):
    """Use unrounded percentages. Works with scalars and series."""
    return pct >= GOAL_PCT - swing.PERCENT_THRESHOLD_ATOL


def trade_goal(net_pct, sessions):
    """A closed trade has to deliver the net gain inside the holding window."""
    return meets_goal(net_pct) & (sessions <= SESSIONS)


def eligible(f):
    """Volatility and data quality filters shared by the matched-exit comparison."""
    vol = f["atr"] / f["c"]
    ready = (np.arange(f["n"]) >= 260) & (vol >= 0.015) & (vol <= 0.06) & np.isfinite(vol)
    bad = np.abs(f["chg"]) > 35 + swing.PERCENT_THRESHOLD_ATOL
    for lag in range(min(6, f["n"])):
        ready[lag:] &= ~bad[: f["n"] - lag]
    return ready


def dip(f):
    """Evaluate daily candles available at the close."""
    return eligible(f) & (f["rsi2"] < 10) & f["mkt_up"] & np.isfinite(f["rs63"])


def leader_pullback(f, min_strength=0):
    """Pullbacks in stocks still above a rising long-term trend, using close data only."""
    return (eligible(f) & f["mkt_up"] & (f["rsi2"] < 20) & (f["rs63"] >= min_strength)
            & (f["c"] > f["sma50"]) & (f["sma50"] > f["sma200"]))


def above_average(close):
    mean = close.rolling(5).mean()
    return close.gt(mean).where(mean.notna() & (np.arange(len(close)) >= 260))


def market_breadth(readings):
    """Fraction above each stock's five-session average, with minimum daily coverage."""
    panel = pd.DataFrame(readings).astype(float)
    return panel.mean(axis=1).where(panel.count(axis=1) >= MIN_STOCKS)


def replay(f, breadth, next_session, exit_mode=EXIT, *, pending=False):
    """Replay one stock's qualifying signals using the market's session calendar."""
    busy = -1
    days = f["date"]
    signal = (breadth < MAX_BREADTH) & dip(f)
    if exit_mode == GROWTH_EXIT:
        signal = (breadth < GROWTH_BREADTH) & leader_pullback(f, GROWTH_STRENGTH)
    for i in np.flatnonzero(signal):
        entry_index = i + 1
        if entry_index <= busy:
            continue
        latest = entry_index == f["n"]
        if latest and not pending:
            continue
        if not latest and days[entry_index] != next_session.get(days[i]):
            continue
        entry = f["c"][i] if latest else f["o"][entry_index]
        unit = f["atr"][i]
        stop = entry - STOP_ATR * unit
        risk = swing.entry_risk(entry, stop)
        if risk is None:
            continue
        target = target_price(entry, unit, exit_mode)
        if latest:
            yield i, stop, entry, risk, i, entry, "signal", target
            break
        busy, price, reason = swing.follow(f, entry_index, stop, exit_mode, details=True, target=target,
                                          session_limit=session_limit(exit_mode))
        yield i, stop, entry, risk, busy, price, reason, target
        if reason == "open":
            break


def observe(symbol, f):
    """Retain only the latest reading for each stock in the current scan."""
    above = bool(f["c"][-1] > f["sma5"][-1])
    if not dip(f)[-1]:
        return above, None
    return above, dict(
        symbol=symbol,
        close=float(f["c"][-1]),
        rsi=float(f["rsi2"][-1]),
        atr=float(f["atr"][-1]),
        rs=float(f["rs63"][-1]),
    )


def screen(session, readings, up, *, full_market):
    count = len(readings)
    above = sum(int(flag) for flag, _ in readings)
    ready = full_market and count >= MIN_STOCKS
    enabled = bool(ready and up and above / count < MAX_BREADTH)
    qualified = [row for _, row in readings if row] if enabled else []
    qualified.sort(key=lambda row: (-row["rs"], row["symbol"]))
    return dict(
        session=session,
        count=count,
        above=above,
        up=bool(up),
        ready=ready,
        enabled=enabled,
        qualifying=len(qualified),
        rows=qualified[:SLOTS],
    )
