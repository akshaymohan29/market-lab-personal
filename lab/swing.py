"""Swing (multi-day, delivery) backtest on 5 years of daily bars. Signal at a day's close, entry at the next
day's open, stop set before entry, exits checked day by day (a gap through the stop fills at the open),
full delivery costs. Only trades in the trend's direction (longs in an uptrend: delivery cannot short)."""
import multiprocessing as mp

import numpy as np
import pandas as pd

from . import bars as B
from .features import ema, rma, shift, supertrend

# Delivery (CNC) round trip, as a fraction: STT 0.1% on buy and on sell, stamp 0.015% on the buy, NSE txn
# 0.00297% x2, SEBI 0.0001% x2, brokerage up to Rs 20 an order (~0.02% a side on Rs 1 lakh), DP charge
# ~Rs 16 on the sell (~0.016%), GST 18% on brokerage+txn+SEBI, slippage 0.05% a side.
# The model assumes zero brokerage. Keep the flat charge separate for cash replays.
VARIABLE_COST = round(0.002 + 0.00015 + 2 * (0.0000297 + 0.000001) * 1.18 + 0.001, 10)
FIXED_COST = round(15.93 * 1.18, 4)


def cost_frac(notional=100000.0):
    return VARIABLE_COST + FIXED_COST / notional


COST = cost_frac()
SKIP = set(B.INDICES)
# Ignore arithmetic noise at strict percentage-point thresholds. This is
# several orders of magnitude below a meaningful change in these inputs.
PERCENT_THRESHOLD_ATOL = 1e-12


def features(d, nifty):
    o, h, l, c, v = (d[k].values.astype(float) for k in ("open", "high", "low", "close", "volume"))
    n = len(c)
    f = {"o": o, "h": h, "l": l, "c": c, "v": v, "n": n, "date": np.array([x.date() for x in d.index])}
    tr = np.maximum(h - l, np.maximum(abs(h - shift(c, 1, c[0])), abs(l - shift(c, 1, c[0]))))
    f["atr"] = rma(tr, 14)
    s = pd.Series(c)
    for k in (5, 10, 20, 50, 100, 200):
        f[f"sma{k}"] = s.rolling(k).mean().values
    for k in (10, 20, 50):
        f[f"ema{k}"] = ema(c, k)
    dlt = np.diff(c, prepend=c[0])
    for k in (2, 14):
        f[f"rsi{k}"] = 100 - 100 / (1 + rma(np.maximum(dlt, 0), k) / np.maximum(rma(np.maximum(-dlt, 0), k), 1e-12))
    sd = s.rolling(20).std().values
    f["bbu"], f["bbl"] = f["sma20"] + 2 * sd, f["sma20"] - 2 * sd
    f["bbw"] = 4 * sd / f["sma20"]
    f["bbw_min"] = pd.Series(f["bbw"]).rolling(120).min().values
    f["hh20"] = shift(pd.Series(h).rolling(20).max().values)
    f["hh55"] = shift(pd.Series(h).rolling(55).max().values)
    f["hh252"] = shift(pd.Series(h).rolling(252).max().values)
    f["ll10"] = pd.Series(l).rolling(10).min().values
    f["ll20"] = pd.Series(l).rolling(20).min().values
    f["vavg"] = shift(pd.Series(v).rolling(50).mean().values)
    m = ema(c, 12) - ema(c, 26)
    f["macd"], f["macds"] = m, ema(m, 9)
    f["st"], f["stl"] = supertrend(h, l, c, rma(tr, 10), 3.0)
    up, dn = h - shift(h, 1, h[0]), shift(l, 1, l[0]) - l
    pdm, mdm = np.where((up > dn) & (up > 0), up, 0), np.where((dn > up) & (dn > 0), dn, 0)
    a = np.maximum(f["atr"], 1e-12)
    pdi, mdi = 100 * rma(pdm, 14) / a, 100 * rma(mdm, 14) / a
    f["adx"], f["pdi"], f["mdi"] = rma(100 * abs(pdi - mdi) / np.maximum(pdi + mdi, 1e-12), 14), pdi, mdi
    rng = h - l
    f["nr7"] = rng <= pd.Series(rng).rolling(7).min().values
    f["inside"] = (h < shift(h)) & (l > shift(l))
    f["roc63"] = s.pct_change(63).values * 100
    f["roc126"] = s.pct_change(126).values * 100
    f["gap"] = (o / shift(c) - 1) * 100
    f["chg"] = (c / shift(c) - 1) * 100
    body = abs(c - o)
    f["bull_engulf"] = (c > o) & (shift(c) < shift(o)) & (c >= shift(o)) & (o <= shift(c))
    f["hammer"] = ((np.minimum(o, c) - l) >= 2 * body) & ((h - np.maximum(o, c)) <= 0.3 * np.maximum(rng, 1e-9))
    # market regime and relative strength vs Nifty (aligned by date, yesterday's or today's close only)
    nx = nifty.reindex(f["date"])
    f["mkt_available"] = (np.isfinite(nx["c"]) & np.isfinite(nx["sma200"])).values
    f["mkt_up"] = f["mkt_available"] & (nx["c"] > nx["sma200"]).fillna(False).values
    f["mkt_roc63"] = nx["roc63"].values
    f["rs63"] = f["roc63"] - f["mkt_roc63"]
    f["uptrend"] = (c > f["sma200"]) & (f["sma50"] > f["sma200"]) & (f["ema20"] > f["sma50"])
    return f


def nifty_table():
    d = B.load("NIFTY", "1d")
    if d is None:
        return pd.DataFrame(index=pd.Index([], dtype=object), columns=["c", "sma200", "roc63"], dtype=float)
    c = d.close
    t = pd.DataFrame({"c": c.values, "sma200": c.rolling(200).mean().values, "roc63": c.pct_change(63).values * 100},
                     index=[x.date() for x in d.index])
    return t[~t.index.duplicated(keep="last")]


def X(cond):
    return np.nan_to_num(np.asarray(cond, float)) > 0


# ----------------------------------------------------------------------------- strategies: (signal, stop)
def s_breakout20(f):
    return X(f["c"] > f["hh20"]) & f["uptrend"], f["c"] - 2 * f["atr"]


def s_breakout55(f):
    return X(f["c"] > f["hh55"]) & f["uptrend"], f["c"] - 2.5 * f["atr"]


def s_52wk(f):
    return X(f["c"] > f["hh252"]) & X(f["v"] > 1.5 * f["vavg"]), f["c"] - 2.5 * f["atr"]


def s_pullback20(f):
    touch = X(f["l"] <= f["ema20"]) & X(f["c"] > f["ema20"]) & X(f["c"] > f["o"])
    return touch & f["uptrend"], np.fmin(f["l"], shift(f["l"])) - 0.5 * f["atr"]


def s_pullback50(f):
    touch = X(f["l"] <= f["sma50"] * 1.01) & X(f["c"] > f["sma50"]) & X(f["c"] > f["o"])
    return touch & X(f["c"] > f["sma200"]) & X(f["sma50"] > f["sma200"]), f["l"] - 0.5 * f["atr"]


def s_rsi2(f):
    return X(f["rsi2"] < 10) & X(f["c"] > f["sma200"]), f["c"] - 2.5 * f["atr"]


def s_3down(f):
    d3 = X(f["c"] < shift(f["c"])) & X(shift(f["c"]) < shift(f["c"], 2)) & X(shift(f["c"], 2) < shift(f["c"], 3))
    return d3 & f["uptrend"], f["c"] - 2.5 * f["atr"]


def s_bb_low(f):
    return X(f["c"] < f["bbl"]) & X(f["c"] > f["sma200"]), f["c"] - 2.5 * f["atr"]


def s_squeeze(f):
    tight = X(shift(f["bbw"]) <= shift(f["bbw_min"]) * 1.1)
    return tight & X(f["c"] > f["bbu"]) & X(f["c"] > f["sma200"]), f["sma20"] - 0.5 * f["atr"]


def s_nr7(f):
    was = shift(f["nr7"].astype(float), 1, 0) > 0
    return was & X(f["c"] > shift(f["h"])) & f["uptrend"], shift(f["l"]) - 0.3 * f["atr"]


def s_inside(f):
    was = shift(f["inside"].astype(float), 1, 0) > 0
    return was & X(f["c"] > shift(f["h"], 2)) & f["uptrend"], shift(f["l"]) - 0.3 * f["atr"]


def s_flag(f):
    pole = (shift(f["c"], 5) / shift(f["c"], 15) - 1) * 100
    fh = shift(pd.Series(f["h"]).rolling(5).max().values)
    fl = shift(pd.Series(f["l"]).rolling(5).min().values)
    ok = X(pole > 12 + PERCENT_THRESHOLD_ATOL) & X((fh - fl) < 2.0 * f["atr"]) & X(f["c"] > fh)
    return ok & X(f["c"] > f["sma50"]), fl - 0.3 * f["atr"]


def s_ema_cross(f):
    x = X(f["ema20"] > f["sma50"]) & X(shift(f["ema20"]) <= shift(f["sma50"]))
    return x & X(f["c"] > f["sma200"]), f["c"] - 2.5 * f["atr"]


def s_golden(f):
    x = X(f["sma50"] > f["sma200"]) & X(shift(f["sma50"]) <= shift(f["sma200"]))
    return x, f["c"] - 3 * f["atr"]


def s_macd(f):
    x = X(f["macd"] > f["macds"]) & X(shift(f["macd"]) <= shift(f["macds"])) & X(f["macd"] > 0)
    return x & f["uptrend"], f["c"] - 2.5 * f["atr"]


def s_supertrend(f):
    return (f["st"] > 0) & (shift(f["st"]) < 0) & X(f["c"] > f["sma200"]), f["stl"]


def s_adx(f):
    strong = X(f["adx"] > 25) & X(f["pdi"] > f["mdi"])
    dip = X(f["c"] > f["ema10"]) & X(shift(f["c"]) <= shift(f["ema10"]))
    return strong & dip & f["uptrend"], f["ll10"] - 0.3 * f["atr"]


def s_engulf(f):
    near = X(f["l"] <= f["ema20"] * 1.01)
    return f["bull_engulf"] & near & f["uptrend"], np.fmin(f["l"], shift(f["l"])) - 0.3 * f["atr"]


def s_hammer(f):
    near = X(f["l"] <= f["sma50"] * 1.01) | X(f["l"] <= f["ema20"])
    return f["hammer"] & near & f["uptrend"], f["l"] - 0.3 * f["atr"]


def s_pocket(f):
    v, c = f["v"], f["c"]
    down_v = np.where(c < shift(c), v, 0)
    mx = shift(pd.Series(down_v).rolling(10).max().values)
    return X(c > shift(c)) & X(v > mx) & X(c > f["ema10"]) & f["uptrend"] & X(f["l"] <= f["sma50"] * 1.05), f["c"] - 2 * f["atr"]


def s_gap_go(f):
    return X(f["gap"] > 3 + PERCENT_THRESHOLD_ATOL) & X(f["v"] > 2.5 * f["vavg"]) & X(f["c"] > f["o"]) & X(f["c"] > f["sma50"]), f["l"] - 0.3 * f["atr"]


def s_vcp(f):
    """A breakout within 8% of the 52-week high after a 10-day range under 3.6 ATR."""
    r10 = shift(pd.Series(f["h"]).rolling(10).max().values) - shift(pd.Series(f["l"]).rolling(10).min().values)
    near = X(f["c"] >= 0.92 * f["hh252"])
    hh10 = shift(pd.Series(f["h"]).rolling(10).max().values)
    return X(r10 < 3.6 * f["atr"]) & near & X(f["c"] > hh10) & f["uptrend"] & X(f["v"] > 1.3 * f["vavg"]), \
        shift(pd.Series(f["l"]).rolling(10).min().values) - 0.3 * f["atr"]


def s_rs_leader(f):
    """Strong relative strength vs Nifty, bought on a close back above the 10 EMA after a dip."""
    dip = X(f["c"] > f["ema10"]) & X(shift(f["c"]) <= shift(f["ema10"]))
    return dip & X(f["rs63"] > 15 + PERCENT_THRESHOLD_ATOL) & f["uptrend"], f["ll10"] - 0.3 * f["atr"]


STRATS = {
    "20-day breakout": (s_breakout20, "trend"), "55-day breakout (Turtle)": (s_breakout55, "trend"), "52-week high + volume": (s_52wk, "trend"),
    "Pullback to 20 EMA": (s_pullback20, "trend"), "Pullback to 50 SMA": (s_pullback50, "trend"), "RSI(2) dip": (s_rsi2, "mr"),
    "3 down days in uptrend": (s_3down, "mr"), "Close under lower Bollinger": (s_bb_low, "mr"), "Volatility squeeze break": (s_squeeze, "trend"),
    "NR7 breakout": (s_nr7, "trend"), "Inside-day breakout": (s_inside, "trend"), "Bull flag": (s_flag, "trend"),
    "EMA20/SMA50 cross": (s_ema_cross, "trend"), "Golden cross": (s_golden, "trend"), "MACD cross > 0": (s_macd, "trend"),
    "Supertrend flip": (s_supertrend, "trend"), "ADX trend dip-buy": (s_adx, "trend"), "Bullish engulfing @EMA": (s_engulf, "trend"),
    "Hammer @MA": (s_hammer, "trend"), "Pocket pivot": (s_pocket, "trend"), "Earnings-style gap & go": (s_gap_go, "trend"),
    "VCP tightening break": (s_vcp, "trend"), "RS leader dip-buy": (s_rs_leader, "trend"),
}
EXITS = ["trail3", "ema20", "rr2_20", "rr3_40", "time5", "time10", "mr5"]
PORTFOLIO_RULE = ("VCP tightening break", "rr3_40")


def entry_candidates(f, strat, start=260, *, market_only=False):
    """Signal-bar index and stop for setups eligible before the next open."""
    sig, stop = STRATS[strat][0](f)
    eligible = np.asarray(sig, bool) & np.isfinite(stop)
    bad = np.abs(f["chg"]) > 35 + PERCENT_THRESHOLD_ATOL
    for lag in range(min(6, len(bad))):
        eligible[lag:] &= ~bad[:len(bad) - lag]
    eligible[:start] = False
    if market_only:
        eligible &= f["mkt_up"]
    return list(zip(np.flatnonzero(eligible), stop[eligible]))


def entry_risk(entry, stop):
    if np.isfinite(entry) and entry > 0 and 0 < entry - stop <= 0.25 * entry:
        return entry - stop
    return None


EXIT_SESSION_LIMITS = {"rr2_20": 20, "rr3_40": 40, "time5": 5, "time10": 10, "mr5": 10, "trail3": 120, "ema20": 120}
EXIT_TARGET_R = {"rr2_20": 2, "rr3_40": 3}


def follow(f, ie, stop, mode, *, details=False, entry_price=None, target=None, session_limit=None):
    """Return (day, price), optionally appending the exit reason or 'open' for a final mark."""
    o, h, l, c = f["o"], f["h"], f["l"], f["c"]
    e = o[ie] if entry_price is None else entry_price
    r = e - stop
    n = f["n"]
    tgt = target
    if tgt is None and mode in EXIT_TARGET_R:
        tgt = e + EXIT_TARGET_R[mode] * r
    maxd = EXIT_SESSION_LIMITS[mode] if session_limit is None else session_limit
    st, peak = stop, e
    for j in range(ie, min(n, ie + maxd)):
        if j > ie and o[j] <= st:
            px, reason = o[j], "gap_stop"
            break
        if tgt is not None and o[j] >= tgt:
            px, reason = o[j], "target"
            break
        # If both barriers trade after the open, assume the stop was hit first.
        if l[j] <= st:
            px, reason = st, "stop"
            break
        if tgt is not None and h[j] >= tgt:
            px, reason = tgt, "target"
            break
        if mode == "mr5" and c[j] > f["sma5"][j]:
            px, reason = c[j], "mr5"
            break
        if mode == "ema20" and c[j] < f["ema20"][j] and j > ie:
            px, reason = c[j], "ema20"
            break
        if mode == "trail3":
            peak = max(peak, c[j])
            if peak >= e + r:
                st = max(st, e)
            st = max(st, peak - 3 * f["atr"][j])
    else:
        j = min(n - 1, ie + maxd - 1)
        px = c[j]
        reason = "time" if j - ie + 1 == maxd else "open"
    return (j, px, reason) if details else (j, px)


def replay(f, strat, exit_mode, market_only):
    """Yield one position at a time, including a pending signal on the latest close."""
    busy = -1
    for i, stop in entry_candidates(f, strat, market_only=market_only):
        ie = i + 1
        if ie <= busy:
            continue
        pending = ie == f["n"]
        entry = f["c"][i] if pending else f["o"][ie]
        risk = entry_risk(entry, stop)
        if risk is None:
            continue
        if pending:
            yield i, stop, entry, risk, i, entry, "signal"
            break
        busy, px, reason = follow(f, ie, stop, exit_mode, details=True)
        yield i, stop, entry, risk, busy, px, reason
        if reason == "open":
            break


def run_symbol(sym, nifty, start=260):
    d = B.load(sym, "1d")
    if d is None:
        return []
    d = d[d.volume > 0]
    d = d[~d.index.duplicated(keep="last")]
    if len(d) < start + 2:  # warm-up, signal close and next open
        return []
    f = features(d, nifty)
    rows = []
    for name, (_, kind) in STRATS.items():
        candidates = entry_candidates(f, name, start)
        runs = [(mode, False) for mode in EXITS if kind != "trend" or mode != "mr5"]
        if name == PORTFOLIO_RULE[0]:
            runs.append((PORTFOLIO_RULE[1], True))
        for mode, portfolio in runs:
            busy = -1
            for i, stop in candidates:
                ie = i + 1
                if ie >= f["n"] or ie <= busy or (portfolio and not f["mkt_up"][i]):
                    continue
                e = f["o"][ie]
                r = entry_risk(e, stop)
                if r is None:
                    continue
                j, px, reason = follow(f, ie, stop, mode, details=True)
                # A missed allocation leaves later signals eligible for the portfolio.
                if not portfolio:
                    busy = j
                g = (px - e) / e
                rows.append((sym, name, mode, f["date"][ie], f["date"][j], j - ie + 1, g * 100, (g - COST) * 100, (g - COST) * e / r,
                             r / e * 100, bool(f["mkt_up"][i]), float(f["rs63"][i]) if np.isfinite(f["rs63"][i]) else np.nan,
                             float(f["roc126"][i]) if np.isfinite(f["roc126"][i]) else np.nan, float(f["c"][i] * f["vavg"][i] / 1e7) if np.isfinite(f["vavg"][i]) else np.nan, reason, portfolio))
    return rows


COLS = ["sym", "strat", "exit", "d_in", "d_out", "days", "gross", "net", "R", "risk", "mkt_up", "rs63", "roc126", "val_cr", "reason", "portfolio"]


def realized(trades):
    return trades[trades.reason.ne("open")] if "reason" in trades else trades


_N = {}


def _work(sym):
    try:
        return run_symbol(sym, _N["n"])
    except Exception as e:
        print("err", sym, e, flush=True)
        return []


def run_all(procs=7):
    _N["n"] = nifty_table()
    syms = [p.stem for p in sorted((B.ROOT / "1d").glob("*.pkl")) if p.stem not in SKIP]
    out = []
    if "fork" in mp.get_all_start_methods():
        with mp.get_context("fork").Pool(procs) as pool:
            for rows in pool.imap_unordered(_work, syms, chunksize=4):
                out.extend(rows)
    else:                                  # Windows: one process (slower, same result)
        for s in syms:
            out.extend(_work(s))
    t = pd.DataFrame(out, columns=COLS)
    t.to_pickle(B.ROOT.parent / "swing_trades.pkl")
    return t


if __name__ == "__main__":
    import time
    t0 = time.time()
    t = run_all()
    print(len(t), "trades", t.sym.nunique(), "stocks", round(time.time() - t0), "s")
