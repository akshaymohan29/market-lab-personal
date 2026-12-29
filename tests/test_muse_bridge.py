import io
import json
import unittest
from unittest.mock import Mock, patch

import pandas as pd

from lab import muse_bridge as bridge


class MuseBridgeTests(unittest.TestCase):
    token = "test-token-which-is-not-used-outside-tests"

    def setUp(self):
        with patch.object(bridge.ThreadingHTTPServer, "__init__"):
            self.server = bridge.MuseBridge(8811, 8810, self.token)
        self.server.snapshot.read = Mock(return_value={
            "radar_context": {"expected_daily": "2026-12-22", "watched": ["PRIVATE"]},
            "live": {"session": "2026-12-21", "mkt_up": True, "opportunities": {
                "scanned": 496, "qualified": 12,
                "rows": [{"sym": "BSE", "rs": 22.4, "close": 4000, "stop": 3800, "internal": "PRIVATE"},
                         {"sym": "GROWW", "rs": 18.9}],
                "compound": {"book": {"cash": 300000}},
            }},
        })

    def request(self, path="/v1/market-summary", method="GET", authorized=True):
        headers = f"{method} {path} HTTP/1.1\r\nHost: localhost\r\n"
        if authorized:
            headers += f"Authorization: Bearer {self.token}\r\n"
        handler = bridge.MuseHandler.__new__(bridge.MuseHandler)
        handler.rfile = io.BytesIO((headers + "\r\n").encode())
        handler.wfile = io.BytesIO()
        handler.server = self.server
        handler.handle_one_request()
        headers, body = handler.wfile.getvalue().split(b"\r\n\r\n", 1)
        return int(headers.split()[1]), headers, json.loads(body)

    def test_only_authenticated_allowlisted_gets_reach_market_lab(self):
        status, headers, _ = self.request(authorized=False)
        self.assertEqual(status, 401)
        self.assertIn(b"WWW-Authenticate: Bearer", headers)
        self.assertEqual(self.request("/api/stock-bookmarks")[0], 404)
        self.assertEqual(self.request("/v1/market-summary?url=http://example.com")[0], 404)
        self.assertEqual(self.request("/v1/paper-status")[0], 404)
        self.assertEqual(self.request(method="POST")[0], 405)
        self.assertEqual(self.request("/v1/review", authorized=False)[0], 401)
        self.assertEqual(self.request("/v1/daily-chart?symbol=BSE", authorized=False)[0], 401)
        self.server.snapshot.read.assert_not_called()

    def test_summary_labels_stale_data_without_sharing_the_upstream_payload(self):
        status, headers, data = self.request()
        self.assertEqual(status, 200)
        self.assertIn(b"Cache-Control: no-store", headers)
        self.assertEqual(data["status"], "stale")
        self.assertEqual(data["qualified"], 12)
        self.assertEqual(data["candidates"][0]["sym"], "BSE")
        self.assertEqual(data["candidates"][0]["stop_distance_pct"], 5.0)
        self.assertIsNone(data["candidates"][1]["stop_distance_pct"])
        self.assertNotIn("PRIVATE", json.dumps(data))
        self.assertNotIn("cash", data)
        self.server.snapshot.read.assert_called_once_with()

    def test_opt_in_paper_summary_keeps_queued_orders_and_held_positions_separate(self):
        with patch.object(bridge.ThreadingHTTPServer, "__init__"):
            enabled = bridge.MuseBridge(8811, 8810, self.token, include_paper=True)
        enabled.snapshot = self.server.snapshot
        self.server = enabled
        compound = self.server.snapshot.read.return_value["live"]["opportunities"]["compound"]
        compound["book"] = {
            "as_of": "2026-12-22", "pending": [{"sym": "GROWW", "budget": 90000}],
            "held": {"BSE": {"sym": "BSE", "qty": 49}}, "exits": [],
        }
        status, _, data = self.request("/v1/paper-status")
        self.assertEqual(status, 200)
        self.assertTrue(data["simulated"])
        self.assertEqual(data["status"], "current")
        self.assertEqual(data["queued"][0]["sym"], "GROWW")
        self.assertEqual(data["open"][0]["sym"], "BSE")
        self.assertEqual(data["recent_exits"], [])

    def test_upstream_errors_are_reported_without_internal_details(self):
        self.server.snapshot.read.side_effect = ConnectionResetError("private details")
        status, _, data = self.request()
        self.assertEqual(status, 503)
        self.assertNotIn("private details", data["error"])

    def test_review_projects_market_panels_and_excludes_private_data_by_default(self):
        self.server.snapshot.read.return_value["live"]["signals"] = [
            {"sym": "BSE", "strategy": "VCP", "private": "PRIVATE"}
        ] * 9
        self.server.tape.read = Mock(return_value={
            "time": "2026-12-22T10:00:00+00:00", "market": "open", "bull": ["BSE"],
            "stocks": [{"sym": "BSE", "from_open": 1.5, "path": "PRIVATE"},
                       {"sym": "GROWW", "from_open": -1.0}, {"sym": "TCS", "from_open": 0}],
            "indices": {"NIFTY": {"pct": 0.5, "bars": "PRIVATE"}},
            "sectors": [{"name": "IT", "pct": -0.3}],
        })
        flows = {"eligible": "2026-12-21", "rows": {"FII": {"net": -3}}}
        with patch.object(bridge.institutional_flows, "cached_report", return_value=flows):
            status, _, data = self.request("/v1/review")
        self.assertEqual(status, 200)
        self.assertEqual(data["swing"]["qualified"], 12)
        self.assertEqual(data["radar"]["signals"]["count"], 9)
        self.assertEqual(len(data["radar"]["signals"]["preview"]), 8)
        self.assertEqual(data["smart_money"]["breadth_from_open"], {"up": 1, "down": 1, "flat": 1, "quoted": 3})
        self.assertEqual(data["smart_money"]["leaders"][0]["sym"], "BSE")
        self.assertEqual(data["institutional_flows"], flows)
        self.assertNotIn("PRIVATE", json.dumps(data))
        self.assertNotIn("bookmarks", data)
        self.assertNotIn("cash", json.dumps(data["swing"]))

    def test_invalid_chart_queries_are_rejected_before_accessing_the_cache(self):
        with patch.object(bridge.bars, "load") as load:
            for query in ("", "?symbol=..%2FSECRET", "?symbol=BSE&symbol=TCS", "?symbol=BSE&tf=1m"):
                with self.subTest(query=query):
                    self.assertEqual(self.request("/v1/daily-chart" + query)[0], 400)
            load.assert_not_called()

    def test_chart_returns_only_recent_completed_candles_from_the_cache(self):
        dates = pd.date_range("2026-11-22", periods=32, tz=bridge.data_control.IST)
        frame = pd.DataFrame({"open": 100, "high": 102, "low": 99, "close": 101, "volume": 500}, index=dates)
        with patch.object(bridge.bars, "load", return_value=frame) as load, \
             patch.object(bridge.data_control, "market_info", return_value={"expected_daily": "2026-12-22"}):
            status, _, data = self.request("/v1/daily-chart?symbol=m%26m")
        load.assert_called_once_with("M&M", "1d")
        self.assertEqual(status, 200)
        self.assertEqual(data["status"], "current")
        self.assertEqual(data["candles"][-1]["session"], "2026-12-22")
        self.assertEqual(len(data["candles"]), 30)

    def test_snapshot_reuses_the_upstream_read_until_it_expires(self):
        snapshot = bridge.CachedSnapshot(8810, "/api/lab/swing", "live")
        with patch.object(bridge.http.client, "HTTPConnection") as connection, \
             patch.object(bridge.time, "monotonic", return_value=100) as clock:
            response = connection.return_value.getresponse.return_value
            response.status = 200
            response.read.return_value = b'{"live":null}'
            self.assertEqual(snapshot.read(), {"live": None})
            self.assertIs(snapshot.read(), snapshot.snapshot)
            connection.assert_called_once_with("127.0.0.1", 8810, timeout=5)
            connection.return_value.request.assert_called_once_with(
                "GET", "/api/lab/swing", headers={"Accept": "application/json"})
            clock.return_value += bridge.CACHE_SECONDS
            snapshot.read()
            self.assertEqual(connection.call_count, 2)
