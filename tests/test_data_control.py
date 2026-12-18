import json
import tempfile
import threading
import unittest
from collections import deque
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from lab import bars as B
from sm import data_control as DC, feed
from sx import universe as U


def candles(stamps):
    return pd.DataFrame({"open": 100., "high": 105., "low": 95., "close": 102., "volume": 1000},
                        index=pd.DatetimeIndex(stamps, tz=DC.IST))


class DataControlTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.stack = []
        for obj, attr, value in ((DC, "SETTINGS", root / "settings.json"), (DC, "DATA", root),
                                 (DC, "_settings", None), (DC, "_series", {}),
                                 (DC, "_revision", 0), (DC, "_jobs", {}),
                                 (DC, "_refresh", {"state": "idle"}),
                                 (DC, "_updates", deque(maxlen=100)), (DC, "_update_sequence", 0),
                                 (B, "ROOT", root / "bars"), (feed, "_CHART_CACHE", {})):
            patcher = patch.object(obj, attr, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        (root / "holidays.json").write_text(json.dumps({"days": [], "fetched": 1797080000}))
        self.saturday = datetime(2026, 12, 12, 12, tzinfo=DC.IST)

    def test_settings_persist_and_scope_keeps_benchmarks(self):
        pref = DC.save_settings({"mode": "watched", "watched": ["tcs", "TCS", "RELIANCE"]})
        self.assertEqual(pref["watched"], ["TCS", "RELIANCE"])
        with patch.object(DC, "_settings", None):
            self.assertEqual(DC.settings(), pref)
        self.assertEqual(DC.selected(["TCS", "INFY", "NIFTY"]), ["TCS", "NIFTY"])
        for payload in ({"mode": "all", "watched": "TCS"}, {"mode": "bad", "watched": []},
                        {"mode": "watched", "watched": ["../secret"]}):
            with self.assertRaises(ValueError):
                DC.save_settings(payload)
        self.assertEqual(DC.settings(), pref)

    def test_daily_open_timestamp_is_current_after_friday_close(self):
        frame = candles(["2026-12-11 09:15"])
        market = DC.market_info(self.saturday)
        with patch.object(DC, "market_info", return_value=market):
            row = DC.describe("TCS", "1d", frame, "chart", "Yahoo")
            self.assertEqual(row["status"], "current")
            self.assertEqual(row["completed_through"], "2026-12-11T15:30:00+05:30")
            row = DC.describe("TCS", "1d", candles(["2026-12-07 09:15"]), "chart", "Yahoo", DC.now())
            self.assertEqual(row["status"], "stale")
            self.assertIsNotNone(row["updated_at"])

    def test_intraday_early_friday_data_is_stale_and_final_interval_is_current(self):
        with patch.object(DC, "market_info", return_value=DC.market_info(self.saturday)):
            row = DC.describe("TCS", "5m", candles(["2026-12-11 09:30"]), "chart", "Yahoo")
            self.assertEqual(row["status"], "stale")
            row = DC.describe("TCS", "60m", candles(["2026-12-11 15:15"]), "chart", "Yahoo")
            self.assertEqual(row["status"], "current")

    def test_failed_chart_keeps_previous_success_evidence(self):
        with patch.object(DC, "market_info", return_value=DC.market_info(self.saturday)):
            old = DC.record_chart("TCS", "1d", candles(["2026-12-11 09:15"]))
            row = DC.record_chart("TCS", "1d", None, error="HTTP 429")
        self.assertEqual(row["latest_completed"], old["latest_completed"])
        self.assertEqual(row["updated_at"], old["updated_at"])
        self.assertEqual(row["status"], "error")

    def test_midday_response_does_not_become_complete_by_aging(self):
        noon = datetime(2026, 12, 11, 12, tzinfo=DC.IST)
        frame = candles(["2026-12-10 09:15", "2026-12-11 09:15"])
        with patch.object(B.M, "now_ist", return_value=noon), patch.object(DC, "market_info", return_value=DC.market_info(noon)):
            row = DC.record_chart("TCS", "1d", frame)
            self.assertEqual(row["latest_completed"], frame.index[0].isoformat())
        with patch.object(DC, "market_info", return_value=DC.market_info(self.saturday)):
            result = DC.snapshot("TCS")
        row = next(r for r in result["series"] if r["kind"] == "chart")
        self.assertEqual(row["status"], "stale")

    def test_invalid_saved_preferences_pause_broad_downloads(self):
        DC.SETTINGS.write_text("broken JSON")
        self.assertEqual(DC.settings()["mode"], "watched")
        self.assertIn("error", DC.settings())
        self.assertFalse(DC.allowed("INFY"))

    def test_watched_batch_rechecks_symbols_removed_while_running(self):
        DC.save_settings({"mode": "watched", "watched": ["TCS", "INFY"]})
        DC._refresh.update(state="running", completed=0, total=2, errors=0)
        def download(*args, **kwargs):
            DC.save_settings({"mode": "watched", "watched": ["TCS"]})
        with patch.object(feed, "chart", side_effect=download) as get:
            DC._refresh_worker(["TCS", "INFY"], "1d", True)
        get.assert_called_once_with("TCS", "1d", force=True)

    def test_failed_job_is_partial_without_success_timestamp(self):
        DC.begin("test", "Download", 1)
        DC.advance("test", "TCS", "timeout")
        DC.finish("test")
        self.assertEqual(DC._jobs["test"]["state"], "partial")
        self.assertIsNone(DC._jobs["test"]["last_success"])

    def test_manual_refresh_is_scoped_and_rejects_overlap(self):
        DC.save_settings({"mode": "watched", "watched": ["TCS"]})
        with patch.object(DC.threading, "Thread") as thread:
            self.assertEqual(DC.start_refresh({"watched": True, "tf": "5m"}), {"queued": True, "total": 1})
            self.assertEqual(thread.call_args.kwargs["args"], (["TCS"], "5m", True))
            with self.assertRaises(RuntimeError):
                DC.start_refresh({"sym": "INFY", "tf": "1d"})

    def test_successful_download_with_old_candles_is_reported_partial(self):
        DC._refresh.update(state="running", completed=0, total=1, errors=0)
        old = {"freshness": {"status": "stale", "completed_through": "2026-12-07T15:30:00+05:30"}}
        with patch.object(feed, "chart", return_value=old):
            DC._refresh_worker(["TCS"], "1d")
        self.assertEqual(DC._refresh["state"], "partial")
        self.assertEqual(DC._jobs["manual"]["errors"], 1)
        self.assertEqual(DC.updates_snapshot()["updates"][-1]["state"], "stale")

    def test_manual_refresh_publishes_symbol_timeframe_and_real_data_time(self):
        DC._refresh.update(state="running", completed=0, total=1, errors=0)
        result = {"freshness": {"status": "current", "completed_through": "2026-12-11T15:30:00+05:30"}}
        with patch.object(feed, "chart", return_value=result):
            DC._refresh_worker(["TCS"], "5m")
        item = DC.updates_snapshot()["updates"][-1]
        self.assertEqual((item["sym"], item["tf"], item["state"]), ("TCS", "5m", "complete"))
        self.assertEqual(item["freshness"], result["freshness"])
        self.assertEqual(item["id"], 1)

    def test_manual_failure_publishes_error_without_success_evidence(self):
        DC._refresh.update(state="running", completed=0, total=1, errors=0)
        with patch.object(feed, "chart", side_effect=ValueError("timeout")):
            DC._refresh_worker(["TCS"], "5m")
        item = DC.updates_snapshot()["updates"][-1]
        self.assertEqual(item["state"], "error")
        self.assertEqual(item["freshness"], {})

    def test_open_market_checks_price_delay_and_expected_candle_boundary(self):
        at = datetime(2026, 12, 11, 12, 20, tzinfo=DC.IST)
        info = DC.market_info(at)
        self.assertEqual(DC.current_status("2026-12-11T12:10:00+05:30", "5m", info), "stale")
        self.assertEqual(DC.current_status("2026-12-11T12:15:00+05:30", "5m", info), "current")
        row = {"status": "current"}
        DC.set_quote_age(row, "2026-12-11T12:10:00+05:30", info)
        self.assertEqual(row["status"], "stale")
        self.assertEqual(row["quote_delay_seconds"], 600)
        row = {"status": "current"}
        DC.set_quote_age(row, "2026-12-11T12:19:00+05:30", info)
        self.assertEqual(row["status"], "current")

    def test_before_first_intraday_close_previous_session_can_be_complete(self):
        info = DC.market_info(datetime(2026, 12, 14, 9, 16, tzinfo=DC.IST))
        self.assertEqual(DC.current_status("2026-12-11T15:25:00+05:30", "5m", info), "current")

    def test_cache_merge_preserves_both_concurrent_writes(self):
        a = candles(["2026-12-09 09:15"])
        b = candles(["2026-12-10 09:15"])
        with patch.object(B.M, "now_ist", return_value=self.saturday):
            threads = [threading.Thread(target=B.save, args=("TCS", "1d", frame)) for frame in (a, b)]
            for worker in threads:
                worker.start()
            for worker in threads:
                worker.join()
            result = B.load("TCS", "1d")
        self.assertEqual(len(result), 2)
        self.assertTrue(result.index.is_monotonic_increasing)

    def test_chart_and_strategy_cache_use_one_candle_per_daily_session(self):
        t = int(pd.Timestamp("2026-12-11", tz=DC.IST).timestamp())
        quote = {"open": [100, 100], "high": [105, 106], "low": [95, 95],
                 "close": [102, 104], "volume": [10, 15]}
        response = {"chart": {"result": [{"timestamp": [t, t + 33300], "meta": {},
                                          "indicators": {"quote": [quote]}}]}}
        with patch.object(feed.M, "get_json", return_value=response):
            chart = feed.chart("TCS", "1d", force=True)
        self.assertEqual([bar["close"] for bar in chart["candles"]], [104])
        self.assertEqual(B.load("TCS", "1d").close.tolist(), [104])

    def test_chart_validation_prevents_invalid_cache_replacement(self):
        t = int(pd.Timestamp("2026-12-11 09:15", tz=DC.IST).timestamp())
        invalid = {"chart": {"result": [{"timestamp": [t], "meta": {}, "indicators": {"quote": [
            {"open": [100], "high": [90], "low": [95], "close": [102], "volume": [1]}]}}]}}
        with patch.object(feed.M, "get_json", return_value=invalid):
            with self.assertRaisesRegex(ValueError, "inconsistent"):
                feed.chart("TCS", "1d", force=True)
        self.assertFalse(B.path("TCS", "1d").exists())
        self.assertEqual(DC._series[("TCS", "1d")]["status"], "error")

    def test_status_does_not_download_and_reports_missing_cache(self):
        with patch.object(feed.M, "get", side_effect=AssertionError("Status must not download")):
            result = DC.snapshot("TCS")
        self.assertTrue(all(row["status"] == "missing" for row in result["series"]))
        self.assertEqual(result["summary"]["cached_files"], 0)

    def test_sector_history_downloads_only_watched_and_does_not_mark_stale_success(self):
        DC.save_settings({"mode": "watched", "watched": ["TCS"]})
        root = Path(self.tmp.name) / "history"
        root.mkdir()
        state = {"list": {"TCS": {}, "INFY": {}}, "hist": {}, "progress": ""}
        with patch.object(U, "U", state), patch.object(U, "HIST", root), patch.object(U, "YAHOO", {}), \
             patch.object(U, "yahoo_daily", return_value=candles(["2026-12-07 09:15"])) as download, \
             patch.object(DC, "market_info", return_value=DC.market_info(self.saturday)), patch.object(U.time, "sleep"):
            U.build_history(log=lambda _: None)
        download.assert_called_once_with("TCS.NS")
        self.assertEqual(DC._jobs["history"]["state"], "partial")
        self.assertIsNone(DC._jobs["history"]["last_success"])


if __name__ == "__main__":
    unittest.main()
