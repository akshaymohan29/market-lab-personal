import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from lab import portfolio_alerts, portfolio_bookmarks, portfolio_review


class PortfolioAlertTests(unittest.TestCase):
    def setUp(self):
        self.days = pd.bdate_range("2026-12-07", periods=4, tz="Asia/Kolkata")
        self.as_of = self.days[-1].date().isoformat()
        self.plan = {"date": "2026-12-07", "fill": "500", "stop": "450", "at_open": True, "confirmed": True}
        self.daily = pd.DataFrame([[500, 510, 490, 505], [505, 510, 478, 480],
                                   [480, 487, 460, 470], [470, 472, 453, 459.00001]],
                                  columns=["open", "high", "low", "close"], index=self.days)

    def review(self, near="2"):
        stopped = self.daily.iloc[:3].copy()
        stopped.iloc[2] = [444, 458, 430, 455]
        rates = {"NIFTY": self.daily, "NEAR": self.daily, "LAG": self.daily.iloc[:3],
                 "STOPPED": stopped, "NOPLAN": self.daily, "FUND": self.daily}
        holdings = [{"name": symbol, "symbol": symbol, "quantity": 10, "average": "500", "price": "800",
                     "kind": "fund" if symbol == "FUND" else "equity",
                     "plan": self.plan if symbol != "NOPLAN" else {}} for symbol in rates if symbol != "NIFTY"]
        market = {"expected_daily": self.as_of, "now": self.as_of + "T17:00:00+05:30"}
        with (tempfile.TemporaryDirectory() as folder,
              patch.object(portfolio_alerts.DC, "DATA", Path(folder)),
              patch.object(portfolio_bookmarks, "DATABASE", Path(folder) / "bookmarks.sqlite3"),
              patch.object(portfolio_review.DC, "market_info", return_value=market),
              patch.object(portfolio_review, "completed", side_effect=lambda symbol, _: rates.get(symbol)),
              patch.object(portfolio_review.swing, "nifty_table") as feature_table,
              patch.object(portfolio_review, "comparisons") as comparisons):
            (Path(folder) / "classification.json").write_text('{"NEAR":{"sector":"Example Sector"}}')
            portfolio_bookmarks.update({"action": "save", "name": "Example", "source": "snapshot", "rows": holdings})
            result = portfolio_alerts.review_bookmark("Example", near)
            feature_table.assert_not_called()
            comparisons.assert_not_called()
            return result

    def test_check_uses_cached_close_and_keeps_a_confirmed_earlier_exit(self):
        result = self.review()
        self.assertEqual(result["as_of"], self.as_of)
        self.assertEqual(result["priced"], 3)
        self.assertEqual(result["counts"], {"exit": 1, "near": 1, "review": 1, "data": 1, "clear": 0, "other": 1})
        exit_alert, near, review, stale = result["alerts"]
        self.assertEqual((exit_alert["date"], exit_alert["reason"], exit_alert["simulated_price"]),
                         ("2026-12-09", "gap_stop", 444))
        self.assertEqual((near["close"], near["stop"], near["distance"], near["distance_pct"], near["risk_to_stop"]),
                         (459, 450, 9, 2, 90))
        self.assertEqual((review["symbol"], stale["symbol"], stale["date"]), ("NOPLAN", "LAG", "2026-12-09"))
        self.assertEqual(result["concentration"]["ten_pct_impact"], 459)
        self.assertEqual(result["concentration"]["sector_coverage"], 33.33)

    def test_smaller_threshold_hides_only_near_stop(self):
        result = self.review("1.99")
        self.assertEqual([row["kind"] for row in result["alerts"]], ["exit", "review", "data"])
        self.assertEqual(result["counts"]["clear"], 1)

    def test_invalid_threshold_is_rejected_before_opening_bookmarks(self):
        with patch.object(portfolio_bookmarks, "update") as load:
            for value in ("0", "20.01", "0.001", "many"):
                with self.subTest(value=value), self.assertRaisesRegex(ValueError, "0.01% to 20%"):
                    portfolio_alerts.review_bookmark("Example", value)
            load.assert_not_called()
