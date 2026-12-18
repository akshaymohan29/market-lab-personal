"""Opt-in frozen-data replay. Signals/filters are production inputs to an independent execution ledger."""
import hashlib
import os
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

from lab import engine, live
from lab.strategies import STRATEGIES
from test_audit_intraday_execution import IST, MODES


ROOT = os.getenv("MARKETLAB_AUDIT_BARS")
CUTOFF = pd.Timestamp("2026-12-18", tz=IST)
SYMBOLS = {5: ("AZAD", "NIFTY", "SENSEX"), 60: ("AZAD", "CUPID", "INDHOTEL", "NIFTY", "SENSEX")}
TARGET_R = {"rr1": 1, "rr15": 1.5, "rr2": 2, "rr3": 3, "be2": 2, "scale": 3}


def read(symbol, timeframe):
    file = Path(ROOT) / timeframe / f"{symbol}.pkl"
    bars = pd.read_pickle(file)
    bars = bars.loc[(bars.index < CUTOFF) & (bars.index <= pd.Timestamp(file.stat().st_mtime, unit="s", tz="UTC"))]
    print(f"INPUT {timeframe} {symbol} {len(bars)} {bars.index[0]} {bars.index[-1]} "
          f"{hashlib.sha256(file.read_bytes()).hexdigest()}")
    return bars


def raw_candles(raw, side):
    result = {}
    previous = None
    atr = None
    for t, candle in zip(raw.index, raw.itertuples(index=False)):
        low, high = (candle.low, candle.high) if side == 1 else (-candle.high, -candle.low)
        close = side * candle.close
        true_range = max(high - low, abs(high - previous), abs(low - previous)) if previous is not None else high - low
        atr = true_range if atr is None else (13 * atr + true_range) / 14
        result[t] = (side * candle.open, high, low, close, atr)
        previous = close
    return result


def exit_ledger(candles, entry, stop, step, mode):
    # Walk scheduled exchange times, ending when an unobserved path prevents a fill.
    entry_price = candles[entry][0]
    unit_r = entry_price - stop
    target = entry_price + TARGET_R[mode] * unit_r if mode in TARGET_R else None
    trigger = entry_price + unit_r
    protective = stop
    locked = False
    highest = entry_price
    cutoff = entry.normalize() + pd.Timedelta(hours=15, minutes=15)
    for timestamp in pd.date_range(entry, cutoff - step, freq=step):
        if timestamp not in candles:
            return None
        op, hi, lo, close, atr = candles[timestamp]
        if mode in {"be2", "scale"} and op >= trigger:
            protective, locked = entry_price, True
        reason = None
        price = None
        if target is not None and op >= target:
            price, reason = target, "target"
        elif lo <= protective:
            price = min(op, protective)
            reason = "stop" if protective == stop else ("trail stop" if mode == "trail" else "break-even stop")
        else:
            if mode in {"be2", "scale"} and not locked and hi >= trigger:
                protective, locked = entry_price, True
                if lo <= protective:
                    price, reason = protective, "break-even stop"
            if reason is None and target is not None and hi >= target:
                price, reason = target, "target"
        if reason is None and timestamp + step == cutoff:
            price, reason = close, "15:15 exit"
        if reason:
            gross = (price - entry_price) / unit_r
            adverse = (price - abs(price) * .001 - entry_price) / unit_r
            if mode == "scale" and locked:
                gross = (1 + gross) / 2
                adverse = (1 - abs(trigger) * .001 / unit_r + adverse) / 2
            return timestamp, price, reason, gross, adverse
        if mode == "trail":
            highest = max(highest, hi)
            protective = max(protective, highest - 2.5 * atr,
                             entry_price if highest >= trigger else stop)


def cost_fraction(symbol):
    if symbol in ("NIFTY", "SENSEX"):
        brokerage, charges, tax = 40 / 1500000, 2 * (.0000173 + .000001), .0005 + .00002 + .0002
    else:
        brokerage, charges, tax = 40 / 250000, 2 * (.0000297 + .000001), .00025 + .00003 + .0004
    return (brokerage + charges) * 1.18 + tax


@unittest.skipUnless(ROOT, "set MARKETLAB_AUDIT_BARS to the frozen bars directory")
class FrozenIntradayAudit(unittest.TestCase):
    def test_frozen_raw_ohlc_against_backtest(self):
        daily = {symbol: read(symbol, "1d") for symbol in sorted(set().union(*SYMBOLS.values()))}
        for minutes, symbols in SYMBOLS.items():
            tf = f"{minutes}m"
            frozen = {symbol: read(symbol, tf) for symbol in symbols}
            step = pd.Timedelta(minutes=minutes)
            seen = set()
            tally = 0
            adverse_delta = 0.0
            for symbol, raw in frozen.items():
                with self.subTest(symbol=symbol, tf=tf):
                    with patch.object(engine.B, "load", side_effect=lambda s, t: daily[s] if t == "1d" else frozen[s]), \
                         patch.dict(engine._G, clear=True):
                        engine.set_index(tf)
                        pair = engine.prepare(symbol, tf)
                    cost = cost_fraction(symbol)
                    self.assertAlmostEqual(engine.cost_frac(symbol), cost, delta=1e-12)
                    real = engine.run_symbol(symbol, *pair, engine.cost_frac(symbol), trends=("I",))
                    expected = {}
                    expected_chart = {}
                    for side, f in zip((1, -1), pair):
                        candles = raw_candles(raw, side)
                        for name, strategy in STRATEGIES.items():
                            signals, stops = strategy(f)
                            trend = (f["c"] > f["vwap"]) & (f["ema21"] > f["ema50"])
                            taken = set()
                            for i in np.flatnonzero(signals & trend):
                                signal_time = raw.index[i]
                                entry = signal_time + step
                                cutoff = entry.normalize() + pd.Timedelta(hours=15, minutes=15)
                                if (entry not in candles or entry.date() != signal_time.date()
                                        or entry.date() in taken or entry.hour * 60 + entry.minute > 870
                                        or entry + step > cutoff):
                                    continue
                                stop = stops[i]
                                price = candles[entry][0]
                                unit_r = price - stop
                                if not np.isfinite(unit_r) or unit_r <= 0 or cost * abs(price) / unit_r > .2:
                                    continue
                                taken.add(entry.date())
                                results = {mode: exit_ledger(candles, entry, stop, step, mode) for mode in MODES}
                                key = (name, side, int(entry.timestamp()))
                                expected_chart[key] = (price, stop, int(signal_time.timestamp()), results)
                                if any(outcome is None for outcome in results.values()):
                                    continue
                                path = pd.date_range(entry, cutoff - step, freq=step)
                                # MFE can only be finalized once the complete path or original stop is seen.
                                for t in path:
                                    if t not in candles:
                                        break
                                    if candles[t][2] <= stop:
                                        break
                                else:
                                    t = None
                                if t is not None and t not in candles:
                                    continue
                                expected[key] = (price, unit_r, results)
                    observed = {(row["strat"], row["side"], row["ts"]): row for row in real}
                    self.assertEqual(len(real), len(observed))
                    self.assertEqual(set(observed), set(expected))
                    for key, (price, unit_r, results) in expected.items():
                        row = observed[key]
                        self.assertAlmostEqual(row["entry"], abs(price), delta=1e-9)
                        self.assertAlmostEqual(row["risk_pct"], unit_r / abs(price) * 100, delta=1e-9)
                        self.assertAlmostEqual(row["cost_r"], cost * abs(price) / unit_r, delta=1e-9)
                        for mode, (_, _, _, gross, adverse) in results.items():
                            self.assertAlmostEqual(row[mode], gross, delta=1e-9, msg=str((key, mode)))
                            adverse_delta += adverse - gross
                    seen.update(row["strat"] for row in real)
                    tally += len(real)
                    scored_chart = 0
                    if symbol == "NIFTY":
                        with patch.object(live, "_features", return_value=pair), \
                             patch.object(live.time, "time", return_value=CUTOFF.timestamp()):
                            for name in STRATEGIES:
                                for mode in MODES:
                                    payload = live.chart_trades(symbol, tf, name, "I", mode)
                                    want = {}
                                    for (rule, side, entry), (price, stop, signal, modes) in expected_chart.items():
                                        if name != rule or modes[mode] is None:
                                            continue
                                        time, fill, reason, gross, _ = modes[mode]
                                        want[(side, entry)] = (signal, int(time.timestamp()), round(side * price, 2),
                                                               round(side * fill, 2), reason, "CLOSED",
                                                               round(gross - cost * abs(price) / (price-stop), 2))
                                    actual = {(row["side"], row["t_in"]):
                                              (row["signal_ts"], row["t_out"], row["p_in"], row["p_out"],
                                               row["reason"], row["status"], row["R"])
                                              for row in payload["trades"]}
                                    self.assertEqual(actual, want, msg=str((tf, name, mode)))
                                    self.assertEqual(payload["summary"]["n"], len(want))
                                    scored_chart += len(actual)
                    print(f"REPLAY {tf} {symbol} {len(real)} trades {len(real) * len(MODES)} exits "
                          f"{len({row['strat'] for row in real})} active rules; {scored_chart} chart exits")
            print(f"TOTAL {tf} {tally} trades {tally * len(MODES)} exits {len(seen)} active rules; "
                  f"adverse gross-R change {adverse_delta:.3f}; inactive {sorted(set(STRATEGIES) - seen)}")
