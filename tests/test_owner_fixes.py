"""Regression checks for the two owner fixes carried into the local build."""

import unittest
from unittest.mock import patch

import pandas as pd

from lab import research
from sm import feed


class CompanyResearchTests(unittest.TestCase):
    def test_similar_company_is_skipped_in_favor_of_requested_company(self):
        search = {"query": {"search": [{"title": "HDFC Life"}, {"title": "HDFC Bank"}]}}
        life = {"extract": "HDFC Life is an Indian life insurance company."}
        bank = {"extract": "HDFC Bank is an Indian bank. It was founded in 1994."}
        with patch.object(research.M, "get_json", side_effect=[search, life, bank]):
            self.assertEqual(research.wiki("HDFC Bank Limited")["title"], "HDFC Bank")

    def test_shared_prefix_does_not_identify_a_company(self):
        self.assertFalse(research._wiki_matches(
            "Tata Motors Limited", "Tata Motors Finance", "Tata Motors Finance is a finance company."
        ))
        self.assertTrue(research._wiki_matches(
            "The N & T Limited", "N and T", "The N and T is a company."
        ))


class LiveMinuteTests(unittest.TestCase):
    def test_broker_minutes_belong_to_the_current_ist_day(self):
        now = pd.Timestamp("2026-12-29 09:20", tz="Asia/Kolkata")
        dates = pd.DatetimeIndex([now - pd.Timedelta(days=1), now - pd.Timedelta(minutes=1), now])
        public = pd.Series([10, 11, 12], index=dates.tz_convert("UTC"))
        broker_minutes = {int(dates[0].timestamp()): 99, int(dates[2].timestamp()): 13}
        with patch.object(feed.M, "now_ist", return_value=now), patch.object(
            feed.LP, "minute_closes", return_value=broker_minutes
        ):
            merged, live = feed._live_closes("TEST", public, ("angel", True))
            broker_minutes.pop(int(now.timestamp()))
            fallback, stale = feed._live_closes("TEST", public, ("angel", True))
        self.assertTrue(live)
        self.assertEqual(merged.tolist(), [11, 13])
        self.assertFalse(stale)
        self.assertIs(fallback, public)
