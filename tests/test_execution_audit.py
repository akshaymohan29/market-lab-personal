import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

from lab import engine, live, report
from lab import swing, swing_an, swing_live, swing_pf


def intraday(mins, *, side=1):
    mins = np.asarray(mins)
    n = len(mins)
    ts = pd.Timestamp("2026-12-10", tz="Asia/Kolkata").timestamp() + 60 * mins
    return {"mins": mins, "day": np.zeros(n, dtype=int), "n": n, "tf": 5,
            "side": side, "ts": ts.astype(int), "o": np.full(n, side * 100.),
            "h": np.full(n, side * 100. + 1), "l": np.full(n, side * 100. - 1),
            "c": np.full(n, side * 100.), "atr": np.ones(n), "vwap": np.full(n, side * 100. - 1),
            "ema21": np.ones(n), "ema50": np.zeros(n), "dup": np.ones(n, bool),
            "ix_up": np.ones(n, bool), **{k: np.zeros(n) for k in engine.CTX}}


class IntradayExecutionTest(unittest.TestCase):
    def test_entry_window_uses_fill_time_and_rejects_overnight_entries(self):
        f = intraday([865, 870, 875, 910, 555, 560])
        f["day"][4:] = 1
        eligible, exits = engine.windows(f)
        np.testing.assert_array_equal(eligible, [True, False, False, False, True, True])
        np.testing.assert_array_equal(exits, [3, 5])

    def test_gap_through_stop_is_shared_across_exit_modes(self):
        f = intraday([560, 565])
        f["o"][1], f["h"][1], f["l"][1] = 92, 114, 88
        results = engine.follow(f, 0, 95, 100, 5, 1)
        for mode in engine.MODES:
            with self.subTest(mode=mode):
                result = engine.walk(f, 0, 95, 100, 5, 1, mode)
                self.assertEqual((result.bar, result.price), (1, 92))
                self.assertAlmostEqual(results[mode], -1.6)
        self.assertAlmostEqual(results["mfe"], 0.2)

    def test_break_even_gap_preserves_the_scaled_leg(self):
        f = intraday([560, 565])
        f["h"][0], f["l"][0] = 106, 100.5
        f["o"][1], f["l"][1] = 97, 96
        result = engine.walk(f, 0, 95, 100, 5, 1, "scale")
        self.assertEqual((result.price, result.reason), (97, "break-even stop"))
        self.assertAlmostEqual(result.gross, 0.2)

    def test_live_and_engine_share_cost_gate_and_exit_result(self):
        def rule(f):
            return (f["mins"] == 865) & (f["side"] == 1), np.full(f["n"], 95.)

        f, fm = (intraday([865, 870, 875, 910], side=side) for side in (1, -1))
        f["o"][2], f["l"][2] = 93, 92
        with patch.dict(live.STRATEGIES, {"test": rule}), patch.object(live, "_features", return_value=(f, fm)):
            for cost, n in ((0.01, 1), (0.01001, 0)):
                with self.subTest(cost=cost), patch.object(live, "cost_frac", return_value=cost):
                    hist = engine.run_symbol("NIFTY", f, fm, cost, ("I",), {"test": rule})
                    chart = live.chart_trades("NIFTY", strat="test", trend="I", exit_mode="rr3")["trades"]
                    self.assertEqual((len(hist), len(chart)), (n, n))
                    if n:
                        self.assertEqual(chart[0]["p_out"], 93)
                        self.assertEqual(chart[0]["R"], round(hist[0]["rr3"] - hist[0]["cost_r"], 2))

    def test_partial_last_session_is_marked_live_and_skipped_in_research(self):
        def rule(f):
            return (f["mins"] == 560) & (f["side"] == 1), np.full(f["n"], 95.)

        f, fm = (intraday([560, 565], side=side) for side in (1, -1))
        self.assertEqual(engine.run_symbol("NIFTY", f, fm, 0, ("I",), {"test": rule}), [])
        with patch.dict(live.STRATEGIES, {"test": rule}), patch.object(live, "_features", return_value=(f, fm)), \
             patch.object(live.time, "time", return_value=int(f["ts"][-1]) + 300):
            chart = live.chart_trades("NIFTY", strat="test", trend="I")
        self.assertEqual(chart["trades"][0]["status"], "OPEN")
        self.assertEqual(chart["summary"]["n"], 0)

    def test_yahoo_partial_bar_is_removed_before_memoization(self):
        now = pd.Timestamp("2026-12-10 10:06", tz="Asia/Kolkata")
        idx = pd.date_range(end="2026-12-10 10:05", periods=2, freq="5min", tz="Asia/Kolkata")
        quote = {k: [100, 101] for k in ("open", "high", "low", "close", "volume")}
        response = {"chart": {"result": [{"timestamp": [int(x.timestamp()) for x in idx], "indicators": {"quote": [quote]}}]}}
        with patch.object(live, "_CACHE", {}), patch.object(live.M, "now_ist", return_value=now), \
             patch.object(live.M, "get_json", return_value=response) as fetch, patch.object(live.B, "load", return_value=None):
            self.assertEqual(list(live.bars("NIFTY", "5m").index), [idx[0]])
            self.assertEqual(list(live.bars("NIFTY", "5m").index), [idx[0]])
            fetch.assert_called_once()

    def test_journal_preserves_legacy_rows_and_labels_replays(self):
        now = pd.Timestamp("2026-12-10 11:00", tz="Asia/Kolkata")
        entry = int(now.timestamp()) - 300
        old = {"sym": "NIFTY", "t_in": entry - 86400, "side": 1, "status": "CLOSED", "R": 1}
        opened = {"t_in": entry, "side": 1, "status": "OPEN"}
        closed = {**opened, "status": "CLOSED", "R": -1.3}
        pending = {**opened, "t_in": entry + 300, "status": "SIGNAL"}
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "journal.json"
            p.write_text(json.dumps({"trades": [old]}))
            with patch.object(live, "JOURNAL", p), patch.object(live, "PAPER_SYMS", ["NIFTY"]), \
                 patch.object(live.M, "now_ist", return_value=now), \
                 patch.object(live, "chart_trades", side_effect=[{"trades": [opened, pending]}, {"trades": [closed]}]):
                first = live.paper_tick()["trades"]
                second = live.paper_tick()["trades"]
            self.assertEqual(len(first), 2)
            self.assertEqual(second[0], {**old, "evidence": "retrospective"})
            self.assertEqual(second[1]["status"], "CLOSED")
            self.assertEqual(second[1]["evidence"], "retrospective")
            self.assertEqual(second[1]["logged"], first[1]["logged"])

    def test_report_handles_empty_hourly_candidate_and_counts_cost_boundary(self):
        row = {"sym": "NIFTY", "strat": "ORB 15m", "trend": "I", "mins": 600,
               "ts": 1796887200, "rr2": 0, "rr3": -1, "trail": 0, "cost_r": engine.MAX_COST_R}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            t = pd.DataFrame([row])
            t.to_pickle(root / "trades_5m.pkl")
            t.iloc[:0].to_pickle(root / "trades_60m.pkl")
            with patch.object(report.B, "ROOT", root / "bars"), patch.object(report, "OUT", root / "summary.json"):
                result = report.build()
                self.assertEqual(json.loads(report.OUT.read_text())["data"]["trades_60m"], 0)
        self.assertEqual(result["candidate"]["m5"]["stats"]["n"], 1)
        self.assertEqual(result["candidate"]["m5"]["maxDD_R"], 1.2)
        self.assertIsNone(result["candidate"]["h60"]["gross"])


def swing_row(sym, d_in, d_out, gross=0, *, reason="time", rs=10):
    return {"sym": sym, "d_in": d_in, "d_out": d_out, "gross": gross, "net": gross - swing.COST * 100,
            "strat": swing.PORTFOLIO_RULE[0], "exit": swing.PORTFOLIO_RULE[1], "reason": reason,
            "rs63": rs, "risk": 5., "val_cr": 20., "mkt_up": True, "days": 1, "R": gross / 5}


class SwingExecutionTest(unittest.TestCase):
    def test_open_marks_stay_in_equity_and_sizing_uses_open(self):
        dates = list(pd.date_range("2026-12-08", periods=2).date)
        opens = pd.DataFrame({"A": [100., 60.], "B": [10., 10.]}, index=dates)
        closes = pd.DataFrame({"A": [100., 150.], "B": [10., 10.]}, index=dates)
        trades = pd.DataFrame([swing_row("A", dates[0], dates[1], 50, reason="open"), swing_row("B", dates[1], dates[1])])
        equity, log = swing_pf.simulate(trades, opens, closes, k=2, capital=1000)
        self.assertEqual(list(log.sym), ["B"])
        self.assertEqual(log.sh.iloc[0], 38)  # 380 principal + 20.02 costs in a 409.955 slot
        self.assertAlmostEqual(equity.iloc[-1], 1159.89)  # 579.91 cash + 600 mark less 20.02 costs

    def test_same_day_exit_proceeds_and_slot_are_unavailable_at_open(self):
        dates = list(pd.date_range("2026-12-08", periods=3).date)
        prices = pd.DataFrame(100., index=dates, columns=["A", "B", "C"])
        trades = pd.DataFrame([swing_row("A", dates[0], dates[1], 100), swing_row("B", dates[1], dates[1]),
                               swing_row("C", dates[2], dates[2])])
        _, log = swing_pf.simulate(trades, prices, prices, k=1, capital=1000)
        self.assertEqual(list(log.sym), ["A", "C"])
        self.assertEqual(list(log.sh), [9, 18])

    def test_same_day_sale_does_not_increase_spending_in_a_free_slot(self):
        dates = list(pd.date_range("2026-12-08", periods=2).date)
        prices = pd.DataFrame(100., index=dates, columns=["A", "B"])
        trades = pd.DataFrame([swing_row("A", dates[0], dates[1], 100), swing_row("B", dates[1], dates[1])])
        _, log = swing_pf.simulate(trades, prices, prices, k=2, capital=1000)
        self.assertEqual(list(log.sh), [4, 4])

    def test_metrics_include_the_first_session_and_first_return_of_a_year(self):
        dates = pd.to_datetime(["2025-12-31", "2026-01-01", "2026-01-02"])
        curve = pd.Series([90., 108., 108.], index=dates)
        result = swing_pf.metrics(curve, initial_equity=100)
        self.assertEqual(result["maxDD%"], -10)
        self.assertEqual(result["years%"], {2025: -10, 2026: 20})

    def test_real_stop_at_last_close_is_distinct_from_an_open_mark(self):
        f = {"o": np.array([100., 100.]), "h": np.array([102., 102.]),
             "l": np.array([99., 90.]), "c": np.array([101., 90.]), "atr": np.ones(2), "n": 2}
        self.assertEqual(swing.follow(f, 0, 90, "rr3_40", details=True), (1, 90., "stop"))
        self.assertEqual(swing.follow(f, 0, 85, "rr3_40", details=True), (1, 90., "open"))
        self.assertEqual(swing.follow(f, 0, 85, "rr3_40"), (1, 90.))
        f["o"][1] = 88
        self.assertEqual(swing.follow(f, 0, 90, "rr3_40", details=True), (1, 88., "gap_stop"))

    def test_portfolio_candidates_ignore_skipped_overlap_and_radar_uses_regime_before_entry(self):
        idx = pd.bdate_range(end="2026-12-10", periods=400, tz="Asia/Kolkata")
        d = pd.DataFrame({"volume": 100}, index=idx)
        vals = np.full(len(d), 100.)
        sig = np.arange(len(d)) >= 395
        f = {"n": len(d), "date": idx.date, "o": vals, "c": vals, "h": vals + 1, "l": vals - 1,
             "atr": np.ones(len(d)), "chg": np.zeros(len(d)), "rs63": vals, "roc126": vals, "vavg": vals,
             "mkt_up": np.arange(len(d)) >= 396}
        strat, mode = swing.PORTFOLIO_RULE
        rule = (lambda _: (sig, vals - 10), "trend")
        with patch.object(swing, "STRATS", {strat: rule}), patch.object(swing, "EXITS", [mode]), \
             patch.object(swing, "features", return_value=f), patch.object(swing.B, "load", return_value=d), \
             patch.object(swing_live, "_load", return_value=d), patch.object(swing_live, "setup_state", return_value=None):
            rows = pd.DataFrame(swing.run_symbol("TEST", None), columns=swing.COLS)
            radar = swing_live.trades_for("TEST", nifty=pd.DataFrame())
        self.assertEqual(list(rows[~rows.portfolio].d_in), [idx[-4].date()])
        self.assertEqual(list(rows[rows.portfolio].d_in), list(idx[-3:].date))
        self.assertEqual([t["status"] for t in radar["trades"]], ["OPEN"])
        self.assertEqual(radar["trades"][0]["t_in"], int(idx[-3].timestamp()))
        self.assertEqual(radar["summary"]["n"], 0)

    def test_training_exit_selection_keeps_worse_holdout_and_excludes_open_marks(self):
        a = swing_row("A", "2024-06-27", "2024-06-28", 3)
        b = swing_row("A", "2024-07-01", "2024-07-03", -5)
        rows = [a, b, {**a, "exit": "time5", "net": 1}, {**b, "exit": "time5", "net": 12},
                {**a, "exit": "time5", "d_out": "2024-07-01", "net": 50},
                {**b, "net": 300, "reason": "open"}]
        ew = pd.Series(1., index=pd.date_range("2024-06-25", "2024-07-05"))
        table, realized = swing_an.table(pd.DataFrame(rows), ew)
        selected = swing_live.leaderboard(table)[a["strat"]]
        self.assertEqual(len(realized), 5)
        self.assertEqual(selected["exit"], "rr3_40")
        self.assertEqual((selected["IS_n"], selected["OOS_n"], selected["n"]), (1, 1, 2))
        self.assertLess(selected["OOS_exc"], 0)

    def test_stock_stats_exclude_censored_outcomes(self):
        row = swing_row("A", "2026-12-08", "2026-12-09", 2)
        trades = pd.DataFrame([row] * 4 + [{**row, "reason": "open", "net": 500}] + [{**row, "sym": "B"}] * 3)
        _, best = swing_live.stock_profile(trades)
        self.assertEqual([r["sym"] for r in best], ["A"])
        self.assertEqual((best[0]["strategy"], best[0]["exit"]), swing.PORTFOLIO_RULE)
        self.assertEqual(best[0]["n"], 4)
        self.assertAlmostEqual(best[0]["avg"], round(row["net"], 2))

    def test_radar_uses_current_setups_and_keeps_marks_for_open_simulations(self):
        dates = pd.date_range("2026-12-09", periods=2).date
        nifty = pd.DataFrame({"c": [102, 103], "sma200": [100, 100]}, index=dates)
        now = int(pd.Timestamp("2026-12-11 12:00", tz="Asia/Kolkata").timestamp())
        mark = {"t_in": now - 86400 * 30, "t_out": now - 86400, "mkt_up": True}
        rule = {"strat": swing.PORTFOLIO_RULE[0], "exit": swing.PORTFOLIO_RULE[1]}
        fresh = {**rule, "summary": {"n": 3, "wins": 1, "win": 33.3, "avgR": -0.27},
                 "as_of": str(dates[1]), "state": {"state": "FORMING", "dist_pct": 2},
                 "trades": [{**mark, "status": "SIGNAL", "signal_date": str(dates[1]), "rs63": 10},
                            {**mark, "status": "CLOSED"}]}
        stale = {**rule, "summary": {"n": 2, "wins": 2, "win": 100, "avgR": 2.8},
                 "as_of": str(dates[0]), "state": {"state": "FORMING", "dist_pct": 1},
                 "trades": [{**mark, "status": "SIGNAL", "signal_date": str(dates[0]), "rs63": 10},
                            {**mark, "status": "OPEN"}]}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "1d").mkdir()
            for sym in ("FRESH", "STALE"):
                (root / "1d" / f"{sym}.pkl").touch()
            with patch.object(swing_live.B, "ROOT", root), patch.object(swing_live, "STATE", {}), \
                 patch.object(swing_live.DC, "settings", return_value={"mode": "all", "watched": []}), \
                 patch.object(swing_live, "_refresh"), patch.object(swing, "nifty_table", return_value=nifty), \
                 patch.object(swing_live.time, "time", return_value=now), \
                 patch.object(swing_live, "_load", return_value=range(260)), patch.object(swing, "features"), \
                 patch.object(swing_live, "RADAR_ALTERNATIVES", ()), \
                 patch.object(swing_live, "_stock_replay", side_effect=lambda sym, *_: fresh if sym == "FRESH" else stale):
                result = swing_live.scan(log=lambda _: None)
        for field in ("signals", "forming", "recent"):
            self.assertEqual([x["sym"] for x in result[field]], ["FRESH"])
            self.assertEqual((result[field][0]["avgR"], result[field][0]["trades"]), (-0.27, 3))
            self.assertEqual((result[field][0]["wins"], result[field][0]["win"]), (1, 33.3))
        self.assertEqual(result["recent"][0]["exit_date"], "2026-12-10")
        self.assertEqual(result["open"][0]["as_of"], "2026-12-09")
        self.assertEqual([x["sym"] for x in result["open"]], ["STALE"])
        self.assertEqual((result["open"][0]["avgR"], result["open"][0]["trades"]), (None, 2))
        for field in ("signals", "forming", "open", "recent"):
            self.assertEqual((result[field][0]["strategy"], result[field][0]["exit"]), swing.PORTFOLIO_RULE)

    def test_legacy_historical_rows_get_the_saved_strategy_without_rebuilding(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "summary.json"
            saved = json.dumps({"candidate": {"strat": "saved rule", "exit": "time10"},
                                "best_stocks": [{"sym": "A", "avg": 2, "n": 4}]})
            path.write_text(saved)
            with patch.object(swing_live, "OUT", path):
                row, = swing_live.summary()["best_stocks"]
            self.assertEqual((row["strategy"], row["exit"], row["n"], row["avg"]), ("saved rule", "time10", 4, 2))
            self.assertEqual(path.read_text(), saved)
