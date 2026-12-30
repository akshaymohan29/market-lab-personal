import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest.mock import Mock, patch

from app import Handler, STRATEGIES, SW, opportunities, stock_bookmarks


class HttpResponseTests(unittest.TestCase):
    def test_price_records_endpoint_is_independent_from_company_filings(self):
        data = {"sym": "PARAS", "status": "ready", "high": {"price": 1662, "date": "2026-12-22"}}
        with patch("app.price_extremes.report", return_value=data) as records, \
             patch("app.RS.report", side_effect=AssertionError("company filings fetched")):
            output = io.BytesIO()
            self.handle_request(b"GET /api/research/extremes?sym=PARAS&fresh=1 HTTP/1.1\r\nHost: localhost\r\n\r\n", output)
            headers, body = output.getvalue().split(b"\r\n\r\n", 1)
            self.assertIn(b"200 OK", headers)
            self.assertEqual(json.loads(body), data)
            records.assert_called_once_with("PARAS", fresh=True)
        output = io.BytesIO()
        self.handle_request(b"GET /api/research/extremes?sym=..%2FPARAS HTTP/1.1\r\nHost: localhost\r\n\r\n", output)
        self.assertIn(b"400 Bad Request", output.getvalue())

    def test_stock_bookmarks_survive_local_address_changes_and_legacy_imports(self):
        def request(host, body=None, origin=None):
            method = "GET" if body is None else "POST"
            payload = b"" if body is None else json.dumps(body).encode()
            headers = f"{method} /api/stock-bookmarks HTTP/1.1\r\nHost: {host}\r\n"
            if origin:
                headers += f"Origin: {origin}\r\n"
            if body is not None:
                headers += f"Content-Type: application/json\r\nContent-Length: {len(payload)}\r\n"
            output = io.BytesIO()
            self.handle_request(headers.encode() + b"\r\n" + payload, output)
            response, data = output.getvalue().split(b"\r\n\r\n", 1)
            return int(response.split()[1]), json.loads(data)

        with tempfile.TemporaryDirectory() as tmp, \
             patch.object(stock_bookmarks, "DATABASE", Path(tmp) / "stocks.sqlite3"):
            self.assertEqual(request("localhost:8810"), (200, {"symbols": []}))
            self.assertFalse(stock_bookmarks.DATABASE.exists())
            legacy = {"action": "import", "symbols": ["tcs", "M&M", "TCS"]}
            self.assertEqual(request("localhost:8810", legacy), (200, {"symbols": ["M&M", "TCS"]}))
            self.assertTrue(stock_bookmarks.DATABASE.exists())
            self.assertEqual(request("127.0.0.1:8810"), (200, {"symbols": ["M&M", "TCS"]}))
            change = {"action": "set", "symbol": "TCS", "starred": False}
            self.assertEqual(request("127.0.0.1:8810", change), (200, {"symbols": ["M&M"]}))
            self.assertEqual(request("localhost:8810", legacy), (200, {"symbols": ["M&M"]}))
            change["starred"] = True
            self.assertEqual(request("localhost:8810", change), (200, {"symbols": ["M&M", "TCS"]}))
            self.assertEqual(request("localhost:8810", {**change, "starred": "false"})[0], 400)
            self.assertEqual(request("remote.example")[0], 403)
            self.assertEqual(request("localhost:8810", change, "https://remote.example")[0], 403)

    def test_opportunity_start_uses_selected_plan_and_current_local_scan(self):
        market = {"expected_daily": "2026-12-15", "status": "closed"}

        def start(host="localhost", **overrides):
            output = io.BytesIO()
            body = json.dumps({"action": "start-paper", "mode": "compound", "split": 70,
                               "session": market["expected_daily"], **overrides}).encode()
            req = (f"POST /api/lab/opportunities HTTP/1.1\r\nHost: {host}\r\n"
                   f"Content-Type: application/json\r\nContent-Length: {len(body)}\r\n\r\n")
            self.handle_request(req.encode() + body, output)
            headers, payload = output.getvalue().split(b"\r\n\r\n", 1)
            return int(headers.split()[1]), json.loads(payload)

        with tempfile.TemporaryDirectory() as tmp, patch.object(opportunities, "ACCOUNT", Path(tmp)/"old.json"), \
             patch.object(opportunities, "COMPOUND_ACCOUNT", Path(tmp)/"new.json"), \
             patch.object(opportunities.DC, "market_info", return_value=market), patch.dict(SW.STATE):
            scan = opportunities.snapshot(market["expected_daily"], [], 10)
            SW.STATE["live"] = {"opportunities": scan}
            self.assertEqual(start(host="remote.example")[0], 403)
            self.assertEqual(start(mode="other")[0], 400)
            self.assertEqual(start(session="2026-12-14")[0], 400)
            self.assertEqual(start(split=100)[0], 400)
            self.assertFalse(list(Path(tmp).iterdir()))
            status, saved = start()
            self.assertEqual(status, 200)
            self.assertIsNone(saved["book"])
            self.assertEqual(saved["compound"]["book"]["equity"], 300000)
            self.assertEqual(start(split=50)[1]["compound"]["book"]["split"], 70)
            self.assertFalse(opportunities.ACCOUNT.exists())
            self.assertEqual(start(mode="withdraw")[1]["book"]["equity"], 100000)
            self.assertEqual(scan["compound"], saved["compound"])

    def test_momentum_read_and_local_paper_start_are_separate(self):
        with patch("app.momentum.report", return_value={"hits": 0}) as report, \
             patch("app.momentum.update", return_value={"cash": 100000}) as update:
            output = io.BytesIO()
            self.handle_request(b"GET /api/lab/momentum HTTP/1.1\r\nHost: localhost\r\n\r\n", output)
            report.assert_called_once_with()
            update.assert_not_called()
            for host, status in (("remote.example", b"403"), ("localhost", b"200")):
                output = io.BytesIO()
                body = b'{"action":"start-paper"}'
                req = (f"POST /api/lab/momentum HTTP/1.1\r\nHost: {host}\r\n"
                       f"Content-Type: application/json\r\nContent-Length: {len(body)}\r\n\r\n")
                self.handle_request(req.encode() + body, output)
                self.assertIn(status, output.getvalue().split(b"\r\n")[0])
            update.assert_called_once_with(start=True)

    @staticmethod
    def handle_request(request, output):
        handler = Handler.__new__(Handler)
        handler.protocol_version = "HTTP/1.1"
        handler.rfile = io.BytesIO(request)
        handler.wfile = output
        handler.handle_one_request()
        return handler

    def test_recent_swing_table_serves_saved_aggregates_without_running_another_scan(self):
        data = {"through": "2026-12-29", "rows": [{"rule": "Example"}]}
        with patch.object(SW.swing_challenge, "recent_report", return_value=data):
            output = io.BytesIO()
            self.handle_request(b"GET /swing-recent.json HTTP/1.1\r\nHost: localhost\r\n\r\n", output)
            headers, body = output.getvalue().split(b"\r\n\r\n", 1)
            self.assertIn(b"200 OK", headers)
            self.assertIn(b"Cache-Control: no-store", headers)
            self.assertEqual(json.loads(body), data)

    def test_chart_catalogues_do_not_require_saved_reports(self):
        with patch("app.SW.summary", side_effect=AssertionError("read saved report")), patch("app.M.DATA") as data:
            for route, names in (("swing", [*SW.S.STRATS, SW.swing_breadth.NAME]), ("summary", STRATEGIES)):
                with self.subTest(route=route):
                    output = io.BytesIO()
                    request = f"GET /api/lab/{route}?catalog=1 HTTP/1.1\r\nHost: localhost\r\n\r\n"
                    self.handle_request(request.encode(), output)
                    headers, body = output.getvalue().split(b"\r\n\r\n", 1)
                    self.assertIn(b"200 OK", headers)
                    result = json.loads(body)
                    self.assertEqual(result["list"], list(names))
                    if route == "swing":
                        self.assertEqual(result["exits"], SW.EXIT_NAMES)
            data.__truediv__.assert_not_called()

    def test_cancelled_get_stops_writing_without_a_traceback(self):
        for successful_writes, error in ((0, ConnectionResetError()), (1, BrokenPipeError())):
            with self.subTest(successful_writes=successful_writes):
                output = Mock()
                output.write.side_effect = [None] * successful_writes + [error]
                log = io.StringIO()
                with redirect_stderr(log):
                    handler = self.handle_request(b"GET /api/search HTTP/1.1\r\nHost: localhost\r\n\r\n", output)
                self.assertTrue(handler.close_connection)
                self.assertEqual(output.write.call_count, successful_writes + 1)
                self.assertEqual(log.getvalue(), "")

    def test_cancelled_post_stops_writing_its_error_response(self):
        output = Mock()
        output.write.side_effect = BrokenPipeError()
        handler = self.handle_request(
            b"POST /api/portfolio/analyse HTTP/1.1\r\n"
            b"Host: localhost\r\nContent-Type: application/json\r\nContent-Length: 2\r\n\r\n{}",
            output,
        )
        self.assertTrue(handler.close_connection)
        output.write.assert_called_once()

    def test_backend_connection_error_still_returns_500(self):
        output = Mock()
        log = io.StringIO()
        with patch("app.search", side_effect=ConnectionResetError("upstream reset")), redirect_stderr(log):
            self.handle_request(b"GET /api/search HTTP/1.1\r\nHost: localhost\r\n\r\n", output)
        headers, body = (call.args[0] for call in output.write.call_args_list)
        self.assertIn(b"500 Internal Server Error", headers)
        self.assertEqual(body, b'{"error": "upstream reset"}')
        self.assertIn("ConnectionResetError: upstream reset", log.getvalue())
