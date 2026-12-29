"""Offline two-stock study. Run with python -m lab.opportunity_study ../audit-work/data."""
import argparse
import csv
import json
import sys
from pathlib import Path

import pandas as pd

from . import audit_walk as audit, bars, opportunities as opp


def evaluate(days, prices, signals, limit, split, slip=0, *, mode="withdraw"):
    book = opp.account(mode)
    initial = start = book["initial"]
    peak = index = 1
    drawdown = missing = hits = 0
    months = []
    for i, day in enumerate(days):
        syms = set(book["held"]) | {r["sym"] for r in book["pending"]}
        candles = {s: prices[s][day] for s in syms if day in prices[s]}
        missing += len(syms) - len(candles)
        prior = book["equity"]
        opp.advance(book, day, candles, limit, slip)
        index *= book["equity"] / prior
        peak = max(peak, index)
        drawdown = min(drawdown, index / peak - 1)
        assert book["cash"] >= 0 and len(book["held"]) <= 2
        unrealized = sum(round(p["qty"] * p["mark"], 2) - p["debit"] for p in book["held"].values())
        assert abs(book["equity"] + book["withdrawn"] - initial - book["realized"] - unrealized) < .05
        if i == len(days)-1 or days[i+1].month != day.month:
            months.append(round(book["equity"] - start, 2))
            hits += opp.settle(book) >= 20000
            start = book["equity"]
        book["pending"] = opp.plan(book, signals.get(day, []), split)
    assert abs(sum(months) - book["withdrawn"] - book["equity"] + initial) < .01
    if mode == "compound":
        assert book["withdrawn"] == 0 and abs(book["max_drawdown"] + drawdown) < 1e-8
        return dict(initial=initial, ending=book["equity"], profit=round(sum(months), 2),
                    drawdown=round(drawdown*100, 2), worst=min(months), best=max(months),
                    losses=sum(x < 0 for x in months), flat=months.count(0),
                    gains20k=sum(x >= 20000 for x in months), missing=missing)
    return dict(avg=round(sum(months)/len(months), 2), worst=min(months), best=max(months),
                drawdown=round(drawdown*100, 2), losses=sum(x < 0 for x in months),
                gains20k=sum(x >= 20000 for x in months), payouts20k=hits,
                exits=len(book["exits"]), missing=missing, withdrawn=book["withdrawn"])


def study(root, *, compound=False):
    directory = root / "bars" / "1d"
    close = audit.load(directory / "NIFTY.pkl", index=True).close
    nifty = pd.DataFrame(dict(c=close.values, sma200=close.rolling(200).mean().values,
                               roc63=close.pct_change(63).values * 100), index=close.index.date)
    frames, prices = {}, {}
    for path in sorted(directory.glob("*.pkl")):
        if path.stem in bars.INDICES:
            continue
        df = audit.load(path)
        df = df[pd.Index(df.index.date).isin(nifty.index)]
        if len(df) >= 262:
            frames[path.stem] = df
            prices[path.stem] = dict(zip(df.index.date, df[audit.COLUMNS[:4]].to_numpy()))
    groups = json.loads((root / "classification.json").read_text())
    sectors = {s: x["sector"] for s, x in groups.items() if x.get("sector")}
    signals = opp.signals(nifty, frames, sectors, rules=(opp.BREAKOUT,) if compound else opp.RULES)
    if compound:
        rows = signals[opp.BREAKOUT]
        for start, end in (("2023-01", "2024-12"), ("2025-01", "2026-11"), ("2023-01", "2026-11")):
            days = [d for d in nifty.index if start <= str(d)[:7] <= end]
            for split in (50, 70):
                stats = evaluate(days, prices, rows, opp.LIMIT, split, mode="compound")
                stress = evaluate(days, prices, rows, opp.LIMIT, split, .001, mode="compound")
                yield dict(start=start, end=end, rule=opp.BREAKOUT, sessions=opp.LIMIT,
                           first_pct=split, **stats, stress_ending=stress["ending"])
        return
    for year in (2023, 2025):
        days = [d for d in nifty.index if year <= d.year <= year+1 and str(d) < "2026-12-01"]
        for rule, rows in signals.items():
            for limit in (3, 5, 10, 20):
                for split in (50, 70):
                    stats = evaluate(days, prices, rows, limit, split)
                    stress = evaluate(days, prices, rows, limit, split, .001)
                    yield dict(start=year, rule=rule, sessions=limit, first_pct=split,
                               **stats, stress_avg=stress["avg"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path)
    parser.add_argument("--compound", action="store_true", help="Replay the ₹3 lakh reinvestment plan")
    args = parser.parse_args()
    rows = list(study(args.data, compound=args.compound))
    writer = csv.DictWriter(sys.stdout, fieldnames=rows[0], lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
