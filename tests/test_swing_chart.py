import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

import numpy as np
import pandas as pd

from lab import swing, swing_live


class SwingChartTest(unittest.TestCase):
    def setUp(self):
        dates = pd.bdate_range("2025-01-01 09:15", periods=270, tz="Asia/Kolkata")
        price = np.linspace(100, 120, len(dates))
        self.daily = pd.DataFrame({"open": price - 0.5, "high": price + 1, "low": price - 1,
                                   "close": price, "volume": 1000}, index=dates)
        self.nifty = pd.DataFrame({"c": 100, "sma200": 90, "roc63": 1}, index=dates.date)
        self.times = [int(day.timestamp()) for day in dates]

    def chart(self, strategy, entries, exit_mode="rr3_40"):
        with patch.object(swing_live, "_load", return_value=self.daily), \
             patch.object(swing, "entry_candidates", return_value=entries):
            return swing_live.trades_for("TEST", strategy, exit_mode, self.nifty, include_top=False)

    def test_every_strategy_shows_its_own_pending_and_open_trade(self):
        last = len(self.daily) - 1
        for strategy in swing.STRATS:
            with self.subTest(strategy=strategy):
                result = self.chart(strategy, [(last, 110)])
                self.assertEqual(result["strat"], strategy)
                self.assertTrue(result["indicators"]["series"])
                for study in result["indicators"]["series"]:
                    self.assertEqual(study["points"][-1][0], self.times[-1])
                state = result["state"]
                self.assertEqual(state["state"], "SIGNAL")
                self.assertEqual((state["t_in"], state["p_in"], state["stop"], state["target"]),
                                 (self.times[-1], 120, 110, 150))
                self.assertEqual(result["summary"]["n"], 0)

                result = self.chart(strategy, [(last - 1, 110)])
                trade, = result["trades"]
                state = result["state"]
                self.assertEqual(trade["status"], "OPEN")
                self.assertEqual(state["state"], "OPEN")
                self.assertEqual((state["t_in"], state["p_in"], state["stop"], state["target"]),
                                 (self.times[-1], 119.5, 110, 148))

    def test_switching_strategies_changes_reference_lines_and_keeps_status_accurate(self):
        breakout = self.chart("20-day breakout", [])
        pullback = self.chart("Pullback to 20 EMA", [])
        rsi = self.chart("RSI(2) dip", [(len(self.daily) - 1, 110)], exit_mode="trail3")
        self.assertEqual(breakout["state"]["state"], "NONE")
        self.assertEqual(pullback["state"]["state"], "NONE")
        line, = breakout["indicators"]["series"]
        self.assertEqual(line["label"], "Prior 20-day high")
        self.assertEqual(line["points"][-1], (self.times[-1], round(self.daily.high.iloc[-21:-1].max(), 2)))
        line, = pullback["indicators"]["series"]
        self.assertEqual(line["label"], "20 EMA")
        self.assertEqual(line["points"][-1], (self.times[-1], round(self.daily.close.ewm(span=20, adjust=False).mean().iloc[-1], 2)))
        self.assertEqual(rsi["state"]["state"], "SIGNAL")
        self.assertIsNone(rsi["state"]["target"])
        self.assertEqual(rsi["indicators"]["readings"][0]["label"], "RSI(2)")

    def test_last_trade_closed_same_day_does_not_show_as_open(self):
        last = len(self.daily) - 1
        self.daily.loc[self.daily.index[-1], "high"] = 127
        chart = self.chart("Pullback to 50 SMA", [(last - 1, 117.5)])
        trade, = chart["trades"]
        self.assertEqual(trade["status"], "CLOSED")
        self.assertEqual(trade["reason"], "target")
        self.assertEqual(trade["price_path"], [(self.daily.index[-1].date().isoformat(), trade["p_out"])])
        self.assertNotEqual(trade["p_out"], self.daily.close.iloc[-1])
        self.assertEqual(chart["state"]["state"], "NONE")

    def test_open_trade_price_path_uses_only_closes_during_the_hold(self):
        chart = self.chart("RSI(2) dip", [(len(self.daily) - 5, 110)])
        trade, = chart["trades"]
        self.assertEqual(trade["status"], "OPEN")
        self.assertEqual(trade["price_path"], [(day.date().isoformat(), round(close, 2))
                                              for day, close in self.daily.close.iloc[-4:].items()])
        self.assertEqual(trade["price_path"][-1], (chart["as_of"], trade["p_out"]))

    def test_pending_signal_distinguishes_a_session_in_progress_from_delayed_history(self):
        signal_day = self.daily.index[-1].date()
        next_day = signal_day + timedelta(days=1)
        entries = [(len(self.daily) - 1, 110)]
        for hour, minute, stale, started in ((8, 45, False, False), (10, 0, False, True), (16, 0, True, False)):
            with self.subTest(hour=hour, minute=minute):
                now = datetime.combine(next_day, datetime.min.time(), tzinfo=swing_live.DC.IST).replace(hour=hour, minute=minute)
                market = swing_live.DC.market_info(at=now)
                with patch.object(swing_live.DC, "market_info", return_value=market):
                    result = self.chart("20-day breakout", entries)
                self.assertEqual(result["state"]["state"], "SIGNAL")
                self.assertEqual(result["history_stale"], stale)
                self.assertEqual(result["state"]["entry_session_started"], started)

    def test_missing_nifty_does_not_block_stock_chart_or_enable_filtered_vcp(self):
        with patch.object(swing.B, "load", return_value=None):
            nifty = swing.nifty_table()
        with patch.object(swing_live, "_load", return_value=self.daily), patch.object(swing_live, "setup_state", return_value=None):
            ordinary = swing_live.trades_for("TEST", "20-day breakout", nifty=nifty)
            filtered = swing_live.trades_for("TEST", "candidate", nifty=nifty)
        self.assertEqual(ordinary["indicators"]["series"][0]["label"], "Prior 20-day high")
        self.assertEqual(filtered["trades"], [])
        self.assertTrue(filtered["state"]["market_filter"])
        self.assertFalse(filtered["state"]["market_available"])
