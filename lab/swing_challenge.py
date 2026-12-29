"""Offline swing research. No broker or paper-account writes."""

import argparse
import json
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

import numpy as np
import pandas as pd

from . import bars, capital, swing, swing_breadth as model
from .swing_archive import FOLDER

COLUMNS = ["open", "high", "low", "close", "volume"]
# Extra covers 2015, the original archive's warm-up year. It was added after
# checking early and bridge. Keep its own independently funded return visible.
CHECKS = {"early": "2011-01-01", "extra": "2015-01-01", "bridge": "2022-01-01"}
SAMPLES = {**CHECKS, "archive": "2016-01-01", "local": "2023-01-01"}
NAME = model.NAME
COMPARE = "Same ATR exits"
ORIGINAL = "Chart exits"
COST = swing.COST * 100


def universe(sample):
    """Read cached candles. Membership is evaluated individually on each signal date."""
    frames = {}
    if sample != "local":
        with np.load(FOLDER / (sample + ".npz"), allow_pickle=False) as z:
            index = pd.Series(z["index_close"], index=pd.to_datetime(z["index_dates"]))
            prices = pd.DataFrame(z["prices"], columns=COLUMNS, index=pd.to_datetime(z["dates"]))
            prices["eligible"] = z["eligible"]
            symbols = z["symbols"]
            for k, group in prices.groupby(z["ids"], sort=False):
                frames[str(symbols[k])] = group
    else:
        index = bars.load("NIFTY", "1d").close
        index.index = index.index.tz_localize(None).normalize()
        for path in sorted((bars.ROOT / "1d").glob("*.pkl")):
            if path.stem in swing.SKIP:
                continue
            d = bars.load(path.stem, "1d")
            if d is None or d.empty:
                continue
            d.index = d.index.tz_localize(None).normalize()
            d = d.loc[d.volume.gt(0) & ~d.index.duplicated(keep="last"), COLUMNS].sort_index()
            d["eligible"] = True
            frames[path.stem] = d
    frames = {s: d for s, d in frames.items() if len(d) > 260 and d.eligible.iloc[260:].any()}
    index = index.dropna().sort_index()
    nifty = pd.DataFrame(
        dict(c=index, sma200=index.rolling(200).mean(), roc63=index.pct_change(63, fill_method=None) * 100)
    )
    nifty.index = nifty.index.date
    return frames, nifty


def breadth(frames):
    """Share of liquid stocks above their own 5-day mean at each completed close."""
    return model.market_breadth({s: model.above_average(d.close).where(d.eligible) for s, d in frames.items()})


def bracket(f, start, stop, target, limit=model.SESSIONS):
    """Next open, then conservative stop first on ambiguous daily candles."""
    for j in range(start, min(start + limit, f["n"])):
        if f["o"][j] <= stop:
            return j, f["o"][j], "gap_stop"
        if f["o"][j] >= target:
            return j, f["o"][j], "target"
        if f["l"][j] <= stop:
            return j, stop, "stop"
        if f["h"][j] >= target:
            return j, target, "target"
    return j, f["c"][j], "time" if j == start + limit - 1 else "open"


def replay(f, mask, target_atr, risk_atr):
    busy = -1
    for i in np.flatnonzero(mask):
        start = i + 1
        if start <= busy or start == f["n"]:
            continue
        entry, unit = f["o"][start], f["atr"][i]
        if not swing.entry_risk(entry, entry - risk_atr * unit):
            continue
        stop, target = entry - risk_atr * unit, entry + target_atr * unit
        busy, fill, why = bracket(f, start, stop, target)
        yield i, start, busy, entry, stop, target, fill, why


def metrics(group):
    p = group.loc[group.reason != "open"].copy()
    x = p.net
    positive = x > 0
    day = p.groupby("entry_day").net
    losses = x[x < 0]
    return dict(
        trades=len(x),
        wins=int(positive.sum()),
        dates=p.entry_day.nunique(),
        stocks=p.symbol.nunique(),
        win_pct=100 * positive.mean(),
        avg_net=x.mean(),
        median=x.median(),
        avg_gain=x[positive].mean(),
        avg_loss=losses.mean(),
        worst=x.min(),
        profit_factor=-x[positive].sum() / losses.sum() if len(losses) else np.nan,
        day_weighted=day.mean().mean(),
        open_trades=len(group) - len(p),
        stress_avg=p.stress.mean(),
        stress_win_pct=100 * (p.stress > 0).mean(),
    )


def results(sample, start_date):
    frames, index = universe(sample)
    market = breadth(frames)
    start_day = pd.Timestamp(start_date).date()
    dates = market.index.date
    next_day = dict(zip(dates, dates[1:]))
    rows, readings = [], []
    for sym, d in frames.items():
        f = swing.features(d, index)
        b = market.reindex(d.index).to_numpy()
        eligible = d.eligible.to_numpy()
        valid = model.eligible(f) & eligible
        days = f["date"]
        first = max(260, np.searchsorted(days, start_day) - 1)
        if first >= len(d):
            continue
        can_enter = np.array([next_day.get(a) == z for a, z in zip(days, days[1:])] + [False])
        mask = (b < model.MAX_BREADTH) & model.dip(f) & eligible
        mask[:first] = False
        if sample == "local" and days[-1] == dates[-1]:
            readings.append(model.observe(sym, f))

        def record(rule, mode, i, ie, j, entry, stop, target, price, why):
            gross = 100 * (price / entry - 1)
            # Cap positive gap fills at target and add 10 bps of friction per side.
            stress_fill = min(price, target) if why == "target" else price
            stress = 100 * (stress_fill / entry - 1) - COST - 0.20
            rows.append(
                (
                    sample,
                    rule,
                    mode,
                    sym,
                    days[i],
                    days[ie],
                    days[j],
                    entry,
                    stop,
                    target,
                    price,
                    why,
                    j - ie + 1,
                    gross,
                    gross - COST,
                    stress,
                    f["rs63"][i],
                    b[i],
                    f["rsi2"][i],
                )
            )

        for name in [NAME, *swing.STRATS]:
            if name == NAME:
                signal = mask
            else:
                signal = np.zeros(len(d), bool)
                stops = {}
                for i, stop in swing.entry_candidates(
                    f, name, start=first, market_only=name == swing.PORTFOLIO_RULE[0]
                ):
                    if eligible[i]:
                        signal[i] = True
                        stops[i] = stop
            signal &= can_enter
            for i, ie, j, entry, stop, target, price, why in replay(
                f, signal & valid, model.TARGET_ATR, model.STOP_ATR
            ):
                record(name, COMPARE, i, ie, j, entry, stop, target, price, why)
            if name == NAME:
                continue
            busy = -1
            for i in np.flatnonzero(signal):
                ie = i + 1
                if ie <= busy:
                    continue
                entry, stop = f["o"][ie], stops[i]
                risk = swing.entry_risk(entry, stop)
                if risk is None:
                    continue
                busy, price, why = swing.follow(f, ie, stop, "rr3_40", details=True)
                record(name, ORIGINAL, i, ie, busy, entry, stop, entry + 3 * risk, price, why)
    trials = pd.DataFrame(
        rows,
        columns=[
            "sample",
            "rule",
            "mode",
            "symbol",
            "signal_day",
            "entry_day",
            "last_day",
            "entry",
            "stop",
            "target",
            "fill",
            "reason",
            "sessions",
            "gross",
            "net",
            "stress",
            "rs",
            "breadth",
            "rsi2",
        ],
    )
    snapshot = None
    if sample == "local" and dates[-1] in index.index:
        last = index.loc[dates[-1]]
        snapshot = model.screen(str(dates[-1]), readings, last.c > last.sma200, full_market=True)
    return trials, frames, market, snapshot


def compare(trials):
    rows = []
    for (name, mode), g in trials.groupby(["rule", "mode"]):
        rows.append(dict(rule=name, mode=mode, **metrics(g)))
    return pd.DataFrame(rows).sort_values(["mode", "win_pct"], ascending=[True, False])


def allocate(group, closes, slots=model.SLOTS, initial=1_000_000):
    """Trade only the highest signal-date RS. Ties by symbol. No recycling exit cash at open."""
    cash = Decimal(initial)
    equity = cash
    live = {}
    pnl = []
    daily = []
    orders = defaultdict(list)
    ranked = group.sort_values(["entry_day", "rs", "symbol"], ascending=[True, False, True])
    for order in ranked.itertuples(index=False):
        orders[order.entry_day].append(order)
    for day, marks in closes.iterrows():
        if day in orders:
            budget = capital.money(equity / slots)
            for trade in orders[day]:
                if len(live) >= slots:
                    break
                if trade.symbol in live or not np.isfinite(trade.rs):
                    continue
                qty, debit = capital.position(min(budget, cash), Decimal(str(trade.entry)))
                if not qty:
                    continue
                live[trade.symbol] = (trade, qty, debit, trade.entry)
                cash -= debit
        held = Decimal(0)
        for symbol, (trade, qty, debit, mark) in list(live.items()):
            if trade.last_day == day and trade.reason != "open":
                credit = capital.money(Decimal(str(trade.fill)) * qty)
                cash += credit
                net = float((credit / debit - 1) * 100)
                pnl.append(
                    {
                        **trade._asdict(),
                        "quantity": qty,
                        "debit": float(debit),
                        "pnl": float(credit - debit),
                        "net": net,
                        "stress": net + trade.stress - trade.net,
                    }
                )
                del live[symbol]
            else:
                if np.isfinite(marks[symbol]):
                    mark = marks[symbol]
                    live[symbol] = trade, qty, debit, mark
                held += capital.money(Decimal(str(mark)) * qty)
        equity = cash + held
        daily.append((day, float(equity), float(cash), len(live)))
    ledger = pd.DataFrame(daily, columns=["day", "equity", "cash", "held"])
    closed = pd.DataFrame(pnl) if pnl else group.iloc[:0].copy()
    stats = metrics(closed)
    peak = ledger.equity.cummax().clip(lower=initial)
    stats.update(
        open_trades=len(live),
        return_pct=100 * (float(equity) / initial - 1),
        max_drawdown_pct=100 * (ledger.equity / peak - 1).min(),
        ending=float(equity),
    )
    return stats, closed, ledger


def portfolios(trials, frames, start):
    cols = set(trials.symbol)
    closes = pd.DataFrame({s: d.close for s, d in frames.items() if s in cols}).sort_index()
    closes = closes.loc[closes.index >= pd.Timestamp(start)]
    closes.index = closes.index.date
    stats = []
    chosen = (trials.iloc[:0].copy(), pd.DataFrame())
    for (rule, mode), group in trials.groupby(["rule", "mode"]):
        row, t, equity = allocate(group, closes)
        stats.append(dict(rule=rule, mode=mode, **row))
        if rule == NAME:
            chosen = t, equity
    return pd.DataFrame(stats), chosen[0], chosen[1]


def checks(blocks):
    """Pool trade counts. Report each independently funded account separately."""
    keys = ["rule", "mode"]
    frames = {name: blocks[name].set_index(keys) for name in CHECKS}
    expected = {(name, mode) for name in swing.STRATS for mode in (COMPARE, ORIGINAL)}
    expected.add((NAME, COMPARE))
    if any(set(frame.index) != expected for frame in frames.values()):
        raise ValueError("Missing strategy in the historical comparison")
    cols = ["wins", "trades", "dates", "open_trades"]
    combined = sum(frame[cols] for frame in frames.values())
    counts = combined.trades.replace(0, np.nan)
    combined["win_pct"] = 100 * combined.wins / counts
    combined["avg_net"] = sum(frame.avg_net.fillna(0) * frame.trades for frame in frames.values()) / counts
    for name, data in frames.items():
        combined[name] = data.return_pct
    combined["linked_return_pct"] = 100 * ((1 + combined[list(CHECKS)] / 100).prod(axis=1) - 1)
    return combined.reset_index().sort_values(["mode", "win_pct"], ascending=[True, False])


def run(samples, *, publish=False):
    FOLDER.mkdir(exist_ok=True, parents=True)
    blocks, trades = {}, {}
    snapshot = None
    for sample, start in samples.items():
        trials, frames, market, scan = results(sample, start)
        if scan:
            snapshot = {k: v for k, v in scan.items() if k != "rows"}
        compare(trials).to_csv(FOLDER / f"{sample}-v2.csv", index=False)
        block, selected, ledger = portfolios(trials, frames, start)
        blocks[sample] = block
        trades[sample] = selected
        block.to_csv(FOLDER / f"{sample}-portfolio.csv", index=False)
        selected.to_csv(FOLDER / f"{sample}-selected.csv", index=False)
        ledger.to_csv(FOLDER / f"{sample}-equity.csv", index=False)
        print(sample, market.index[-1].date(), metrics(selected), flush=True)
        del trials, frames
    if not CHECKS.keys() <= blocks.keys():
        return
    scores = checks(blocks)
    scores.to_csv(FOLDER / "checks.csv", index=False)
    checked = pd.concat([trades[k] for k in CHECKS]).sort_values(["entry_day", "symbol"])
    checked.to_csv(FOLDER / "checked-trades.csv", index=False)
    pooled = pd.concat(trades.values()).sort_values(["entry_day", "symbol"])
    pooled.to_csv(FOLDER / "all-trades.csv", index=False)
    print("Historical check including 2015", metrics(checked))
    print("Including development", metrics(pooled))
    if publish:
        # Only aggregate statistics are bundled with the app. No stock-level data.
        full = metrics(pooled)
        overall = {k: round(float(full[k]), 4) for k in ("win_pct", "avg_gain", "avg_loss", "worst")}
        overall.update({k: int(full[k]) for k in ("trades", "wins", "dates")})
        summary = dict(
            name=NAME,
            snapshot=snapshot,
            overall=overall,
            rows=json.loads(scores.to_json(orient="records", double_precision=4)),
        )
        target = Path(__file__).resolve().parents[1] / "web/swing-study.json"
        target.write_text(json.dumps(summary, indent=2, allow_nan=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--all", action="store_true", help="Include the prepared NSE archive")
    parser.add_argument("--publish", action="store_true", help="Update the local dashboard comparison")
    args = parser.parse_args()
    if args.publish and not args.all:
        parser.error("--publish needs all five windows. Add --all.")
    run(SAMPLES if args.all else {"local": SAMPLES["local"]}, publish=args.publish)
