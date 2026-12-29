import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

from lab import news_outcomes, news_picker as news, news_selection as selection, news_sentiment


NOW = datetime(2026, 12, 24, 8, tzinfo=news.M.IST)
NAMES = {"TCS": "Tata Consultancy Services Limited", "LT": "Larsen & Toubro Limited",
         "LTF": "L&T Finance Limited", "INFY": "Infosys Limited", "IOB": "Indian Overseas Bank",
         "SBIN": "State Bank of India", "SBILIFE": "SBI Life Insurance Company Limited"}
ORDER = "Bagging/Receiving of orders/contracts"


def item(title, number=0, hours=0, **extra):
    source = news.NSE if "sym" in extra else "Mint"
    return news.story(source, title, f"https://news.example/{number}", NOW - timedelta(hours=hours), **extra)


class NewsPickerTests(unittest.TestCase):
    def screen(self, *items):
        return news.screen(items, NAMES, NOW, {})

    def test_matches_whole_unique_names_and_prefers_longest(self):
        match = news.company_matcher({**NAMES, "A1": "Example Industries Ltd", "A2": "Example Industries Limited"})
        self.assertEqual(match("TCS and Infosys"), {"TCS", "INFY"})
        self.assertEqual(match("L&T Finance wins contract"), {"LTF"})
        self.assertEqual(match("Larsen and Toubro"), {"LT"})
        self.assertEqual(match("SBI Life Insurance Company"), {"SBILIFE"})
        self.assertFalse(match("Example Industries wins order"))
        self.assertFalse(match("ATCS and Infosystems shares gain"))

    def test_preserves_event_date_and_rejects_repeated_commentary(self):
        groups, context, market, reviewed = news.group_stories([
            item("Analyst top pick Infosys", 1),
            item("Disclosure under Regulation 30", 2, 10, sym="INFY", subject=ORDER),
            item("TCS wins a major contract", 3, 3),
            item("TCS wins a major contract!", 4, 4),
            item("Infosys wins a contract", 5, 37),
            item("L&T wins order", 6, -1),
            item("Sensex and Nifty rally", 7, 2)], NAMES, NOW)
        self.assertEqual(reviewed, 5)
        self.assertEqual(set(groups), {"INFY", "TCS"})
        self.assertEqual([s["category"] for s in groups["INFY"]], ["New orders", "Analyst view"])
        self.assertEqual(len(groups["TCS"]), 1)
        self.assertEqual(len(context["TCS"]), 2)
        self.assertEqual(len(market), 1)

    def test_ambiguous_or_negative_titles_do_not_create_picks(self):
        for title in ("TCS wins contract from Infosys", "L&T may win a new order", "TCS denies winning order",
                      "TCS bags order but misses estimates", "TCS stock jumps 10%", "Infosys profit falls",
                      "Infosys not awarded order", "Will Infosys win new orders?", "SBI gets tax demand order",
                      "Infosys profit up despite sales decline", "Company wins project as Nifty rises",
                      "Local supplier wins contract from TCS", "TCS board to consider buyback"):
            with self.subTest(title=title):
                self.assertFalse(news.group_stories([item(title)], NAMES, NOW)[0])
        for subject in ("Action(s) taken or orders passed", "Trading Window", "Postponement of commercial production/operations"):
            self.assertFalse(news.group_stories([item("TCS secures order", sym="TCS", subject=subject)], NAMES, NOW)[0])
        self.assertFalse(news.group_stories([item("Contract cancelled", sym="INFY", subject=ORDER)], NAMES, NOW)[0])

    def test_named_broker_lists_and_event_labels(self):
        report = self.screen(item("Broker's top stock picks for 2027 include SBI, TCS"))
        self.assertEqual(report["picks"], [])
        self.assertEqual(self.screen(item("Broker names TCS its top pick"))["picks"], [])
        for title, label in [
            ("TCS profit jumps 12%", "Earnings"), ("TCS receives approval for expansion", "Approval"),
            ("L&T signs strategic pact", "Partnership"), ("L&T announces ₹300 crore share buyback", "Buyback"),
            ("Infosys doubles production capacity", "Expansion"), ("TCS starts commercial production", "Production start")
        ]:
            with self.subTest(title=title):
                self.assertEqual(news.catalyst(item(title)), label)

    def test_rss_requires_dates_and_safe_links(self):
        parts = ["<rss><channel>"]
        for date, url in [("bad date", "https://example.org"), ("Thu, 24 Dec 2026 01:00:00 GMT", "javascript:foo"),
                          ("Thu, 24 Dec 2026 01:00:00 GMT", "https://example.org/news")]:
            parts.append(f"<item><pubDate>{date}</pubDate><link>{url}</link><title>L&amp;T wins order</title></item>")
        with patch.object(news.M, "get", return_value="".join(parts) + "</channel></rss>"):
            stories = news.headlines("Mint")
        self.assertEqual(len(stories), 1)
        self.assertEqual(stories[0]["title"], "L&T wins order")
        self.assertEqual(stories[0]["time"], "2026-12-24T06:30:00+05:30")

    def test_nse_issuer_outside_cached_universe_and_invalid_links(self):
        raw = dict(an_dt="23-Dec-2026 21:00:00", symbol="COMPANY", sm_name="Company Ltd", desc="Press Release",
                   attchmntText='Company has informed the Exchange, titled "Company wins order".',
                   attchmntFile="https://example.org/doc.pdf")
        with patch.object(news.M, "get_json", return_value=[raw, {}, {**raw, "symbol": "../bad"},
                                                            {**raw, "attchmntFile": None}]) as get:
            stories = news.filings(NOW)
        self.assertIn("from_date=22-12-2026", get.call_args.args[0])
        self.assertEqual(len(stories), 2)
        self.assertTrue(stories[1]["risk_only"])
        self.assertEqual(stories[0]["title"], "Company wins order")
        self.assertEqual(set(news.group_stories(stories, NAMES, NOW)[0]), {"COMPANY"})

    def test_prices_require_expected_session_and_convert_lakhs_to_crores(self):
        data = b"""SYMBOL, SERIES, DATE1, PREV_CLOSE, CLOSE_PRICE, TURNOVER_LACS
TCS, EQ, 23-Dec-2026, 100, 106, 325
INFY, EQ, 22-Dec-2026, 100, 105, 30
MISSING, EQ, 23-Dec-2026, 100, -, 325
BAD, BE, 23-Dec-2026, 0, 60, 10
INVALID, EQ, 23-Dec-2026, 100, NaN, 15
"""
        with patch.object(news.M, "get", return_value=data), patch.object(news.DC, "market_info", return_value={"expected_daily":"2026-12-23"}):
            prices = news.daily_prices(NOW)
        self.assertEqual(list(prices), ["TCS"])
        self.assertEqual(prices["TCS"]["change"], 6)
        self.assertEqual(prices["TCS"]["turnover_cr"], 3.25)
        result = news.screen([item("TCS wins contract")], NAMES, NOW, prices)
        self.assertEqual(prices["TCS"]["close"], 106)
        self.assertEqual(result["picks"], [])

    def test_source_failure_keeps_other_sources_and_never_exposes_exceptions(self):
        with patch.object(news, "filings", side_effect=TimeoutError("private error")), \
             patch.object(news, "companies", return_value=NAMES), \
             patch.object(news, "daily_prices", return_value={}), \
             patch.object(news, "headlines", side_effect=lambda key: [item("TCS wins contract")] if key == "Mint" else []):
            rows, names, prices, coverage = news.collect(NOW)
        self.assertEqual(len(rows), 1)
        self.assertEqual(names, NAMES)
        self.assertNotIn("private error", json.dumps(coverage))
        self.assertEqual(coverage[0]["status"], "Feed unavailable")

    def test_ist_schedule_boundaries_across_midnight(self):
        for delta, expected in [(-1, -13), (0, 0), (10, 0), (11, 11), (23, 11), (24, 24)]:
            at = NOW + timedelta(hours=delta)
            self.assertEqual(news.slot(at.astimezone(timezone.utc)), NOW + timedelta(hours=expected))

    def test_deduplicates_scans_preserves_failed_snapshot_and_limits_history(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(news, "OUTPUT", Path(folder)/"out.json"), \
             patch.object(news_outcomes, "DB", Path(folder)/"reports"/"outcomes.sqlite3"), \
             patch.object(news, "collect", return_value=([item("TCS wins contract")], NAMES, {}, [])) as fetch:
            morning = news.refresh(NOW)
            self.assertEqual(news.refresh(NOW + timedelta(hours=2), due=True), morning)
            fetch.assert_called_once()
            evening = NOW + timedelta(hours=11)
            self.assertEqual(morning["next"], evening.isoformat())
            fetch.return_value = ([], {}, {}, [])
            failure = news.refresh(evening, due=True)
            self.assertTrue(failure["failed"])
            self.assertEqual(failure["runs"], morning["runs"])
            fetch.return_value = ([item("No matching news")], NAMES, {}, [])
            saved = news.refresh(evening, due=True)
            self.assertFalse(saved["failed"])
            self.assertEqual(saved["runs"][0]["picks"], [])
            self.assertEqual(saved["runs"][1], morning["runs"][0])
            self.assertEqual(saved["next"], (NOW + timedelta(days=1)).isoformat())
            updated = news.refresh(NOW + timedelta(days=1))
            self.assertEqual(len(updated["runs"]), 2)
            with self.assertRaises(ValueError):
                news.save({"bad": float("nan")})
            self.assertEqual(json.loads(news.OUTPUT.read_text()), updated)
            self.assertEqual(list(Path(folder).glob("*.json")), [news.OUTPUT])
            self.assertFalse(list(Path(folder).glob("*.tmp")))


class SelectionTests(unittest.TestCase):
    def patched(self, obj):
        self.addCleanup(obj.stop)
        return obj.start()

    def setUp(self):
        dates = pd.bdate_range(end="2026-12-23", periods=50, tz=news.M.IST)
        self.nifty = pd.DataFrame({"close": np.linspace(100, 105, 50)}, index=dates)
        self.stock = pd.DataFrame({"close": np.linspace(90, 110, 50), "volume": 2_000_000}, index=dates)
        self.price = {"session": "2026-12-23", "close": 110, "turnover_cr": 22, "change": 0.37}
        self.filing = item("TCS wins ₹120 crore order for data centres", 1, 3, sym="TCS", subject=ORDER)
        self.positive = {"positive": .92, "negative": .01, "neutral": .07}
        self.neutral = {"positive": .03, "negative": .01, "neutral": .96}
        self.negative = {"positive": .01, "negative": .96, "neutral": .03}
        self.scores = self.patched(patch.object(news_sentiment, "score",
            side_effect=lambda texts: {text: self.positive for text in texts}))
        self.patched(patch.object(selection.DC, "market_info", return_value={"expected_daily": "2026-12-23"}))
        self.patched(patch.object(selection.bars, "load",
            side_effect=lambda sym, tf: self.nifty if sym == "NIFTY" else self.stock))

    def scan(self, *rows, coverage=()):
        return news.screen(rows or [self.filing], NAMES, NOW, {"TCS": self.price}, coverage)

    def test_good_filing_is_ranked_once_and_prior_close_is_not_confirmation(self):
        result = self.scan(self.filing, {**self.filing, "link": "https://example.org/reprint"})
        self.assertEqual(len(result["picks"]), 1)
        pick = result["picks"][0]
        self.assertTrue(pick["trend"]["after_close"])
        self.assertGreater(pick["trend"]["excess_20"], 0)
        self.assertEqual(pick["sentiment"], self.positive)
        self.assertEqual(len(pick["stories"]), 1)
        self.assertFalse(result["pause"])

    def test_strong_sentiment_cannot_rescue_vague_or_speculative_events(self):
        for title in ["TCS wins an order", "TCS wins a conditional ₹110 crore order",
                      "TCS may win ₹130 crore order", "TCS signs a non-binding agreement worth ₹100 crore"]:
            self.assertEqual(self.scan({**self.filing, "title":title})["picks"], [])
        self.assertEqual(self.scan(item("TCS wins ₹500 crore order"))["picks"], [])
        self.assertEqual(self.scan(item("TCS wins ₹500 crore order", hours=25, sym="TCS", subject=ORDER))["picks"], [])
        self.assertEqual(self.scan(item("TCS receives FDA approval for tablets", sym="TCS", subject="Press Release"))
                         ["picks"][0]["sym"], "TCS")

    def test_model_and_conflicting_reports_each_have_a_veto(self):
        for title in ["TCS contract cancelled", "TCS denies receiving the order", "TCS receives tax demand",
                      "TCS profit falls 4%", "TCS did not receive the contract"]:
            with self.subTest(title=title):
                blocked = self.scan(self.filing, item(title, 2))
                self.assertEqual(blocked["excluded"]["Conflicting or adverse news"], 1)
                self.assertFalse(blocked["picks"])
        withdrawn = item("Order withdrawn", 5, sym="TCS", subject="Updates", risk_only=True)
        withdrawn.pop("link")
        self.assertFalse(self.scan(self.filing, withdrawn)["picks"])
        self.scores.side_effect = lambda texts: {s: self.negative if "outlook" in s else self.positive for s in texts}
        self.assertFalse(self.scan(self.filing, item("TCS outlook under pressure", 2))["picks"])
        self.assertTrue(self.scan(self.filing, item("Infosys outlook under pressure", 2))["picks"])
        self.scores.side_effect = lambda texts: {s: self.neutral for s in texts}
        self.assertEqual(self.scan()["excluded"]["Weak or neutral sentiment"], 1)

    def test_reprints_do_not_rejuvenate_old_filing(self):
        old = {**self.filing, "time": (NOW - timedelta(hours=31)).isoformat()}
        self.assertFalse(self.scan(self.filing, old)["picks"])

    def test_missing_model_or_failed_feed_pauses_instead_of_falling_back(self):
        self.scores.side_effect = FileNotFoundError()
        for result in [self.scan(), self.scan(coverage=[{"source": "Mint", "status": "HTTP 429"}])]:
            self.assertTrue(result["pause"])
            self.assertEqual(result["picks"], [])

    def test_no_selection_on_stale_untradeable_or_missing_data(self):
        for overrides in [{"turnover_cr": 5}, {"session": "2026-12-22"}, {"close": 240}, {"change": -6}]:
            with patch.dict(self.price, overrides):
                self.assertFalse(self.scan()["picks"])
        self.stock["volume"] = 100
        self.assertEqual(self.scan()["excluded"]["Low typical turnover"], 1)
        self.stock = self.stock.iloc[:-1]
        self.assertEqual(self.scan()["excluded"]["Missing or misaligned stock history"], 1)
        self.nifty = self.nifty.iloc[:-1]
        self.assertFalse(self.scan()["picks"])

    def test_market_relative_strength_and_post_event_volume(self):
        before = {**self.filing, "time": "2026-12-23T11:00:00+05:30"}
        self.assertFalse(self.scan(before)["picks"])
        self.stock.loc[self.stock.index[-1], "volume"] = 4_000_000
        self.assertFalse(self.scan(before)["picks"][0]["trend"]["after_close"])
        self.nifty["close"] = np.linspace(105, 100, 50)
        self.assertEqual(self.scan()["excluded"]["Nifty below its 50-session average"], 1)
        self.nifty["close"] = np.linspace(60, 110, 50)
        self.assertEqual(self.scan()["excluded"]["Weak trend or relative strength"], 1)

    def test_rank_is_deterministic_and_never_pads_to_three(self):
        rows = [item(f"{sym} wins INR 100 crore order", i, sym=sym, subject=ORDER)
                for i, sym in enumerate(["AAA", "CCC", "BBB", "DDD"])]
        prices = {r["sym"]: self.price for r in rows}
        with patch.object(selection, "technicals", side_effect=lambda sym, *args:
                          ({"excess_20": {"CCC": 12, "DDD": 9, "AAA": 1, "BBB": 1}[sym]}, None)):
            for inputs in (rows, rows[::-1]):
                result = news.screen(inputs, {}, NOW, prices)
                self.assertEqual([p["sym"] for p in result["picks"]], ["CCC", "DDD", "AAA"])
                self.assertEqual(sum(result["excluded"].values()), 1)


class ForwardTests(unittest.TestCase):
    def setUp(self):
        self.dates = pd.bdate_range(start="2026-12-01", periods=8, tz=news.M.IST)
        self.index = pd.DataFrame({"open": 100, "close": 101}, index=self.dates)
        self.stock = pd.DataFrame({"open": 100, "close": range(100, 108)}, index=self.dates)

    def test_only_full_sessions_after_the_scan_and_no_skipping_missing_bars(self):
        pre = self.dates[1] + timedelta(hours=8)
        self.assertEqual(news_outcomes.outcome(self.index, self.stock, pre)[0], "2026-12-02")
        during = pre + timedelta(hours=3)
        measured = news_outcomes.outcome(self.index, self.stock, during)
        self.assertEqual(measured[:2], ("2026-12-03", "2026-12-09"))
        self.assertAlmostEqual(measured[2] - measured[3], 5)
        self.assertIsNone(news_outcomes.outcome(self.index, self.stock.drop(self.dates[3]), during))
        self.assertIsNone(news_outcomes.outcome(self.index.iloc[:-2], self.stock, during))

    def test_repeated_run_never_resets_or_duplicates_first_observation(self):
        first = self.dates[1] + timedelta(hours=8)
        pick = {"sym":"TCS", "stories":[{"link":"https://example.org/filing"}], "sentiment":{"positive":0.93}}
        run = {"picks":[pick], "as_of":first.isoformat()}
        def history(sym, at):
            frame = self.index if sym == "NIFTY" else self.stock
            return frame.loc[frame.index < at]
        with tempfile.TemporaryDirectory() as folder, patch.object(news_outcomes, "DB", Path(folder)/"trial.db"), \
             patch.object(news_outcomes, "history", side_effect=history):
            self.assertEqual(news_outcomes.record([run], first)["pending"], 1)
            later = self.dates[-1]
            repeat = {**run, "as_of":later.isoformat()}
            result = news_outcomes.record([repeat], later)
            self.assertEqual(result, {"completed":1, "pending":0, "beat":1, "mean_excess":4.0})
            self.assertEqual(news_outcomes.record([repeat], later), result)
