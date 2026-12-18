import unittest

import numpy as np
import pandas as pd

from lab import features, strategies


def session(c, date="2026-01-12", minutes=5):
    close = np.asarray(c, dtype=float)
    idx = pd.date_range(f"{date} 09:15", periods=len(close), freq=f"{minutes}min", tz="Asia/Kolkata")
    return pd.DataFrame({"open": close - 0.5, "high": close + 1, "low": close - 1,
                         "close": close, "volume": 100}, index=idx)


class OpeningRulesTest(unittest.TestCase):
    def test_first_eligible_break_then_recross(self):
        bars = pd.concat([session([95], "2026-01-09"), session([101, 103, 103, 105, 105, 106, 109, 109, 101, 110])])
        f = features.build(bars, None)
        for rule, expected in ((strategies.orb15, [4, 10]), (strategies.orb30, [7, 10]),
                               (strategies.gap_and_go, [2])):
            with self.subTest(rule=rule.__name__):
                signal, _ = rule(f)
                np.testing.assert_array_equal(np.flatnonzero(signal), expected)

    def test_range_must_fit_the_bar_timeframe(self):
        for minutes in (15, 30, 60):
            f = features.build(session([100, 102, 104, 106], minutes=minutes), None, minutes)
            for duration, rule in ((15, strategies.orb15), (30, strategies.orb30)):
                with self.subTest(minutes=minutes, duration=duration):
                    signal, stop = rule(f)
                    if duration < minutes:
                        self.assertTrue(np.isnan(f[f"or{duration}h"]).all())
                        self.assertTrue(np.isnan(f[f"or{duration}l"]).all())
                        self.assertFalse(signal.any())
                        self.assertTrue(np.isnan(stop).all())
                    else:
                        np.testing.assert_array_equal(np.flatnonzero(signal), [duration // minutes])

    def test_relative_volume_requires_a_finite_reading_at_threshold(self):
        f = features.build(session([100, 101, 102, 103, 105]), None)
        self.assertTrue(np.isnan(f["rvol"][-1]))
        for rvol, expected in ((np.nan, False), (np.inf, False), (1.49, False), (1.5, True)):
            with self.subTest(rvol=rvol):
                f["rvol"][-1] = rvol
                self.assertEqual(strategies.orb_vwap_rvol(f)[0][-1], expected)


class MirroredRulesTest(unittest.TestCase):
    def test_cpr_width_in_both_orientations(self):
        for level in (100.0, -100.0):
            for width, expected in ((0.3, True), (0.5, False)):
                with self.subTest(level=level, width=width):
                    f = dict(c=level + np.array([-1, 1]), cpr_top=np.full(2, level),
                             cpr_bot=np.full(2, level - width), k=np.arange(2), low3=np.full(2, level - 1),
                             atr=np.ones(2))
                    self.assertEqual(strategies.cpr_break(f)[0][-1], expected)

    def test_percentage_touch_on_either_side_of_zero(self):
        for level in (100.0, -100.0):
            for rule, distance in ((strategies.vwap_pullback, 0.08), (strategies.engulf_ema, 0.2),
                                   (strategies.hammer_vwap, 0.1)):
                with self.subTest(level=level, rule=rule.__name__):
                    low = level + np.array([distance - 0.001, distance + 0.001])
                    f = dict(l=low, low3=low, o=low, c=low + 1, vwap=np.full(2, level),
                             ema20=np.full(2, level - 1), atr=np.ones(2), k=np.array([3, 4]),
                             bull_engulf=np.ones(2, bool), hammer=np.ones(2, bool))
                    np.testing.assert_array_equal(rule(f)[0], [True, False])


class DailyContextTest(unittest.TestCase):
    def test_latest_strictly_prior_local_date(self):
        dates = pd.bdate_range(end="2026-01-09", periods=65, tz="Asia/Kolkata")
        prices = np.arange(len(dates), dtype=float) + 100
        daily = pd.DataFrame({"close": prices, "high": prices + 1, "low": prices - 1}, index=dates)
        next_day = pd.Timestamp("2026-01-13", tz="Asia/Kolkata")
        daily.loc[next_day] = [50, 51, 49]
        # UTC midnight boundaries differ from the exchange's local session dates.
        daily.index = daily.index.tz_convert("UTC")
        bars = pd.concat([session([100], dates[0].date()), session([100], "2026-01-12"),
                          session([100], "2026-01-13"), session([100], "2026-01-14")])
        f = features.build(bars, daily)
        ret = daily.close.pct_change(5).to_numpy() * 100
        np.testing.assert_allclose(f["d_ret5"], [np.nan, ret[-2], ret[-2], ret[-1]])
        np.testing.assert_array_equal(f["dup"], [False, True, True, False])
        np.testing.assert_array_equal(f["nr7"], [False, True, True, True])
        self.assertTrue(np.isnan(f["datr_pct"][0]))
        self.assertEqual(f["datr_pct"][1], f["datr_pct"][2])
        self.assertGreater(f["datr_pct"][3], f["datr_pct"][2])


class StructureRulesTest(unittest.TestCase):
    def test_equal_lows_are_distinct_only_when_confirmed(self):
        bars = session([103, 102, 100, 103, 104, 102, 100, 102, 103, 107])
        bars["high"] = [104, 103, 102, 104, 106, 104, 102, 104, 104, 108]
        bars["low"] = [101, 100, 98, 100, 102, 101, 98, 100, 101, 102]
        f = features.build(bars, None)
        np.testing.assert_array_equal(np.flatnonzero(f["swl_confirmed"]), [4, 8])
        np.testing.assert_array_equal(f["swl"][4:], 98)
        signal, stop = strategies.double_bottom(f)
        np.testing.assert_array_equal(np.flatnonzero(signal), [9])
        self.assertAlmostEqual(stop[9], 98 - 0.1 * f["atr"][9])

    def test_immediate_fvg_retest_can_form_a_new_gap(self):
        f = dict(h=np.array([101, 104, 110, 111, 109]), l=np.array([99, 100, 106, 105, 104.5]),
                 c=np.array([100, 103, 109, 110, 108]), o=np.array([100, 100, 107, 106, 105]),
                 atr=np.ones(5), day=np.zeros(5), n=5)
        signal, stop = strategies.fvg_retest(f)
        np.testing.assert_array_equal(np.flatnonzero(signal), [3, 4])
        np.testing.assert_allclose(stop[signal], [100.9, 103.9])
        f["day"][3:] = 1
        self.assertFalse(strategies.fvg_retest(f)[0].any())
