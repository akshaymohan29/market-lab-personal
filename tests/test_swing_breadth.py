"""Regression checks for the daily screen and offline comparison."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

from lab import swing, swing_breadth as rule, swing_challenge as study, swing_live as live


class BreadthScreenTests(unittest.TestCase):
    def features(self, n=270):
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
        self.assertEqual(list(rule.replay(f, readings, calendar, rule.ATR_EXIT)), [closed])
        self.assertEqual(list(rule.replay(f, readings, calendar, rule.ATR_EXIT, pending=True)),
                         [closed, (269, 96, 100, 4, 269, 100, "signal", 102)])
        self.assertEqual(list(rule.replay(f, readings, calendar, pending=True)),
                         [(260, 101, 105, 4, 262, 100, "gap_stop", 116.025),
                          (269, 96, 100, 4, 269, 100, "signal", 110.5)])

    def test_net_goal_default_matches_study_and_chart_including_session_30(self):
        f = self.features(352)
        idx = pd.bdate_range("2023-01-02", periods=f["n"], tz="Asia/Kolkata")
        f.update(date=idx.date, o=f["c"].copy(), h=f["c"] + 2, l=f["c"] - 1)
        calendar = dict(zip(idx.date, idx.date[1:]))
        readings = np.full(len(idx), 0.5)
        readings[[260, 265, 290, 320, 350, 351]] = 0.09
        f["c"][290] = 101.35  # Small profit at the time exit.
        f["h"][320] = 110.5   # Target on session 30.
        f["h"][321], f["l"][321] = 112, 95  # Ambiguous, assume stop first.
        f["h"][351] = 110  # Exact price run, still open under the default.
        breadth = (readings, calendar, True)
        self.assertEqual(live.catalog()["default_exits"][rule.NAME], rule.EXIT)
        chart = live._stock_replay("ABC", pd.DataFrame(index=idx), f, rule.NAME, rule.EXIT, False, breadth=breadth)
        trades = chart["trades"]
        self.assertEqual([t["reason"] for t in trades], ["time", "target", "stop", "open"])
        self.assertEqual([t["days"] for t in trades], [30, 30, 1, 1])
        self.assertEqual([t.get("goal_met") for t in trades], [False, True, False, None])
        self.assertEqual(trades[-1]["sessions_left"], 29)
        summary = chart["summary"]
        self.assertEqual((summary["n"], summary["wins"], summary["profitable"], summary["win"]), (3, 1, 2, 33.3))
        with patch.object(swing, "STRATS", {}):
            ranked = live._rank(f, breadth=breadth)
        self.assertEqual(ranked[0]["win"], summary["win"])
        self.assertEqual(ranked[0]["avgR"], summary["avgR"])
        offline = list(study.replay(f, readings < rule.MAX_BREADTH))
        self.assertEqual([(t[-2], t[-1]) for t in offline], [(t["p_out"], t["reason"]) for t in trades])
        price = live._stock_replay("ABC", pd.DataFrame(index=idx), f, rule.NAME, rule.PRICE_EXIT, False, breadth=breadth)
        self.assertEqual(price["summary"]["price_runs"], 2)
        self.assertEqual(price["summary"]["wins"], 0)
        self.assertEqual(price["trades"][-2]["pct"], 9.66)
        self.assertEqual(price["trades"][-1]["status"], "SIGNAL")

    def test_score_uses_unrounded_net_and_keeps_standard_rules_unchanged(self):
        self.assertFalse(live._win(rule.NAME, .099999, 5))
        self.assertTrue(live._win(rule.NAME, .10, 30))
        self.assertFalse(live._win(rule.NAME, .15, 31))
        self.assertTrue(live._win("Bull flag", .01, 40))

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


class RecentComparisonTests(unittest.TestCase):
    def test_six_calendar_months_uses_whole_account_equity_and_nearest_prior_close(self):
        ledger = pd.DataFrame(dict(
            day=pd.to_datetime(["2024-01-30", "2024-01-31", "2024-02-01",
                                "2024-07-31", "2024-08-01", "2024-08-02"]),
            equity=[100., 100., 125., 200., 150., 150.],
            entries=[0, 0, 1, 1, 0, 0], held=[0, 0, 1, 1, 0, 0],
        ))
        scores = study.six_month_scores(ledger)
        self.assertEqual((scores["windows"], scores["doubled"]), (3, 1))
        self.assertEqual(scores["best"]["return_pct"], 100)
        self.assertEqual(scores["best"]["start"], "2024-01-31")
        self.assertEqual(scores["latest"]["start"], "2024-02-01")
        self.assertEqual(scores["latest"]["end"], "2024-08-02")
        self.assertEqual(scores["latest"]["return_pct"], 20)
        self.assertEqual(scores["median_pct"], 20)
        self.assertEqual(scores["latest"]["max_drawdown_pct"], -25)
        self.assertEqual(scores["latest"]["entry_days"], 1)
        self.assertEqual(scores["latest"]["cash_only_days"], 2)
        self.assertEqual(scores["latest"]["sessions"], 3)
        short = study.six_month_scores(ledger.iloc[:3])
        self.assertEqual(short["windows"], 0)
        self.assertIsNone(short["latest"])
        ledger["equity"] = 100.
        ledger["entries"] = ledger["held"] = 0
        flat = study.six_month_scores(ledger)
        self.assertEqual((flat["windows"], flat["doubled"], flat["median_pct"]), (3, 0, 0))
        self.assertEqual(flat["latest"]["return_pct"], 0)
        self.assertEqual(flat["latest"]["cash_only_days"], flat["latest"]["sessions"])

    def test_year_end_carries_equity_and_scores_only_completed_exits(self):
        days = pd.to_datetime(["2024-12-31", "2025-01-02", "2025-12-31", "2026-01-02"]).date
        ledger = pd.DataFrame(dict(day=days, equity=[110, 99, 121, 121], entries=[1, 0, 0, 0], held=[1, 1, 0, 0]))
        trades = pd.DataFrame([dict(entry_day=days[0], last_day=days[2], net=21., sessions=3)])
        scores = study.period_scores(trades, ledger, initial=100)
        self.assertEqual(scores["2024"]["open_trades"], 1)
        self.assertEqual(scores["2024"]["trades"], 0)
        self.assertEqual(scores["2024"]["dates"], 1)
        self.assertEqual(scores["2025"]["dates"], 0)
        self.assertEqual(scores["2025"]["wins"], 1)
        self.assertEqual(scores["2025"]["return_pct"], 10)
        self.assertEqual(scores["2025"]["max_drawdown_pct"], -10)
        self.assertEqual(scores["2025"]["pnl"], 11)
        self.assertEqual(scores["2026"]["pnl"], 0)
        self.assertIsNone(scores["2026"]["avg_net"])
        self.assertEqual(scores["all"]["return_pct"], 21)
        self.assertEqual(scores["all"]["last_entry"], "2024-12-31")
        self.assertEqual(scores["all"]["last_exit"], "2025-12-31")

    def test_recent_dashboard_has_all_rules_for_each_year_and_reconciles_to_the_total(self):
        data = json.loads(study.RECENT.read_text())
        rows = data["rows"]
        latest = data["through"][:4]
        for mode in (study.COMPARE, study.ORIGINAL):
            self.assertCountEqual([r["rule"] for r in rows if r["mode"] == mode or r["rule"] == rule.NAME],
                                  [*swing.STRATS, rule.NAME])
        for row in rows:
            window = row["six_month"]
            self.assertEqual(window["latest"]["end"], data["through"])
            self.assertAlmostEqual(
                window["latest"]["return_pct"],
                (window["latest"]["ending"] / window["latest"]["opening"] - 1) * 100, places=4)
            self.assertGreaterEqual(window["best"]["return_pct"], window["median_pct"])
            self.assertLessEqual(window["worst"]["return_pct"], window["median_pct"])
            self.assertEqual(window["best"]["return_pct"] >= 100, window["doubled"] > 0)
            periods = row["periods"]
            self.assertIn(latest, periods)
            years = [v for k, v in periods.items() if k != "all"]
            for key in ("wins", "trades", "dates", "pnl"):
                self.assertAlmostEqual(sum(y[key] for y in years), periods["all"][key], places=2)
            growth = np.prod([1 + y["return_pct"] / 100 for y in years])
            self.assertAlmostEqual(100 * (growth - 1), periods["all"]["return_pct"], delta=.002)

    def test_published_simulations_match_each_period_and_net_after_costs(self):
        data = json.loads(study.RECENT.read_text())
        self.assertEqual(data["exit_label"], rule.EXIT_LABELS[rule.EXIT])
        own = next(row for row in data["rows"] if row["rule"] == rule.NAME)
        fills = own["simulations"]
        self.assertEqual(len({(t["symbol"], t["bought"]) for t in fills}), len(fills))
        self.assertEqual([t["sold"] for t in fills], sorted((t["sold"] for t in fills), reverse=True))
        for trade in fills:
            net = trade["pnl"] / trade["debit"] * 100
            self.assertGreater(trade["quantity"], 0)
            self.assertLess(trade["signal"], trade["bought"])
            self.assertLess(trade["stop"], trade["entry"])
            self.assertEqual(np.sign(trade["net_r"]), np.sign(trade["pnl"]))
            self.assertAlmostEqual(trade["net_pct"], net)
            self.assertLessEqual(trade["sessions"], 30)
            self.assertNotIn(trade["reason"], ("open", "signal"))
            self.assertEqual(trade["goal_met"], net >= 10)
        for year, stats in own["periods"].items():
            closed = [t for t in fills if year == "all" or t["sold"].startswith(year)]
            self.assertEqual(stats["trades"], len(closed))
            self.assertEqual(stats["wins"], sum(t["goal_met"] for t in closed))

    def test_comparison_requires_10_percent_and_at_most_30_sessions_on_each_trade(self):
        day = pd.Timestamp("2026-02-01").date()
        ledger = pd.DataFrame([dict(day=day, equity=110, entries=0, held=0)])
        trades = pd.DataFrame([dict(last_day=day, net=net, sessions=sessions)
                               for net, sessions in [(10, 30), (9.9999, 2), (12, 31), (-1, 2)]])
        scores = study.period_scores(trades, ledger, initial=100)
        self.assertEqual((scores["all"]["wins"], scores["all"]["trades"]), (1, 4))

    def test_only_new_full_scan_replaces_report_and_failure_keeps_previous(self):
        bundled = json.loads(study.RECENT.read_text())
        with tempfile.TemporaryDirectory() as folder, patch.object(study, "REPORTS", Path(folder)), \
             patch.object(study, "RECENT", Path(folder) / "base.json"), patch.object(study, "results") as calculate:
            day = bundled["through"][:4] + "-02-02"
            study.RECENT.write_text(json.dumps({**bundled, "through": day}))
            study.refresh_recent(dict(session=day, ready=True))
            next_day = day[:4] + "-02-03"
            study.refresh_recent(dict(session=next_day, ready=False))
            calculate.assert_not_called()
            scan = dict(session=next_day, ready=True)
            calculate.return_value = (None, None, None, scan)
            with patch.object(study, "portfolios"):
                with self.assertRaises(ValueError):
                    study.refresh_recent(scan)
            self.assertEqual(study.recent_report()["through"], day)
            with patch.object(study, "portfolios", side_effect=lambda *args, recent: recent.extend(bundled["rows"])):
                study.refresh_recent(scan)
            self.assertEqual(study.recent_report()["through"], next_day)
            (Path(folder) / "recent.json").write_text("{")
            self.assertEqual(study.recent_report()["through"], day)


class SwingReplayTests(unittest.TestCase):
    def test_next_open_uses_signal_atr_and_stop_wins_ambiguous_bar(self):
        f = dict(n=3, o=[70, 100, 100], l=[70, 94, 99], h=[75, 105, 101], c=[70, 102, 102], atr=[2, 8, 1])
        trades = list(study.replay(f, [True, False, True], rule.ATR_EXIT))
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
        self.assertEqual((stats["trades"], stats["wins"], stats["open_trades"]), (1, 0, 1))
        self.assertEqual((stats["price_runs"], stats["profitable"]), (1, 1))
        self.assertGreaterEqual(ledger.cash.min(), 0)

    def test_dashboard_covers_each_existing_rule_in_both_comparisons(self):
        data = json.loads((Path(__file__).resolve().parents[1] / "web/swing-study.json").read_text())
        entries = [(x["rule"], x["mode"]) for x in data["rows"]]
        expected = [(s, m) for s in swing.STRATS for m in (study.COMPARE, study.ORIGINAL)]
        self.assertCountEqual(entries, expected + [(rule.NAME, study.COMPARE)])
        self.assertNotIn("rows", data.get("snapshot") or {})
        self.assertEqual(data["exit"], rule.EXIT)
        for variant in [data["overall"], *data["variants"].values()]:
            self.assertEqual(variant["wins"], sum(x["wins"] for x in variant["periods"]))
            self.assertEqual(variant["trades"], sum(x["trades"] for x in variant["periods"]))
            self.assertLessEqual(variant["wins"], variant["price_runs"])
            self.assertLessEqual(variant["wins"], variant["profitable"])
        for row in data["rows"]:
            self.assertLessEqual(row["dates"], row["trades"])
            self.assertAlmostEqual(row["win_pct"], 100 * row["wins"] / row["trades"], places=4)
