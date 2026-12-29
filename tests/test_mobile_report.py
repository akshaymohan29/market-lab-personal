import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from lab import mobile_report as mobile

NOW = datetime(2026, 12, 24, 8, tzinfo=mobile.news.M.IST)


class MobileReportTests(unittest.TestCase):
    def test_only_fetch_fresh_detailed_filings(self):
        row = dict(source=mobile.news.NSE, category="New orders", title="Wins ₹150 crore order",
                   time=NOW.isoformat())
        groups = {"ABC": [row], "OLD": [{**row, "time": (NOW - timedelta(hours=25)).isoformat()}],
                  "TEXT": [{**row, "title": "Wins an order"}], "RSS": [{**row, "source": "Mint"}]}
        self.assertEqual(mobile.candidates(groups, NOW), {"ABC"})

    def test_rate_limit_stops_remaining_downloads(self):
        with patch.object(mobile.bars, "download", side_effect=HTTPError("", 429, "", {}, None)) as fetch:
            self.assertEqual(mobile.fetch_history(["NIFTY", "ABC"], "2026-12-23"), {"NIFTY", "ABC"})
            fetch.assert_called_once()

    def test_pause_does_not_present_an_empty_pass_or_reuse_picks(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(mobile, "DB", Path(tmp)/"test.db"), \
                patch.object(mobile.news.M, "holidays"), patch.object(mobile, "fetch_history", return_value={"NIFTY"}), \
                patch.object(mobile.news, "collect", return_value=([], {}, {}, [])):
            result = mobile.scan(NOW)
            rendered = mobile.render(result)
            self.assertIn("Scan paused", rendered)
            self.assertNotIn("No stocks qualified", rendered)
            self.assertIn("No qualifying filings", mobile.tracking())
            self.assertFalse(mobile.observations())
