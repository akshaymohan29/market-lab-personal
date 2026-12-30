"""Swing research from cached daily candles. No broker or paper-account writes."""

import argparse
import json
from collections import defaultdict
from decimal import Decimal
from pathlib import Path
from tempfile import NamedTemporaryFile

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
COMPARE = "Same 30-session exits"
ORIGINAL = "Chart exits"
COST = swing.COST * 100
REPORTS = FOLDER / "run-30"
RECENT = Path(__file__).resolve().parents[1] / "web/swing-recent.json"
INITIAL = 1_000_000
# Extra replays of #24 isolate the price target, old exit and frequency trade-off.
WIDER = "Breadth below 20%"
VARIANTS = {COMPARE: "default", model.PRICE_EXIT: "price-10", model.ATR_EXIT: "original", WIDER: "wider"}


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
    """Share the chart's gap, same-bar and incomplete-position handling."""
    return swing.follow(f, start, stop, "fixed", details=True, target=target, session_limit=limit)


def replay(f, mask, mode=model.EXIT):
    busy = -1
    for i in np.flatnonzero(mask):
        start = i + 1
        if start <= busy or start == f["n"]:
            continue
        entry, unit = f["o"][start], f["atr"][i]
        stop = entry - model.STOP_ATR * unit
        if not swing.entry_risk(entry, stop):
            continue
        target = model.target_price(entry, unit, mode)
        busy, fill, why = bracket(f, start, stop, target, model.session_limit(mode))
        yield i, start, busy, entry, stop, target, fill, why


def metrics(group):
    p = group.loc[group.reason != "open"].copy()
    x = p.net
    positive = x > 0
    hits = model.meets_goal(x)
    day = p.groupby("entry_day").net
    losses = x[x < 0]
    return dict(
        trades=len(x),
        wins=int(hits.sum()),
        profitable=int(positive.sum()),
        price_runs=int(model.meets_goal(100 * (p["fill"] / p.entry - 1)).sum()),
        dates=p.entry_day.nunique(),
        stocks=p.symbol.nunique(),
        win_pct=100 * hits.mean(),
        avg_net=x.mean(),
        median=x.median(),
        avg_gain=x[positive].mean(),
        avg_loss=losses.mean(),
        worst=x.min(),
        profit_factor=-x[positive].sum() / losses.sum() if len(losses) else np.nan,
        day_weighted=day.mean().mean(),
        open_trades=len(group) - len(p),
        stress_avg=p.stress.mean(),
        stress_win_pct=100 * model.meets_goal(p.stress).mean(),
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
        mask = model.dip(f) & eligible & can_enter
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
                signal = mask & (b < model.MAX_BREADTH)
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
            for trade in replay(f, signal & valid):
                record(name, COMPARE, *trade)
            if name == NAME:
                for mode in (model.PRICE_EXIT, model.ATR_EXIT):
                    for trade in replay(f, signal, mode):
                        record(name, mode, *trade)
                for trade in replay(f, mask & (b < 0.20)):
                    record(name, WIDER, *trade)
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


def allocate(group, closes, slots=model.SLOTS, initial=INITIAL, *, risk=None):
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
        entries = 0
        if day in orders:
            budget = capital.money(equity / slots)
            for trade in orders[day]:
                if len(live) >= slots:
                    break
                if trade.symbol in live or not np.isfinite(trade.rs):
                    continue
                allowance = min(budget, cash)
                if risk is not None:
                    allowance = min(allowance, capital.money(
                        equity * Decimal(str(risk)) * Decimal(str(trade.entry / (trade.entry - trade.stop)))))
                qty, debit = capital.position(allowance, Decimal(str(trade.entry)))
                if not qty:
                    continue
                live[trade.symbol] = (trade, qty, debit, trade.entry)
                entries += 1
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
        daily.append((day, float(equity), float(cash), len(live), entries))
    ledger = pd.DataFrame(daily, columns=["day", "equity", "cash", "held", "entries"])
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


def period_scores(closed, ledger, initial=INITIAL):
    """Split one continuous account at year ends. A trade is scored once, on its exit."""
    days = pd.to_datetime(ledger.day)
    exits = pd.to_datetime(closed.last_day)

    def score(account, trades, opening):
        peak = account.equity.cummax().clip(lower=opening)
        ending = float(account.equity.iloc[-1])
        entries = account.loc[account.entries > 0, "day"]
        return dict(
            wins=int(model.trade_goal(trades.net, trades.sessions).sum()),
            trades=len(trades),
            avg_net=round(float(trades.net.mean()), 4) if len(trades) else None,
            worst_net=round(float(trades.net.min()), 4) if len(trades) else None,
            return_pct=round(100 * (ending / opening - 1), 4),
            max_drawdown_pct=round(100 * float((account.equity / peak - 1).min()), 4),
            open_trades=int(account.held.iloc[-1]),
            dates=len(entries),
            pnl=round(ending - opening, 2),
            last_entry=str(entries.iloc[-1]) if len(entries) else None,
            last_exit=str(trades.last_day.max()) if len(trades) else None,
        )

    periods = {"all": score(ledger, closed, initial)}
    opening = initial
    for year, account in ledger.groupby(days.dt.year):
        periods[str(year)] = score(account, closed.loc[exits.dt.year == year], opening)
        opening = float(account.equity.iloc[-1])
    return periods


def six_month_scores(ledger):
    """Close-to-close six-calendar-month returns of one continuous cash account."""
    days = pd.DatetimeIndex(pd.to_datetime(ledger.day))
    equity = ledger.equity.to_numpy(dtype=float)
    starts = days.searchsorted(days - pd.DateOffset(months=6), side="right") - 1
    ends = np.flatnonzero(starts >= 0)
    starts = starts[ends]
    if not len(ends):
        return dict(windows=0, doubled=0, median_pct=None, latest=None, best=None, worst=None)
    growth = equity[ends] / equity[starts] - 1

    def window(k):
        a, b = int(starts[k]), int(ends[k])
        interval = ledger.iloc[a + 1:b + 1]
        marks = pd.Series(equity[a:b + 1])
        return dict(
            start=str(days[a].date()), end=str(days[b].date()),
            return_pct=round(float(growth[k] * 100), 4),
            opening=round(float(equity[a]), 2), ending=round(float(equity[b]), 2),
            max_drawdown_pct=round(float((marks / marks.cummax() - 1).min() * 100), 4),
            entry_days=int(interval.entries.gt(0).sum()),
            cash_only_days=int(interval.held.eq(0).sum()), sessions=len(interval),
        )

    return dict(windows=len(ends), doubled=int((growth >= 1).sum()),
                median_pct=round(float(np.median(growth) * 100), 4),
                latest=window(-1), best=window(int(np.argmax(growth))), worst=window(int(np.argmin(growth))))


def simulated_exits(closed):
    """The table and linked charts share the same allocated fills and cash costs."""
    ordered = closed.sort_values(["last_day", "symbol"], ascending=[False, True])
    return [
        dict(symbol=t.symbol, signal=str(t.signal_day), bought=str(t.entry_day), sold=str(t.last_day),
             sessions=int(t.sessions), quantity=int(t.quantity), entry=round(float(t.entry), 2),
             stop=round(float(t.stop), 2), target=round(float(t.target), 2), exit=round(float(t.fill), 2),
             reason=t.reason, net_pct=float(t.net), goal_met=bool(model.trade_goal(t.net, t.sessions)),
             net_r=round(float(t.pnl / (t.quantity * (t.entry - t.stop))), 2),
             debit=float(t.debit), pnl=float(t.pnl))
        for t in ordered.itertuples(index=False)
    ]


def portfolios(trials, frames, start, *, recent=None):
    cols = set(trials.symbol)
    closes = pd.DataFrame({s: d.close for s, d in frames.items() if s in cols}).sort_index()
    closes = closes.loc[closes.index >= pd.Timestamp(start)]
    closes.index = closes.index.date
    stats = []
    chosen = {}
    for (rule, mode), group in trials.groupby(["rule", "mode"]):
        row, t, equity = allocate(group, closes)
        stats.append(dict(rule=rule, mode=mode, **row))
        if recent is not None and mode in (COMPARE, ORIGINAL):
            result = dict(rule=rule, mode=mode, periods=period_scores(t, equity),
                          six_month=six_month_scores(equity))
            if rule == NAME:
                result["simulations"] = simulated_exits(t)
            recent.append(result)
        if rule == NAME:
            chosen[mode] = t, equity
    return pd.DataFrame(stats), chosen


def save_recent(path, rows, snapshot):
    """Publish the strategy comparison and simulated exits, without personal account data."""
    expected = {(s, m) for s in swing.STRATS for m in (COMPARE, ORIGINAL)} | {(NAME, COMPARE)}
    if (not snapshot or not snapshot["ready"] or len(rows) != len(expected)
            or {(r["rule"], r["mode"]) for r in rows} != expected):
        raise ValueError("Recent comparison needs a full daily scan and all 24 strategies")
    years = set(rows[0]["periods"])
    if not {"all", snapshot["session"][:4]} <= years or any(set(r["periods"]) != years for r in rows):
        raise ValueError("Each strategy needs the same comparison years through the latest close")
    model_row = next(r for r in rows if r["rule"] == NAME)
    fills = model_row["simulations"]
    total = model_row["periods"]["all"]
    if len(fills) != total["trades"] or sum(t["goal_met"] for t in fills) != total["wins"]:
        raise ValueError("Simulated trades do not match the comparison")
    if any("six_month" not in row for row in rows):
        raise ValueError("Each strategy needs a six-month account test")
    report = dict(name=NAME, exit=model.EXIT, exit_label=model.EXIT_LABELS[model.EXIT],
                  through=snapshot["session"], rows=rows,
                  goal_pct=model.GOAL_PCT, limit=model.SESSIONS)
    payload = json.dumps(report, allow_nan=False, indent=2) + "\n"
    path.parent.mkdir(exist_ok=True, parents=True)
    with NamedTemporaryFile(mode="w", dir=path.parent, delete=False, encoding="utf-8") as out:
        out.write(payload)
    Path(out.name).replace(path)


def recent_report():
    """The bundled report also works on a server launched before automatic updates."""
    reports = []
    for path in (RECENT, REPORTS / "recent.json"):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if (isinstance(data, dict) and data.get("exit") == model.EXIT and data.get("through")
                    and data.get("exit_label") == model.EXIT_LABELS[model.EXIT]
                    and all("six_month" in row for row in data.get("rows", []))
                    and data.get("rows") and data.get("goal_pct") == model.GOAL_PCT and data.get("limit") == model.SESSIONS):
                reports.append(data)
        except (OSError, ValueError):
            continue
    return max(reports, key=lambda r: r["through"], default={})


def refresh_recent(scan):
    """Run after Radar completes a new full session, using only local daily prices."""
    if not scan["ready"] or recent_report().get("through", "") >= scan["session"]:
        return
    start = SAMPLES["local"]
    trials, frames, _, snapshot = results("local", start)
    if not snapshot or snapshot["session"] != scan["session"]:
        raise ValueError("Daily candles and Radar have different closing dates")
    rows = []
    portfolios(trials, frames, start, recent=rows)
    save_recent(REPORTS / "recent.json", rows, snapshot)


def checks(blocks):
    """Pool trade counts. Report each independently funded account separately."""
    keys = ["rule", "mode"]
    frames = {name: df[df["mode"].isin([COMPARE, ORIGINAL])].set_index(keys)
              for name, df in blocks.items() if name in CHECKS}
    expected = {(name, mode) for name in swing.STRATS for mode in (COMPARE, ORIGINAL)}
    expected.add((NAME, COMPARE))
    if any(set(frame.index) != expected for frame in frames.values()):
        raise ValueError("Missing strategy in the historical comparison")
    cols = ["wins", "profitable", "price_runs", "trades", "dates", "open_trades"]
    combined = sum(frame[cols] for frame in frames.values())
    counts = combined.trades.replace(0, np.nan)
    combined["win_pct"] = 100 * combined.wins / counts
    combined["avg_net"] = sum(frame.avg_net.fillna(0) * frame.trades for frame in frames.values()) / counts
    for name, data in frames.items():
        combined[name] = data.return_pct
    combined["linked_return_pct"] = 100 * ((1 + combined[list(CHECKS)] / 100).prod(axis=1) - 1)
    return combined.reset_index().sort_values(["mode", "win_pct"], ascending=[True, False])


def overview(closed, blocks, mode):
    """Separate the size of a realized gain from a price touch and a small profit."""
    stats = metrics(closed)
    gaps = pd.to_datetime(closed.entry_day.drop_duplicates().sort_values()).diff().dt.days
    periods = []
    for sample, block in blocks.items():
        row = block.loc[(block.rule == NAME) & (block["mode"] == mode)].iloc[0]
        periods.append(dict(sample=sample, **{k: row[k] for k in (
            "trades", "wins", "dates", "open_trades", "avg_net", "return_pct", "max_drawdown_pct"
        )}))
    stats.update(
        open_trades=sum(p["open_trades"] for p in periods),
        avg_sessions=closed.sessions.mean(),
        median_gap_days=gaps.median(),
        longest_gap_days=gaps.max(),
        stops=closed.reason.isin(["stop", "gap_stop"]).sum(),
        time_exits=closed.reason.eq("time").sum(),
    )
    # Keep the dashboard JSON free of non-finite numbers and NumPy scalars.
    summary = json.loads(pd.DataFrame([stats]).to_json(orient="records", double_precision=4))[0]
    summary["periods"] = json.loads(pd.DataFrame(periods).to_json(orient="records", double_precision=4))
    return summary


def run(samples, *, publish=False):
    REPORTS.mkdir(exist_ok=True, parents=True)
    blocks, trades = {}, defaultdict(dict)
    signals = []
    snapshot = through = None
    for sample, start in samples.items():
        trials, frames, market, scan = results(sample, start)
        if sample == "local":
            through = market.index[-1].date()
        if scan:
            snapshot = {k: v for k, v in scan.items() if k != "rows"}
        signals.append(trials.loc[(trials.rule == NAME) & (trials["mode"] == COMPARE)].copy())
        compare(trials).to_csv(REPORTS / f"{sample}-signals.csv", index=False)
        recent_rows = [] if publish and sample == "local" else None
        block, chosen = portfolios(trials, frames, start, recent=recent_rows)
        if recent_rows is not None:
            save_recent(RECENT, recent_rows, snapshot)
        blocks[sample] = block
        block.to_csv(REPORTS / f"{sample}-portfolio.csv", index=False)
        for mode, (selected, ledger) in chosen.items():
            trades[mode][sample] = selected
            prefix = f"{sample}-{VARIANTS[mode]}"
            selected.to_csv(REPORTS / f"{prefix}-selected.csv", index=False)
            ledger.to_csv(REPORTS / f"{prefix}-equity.csv", index=False)
        main = block.loc[(block.rule == NAME) & (block["mode"] == COMPARE)].iloc[0]
        print(sample, market.index[-1].date(), f"{main.wins}/{main.trades} earned ≥10% net, "
              f"{main.open_trades} open, account {main.return_pct:+.2f}%", flush=True)
        del trials, frames
    if not SAMPLES.keys() <= blocks.keys():
        return
    scores = checks(blocks)
    scores.to_csv(REPORTS / "checks.csv", index=False)
    checked = pd.concat([trades[COMPARE][k] for k in CHECKS]).sort_values(["entry_day", "symbol"])
    checked.to_csv(REPORTS / "checked-trades.csv", index=False)
    variants = {}
    for mode, key in VARIANTS.items():
        pooled = pd.concat(trades[mode].values()).sort_values(["entry_day", "symbol"])
        pooled.to_csv(REPORTS / f"{key}-trades.csv", index=False)
        variants[key] = overview(pooled, blocks, mode)
        v = variants[key]
        print(f"{key}: {v['wins']}/{v['trades']} earned ≥10% net, average {v['avg_net']:.2f}%")
    if publish:
        # Only aggregate statistics are bundled with the app. No stock-level data.
        unallocated = metrics(pd.concat(signals))
        local = trades[COMPARE]["local"]
        last_year = through.year
        recent = local[pd.to_datetime(local.entry_day).dt.year == last_year]
        current = metrics(recent)
        summary = dict(
            name=NAME,
            exit=model.EXIT,
            snapshot=snapshot,
            through=str(through),
            unallocated={k: int(unallocated[k]) for k in ("wins", "trades", "dates")},
            latest_year=dict(year=last_year, **{k: int(current[k]) for k in ("wins", "trades", "dates")}),
            overall=variants.pop("default"),
            variants=variants,
            rows=json.loads(scores.to_json(orient="records", double_precision=6)),
        )
        target = Path(__file__).resolve().parents[1] / "web/swing-study.json"
        target.write_text(json.dumps(summary, indent=2, allow_nan=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--all", action="store_true", help="Include the prepared NSE archive")
    parser.add_argument("--publish", action="store_true", help="Update recent dashboard years, plus the archive with --all")
    args = parser.parse_args()
    run(SAMPLES if args.all else {"local": SAMPLES["local"]}, publish=args.publish)
