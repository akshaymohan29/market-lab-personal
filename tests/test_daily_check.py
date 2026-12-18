import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from lab import daily_check as check

DAY = date(2025, 1, 3)
CSV = (b"SYMBOL,SERIES,DATE1,OPEN_PRICE,HIGH_PRICE,LOW_PRICE,CLOSE_PRICE,TTL_TRD_QNTY,PREV_CLOSE\n"
       b"ABC,EQ,03-Jan-2025,100,110,99,108,501,100\n")


class DailyCheck(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.path = self.root / "ABC.pkl"
        self.data = pd.DataFrame([[99,101,98,100,400],[100,110,99,108,501]],
                                 columns=check.FIELDS,
                                 index=pd.date_range("2025-01-02 09:15", periods=2, tz=check.dc.IST))
        self.data.iloc[:1].to_pickle(self.path)
        self.original = self.path.read_bytes()
        self.ref = check.reference(CSV, DAY)
        self.download = self.enterContext(patch.object(check.bars, "download", return_value=self.data))
        self.enterContext(patch.object(check.dc, "allowed", return_value=True))

    def inspect(self, repair=True, limit=5):
        return check.inspect(self.path, DAY, self.ref, repair, self.root, [limit])[0]

    def test_dry_run_and_budget(self):
        self.assertEqual(self.inspect(False), "review")
        self.assertEqual(self.inspect(limit=0), "review")
        self.download.assert_not_called()
        self.assertEqual(self.original, self.path.read_bytes())

    def test_append_backup_and_repeat(self):
        self.assertEqual(self.inspect(), "repaired")
        self.assertEqual((self.root/"backups"/self.path.name).read_bytes(), self.original)
        self.assertEqual(self.inspect(), "ok")
        self.assertEqual(self.download.call_count, 1)

    def test_invalid_bar_replaced_only_after_confirmation(self):
        bad = self.data.copy()
        bad.iloc[-1,1] = 20
        bad.to_pickle(self.path)
        self.download.return_value = bad
        self.assertEqual(self.inspect(), "review")
        self.download.return_value = self.data
        self.assertEqual(self.inspect(), "repaired")
        self.assertEqual(self.inspect(), "ok")

    def test_valid_disagreements_are_preserved(self):
        self.data.to_pickle(self.path)
        self.ref.loc["ABC","volume"] += 1
        self.assertEqual(self.inspect(), "volume")
        self.ref.loc["ABC","close"] -= 1
        self.assertEqual(self.inspect(), "review")
        self.download.assert_not_called()

    def test_wrong_day_or_duplicate(self):
        with self.assertRaises(ValueError):
            check.reference(CSV, date(2025,1,4))
        with self.assertRaises(ValueError):
            check.reference(CSV + CSV.splitlines(True)[1], DAY)

    def test_prior_close_or_adjustment_mismatch(self):
        self.ref.loc["ABC","PREV_CLOSE"] = 200
        self.assertEqual(self.inspect(), "review")
        self.download.assert_not_called()

    def test_failed_verification_rolls_back(self):
        with patch.object(pd.testing, "assert_frame_equal", side_effect=[None, AssertionError("broken")]):
            with self.assertRaises(AssertionError):
                self.inspect()
        self.assertEqual(self.path.read_bytes(), self.original)

    def test_concurrent_update_preserved(self):
        stamp = check.version(self.path)
        self.data.to_pickle(self.path)
        with self.assertRaises(RuntimeError):
            check.commit(self.path, self.data.iloc[:1], stamp, self.root/"backups")
        self.assertEqual(self.inspect(), "ok")
