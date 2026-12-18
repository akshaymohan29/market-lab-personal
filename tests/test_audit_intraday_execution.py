"""Offline intraday execution, timestamp and prefix checks with independent expectations."""
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

from lab import engine, features, live
from lab.strategies import STRATEGIES
from test_audit_intraday_rules import I, apply, fixture


MINUTES = {"1m": 1, "5m": 5, "15m": 15, "60m": 60}
MODES = ("rr1", "rr15", "rr2", "rr3", "be2", "trail", "scale", "eod")
IST = "Asia/Kolkata"
DAY = pd.Timestamp("2026-10-05", tz=IST)


def frame(tf, days=12, seed=4719):
    dates = pd.bdate_range(DAY, periods=days)
    index = pd.DatetimeIndex([day + pd.Timedelta(minutes=m)
                              for day in dates for m in range(555, 930, tf)])
    rng = np.random.default_rng(seed)
    c = 120 + np.cumsum(rng.normal(0, 0.5, len(index)))
    o = np.r_[c[0], c[:-1]]
    return pd.DataFrame(dict(open=o, high=np.maximum(o, c) + rng.uniform(.1, 1, len(c)),
                             low=np.minimum(o, c) - rng.uniform(.1, 1, len(c)),
                             close=c, volume=rng.integers(100, 10000, len(c))), index=index)


def bar_dict(candles):
    return {k: np.array(column, dtype=float) for k, column in zip(("o", "h", "l", "c", "atr"), zip(*candles))}


def execution_frame(mins, tf, *, side=1, opens=None, highs=None, lows=None, closes=None):
    n = len(mins)
    ts = int(DAY.timestamp()) + 60 * np.array(mins)
    returns = dict(n=n, tf=tf, day=np.zeros(n, dtype=int), mins=np.array(mins), ts=ts,
                   side=side, atr=np.ones(n), dup=np.ones(n, bool), ix_up=np.ones(n, bool),
                   vwap=np.full(n, side * 100 - 1), ema21=np.ones(n), ema50=np.zeros(n))
    for key, value, default in (("o", opens, 100), ("h", highs, 101), ("l", lows, 99), ("c", closes, 100)):
        returns[key] = np.asarray(value if value is not None else np.full(n, side * 100 + default - 100), float)
    for key in ("rvol", "chg", "rs", "gap", "datr_pct", "adx", "d_ret5"):
        returns[key] = np.zeros(n)
    return returns


def signal(g):
    return (g["mins"] <= 555 + g["tf"]) & (g["side"] == 1), np.full(g["n"], 95.)


def chart(f, fm, tf, *, mode="rr2", now=None):
    if now is None:
        now = int(DAY.timestamp()) + 915 * 60
    with patch.dict(live.STRATEGIES, {"audit": signal}), patch.object(live, "_features", return_value=(f, fm)), \
         patch.object(live, "cost_frac", return_value=0), patch.object(live.time, "time", return_value=now):
        return live.chart_trades("SYNTH", tf=tf, trend="DI", strat="audit", exit_mode=mode)


class IntradayExecutionAudit(unittest.TestCase):
    def test_manual_exit_vectors_all_modes(self):
        self.assertEqual(set(engine.MODES), set(MODES))
        quiet = (100, 103, 99, 102, 4)
        conflict = (100, 120, 94, 110, 2)
        gap = (92, 110, 90, 101, 2)
        for mode in MODES:
            with self.subTest(mode=mode):
                for candles, expected in (
                    ([quiet], (0, 102, "15:15 exit", .4)),
                    ([conflict], (0, 95, "stop", -1)),
                    ([quiet, gap], (1, 92, "stop", -1.6)),
                ):
                    result = engine.walk(bar_dict(candles), 0, 95, 100, 5, len(candles) - 1, mode)
                    self.assertEqual((result.bar, result.price, result.reason), expected[:3])
                    self.assertAlmostEqual(result.gross, expected[3], delta=1e-9)
        for mode, level, expected_r in (("rr1", 105, 1), ("rr15", 107.5, 1.5), ("rr2", 110, 2),
                                         ("rr3", 115, 3), ("be2", 110, 2), ("scale", 115, 2)):
            with self.subTest(target=mode):
                exact = [quiet, (106, level, 101, level, 2)] if mode in ("be2", "scale") else [
                    (100, level, 99, level, 2)]
                for candles, at in (
                    (exact, len(exact)-1),
                    ([quiet, (level + 3, level + 4, 92, level, 2)], 1),
                ):
                    item = engine.walk(bar_dict(candles), 0, 95, 100, 5, len(candles)-1, mode)
                    self.assertEqual((item.bar, item.price, item.reason, item.target), (at, level, "target", level))
                    self.assertAlmostEqual(item.gross, expected_r, delta=1e-9)
        for mode, expected_r in (("be2", 0), ("scale", .5)):
            # An open below entry precedes the 1R touch and cannot fill the new stop.
            item = engine.walk(bar_dict([quiet, (98, 106, 97, 104, 2)]), 0, 95, 100, 5, 1, mode)
            self.assertEqual((item.bar, item.price, item.reason), (1, 100, "break-even stop"))
            self.assertAlmostEqual(item.gross, expected_r, delta=1e-9)
        trail = engine.walk(bar_dict([(100, 110, 96, 108, 2), (104, 107, 101, 105, 2)]),
                            0, 95, 100, 5, 1, "trail")
        self.assertEqual((trail.bar, trail.price, trail.reason, trail.gross), (1, 104, "trail stop", .8))

    def test_next_open_time_exit_and_pending_across_chart_timeframes(self):
        for name, tf in MINUTES.items():
            with self.subTest(tf=name):
                mins = list(range(555, 915, tf))
                opens = np.full(len(mins), 100.)
                opens[1] = 101.
                f = execution_frame(mins, tf, opens=opens)
                fm = execution_frame(mins, tf, side=-1)
                historical = chart(f, fm, name, mode="eod")
                trade, = historical["trades"]
                self.assertEqual((trade["side"], trade["signal_ts"], trade["t_in"], trade["p_in"],
                                  trade["status"], trade["t_out"], trade["p_out"], trade["reason"]),
                                 (1, int(DAY.timestamp()) + 555 * 60, int(DAY.timestamp()) + (555+tf)*60,
                                  101., "CLOSED", int(DAY.timestamp()) + (915-tf)*60, 100., "15:15 exit"))
                self.assertEqual(historical["summary"]["n"], 1)
                pending = chart(execution_frame(mins[:1], tf), execution_frame(mins[:1], tf, side=-1), name,
                                mode="eod", now=int(DAY.timestamp()) + mins[1] * 60)
                self.assertEqual((pending["trades"][0]["status"], pending["summary"]["n"]), ("SIGNAL", 0))
                active = chart(execution_frame(mins[:2], tf), execution_frame(mins[:2], tf, side=-1), name,
                               mode="eod", now=int(DAY.timestamp()) + (mins[1]+tf)*60)
                self.assertEqual((active["trades"][0]["status"], active["summary"]["n"]), ("OPEN", 0))

    def test_timeframe_prepare_minute_duration(self):
        data = frame(1, days=1)
        with patch.object(engine.B, "load", side_effect=lambda _, tf: None if tf == "1d" else data):
            for name, duration in MINUTES.items():
                with self.subTest(name=name):
                    self.assertEqual(engine.prepare("SYNTH", name)[0]["tf"], duration)

    def test_missing_expected_open_is_never_substituted_with_later_open(self):
        for name, tf in MINUTES.items():
            mins = [m for m in range(555, 915, tf) if m != 555 + tf]
            f = execution_frame(mins, tf)
            fm = execution_frame(mins, tf, side=-1)
            with self.subTest(name=name):
                self.assertEqual(chart(f, fm, name)["trades"], [])
                self.assertEqual(engine.run_symbol("SYNTH", f, fm, 0, ("DI",), {"audit": signal}), [])

    def test_missing_squareoff_does_not_emit_a_closed_trade(self):
        for missing in (570, 910):
            mins = [m for m in range(555, 920, 5) if m != missing]
            f = execution_frame(mins, 5)
            fm = execution_frame(mins, 5, side=-1)
            with self.subTest(missing=missing):
                self.assertEqual(chart(f, fm, "5m", mode="eod")["trades"], [])
                self.assertEqual(engine.run_symbol("SYNTH", f, fm, 0, ("DI",), {"audit": signal}), [])
        partial = execution_frame([555, 560], 5)
        partial_mirror = execution_frame([555, 560], 5, side=-1)
        self.assertEqual(chart(partial, partial_mirror, "5m", mode="eod")["trades"], [])

    def test_already_realized_stop_retained_on_partial_session(self):
        mins = [555, 560]
        f = execution_frame(mins, 5, lows=[99, 94])
        fm = execution_frame(mins, 5, side=-1)
        self.assertEqual(chart(f, fm, "5m")["trades"][0]["reason"], "stop")
        historical, = engine.run_symbol("SYNTH", f, fm, 0, ("DI",), {"audit": signal})
        for mode in MODES:
            self.assertEqual(historical[mode], -1.)

    def test_opening_ranges_keep_scheduled_clock_windows(self):
        source = frame(5, days=1)
        for missing in (0, 1):
            sliced = source.drop(source.index[missing])
            f = features.build(sliced, None, 5)
            self.assertTrue(np.isnan(f["or15h"]).all())
            self.assertTrue(np.isnan(f["or30h"]).all())
        good = features.build(source, None, 5)
        for label, length in (("or15", 3), ("or30", 6)):
            self.assertTrue(np.isnan(good[label + "h"][:length]).all())
            self.assertEqual(good[label + "h"][length], source.high.iloc[:length].max())

    def test_double_bottom_does_not_keep_prior_session_lows(self):
        f = fixture()
        apply(f, {("swl_confirmed", -4): True, ("swl_confirmed", -2): True, ("c", 0): 103,
                  ("h", -5): 102})
        f["day"][I:] = 1
        self.assertFalse(STRATEGIES["Double bottom"](f)[0][I])

    def test_double_bottom_uses_between_pivot_high_and_same_session_pivots(self):
        f = fixture()
        apply(f, {("swl_confirmed", -4): True, ("swl_confirmed", -2): True,
                  ("h", -5): 104, ("c", 0): 103})
        rule = STRATEGIES["Double bottom"]
        self.assertFalse(rule(f)[0][I])
        f["c"][I] = 105
        self.assertTrue(rule(f)[0][I])
        # The first low is confirmed today but its underlying pivot was yesterday.
        f["day"][I-5:] = 1
        self.assertFalse(rule(f)[0][I])

    def test_all_rule_signals_stops_and_features_survive_prefix_replay(self):
        daily = frame(60, days=74).resample("D").agg({"open": "first", "high": "max", "low": "min",
                                                       "close": "last", "volume": "sum"}).dropna()
        daily.index -= pd.offsets.BDay(59)
        for name, tf in MINUTES.items():
            with self.subTest(name=name):
                raw = frame(tf)
                split = len(raw) * 7 // 11
                changed = raw.copy()
                changed.iloc[split:, :4] *= 1.3
                changed.iloc[split:, 4] *= 11
                for side in (1, -1):
                    transform = features.mirror if side < 0 else lambda x: x
                    index = transform(frame(tf, seed=128))
                    changed_index = index.copy()
                    changed_index.iloc[split:, :4] *= .85
                    changed_index.iloc[split:, 4] *= 5
                    oriented_daily = transform(daily)
                    past = oriented_daily.index < raw.index[split-1].normalize()
                    changed_daily = oriented_daily.copy()
                    changed_daily.loc[~past, ["open", "high", "low", "close"]] *= 1.25
                    variants = [(raw, index, oriented_daily), (changed, changed_index, changed_daily),
                                (raw.iloc[:split], index.iloc[:split], oriented_daily.loc[past])]
                    vectors = []
                    for stock, benchmark, daily_input in variants:
                        context = features.index_context(features.build(benchmark, daily_input, tf, sign=side))
                        vectors.append(features.build(transform(stock), daily_input, tf, context, side))
                    original = vectors[0]
                    for variant in vectors[1:]:
                        for key, val in original.items():
                            if isinstance(val, np.ndarray) and key != "last":
                                np.testing.assert_array_equal(variant[key][:split], val[:split], err_msg=key)
                        for rule, fn in STRATEGIES.items():
                            for actual, expected in zip(fn(variant), fn(original)):
                                np.testing.assert_array_equal(actual[:split], expected[:split], err_msg=rule)

    def test_cached_chart_candles_survive_a_quote_timeout(self):
        local = frame(5, days=1)
        with patch.object(live, "_CACHE", {}), patch.object(live.B, "load", return_value=local), \
             patch.object(live.M, "get_json", side_effect=TimeoutError("offline quote")), \
             patch.object(live.M, "now_ist", return_value=DAY + pd.Timedelta(hours=15, minutes=30)):
            pd.testing.assert_frame_equal(live.bars("SYNTH", "5m"), local)

    def test_chart_win_rate_uses_net_r_before_display_rounding(self):
        mins = list(range(555, 915, 5))
        closes = np.full(len(mins), 100.)
        closes[-1] = 100.02
        f = execution_frame(mins, 5, closes=closes)
        fm = execution_frame(mins, 5, side=-1)
        actual = chart(f, fm, "5m", mode="eod")
        self.assertEqual(actual["trades"][0]["R"], 0.)
        self.assertEqual(actual["summary"], {"n": 1, "win": 100., "avgR": .004, "totR": 0.})
