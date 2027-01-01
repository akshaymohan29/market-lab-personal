import csv
import io
import json
import tempfile
import unittest
import zipfile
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
        history = {"data": [dict(date="2020-01-01", open=75, high=100, low=50),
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
            for legacy in ({key:value for key,value in report.items() if key != "listing_price"},
                           {**report, "listing_price":None, "listing_price_version":1}):
                p.write(p.CACHE / "TEST.json", legacy)
                get.side_effect = [details, [], history]
                migrated = p.report("TEST")
                self.assertEqual(migrated["listing_price"], dict(price=75, date="2020-01-01"))
                self.assertEqual(migrated["listing_price_version"], 3)
            self.assertEqual(get.call_count, 9)
            get.side_effect = [details, [], history]
            with patch.object(p.market, "now_ist", return_value=now.replace(hour=16)):
                self.assertEqual(p.report("TEST", fresh=True)["high"]["price"], 1000)

    def test_invalid_symbols_and_indices_never_make_requests(self):
        with patch.object(p.market, "get_json") as get:
            for symbol in ("", "../PARAS", "PARAS/../../settings", "NIFTY", None):
                with self.subTest(symbol=symbol), self.assertRaises(ValueError):
                    p.report(symbol)
            get.assert_not_called()


class ListingArchiveTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(p, "CACHE", root / "cache"))
        self.enterContext(patch.object(p, "PUBLIC", root / "web" / "price-extremes"))

    @staticmethod
    def archive(rows):
        text = io.StringIO()
        writer = csv.DictWriter(text, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as archive:
            archive.writestr("daily.csv", text.getvalue())
        return out.getvalue()

    @staticmethod
    def row(symbol="YESBANK", date="12-JUL-2005", opening="65.9", series="EQ"):
        return dict(SYMBOL=symbol, SERIES=series, OPEN=opening, HIGH="100", LOW="50",
                    TOTTRDQTY="1000", TIMESTAMP=date)

    def result(self):
        return p.summarize("YESBANK", [dict(date="2010-01-04", open=500, high=600, low=400)], [],
                           "2005-07-12", "2026-12-30")

    def test_original_pre2010_open_is_recovered_and_daily_archive_is_reused(self):
        raw = self.archive([self.row(), self.row(symbol="OTHER", opening="70")])
        with patch.object(p.market, "get", return_value=raw) as get:
            result = p.add_listing_price(self.result())
            self.assertEqual(result["listing_price"], dict(price=65.9, date="2005-07-12"))
            self.assertEqual(result["scope"], "recorded")
            self.assertEqual(result["coverage"]["start"], "2010-01-04")
            self.assertEqual(result["high"]["price"], 600)
            self.assertEqual(result["listing_price_source"]["source"], "NSE listing-day bhavcopy")
            self.assertEqual(p.archive_listing_price("OTHER", p.day("2005-07-12"))["price"], 70)
            self.assertEqual(p.add_listing_price(self.result())["listing_price"], result["listing_price"])
            get.assert_called_once()
            self.assertIn("/2005/JUL/cm12JUL2005bhav.csv.zip", get.call_args.args[0])
        published = json.loads((p.PUBLIC.parent / "listing-prices/YESBANK.json").read_text())
        self.assertEqual((published["sym"], published["price"], published["version"]), ("YESBANK", 65.9, 3))

    def test_equity_series_takes_priority_and_wrong_dates_or_zero_volume_are_skipped(self):
        rows = [self.row(symbol="LUPIN", date="10-SEP-2001", opening="80.8", series="BE"),
                self.row(symbol="LUPIN", date="10-SEP-2001", opening="75"),
                self.row(symbol="LUPIN", date="11-SEP-2001", opening="90"),
                {**self.row(symbol="LUPIN", date="10-SEP-2001", opening="95"), "TOTTRDQTY":"0"}]
        with patch.object(p.market, "get", return_value=self.archive(rows)):
            record = p.archive_listing_price("LUPIN", p.day("2001-09-10"))
        self.assertEqual((record["price"], record["series"]), (75, "EQ"))

    def test_symbol_changes_use_the_official_chain_and_listing_date(self):
        rows = [self.row(symbol="INFOTECENT", date="30-SEP-1998", opening="80")]
        changes = b"NAME OF THE COMPANY,OLD SYMBOL,NEW SYMBOL,EFFECTIVE DATE\nCyient,INFOTECENT,CYIENT,22-MAY-2014\nCyient,CYIENT,FUTURE,01-JAN-2027\n"
        with patch.object(p.market, "get", side_effect=[self.archive(rows), changes]) as get:
            record = p.archive_listing_price("CYIENT", p.day("1998-09-30"))
        self.assertEqual((record["price"], record["symbol"]), (80, "INFOTECENT"))
        self.assertEqual(get.call_count, 2)

    def test_modern_archive_uses_udiff_columns_and_preserves_the_original_open(self):
        rows = [dict(TckrSymb="RECENT", SctySrs="EQ", TradDt="2025-05-06",
                     OpnPric="328", HghPric="333", LwPric="325", TtlTradgVol="1000")]
        with patch.object(p.market, "get", return_value=self.archive(rows)) as get:
            record = p.archive_listing_price("RECENT", p.day("2025-05-06"))
        self.assertEqual(record["price"], 328)
        self.assertIn("BhavCopy_NSE_CM_0_0_0_20250506_F_0000.csv.zip", get.call_args.args[0])

    def test_archive_errors_leave_other_prices_available_and_retry_after_the_original_deadline(self):
        with patch.object(p.market, "get", side_effect=OSError("archive temporarily offline")) as get:
            for now in (1000, 1100, 2301):
                with patch.object(p.time, "time", return_value=now):
                    result = p.add_listing_price(self.result())
                self.assertIsNone(result["listing_price"])
                self.assertEqual(result["listing_price_status"], "temporarily_unavailable")
                self.assertEqual(result["high"]["price"], 600)
            self.assertEqual(get.call_count, 2)

    def test_missing_records_never_become_a_different_stocks_or_first_cached_price(self):
        with patch.object(p, "listing_rows", return_value=[self.row(symbol="OTHER")]) as days, \
             patch.object(p, "symbol_at_listing", return_value="YESBANK"):
            result = p.add_listing_price(self.result())
        self.assertIsNone(result["listing_price"])
        self.assertEqual(result["listing_price_status"], "not_found")
        self.assertEqual(days.call_count, 6)
        self.assertLessEqual(days.call_args.args[0], p.day("2005-07-12") + p.timedelta(days=7))

    def test_conflicting_exchange_records_do_not_choose_a_random_open(self):
        with patch.object(p.market, "get", return_value=self.archive([self.row(), self.row(opening="70")])):
            result = p.add_listing_price(self.result())
        self.assertIsNone(result["listing_price"])
        self.assertEqual(result["listing_price_status"], "temporarily_unavailable")

    def test_another_stocks_cached_record_cannot_supply_a_listing_price(self):
        p.write(p.CACHE / "listing-prices/YESBANK.json", dict(sym="OTHER", version=p.LISTING_VERSION,
                status="ready", date="2005-07-12", price=99, fetched=0))
        with patch.object(p.market, "get", return_value=self.archive([self.row()])):
            result = p.add_listing_price(self.result())
        self.assertEqual(result["listing_price"], dict(price=65.9, date="2005-07-12"))

    def test_next_recorded_quote_keeps_both_admission_date_and_actual_price_date(self):
        listed = p.day("2005-07-12")
        def rows(when):
            return [self.row(symbol="OTHER")] if when == listed else [self.row(date="13-JUL-2005")]
        with patch.object(p, "listing_rows", side_effect=rows), \
             patch.object(p, "symbol_at_listing", return_value="YESBANK"):
            result = p.add_listing_price(self.result())
        self.assertEqual(result["listing_price"], dict(price=65.9, date="2005-07-13",
                listing_date="2005-07-12", kind="first_recorded_after_listing"))
        self.assertEqual(result["coverage"]["listing"], "2005-07-12")
        self.assertEqual(result["scope"], "recorded")
        self.assertIn("cm13JUL2005", result["listing_price_source"]["source_url"])
        with patch.object(p, "listing_rows", side_effect=AssertionError("Cached quote was lost")):
            self.assertEqual(p.add_listing_price(self.result())["listing_price"], result["listing_price"])

    def test_blocked_archives_stop_without_searching_more_days(self):
        error = p.HTTPError("https://nsearchives.nseindia.com/", 403, "blocked", {}, None)
        with patch.object(p, "listing_rows", side_effect=error) as rows:
            result = p.add_listing_price(self.result())
        self.assertEqual(result["listing_price_status"], "temporarily_unavailable")
        rows.assert_called_once()


if __name__ == "__main__":
    unittest.main()
