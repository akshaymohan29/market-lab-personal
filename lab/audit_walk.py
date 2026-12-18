"""Offline exploratory comparison defined in docs/audit/portfolio-plan.md."""
import argparse
import hashlib
import json
import platform
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import numpy as np
import pandas as pd

from . import bars, swing

FIRST = date(2025, 1, 1)
TRAIN_END = date(2024, 12, 31)
LAST = date(2026, 12, 18)
VCP = swing.PORTFOLIO_RULE[0]
CAPITAL = 1_000_000
POLICIES = ("fixed_vcp", "training_fixed", "stock_best", "top_2")
COLUMNS = ["open", "high", "low", "close", "volume"]


@dataclass(frozen=True)
class Order:
    symbol: str
    rule: str
    stop: float
    rs: float
    rank: int
    bull: bool


@dataclass
class Position:
    order: Order
    quantity: int
    entry: float
    target: float
    debit: int
    principal: int
    opened: date
    mark: float
    sessions: int = 0


def paisa(rupees, quantity=1):
    # Multiplying binary floats first can move exact half-paisa values
    # below the rounding boundary. Round each ledger movement once.
    amount = Decimal(str(rupees)) * quantity
    return int((amount * 100).to_integral_value(rounding=ROUND_HALF_UP))


def load(path, *, index=False):
    frame = pd.read_pickle(path)
    if frame.index.tz is None:
        frame.index = frame.index.tz_localize("Asia/Kolkata")
    frame.index = frame.index.tz_convert("Asia/Kolkata")
    frame.index = frame.index.date
    saved = pd.Timestamp(path.stat().st_mtime, unit="s", tz="UTC").tz_convert("Asia/Kolkata")
    completed = saved.date() if saved.hour * 60 + saved.minute >= 930 else (
        saved - pd.Timedelta(days=1)).date()
    frame = frame.loc[frame.index <= min(LAST, completed), COLUMNS]
    frame = frame[~frame.index.duplicated(keep="last")].sort_index()
    valid = np.isfinite(frame[COLUMNS[:4]]).all(axis=1) & frame[COLUMNS[:4]].gt(0).all(axis=1)
    valid &= frame.high.ge(frame[["open", "low", "close"]].max(axis=1))
    valid &= frame.low.le(frame[["open", "high", "close"]].min(axis=1))
    if not index:
        valid &= np.isfinite(frame.volume) & frame.volume.gt(0)
    frame = frame.loc[valid].copy()
    frame.index = pd.to_datetime(frame.index).tz_localize("Asia/Kolkata")
    return frame


def ranks(totals, counts):
    eligible = np.flatnonzero(counts >= 3)
    names = list(swing.STRATS)
    return sorted(eligible, key=lambda rule: (-totals[rule] / counts[rule], -counts[rule], names[rule]))


def symbol_events(symbol, frame, nifty, next_days):
    f = swing.features(frame, nifty)
    names = list(swing.STRATS)
    candidates, openings, closes = defaultdict(dict), defaultdict(dict), defaultdict(list)
    training = defaultdict(list)
    for rule, name in enumerate(names):
        busy = -1
        for signal, stop in swing.entry_candidates(f, name, market_only=name == VCP):
            candidates[signal][rule] = float(stop)
            entry = signal + 1
            if entry >= f["n"] or entry <= busy:
                continue
            risk = swing.entry_risk(f["o"][entry], stop)
            if risk is None:
                continue
            busy, price, reason = swing.follow(f, entry, stop, "rr3_40", details=True)
            openings[entry][rule] = float(stop), entry
            if reason != "open":
                net_r = (price - f["o"][entry] * (1 + swing.COST)) / risk
                closes[busy].append((rule, net_r))
                if f["date"][busy] <= TRAIN_END:
                    training[name].append(float(net_r))

    counts, totals = np.zeros(len(names), dtype=int), np.zeros(len(names))
    active, previously_seen = {}, set()
    all_signals, best, top = defaultdict(list), defaultdict(list), defaultdict(list)
    for i, day in enumerate(f["date"]):
        active.update(openings.get(i, {}))
        for rule, net_r in closes.get(i, ()):
            counts[rule] += 1
            totals[rule] += net_r
            del active[rule]
        if day < FIRST or day not in next_days:
            continue
        target_day = next_days[day]
        rs = float(f["rs63"][i]) if np.isfinite(f["rs63"][i]) else float("-inf")
        bullish = bool(f["mkt_up"][i])
        for rule, stop in candidates.get(i, {}).items():
            all_signals[target_day].append(Order(symbol, names[rule], stop, rs, 1, bullish))
        ordered = ranks(totals, counts)
        if ordered and ordered[0] in candidates.get(i, {}):
            rule = ordered[0]
            best[target_day].append(Order(symbol, names[rule], candidates[i][rule], rs, 1, bullish))
        open_rank = [rule for rule in ordered if rule in active][:2]
        for rank, rule in enumerate(open_rank, start=1):
            stop, original_entry = active[rule]
            identity = rule, original_entry
            if identity in previously_seen:
                continue
            previously_seen.add(identity)
            top[target_day].append(Order(symbol, names[rule], stop, rs, rank, bullish))
    return training, all_signals, best, top


def charge(entry, quantity, stress):
    multiplier = 2 if stress else 1
    variable = Decimal("0.002222452") * multiplier + Decimal("0.001")
    return paisa(Decimal(str(entry)) * quantity * variable + Decimal("18.7974") * multiplier)


def size(entry, stop, budget, risk_budget, stress):
    lo = 0
    hi = min(int(budget / (entry * 100)) + 2, int(risk_budget / ((entry - stop) * 100)) + 1)
    while hi - lo > 1:
        mid = (hi + lo) // 2
        if paisa(entry, mid) + charge(entry, mid, stress) <= budget:
            lo = mid
        else:
            hi = mid
    return lo


def fill_exit(position, candle, stress):
    open_, high, low, close = candle[:4]
    stop = position.order.stop
    if position.sessions > 1 and open_ <= stop:
        return open_, "gap_stop"
    if open_ >= position.target:
        return (position.target if stress else open_), "target"
    if low <= stop:
        return stop, "stop"
    if high >= position.target:
        return position.target, "target"
    if position.sessions == 40:
        return close, "time"
    return None, "open"


def marked(positions):
    return sum(paisa(position.mark, position.quantity) for items in positions.values() for position in items)


def allocate(orders, positions, prices, day, cash, stress):
    opening_equity = cash + marked(positions)
    groups = defaultdict(list)
    for order in sorted(orders, key=lambda order: (-order.rs, order.symbol, order.rank)):
        groups[order.symbol].append(order)
    entries = []
    occupied = sum(map(len, positions.values()))
    for symbol, picks in groups.items():
        if symbol in positions or occupied == 10 or day not in prices[symbol]:
            continue
        picks = picks[:10 - occupied]
        for order in picks:
            entry = prices[symbol][day][0]
            if stress:
                entry = float(Decimal(str(entry)) * Decimal("1.001"))
            risk = entry - order.stop
            if not 0 < risk <= entry * 0.25:
                continue
            budget = min(opening_equity * 0.10 / len(picks), cash)
            quantity = size(entry, order.stop, budget, opening_equity * 0.005 / len(picks), stress)
            if not quantity:
                continue
            principal = paisa(entry, quantity)
            debit = principal + charge(entry, quantity, stress)
            cash -= debit
            position = Position(order, quantity, entry, entry + 3 * risk, debit, principal, day, entry)
            positions.setdefault(symbol, []).append(position)
            entries.append(position)
            occupied += 1
    return cash, entries


def simulate(orders, prices, days, stress):
    cash, positions, daily, trades, entries = CAPITAL * 100, {}, [], [], []
    for day in days:
        for symbol, items in positions.items():
            candle = prices[symbol].get(day)
            if candle is not None:
                for position in items:
                    position.mark = candle[0]
        cash, new_entries = allocate(orders.get(day, []), positions, prices, day, cash, stress)
        entries.extend(new_entries)
        for symbol, items in list(positions.items()):
            candle = prices[symbol].get(day)
            if candle is None:
                continue
            for position in items.copy():
                position.sessions += 1
                price, reason = fill_exit(position, candle, stress)
                if price is None:
                    position.mark = candle[3]
                    continue
                fill = float(Decimal(str(price)) * Decimal("0.999")) if stress else price
                credit = paisa(fill, position.quantity)
                net = credit - position.debit
                cash += credit
                trades.append(dict(symbol=symbol, rule=position.order.rule, opened=position.opened.isoformat(),
                                   closed=day.isoformat(), quantity=position.quantity, entry=position.entry,
                                   stop=position.order.stop, target=position.target, fill=fill, reason=reason,
                                   regime="above" if position.order.bull else "at_or_below",
                                   debit=position.debit, credit=credit, principal=position.principal,
                                   net=net, net_r=net / ((position.entry - position.order.stop) * position.quantity * 100)))
                items.remove(position)
            if not items:
                del positions[symbol]
        holdings = marked(positions)
        assert cash >= 0
        daily.append((day, cash + holdings, cash, holdings))
    return daily, trades, entries


def closed_metrics(trades):
    gains = sum(max(0, trade["net"]) for trade in trades)
    losses = -sum(min(0, trade["net"]) for trade in trades)
    return dict(closed=len(trades), net_rupees=(gains - losses) / 100,
                avg_net_r=float(np.mean([trade["net_r"] for trade in trades])) if trades else None,
                profit_factor=gains / losses if losses else None)


def performance(values, start):
    path = np.r_[start, values]
    return dict(net_return_pct=float((path[-1] / start - 1) * 100),
                max_drawdown_pct=float((path / np.maximum.accumulate(path) - 1).min() * 100))


def paired_interval(values, benchmark):
    portfolio_r = values[1:] / values[:-1]
    benchmark_r = benchmark[1:] / benchmark[:-1]
    block = 20
    if len(portfolio_r) < block:
        return None
    rng = np.random.default_rng(18122026)
    starts = rng.integers(0, len(portfolio_r) - block + 1,
                          (2000, int(np.ceil(len(portfolio_r) / block))))
    sample = (starts[:, :, None] + np.arange(block)).reshape(len(starts), -1)[:, :len(portfolio_r)]
    differences = portfolio_r[sample].prod(axis=1) - benchmark_r[sample].prod(axis=1)
    return (100 * np.quantile(differences, [0.025, 0.975])).tolist()


def summarize(daily, trades, entries, benchmark):
    initial = CAPITAL * 100
    values = np.asarray([row[1] for row in daily])
    summary = {**performance(values, initial), **closed_metrics(trades), "entries": len(entries),
               "open": len(entries) - len(trades),
               "turnover": (sum(entry.principal for entry in entries) + sum(t["credit"] for t in trades)) / initial,
               "mean_exposure_pct": float(np.mean([holdings / equity * 100 for _, equity, _, holdings in daily])),
               "excess_return_interval_pct": paired_interval(np.r_[initial, values], benchmark)}
    for key in ("symbol", "regime", "rule"):
        grouped = defaultdict(list)
        for trade in trades:
            grouped[trade[key]].append(trade)
        summary["by_" + key] = {group: closed_metrics(group_trades) for group, group_trades in sorted(grouped.items())}
    summary["top_five_stocks"] = sorted(summary["by_symbol"], key=lambda s: -summary["by_symbol"][s]["net_rupees"])[:5]
    summary["top_five_pnl_rupees"] = sum(summary["by_symbol"][s]["net_rupees"] for s in summary["top_five_stocks"])
    summary["by_year"] = {}
    for year in sorted({row[0].year for row in daily}):
        indices = [i for i, row in enumerate(daily) if row[0].year == year]
        prior = initial if indices[0] == 0 else values[indices[0] - 1]
        annual = [trade for trade in trades if trade["closed"].startswith(str(year))]
        annual_entries = [entry for entry in entries if entry.opened.year == year]
        summary["by_year"][year] = {
            **closed_metrics(annual), **performance(values[indices], prior), "entries": len(annual_entries),
            "turnover": (sum(entry.principal for entry in annual_entries) + sum(t["credit"] for t in annual)) / prior,
            "mean_exposure_pct": float(np.mean([daily[i][3] / daily[i][1] * 100 for i in indices])),
            "excess_return_interval_pct": paired_interval(np.r_[prior, values[indices]], benchmark[indices[0]:indices[-1] + 2]),
        }
    return summary


def comparison(root):
    directory = root / "1d"
    manifest = {}
    for path in sorted(directory.glob("*.pkl")):
        manifest[path.stem] = {"sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                               "mtime_ns": path.stat().st_mtime_ns}
    index = load(directory / "NIFTY.pkl", index=True)
    close = index.close
    nifty = pd.DataFrame(dict(c=close.values, sma200=close.rolling(200).mean().values,
                             roc63=close.pct_change(63).values * 100), index=index.index.date)
    days = [day for day in nifty.index if FIRST <= day <= LAST]
    if not days or not (nifty.index < days[0]).any():
        raise ValueError("No evaluation sessions with a prior Nifty close")
    next_days = dict(zip(days, days[1:]))
    benchmark = np.r_[nifty.c[nifty.index < days[0]].iloc[-1], nifty.loc[days, "c"].values]
    pooled, trained_symbols = defaultdict(list), defaultdict(set)
    orders = {policy: defaultdict(list) for policy in POLICIES}
    prices, ranges, excluded = {}, {}, {}
    for symbol in manifest:
        if symbol in bars.INDICES:
            excluded[symbol] = "market benchmark" if symbol == "NIFTY" else "non-stock index"
            continue
        frame = load(directory / (symbol + ".pkl"))
        frame = frame.loc[np.isin(frame.index.date, nifty.index)]
        if len(frame) < 262:
            excluded[symbol] = "fewer than 262 valid Nifty-aligned daily bars"
            continue
        prices[symbol] = dict(zip(frame.index.date, frame[COLUMNS[:4]].to_numpy()))
        ranges[symbol] = dict(first=str(frame.index[0].date()), last=str(frame.index[-1].date()), bars=len(frame))
        train, all_signals, best, top = symbol_events(symbol, frame, nifty, next_days)
        for name, outcomes in train.items():
            pooled[name].extend(outcomes)
            trained_symbols[name].add(symbol)
        for day, signals in all_signals.items():
            orders["fixed_vcp"][day].extend(order for order in signals if order.rule == VCP)
            orders["training_fixed"][day].extend(signals)
        for policy, events in (("stock_best", best), ("top_2", top)):
            for day, signals in events.items():
                orders[policy][day].extend(signals)
    eligible = sorted((name for name in pooled if len(pooled[name]) >= 30 and len(trained_symbols[name]) >= 10),
                      key=lambda name: (-np.mean(pooled[name]), -len(pooled[name]), name))
    if not eligible:
        raise ValueError("No rule met the frozen fixed training minimum")
    selected = eligible[0]
    for day, signals in orders["training_fixed"].items():
        orders["training_fixed"][day] = [order for order in signals if order.rule == selected]
    results, ledgers = {}, {}
    for policy in POLICIES:
        results[policy], ledgers[policy] = {}, {}
        for label, stress in (("base", False), ("stress", True)):
            daily, trades, entries = simulate(orders[policy], prices, days, stress)
            results[policy][label] = summarize(daily, trades, entries, benchmark)
            ledgers[policy][label] = dict(daily=[(str(day), equity, cash, holding) for day, equity, cash, holding in daily],
                                          trades=trades)
    return dict(status="EXPLORATORY", date_start=str(days[0]), date_end=str(days[-1]), sessions=len(days),
                timezone="Asia/Kolkata", dependencies=dict(python=platform.python_version(), numpy=np.__version__,
                                                            pandas=pd.__version__),
                inputs=manifest, included=ranges, excluded=excluded,
                training_fixed=selected,
                training_scores={name: dict(closed=len(values), symbols=len(trained_symbols[name]),
                                            avg_net_r=float(np.mean(values))) for name, values in sorted(pooled.items())},
                benchmark=performance(benchmark[1:], benchmark[0]), results=results), ledgers


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bars", type=Path, help="Trusted local frozen daily bars cache")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    summary, ledger = comparison(args.bars)
    args.output.write_text(json.dumps(summary, indent=2, allow_nan=False) + "\n")
    args.output.with_suffix(".ledger.json").write_text(json.dumps(ledger, separators=(",", ":"), allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
