import io
import json
import os
import sqlite3
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit

from sm import institutional_flows as flows


def at(stamp):
    return datetime.fromisoformat(stamp).replace(tzinfo=flows.DC.IST)


def row(session, buy, sell):
    return {"time_stamp": int(at(session).timestamp() * 1000), "buy_amount": buy, "sell_amount": sell}


class InstitutionalFlowTests(unittest.TestCase):
    def setUp(self):
        tmp = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(flows, "CACHE", tmp / "flows.sqlite3"))
        self.enterContext(patch.object(flows.UP, "DATABASE", tmp / "budget.sqlite3"))
        self.enterContext(patch.object(flows.DC, "DATA", tmp))
        self.enterContext(patch.dict(os.environ, {flows.UP.TOKEN_NAME:"fixture", "INDIATRADE_UPSTOX_DAILY_LIMIT":"100"}))
        self.budget = flows.UP.store()
        provider, store_module = flows.UP.adapter()
        self.market_class = provider["UpstoxMarket"]
        self.factory = Mock()
        self.enterContext(patch.object(flows.UP, "adapter", return_value=(
            {**provider, "UpstoxMarket":self.factory}, store_module
        )))
        self.now = at("2026-12-17T19:00")
        self.broker = self.factory.return_value
        self.broker.get.side_effect = self.fetch

    def use_mock_transport(self, respond):
        """Exercise the real adapter and shared limits, replacing only HTTP."""
        transport = Mock(side_effect=respond)

        def client(token, budget):
            market = self.market_class(token, budget)
            market.opener.open = transport
            return market

        self.factory.side_effect = client
        return transport

    @staticmethod
    def response(session):
        payload = {flows.SEGMENT: [row(session, 101.01, 101)]}
        return io.BytesIO(json.dumps({"status": "success", "data": payload}).encode())

    def fetch(self, path):
        self.assertEqual(parse_qs(urlsplit(path).query), {"data_type":["NSE_EQ|CASH"], "interval":["1D"]})
        self.budget.reserve(now=self.now.timestamp())
        fii = urlsplit(path).path.endswith("/fii")
        prior_buy, prior_sell = ("15165.96", "13181.55") if fii else ("16890.94", "17317.30")
        return {flows.SEGMENT: [row("2026-12-17", "1500", "1750" if fii else "1010"),
                               row("2026-12-16", prior_buy, prior_sell),
                               row("2026-12-18", "17000", "16000"),
                               row("2026-12-15", "NaN", "16000")]}

    def test_reads_and_concurrent_tabs_reuse_two_budgeted_requests(self):
        with ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(lambda _: flows.report(self.now), range(16)))
        report = flows.report(self.now)
        self.assertEqual(report["rows"]["FII"]["net"], -250)
        self.assertEqual(report["rows"]["DII"]["net"], 490)
        self.assertEqual(report["rows"]["FII"]["session"], "2026-12-17")
        self.assertEqual(report["rows"]["FII"]["history"], 1)
        self.assertFalse(report["rows"]["FII"]["high"])
        self.assertEqual(self.broker.get.call_count, 2)
        self.assertEqual(self.budget.usage(self.now.timestamp())["today"], 2)

    def test_reports_before_publication_and_after_failure_use_cache(self):
        self.now = at("2026-12-17T16:30")
        report = flows.report(self.now)
        self.assertEqual(report["expected"], "2026-12-17")
        self.assertEqual(report["eligible"], "2026-12-16")
        self.assertEqual(report["rows"]["FII"], {
            "session": "2026-12-16", "buy": 15165.96, "sell": 13181.55,
            "net": 1984.41, "high": False, "history": 0,
        })
        self.assertEqual(report["rows"]["DII"]["net"], -426.36)
        self.assertEqual(report["attempted"], ["DII", "FII"])
        self.broker.get.side_effect = ValueError("Temporary provider issue")
        report = flows.report(at("2026-12-17T19:00"))
        self.assertEqual(report["rows"]["DII"]["session"], "2026-12-16")
        self.assertEqual(self.broker.get.call_count, 2)
        flows.report(at("2026-12-18T19:00"))
        flows.report(at("2026-12-18T19:05"))
        self.assertEqual(self.broker.get.call_count, 4)

    def test_feature_respects_shared_cutoff(self):
        self.budget.set_daily_budget(3, self.now.timestamp())
        self.budget.reserve(now=self.now.timestamp())
        report = flows.report(self.now)
        self.assertTrue(report["paused"])
        self.assertIsNotNone(report["rows"]["FII"])
        self.assertIsNone(report["rows"]["DII"])
        self.assertEqual(self.broker.get.call_count, 1)
        flows.report(self.now)
        self.assertEqual(self.broker.get.call_count, 1)
        self.assertTrue(self.budget.usage(self.now.timestamp())["policy"]["stopped"])

    def test_cache_respects_publication_cutoff_and_indian_date(self):
        flows.report(self.now)
        before = flows.report(at("2026-12-17T18:29:59").astimezone(timezone.utc))
        after = flows.report(at("2026-12-17T18:30:00").astimezone(timezone.utc))
        self.assertEqual(before["rows"]["FII"]["session"], "2026-12-16")
        self.assertEqual(after["rows"]["FII"]["session"], "2026-12-17")
        self.assertEqual(self.broker.get.call_count, 2)

    def test_provider_cooldown_defers_both_requests(self):
        with patch("time.time", return_value=self.now.timestamp()):
            self.budget.cooldown(60)
        self.assertTrue(flows.report(self.now)["paused"])
        self.broker.get.assert_not_called()
        self.now = at("2026-12-17T19:02")
        self.assertEqual(flows.report(self.now)["rows"]["FII"]["net"], -250)
        self.assertEqual(self.broker.get.call_count, 2)

    def test_rolling_limit_does_not_spend_an_unsent_request(self):
        transport = self.use_mock_transport(lambda *a, **kw: self.response("2026-12-17"))
        for _ in range(9):
            self.budget.reserve(now=self.now.timestamp())
        with patch("time.time", return_value=self.now.timestamp()):
            limited = flows.report(self.now)
        self.assertEqual(transport.call_count, 1)
        self.assertTrue(limited["paused"])
        self.assertEqual(limited["attempted"], ["FII"])
        self.assertEqual(limited["rows"]["FII"]["net"], 0.01)
        self.assertIsNone(limited["rows"]["DII"])
        later = self.now + timedelta(minutes=5)
        with patch("time.time", return_value=later.timestamp()):
            result = flows.report(later)
        self.assertFalse(result["paused"])
        self.assertEqual(result["rows"]["DII"]["net"], 0.01)
        self.assertEqual(transport.call_count, 2)
        self.assertEqual(self.budget.usage(later.timestamp())["today"], 11)

    def test_refresh_crossing_midnight_stops_before_next_request(self):
        self.now = at("2026-12-17T23:59:59")

        def slow_response(*args, **kwargs):
            start = self.now
            self.now += timedelta(seconds=2)
            return self.response(start.date().isoformat())

        transport = self.use_mock_transport(slow_response)
        with patch.object(flows, "datetime", wraps=datetime) as clock, patch(
            "time.time", side_effect=lambda: self.now.timestamp()
        ):
            clock.now.side_effect = lambda tz: self.now.astimezone(tz)
            first = flows.report()
            self.assertEqual(first["attempted"], ["FII"])
            self.assertEqual(transport.call_count, 1)
            self.now = at("2026-12-18T19:00")
            self.assertEqual(flows.report()["attempted"], ["DII", "FII"])
            flows.report()
        self.assertEqual(transport.call_count, 3)
        self.assertEqual(self.budget.usage(self.now.timestamp())["today"], 2)

    def test_failed_requests_keep_cache_and_report_error_until_next_day(self):
        flows.report(at("2026-12-16T19:00"))
        transport = self.use_mock_transport([
            HTTPError("local", 401, "private provider detail", {}, io.BytesIO()),
            io.BytesIO(b'{"status":"success","data":{}}'),
        ])
        for minute in (0, 5):
            result = flows.report(self.now + timedelta(minutes=minute))
            self.assertIn("failed", result["error"])
            self.assertNotIn("private provider detail", str(result))
            self.assertEqual(result["rows"]["FII"]["net"], 1984.41)
            self.assertEqual(result["rows"]["DII"]["net"], -426.36)
        self.assertEqual(transport.call_count, 2)
        transport.side_effect = lambda *a, **kw: self.response("2026-12-18")
        self.assertNotIn("error", flows.report(at("2026-12-18T19:00")))

    def test_invalid_payload_is_distinct_from_empty_or_not_yet_eligible(self):
        self.broker.get.side_effect = [
            {flows.SEGMENT: [{"wrong_field": 123}, row("2026-12-17", "NaN", 200)]},
            {flows.SEGMENT: [row("2026-12-18", 2, 1)]},
            {flows.SEGMENT: []}, {flows.SEGMENT: []},
        ]
        report = flows.report(self.now)
        self.assertEqual(report["failed"], ["FII"])
        self.assertIn("FII refresh failed", report["error"])
        self.assertEqual(report["rows"], {"FII": None, "DII": None})
        self.assertNotIn("error", flows.report(at("2026-12-18T19:00")))
        self.assertEqual(self.broker.get.call_count, 4)

    def test_special_sunday_report_and_following_monday_before_close(self):
        (flows.DC.DATA / "holidays.json").write_text(json.dumps({
            "days": ["2026-11-08"], "fetched": self.now.timestamp(),
        }))
        self.broker.get.side_effect = lambda path: {flows.SEGMENT: [
            row("2026-11-06", "1500", "1400"), row("2026-11-08", "52.39", "52.64")]}
        first = flows.report(at("2026-11-08T18:30").astimezone(timezone.utc))
        self.assertEqual(first["eligible"], "2026-11-08")
        self.assertEqual(first["rows"]["FII"]["net"], -0.25)
        for stamp in ("2026-11-09T09:15", "2026-11-09T18:29"):
            report = flows.report(at(stamp))
            self.assertEqual(report["eligible"], "2026-11-08")
            self.assertEqual(report["rows"]["FII"]["session"], "2026-11-08")
        self.assertEqual(self.broker.get.call_count, 2)

    def test_missing_token_uses_saved_values_without_requests(self):
        flows.report(self.now)
        self.broker.get.reset_mock()
        with patch.dict(os.environ, {flows.UP.TOKEN_NAME:""}):
            report = flows.report(self.now)
        self.assertFalse(report["configured"])
        self.assertEqual(report["rows"]["FII"]["net"], -250)
        self.broker.get.assert_not_called()

    def test_high_compares_with_preceding_sessions(self):
        payload = {flows.SEGMENT:[row(f"2026-11-{day:02}", 100, 150)
                                 for day in range(1, 26)] + [row("2026-12-17", 100, 600)]}
        self.broker.get.side_effect = None
        self.broker.get.return_value = payload
        result = flows.report(self.now)["rows"]["FII"]
        self.assertEqual(result["history"], 25)
        self.assertTrue(result["high"])
        self.assertEqual(result["net"], -500)

    def test_high_boundary_uses_only_earlier_reports_and_the_last_sixty(self):
        with closing(sqlite3.connect(":memory:")) as db:
            db.execute("CREATE TABLE flows (category TEXT, session TEXT, buy INTEGER, sell INTEGER)")
            def high(previous, net):
                db.execute("DELETE FROM flows")
                for i, amount in enumerate([*previous, net, 999999]):
                    day = (self.now.date() + timedelta(days=i-len(previous))).isoformat()
                    db.execute("INSERT INTO flows VALUES ('FII', ?, ?, ?)", (day, 1000000 + amount, 1000000))
                result = flows._latest(db, "FII", self.now.date().isoformat())
                self.assertEqual(result["history"], min(len(previous), 60))
                self.assertEqual(result["net"], net / 100)
                return result["high"]

            self.assertFalse(high(range(1, 20), 1000))
            self.assertFalse(high(range(1, 21), 17))
            self.assertTrue(high(range(1, 21), -18))
            self.assertFalse(high([0] * 20, 0))
            self.assertTrue(high([10000] * 10 + list(range(-60, 0)), 54))
            self.assertFalse(high(range(1, 61), -53))

    def test_existing_cache_rows_display_without_fetching_again(self):
        with closing(sqlite3.connect(flows.CACHE)) as db, db:
            db.execute("CREATE TABLE flows (category TEXT, session TEXT, buy INTEGER, sell INTEGER, "
                       "PRIMARY KEY(category, session))")
            db.execute("INSERT INTO flows VALUES ('FII', '2026-12-16', 1516596, 1318155)")
            db.execute("INSERT INTO flows VALUES ('DII', '2026-12-16', 1689094, 1731730)")
        report = flows.report(at("2026-12-17T16:30"))
        self.assertEqual(report["rows"]["FII"]["net"], 1984.41)
        self.assertEqual(report["rows"]["DII"]["net"], -426.36)
        self.broker.get.assert_not_called()
