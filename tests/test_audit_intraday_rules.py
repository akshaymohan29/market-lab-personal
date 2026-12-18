"""Hand-computed signal vectors at the strategy/feature interface."""
import unittest

import numpy as np

from lab.strategies import STRATEGIES


I = 14
N = 16


def fixture():
    columns = {
        "o": 100, "h": 101, "l": 99, "c": 100, "atr": 2, "body": 1,
        "rng": 2, "low3": 98, "low6": 97, "pdh": 102, "pdl": 98,
        "cpr_top": 102, "cpr_bot": 101.75, "r1": 102, "dch": 102,
        "kcu": 102, "ema20": 100, "ema50": 99, "ema9": 99, "ema21": 100,
        "bbu": 102, "bbm": 100, "or15h": 102, "or15l": 98,
        "or30h": 104, "or30l": 96, "gap": 1, "k": 5, "hod_prev": 102,
        "mins": 813, "vwap": 101, "st_dir": -1, "st_line": 98, "macd": 0,
        "macds": 1, "rsi": 45, "rsi2": 20, "adx": 26, "pdi": 22, "mdi": 18,
        "rvol": 1.5, "rs": 1, "swh": 102, "swl": 97, "day": 0,
    }
    f = {key: np.full(N, val, dtype=float) for key, val in columns.items()}
    for key in ("squeeze", "first", "nr7", "inside_prev", "ha_nowick_bull", "ha_bull_prev",
                "bull_engulf", "hammer", "soldiers", "morning_star", "marubozu_bull",
                "swl_confirmed"):
        f[key] = np.zeros(N, dtype=bool)
    f["first"][0] = True
    f["n"] = N
    return f


def apply(f, values):
    for (key, offset), value in values.items():
        f[key][I + offset] = value


def at(**values):
    return {(key, 0): value for key, value in values.items()}


# Each row sets the positive signal, its computed stop, one boundary mutation,
# and the boundary's expected boolean. All undeclared candles are the baseline.
ORB = at(c=103)
PULLBACK = at(c=102)
CASES = {
    "ORB 15m": (ORB, 100, at(c=102), False),
    "ORB 30m": (at(c=105), 100, at(c=104), False),
    "Gap & go": ({("c", -14): 100.5, **at(c=102)}, 99, at(gap=0.4), False),
    "Opening drive": (at(c=102, h=103, k=0, body=2.5, rng=3), 99, at(gap=-0.2), False),
    "PDH breakout": (ORB, 97.6, at(k=0), False),
    "CPR breakout": (ORB, 97.8, at(c=102), False),
    "Pivot R1 break": (ORB, 97.6, at(c=102), False),
    "Donchian 20": (ORB, 96.8, at(c=102), False),
    "Keltner break": (ORB, 100, at(c=102), False),
    "BB squeeze": ({("squeeze", -1): True, **ORB}, 100, at(c=102), False),
    "NR7 + ORB": ({**ORB, **at(nr7=True)}, 100, at(nr7=False), False),
    "Bull flag": ({("c", -11): 94, **{("l", j): 100 for j in range(-4, 0)}, **at(c=102)},
                  99.8, {("c", -11): 96}, False),
    "Inside bar break": (at(c=102, inside_prev=True), 98.8, at(c=101), False),
    "Afternoon HOD": (ORB, 96.8, at(mins=810), True),
    "VWAP pullback": (PULLBACK, 97.6, at(k=3), True),
    "VWAP reclaim": (PULLBACK, 97.6, at(c=101), False),
    "EMA 9/21 cross": (at(ema9=101), 96.8, at(ema9=100), False),
    "EMA20 pullback": (PULLBACK, 97.6, at(l=100), True),
    "Supertrend flip": (at(st_dir=1), 98, at(st_dir=0), False),
    "MACD cross": (at(macd=2), 96.8, at(macd=1), False),
    "RSI pullback": ({("rsi", -2): 39, **at(rsi=51)}, 96.8, {("rsi", -2): 40}, False),
    "RSI2 dip": ({("rsi2", -1): 9, **PULLBACK}, 99, {("rsi2", -1): 10}, False),
    "ADX trend": (PULLBACK | {("c", -1): 99}, 97.6, at(adx=25), False),
    "Heikin-Ashi": (at(ha_nowick_bull=True), 97.6, at(ha_bull_prev=True), False),
    "VWAP+EMA+RSI": (at(c=102, ema9=101, rsi=51), 96.8, at(rsi=50), False),
    "ORB+VWAP+RVOL": (ORB, 100, at(rvol=1.5), True),
    "RS pullback": (PULLBACK, 97.6, at(rs=0.5), False),
    "Engulfing @EMA": (at(bull_engulf=True), 98.8, at(l=101 + 101 * 0.002), True),
    "Hammer @VWAP": (at(c=102, hammer=True), 98.8, at(c=101), False),
    "3 soldiers": (at(c=102, soldiers=True), 97.8, at(c=101), False),
    "Morning star": (at(morning_star=True), 97.8, at(morning_star=False), False),
    "Marubozu HOD": (at(c=103, marubozu_bull=True), 99, at(c=102), False),
    "PDL sweep": (at(l=97), 96.8, at(l=98), False),
    "OR-low sweep": (at(l=97), 96.8, at(k=3), True),
    "BOS": (at(c=103, body=1.5), 96.8, at(body=1.2), False),
    "Order block": ({("c", -2): 99.5, ("c", -1): 103, ("body", -1): 1.5, **PULLBACK},
                    98.8, at(c=101), False),
    "FVG retest": ({("c", -2): 102, ("l", -1): 102, ("c", -1): 103, **at(o=101, l=102, c=103)},
                   100.8, at(c=102), False),
    "BOS 50% pullback": ({("c", -1): 103, ("h", -1): 105, ("body", -1): 1.5, **at(l=101, c=103)},
                         96.8, at(l=101.0001), False),
    "Double bottom": ({("swl_confirmed", -4): True, ("swl_confirmed", -2): True, ("h", -5): 102, **ORB},
                      96.8, at(c=102), False),
}

# Independent negative controls for inclusive threshold cases.
NEGATIVE = {
    "Afternoon HOD": at(mins=809), "VWAP pullback": at(k=2),
    "EMA20 pullback": at(l=100.001), "ORB+VWAP+RVOL": at(rvol=1.499),
    "Engulfing @EMA": at(l=101.203), "OR-low sweep": at(k=2),
}


class IntradayRuleAudit(unittest.TestCase):
    def test_registry_and_manual_signal_vectors(self):
        self.assertEqual(set(STRATEGIES), set(CASES))
        self.assertEqual(len(CASES), 39)
        for name, (positive, stop, threshold, inclusive) in CASES.items():
            fn = STRATEGIES[name]
            for label, mutations, expected in (
                ("positive", {}, True), ("threshold", threshold, inclusive),
                ("negative", NEGATIVE.get(name, threshold), False),
            ):
                with self.subTest(rule=name, case=label):
                    f = fixture()
                    apply(f, positive)
                    apply(f, mutations)
                    actual, stops = fn(f)
                    self.assertEqual(bool(actual[I]), expected)
                    if label == "positive":
                        self.assertAlmostEqual(stops[I], stop, delta=1e-9)
