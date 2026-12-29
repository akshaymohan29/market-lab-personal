"""Market-wide dip in an uptrend. Daily close screen, independent of the paper accounts."""

import numpy as np
import pandas as pd

from . import swing

NAME = "Market-wide dip in an uptrend"
MIN_STOCKS = 200
MAX_BREADTH = 0.10
SLOTS = 10
TARGET_ATR = 1.0
STOP_ATR = 2.0
SESSIONS = 10
EXIT = "breadth_atr"
EXIT_LABEL = "1 ATR target or 10 sessions"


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
    for i in np.flatnonzero((breadth < MAX_BREADTH) & dip(f)):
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
        if exit_mode == EXIT:
            target = entry + TARGET_ATR * unit
            mode = "time10"
        else:
            multiple = swing.EXIT_TARGET_R.get(exit_mode)
            target = entry + multiple * risk if multiple is not None else None
            mode = exit_mode
        if latest:
            yield i, stop, entry, risk, i, entry, "signal", target
            break
        busy, price, reason = swing.follow(f, entry_index, stop, mode, details=True, target=target)
        yield i, stop, entry, risk, busy, price, reason, target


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
