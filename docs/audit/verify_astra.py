"""Compare local walk-forward ledgers and test decision timing on a hand-built series."""
import json
import sys
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from lab import audit_walk


def paisa(amount):
    return int((amount * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def verify_ledger(rows, stress):
    errors = []
    factor = 2 if stress else 1
    for trade in rows["trades"]:
        principal = Decimal(str(trade["entry"])) * trade["quantity"]
        taxes = principal * Decimal("0.00215")
        exchange = principal * Decimal("0.0000614") * Decimal("1.18")
        dp = Decimal("15.93") * Decimal("1.18")
        fee = (taxes + exchange + dp) * factor + principal / 1000
        proceeds = Decimal(str(trade["fill"])) * trade["quantity"]
        expected = paisa(principal), paisa(principal) + paisa(fee), paisa(proceeds)
        actual = tuple(trade[k] for k in ("principal", "debit", "credit"))
        if expected != actual:
            errors.append((trade["symbol"], trade["opened"], expected, actual))
        assert trade["credit"] - trade["debit"] == trade["net"]
    assert all(cash + held == eq and cash >= 0 for day, eq, cash, held in rows["daily"])
    return errors


def identities(rows):
    keys = ("symbol", "rule", "opened", "closed", "reason", "quantity")
    return [tuple(t[k] for k in keys) for t in rows["trades"]]


def check_prefixes(directory):
    index = audit_walk.load(directory / "NIFTY.pkl", index=True).close
    nifty = pd.DataFrame(dict(c=index.values, sma200=index.rolling(200).mean().values,
                              roc63=index.pct_change(63).values * 100), index=index.index.date)
    days = [day for day in nifty.index if audit_walk.FIRST <= day <= audit_walk.LAST]
    next_days = dict(zip(days, days[1:]))
    count = 0
    for symbol in ("IGIL", "GROWW", "STLTECH", "SONACOMS", "RELIANCE", "TCS"):
        stock = audit_walk.load(directory / (symbol + ".pkl"))
        stock = stock.loc[np.isin(stock.index.date, nifty.index)]
        complete = audit_walk.symbol_events(symbol, stock, nifty, next_days)
        for cutoff in ("2025-06-30", "2025-12-31", "2026-06-30", "2026-12-10"):
            limit = pd.Timestamp(cutoff).date()
            prefix = stock.loc[stock.index.date <= limit]
            if len(prefix) < 262:
                print(symbol, cutoff, "insufficient history", len(prefix))
                continue
            # Include decisions made on the last observed day for the next open.
            calendar = {day: following for day, following in next_days.items() if day <= limit}
            partial = audit_walk.symbol_events(symbol, prefix, nifty.loc[:limit], calendar)
            assert complete[0] == partial[0]
            for orders, observed in zip(complete[1:], partial[1:]):
                assert {d: orders[d] for d in calendar.values() if d in orders} == observed
                count += 1
    print(count, "exact order comparisons")


def check_timing():
    # Volume flags signal days for a single fixture rule. ₹100 entry, ₹90
    # stop and ₹130 target. The third entry straddles the training cutoff
    # in signal time, closing only on the second evaluation session.
    warm = pd.bdate_range(end="2024-12-31", periods=265, tz="Asia/Kolkata")
    days = pd.bdate_range("2025-01-01", periods=6, tz="Asia/Kolkata")
    index = warm.append(days)
    frame = pd.DataFrame(dict(open=100., high=101., low=99., close=100., volume=100), index=index)
    frame.iloc[[260, 262, 264, 267], 4] = 200
    frame.iloc[[261, 263, 266], 1] = 131
    nifty = pd.DataFrame(dict(c=101., sma200=100., roc63=0.), index=index.date)
    calendar = dict(zip(days.date, days.date[1:]))

    def trigger(f):
        return f["v"] > 150, np.full(f["n"], 90.)

    with patch.object(audit_walk.swing, "STRATS", {"Fixture": (trigger, "trend")}):
        for outcome in ("removed", "stop", "target"):
            candles = frame.copy()
            if outcome == "removed":
                candles = candles.iloc[:-1]
            elif outcome == "stop":
                candles.iloc[-1, 2] = 89
            else:
                candles.iloc[-1, 1] = 131
            train, _, best, picks = audit_walk.symbol_events("ASTRA", candles, nifty, calendar)
            assert len(train["Fixture"]) == 2
            assert list(best) == [days.date[3]]  # Jan 3 close -> Jan 6 open
            assert list(picks) == [days.date[4]]  # Jan 6 ranked open -> Jan 7 open
            assert len(picks[days.date[4]]) == 1
            print(outcome, "training closures", len(train["Fixture"]), "best", list(best), "Top 2", list(picks))


if __name__ == "__main__":
    check_timing()
    check_prefixes(Path(sys.argv[1]) / "1d")
    old, new = (json.loads(Path(path).read_text()) for path in sys.argv[2:])
    for policy, scenarios in old.items():
        for scenario, rows in scenarios.items():
            revised = new[policy][scenario]
            issues = [verify_ledger(version, scenario == "stress") for version in (rows, revised)]
            assert identities(rows) == identities(revised)
            change = revised["daily"][-1][1] - rows["daily"][-1][1]
            print(policy, scenario, len(revised["trades"]), "mismatches", list(map(len, issues)),
                  "ending equity change in paisa", change)
            if any(issues):
                print(issues)
            assert not issues[1]
