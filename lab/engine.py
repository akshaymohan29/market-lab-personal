"""Backtest engine. Signals come from lab.strategies (longs on the chart, shorts on its mirror), only in the
trend's direction, entered at the NEXT bar's open, with the stop placed before entry. Every trade is then
followed bar by bar to its exit under several exit rules at once, and charged the full Indian round-trip
cost (brokerage, STT, exchange, SEBI, stamp duty, GST, plus slippage). Results are in R (multiples of the
risk taken), net of costs."""
import multiprocessing as mp
from typing import NamedTuple

import numpy as np
import pandas as pd

from . import bars as B
from . import features as F
from .strategies import STRATEGIES

INDEX_SYMS = set(B.INDICES) - {"INDIAVIX"}
MODES = ["rr1", "rr15", "rr2", "rr3", "be2", "trail", "scale", "eod"]
EXITS = {"rr1": 1, "rr15": 1.5, "rr2": 2, "rr3": 3, "be2": 2, "scale": 3, "trail": None, "eod": None}
MAX_COST_R = 0.2
SQUARE_OFF = 915
TF_MINUTES = {"1m": 1, "5m": 5, "15m": 15, "60m": 60}


def cost_frac(sym, notional=250000.0):
    """Round-trip cost as a fraction of price for one intraday trade.
    Stocks (MIS cash): brokerage min(Rs 20, 0.03%) per order, STT 0.025% on the sell, NSE txn 0.00297% x2,
    SEBI 0.0001% x2, stamp 0.003% on the buy, GST 18% on brokerage+txn+SEBI, slippage 0.02% per side.
    Index (futures): brokerage Rs 20 per order on ~Rs 15 lakh, STT 0.05% on the sell, txn 0.00173% x2,
    stamp 0.002% on the buy, GST, slippage 0.01% per side."""
    if sym in INDEX_SYMS:
        brok = 40 / 1.5e6
        txn, stt, stamp, slip = 2 * 0.0000173, 0.0005, 0.00002, 0.0002
    else:
        brok = 2 * min(20, 0.0003 * notional) / notional
        txn, stt, stamp, slip = 2 * 0.0000297, 0.00025, 0.00003, 0.0004
    sebi = 2 * 0.000001
    gst = 0.18 * (brok + txn + sebi)
    return brok + txn + stt + stamp + sebi + gst + slip


def trend_mask(f, kind):
    intra = (f["c"] > f["vwap"]) & (f["ema21"] > f["ema50"])
    if kind == "D":
        return f["dup"]
    if kind == "I":
        return intra
    if kind == "DI":
        return f["dup"] & intra
    if kind == "DIX":
        return f["dup"] & intra & f["ix_up"]
    raise ValueError(kind)


def windows(f):
    tf = f["tf"]
    # A later available candle cannot stand in for the scheduled next open.
    mins = f["mins"]
    next_open = mins + tf
    entry_ok = (next_open >= 555 + tf) & (next_open <= 870) & (next_open + tf <= SQUARE_OFF)
    entry_ok[:-1] &= (f["day"][:-1] == f["day"][1:]) & (next_open[:-1] == mins[1:])
    # last bar whose close is at or before 15:15 (square off before the broker's MIS cut-off)
    exit_idx = pd.Series(np.where(f["mins"] + tf <= SQUARE_OFF, np.arange(f["n"]), -1)).groupby(f["day"]).max().values
    return entry_ok, exit_idx


def observed_exit_window(f, entry, last):
    """Return the end of the consecutive path and whether it reaches square-off."""
    gaps = np.flatnonzero(np.diff(f["mins"][entry:last + 1]) != f["tf"])
    end = entry + gaps[0] if gaps.size else last
    return end, f["mins"][end] + f["tf"] == SQUARE_OFF


def entry_cost_r(e, s, cost):
    if not np.isfinite(e) or not np.isfinite(s) or e == 0 or e <= s:
        return np.inf
    return cost * abs(e) / (e - s)


class Exit(NamedTuple):
    bar: int
    price: float
    reason: str
    target: float | None
    gross: float


def walk(g, ie, s, e, r, xe, mode):
    """Follow one exit rule in long orientation (including mirrored shorts)."""
    rr = EXITS[mode]
    target = e + rr * r if rr else None
    moves_to_be = mode in ("scale", "be2")
    stop, peak = s, e
    activated = False
    reason, px = "15:15 exit", g["c"][xe]
    for j in range(ie, xe + 1):
        op, hi, lo = g["o"][j], g["h"][j], g["l"][j]
        if moves_to_be and op >= e + r:
            activated, stop = True, e
        if target is not None and op >= target:
            reason, px = "target", target
            break
        if lo <= stop:
            reason = "stop" if stop == s else "trail stop" if mode == "trail" else "break-even stop"
            px = min(op, stop)
            break
        if moves_to_be and not activated and hi >= e + r:
            activated, stop = True, e
            # The low could follow the 1R touch. The new stop can fill at
            # entry on this bar, but cannot gap through at its earlier open.
            if lo <= stop:
                reason, px = "break-even stop", stop
                break
        if target is not None and hi >= target:
            reason, px = "target", target
            break
        if mode == "trail":
            peak = max(peak, hi)
            if peak >= e + r:
                stop = max(stop, e)
            stop = max(stop, peak - 2.5 * g["atr"][j])
    gross = (px - e) / r
    if mode == "scale" and activated:
        gross = 0.5 + 0.5 * gross
    return Exit(j, px, reason, target, gross)


def follow(f, i_e, s, e, r, xe, *, complete=True):
    """Gross R under each rule, plus excursion observable before the initial stop."""
    outcomes = {mode: walk(f, i_e, s, e, r, xe, mode) for mode in MODES}
    hits = np.flatnonzero(f["l"][i_e:xe + 1] <= s)
    if not complete and (not hits.size or any(result.reason == "15:15 exit" for result in outcomes.values())):
        return None
    out = {mode: result.gross for mode, result in outcomes.items()}
    end = i_e + hits[0] if hits.size else xe + 1
    peak = f["h"][i_e:end].max(initial=e)
    if hits.size:
        peak = max(peak, f["o"][end])
    out["mfe"] = (peak - e) / r
    return out


CTX = ["rvol", "chg", "rs", "gap", "datr_pct", "adx", "d_ret5"]


def run_symbol(sym, f, fm, cost, trends=("D", "I", "DI"), strategies=None, max_per_day=1, max_cost_r=MAX_COST_R):
    rows = []
    entry_ok, exit_idx = windows(f)
    for name, fn in (strategies or STRATEGIES).items():
        for side, g in ((1, f), (-1, fm)):
            try:
                sig, stop = fn(g)
            except Exception as ex:      # a broken strategy must not kill the run
                print("strategy error", name, sym, ex)
                continue
            sig = np.asarray(sig, bool) & entry_ok
            for tk in trends:
                idx = np.nonzero(sig & trend_mask(g, tk))[0]
                taken = {}
                for i in idx:
                    ie = i + 1
                    day = g["day"][i]
                    if ie >= g["n"] or taken.get(day, 0) >= max_per_day:
                        continue
                    s, e = stop[i], g["o"][ie]
                    cost_r = entry_cost_r(e, s, cost)
                    if not np.isfinite(cost_r) or cost_r > max_cost_r:
                        continue
                    xe = exit_idx[day]
                    if xe < ie:
                        continue
                    r = e - s
                    taken[day] = taken.get(day, 0) + 1
                    xe, complete = observed_exit_window(g, ie, xe)
                    o = follow(g, ie, s, e, r, xe, complete=complete)
                    if o is None:
                        continue
                    row = {"sym": sym, "strat": name, "trend": tk, "side": side, "ts": int(g["ts"][ie]),
                           "entry": abs(e), "risk_pct": r / abs(e) * 100, "cost_r": cost_r,
                           "mins": int(g["mins"][ie]), "ix_al": bool(g["ix_up"][i]), "atr_pct": g["atr"][i] / abs(g["c"][i]) * 100}
                    for m in MODES:
                        row[m] = o[m]
                    row["mfe"] = o["mfe"]
                    for cx in CTX:
                        row[cx] = float(g[cx][i])
                    rows.append(row)
    return rows


_G = {}


def prepare(sym, tf="5m"):
    df = B.load(sym, tf)
    daily = B.load(sym, "1d")
    if df is None or df.empty:
        return None
    tfm = TF_MINUTES[tf]
    ix = _G.get(("ix", tf)) if sym not in B.INDICES else None
    if ix is None and sym not in B.INDICES:
        ix = (F.index_context(None),) * 2
    f = F.build(df, daily, tfm, ix[0] if ix else None, 1)
    fm = F.build(F.mirror(df), F.mirror(daily) if daily is not None else None, tfm, ix[1] if ix else None, -1)
    return f, fm


def set_index(tf="5m"):
    _G.pop(("ix", tf), None)
    p = prepare("NIFTY", tf)
    if p is None:
        return
    _G[("ix", tf)] = (F.index_context(p[0]), F.index_context(p[1]))


def _work(args):
    sym, tf, trends = args
    try:
        p = prepare(sym, tf)
        if p is None:
            return []
        return run_symbol(sym, p[0], p[1], cost_frac(sym), trends)
    except Exception as ex:
        print("symbol error", sym, ex, flush=True)
        return []


def run_all(syms, tf="5m", trends=("D", "I", "DI"), procs=7):
    syms = [s for s in syms if s != "INDIAVIX"]
    set_index(tf)
    ctx = mp.get_context("fork" if "fork" in mp.get_all_start_methods() else "spawn")
    out = []
    with ctx.Pool(procs) as pool:
        for i, rows in enumerate(pool.imap_unordered(_work, [(s, tf, trends) for s in syms], chunksize=2)):
            out.extend(rows)
            if i % 50 == 0:
                print(f"{i}/{len(syms)} symbols, {len(out)} trades", flush=True)
    cols = ["sym", "strat", "trend", "side", "ts", "entry", "risk_pct", "cost_r", "mins", "ix_al", "atr_pct", *MODES, "mfe", *CTX]
    t = pd.DataFrame(out, columns=cols)
    for c in t.columns:
        if t[c].dtype == "float64":
            t[c] = t[c].astype("float32")
    return t
