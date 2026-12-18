import unittest
from decimal import Decimal
from unittest.mock import patch

import numpy as np
import pandas as pd

from lab import capital, swing, swing_live


class CapitalTests(unittest.TestCase):
    def test_fixed_budget_does_not_reinvest_winnings(self):
        trades = [(1, 2, 100, 120, False), (3, 4, 100, 120, False)]
        result = capital.replay(Decimal(1000), trades, mode="fixed")
        self.assertEqual(result["value"], 1316.60)  # Same 9 shares both times
        self.assertEqual(result["added"], 0)
        self.assertGreater(capital.replay(Decimal(1000), trades)["value"], result["value"])

    def test_fixed_budget_excludes_extra_money_after_loss(self):
        trades = [(1, 2, 100, 80, False), (3, 4, 100, 120, True)]
        result = capital.replay(Decimal(1000), trades, mode="fixed")
        # 798.30 left. Next 9 shares plus costs need 921.70.
        self.assertEqual(result["added"], 123.40)
        self.assertEqual(result["closed_pnl"], -201.70)
        self.assertEqual(result["open_pnl"], 158.30)
        self.assertEqual(result["value"], 1080)
        self.assertEqual(result["pnl"], -43.40)
        self.assertEqual(result["return_pct"], -3.86)
        self.assertEqual(capital.replay(Decimal(1000), trades)["added"], 0)
        with self.assertRaises(ValueError):
            capital.replay(Decimal(1000), trades, mode="unknown")

    def test_entry_year_marks_at_year_end_and_excludes_previous_entries(self):
        dates = pd.bdate_range(end="2025-12-30", periods=262).append(
            pd.DatetimeIndex(["2025-12-31", "2026-01-02", "2026-01-05"])).tz_localize("Asia/Kolkata")
        prices = np.full(len(dates), 100.)
        f = {"n": len(dates), "o": prices, "h": prices + 1, "l": prices - 1, "c": prices.copy(),
             "atr": np.ones(len(dates)), "chg": np.zeros(len(dates)), "rs63": prices,
             "mkt_up": np.ones(len(dates), bool)}
        f["c"][262], f["h"][262], f["h"][263] = 104, 105, 116
        signal = np.arange(len(dates)) == 260
        with patch.dict(swing.STRATS, {"Test": (lambda _: (signal, prices - 5), "trend")}), \
                patch.object(swing_live, "_load", return_value=pd.DataFrame(index=dates)), \
                patch.object(swing, "features", return_value=f):
            def chart(year):
                return swing_live.trades_for("TEST", "Test", "rr3_40", nifty=pd.DataFrame(),
                                             capital="1000", include_top=False, year=year, mode="fixed")

            old, new, full = chart("2025"), chart("2026"), chart(None)
            self.assertEqual(old["entry_years"], [2026, 2025])
            self.assertEqual(old["trades"], full["trades"])
            self.assertEqual(old["capital"]["as_of"], "2025-12-31")
            self.assertEqual(old["capital"]["open_pnl"], 14.30)
            self.assertEqual(old["capital"]["closed"], 0)
            self.assertIsNone(new["capital"]["first_entry"])
            self.assertEqual(new["capital"]["value"], 1000)
            self.assertEqual(full["capital"]["closed_pnl"], 113.30)
            with self.assertRaises(ValueError):
                chart("2025-26")

    def test_amount_validation(self):
        self.assertEqual(capital.parse_amount("10000.50"), Decimal("10000.50"))
        for value in ("", "0", "-20", "NaN", "Infinity", "2.001", "1e6", "9" * 13, "10,000"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                capital.parse_amount(value)

    def test_closed_then_open_reinvests_once_with_cash_left_over(self):
        # 9 shares, cost 21.70, remaining 78.30. Sell for 1080.
        # 11 shares, cost 22.34, remaining 35.96. Mark for 990.
        result = capital.replay(Decimal(1000), [(1, 2, 100, 120, False), (3, 4, 100, 90, True)])
        self.assertEqual(result["closed"], 1)
        self.assertEqual(result["closed_pnl"], 158.30)
        self.assertEqual(result["open_pnl"], -132.34)
        self.assertEqual(result["value"], 1025.96)
        self.assertEqual(result["return_pct"], 2.60)

    def test_size_includes_fees_and_skip_charges_nothing(self):
        self.assertAlmostEqual(swing.COST, 0.003410426)
        self.assertAlmostEqual(swing.cost_frac(10000) * 10000, 51.02192)
        result = capital.replay(Decimal("119.12"), [(1, 1, 100.01, 999, False), (2, 2, 100, 100, False)])
        self.assertEqual(result["skipped"], 1)
        self.assertEqual(result["first_entry"], 2)
        self.assertEqual(result["value"], 100)
        self.assertEqual(result["pnl"], -19.12)
        self.assertIsNone(result["open_pnl"])
        self.assertEqual(capital.replay(Decimal(1), [])["value"], 1)

    def test_malformed_fills_cannot_inflate_results(self):
        for fills in ([(1, 2, 0, 10, False)], [(1, 2, 10, float("nan"), True)],
                      [(1, 2, 10, 12, False), (2, 3, 10, 12, False)],
                      [(1, 2, 10, 12, True), (3, 4, 10, 12, True)]):
            with self.subTest(fills=fills), self.assertRaises(ValueError):
                capital.replay(Decimal(1000), fills)

    def test_chart_uses_unrounded_next_open_and_skips_pending(self):
        n = 264
        dates = pd.bdate_range("2024-01-01", periods=n, tz="Asia/Kolkata")
        prices = np.full(n, 100.)
        f = {"n": n, "o": prices.copy(), "h": prices + 1, "l": prices - 1, "c": prices,
             "atr": np.ones(n), "chg": np.zeros(n), "rs63": prices, "mkt_up": np.ones(n, bool)}
        f["o"][261] = 100.004
        f["h"][262] = 111
        signal = np.isin(np.arange(n), [260, 261, 263])
        with patch.dict(swing.STRATS, {"Test": (lambda _: (signal, prices - 5), "trend")}), \
                patch.object(swing_live, "_load", return_value=pd.DataFrame(index=dates)), \
                patch.object(swing, "features", return_value=f):
            def chart(mode, amount):
                return swing_live.trades_for("TEST", "Test", mode, nifty=pd.DataFrame(),
                                             capital=amount, include_top=False)

            base = chart("rr2_20", None)
            self.assertNotIn("capital", base)
            result = chart("rr2_20", "1000")
            self.assertEqual(base["trades"], result["trades"])
            self.assertEqual([t["status"] for t in result["trades"]], ["CLOSED", "SIGNAL"])
            self.assertEqual(result["capital"]["first_entry"], str(dates[261].date()))
            # 9 at 100.004, sold at 110.012. Rounded display prices give a different total.
            self.assertEqual(result["capital"]["value"], 1068.37)
            self.assertIsNone(result["capital"]["open_pnl"])
            longer = chart("rr3_40", "1000")
            self.assertEqual([t["status"] for t in longer["trades"]], ["OPEN"])
            self.assertEqual(longer["capital"]["open_pnl"], -21.74)
            self.assertEqual(longer["capital"]["closed_pnl"], 0)
