"""Regression checks for the daily screen and offline comparison."""

import json
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

from lab import swing, swing_breadth as rule, swing_challenge as study


class BreadthScreenTests(unittest.TestCase):
    def features(self):
        n = 270
        return dict(
            n=n,
            c=np.full(n, 100.0),
            sma5=np.full(n, 101.0),
            atr=np.full(n, 2.0),
            chg=np.zeros(n),
            mkt_up=np.ones(n, bool),
            rsi2=np.full(n, 9.0),
            rs63=np.full(n, 5.0),
        )

    def test_volatility_history_trend_and_oversold_filters(self):
        f = self.features()
        self.assertEqual(np.flatnonzero(rule.dip(f)).tolist(), list(range(260, 270)))
        self.assertEqual(
            rule.observe("ABC", f), (False, dict(symbol="ABC", close=100.0, rsi=9.0, atr=2.0, rs=5.0))
        )
        for field, value in [
            ("atr", 1.49),
            ("atr", 6.01),
            ("rsi2", 10),
            ("mkt_up", False),
            ("rs63", np.nan),
        ]:
            with self.subTest(field=field, value=value):
                f = self.features()
                f[field][-1] = value
                self.assertIsNone(rule.observe("ABC", f)[1])
                self.assertTrue(rule.dip(f)[-2])

    def test_large_change_excludes_exactly_six_closes(self):
        f = self.features()
        f["chg"][262] = -35.01
        self.assertEqual(np.flatnonzero(rule.dip(f)).tolist(), [260, 261, 268, 269])

    def test_chart_replay_respects_breadth_next_open_and_pending_state(self):
        f = self.features()
        dates = pd.bdate_range("2024-01-01", periods=f["n"]).date
        f.update(date=dates, o=f["c"].copy(), h=f["c"] + 1, l=f["c"] - 1)
        f["o"][261], f["h"][261], f["l"][261] = 105, 107, 104
        calendar = dict(zip(dates, dates[1:]))
        calendar[dates[263]] = dates[265]  # No fill on a stock bar outside the next market session.
        readings = np.full(len(dates), 0.10)
        readings[[260, 263, 269]] = 0.09
        closed = (260, 101, 105, 4, 261, 107, "target", 107)
        self.assertEqual(list(rule.replay(f, readings, calendar)), [closed])
        self.assertEqual(list(rule.replay(f, readings, calendar, pending=True)),
                         [closed, (269, 96, 100, 4, 269, 100, "signal", 102)])

    def test_requires_broad_coverage_and_strict_threshold_even_when_market_is_up(self):
        rows = [(False, dict(symbol=f"S{i:03d}", rs=i // 2)) for i in range(200)]

        def scan(n, up=True, full=True, count=200):
            return rule.screen(
                "2022-03-01", [(i < n, row) for i, (_, row) in enumerate(rows[:count])], up, full_market=full
            )

        for result in (
            scan(20),
            scan(19, up=False),
            scan(19, full=False),
            scan(0, count=199),
            scan(0, count=0),
        ):
            self.assertFalse(result["enabled"])
            self.assertEqual(result["rows"], [])
        active = scan(19)
        self.assertEqual(active["qualifying"], 200)
        self.assertEqual(len(active["rows"]), 10)
        self.assertEqual([r["symbol"] for r in active["rows"][:3]], ["S198", "S199", "S196"])

    def test_historical_breadth_excludes_ineligible_stocks_and_future_prices(self):
        dates = pd.bdate_range("2020-01-01", periods=262)
        falling = pd.DataFrame(dict(close=np.arange(300, 38, -1), eligible=True), index=dates)
        rising = falling.copy()
        rising["close"] = 400 - falling.close
        rising.loc[dates[-1], "eligible"] = False
        with patch.object(rule, "MIN_STOCKS", 2):
            result = study.breadth({"A": falling, "B": rising})
            self.assertTrue(pd.isna(result.iloc[259]))
            self.assertEqual(result.iloc[260], 0.5)
            self.assertTrue(pd.isna(result.iloc[261]))


class SwingReplayTests(unittest.TestCase):
    def test_next_open_uses_signal_atr_and_stop_wins_ambiguous_bar(self):
        f = dict(n=3, o=[70, 100, 100], l=[70, 94, 99], h=[75, 105, 101], c=[70, 102, 102], atr=[2, 8, 1])
        trades = list(study.replay(f, [True, False, True], 1, 2))
        self.assertEqual(trades, [(0, 1, 1, 100, 96, 102, 96, "stop")])

    def test_gap_time_limit_and_incomplete_positions(self):
        f = dict(n=2, o=[100, 89], l=[99, 88], h=[101, 111], c=[100, 100])
        self.assertEqual(study.bracket(f, 0, 95, 105), (1, 89, "gap_stop"))
        f["o"][1] = 110
        self.assertEqual(study.bracket(f, 0, 95, 105), (1, 110, "target"))
        self.assertEqual(study.bracket(f, 0, 80, 120), (1, 100, "open"))
        self.assertEqual(study.bracket(f, 0, 80, 120, 2), (1, 100, "time"))

    def test_rank_once_at_entry_no_exit_cash_recycling_and_no_open_wins(self):
        marks = pd.DataFrame({"A": [100, 105, 110], "B": [110, 110, 110]}, index=[1, 2, 3])

        def order(symbol, day, last, rs, why="target"):
            return dict(
                symbol=symbol,
                entry_day=day,
                last_day=last,
                rs=rs,
                reason=why,
                entry=100.0,
                fill=110.0,
                net=9.65,
                stress=9.45,
            )

        group = pd.DataFrame(
            [order("B", 1, 1, 2), order("A", 1, 2, 3), order("B", 2, 2, 3), order("B", 3, 3, 5, "open")]
        )
        stats, closed, ledger = study.allocate(group, marks, slots=1, initial=10000)
        self.assertEqual(closed.symbol.tolist(), ["A"])
        self.assertEqual(closed.quantity.tolist(), [99])
        self.assertAlmostEqual(closed.debit.iloc[0], 9950.70)
        self.assertAlmostEqual(ledger.equity.iloc[1], 10939.30)
        self.assertEqual(ledger.held.tolist(), [1, 0, 1])
        self.assertEqual((stats["trades"], stats["wins"], stats["open_trades"]), (1, 1, 1))
        self.assertGreaterEqual(ledger.cash.min(), 0)

    def test_dashboard_covers_each_existing_rule_in_both_comparisons(self):
        data = json.loads((Path(__file__).resolve().parents[1] / "web/swing-study.json").read_text())
        entries = [(x["rule"], x["mode"]) for x in data["rows"]]
        expected = [(s, m) for s in swing.STRATS for m in (study.COMPARE, study.ORIGINAL)]
        self.assertCountEqual(entries, expected + [(rule.NAME, study.COMPARE)])
        self.assertNotIn("rows", data.get("snapshot") or {})
        for row in data["rows"]:
            self.assertLessEqual(row["dates"], row["trades"])
            self.assertAlmostEqual(row["win_pct"], 100 * row["wins"] / row["trades"], places=4)
