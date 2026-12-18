"""Strategy trades for any chart (any symbol, any intraday timeframe, any of the 39 strategies), drawn with
entry, stop, target and result; plus the paper-trade journal of the candidate system on the indices,
and a daily job that keeps extending the 5-minute history beyond Yahoo's 60-day window."""
import json
import threading
import time
import urllib.parse

import numpy as np
import pandas as pd

from sm import market as M
from sm import data_control as DC
from . import bars as B
from . import features as F
from .engine import (EXITS, MAX_COST_R, SQUARE_OFF, TF_MINUTES as TFMIN, cost_frac, entry_cost_r,
                     observed_exit_window, trend_mask, walk, windows)
from .report import CANDIDATE, TRADABLE
from .strategies import STRATEGIES

RANGE = {"1m": "5d", "5m": "60d", "15m": "60d", "60m": "730d"}
_CACHE, _LOCK = {}, threading.Lock()
_JOURNAL_LOCK = threading.Lock()
JOURNAL = M.DATA / "paper_journal.json"
PAPER_SYMS = TRADABLE


def bars(sym, tf):
    """Cached history merged with a fresh Yahoo pull (30 s memo)."""
    key = (sym, tf)
    with _LOCK:
        hit = _CACHE.get(key)
        if hit and time.time() - hit[0] < 30:
            return hit[1]
    y = urllib.parse.quote(B.yahoo(sym))
    old = B.load(sym, tf) if tf in ("5m", "60m") else None
    try:
        d = M.get_json(f"https://query1.finance.yahoo.com/v8/finance/chart/{y}?interval={tf}&range={RANGE[tf]}", 20)["chart"]["result"][0]
        o = d["indicators"]["quote"][0]
        df = pd.DataFrame({k: o[k] for k in ("open", "high", "low", "close", "volume")},
                          index=pd.to_datetime(d["timestamp"], unit="s", utc=True).tz_convert(M.IST)).dropna(subset=["open", "high", "low", "close"])
        df["volume"] = df["volume"].fillna(0)
        t = df.index.hour * 60 + df.index.minute
        df = df[(t >= 555) & (t < 930)]
        if old is not None:
            df = pd.concat([old, df])
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        if old is None or old.empty:
            raise
        df = old
    df = B.completed_bars(df[~df.index.duplicated(keep="last")].sort_index(), tf)
    with _LOCK:
        _CACHE[key] = (time.time(), df)
    return df


def daily(sym):
    p = B.path(sym, "1d")
    if DC.allowed(sym) and B.cache_needs_refresh(p, "1d", 18):
        try:
            B.refresh(sym, "1d")
        except Exception as exc:
            DC.record_chart(sym, "1d", None, error=exc)
    return B.load(sym, "1d")


def _features(sym, tf):
    df = bars(sym, tf)
    if df is None or df.empty:
        return None
    tfm = TFMIN[tf]
    ix = None
    if sym != "NIFTY" and sym not in B.INDICES:
        try:
            n = bars("NIFTY", tf)
            nd = daily("NIFTY")
            nf = F.build(n, nd, tfm, None, 1)
            nfm = F.build(F.mirror(n), F.mirror(nd) if nd is not None else None, tfm, None, -1)
            ix = (F.index_context(nf), F.index_context(nfm))
        except Exception:
            ix = (F.index_context(None),) * 2
    dly = daily(sym)
    f = F.build(df, dly, tfm, ix[0] if ix else None, 1)
    fm = F.build(F.mirror(df), F.mirror(dly) if dly is not None else None, tfm, ix[1] if ix else None, -1)
    return f, fm


def chart_trades(sym, tf="5m", strat=None, trend=None, exit_mode=None, max_cost_r=MAX_COST_R):
    if tf not in TFMIN:
        return {"trades": [], "note": "Trades are intraday: open the 1m, 5m, 15m or 1H chart."}
    cand = strat in (None, "", "candidate")
    strat = CANDIDATE["strat"] if cand else strat
    trend = trend or (CANDIDATE["trend"] if cand else "DI")
    exit_mode = exit_mode or (CANDIDATE["exit"] if cand else "rr2")
    fn = STRATEGIES.get(strat)
    if fn is None:
        return {"error": f"unknown strategy {strat}"}
    if exit_mode not in EXITS or trend not in ("D", "I", "DI", "DIX"):
        return {"error": "Unknown trend or exit rule."}
    p = _features(sym, tf)
    if p is None:
        return {"trades": [], "note": "Not enough bars."}
    cost = cost_frac(sym)
    observed = time.time()
    out = []
    closed = []
    for side, g in ((1, p[0]), (-1, p[1])):
        entry_ok, exit_idx = windows(g)
        sig, stop = fn(g)
        sig = np.asarray(sig, bool) & entry_ok & trend_mask(g, trend)
        taken = set()
        for i in np.nonzero(sig)[0]:
            ie = i + 1
            d = g["day"][i]
            if d in taken:
                continue
            last_bar = ie >= g["n"]
            s = stop[i]
            e = g["c"][i] if last_bar else g["o"][ie]
            cost_r = entry_cost_r(e, s, cost)
            if not np.isfinite(cost_r) or cost_r > max_cost_r:
                continue
            r = e - s
            if last_bar:          # signal on the newest closed bar: the trade starts at the next open
                duration = TFMIN[tf] * 60
                next_ts = int(g["ts"][i]) + duration
                if not next_ts <= observed < next_ts + duration:
                    continue
                tgt = e + EXITS[exit_mode] * r if EXITS[exit_mode] else None
                out.append({"side": side, "signal_ts": int(g["ts"][i]), "t_in": next_ts, "p_in": round(side * e, 2), "stop": round(side * s, 2),
                            "target": round(side * tgt, 2) if tgt else None, "status": "SIGNAL", "reason": "next-open simulation pending"})
                continue
            xe = exit_idx[d]
            if xe < ie:
                continue
            taken.add(d)
            end, complete = observed_exit_window(g, ie, xe)
            j, px, why, tgt, gross = walk(g, ie, s, e, r, end, exit_mode)
            net = gross - cost_r
            live = not complete and why == "15:15 exit"
            if live:
                square_off_at = int(g["ts"][ie]) + (SQUARE_OFF - int(g["mins"][ie])) * 60
                if end != g["n"] - 1 or observed >= square_off_at:
                    continue
            if not live:
                closed.append(net)
            out.append({"side": side, "signal_ts": int(g["ts"][i]), "t_in": int(g["ts"][ie]), "p_in": round(side * e, 2), "stop": round(side * s, 2),
                        "target": round(side * tgt, 2) if tgt else None, "t_out": int(g["ts"][j]), "p_out": round(side * px, 2),
                        "R": round(float(net), 2), "gross": round(float(gross), 2), "reason": "open" if live else why,
                        "status": "OPEN" if live else "CLOSED", "risk_pct": round(r / abs(e) * 100, 2)})
    out.sort(key=lambda x: x["t_in"])
    summ = {"n": len(closed), "win": round(100 * np.mean([r > 0 for r in closed]), 1) if closed else None,
            "avgR": round(float(np.mean(closed)), 3) if closed else None, "totR": round(float(np.sum(closed)), 1) if closed else 0}
    return {"sym": sym, "tf": tf, "strat": strat, "trend": trend, "exit": exit_mode, "candidate": cand,
            "cost_pct": round(cost * 100, 3), "trades": out, "summary": summ}


# ----------------------------------------------------------------------------- paper journal
def journal():
    try:
        j = json.loads(JOURNAL.read_text())
    except FileNotFoundError:
        return {"trades": []}
    for t in j["trades"]:
        t.setdefault("evidence", "retrospective")
    return j


def paper_tick():
    """Log simulations reconstructed from closed candles with their evidence flag."""
    today = M.now_ist().replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    observed_trades = []
    for sym in PAPER_SYMS:
        try:
            r = chart_trades(sym, "5m")
        except Exception:
            continue
        observed = time.time()
        for t in r.get("trades", []):
            if t["status"] != "SIGNAL" and t["t_in"] >= today - 86400 * 3:
                observed_trades.append({**t, "sym": sym, "logged": int(observed), "evidence": "retrospective"})
    with _JOURNAL_LOCK:
        j = journal()
        seen = {(x["sym"], x["t_in"], x["side"]): x for x in j["trades"]}
        for t in observed_trades:
            k = (t["sym"], t["t_in"], t["side"])
            previous = seen.get(k, {})
            if previous.get("status") == "CLOSED":
                continue
            seen[k] = {**previous, **t, "logged": previous.get("logged", t["logged"])}
        j["trades"] = sorted(seen.values(), key=lambda x: x["t_in"])
        j["updated"] = int(time.time())
        tmp = JOURNAL.with_suffix(".tmp")
        tmp.write_text(json.dumps(j, allow_nan=False))
        tmp.replace(JOURNAL)
    return j


def run(log=print):
    last_extend = None
    while True:
        try:
            now = M.now_ist()
            mins = now.hour * 60 + now.minute
            if now.weekday() < 5 and 555 <= mins <= 935:
                paper_tick()
            if now.weekday() < 5 and mins >= 960 and last_extend != now.date():
                last_extend = now.date()
                syms = DC.selected(sorted(p.stem for p in (B.ROOT / "5m").glob("*.pkl")))
                log(f"extending 5-minute history for {len(syms)} symbols")
                B.fetch_all(syms, tfs=("5m", "60m", "1d"), fresh_hours=10, log=lambda m: None)
                log("history extended")
        except Exception as e:
            log(f"lab loop error: {e}")
        time.sleep(60)
