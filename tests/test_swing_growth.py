import json
import unittest

import numpy as np
import pandas as pd

from lab import swing_breadth as model, swing_challenge as study, swing_growth as growth


class GrowthRevisionTests(unittest.TestCase):
    def test_experiment_uses_more_frequent_signals_and_the_same_next_open_fills(self):
        n = 270
        days = pd.bdate_range("2024-01-01", periods=n)
        f = dict(n=n, date=days.date, o=np.full(n, 100.), h=np.full(n, 102.),
                 l=np.full(n, 99.), c=np.full(n, 100.), atr=np.full(n, 2.),
                 chg=np.zeros(n), mkt_up=np.ones(n, bool), rsi2=np.full(n, 15.),
                 rs63=np.full(n, 5.), sma50=np.full(n, 90.), sma200=np.full(n, 80.),
                 member=np.ones(n, bool))
        f["rs63"][[260, 269]] = 15
        f["h"][261] = 121
        readings = np.full(n, .5)
        calendar = dict(zip(days.date, days.date[1:]))
        self.assertEqual(list(model.replay(f, readings, calendar, model.EXIT)), [])
        replay = list(model.replay(f, readings, calendar, model.GROWTH_EXIT, pending=True))
        self.assertEqual(len(replay), 2)
        self.assertEqual(replay[0][0], 260)
        self.assertEqual(replay[0][4:7], (261, 120.5, "target"))
        self.assertEqual(replay[-1][6], "signal")
        group = growth.trials({"TEST": f}, pd.Series(readings, index=days), growth.EXPERIMENTAL,
                              str(days[260].date()), str(days[-1].date()))
        self.assertEqual(len(group), 1)
        self.assertEqual((group.iloc[0].entry_day, group.iloc[0].last_day), (days[261].date(), days[261].date()))
        self.assertEqual(group.iloc[0].fill, replay[0][5])
        self.assertFalse(group.entry_day.eq(days[-1].date()).any())

    def test_sizing_limits_planned_risk_but_an_opening_gap_can_lose_more(self):
        marks = pd.DataFrame({"A": [100., 70.], "B": [100., 100.]}, index=[1, 2])
        orders = pd.DataFrame([
            dict(symbol=s, entry_day=1, last_day=2, rs=rank, reason="gap_stop",
                 entry=100., stop=80., fill=70., net=-30.34, stress=-30.54)
            for s, rank in [("A", 2), ("B", 1)]
        ])
        _, closed, ledger = study.allocate(orders, marks, slots=3, initial=10000, risk=.02)
        for t in closed.itertuples():
            self.assertLessEqual(t.quantity * (t.entry - t.stop), 200)
            self.assertLessEqual(t.debit, 10000 / 3)
            self.assertLess(t.pnl, -200)
        self.assertGreaterEqual(ledger.cash.min(), 0)
        self.assertAlmostEqual(ledger.equity.iloc[-1], 10000 + closed.pnl.sum())
        self.assertEqual(growth.RISK, model.GROWTH_RISK)
        self.assertEqual(growth.EXPERIMENTAL.slots, model.GROWTH_SLOTS)
        self.assertEqual(growth.EXPERIMENTAL.target, model.GROWTH_TARGET)
        self.assertEqual(growth.EXPERIMENTAL.breadth, model.GROWTH_BREADTH)
        self.assertEqual(growth.EXPERIMENTAL.strength, model.GROWTH_STRENGTH)

    def test_published_revision_keeps_losses_and_separates_training_from_later_dates(self):
        r = json.loads(growth.WEB.read_text())
        self.assertEqual(r["exit"], model.GROWTH_EXIT)
        self.assertEqual((r["goal_pct"], r["limit"]), (10, 30))
        experiment = r["experiment"]
        self.assertEqual(len(experiment["trials"]), 16)
        self.assertEqual(experiment["archive"]["candidate_count"], 32)
        self.assertLess(experiment["training_dates"][-1], experiment["later_dates"][0])
        self.assertEqual(experiment["config"], experiment["training"]["config"])
        own, = r["rows"]
        fills = own["simulations"]
        self.assertTrue(any(t["pnl"] < 0 for t in fills))
        for t in fills:
            self.assertEqual(t["goal_met"], t["pnl"] / t["debit"] >= .1)
            self.assertLessEqual(t["sessions"], 30)
        self.assertEqual(sum(t["goal_met"] for t in fills), own["periods"]["all"]["wins"])
        self.assertEqual(len(fills), own["periods"]["all"]["trades"])
