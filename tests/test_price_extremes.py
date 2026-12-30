import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from lab import price_extremes as p


class PriceExtremesTests(unittest.TestCase):
    def test_daily_highs_lows_adjust_for_splits_and_round_half_up(self):
        rows = [
            dict(date="2021-10-01", open=469, high=492.45, low=460, close=492.45),
            dict(date="2023-03-28", high=455, low=445.55, close=454),
            dict(date="2025-05-19", high=1945, low=1800, close=1900),
            dict(date="2026-12-22", high=1662, low=1500, close=1600),
        ]
        action = dict(exDate="04-Jul-2025", subject="Face Value Split (Sub-Division) - From Rs 10/- Per Share To Rs 5/- Per Share")
        report = p.summarize("PARAS", rows, [action], "2021-10-01", "2026-12-29")
        self.assertEqual(report["scope"], "all_time")
        self.assertEqual(report["high"], dict(price=1662, date="2026-12-22"))
        self.assertEqual(report["low"], dict(price=222.78, date="2023-03-28"))
        # The original listing open remains unchanged by a later stock split.
        self.assertEqual(report["listing_price"], dict(price=469, date="2021-10-01"))
        # Duplicate exchange-series descriptions must not apply a split twice.
        duplicate = {**action, "subject": "Face Value Split - From Rs 10/- To Rs 5/-"}
        self.assertEqual(p.summarize("PARAS", rows, [action, duplicate], "2021-10-01", "2026-12-29"), report)

    def test_bonus_and_split_compound_before_ex_date_and_ignore_dividends(self):
        rows = [dict(date="2020-01-01", high=1200, low=800),
                dict(date="2021-01-01", high=700, low=500),
                dict(date="2022-01-01", high=180, low=110)]
        actions = [dict(exDate="01-Jan-2021", subject="Bonus 1:1"),
                   dict(exDate="01-Jan-2022", subject="Face Value Split - From Rs 10 To Rs 2"),
                   dict(exDate="01-Jun-2022", subject="Dividend - Rs 1000 Per Share"),
                   dict(exDate="01-Jan-2023", subject="Bonus 9:1")]
        report = p.summarize("TEST", rows, actions, "2020-01-01", "2022-12-31")
        self.assertEqual(report["high"], dict(price=180, date="2022-01-01"))
        self.assertEqual(report["low"], dict(price=80, date="2020-01-01"))

    def test_missing_early_history_or_invalid_prices_never_claim_all_time(self):
        rows = [dict(date="2010-01-01", high=200, low=90)]
        self.assertEqual(p.summarize("TEST", rows, [], "1995-01-01", "2026-01-01")["scope"], "recorded")
        self.assertIsNone(p.summarize("TEST", [{**rows[0], "open":100}], [], "1995-01-01", "2026-01-01")["listing_price"])
        self.assertIsNone(p.summarize("TEST", [{**rows[0], "open":300}], [], "2010-01-01", "2026-01-01")["listing_price"])
        invalid = dict(date="2010-01-02", high=0, low=0)
        report = p.summarize("TEST", rows + [invalid], [], "2010-01-01", "2026-01-01")
        self.assertEqual(report["scope"], "recorded")
        self.assertEqual(report["low"]["price"], 90)
        with self.assertRaises(ValueError):
            p.summarize("TEST", [invalid], [], "2010-01-01", "2026-01-01")

    def test_equal_records_show_last_date_and_ignore_future_rows(self):
        rows = [dict(date="2020-01-01", high=200, low=90),
                dict(date="2020-01-02", high=200, low=90),
                dict(date="2026-01-01", high=1000, low=1)]
        report = p.summarize("TEST", rows, [], "2020-01-01", "2020-01-03")
        self.assertEqual(report["high"]["date"], "2020-01-02")
        self.assertEqual(report["low"]["date"], "2020-01-02")

    def test_unknown_capital_adjustment_stops_instead_of_showing_wrong_records(self):
        with self.assertRaisesRegex(ValueError, "normalized"):
            p.summarize("TEST", [dict(date="2020-01-01", high=100, low=50)],
                        [dict(exDate="01-Jun-2020", subject="Split - see announcement")],
                        "2020-01-01", "2021-01-01")

    def test_report_fetches_raw_history_skips_incomplete_session_and_caches(self):
        details = {"equityResponse": [{"secInfo": {"listingDate": "01-Jan-2020 00:00:00"}}]}
        history = {"data": [dict(date="2020-01-01", high=100, low=50),
                            dict(date="2026-12-30", high=1000, low=1)]}
        now = datetime(2026, 12, 30, 10, 30, tzinfo=p.market.IST)
        with tempfile.TemporaryDirectory() as tmp, patch.object(p, "CACHE", Path(tmp) / "cache"), \
             patch.object(p, "PUBLIC", Path(tmp) / "public"), \
             patch.object(p.market, "now_ist", return_value=now), \
             patch.object(p.market, "get_json", side_effect=[details, [], history]) as get:
            report = p.report("test")
            self.assertEqual(report["high"]["price"], 100)
            self.assertEqual(report["coverage"]["end"], "2020-01-01")
            self.assertEqual(json.loads((p.PUBLIC / "TEST.json").read_text()), report)
            self.assertEqual(p.report("TEST"), report)
            self.assertEqual(get.call_count, 3)
            self.assertIn("api.tejhq.dev/v1/ohlcv/nse/TEST", get.call_args.args[0])
            legacy = {key:value for key,value in report.items() if key != "listing_price"}
            p.write(p.CACHE / "TEST.json", legacy)
            get.side_effect = [details, [], history]
            self.assertIn("listing_price", p.report("TEST"))
            self.assertEqual(get.call_count, 6)
            get.side_effect = [details, [], history]
            with patch.object(p.market, "now_ist", return_value=now.replace(hour=16)):
                self.assertEqual(p.report("TEST", fresh=True)["high"]["price"], 1000)

    def test_invalid_symbols_and_indices_never_make_requests(self):
        with patch.object(p.market, "get_json") as get:
            for symbol in ("", "../PARAS", "PARAS/../../settings", "NIFTY", None):
                with self.subTest(symbol=symbol), self.assertRaises(ValueError):
                    p.report(symbol)
            get.assert_not_called()


if __name__ == "__main__":
    unittest.main()
