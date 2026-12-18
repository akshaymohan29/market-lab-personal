import json
import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pandas as pd

from sm import feed, live_prices
from sm import upstox_live as live
from sx import live as sector_live


class UpstoxLiveTests(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.path = Path(tmp) / "shared.sqlite3"
        self.enterContext(patch.object(live, "DATABASE", self.path))
        self.enterContext(patch.object(live, "SETTINGS", Path(tmp) / "settings.json"))
        self.enterContext(patch.dict(os.environ, {"INDIATRADE_UPSTOX_DAILY_LIMIT": "100"}))
        self.monitor = live.Monitor()

    def test_two_app_clients_cannot_cross_cutoff_and_restart_cannot_unlock(self):
        now = datetime(2026, 12, 14, 10, tzinfo=live.DC.IST).timestamp()
        store = live.store()
        store.set_daily_budget(5, now)
        def reserve(i):
            try:
                live.store().reserve(now=now, for_exit=bool(i % 2))
                return 1
            except ValueError:
                return 0
        with ThreadPoolExecutor(max_workers=8) as pool:
            self.assertEqual(sum(pool.map(reserve, range(24))), 4)
        self.assertEqual(live.store().usage(now)["policy"]["today"], 4)
        self.assertTrue(live.store().set_daily_budget(100, now)["stopped"])
        with self.assertRaisesRegex(ValueError, "80%"):
            live.store().reserve(now=now, for_exit=True)
        self.assertFalse(live.store().usage(now + 86400)["policy"]["stopped"])
        live.store().reserve(now=now + 86400)

    def test_lowering_cap_stops_current_existing_usage(self):
        db = live.store()
        db.reserve()
        db.reserve()
        p = db.set_daily_budget(3)
        self.assertEqual(p["stopAt"], 2)
        self.assertTrue(p["stopped"])
        self.assertTrue(db.set_daily_budget(100)["stopped"])

    def test_enabling_with_only_token_uses_automatic_daily_limit(self):
        db = live.store()
        self.assertIsNone(db.usage()["policy"])
        with patch.dict(os.environ, {live.TOKEN_NAME: "fixture"}), patch.object(live, "dependencies"):
            result = self.monitor.save({"enabled": True, "pinned": ["TCS"]})
        self.assertTrue(result["settings"]["enabled"])
        self.assertEqual(result["usage"]["policy"]["budget"], 100)
        self.assertEqual(result["usage"]["policy"]["stopAt"], 80)
        self.assertEqual(result["usage"]["today"], 0)

    def test_automatic_limit_keeps_saved_lower_cap_and_same_day_stop(self):
        db = live.store()
        db.set_daily_budget(4)
        with patch.dict(os.environ, {live.TOKEN_NAME: "fixture"}), patch.object(live, "dependencies"):
            result = self.monitor.save({"enabled": True, "pinned": []})
        self.assertEqual(result["usage"]["policy"]["budget"], 4)
        for _ in range(3):
            db.reserve()
        self.assertTrue(db.ensure_daily_budget()["stopped"])
        with patch.dict(os.environ, {"INDIATRADE_UPSTOX_DAILY_LIMIT": "2"}):
            revised = live.store().ensure_daily_budget()
        self.assertEqual(revised["budget"], 2)
        self.assertTrue(revised["stopped"])

    def test_temporary_lease_and_pinned_stock(self):
        self.monitor.settings = {"enabled": True, "pinned": ["TCS"]}
        chart = {"client": "00000000-0000-4000-8000-000000000000", "sym": "PNB"}
        with patch.object(live.time, "monotonic", return_value=1):
            self.monitor.lease(chart)
            self.assertEqual(self.monitor.symbols(), (["PNB", "TCS"], {"PNB"}))
        with patch.object(live.time, "monotonic", return_value=42):
            self.assertEqual(self.monitor.symbols(), (["TCS"], set()))
        self.monitor.lease(chart)
        self.monitor.lease({**chart, "sym": None})
        self.assertEqual(self.monitor.symbols(), (["TCS"], set()))

    def test_cutoff_closes_socket_before_any_provider_call(self):
        db = live.store()
        db.set_daily_budget(2)
        db.reserve()
        self.monitor.settings = {"enabled": True, "pinned": ["TCS"]}
        socket = self.monitor.sock = Mock()
        with patch.dict(os.environ, {live.TOKEN_NAME: "fixture"}), patch.object(live, "dependencies") as deps:
            self.monitor.step()
        socket.close.assert_called_once()
        deps.assert_not_called()
        self.assertEqual(self.monitor.state, "budget")

    def test_authorization_handshake_and_backfill_take_three_slots_then_socket_closes(self):
        db = live.store()
        db.set_daily_budget(4)
        self.monitor.settings = {"enabled": True, "pinned": []}
        self.monitor.lease({"client": "00000000-0000-4000-8000-000000000000", "sym": "TCS"})
        socket = Mock()
        socket_module = Mock()
        socket_module.create_connection.return_value = socket
        feed = Mock()
        feed.instruments.return_value = {"TCS": "NSE_EQ|INE467B01029"}
        def authorize(_path):
            db.reserve()
            return {"authorized_redirect_uri": "wss://stream.upstox.com/feeds?code=fixture"}
        def backfill(*args, **kwargs):
            db.reserve()
            return [], False
        feed.get.side_effect = authorize
        feed.candle_data.side_effect = backfill
        with (
            patch.dict(os.environ, {live.TOKEN_NAME: "fixture"}),
            patch.object(live, "dependencies", return_value=(socket_module, Mock())),
            patch.object(live, "adapter", return_value=({"UpstoxMarket": Mock(return_value=feed)}, {})),
            patch.object(live, "store", return_value=db),
            patch.object(live.DC, "market_info", return_value={"status": "open"}),
        ):
            self.monitor.step()
            self.monitor.step()
        self.assertEqual(db.usage()["policy"]["today"], 3)
        feed.get.assert_called_once_with(live.AUTHORIZATION)
        socket.send_binary.assert_called_once()
        socket.close.assert_called_once()
        socket.recv.assert_not_called()
        self.assertEqual(self.monitor.state, "budget")

    def test_dashboard_shares_one_connection_and_only_backfills_open_charts(self):
        db = live.store()
        db.set_daily_budget(7)
        stocks = ["TCS", *[f"TEST{i}" for i in range(30)]]
        keys = {s: f"NSE_EQ|{i:012d}" for i, s in enumerate(stocks)}
        self.monitor.dashboard_symbols = lambda: ("NIFTY", *stocks)
        socket = Mock()
        socket_module = Mock()
        socket_module.create_connection.return_value = socket
        broker = Mock()
        broker.instruments.return_value = keys

        def authorize(_):
            db.reserve()
            return {"authorized_redirect_uri": "wss://stream.upstox.com/feeds?code=fixture"}

        def backfill(*args, **kwargs):
            db.reserve()
            return [], False

        broker.get.side_effect = authorize
        broker.candle_data.side_effect = backfill
        with (
            patch.dict(os.environ, {live.TOKEN_NAME: "fixture"}),
            patch.object(live, "dependencies", return_value=(socket_module, Mock())),
            patch.object(live, "adapter", return_value=({"UpstoxMarket": Mock(return_value=broker)}, {})),
            patch.object(live, "store", return_value=db),
            patch.object(live.DC, "market_info", return_value={"status": "open"}),
        ):
            self.monitor.maintain()
            broker.candle_data.assert_not_called()
            subscription = json.loads(socket.send_binary.call_args.args[0])
            self.assertEqual(set(subscription["data"]["instrumentKeys"]), {*keys.values(), live.INDEX_KEYS["NIFTY"]})
            self.assertEqual(db.usage()["today"], 2)

            self.monitor.settings = {"enabled": True, "pinned": []}
            self.monitor.lease({"client": "00000000-0000-4000-8000-000000000000", "sym": "TCS"})
            self.monitor.maintain()
            broker.candle_data.assert_called_once()
            self.assertEqual(broker.candle_data.call_args.args[0], keys["TCS"])
            self.assertEqual(db.usage()["today"], 3)

            # Dashboard quotes keep streaming, but full minute candles stop with the last viewer.
            client = "00000000-0000-4000-8000-000000000000"
            self.monitor.lease({"client": client, "sym": None})
            self.monitor.maintain()
            self.assertNotIn("TCS", self.monitor.chart_symbols)
            broker.candle_data.assert_called_once()
            self.monitor.lease({"client": client, "sym": "TCS"})
            self.monitor.maintain()
            self.monitor.maintain()
            self.assertEqual(broker.candle_data.call_count, 2)
            self.assertEqual(db.usage()["today"], 4)

            # Another client consuming the next shared slot stops this feed too.
            db.reserve()
            self.monitor.maintain()
            self.assertEqual(self.monitor.state, "budget")
            self.assertEqual(db.usage()["today"], 5)

        broker.get.assert_called_once_with(live.AUTHORIZATION)
        socket_module.create_connection.assert_called_once()
        socket.send_binary.assert_called_once()
        socket.close.assert_called_once()

    def test_dashboard_prices_use_market_and_index_ticks_until_budget_pause(self):
        now = datetime(2026, 12, 14, 9, 17, tzinfo=live.DC.IST)
        stamp = int(now.timestamp())
        day = int(now.replace(hour=0, minute=0).timestamp())
        equity, index = "NSE_EQ|INE467B01029", live.INDEX_KEYS["NIFTY"]
        self.monitor.dashboard_active = True
        self.monitor.keys = {"TCS": equity, "NIFTY": index}
        self.monitor.subscribed = {equity, index}
        self.monitor.state = "streaming"

        def instrument(ltp, opening, field):
            data = SimpleNamespace(
                ltpc=SimpleNamespace(ltt=stamp * 1000, ltp=ltp, cp=opening),
                marketOHLC=SimpleNamespace(ohlc=[
                    SimpleNamespace(interval="1d", ts=day * 1000, open=opening, high=ltp, low=opening, close=ltp, vol=300),
                    SimpleNamespace(interval="I1", ts=(stamp - 60) * 1000, open=opening, high=ltp, low=opening, close=ltp, vol=50),
                ]),
            )
            return SimpleNamespace(fullFeed=SimpleNamespace(**{field: data}, HasField=lambda name: name == field))

        msg = SimpleNamespace(feeds={equity: instrument(102, 100, "marketFF"),
                                     index: instrument(21000, 20000, "indexFF")})
        self.monitor.accept(msg, {equity: "TCS", index: "NIFTY"}, now, tracked=set())
        self.assertEqual(self.monitor.bars, {})
        self.assertEqual(self.monitor.minute_closes("TCS"), {stamp - 60: 102})
        rows = [{"sym": "TCS", "ltp": 100, "from_open": 0, "disp": 0}]
        with patch.object(live_prices, "MONITOR", self.monitor), patch.object(live_prices.angel, "mode", return_value="upstox"):
            self.assertEqual(sector_live.price("TCS")["ltp"], 102)
            self.assertEqual(sector_live.index_value("NIFTY 50")["last"], 21000)
            self.assertAlmostEqual(feed._live(rows, {})[0][0]["from_open"], 2.0)
            self.monitor.state = "budget"
            self.assertEqual(feed._live(rows, {})[0], rows)
            self.assertIsNone(live_prices.quote("TCS"))

    def test_live_candles_use_provider_ohlc_and_completed_seed_wins(self):
        now = datetime(2026, 12, 14, 9, 17, tzinfo=live.DC.IST)
        stamp = int(now.timestamp()) - 60
        feed = SimpleNamespace(
            ltpc=SimpleNamespace(ltt=1000 * stamp, ltp=102, cp=98),
            marketOHLC=SimpleNamespace(ohlc=[
                SimpleNamespace(interval="I1", ts=1000 * stamp, open=100, high=103, low=99, close=102, vol=90),
                SimpleNamespace(interval="I1", ts=1000 * (stamp-86400), open=100, high=103, low=99, close=102, vol=90)
            ])
        )
        msg = SimpleNamespace(feeds={"eq": SimpleNamespace(fullFeed=SimpleNamespace(marketFF=feed, HasField=lambda _: True))})
        self.monitor.accept(msg, {"eq": "TCS"}, now)
        self.assertEqual(self.monitor.quotes["TCS"]["time"], stamp)
        self.assertEqual(list(self.monitor.bars["TCS"]), [stamp])
        self.assertEqual(self.monitor.bars["TCS"][stamp]["volume"], 90)
        final = {**self.monitor.bars["TCS"][stamp], "close": 103, "volume": 120}
        self.monitor.add_bars("TCS", [final], seed=True)
        self.monitor.accept(msg, {"eq": "TCS"}, now)
        self.assertEqual(self.monitor.bars["TCS"][stamp], final)

    def test_chart_status_calculates_indicators_on_new_candle_versions(self):
        first = int(datetime(2026, 12, 14, 9, 15, tzinfo=live.DC.IST).timestamp())
        prices = [(100, 101, 99, 100), (100, 102, 99.5, 101), (103, 105, 103, 104),
                  (103, 104, 102, 103), (104, 104, 102, 103), (108, 110, 108, 109)]
        candles = [dict(time=first + i * 60, open=o, high=h, low=l, close=c, volume=100)
                   for i, (o, h, l, c) in enumerate(prices)]
        previous_day = pd.DataFrame({"high": [107], "low": [98], "close": [100]},
                                    index=pd.DatetimeIndex(["2026-12-11"], tz=live.DC.IST))

        with patch.object(live.B, "load", return_value=previous_day) as load:
            self.assertIsNone(self.monitor.status("TCS")["read"])
            load.assert_not_called()
            self.monitor.add_bars("TCS", candles[:1])
            early = self.monitor.status("TCS")
            self.assertEqual(early["read"]["chart"]["vwap"], [{"time": first, "value": 100.0}])
            self.assertEqual(early["read"]["liquidity"]["or_hi"], 101)
            self.assertEqual(early["read"]["liquidity"]["pdh"], 107)
            self.assertEqual(early["read"]["liquidity"]["pdl"], 98)
            load.assert_called_once_with("TCS", "1d")

            unchanged = self.monitor.status("TCS", str(early["version"]))
            self.assertNotIn("candles", unchanged)
            self.assertNotIn("read", unchanged)
            load.assert_called_once()
            self.monitor.add_bars("TCS", candles[1:])
            updated = self.monitor.status("TCS", str(early["version"]))
            self.assertEqual(updated["candles"], candles)
            chart = updated["read"]["chart"]
            self.assertEqual(len(chart["vwap"]), len(candles))
            self.assertEqual(chart["events"][-1]["time"], candles[-1]["time"])
            self.assertEqual(chart["events"][-1]["type"], "BOS")
            self.assertEqual(chart["obs"][-1]["time"], candles[-2]["time"])
            self.assertEqual(chart["fvgs"][-1]["time"], candles[-1]["time"])

        # A missing daily cache or an early candle with no volume still leaves price candles usable.
        self.monitor.add_bars("PNB", [{**candles[0], "volume": 0}])
        with patch.object(live.B, "load", side_effect=FileNotFoundError):
            sparse = self.monitor.status("PNB")["read"]
        self.assertEqual(sparse["chart"]["vwap"], [])
        self.assertEqual(sparse["liquidity"]["or_hi"], 101)
        self.assertNotIn("pdh", sparse["liquidity"])

    def test_only_secure_upstox_stream_address(self):
        url = "wss://stream.upstox.com/feeds?code=fixture"
        self.assertEqual(live.stream_url({"authorized_redirect_uri": url}), url)
        for address in ("ws://stream.upstox.com", "wss://upstox.com.evil.net", "wss://foo.upstox.com:9000"):
            with self.assertRaisesRegex(ValueError, "invalid stream address"):
                live.stream_url({"authorized_redirect_uri": address})

    def test_legacy_and_corrupt_daily_context_leave_live_candles_available(self):
        first = int(datetime(2026, 12, 14, 9, 15, tzinfo=live.DC.IST).timestamp())
        candle = dict(time=first, open=100, high=101, low=99, close=100, volume=100)
        self.monitor.add_bars("TCS", [candle])
        with patch.object(live.B, "ROOT", self.path.parent):
            path = live.B.path("TCS", "1d")
            path.parent.mkdir()
            pd.DataFrame([candle]).to_pickle(path)
            self.assertEqual(self.monitor.status("TCS")["read"]["chart"]["vwap"][-1]["value"], 100)
        legacy = pd.DataFrame({"high": [108, 107], "low": [99, 98], "close": [103, 102]},
                              index=pd.DatetimeIndex(["2026-12-10", "2026-12-11"]))
        bad_prices = legacy.copy()
        bad_prices.loc["2026-12-11", "close"] = float("nan")
        for cached, has_prior_levels in ((legacy, True), (legacy.drop(columns="close"), False), (bad_prices, False)):
            with self.subTest(has_prior_levels=has_prior_levels), patch.object(live.B, "load", return_value=cached):
                result = self.monitor.status("TCS")
                self.assertEqual(result["candles"], [candle])
                self.assertEqual(result["read"]["chart"]["vwap"][-1]["value"], 100)
                if has_prior_levels:
                    self.assertEqual(result["read"]["liquidity"]["pdh"], 107)
                else:
                    self.assertNotIn("pdh", result["read"]["liquidity"])
