import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd
from lab import bars as B


class CompletionTests(unittest.TestCase):
    def test_daily_cache_merges_different_timestamps_for_one_ist_session(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(B, "ROOT", Path(tmp)):
            path = B.path("TEST", "1d")
            path.parent.mkdir()
            legacy = pd.DatetimeIndex(["2026-11-20", "2026-11-20 09:15", "2026-11-23 09:15"])
            pd.DataFrame({"close": [99, 100, 110]}, index=legacy).to_pickle(path)
            self.assertEqual(B.load("TEST", "1d").close.tolist(), [100, 110])
            # Midnight in India appears as the previous date in a UTC download.
            fresh = pd.DatetimeIndex(["2026-11-22 18:30", "2026-11-23 18:30"], tz="UTC")
            B.save("TEST", "1d", pd.DataFrame({"close": [120, 130]}, index=fresh))
            result = B.load("TEST", "1d")
            self.assertEqual(result.index.day.tolist(), [20, 23, 24])
            self.assertEqual(result.close.tolist(), [100, 120, 130])

    def test_daily_close_boundary(self):
        df = pd.DataFrame({'close': [100]}, index=pd.DatetimeIndex(['2026-12-11 09:15'], tz='Asia/Kolkata'))
        self.assertTrue(B.completed_bars(df, '1d', '2026-12-11 15:29').empty)
        self.assertEqual(len(B.completed_bars(df, '1d', '2026-12-11 15:30')), 1)

    def test_intraday_close_boundary(self):
        df = pd.DataFrame({'close': [100]}, index=pd.DatetimeIndex(['2026-12-11 10:00'], tz='Asia/Kolkata'))
        self.assertTrue(B.completed_bars(df, '5m', '2026-12-11 10:04').empty)
        self.assertEqual(len(B.completed_bars(df, '5m', '2026-12-11 10:05')), 1)

    def test_legacy_midday_snapshot_stays_incomplete(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(B, 'ROOT', Path(tmp)):
            p = B.path('TEST', '1d')
            p.parent.mkdir()
            pd.DataFrame({'close': [100, 101]}, index=pd.DatetimeIndex(['2026-12-10', '2026-12-11'], tz='Asia/Kolkata')).to_pickle(p)
            stamp = pd.Timestamp('2026-12-11 12:00', tz='Asia/Kolkata').timestamp()
            os.utime(p, (stamp, stamp))
            self.assertTrue(B.cache_needs_refresh(p, '1d', now='2026-12-11 16:00'))
            with patch.object(B.M, 'now_ist', return_value=pd.Timestamp('2026-12-12', tz='Asia/Kolkata')):
                self.assertEqual(len(B.load('TEST', '1d')), 1)
