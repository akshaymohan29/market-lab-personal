"""Authenticated, read-only views of Market Lab for a Muse connector."""

import argparse
import getpass
import hmac
import http.client
import json
import math
import os
import sqlite3
import sys
import threading
import time
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

from lab import bars
from sm import data_control, institutional_flows

HOST = "127.0.0.1"
TOKEN_ENV = "MARKETLAB_MUSE_TOKEN"
CACHE_SECONDS = 30
MAX_RESPONSE_BYTES = 8 * 1024 * 1024
SNAPSHOT_ERRORS = (ValueError, KeyError, TypeError, AttributeError, OSError, EOFError, http.client.HTTPException)


def _fields(row, names):
    return {name: row.get(name) for name in names}


def _scan_status(session, expected):
    if not session or not expected:
        return "waiting"
    return "current" if session == expected else "stale"


def _candidate(row):
    candidate = _fields(row, ("sym", "date", "sector", "close", "rs", "volume", "stop"))
    close, stop = candidate["close"], candidate["stop"]
    distance = None
    if isinstance(close, (int, float)) and isinstance(stop, (int, float)) and 0 < stop < close and math.isfinite(close):
        distance = round((close - stop) / close * 100, 2)
    return {**candidate, "stop_distance_pct": distance}


def market_summary(snapshot):
    scan = snapshot.get("live") or {}
    opportunities = scan.get("opportunities") or {}
    expected = (snapshot.get("radar_context") or {}).get("expected_daily")
    session = scan.get("session")
    return {
        "source": "Market Lab",
        "status": _scan_status(session, expected),
        "scan_session": session,
        "expected_session": expected,
        "scanned_at": scan.get("time"),
        "nifty": scan.get("nifty"),
        "nifty_200": scan.get("nifty_200"),
        "market_filter_on": scan.get("mkt_up"),
        "scanned": opportunities.get("scanned"),
        "qualified": opportunities.get("qualified"),
        "candidates": [_candidate(row) for row in opportunities.get("rows") or []],
    }


def paper_status(snapshot):
    scan = snapshot.get("live") or {}
    compound = (scan.get("opportunities") or {}).get("compound") or {}
    book = compound.get("book")
    expected = (snapshot.get("radar_context") or {}).get("expected_daily")
    result = {"source": "Market Lab", "simulated": True, "account": "₹3 lakh reinvestment",
              "expected_session": expected}
    if compound.get("error"):
        return {**result, "status": "paused"}
    if not book:
        return {**result, "status": "inactive" if scan else "waiting"}
    result.update(_fields(book, ("as_of", "initial", "split", "equity", "cash", "max_drawdown", "skipped")))
    result["status"] = _scan_status(book.get("as_of"), expected)
    result["queued"] = [_fields(row, ("sym", "date", "budget")) for row in book["pending"]]
    result["open"] = [
        _fields(row, ("sym", "opened", "qty", "entry", "mark", "stop", "target", "age"))
        for row in book["held"].values()
    ]
    result["recent_exits"] = [
        _fields(row, ("sym", "opened", "closed", "qty", "entry", "exit", "reason", "pnl"))
        for row in book["exits"][-5:]
    ]
    return result


def smart_money(tape):
    stocks = tape.get("stocks") or []
    by_symbol = {row["sym"]: row for row in stocks}
    moves = [row["from_open"] for row in stocks if row.get("from_open") is not None]
    mover_fields = ("sym", "name", "sector", "ltp", "pct", "from_open", "delay")
    return {
        "status": "available" if tape.get("time") and stocks else "waiting",
        "as_of": tape.get("time"),
        "market": tape.get("market"),
        "previous_session": tape.get("last_session"),
        "breadth_from_open": {"up": sum(move > 0 for move in moves), "down": sum(move < 0 for move in moves),
                              "flat": moves.count(0), "quoted": len(moves)},
        "indices": {symbol: _fields(row, ("ltp", "pct", "from_open", "delay"))
                    for symbol, row in (tape.get("indices") or {}).items()},
        "sectors": [_fields(row, ("name", "pct", "up", "down", "n")) for row in tape.get("sectors") or []],
        "leaders": [_fields(by_symbol[sym], mover_fields) for sym in (tape.get("bull") or [])[:5] if sym in by_symbol],
        "laggards": [_fields(by_symbol[sym], mover_fields) for sym in (tape.get("bear") or [])[:5] if sym in by_symbol],
    }


def radar_summary(snapshot):
    scan = snapshot.get("live") or {}
    result = {"simulated": True}
    fields = ("sym", "strategy", "exit", "as_of", "signal_date", "exit_date", "trigger", "dist_pct",
              "stop", "target", "reason", "trades", "avgR")
    for group in ("forming", "signals", "open", "recent"):
        rows = scan.get(group) or []
        result[group] = {"count": len(rows), "preview": [_fields(row, fields) for row in rows[:8]]}
    return result


def daily_chart(symbol):
    frame = bars.load(symbol, "1d")
    expected = data_control.market_info()["expected_daily"]
    candles = []
    if frame is not None:
        completed = frame.loc[frame.index.date <= date.fromisoformat(expected), ["open", "high", "low", "close", "volume"]]
        for stamp, op, high, low, close, volume in completed.tail(30).itertuples():
            if all(math.isfinite(value) for value in (op, high, low, close, volume)):
                candles.append({"session": stamp.date().isoformat(), "open": op, "high": high, "low": low, "close": close,
                                "volume": volume})
    as_of = candles[-1]["session"] if candles else None
    return {"symbol": symbol, "timeframe": "1d", "as_of": as_of, "expected_session": expected,
            "status": _scan_status(as_of, expected), "candles": candles}


class CachedSnapshot:
    def __init__(self, port, path, required_key):
        self.port = port
        self.path = path
        self.required_key = required_key
        self.lock = threading.Lock()
        self.snapshot = None
        self.expires = 0

    def read(self):
        with self.lock:
            if time.monotonic() >= self.expires:
                conn = http.client.HTTPConnection(HOST, self.port, timeout=5)
                try:
                    conn.request("GET", self.path, headers={"Accept": "application/json"})
                    response = conn.getresponse()
                    if response.status != 200:
                        raise ValueError("Market Lab returned an error.")
                    body = response.read(MAX_RESPONSE_BYTES + 1)
                    if len(body) > MAX_RESPONSE_BYTES:
                        raise ValueError("Market Lab response was too large.")
                    snapshot = json.loads(body)
                    if not isinstance(snapshot, dict) or self.required_key not in snapshot:
                        raise ValueError("Market Lab returned an invalid snapshot.")
                finally:
                    conn.close()
                self.snapshot = snapshot
                self.expires = time.monotonic() + CACHE_SECONDS
            return self.snapshot


class MuseHandler(BaseHTTPRequestHandler):
    timeout = 10

    def log_message(self, *_args):
        pass

    def send_json(self, status, result):
        body = json.dumps(result, ensure_ascii=False, allow_nan=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        if status == 401:
            self.send_header("WWW-Authenticate", "Bearer")
        if status == 405:
            self.send_header("Allow", "GET")
        try:
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            self.close_connection = True

    def do_GET(self):
        authorization = self.headers.get("Authorization", "").encode("utf-8")
        if not hmac.compare_digest(authorization, self.server.authorization):
            return self.send_json(401, {"error": "A valid connector bearer token is required."})
        path, separator, query = self.path.partition("?")
        if path == "/v1/daily-chart":
            try:
                params = parse_qs(query, strict_parsing=True, max_num_fields=1)
                symbol = data_control.validate_symbol(params["symbol"][0])
            except (KeyError, ValueError):
                return self.send_json(400, {"error": "Provide one valid stock or index symbol."})
            view = lambda: daily_chart(symbol)
        else:
            view = self.server.routes.get(path)
            if separator or view is None:
                return self.send_json(404, {"error": "Unknown connector route."})
        try:
            return self.send_json(200, view())
        except SNAPSHOT_ERRORS:
            return self.send_json(503, {"error": "The requested Market Lab data is unavailable."})

    def do_POST(self):
        return self.send_json(405, {"error": "This bridge accepts GET requests."})

    do_PUT = do_PATCH = do_DELETE = do_POST


class MuseBridge(ThreadingHTTPServer):
    def __init__(self, port, market_lab_port, token, include_paper=False, include_bookmarks=False):
        self.authorization = f"Bearer {token}".encode()
        self.snapshot = CachedSnapshot(market_lab_port, "/api/lab/swing", "live")
        self.tape = CachedSnapshot(market_lab_port, "/api/sm/live?paths=0", "stocks")
        self.bookmarks = CachedSnapshot(market_lab_port, "/api/stock-bookmarks", "symbols") if include_bookmarks else None
        self.routes = {"/v1/market-summary": lambda: market_summary(self.snapshot.read()), "/v1/review": self.review}
        if include_paper:
            self.routes["/v1/paper-status"] = lambda: paper_status(self.snapshot.read())
        super().__init__((HOST, port), MuseHandler)

    def review(self):
        snapshot = self.snapshot.read()
        result = {"swing": market_summary(snapshot), "radar": radar_summary(snapshot)}
        try:
            result["smart_money"] = smart_money(self.tape.read())
        except SNAPSHOT_ERRORS:
            result["smart_money"] = {"status": "unavailable"}
        try:
            result["institutional_flows"] = institutional_flows.cached_report()
        except (OSError, sqlite3.Error):
            result["institutional_flows"] = {"status": "unavailable"}
        if self.bookmarks is not None:
            try:
                result["bookmarks"] = {"symbols": self.bookmarks.read()["symbols"]}
            except SNAPSHOT_ERRORS:
                result["bookmarks"] = {"status": "unavailable"}
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8811)
    parser.add_argument("--market-lab-port", type=int, default=8810)
    parser.add_argument("--include-paper", action="store_true", help="Enable the optional paper-account endpoint.")
    parser.add_argument("--include-bookmarks", action="store_true", help="Include your starred stocks in the review.")
    args = parser.parse_args()
    token = os.environ.get(TOKEN_ENV)
    if not token:
        if not sys.stdin.isatty():
            parser.error(f"Set {TOKEN_ENV} or start the bridge from an interactive terminal.")
        token = getpass.getpass("Muse connector token: ")
    if len(token) < 32 or not token.isascii() or any(not char.isprintable() or char.isspace() for char in token):
        parser.error("Use a randomly generated connector token of at least 32 characters.")
    with MuseBridge(args.port, args.market_lab_port, token, args.include_paper, args.include_bookmarks) as server:
        print(f"Market Lab Muse bridge listening on http://{HOST}:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
