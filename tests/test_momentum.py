import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

from lab import momentum as m


def market():
    dates = pd.bdate_range(end="2025-01-01", periods=253).append(
        pd.bdate_range("2025-01-02", "2025-03-07"))
    n = len(dates)
    nifty = pd.Series(np.arange(n) + 1000., index=dates)
    closes = pd.DataFrame({f"S{i}": 100. + np.arange(n) * .2 for i in range(11)}, index=dates)
    return nifty, closes.copy(), closes


class MomentumTests(unittest.TestCase):
    def test_rank_uses_only_known_prices_and_gates_on_market(self):
        n, o, c = market()
        ranks = m.picks(n, c, 252)
        self.assertEqual(ranks, sorted(c.columns)[:10])
        c.iloc[253:] = 1
        n.iloc[253:] = 1
        self.assertEqual(m.picks(n, c, 252), ranks)
        c.iloc[126, 0] = np.nan
        self.assertNotIn("S0", m.picks(n, c, 252))
        n.iloc[252] = 800
        self.assertEqual(m.picks(n, c, 252), [])

    def test_staged_opens_costs_and_carry(self):
        n, o, c = market()
        b = m.account()
        m.step(b, n, o, c, 252)
        self.assertEqual(b["pending"]["stage"], "sell")
        m.step(b, n, o, c, 253)
        self.assertEqual(b["fills"], [])
        o.iloc[254] = 100.
        c.iloc[254] = 100.
        m.step(b, n, o, c, 254)
        self.assertEqual(sum(b["holdings"].values()), 980)
        # 99 shares plus charges cost slightly more than ₹10,000.
        self.assertEqual(b["cash"], 976.20)
        self.assertEqual(b["equity"], b["cash"] + 98000)
        b["pending"] = dict(stage="sell", budget=10000, symbols=[], signal=b["as_of"])
        o.iloc[255] = 110.
        o.iloc[255, 0] = c.iloc[255, 0] = np.nan
        m.step(b, n, o, c, 255)
        self.assertEqual(b["stale"], ["S0"])
        self.assertEqual(b["holdings"], {"S0": 98})
        self.assertEqual(b["delayed"], 1)
        o.iloc[256, 0] = 90.
        m.step(b, n, o, c, 256)
        self.assertIsNone(b["pending"])
        self.assertEqual(b["equity"], round(100000 - 10 * 102.38 + 8 * 980, 2))

    def test_monthly_goal_uses_each_start_and_excludes_partial(self):
        n, o, c = market()
        def returns(book, nifty, opens, closes, i, **kw):
            book["equity"] = {1:125000, 2:145000, 3:190000}[nifty.index[i].month]
        with patch.object(m, "step", side_effect=returns):
            r = m.replay(n, o, c)
        self.assertEqual([x["pnl"] for x in r["months"]], [25000, 20000, 45000])
        self.assertEqual((r["hits"], r["pct_hits"]), (2, 1))
        json.dumps(r, allow_nan=False)

    def test_paper_restart_idempotence_stale_feed_and_missed_month(self):
        n, o, c = market()
        def through(i):
            return (n.iloc[:i+1], o.iloc[:i+1], c.iloc[:i+1], [])
        with tempfile.TemporaryDirectory() as tmp, patch.object(m, "ACCOUNT", Path(tmp)/"paper.json"), \
                patch.object(m, "panels") as data, patch.object(m.DC, "market_info") as info, \
                patch.object(m.B.M, "now_ist") as now:
            self.assertIsNone(m.update())
            info.return_value = {"expected_daily": "2025-01-01"}
            data.return_value = through(252)
            self.assertIsNone(m.update(start=True)["pending"])
            info.return_value = {"expected_daily": "2025-02-03"}
            with self.assertRaises(ValueError):
                m.update()
            self.assertEqual(m.saved()["as_of"], "2025-01-01")
            now.return_value = pd.Timestamp("2025-02-03 16:00")
            data.return_value = through(n.index.get_loc("2025-02-03"))
            self.assertEqual(m.update()["pending"]["signal"], "2025-02-03")
            data.return_value = through(len(n)-1)
            info.return_value = {"expected_daily": "2025-03-07"}
            b = m.update()
            self.assertEqual(len(b["fills"]), 10)
            self.assertEqual(b["decision"]["date"], "2025-02-03")
            self.assertEqual(m.update(start=True), b)
