"""Independent daily reference. Only the assertions invoke production code."""
import math
import random
import statistics as stat
import unittest
from unittest.mock import patch

import pandas as pd

from lab import swing, swing_live


ATR_RTOL = 1e-10
PRICE_ATOL = 1e-8
LIMITS = dict(trail3=120, ema20=120, rr2_20=20, rr3_40=40, time5=5, time10=10, mr5=10)
MEAN_REVERSION = {"RSI(2) dip", "3 down days in uptrend", "Close under lower Bollinger"}


def candles(seed=0, size=600):
    rng = random.Random(seed)
    close = 100
    data = []
    for i in range(size):
        drift, vol = [(0.3, 1.5), (0.02, 0.08), (-0.4, 1), (0.5, 2)][(i // 65) % 4]
        previous = close
        op = close + rng.gauss(0, vol * 0.65)
        close = op + rng.gauss(drift, vol)
        h = max(op, close) + rng.uniform(0.05, vol * 0.9)
        l = min(op, close) - rng.uniform(0.05, vol * 0.9)
        volume = rng.choice([80, 90, 100, 160, 350])
        if i == size - 10:
            op, close = 1.04 * previous, 1.05 * previous
            h, l, volume = close + 1, op - 1, 1000
        data.append((op, h, l, close, volume))
    return frame(data)


def frame(rows):
    return pd.DataFrame(rows, columns=["open", "high", "low", "close", "volume"],
                        index=pd.bdate_range("2021-01-04", periods=len(rows), tz="Asia/Kolkata"))


def market_inputs(stock, phase=0):
    n = len(stock)
    values = [100 + 0.05 * i + 9 * math.sin((i + phase) / 37) for i in range(n)]
    raw = frame([(c, c+1, c-1, c, 100) for c in values])
    rows = {}
    for i, day in enumerate(raw.index.date):
        if i % 79:
            rows[day] = (values[i], stat.mean(values[i-199:i+1]) if i >= 199 else math.nan,
                         100 * (values[i] / values[i-63] - 1) if i >= 63 else math.nan)
    return pd.DataFrame.from_dict(rows, orient="index", columns=["c", "sma200", "roc63"])


class Reference:
    def __init__(self, stock, market):
        self.o, self.h, self.l, self.c, self.v = stock.to_numpy(dtype=float).T.tolist()
        self.n = len(stock)
        self.days = list(stock.index.date)
        self.mkt = market.to_dict("index")
        self.ema10, self.ema20, e12, e26 = [self.smooth(self.c, 2 / (n+1)) for n in (10, 20, 12, 26)]
        self.macd = [a-b for a, b in zip(e12, e26)]
        self.macds = self.smooth(self.macd, 0.2)
        tr = [max(h-l, abs(h-self.c[max(i-1, 0)]), abs(l-self.c[max(i-1, 0)]))
              for i, (h, l) in enumerate(zip(self.h, self.l))]
        self.atr = self.smooth(tr, 1/14)
        diff = [b-a for a, b in zip(self.c, self.c[1:])]
        gains = self.smooth([0] + [max(d, 0) for d in diff], 0.5)
        losses = self.smooth([0] + [max(-d, 0) for d in diff], 0.5)
        self.rsi2 = [100*a/(a+max(b, 1e-12)) for a, b in zip(gains, losses)]
        hu = [0] + [b-a for a, b in zip(self.h, self.h[1:])]
        ld = [0] + [a-b for a, b in zip(self.l, self.l[1:])]
        dp = self.smooth([a if a > max(b, 0) else 0 for a, b in zip(hu, ld)], 1/14)
        dm = self.smooth([b if b > max(a, 0) else 0 for a, b in zip(hu, ld)], 1/14)
        self.adx = self.smooth([100*abs(a-b)/max(a+b, 1e-12) for a, b in zip(dp, dm)], 1/14)
        self.dm = [a > b for a, b in zip(dp, dm)]
        self.st, self.st_line = [], []
        lower, upper, side = -math.inf, math.inf, 1
        for i, a in enumerate(self.smooth(tr, 0.1)):
            middle = (self.h[i] + self.l[i]) / 2
            close = self.c[i]
            next_side = 1 if close > upper else -1 if close < lower else side
            prev = self.c[max(i-1, 0)]
            low, high = middle - 3*a, middle + 3*a
            lower = max(lower, low) if prev > lower else low
            upper = min(upper, high) if prev < upper else high
            side = next_side
            self.st.append(side)
            self.st_line.append(lower if side == 1 else upper)
        self.sma = {n: [sum(self.c[i-n+1:i+1])/n if i >= n-1 else math.nan
                        for i in range(self.n)] for n in (5, 20, 50, 200)}
        self.sd = [stat.stdev(self.c[i-19:i+1]) if i >= 19 else math.nan for i in range(self.n)]
        self.bw = [4*s/m for s, m in zip(self.sd, self.sma[20])]
        self.chg = [math.nan] + [100 * (b/a - 1) for a, b in zip(self.c, self.c[1:])]

    @staticmethod
    def smooth(values, weight):
        out = [values[0]]
        for x in values[1:]:
            out.append((1-weight)*out[-1] + weight*x)
        return out

    def upmarket(self, i):
        m = self.mkt.get(self.days[i], {})
        return m.get("c", math.nan) > m.get("sma200", math.nan)

    def rules(self, i):
        o, h, l, c, v = self.o, self.h, self.l, self.c, self.v
        p, a = c[i], self.atr[i]
        sma20, sma50, sma200 = (self.sma[n][i] for n in (20, 50, 200))
        e10, e20 = self.ema10[i], self.ema20[i]
        trend = p > sma200 and sma200 < sma50 < e20
        up = p > c[i-1]
        over_ma = p > sma200
        rising = o[i] < p
        dip = p > e10 and c[i-1] <= self.ema10[i-1]
        avg_vol = sum(v[i-50:i])/50
        prevhigh = lambda days: max(h[i-days:i])
        prevlow = lambda days: min(l[i-days:i])
        floor = min(l[i-1], l[i])
        ll10 = min(l[i-9:i+1])
        sd = self.sd[i]
        ranges = [h[j]-l[j] for j in range(i-7, i)]
        rs = 100 * (p/c[i-63]-1) - self.mkt.get(self.days[i], {}).get("roc63", math.nan)
        down_volume = max([0] + [v[j] for j in range(i-10, i) if c[j] < c[j-1]])
        return {
            "20-day breakout": (trend and p > prevhigh(20), p-2*a),
            "55-day breakout (Turtle)": (trend and p > prevhigh(55), p-2.5*a),
            "52-week high + volume": (p > prevhigh(252) and v[i] > 1.5*avg_vol, p-2.5*a),
            "Pullback to 20 EMA": (trend and rising and l[i] <= e20 < p, floor-0.5*a),
            "Pullback to 50 SMA": (rising and over_ma and sma50 > sma200 and p > sma50 and l[i] <= 1.01*sma50, l[i]-0.5*a),
            "RSI(2) dip": (over_ma and self.rsi2[i] < 10, p-2.5*a),
            "3 down days in uptrend": (trend and c[i-3] > c[i-2] > c[i-1] > p, p-2.5*a),
            "Close under lower Bollinger": (over_ma and p < sma20-2*sd, p-2.5*a),
            "Volatility squeeze break": (over_ma and p > sma20+2*sd and self.bw[i-1] <= 1.1*min(self.bw[i-120:i]), sma20-0.5*a),
            "NR7 breakout": (trend and ranges[-1] == min(ranges) and p > h[i-1], l[i-1]-0.3*a),
            "Inside-day breakout": (trend and h[i-1] < h[i-2] and l[i-1] > l[i-2] and p > h[i-2], l[i-1]-0.3*a),
            "Bull flag": (p > max(sma50, prevhigh(5)) and c[i-5]/c[i-15]-1 > 0.12 and prevhigh(5)-prevlow(5) < 2*a, prevlow(5)-0.3*a),
            "EMA20/SMA50 cross": (over_ma and e20 > sma50 and self.ema20[i-1] <= self.sma[50][i-1], p-2.5*a),
            "Golden cross": (sma50 > sma200 and self.sma[50][i-1] <= self.sma[200][i-1], p-3*a),
            "MACD cross > 0": (trend and self.macd[i] > max(self.macds[i], 0) and self.macd[i-1] <= self.macds[i-1], p-2.5*a),
            "Supertrend flip": (over_ma and self.st[i-1] == -1 and self.st[i] == 1, self.st_line[i]),
            "ADX trend dip-buy": (dip and trend and self.adx[i] > 25 and self.dm[i], ll10-0.3*a),
            "Bullish engulfing @EMA": (trend and rising and o[i] <= c[i-1] < o[i-1] <= p and l[i] <= 1.01*e20, floor-0.3*a),
            "Hammer @MA": (trend and l[i] <= max(1.01*sma50, e20) and min(o[i], p)-l[i] >= 2*abs(p-o[i]) and h[i]-max(o[i], p) <= 0.3*(h[i]-l[i]), l[i]-0.3*a),
            "Pocket pivot": (trend and up and v[i] > down_volume and p > e10 and l[i] <= 1.05*sma50, p-2*a),
            "Earnings-style gap & go": (o[i]/c[i-1]-1 > 0.03 and rising and p > sma50 and v[i] > 2.5*avg_vol, l[i]-0.3*a),
            "VCP tightening break": (trend and p >= 0.92*prevhigh(252) and p > prevhigh(10) and prevhigh(10)-prevlow(10) < 3.6*a and v[i] > 1.3*avg_vol, prevlow(10)-0.3*a),
            "RS leader dip-buy": (dip and trend and rs > 15, ll10-0.3*a),
        }

    def candidates(self, name, signals, filtered=False):
        return [(i, stop) for i, (on, stop) in enumerate(signals, 252)
                if i >= 260 and on and all(abs(d) <= 35 for d in self.chg[i-5:i+1])
                and (not filtered or self.upmarket(i))]

    def fill(self, entry, stop, mode, *, adverse=False):
        op = self.o[entry]
        risk = op - stop
        multiple = {"rr2_20": 2, "rr3_40": 3}.get(mode)
        target = op + multiple*risk if multiple else math.inf
        peak = op
        last = min(self.n, entry + LIMITS[mode])
        for j in range(entry, last):
            if j != entry and self.o[j] <= stop:
                return j, self.o[j], "gap_stop"
            if self.o[j] >= target:
                return j, target if adverse else self.o[j], "target"
            if self.l[j] <= stop:
                return j, stop, "stop"
            if self.h[j] >= target:
                return j, target, "target"
            if mode == "ema20" and j != entry and self.c[j] < self.ema20[j]:
                return j, self.c[j], mode
            if mode == "mr5" and self.c[j] > self.sma[5][j]:
                return j, self.c[j], mode
            if mode == "trail3":
                peak = max(peak, self.c[j])
                stop = max(stop, peak - 3*self.atr[j], op if peak >= op+risk else -math.inf)
        return last-1, self.c[last-1], "time" if last-entry == LIMITS[mode] else "open"

    def replay(self, candidates, mode):
        busy = -1
        for signal, stop in candidates:
            entry = signal + 1
            if entry <= busy:
                continue
            pending = entry == self.n
            price = self.c[signal] if pending else self.o[entry]
            risk = price - stop
            if not (price > 0 and 0 < risk <= price/4):
                continue
            if pending:
                yield signal, stop, price, risk, signal, price, "signal"
                return
            busy, px, reason = self.fill(entry, stop, mode)
            yield signal, stop, price, risk, busy, px, reason
            if reason == "open":
                return


class SwingAudit(unittest.TestCase):
    def same_price(self, actual, expected, context=None):
        self.assertTrue(math.isclose(actual, expected, rel_tol=ATR_RTOL, abs_tol=PRICE_ATOL),
                        (context, expected, actual))

    def test_all_rules_and_supported_exits(self):
        positives = set()
        negatives = set()
        exercised = set()
        for seed in range(10):
            stock = candles(seed)
            market = market_inputs(stock, seed * 13)
            expected = Reference(stock, market)
            actual = swing.features(stock, market)
            signals = [expected.rules(i) for i in range(252, len(stock))]
            self.assertEqual(set(signals[0]), set(swing.STRATS))
            self.assertEqual(set(swing.EXITS), set(LIMITS))
            for name in signals[0]:
                expected_points = [s[name] for s in signals]
                raw_signal, raw_stop = swing.STRATS[name][0](actual)
                for i, (on, stop) in enumerate(expected_points, 252):
                    context = (seed, expected.days[i], name)
                    self.assertEqual(on, bool(raw_signal[i]), context)
                    self.same_price(raw_stop[i], stop, context)
                    (positives if on else negatives).add(name)
                for filtered in (False, True) if name == "VCP tightening break" else (False,):
                    candidates = expected.candidates(name, expected_points, filtered)
                    actual_candidates = swing.entry_candidates(actual, name, market_only=filtered)
                    self.assertEqual([i for i, _ in candidates], [i for i, _ in actual_candidates])
                    for (i, stop), (_, actual_stop) in zip(candidates, actual_candidates):
                        self.same_price(actual_stop, stop, (seed, expected.days[i], name))
                    for mode in LIMITS:
                        if mode == "mr5" and name not in MEAN_REVERSION:
                            continue
                        left = list(expected.replay(candidates, mode))
                        right = list(swing_live._replay(actual, name, mode, filtered))
                        self.assertEqual(len(right), len(left), (seed, name, mode, filtered))
                        if left:
                            exercised.add((name, mode, filtered))
                        for a, e in zip(right, left):
                            self.assertEqual((a[0], a[4], a[6]), (e[0], e[4], e[6]))
                            for column in (1, 2, 3, 5):
                                self.same_price(a[column], e[column], (seed, name, mode, e[0]))
        self.assertEqual(positives, set(swing.STRATS))
        self.assertEqual(negatives, set(swing.STRATS))
        combinations = {(name, mode, False) for name in positives for mode in LIMITS
                        if mode != "mr5" or name in MEAN_REVERSION}
        self.assertEqual(exercised, combinations | {("VCP tightening break", m, True) for m in LIMITS if m != "mr5"})

    def test_manually_calculated_barriers_and_exit_timing(self):
        flat = (100, 101, 99, 100, 100)
        scenarios = [
            ("rr2_20", [(100, 120, 90, 101, 100)], (0, 90, "stop")),
            ("rr3_40", [(100, 130, 91, 101, 100)], (0, 130, "target")),
            ("rr2_20", [flat, (120, 122, 88, 100, 100)], (1, 120, "target")),
            ("rr3_40", [flat, (134, 135, 132, 134, 100)], (1, 134, "target")),
            ("rr3_40", [flat, (87, 135, 86, 100, 100)], (1, 87, "gap_stop")),
            ("rr2_20", [flat, (90, 100, 89, 91, 100)], (1, 90, "gap_stop")),
            ("trail3", [(100, 111, 99, 110, 100), (100, 102, 99, 101, 100)], (1, 100, "gap_stop")),
            ("trail3", [(100, 120, 98, 100, 100), flat], (1, 100, "open")),
            ("ema20", [(100, 101, 98, 99, 100), (100, 101, 98, 99, 100)], (1, 99, "ema20")),
            ("mr5", [(100, 102, 99, 101, 100)], (0, 101, "mr5")),
            ("mr5", [flat], (0, 100, "open")),
        ]
        for mode, maxd in LIMITS.items():
            scenarios += [(mode, [flat] * maxd, (maxd-1, 100, "time")),
                          (mode, [flat] * (maxd-1), (maxd-2, 100, "open"))]
        for mode, tail, (offset, price, reason) in scenarios:
            stock = frame([flat] * 260 + tail)
            market = market_inputs(stock)
            expected = (260+offset, price, reason)
            with self.subTest(mode=mode, expected=expected):
                oracle = Reference(stock, market)
                self.assertEqual(oracle.fill(260, 90, mode), expected)
                self.assertEqual(swing.follow(swing.features(stock, market), 260, 90, mode, details=True),
                                 expected)
                if reason == "target" and price > 130:
                    self.assertEqual(oracle.fill(260, 90, mode, adverse=True), (261, 130, "target"))

    def test_raw_vcp_candidate_warmup_and_pending(self):
        flat = (100, 101, 99, 100, 100)
        history = [flat] * 245 + [(105, 106, 104, 105, 100)] * 14
        trigger = (105, 108, 104, 107, 131)
        stock = frame(history + [trigger, (107, 110, 106, 109, 131), (111, 113, 110, 112, 500)])
        market = market_inputs(stock)
        vcp = "VCP tightening break"
        actual = swing.features(stock, market)
        self.assertTrue(actual["uptrend"][259])
        self.assertTrue(swing.STRATS[vcp][0](actual)[0][259])
        market.loc[stock.index[260].date(), ["c", "sma200"]] = [100, 100]
        market.loc[stock.index[261].date(), ["c", "sma200"]] = [101, 100]
        actual = swing.features(stock, market)
        self.assertEqual([i for i, _ in swing.entry_candidates(actual, vcp)], [260, 261])
        self.assertEqual([i for i, _ in swing.entry_candidates(actual, vcp, market_only=True)], [261])
        raw, = swing_live._replay(actual, vcp, "rr3_40", False)
        candidate, = swing_live._replay(actual, vcp, "rr3_40", True)
        self.assertEqual((raw[0], raw[2], raw[-1]), (260, 111, "open"))
        self.assertEqual((candidate[0], candidate[2], candidate[-1]), (261, 112, "signal"))
        self.assertEqual([swing.entry_risk(e, s) for e, s in [(100, 100), (100, 75), (100, 74.999), (100, 101)]],
                         [None, 25, None, None])

    def test_batch_replay_matches_reference(self):
        stock = candles(3)
        market = market_inputs(stock)
        ref = Reference(stock, market)
        raw = [ref.rules(i) for i in range(252, len(stock))]
        expected = []
        for name in raw[0]:
            candidates = ref.candidates(name, [s[name] for s in raw])
            for mode in LIMITS:
                if mode != "mr5" or name in MEAN_REVERSION:
                    expected.extend((name, mode, ref.days[i+1], ref.days[j], j-i, reason, False)
                                    for i, _, _, _, j, _, reason in ref.replay(candidates, mode)
                                    if reason != "signal")
            if name == "VCP tightening break":
                for i, stop in candidates:
                    if i + 1 == ref.n or not ref.upmarket(i):
                        continue
                    price = ref.o[i+1]
                    if 0 < price-stop <= price/4:
                        j, _, reason = ref.fill(i+1, stop, "rr3_40")
                        expected.append((name, "rr3_40", ref.days[i+1], ref.days[j], j-i, reason, True))
        with patch.object(swing.B, "load", return_value=stock):
            actual = swing.run_symbol("AUDIT-SWING", market)
        self.assertCountEqual(expected, [(r[1], r[2], r[3], r[4], r[5], r[14], r[15]) for r in actual])

    def test_same_close_exit_is_sensitive_to_next_open(self):
        flat = (100, 101, 99, 100, 100)
        for mode, tail, expected in [
            ("ema20", [(100, 101, 98, 99, 100)] * 2 + [(93, 94, 92, 93, 100)], (261, 99, "ema20")),
            ("mr5", [(100, 102, 99, 101, 100), (93, 94, 92, 93, 100)], (260, 101, "mr5")),
            ("time5", [flat]*5 + [(93, 94, 92, 93, 100)], (264, 100, "time")),
        ]:
            stock = frame([flat] * 260 + tail)
            market = market_inputs(stock)
            ref = Reference(stock, market)
            self.assertEqual(ref.fill(260, 90, mode), expected)
            actual = swing.follow(swing.features(stock, market), 260, 90, mode, details=True)
            self.assertEqual(actual, expected)
            self.assertEqual(ref.o[expected[0]+1], 93)
            self.assertGreater(actual[1], ref.o[expected[0]+1])

    def test_exact_three_percent_open_gap_is_not_above_threshold(self):
        for opening, expected in [(102.99, False), (103, False), (103.01, True)]:
            stock = frame([(100, 101, 99, 100, 100)]*260 + [(opening, 105, 102, 104, 251)])
            f = swing.features(stock, market_inputs(stock))
            self.assertEqual(bool(swing.STRATS["Earnings-style gap & go"][0](f)[0][-1]), expected,
                             f["gap"][-1])

    def test_exact_thirty_five_percent_close_change_is_not_above_filter(self):
        for close, expected in [(134.99, [260]), (135, [260]), (135.01, [])]:
            stock = frame([(100, 101, 99, 100, 100)]*260 + [(133, 136, 132, close, 151)])
            f = swing.features(stock, market_inputs(stock))
            self.assertTrue(swing.STRATS["20-day breakout"][0](f)[0][-1])
            self.assertEqual([i for i, _ in swing.entry_candidates(f, "20-day breakout")], expected,
                             f["chg"][-1])

    def test_flag_and_relative_strength_at_strict_threshold(self):
        for pole_end, expected in [(111.99, False), (112, False), (112.01, True)]:
            stock = frame([(100, 101, 99, 100, 100)]*255
                          + [(pole_end, 112.3, 111.8, pole_end, 100)]*5
                          + [(112, 115, 111.9, 113, 100)])
            f = swing.features(stock, market_inputs(stock))
            self.assertEqual(bool(swing.STRATS["Bull flag"][0](f)[0][-1]), expected)

        stock = candles(0)
        market = market_inputs(stock)
        ref = Reference(stock, market)
        i = next(i for i in range(260, ref.n)
                 if ref.rules(i)["RS leader dip-buy"][0])
        own_roc = 100 * (ref.c[i] / ref.c[i-63] - 1)
        for relative_strength, expected in [(14.99, False), (15, False), (15.01, True)]:
            market.loc[ref.days[i], "roc63"] = own_roc - relative_strength
            f = swing.features(stock, market)
            self.assertEqual(bool(swing.STRATS["RS leader dip-buy"][0](f)[0][i]), expected)

    def test_volume_at_exact_threshold_and_price_at_previous_high(self):
        flat = (100, 101, 99, 100, 100)
        history = [flat] * 245 + [(105, 106, 104, 105, 100)] * 15
        keys = ("20-day breakout", "55-day breakout (Turtle)", "52-week high + volume", "VCP tightening break")
        for close, volume, expected in [
            (106, 160, (False, False, False, False)),
            (107, 130, (True, True, False, False)),
            (107, 131, (True, True, False, True)),
            (107, 150, (True, True, False, True)),
            (107, 151, (True, True, True, True)),
        ]:
            stock = frame(history + [(105, 108, 104, close, volume)])
            f = swing.features(stock, market_inputs(stock))
            self.assertEqual(tuple(bool(swing.STRATS[key][0](f)[0][-1]) for key in keys), expected)


if __name__ == "__main__":
    unittest.main()
