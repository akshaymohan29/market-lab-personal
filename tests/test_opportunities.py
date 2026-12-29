import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

from lab import opportunities as opp, opportunity_study


def signal(symbol, stop=95):
    return dict(sym=symbol, date="2026-12-15", rs=10., close=100., stop=stop)


class OpportunityTests(unittest.TestCase):
    def test_reinvestment_uses_current_equity_and_never_borrows(self):
        b = opp.account("compound")
        rows = [signal("A"), signal("B")]
        b["pending"] = opp.plan(b, rows, 70)
        self.assertEqual([p["budget"] for p in b["pending"]], [210000, 90000])
        opp.advance(b, "2026-01-30", {"A": (100, 116, 99, 110), "B": (100, 103, 98, 102)}, 20)
        self.assertEqual(b["exits"][0]["reason"], "target")
        self.assertGreater(b["realized"], 0)
        self.assertEqual(b["monthly"]["2026-01"], b["equity"])
        before = b.copy()
        self.assertEqual(opp.settle(b), 0)
        self.assertEqual(b, before)
        queued = opp.plan(b, [signal("C")], 70)
        self.assertEqual(queued[0]["budget"], round(min(b["cash"], b["equity"]*.7), 2))
        self.assertGreater(queued[0]["budget"], 210000)
        peak = b["equity"]
        b["pending"] = queued
        opp.advance(b, "2026-02-02", {"B": (80, 81, 73, 79), "C": (100, 101, 90, 91)}, 20)
        self.assertEqual(b["held"], {})
        self.assertLess(b["equity"], peak)
        self.assertAlmostEqual(b["max_drawdown"], 1-b["equity"]/peak)
        self.assertAlmostEqual(b["cash"], 300000+b["realized"])
        self.assertEqual(b["withdrawn"], 0)
        self.assertEqual(b["monthly"], {"2026-01": peak, "2026-02": b["equity"]})
        self.assertEqual(opp.plan(b, rows, 50)[0]["budget"], round(b["equity"]/2, 2))
        b["cash"] = 800
        self.assertEqual([p["budget"] for p in opp.plan(b, rows, 70)], [800])

    def test_compound_restart_month_boundary_and_legacy_account_are_independent(self):
        dates = pd.to_datetime(["2026-01-29", "2026-01-30", "2026-02-02"])
        market = dict(status="closed", expected_daily="2026-01-29")
        bars = pd.DataFrame(dict(open=100, high=[100, 116, 101], low=99, close=100, volume=500), index=dates)
        with tempfile.TemporaryDirectory() as tmp, patch.object(opp, "ACCOUNT", Path(tmp)/"old.json"), \
             patch.object(opp, "COMPOUND_ACCOUNT", Path(tmp)/"growth.json"), \
             patch.object(opp.DC, "market_info", return_value=market), \
             patch.object(opp.swing, "nifty_table", return_value=pd.DataFrame(index=dates.date[:2])) as nifty, \
             patch.object(opp.bars, "load", return_value=bars):
            scan = opp.snapshot("2026-01-29", [signal("A")], 1)
            self.assertIsNone(scan["compound"]["book"])
            self.assertFalse(opp.COMPOUND_ACCOUNT.exists())
            old = opp.track(scan, 50)
            del old["mode"], old["initial"]
            opp.ACCOUNT.write_text(json.dumps(old))
            growth = opp.track(scan, 70, mode="compound")
            self.assertEqual(opp.track(scan, 50, mode="compound"), growth)
            self.assertEqual(opp.track(scan), old)
            market["expected_daily"] = "2026-01-30"
            results = opp.snapshot("2026-01-30", [signal("B")], 1)
            budget = results["compound"]["book"]["pending"][0]["budget"]
            self.assertGreater(budget, 210000)
            market["expected_daily"] = "2026-02-02"
            nifty.return_value = pd.DataFrame(index=dates.date)
            results = opp.snapshot("2026-02-02", [], 1)
            b = results["compound"]["book"]
            self.assertEqual(b["held"]["B"]["budget"], budget)
            self.assertEqual(b["withdrawn"], 0)
            self.assertEqual(b["split"], 70)
            self.assertEqual(b, json.loads(opp.COMPOUND_ACCOUNT.read_text()))
            self.assertGreater(results["book"]["withdrawn"], 0)
            # B finished flat. Only its costs reduce performance, not the withdrawal.
            position = results["book"]["held"]["B"]
            self.assertAlmostEqual(results["book"]["daily"]["2026-01-30"] -
                                   results["book"]["daily"]["2026-02-02"],
                                   position["debit"] - position["entry"] * position["qty"])
            self.assertAlmostEqual(results["book"]["daily"]["2026-02-02"],
                                   results["book"]["equity"] + results["book"]["withdrawn"])
            self.assertEqual(results["book"]["held"]["B"]["budget"], 50000)
            opp.ACCOUNT.write_text("invalid")
            results = opp.snapshot("2026-02-02", [], 1)
            self.assertIn("error", results)
            self.assertEqual(results["compound"]["book"], b)

    def test_compound_study_reinvests_after_month_change_and_records_flat_month(self):
        days = list(pd.to_datetime(["2026-01-29", "2026-01-30", "2026-02-02", "2026-03-02"]).date)
        prices = {"A": {days[1]: (100, 116, 98, 101), days[2]: (100, 116, 98, 101)}}
        rows = {day: [signal("A")] for day in days[:2]}
        result = opportunity_study.evaluate(days, prices, rows, 20, 70, mode="compound")
        self.assertEqual(result["flat"], 1)
        self.assertGreater(result["best"], result["profit"]/2)
        self.assertEqual(result["ending"], round(300000+result["profit"], 2))

    def test_breakout_needs_current_bar_market_relative_strength_and_volume(self):
        f = dict(n=2, date=["old", "new"], c=np.array([100., 100.]),
                 rs63=np.array([3., 2.]), v=[200., 150.], vavg=[100., 100.])
        with patch.object(opp.swing, "entry_candidates", return_value=[(0, 90), (1, 95)]) as candidates:
            rows = list(opp.breakout("A", f, "IT", latest=True))
            self.assertEqual([(r["date"], r["volume"]) for r in rows], [("new", 1.5)])
            candidates.assert_called_once_with(f, "20-day breakout", market_only=True)
            f["v"][1] = 149.
            self.assertFalse(list(opp.breakout("A", f, "IT", latest=True)))
            f["v"][1] = 180.
            f["rs63"][1] = 0.
            self.assertFalse(list(opp.breakout("A", f, "IT", latest=True)))

    def test_next_open_resizes_and_stop_wins_on_collision(self):
        b = opp.account()
        b["pending"] = opp.plan(b, [signal("A"), signal("B"), signal("C")], 70)
        self.assertEqual([r["budget"] for r in b["pending"]], [70000, 30000])
        opp.advance(b, "2026-12-16", {"A": (101, 120, 94, 103), "B": (101, 102, 96, 99)}, 20)
        self.assertEqual(b["exits"][0]["reason"], "stop")
        self.assertEqual(b["exits"][0]["exit"], 95)
        self.assertEqual(b["held"]["B"]["target"], 119)
        self.assertEqual(b["held"]["B"]["qty"], 295)
        self.assertGreaterEqual(b["cash"], 0)
        self.assertEqual(opp.plan(b, [signal("B"), signal("C")], 70)[0]["sym"], "C")
        opp.advance(b, "2026-12-17", {"B": (93, 99, 92, 96)}, 20)
        self.assertEqual(b["exits"][-1]["exit"], 93)
        self.assertEqual(b["exits"][-1]["reason"], "gap stop")
        self.assertAlmostEqual(b["cash"] - 100000, b["realized"])
        self.assertEqual(opp.settle(b), 0)

    def test_twentieth_session_and_withdraw_only_realized_surplus(self):
        b = opp.account()
        b["pending"] = opp.plan(b, [signal("A"),signal("B")], 50)
        for i in range(20):
            opp.advance(b, i, {"A": (100, 104, 99, 103), "B": (90, 94, 88, 90)}, 20)
            if i < 19:
                self.assertFalse(b["exits"])
        self.assertEqual(b["skipped"], 1)
        self.assertEqual(b["exits"][0]["reason"], "time")
        self.assertEqual(opp.settle(b), b["realized"])
        self.assertEqual(b["equity"], 100000)
        self.assertEqual(opp.settle(b), 0)

    def test_frozen_decision_restart_and_missing_bar_pause(self):
        dates = pd.date_range("2026-12-15", periods=3)
        market = {"status":"closed", "expected_daily":"2026-12-15"}
        scan = dict(session="2026-12-15", rows=[signal("A")])
        with tempfile.TemporaryDirectory() as tmp, patch.object(opp, "ACCOUNT", Path(tmp)/"study.json"), \
             patch.object(opp.DC, "market_info", return_value=market), \
             patch.object(opp.swing, "nifty_table", return_value=pd.DataFrame(index=dates.date)), \
             patch.object(opp.bars, "load", return_value=None) as load:
            self.assertIsNone(opp.track(scan))
            b = opp.track(scan, 50)
            scan["rows"] = [signal("B")]
            self.assertEqual(opp.track(scan, 70), b)
            original = opp.ACCOUNT.read_bytes()
            scan["session"] = market["expected_daily"] = "2026-12-17"
            with self.assertRaises(ValueError):
                opp.track(scan)
            self.assertEqual(opp.ACCOUNT.read_bytes(), original)
            load.return_value = pd.DataFrame(dict(open=100, high=101, low=99, close=100, volume=500), index=dates)
            result = opp.track(scan)
            self.assertEqual(result["held"]["A"]["age"], 2)
            self.assertEqual(result["daily"], {"2026-12-15": 100000, "2026-12-16": result["equity"],
                                               "2026-12-17": result["equity"]})
            self.assertEqual(result["pending"][0]["sym"], "B")
            self.assertEqual(opp.track(scan), result)

    def test_legacy_daily_history_uses_original_fills_and_never_requeues_a_trade(self):
        dates = pd.date_range("2026-06-01", periods=5)
        days = list(map(str, dates.date))
        market = dict(status="closed", expected_daily=days[-1])
        old = dict(opp.account("compound"), started=days[0], as_of=days[-1], split=70,
                   equity=300150, cash=299050, realized=100,
                   exits=[dict(sym="A", opened=days[1], closed=days[2], qty=10, debit=1050, pnl=100)],
                   held={"B":dict(sym="B", opened=days[2], qty=10, debit=1050, mark=110)})
        a = pd.DataFrame(dict(close=[100, 95, 120, 105, 110], volume=100), index=dates)
        b = pd.DataFrame(dict(close=[100, 95, 106.002, 105, 110], volume=[100, 100, 100, 0, 100]), index=dates)
        with tempfile.TemporaryDirectory() as tmp, patch.object(opp, "COMPOUND_ACCOUNT", Path(tmp)/"paper.json"), \
             patch.object(opp.DC, "market_info", return_value=market), \
             patch.object(opp.swing, "nifty_table", return_value=pd.DataFrame(index=dates.date)), \
             patch.object(opp.bars, "load", side_effect=lambda sym, tf: {"A":a, "B":b}[sym]):
            opp.COMPOUND_ACCOUNT.write_text(json.dumps(old))
            book = opp.track(dict(session=days[-1], rows=[signal("C")]), mode="compound")
            self.assertEqual(book.pop("reconstructed_through"), days[-1])
            self.assertEqual(book.pop("daily"), dict(zip(days, [300000, 299900, 300110.02, None, 300150])))
            self.assertEqual(book, old)
            self.assertEqual(json.loads(opp.COMPOUND_ACCOUNT.read_text()), old)

    def test_missing_past_calendar_does_not_turn_all_time_profit_into_a_day_gain(self):
        book = dict(opp.account(), started="2026-06-01", as_of="2026-06-05",
                    equity=100010, withdrawn=100)
        opp._backfill_daily(book, [])
        self.assertEqual(book["daily"], {"2026-06-05": 100110})

    def test_no_retroactive_or_stale_order(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(opp, "ACCOUNT", Path(tmp)/"study.json"), \
             patch.object(opp.DC, "market_info", return_value={"expected_daily":"2026-12-15", "status":"open"}):
            with self.assertRaises(ValueError):
                opp.track(dict(session="2026-12-14", rows=[]), 50)
            b = opp.track(dict(session="2026-12-15", rows=[signal("A")]), 50)
            self.assertFalse(b["pending"])

    def test_intraday_start_waits_for_fresh_close_then_checks_the_following_open(self):
        dates = pd.to_datetime(["2026-12-18", "2026-12-21", "2026-12-22"])
        market = dict(expected_daily="2026-12-18", status="open")
        bars = pd.DataFrame(dict(open=101, high=103, low=99, close=102, volume=500), index=dates)
        with tempfile.TemporaryDirectory() as tmp, patch.object(opp, "ACCOUNT", Path(tmp)/"old.json"), \
             patch.object(opp, "COMPOUND_ACCOUNT", Path(tmp)/"growth.json"), \
             patch.object(opp.DC, "market_info", return_value=market), \
             patch.object(opp.swing, "nifty_table", return_value=pd.DataFrame(index=dates.date[:2])) as nifty, \
             patch.object(opp.bars, "load", return_value=bars):
            scan = opp.snapshot("2026-12-18", [dict(signal("OLD"), date="2026-12-18")], 496)
            book = opp.track(scan, 70, mode="compound")
            self.assertEqual(scan["qualified"], 1)
            self.assertEqual(book["pending"], [])
            self.assertEqual(book["cash"], 300000)
            market.update(expected_daily="2026-12-21", status="closed")
            rows = [dict(signal(s), date="2026-12-21") for s in ("A", "B")]
            book = opp.snapshot("2026-12-21", rows, 496)["compound"]["book"]
            self.assertEqual([(r["sym"], r["budget"]) for r in book["pending"]],
                             [("A", 210000), ("B", 90000)])
            self.assertEqual(book["held"], {})
            self.assertEqual(book["cash"], 300000)
            nifty.return_value = pd.DataFrame(index=dates.date)
            market["expected_daily"] = "2026-12-22"
            book = opp.snapshot("2026-12-22", [], 496)["compound"]["book"]
            self.assertEqual(set(book["held"]), {"A", "B"})
            self.assertEqual(book["held"]["A"]["opened"], "2026-12-22")
            self.assertEqual(book["held"]["A"]["entry"], 101)
