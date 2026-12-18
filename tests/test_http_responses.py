import io
import json
import unittest
from contextlib import redirect_stderr
from unittest.mock import Mock, patch

from app import Handler, STRATEGIES, SW


class HttpResponseTests(unittest.TestCase):
    @staticmethod
    def handle_request(request, output):
        handler = Handler.__new__(Handler)
        handler.protocol_version = "HTTP/1.1"
        handler.rfile = io.BytesIO(request)
        handler.wfile = output
        handler.handle_one_request()
        return handler

    def test_chart_catalogues_do_not_require_saved_reports(self):
        with patch("app.SW.summary", side_effect=AssertionError("read saved report")), patch("app.M.DATA") as data:
            for route, names in (("swing", SW.S.STRATS), ("summary", STRATEGIES)):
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
