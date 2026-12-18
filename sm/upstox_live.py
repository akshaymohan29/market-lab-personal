"""One budgeted Upstox feed for dashboard prices and detailed live charts."""
import json
import os
import re
import runpy
import time
from datetime import datetime
from functools import lru_cache
from math import inf
from pathlib import Path
from pickle import UnpicklingError
from threading import RLock
from urllib.parse import urlsplit

import pandas as pd

from lab import bars as B
from . import data_control as DC
from . import smc

INDIATRADE = Path(__file__).resolve().parents[2] / "indiatrade"
DATABASE = INDIATRADE / "trader/state/upstox-market.sqlite3"
SETTINGS = DC.DATA / "upstox_live.json"
MAX_STOCKS = 12
MAX_DASHBOARD_STOCKS = 990
INDEX_KEYS = {
    "NIFTY": "NSE_INDEX|Nifty 50",
    "BANKNIFTY": "NSE_INDEX|Nifty Bank",
    "FINNIFTY": "NSE_INDEX|Nifty Fin Service",
    "MIDCPNIFTY": "NSE_INDEX|NIFTY MID SELECT",
    "SENSEX": "BSE_INDEX|SENSEX",
}
LEASE_SECONDS = 40
AUTHORIZATION = "/v3/feed/market-data-feed/authorize"
TOKEN_NAME = "UPSTOX_ACCESS_TOKEN"


@lru_cache(maxsize=1)
def adapter():
    if not (INDIATRADE / "upstox_market.py").is_file() or not (INDIATRADE / "market_store.py").is_file():
        raise ValueError("Keep IndiaTrade beside Market Lab to share its Upstox connection and usage counter.")
    return runpy.run_path(str(INDIATRADE / "upstox_market.py")), runpy.run_path(str(INDIATRADE / "market_store.py"))


def store():
    _, module = adapter()
    try:
        cap = int(os.environ.get("INDIATRADE_UPSTOX_DAILY_LIMIT", module["DAILY_LIMIT"]))
    except ValueError:
        raise ValueError("Set INDIATRADE_UPSTOX_DAILY_LIMIT to a whole number.") from None
    return module["MarketStore"](DATABASE, cap)


@lru_cache(maxsize=1)
def dependencies():
    try:
        import websocket
        from upstox_client.feeder.proto.MarketDataFeedV3_pb2 import FeedResponse
    except ImportError:
        raise ValueError("Install requirements-upstox.txt in Market Lab’s virtual environment.") from None
    return websocket, FeedResponse


def stream_url(response):
    url = response.get("authorized_redirect_uri")
    try:
        if not isinstance(url, str):
            raise ValueError
        parsed = urlsplit(url)
        if (parsed.scheme != "wss" or not (parsed.hostname or "").endswith(".upstox.com")
                or parsed.username or parsed.password or parsed.port not in (None, 443)):
            raise ValueError
    except ValueError:
        raise ValueError("Upstox returned an invalid stream address.") from None
    return url


class Monitor:
    def __init__(self):
        self.lock = RLock()
        self.settings = {"enabled": False, "pinned": []}
        self.leases = {}
        self.quotes = {}
        self.bars = {}
        self.minute_prices = {}
        self.versions = {}
        self.sequence = 0
        self.dashboard_symbols = lambda: ()
        self.dashboard_active = False
        self.chart_symbols = set()
        self.subscribed = set()
        self.state = "idle"
        self.detail = ""
        self.sock = None
        self.seeded = set()
        self.seed_until = {}
        self.seed_retry_at = 0
        self.session = None
        self.reconnect_at = 0
        self.retry = 15
        self.bad_symbols = set()
        self.keys = {}
        self.by_key = {}
        self.maintain_at = 0
        try:
            saved = json.loads(SETTINGS.read_text())
            self.settings = self.validate(saved)
        except (OSError, ValueError, TypeError):
            pass

    @staticmethod
    def validate(body):
        if not isinstance(body, dict) or type(body.get("enabled")) is not bool:
            raise ValueError("Choose whether to enable Upstox.")
        pinned = body.get("pinned")
        if not isinstance(pinned, list) or len(pinned) > MAX_STOCKS:
            raise ValueError(f"Choose up to {MAX_STOCKS} monitored NSE stocks.")
        return {"enabled": body["enabled"], "pinned": list(dict.fromkeys(DC.validate_symbol(s) for s in pinned))}

    def save(self, body):
        settings = self.validate(body)
        if settings["enabled"]:
            if not os.environ.get(TOKEN_NAME):
                raise ValueError("Start Market Lab with your Upstox Analytics Token in the server environment.")
            dependencies()
        with self.lock:
            was_enabled = self.settings["enabled"]
            if "budget" in body:
                store().set_daily_budget(body["budget"])
            elif settings["enabled"]:
                store().ensure_daily_budget()
            tmp = SETTINGS.with_suffix(".tmp")
            tmp.write_text(json.dumps(settings))
            tmp.replace(SETTINGS)
            self.settings = settings
            if not was_enabled and settings["enabled"]:
                self.reconnect_at = 0
        return self.status()

    def pin(self, body):
        sym = DC.validate_symbol(body.get("sym"))
        if type(body.get("pinned")) is not bool:
            raise ValueError("Choose whether to keep monitoring the stock.")
        with self.lock:
            pinned = list(self.settings["pinned"])
            if body["pinned"] and sym not in pinned:
                pinned.append(sym)
            elif not body["pinned"] and sym in pinned:
                pinned.remove(sym)
            return self.save({**self.settings, "pinned": pinned})

    def lease(self, body):
        client = body.get("client")
        if not isinstance(client, str) or not re.fullmatch(r"[a-fA-F0-9-]{36}", client):
            raise ValueError("Unknown chart session.")
        with self.lock:
            if body.get("sym") is None:
                self.leases.pop(client, None)
            elif self.settings["enabled"]:
                sym = DC.validate_symbol(body["sym"])
                self.leases[client] = sym, time.monotonic() + LEASE_SECONDS
        return {"ok": True}

    def symbols(self):
        with self.lock:
            now = time.monotonic()
            self.leases = {k: v for k, v in self.leases.items() if v[1] > now}
            charts = list(dict.fromkeys(sym for sym, _ in self.leases.values()))
            return list(dict.fromkeys(charts[::-1] + self.settings["pinned"]))[:MAX_STOCKS], set(charts)

    def status(self, sym=None, version=None):
        configured = self.configured()
        usage = None
        error = ""
        if configured or self.settings["enabled"] or DATABASE.is_file():
            try:
                usage = store().usage()
            except (ValueError, OSError) as exc:
                error = str(exc)
        with self.lock:
            selected, _ = self.symbols()
            state = self.state
            if usage and usage["policy"] and usage["policy"]["stopped"]:
                state = "budget"
            elif error:
                state = "error"
            quotes = {s: q for s, q in self.quotes.items() if s in selected}
            out = {"configured": configured, "settings": self.settings, "usage": usage,
                   "state": state, "detail": error or self.detail, "selected": selected, "quotes": quotes}
            if sym:
                if sym in self.bad_symbols:
                    out["detail"] = "This symbol was not found in Upstox’s NSE equity list."
                elif sym not in selected and self.settings["enabled"]:
                    out["detail"] = "Chart is waiting for a monitoring slot. Up to 12 stocks share the feed."
                out["version"] = self.versions.get(sym, 0)
                if version != str(out["version"]):
                    out["candles"] = list(self.bars.get(sym, {}).values())
        if "candles" in out:
            out["read"] = None
            if out["candles"]:
                # Work on the snapshot outside the feed lock. Daily context comes from disk.
                bars = pd.DataFrame(out["candles"])
                bars.index = pd.to_datetime(bars.pop("time"), unit="s", utc=True)
                try:
                    daily = B.load(sym, "1d")
                except (OSError, ValueError, EOFError, UnpicklingError):
                    daily = None
                cols = ["high", "low", "close"]
                if isinstance(daily, pd.DataFrame) and isinstance(daily.index, pd.DatetimeIndex) and set(cols) <= set(daily):
                    start = bars.index[-1].tz_convert(DC.IST).replace(hour=9, minute=15, second=0)
                    previous = datetime.fromisoformat(DC.market_info(at=start)["expected_daily"]).date()
                    dates = daily.index if daily.index.tz is None else daily.index.tz_convert(DC.IST)
                    levels = daily.loc[dates.date == previous, cols].apply(pd.to_numeric, errors="coerce")
                    daily = levels[(levels.gt(0) & levels.lt(inf)).all(axis=1)].sort_index()
                else:
                    daily = None
                out["read"] = smc.read(bars, daily=daily, min_bars=1)
        return out

    @staticmethod
    def configured():
        return bool(os.environ.get(TOKEN_NAME))

    def dashboard_size(self):
        with self.lock:
            return len(self.subscribed)

    def prepare_dashboard(self):
        if not self.configured():
            raise ValueError("Start Market Lab with bash run.sh --upstox to load your Analytics Token.")
        dependencies()
        store().ensure_daily_budget()

    def dashboard_snapshot(self, since=-1):
        with self.lock:
            if not self.dashboard_active or self.state != "streaming":
                return {}
            return {sym: quote for sym, quote in self.quotes.items()
                    if quote.get("seq", 0) > since and self.keys.get(sym) in self.subscribed}

    def dashboard_quote(self, sym):
        with self.lock:
            if self.dashboard_active and self.state == "streaming" and self.keys.get(sym) in self.subscribed:
                return self.quotes.get(sym)
            return None

    def minute_closes(self, sym):
        with self.lock:
            if self.dashboard_quote(sym):
                return dict(self.minute_prices.get(sym, {}))
            return {}

    def set_state(self, state, detail=""):
        with self.lock:
            self.state, self.detail = state, detail

    def close(self):
        sock, self.sock = self.sock, None
        self.subscribed = set()
        if sock is not None:
            try:
                sock.close(timeout=1)
            except Exception:
                pass

    def add_bars(self, sym, candles, *, seed=False):
        if not candles:
            return
        with self.lock:
            old = self.bars.get(sym, {})
            updates = {}
            for bar in candles:
                stamp = bar["time"]
                if (seed or stamp > self.seed_until.get(sym, 0)) and old.get(stamp) != bar:
                    updates[stamp] = bar
            if seed:
                self.seed_until[sym] = candles[-1]["time"]
            if updates:
                self.bars[sym] = dict(sorted({**old, **updates}.items())[-375:])
                self.versions[sym] = self.versions.get(sym, 0) + 1

    def accept(self, msg, by_key, now, tracked=None):
        for key, item in msg.feeds.items():
            sym = by_key.get(key)
            if not sym:
                continue
            full = item.fullFeed
            if full.HasField("marketFF"):
                feed = full.marketFF
            elif full.HasField("indexFF"):
                feed = full.indexFF
            else:
                continue
            q = feed.ltpc
            trade = int(q.ltt // 1000)
            # A new connection can replay the last trade from an earlier session.
            if not (0 < q.ltp < 1_000_000 and trade <= now.timestamp() + 2
                    and datetime.fromtimestamp(trade, DC.IST).date() == now.date()):
                continue
            candles = []
            daily = {}
            for bar in feed.marketOHLC.ohlc:
                if bar.ts <= 0 or bar.interval not in ("1d", "I1"):
                    continue
                stamp = int(bar.ts // 1000)
                dt = datetime.fromtimestamp(stamp, DC.IST)
                if dt.date() != now.date() or stamp > now.timestamp():
                    continue
                if 0 < bar.low <= min(bar.open, bar.close) <= max(bar.open, bar.close) <= bar.high < 1_000_000 and bar.vol >= 0:
                    if bar.interval == "1d":
                        daily = {"open": bar.open, "high": bar.high, "low": bar.low, "vol": int(bar.vol)}
                    elif not dt.second and 555 <= dt.hour * 60 + dt.minute < 930:
                        candles.append(dict(time=stamp, open=bar.open, high=bar.high,
                                            low=bar.low, close=bar.close, volume=int(bar.vol)))
            with self.lock:
                prev = self.quotes.get(sym, {})
                if trade >= prev.get("time", 0):
                    quote = {**prev, **daily, "ltp": q.ltp, "time": trade, "t": trade,
                             "prev": q.cp if 0 < q.cp < 1_000_000 else prev.get("prev")}
                    if quote != prev:
                        self.sequence += 1
                        self.quotes[sym] = {**quote, "seq": self.sequence}
                if self.dashboard_active and candles:
                    self.minute_prices.setdefault(sym, {}).update({bar["time"]: bar["close"] for bar in candles})
            if tracked is None or sym in tracked:
                self.add_bars(sym, candles)

    def seed(self, feed, sym, key, now):
        begin = now.replace(hour=9, minute=15, second=0, microsecond=0)
        end = begin.replace(hour=15, minute=30)
        rows, _ = feed.candle_data(key, "1m", begin, end, intraday=True, now=now, allow_saved=False)
        self.add_bars(sym, [dict(time=t, open=o / 100, high=h / 100,
                                low=l / 100, close=c / 100, volume=v) for t, o, h, l, c, v in rows], seed=True)
        self.seeded.add(sym)

    def run(self):
        while True:
            try:
                self.step()
            except ValueError as exc:
                self.close()
                self.set_state("retrying", str(exc))
                self.delay_retry()
            except Exception:
                # The client can include the signed stream URL in its exception.
                self.close()
                self.set_state("retrying", "Upstox stream disconnected. Retrying with backoff.")
                self.delay_retry()
            if self.sock is None:
                time.sleep(2)

    def delay_retry(self):
        self.reconnect_at = time.monotonic() + self.retry
        self.retry = min(300, self.retry * 2)

    def step(self):
        if self.sock is None or time.monotonic() >= self.maintain_at:
            self.maintain()
            self.maintain_at = time.monotonic() + 1
        if self.sock:
            websocket, response_type = dependencies()
            try:
                message = self.sock.recv()
                if not isinstance(message, bytes) or not message:
                    raise RuntimeError("Upstox did not return a binary frame.")
                self.accept(response_type.FromString(message), self.by_key, datetime.now(DC.IST), self.chart_symbols)
                self.retry = 15
            except websocket.WebSocketTimeoutException:
                pass

    def maintain(self):
        selected, charts = self.symbols()
        dashboard = tuple(self.dashboard_symbols())
        with self.lock:
            self.dashboard_active = bool(dashboard)
            self.chart_symbols = set(selected) if self.settings["enabled"] else set()
            # Dashboard-only symbols keep quotes but stop collecting minute candles.
            # Request the missing minutes once when a viewer returns.
            self.seeded.intersection_update(self.chart_symbols)
        selected = list(dict.fromkeys([*(selected if self.settings["enabled"] else ()), *dashboard]))
        charts &= self.chart_symbols
        token = os.environ.get(TOKEN_NAME)
        if not selected or not token:
            self.close()
            self.set_state("idle", "Select a live chart or pin a stock." if token else "Upstox token is not configured.")
            return
        db = store()
        usage = db.usage()
        policy = usage["policy"]
        if not policy or policy["budget"] > db.daily_limit:
            policy = db.ensure_daily_budget()
        if policy["stopped"]:
            self.close()
            self.set_state("budget", "Upstox paused until midnight IST.")
            return
        now = datetime.now(DC.IST)
        if usage["cooldownUntil"] > now.timestamp():
            self.close()
            self.set_state("cooldown", "Upstox requested a cooldown.")
            return
        if DC.market_info(at=now)["status"] != "open":
            self.close()
            self.set_state("closed", "Waiting for the next NSE session.")
            return
        if self.session != now.date():
            self.close()
            with self.lock:
                self.bars.clear()
                self.quotes.clear()
                self.minute_prices.clear()
                self.versions = {sym: version + 1 for sym, version in self.versions.items()}
            self.session = now.date()
            self.keys.clear()
            self.bad_symbols.clear()
            self.seeded.clear()
            self.seed_until.clear()
            self.seed_retry_at = 0
            self.reconnect_at = 0
        if time.monotonic() < self.reconnect_at:
            return
        websocket, _ = dependencies()
        feed = adapter()[0]["UpstoxMarket"](token, db)
        unresolved = set(selected) - self.keys.keys() - self.bad_symbols
        if unresolved:
            indices = {sym: INDEX_KEYS[sym] for sym in unresolved if sym in INDEX_KEYS}
            equities = unresolved - indices.keys()
            found = {**indices, **(feed.instruments(equities) if equities else {})}
            self.keys.update(found)
            self.bad_symbols.update(unresolved - found.keys())
        by_key = {self.keys[sym]: sym for sym in selected if sym in self.keys}
        if not by_key:
            self.close()
            self.set_state("idle", "Choose a symbol in the NSE equity list.")
            return
        if not self.sock:
            self.set_state("connecting", "Authorizing Upstox.")
            url = stream_url(feed.get(AUTHORIZATION))
            db.reserve()
            try:
                self.sock = websocket.create_connection(url, timeout=5, redirect_limit=0)
            except Exception as exc:
                if getattr(exc, "status_code", None) == 429:
                    db.cooldown(60)
                raise RuntimeError("Upstox stream could not connect.") from None
            self.sock.settimeout(0.5)
            self.subscribed = set()
            self.seeded.clear()
        if db.usage()["policy"]["stopped"]:
            self.close()
            self.set_state("budget", "Upstox paused until midnight IST.")
            return
        removed = self.subscribed - by_key.keys()
        for method, keys in (("unsub", removed), ("sub", by_key.keys() - self.subscribed)):
            if keys:
                self.sock.send_binary(json.dumps({"guid": str(time.time_ns()), "method": method,
                                                  "data": {"mode": "full", "instrumentKeys": sorted(keys)}}).encode())
        self.seeded.difference_update(self.by_key[key] for key in removed if key in self.by_key)
        with self.lock:
            self.subscribed = set(by_key)
            self.by_key = by_key
        if self.state != "streaming":
            self.set_state("streaming")
        if time.monotonic() < self.seed_retry_at:
            return
        for sym in selected:
            if sym in charts and sym in self.keys and sym not in self.seeded:
                try:
                    self.seed(feed, sym, self.keys[sym], now)
                    self.set_state("streaming")
                except ValueError:
                    self.seed_retry_at = time.monotonic() + 60
                    self.set_state("streaming", "Earlier candles are temporarily unavailable. Showing streamed data.")
                if db.usage()["policy"]["stopped"]:
                    self.close()
                    self.set_state("budget", "Upstox paused until midnight IST.")
                break


MONITOR = Monitor()
