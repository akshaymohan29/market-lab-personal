"""Daily per-stock simulations for the radar and portfolio research for the Lab panel."""
import json
import time
from functools import lru_cache
from pickle import UnpicklingError
from threading import Lock

import numpy as np
import pandas as pd

from sm import market as M
from . import bars as B
from . import capital as capital_sim
from . import momentum, opportunities
from . import swing as S
from .swing import replay as _replay
from . import swing_breadth, swing_chart, swing_challenge, swing_growth
from . import swing_pf as P
from sm import data_control as DC

CAND = {"strat": S.PORTFOLIO_RULE[0], "exit": S.PORTFOLIO_RULE[1], "k": 10,
        "label": "VCP tightening break · Nifty above 200-DMA · 3R / 40 days",
        "rules": ["Universe: Nifty 500 + F&O stocks, delivery (CNC), longs only",
                  "Market filter: buy only while Nifty closes above its 200-day average",
                  "Stock trend: close > 200 SMA, 50 SMA > 200 SMA, 20 EMA > 50 SMA",
                  "Setup: within 8% of the 52-week high, the last 10 days' range under 3.6 × ATR (tightening)",
                  "Trigger: close above the 10-day high with volume above 1.3 × the prior 50-day average. Enter at the next open",
                  "Stop: under the 10-day low (−0.3 ATR); target 3 × risk; exit after 40 trading days at the latest",
                  "Up to 10 positions, sized at up to 10% of opening equity using cash available before exits. Rank by 63-day relative strength vs Nifty"]}
OUT = M.DATA / "swing_summary.json"
STATE = {"live": None}
EXIT_NAMES = {"trail3": "3-ATR trailing stop", "ema20": "close under 20 EMA", "rr2_20": "2R or 20 days", "rr3_40": "3R or 40 days",
              "time5": "5 days", "time10": "10 days", "mr5": "close above 5 SMA",
              **swing_breadth.EXIT_LABELS}
RANK_EXIT = "rr3_40"
RADAR_ALTERNATIVES = ("Bull flag", "Pullback to 20 EMA")
MIN_SCORE_TRADES = 3
_breadth_lock = Lock()


def catalog():
    return {"list": [*S.STRATS, swing_breadth.NAME], "exits": EXIT_NAMES,
            "default_exits": {swing_breadth.NAME: swing_breadth.EXIT}}


def _refresh(sym):
    if not DC.allowed(sym):
        return
    p = B.path(sym, "1d")
    if B.cache_needs_refresh(p, "1d"):
        try:
            B.refresh(sym, "1d")
        except Exception as exc:
            DC.record_chart(sym, "1d", None, error=exc)


def _load(sym):
    _refresh(sym)
    return _daily_bars(sym)


def _daily_bars(sym):
    d = B.load(sym, "1d")
    if d is None:
        return None
    d = d[d.volume > 0]
    if d.index.tz is None:
        d = d.tz_localize(M.IST)
    return d[~d.index.duplicated(keep="last")].sort_index()


def setup_state(f):
    """Check whether the latest close leaves a tight base near the highs."""
    i = f["n"] - 1
    h, l, c, atr = f["h"], f["l"], f["c"], f["atr"]
    hh10, ll10 = float(h[i - 9:i + 1].max()), float(l[i - 9:i + 1].min())
    tight = (hh10 - ll10) < 3.6 * atr[i]
    near = c[i] >= 0.92 * f["hh252"][i] if np.isfinite(f["hh252"][i]) else False
    trend = bool(f["uptrend"][i])
    base = {"close": round(float(c[i]), 2), "atr_pct": round(float(atr[i] / c[i] * 100), 2), "rs63": round(float(f["rs63"][i]), 1) if np.isfinite(f["rs63"][i]) else None,
            "from_high": round(float((c[i] / f["hh252"][i] - 1) * 100), 1) if np.isfinite(f["hh252"][i]) else None, "trend": trend, "tight": bool(tight), "near_high": bool(near),
            "mkt_up": bool(f["mkt_up"][i])}
    if trend and near and tight:
        trig = hh10
        stop = ll10 - 0.3 * atr[i]
        r = trig - stop
        return {**base, "state": "FORMING", "trigger": round(trig, 2), "stop": round(float(stop), 2), "target": round(float(trig + 3 * r), 2),
                "risk_pct": round(float(r / trig * 100), 2), "dist_pct": round(float((trig / c[i] - 1) * 100), 2),
                "vol_need": round(float(1.3 * f["vavg"][i]), 0) if np.isfinite(f["vavg"][i]) else None}
    return {**base, "state": "NONE"}


def _net_r(entry, risk, px):
    return float(((px - entry) / entry - S.COST) * entry / risk)


def _win(strat, net, sessions):
    if strat == swing_breadth.NAME:
        return bool(swing_breadth.trade_goal(net * 100, sessions))
    return bool(net > 0)


def trades_for(sym, strat=None, exit_mode=None, nifty=None, *, include_top=True, capital=None,
               year=None, mode="compound"):
    amount = capital_sim.parse_amount(capital) if capital is not None else None
    if year is not None and (len(str(year)) != 4 or not str(year).isascii() or not str(year).isdigit()):
        raise ValueError("Choose a four-digit entry year.")
    candidate = strat in (None, "", "candidate")
    is_breadth = strat == swing_breadth.NAME
    if is_breadth:
        exit_mode = exit_mode if exit_mode in EXIT_NAMES else swing_breadth.EXIT
    else:
        strat = strat if strat in S.STRATS else CAND["strat"]
        exit_mode = exit_mode if exit_mode in S.EXITS else CAND["exit"] if strat == CAND["strat"] else "trail3"
    disk_nifty = nifty is None
    d = _load(sym)
    if d is None or len(d) < 260:
        return {"trades": [], "note": "Not enough daily history for a swing read."}
    if nifty is None:
        _refresh("NIFTY")
        nifty = S.nifty_table()
    f = S.features(d, nifty)
    market = DC.market_info()
    breadth = None
    if is_breadth:
        breadth = _breadth_inputs(f, _breadth_history(_breadth_stamp()), nifty,
                                  pending=DC.settings()["mode"] == "all" and str(f["date"][-1]) == market["expected_daily"])
    result = _stock_replay(sym, d, f, strat, exit_mode, candidate, amount=amount, include_indicators=True,
                           year=int(year) if year is not None else None, mode=mode, breadth=breadth)
    # Entry needs 260 warm-up bars, a signal and then the next open.
    result["entry_years"] = sorted(set(d.index[261:].year.tolist()), reverse=True)
    result["expected_daily"] = market["expected_daily"]
    result["history_stale"] = result["as_of"] < market["expected_daily"]
    if result["state"]["state"] == "SIGNAL":
        result["state"]["entry_session_started"] = market["status"] == "open" and market["session"] > result["as_of"]
    if not include_top:
        result["top_strategies"] = []
        return result
    if disk_nifty:
        ranking, opened = _cached_stock_ranking(sym)
    else:
        ranking, opened = _chart_scores(d, f, breadth=breadth)
    result["top_strategies"] = [
        {**row, "open_as_of": result["as_of"], "open_stale": result["history_stale"]}
        if row["open_trade"] else row for row in ranking
    ]
    # Date flags must be recomputed even if yesterday's scores are still cached.
    today = market["now"][:10]
    result["open_strategies"] = [
        {**row, "as_of": result["as_of"], "stale": result["history_stale"],
         "opened_today": row["entry_date"] == today == result["as_of"] and not result["history_stale"]}
        for row in opened
    ]
    return result


def _chart_replay(f, strat, exit_mode, candidate, breadth):
    if strat == swing_breadth.NAME:
        if breadth is not None:
            readings, calendar, pending = breadth
            yield from swing_breadth.replay(f, readings, calendar, exit_mode, pending=pending)
        return
    multiple = S.EXIT_TARGET_R.get(exit_mode)
    for i, stop, entry, risk, j, price, reason in _replay(f, strat, exit_mode, candidate):
        target = entry + multiple * risk if multiple is not None else None
        yield i, stop, entry, risk, j, price, reason, target


def _stock_replay(sym, d, f, strat, exit_mode, candidate, *, amount=None, year=None, mode="compound",
                  include_indicators=False, breadth=None):
    as_of = d.index[-1].date().isoformat()
    ts = np.asarray(d.index.tz_convert("UTC").tz_localize(None).values.astype("datetime64[s]").astype("int64"))
    dates = d.index.strftime("%Y-%m-%d") if include_indicators else None
    out, rs, fills, returns = [], [], [], []
    cutoff = len(d) - 1
    if amount is not None and year is not None:
        sessions = np.flatnonzero(d.index.year == year)
        cutoff = int(sessions[-1]) if len(sessions) else -1
    levels = {"Bull flag": ("Flag high", pd.Series(f["h"]).rolling(5).max().shift().to_numpy()),
              "Pullback to 20 EMA": ("20 EMA", f["ema20"])} if strat in RADAR_ALTERNATIVES else {}
    limit = swing_breadth.session_limit(exit_mode) if strat == swing_breadth.NAME else S.EXIT_SESSION_LIMITS[exit_mode]
    for i, stop, e, r, j, px, reason, target in _chart_replay(f, strat, exit_mode, candidate, breadth):
        ie = i + 1
        indicator = {}
        if strat in levels:
            label, values = levels[strat]
            indicator = {"setup_label": label, "setup_level": round(float(values[i]), 2), "setup_time": int(ts[i])}
        rs63 = round(float(f["rs63"][i]), 1) if np.isfinite(f["rs63"][i]) else None
        target = round(float(target), 2) if target is not None else None
        if reason == "signal":
            out.append({"side": 1, "t_in": int(ts[i]), "p_in": round(float(e), 2), "stop": round(float(stop), 2),
                        "target": target,
                        "status": "SIGNAL", "signal_date": as_of, "mkt_up": bool(f["mkt_up"][i]), "rs63": rs63, **indicator})
            continue
        if amount is not None and (year is None or d.index[ie].year == year):
            # Keep the chart's full history. Never use a later year's exit to
            # value a position still held at the selected year's last close.
            mark = f["c"][cutoff] if j > cutoff else px
            fills.append((d.index[ie].date().isoformat(), d.index[min(j, cutoff)].date().isoformat(),
                          float(e), float(mark), j > cutoff or reason == "open"))
        g = (px - e) / e
        net = g - S.COST
        net_r = _net_r(e, r, px)
        if reason != "open":
            rs.append(net_r)
            returns.append(float(net))
        out.append({"side": 1, "t_in": int(ts[ie]), "p_in": round(float(e), 2), "stop": round(float(stop), 2),
                    "target": target, "t_out": int(ts[j]), "p_out": round(float(px), 2),
                    "R": round(net_r, 2), "pct": round(float(net * 100), 2), "days": int(j - ie + 1),
                    "status": "OPEN" if reason == "open" else "CLOSED", "reason": reason, "mkt_up": bool(f["mkt_up"][i]), "rs63": rs63, **indicator})
        if strat == swing_breadth.NAME and reason != "open":
            out[-1].update(goal_met=_win(strat, net, j - ie + 1), gross_pct=round(float(g * 100), 2),
                           signal_date=d.index[i].date().isoformat())
        if dates is not None:
            # The exit session ends at the simulated fill, even if its close differs.
            out[-1]["price_path"] = [(dates[k], round(float(f["c"][k]), 2)) for k in range(ie, j)
                                    if np.isfinite(f["c"][k]) and f["c"][k] > 0]
            out[-1]["price_path"].append((dates[j], out[-1]["p_out"]))
        if reason == "open":
            out[-1].update(
                signal_date=d.index[i].date().isoformat(),
                entry_date=d.index[ie].date().isoformat(),
                sessions_left=limit - out[-1]["days"],
            )
    closed = [x for x in out if x["status"] == "CLOSED"]
    state = (setup_state(f) if strat == CAND["strat"] else None) or {"state": "NONE"}
    if strat == swing_breadth.NAME:
        state["mkt_up"] = bool(f["mkt_up"][-1])
    if state["state"] == "FORMING" and exit_mode != CAND["exit"]:
        trigger, stop = state["trigger"], state["stop"]
        multiple = S.EXIT_TARGET_R.get(exit_mode)
        state["target"] = round(trigger + multiple * (trigger - stop), 2) if multiple is not None else None
    if out and out[-1]["status"] in ("SIGNAL", "OPEN"):
        state = {**state, "state": out[-1]["status"],
                 **{k: out[-1][k] for k in ("t_in", "p_in", "stop", "target")}}
    state["market_filter"] = candidate or strat == swing_breadth.NAME
    if state["market_filter"] and "mkt_available" in f:
        state["market_available"] = bool(f["mkt_available"][-1])
    wins = sum(t["goal_met"] for t in closed) if strat == swing_breadth.NAME else sum(x > 0 for x in returns)
    result = {"sym": sym, "tf": "1d", "as_of": as_of, "state": state, "days_held": [x["days"] for x in closed], "strat": strat, "exit": exit_mode, "exit_name": EXIT_NAMES[exit_mode], "swing": True,
            "candidate": candidate and exit_mode == CAND["exit"], "cost_pct": round(S.COST * 100, 3), "trades": out,
            "summary": {"n": len(rs), "wins": wins, "win": round(100 * wins / len(rs), 1) if rs else None,
                        "avgR": round(float(np.mean(rs)), 3) if rs else None, "totR": round(float(np.sum(rs)), 1) if rs else 0,
                        "pct": round(float(np.sum([x["pct"] for x in closed])), 1) if closed else 0}}
    if strat == swing_breadth.NAME:
        result["summary"].update(
            goal_pct=swing_breadth.GOAL_PCT,
            goal_sessions=swing_breadth.SESSIONS,
            price_runs=sum(swing_breadth.meets_goal((x + S.COST) * 100) for x in returns),
            profitable=sum(x > 0 for x in returns),
            avg_net=round(float(np.mean(returns)) * 100, 2) if returns else None,
        )
    if include_indicators:
        if breadth is not None:
            f = {**f, "breadth_pct": breadth[0] * 100}
        result["indicators"] = swing_chart.indicators(f, strat, ts)
    if amount is not None:
        result["capital"] = capital_sim.replay(amount, fills, mode=mode)
        result["capital"].update(year=year, as_of=d.index[cutoff].date().isoformat() if cutoff >= 0 else None)
    return result


def _rank(f, *, open_entries=None, breadth=None):
    """Compare sequential closed trades at the standard ranking exits."""
    rows = []
    names = S.STRATS if breadth is None else [*S.STRATS, swing_breadth.NAME]
    for name in names:
        exit_mode = swing_breadth.EXIT if name == swing_breadth.NAME else RANK_EXIT
        vals = []
        wins = 0
        open_trade = False
        for i, _, entry, risk, j, px, reason, _ in _chart_replay(f, name, exit_mode, name == CAND["strat"], breadth):
            if reason == "open":
                open_trade = True
                if open_entries is not None:
                    open_entries[name] = (i + 1, len(vals), exit_mode)
            elif reason != "signal":
                vals.append(_net_r(entry, risk, px))
                wins += _win(name, (px - entry) / entry - S.COST, j - i)
        if len(vals) >= MIN_SCORE_TRADES:
            rows.append({"strategy": name, "exit": EXIT_NAMES[exit_mode], "exit_mode": exit_mode,
                         "trades": len(vals), "open_trade": open_trade, "avgR": float(np.mean(vals)),
                         "win": round(100 * wins / len(vals), 1),
                         "totalR": round(float(np.sum(vals)), 1)})
    rows.sort(key=lambda row: (-row["avgR"], -row["trades"], row["strategy"]))
    return [{**row, "avgR": round(row["avgR"], 3)} for row in rows]


def _chart_scores(d, f, *, breadth=None):
    entries = {}
    scores = _rank(f, open_entries=entries, breadth=breadth)
    if not entries:
        return scores[:5], []
    # Filter after sorting at full precision, before the overall Top 5 cutoff.
    eligible = {row["strategy"]: row for row in scores if row["strategy"] in entries}
    opened = []
    for name in dict.fromkeys([*eligible, *entries]):
        index, count, exit_mode = entries[name]
        opened.append({"strategy": name, "exit": EXIT_NAMES[exit_mode], "exit_mode": exit_mode,
                       "entry_date": d.index[index].date().isoformat(), "trades": count,
                       "avgR": eligible.get(name, {}).get("avgR"),
                       "pick": len(opened) + 1 if name in eligible and len(opened) < 2 else None})
    return scores[:5], opened


def _stamp(sym):
    path = B.path(sym, "1d")
    try:
        st = path.stat()
    except FileNotFoundError:
        return None
    return path, st.st_ino, st.st_size, st.st_mtime_ns


def _breadth_stamp():
    symbols = sorted(p.stem for p in (B.ROOT / "1d").glob("*.pkl") if p.stem not in S.SKIP)
    return tuple((symbol, _stamp(symbol)) for symbol in symbols)


@lru_cache(maxsize=1)
def _cached_breadth(stamp):
    readings = {}
    for symbol, file_stamp in stamp:
        if file_stamp is None:
            continue
        try:
            daily = _daily_bars(symbol)
        except (OSError, ValueError, EOFError, UnpicklingError):
            continue
        if daily is not None and len(daily) > 260:
            above = swing_breadth.above_average(daily.close)
            above.index = above.index.date
            readings[symbol] = above
    return swing_breadth.market_breadth(readings)


def _breadth_history(stamp):
    with _breadth_lock:
        return _cached_breadth(stamp)


def _breadth_inputs(f, history, nifty, *, pending=False):
    sessions = nifty.c.dropna().index
    return history.reindex(f["date"]).to_numpy(dtype=float), dict(zip(sessions, sessions[1:])), pending


@lru_cache(maxsize=128)
def _disk_ranking(sym, stock_stamp, nifty_stamp, breadth_stamp):
    d = _daily_bars(sym)
    if d is None or len(d) < 260:
        return [], []
    nifty = S.nifty_table()
    f = S.features(d, nifty)
    history = _breadth_history(breadth_stamp)
    breadth = _breadth_inputs(f, history, nifty) if history.notna().any() else None
    return _chart_scores(d, f, breadth=breadth)


def _cached_stock_ranking(sym):
    return _disk_ranking(sym, _stamp(sym), _stamp("NIFTY"), _breadth_stamp())


def top_strategies(sym, nifty=None):
    """Return up to five eligible rules regardless of the current chart selection."""
    if nifty is None:
        _refresh(sym)
        _refresh("NIFTY")
        return _cached_stock_ranking(sym)[0]
    d = _load(sym)
    if d is None or len(d) < 260:
        return []
    f = S.features(d, nifty)
    history = _breadth_history(_breadth_stamp())
    breadth = _breadth_inputs(f, history, nifty) if history.notna().any() else None
    return _rank(f, breadth=breadth)[:5]


def scan(log=print):
    """Screen independent stock simulations without allocating portfolio slots or capital."""
    DC.begin("radar", "Swing radar and daily candles")
    _refresh("NIFTY")
    nifty = S.nifty_table()
    n = nifty.dropna(subset=["c", "sma200"])
    if n.empty:
        raise ValueError("The swing radar needs 200 completed Nifty daily bars.")
    up = bool(n.c.iloc[-1] > n.sma200.iloc[-1])
    session = str(n.index[-1])
    candidates, scanned = [], 0
    breadth_readings, breadth_stocks = [], []
    try:
        classifications = json.loads((M.DATA / "classification.json").read_text())
    except (OSError, ValueError):
        classifications = {}
    sig, opn, forming, recent = [], [], [], []
    cut = time.time() - 15 * 86400
    cached_symbols = {p.stem for p in (B.ROOT / "1d").glob("*.pkl")}
    prefs = DC.settings()
    syms = DC.selected(sorted((cached_symbols | set(prefs["watched"])) - S.SKIP))
    DC.set_total("radar", len(syms))

    def record(symbol, strategy, r, market_open=True):
        stats = r["summary"]
        rule = {"sym": symbol, "strategy": strategy, "exit": r["exit"], "trades": stats["n"],
                "wins": stats["wins"], "win": stats["win"], "as_of": r["as_of"],
                "avgR": stats["avgR"] if stats["n"] >= MIN_SCORE_TRADES else None}
        if "goal_pct" in stats:
            rule["goal_pct"] = stats["goal_pct"]
        if r["exit"] == swing_breadth.GROWTH_EXIT:
            rule["experimental"] = True
        for t in r["trades"]:
            if t["status"] == "SIGNAL" and market_open and t["signal_date"] == session:
                sig.append({**t, **rule})
            elif t["status"] == "OPEN":
                opn.append({**t, **rule})
            elif t["status"] == "CLOSED" and t["t_out"] >= cut:
                exit_date = pd.Timestamp(t["t_out"], unit="s", tz=M.IST).date().isoformat()
                recent.append({**t, **rule, "exit_date": exit_date})
        st = r.get("state") or {}
        if st.get("state") == "FORMING" and r["as_of"] == session:
            forming.append({**st, **rule})

    for s in syms:
        if not DC.allowed(s):
            DC.advance("radar", s)
            continue
        DC.set_current("radar", s)
        try:
            d = _load(s)
            if d is None or len(d) < 260:
                DC.advance("radar", s, "Fewer than 260 completed daily bars")
                continue
            f = S.features(d, nifty)
        except Exception as exc:
            DC.advance("radar", s, exc)
            log(f"swing radar skipped {s}: {exc}")
            continue
        if len(d) > 260 and str(f["date"][-1]) == session:
            scanned += 1
            breadth_readings.append(swing_breadth.observe(s, f))
            sector = (classifications.get(s) or {}).get("sector")
            candidates.extend(opportunities.breakout(s, f, sector, latest=True))
        if len(d) > 260 and (swing_breadth.dip(f).any()
                            or swing_breadth.leader_pullback(f, swing_breadth.GROWTH_STRENGTH).any()):
            # Keep only the inputs the dip replay needs until all daily bars have been refreshed.
            fields = ("n", "date", "o", "h", "l", "c", "atr", "chg", "rsi2", "rs63",
                      "sma50", "sma200", "mkt_up", "mkt_available")
            breadth_stocks.append((s, d.index, {key: f[key] for key in fields}))
        for strategy in (CAND["strat"], *RADAR_ALTERNATIVES):
            candidate = strategy == CAND["strat"]
            r = _stock_replay(s, d, f, strategy, RANK_EXIT, candidate)
            record(s, strategy, r, market_open=up or not candidate)
        DC.advance("radar", s)
    full_market = prefs["mode"] == "all" and DC.settings()["mode"] == "all"
    if breadth_stocks:
        history = _breadth_history(_breadth_stamp())
        expected = DC.market_info()["expected_daily"]
        for symbol, dates, features in breadth_stocks:
            inputs = _breadth_inputs(features, history, nifty,
                                     pending=full_market and str(features["date"][-1]) == session == expected)
            chart = _stock_replay(symbol, pd.DataFrame(index=dates), features, swing_breadth.NAME,
                                  swing_breadth.EXIT, False, breadth=inputs)
            record(symbol, swing_breadth.NAME, chart)
            growth = _stock_replay(symbol, pd.DataFrame(index=dates), features, swing_breadth.NAME,
                                   swing_breadth.GROWTH_EXIT, False, breadth=inputs)
            record(symbol, swing_breadth.NAME, growth)
    STATE["live"] = {"time": int(time.time()), "session": session, "nifty": round(float(n.c.iloc[-1]), 1), "nifty_200": round(float(n.sma200.iloc[-1]), 1),
                     "opportunities": opportunities.snapshot(session, candidates, scanned),
                     "breadth": swing_breadth.screen(session, breadth_readings, up, full_market=full_market),
                     "mkt_up": up, "signals": sorted(sig, key=lambda x: (x["rs63"] is None, -(x["rs63"] or 0), x["sym"])),
                     "open": sorted(opn, key=lambda x: -x["t_in"]), "forming": sorted(forming, key=lambda x: x["dist_pct"]),
                     "recent": sorted(recent, key=lambda x: -x["t_out"])}
    log(f"swing scan: {len(forming)} forming, {len(sig)} signals, {len(opn)} open, market {'up' if up else 'down'}")
    DC.finish("radar")
    return STATE["live"]


def build_summary():
    """Research numbers for the Lab (run after python -m lab.swing)."""
    from . import swing_an as A
    t = pd.read_pickle(B.ROOT.parent / "swing_trades.pkl")
    O, C = P.panels()
    independent = t[~t.portfolio] if "portfolio" in t else t
    T, _ = A.table(independent, (1 + P.equal_weight_returns(C)).cumprod())
    rows = leaderboard(T)
    profile, best = stock_profile(t)
    start = "2022-11-01"
    e, log = P.simulate(candidate_trades(t), O, C, k=CAND["k"], start=start)
    nb, ew = P.bench(C, start)
    nt = S.nifty_table()
    daily_regime = (nt.c > nt.sma200).reindex(nt.index.union(e.index)).ffill().shift()
    regime = [[str(k), bool(up) if pd.notna(up) else False] for k, up in daily_regime.reindex(e.index).items()]
    unfiltered = independent[(independent.strat == CAND["strat"]) & (independent.exit == CAND["exit"])]
    skipped = S.realized(unfiltered[~unfiltered.mkt_up & (pd.to_datetime(unfiltered.d_in) >= pd.Timestamp(start))])
    e_nf, _ = P.simulate(unfiltered, O, C, k=CAND["k"], start=start)
    classification = M.DATA / "classification.json"

    def curve(x):
        return [[str(k), round(float(v / x.attrs["initial_equity"] * 100), 2)] for k, v in x.dropna().items()]

    out = {"built": pd.Timestamp.now().isoformat(timespec="minutes"), "cost_pct": round(S.COST * 100, 3), "stocks": int(t.sym.nunique()),
           "trades": int(len(S.realized(independent))), "strategies_tested": len(S.STRATS), "holdout_start": A.CUT,
           "data_from": str(C.index.min()), "data_to": str(C.index.max()),
           "strategies": rows, "profile": profile, "best_stocks": best,
           "cls_mtime": classification.stat().st_mtime if classification.exists() else 0,
           "candidate": {**CAND, "metrics": P.metrics(e), "nifty": P.metrics(nb), "ew": P.metrics(ew), "curve": curve(e),
                         "regime": regime, "curve_nifty": curve(nb), "curve_ew": curve(ew), "trades": int(len(log)),
                         "skipped": {"n": int(len(skipped)), "avg": round(float(skipped.net.mean()), 2) if len(skipped) else None},
                         "nofilter": P.metrics(e_nf),
                         "win": round(float((log.pnl > 0).mean() * 100), 1) if len(log) else None}}
    OUT.write_text(json.dumps(out, allow_nan=False))
    return out


def leaderboard(table):
    """Choose each exit on training excess returns and show the holdout as observed."""
    def value(v):
        return round(float(v), 2) if np.isfinite(v) else None

    rows = {}
    eligible = table[table.IS_exc.notna()].sort_values("IS_exc", ascending=False, kind="stable")
    for (strat, mode), r in eligible.iterrows():
        if strat in rows:
            continue
        rows[strat] = {"exit": mode, "exit_name": EXIT_NAMES[mode], "n": int(r.n), "win": value(r["win%"]),
                       "net": value(r["net%"]), "excess": value(r["excess%"]), "days": value(r.days),
                       "IS_n": int(r.IS_n), "IS": value(r.IS_net), "IS_exc": value(r.IS_exc),
                       "OOS_n": int(r.OOS_n), "OOS": value(r.OOS_net), "OOS_exc": value(r.OOS_exc),
                       "years": {int(y): value(r[y]) for y in r.index if isinstance(y, (int, np.integer)) and np.isfinite(r[y])}}
    return rows


def candidate_trades(t):
    if "portfolio" in t:
        return t[t.portfolio]
    return t[(t.strat == CAND["strat"]) & (t.exit == CAND["exit"]) & t.mkt_up]


def stock_profile(t):
    """Describe realized VCP signal outcomes before portfolio allocation."""
    v = S.realized(candidate_trades(t)).copy()
    try:
        cls = json.loads((M.DATA / "classification.json").read_text())
    except Exception:
        cls = {}
    v["sector"] = v.sym.map(lambda x: (cls.get(x) or {}).get("sector") or "Other")
    mc = v.sym.map(lambda x: ((cls.get(x) or {}).get("mcap") or 0) / 1e7)
    v["size"] = np.where(mc >= 50000, "Large cap (₹50k cr+)", np.where(mc >= 15000, "Mid cap (₹15–50k cr)", np.where(mc > 0, "Small cap (< ₹15k cr)", "Unknown")))
    v["liq"] = pd.cut(v.val_cr, [0, 10, 30, 100, 1e9], labels=["Turnover < ₹10 cr/day", "₹10–30 cr/day", "₹30–100 cr/day", "₹100 cr+/day"])
    v["vol"] = pd.cut(v.risk, [0, 6, 9, 13, 100], labels=["Tight base (risk < 6%)", "Risk 6–9%", "Risk 9–13%", "Wide base (risk > 13%)"])
    v["rsb"] = pd.cut(v.rs63, [-999, 0, 15, 30, 999], labels=["Weaker than Nifty", "RS 0–15", "RS 15–30", "RS 30+ (leaders)"])
    out = {}
    for col, title in (("sector", "Sector"), ("size", "Company size"), ("liq", "Liquidity"), ("vol", "Base width"), ("rsb", "Strength vs Nifty (3 months)")):
        g = v.groupby(col, observed=True).agg(n=("net", "size"), avg=("net", "mean"), win=("net", lambda x: (x > 0).mean() * 100))
        g = g[(g.n >= (25 if col == "sector" else 40)) & ~g.index.astype(str).isin(["Other", "Unknown"])].sort_values("avg", ascending=False)
        out[title] = [{"k": str(k), "n": int(r.n), "avg": round(float(r.avg), 2), "win": round(float(r.win), 1)} for k, r in g.iterrows()]
    s = v.groupby("sym").agg(n=("net", "size"), avg=("net", "mean"), tot=("net", "sum"), win=("net", lambda x: (x > 0).mean() * 100))
    s = s[s.n >= 4].sort_values(["avg"], ascending=False).head(40)
    best = [{"sym": k, "strategy": CAND["strat"], "exit": CAND["exit"],
             "n": int(r.n), "avg": round(float(r.avg), 2), "tot": round(float(r.tot), 1), "win": round(float(r.win), 1),
             "sector": (cls.get(k) or {}).get("sector", "")} for k, r in s.iterrows()]
    return out, best


def summary():
    try:
        s = json.loads(OUT.read_text())
    except Exception:
        s = {"error": "run: python -m lab.setup"}
    # the company classification (sector, size) is built in the background, a few stocks at a time: whenever it has
    # grown since the stock profile was made, redo the profile so "Other" / "Unknown" do not stay on the page
    cp = M.DATA / "classification.json"
    if s.get("profile") is not None and cp.exists() and cp.stat().st_mtime > (s.get("cls_mtime") or 0) + 60:
        try:
            s["profile"], s["best_stocks"] = stock_profile(pd.read_pickle(B.ROOT.parent / "swing_trades.pkl"))
            s["cls_mtime"] = cp.stat().st_mtime
            OUT.write_text(json.dumps({k: v for k, v in s.items() if k not in ("live", "list", "exits")}, default=float))
        except Exception:
            pass
    # Earlier summaries also ranked the recorded candidate's closed VCP signals.
    for row in s.get("best_stocks", []):
        row.setdefault("strategy", s["candidate"]["strat"])
        row.setdefault("exit", s["candidate"]["exit"])
    prefs = DC.settings()
    expected = DC.market_info()["expected_daily"]
    live = STATE["live"]
    if live and (prefs["mode"] != "all" or live["session"] != expected):
        live = {**live, "signals": [row for row in live["signals"] if row["strategy"] != swing_breadth.NAME]}
    s["live"] = live
    s["radar_context"] = {"expected_daily": expected, "mode": prefs["mode"], "watched": prefs["watched"]}
    s.update(catalog())
    return s


def run(log=print):
    last = None
    while True:
        try:
            now = M.now_ist()
            key = (now.date(), now.hour >= 16, DC.revision())
            if STATE["live"] is None or (key != last and (now.hour >= 16 or key[-1] != last[-1])):
                live = scan(log)
                last = key
                try:
                    momentum.update()
                except Exception as exc:
                    log(f"Monthly paper simulation paused: {exc}")
                try:
                    if live["session"] == DC.market_info()["expected_daily"]:
                        swing_challenge.refresh_recent(live["breadth"])
                        swing_growth.refresh(live["breadth"])
                except Exception as exc:
                    log(f"Keeping the previous swing comparison: {exc}")
        except Exception as e:
            DC.finish("radar", error=e)
            log(f"swing scan error: {e}")
        time.sleep(5)
