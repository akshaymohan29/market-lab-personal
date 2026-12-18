"""Independent prefix and ledger regressions from the second audit pass."""
from datetime import date
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

from lab import audit_walk, engine, features, live, swing


IST = "Asia/Kolkata"


def rising_daily():
    close = np.arange(100., 165.)
    return pd.DataFrame(dict(open=close, high=close+1, low=close-1, close=close, volume=100),
                        index=pd.bdate_range("2025-01-01", periods=len(close), tz=IST))


class PrefixReview(unittest.TestCase):
    def test_missing_stock_benchmark_cannot_confirm_alignment(self):
        daily = rising_daily()
        candles = daily.iloc[:6].copy()
        candles.index = pd.date_range("2025-04-02 09:15", periods=6, freq="60min", tz=IST)

        def local(symbol, tf):
            if symbol == "NIFTY":
                raise TimeoutError("offline")
            return daily if tf == "1d" else candles

        with patch.object(engine.B, "load", side_effect=local), patch.dict(engine._G, clear=True), \
                patch.object(live, "bars", side_effect=local), patch.object(live, "daily", return_value=daily):
            for prepare in (engine.prepare, live._features):
                with self.subTest(prepare=prepare.__name__):
                    upwards, downwards = prepare("ASTRA", "60m")
                    self.assertTrue(engine.trend_mask(upwards, "DI").any())
                    self.assertFalse(engine.trend_mask(upwards, "DIX").any())
                    self.assertFalse(downwards["ix_up"].any())
                    self.assertTrue(np.isnan(upwards["rs"]).all())

    def test_intraday_history_does_not_depend_on_future_session_count(self):
        candles = rising_daily().iloc[:6].copy()
        candles.index = pd.date_range("2025-04-02 09:15", periods=6, freq="60min", tz=IST)
        with patch.object(engine.B, "load", side_effect=lambda sym, tf: None if tf == "1d" else candles), \
                patch.object(live, "bars", return_value=candles), patch.object(live, "daily", return_value=None):
            for prepare in (engine.prepare, live._features):
                with self.subTest(prepare=prepare.__name__):
                    result = prepare("NIFTY", "60m")
                    self.assertIsNotNone(result)
                    np.testing.assert_array_equal(result[0]["c"], candles.close)

    def test_daily_context_needs_61_prior_sessions_at_each_decision(self):
        daily = rising_daily()
        raw = daily.iloc[60:62].copy()
        raw.index += pd.Timedelta(hours=9, minutes=15)
        prefix = features.build(raw.iloc[:1], daily.iloc[:60])
        for supplied in (daily, daily.iloc[:61]):
            full = features.build(raw, supplied)
            np.testing.assert_array_equal(full["dup"], [False, True])
            for key in ("dup", "ddn", "nr7", "datr_pct", "d_ret5"):
                np.testing.assert_array_equal(prefix[key], full[key][:1], err_msg=key)

    def test_first_filled_breakout_does_not_need_400_rows(self):
        dates = pd.bdate_range("2025-01-01", periods=400, tz=IST)
        candles = pd.DataFrame(dict(open=100., high=101., low=99., close=100., volume=100), index=dates)
        candles.iloc[260] = (100, 104, 99, 103, 200)
        candles.iloc[261] = (104, 105, 96, 100, 100)
        nifty = pd.DataFrame(dict(c=101., sma200=100., roc63=0.), index=dates.date)
        for length in (261, 262, 400):
            with patch.object(swing.B, "load", return_value=candles.iloc[:length]):
                history = swing.run_symbol("ASTRA", nifty.iloc[:length])
            first = [(row[3], row[4], row[14]) for row in history
                     if row[1:3] == ("20-day breakout", "rr3_40") and row[3] == dates[261].date()]
            self.assertEqual(first, [] if length == 261 else [(dates[261].date(), dates[261].date(), "stop")])


class WalkAccountingReview(unittest.TestCase):
    def test_half_paisa_stress_entry_and_exit(self):
        first, second = date(2025, 8, 22), date(2025, 8, 25)
        for opening, stop, gap, shares, principal, credit in (
            (675, 562, 500, 43, 2905403, 2147850),
            (520, 454, 451, 75, 3903900, 3379118),
        ):
            with self.subTest(opening=opening):
                order = audit_walk.Order("ASTRA", "fixture", stop, 1, 1, True)
                candles = {"ASTRA": {first: (opening,) * 4, second: (gap,) * 4}}
                _, trades, _ = audit_walk.simulate({first: [order]}, candles, [first, second], True)
                self.assertEqual(trades[0]["quantity"], shares)
                self.assertEqual(trades[0]["principal"], principal)
                self.assertEqual(trades[0]["credit"], credit)
