import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

from lab import swing as S
from lab import swing_live as live


class StockRankingTest(unittest.TestCase):
    def test_vcp_is_first_when_its_closed_trades_score_highest(self):
        n = 280
        idx = pd.bdate_range("2024-01-01", periods=n, tz="Asia/Kolkata")
        price = np.full(n, 100.)
        signals = np.array([260, 263, 266, 269, 272, 275])
        f = {"n": n, "o": price, "c": price, "h": price.copy(), "l": price.copy(),
             "atr": np.ones(n), "chg": np.zeros(n), "rs63": price, "mkt_up": np.arange(n) >= 269}
        # The first three entries hit the stop. The last three hit the 3R target.
        f["h"][signals + 1] = 116.
        f["l"][signals[:3] + 1] = 94.
        stop = price - 5

        def rule(*entries):
            active = np.isin(np.arange(n), signals[list(entries)])
            return (lambda _: (active, stop), "trend")

        vcp = "VCP tightening break"
        rules = {
            "Three losses": rule(0, 1, 2),
            "Three wins, three losses": rule(0, 1, 2, 3, 4, 5),
            "Two wins only": rule(4, 5),
            "One win, two losses": rule(0, 1, 3),
            "Three wins, one loss": rule(0, 3, 4, 5),
            vcp: rule(0, 1, 2, 3, 4, 5),
            "Three wins, two losses": rule(0, 1, 3, 4, 5),
        }
        with patch.object(S, "STRATS", rules), patch.object(S, "features", return_value=f), \
             patch.object(live, "_load", return_value=pd.DataFrame(index=idx)), patch.object(live, "setup_state", return_value=None):
            chart = live.trades_for("TEST", "candidate", "rr3_40", nifty=pd.DataFrame())

        ranked = chart["top_strategies"]
        self.assertEqual([row["strategy"] for row in ranked], [
            vcp, "Three wins, one loss", "Three wins, two losses", "Three wins, three losses", "One win, two losses",
        ])
        self.assertEqual([row["trades"] for row in ranked], [3, 4, 5, 6, 3])
        self.assertEqual(ranked[0]["avgR"], round(3 - S.COST * 20, 3))
        self.assertEqual(chart["summary"]["avgR"], ranked[0]["avgR"])

    def test_rank_and_selected_chart_share_fills_and_candidate_filter(self):
        n = 283
        idx = pd.bdate_range("2024-01-01", periods=n, tz="Asia/Kolkata")
        price = np.full(n, 100.)
        signal = np.arange(n) >= 260
        market = np.arange(n) >= 264
        f = {"n": n, "o": price, "c": price, "h": price.copy(), "l": price.copy(),
             "atr": np.ones(n), "chg": np.zeros(n), "rs63": price, "mkt_up": market}
        # Persistent entries would overlap until the target hits every fourth bar.
        f["h"][[264, 268, 272, 276, 280]] = 116.
        stop = price - 5
        vcp = live.CAND["strat"]
        rules = {name: (lambda _: (signal, stop), "trend") for name in ("A", "B", "C", "D", vcp)}
        rules["Too few"] = (lambda _: (np.arange(n) >= 272, stop), "trend")
        rules["Pending only"] = (lambda _: (np.arange(n) == n - 1, stop), "trend")
        with patch.object(S, "STRATS", rules), patch.object(S, "features", return_value=f), \
             patch.object(live, "_load", return_value=pd.DataFrame(index=idx)), patch.object(live, "setup_state", return_value=None):
            def chart(name):
                return live.trades_for("TEST", name, "rr3_40", nifty=pd.DataFrame())

            ranked = chart("C")["top_strategies"]
            self.assertEqual([row["strategy"] for row in ranked], ["A", "B", "C", "D", vcp])
            self.assertEqual([row["trades"] for row in ranked], [5, 5, 5, 5, 4])
            for row in ranked:
                result = chart("candidate" if row["strategy"] == vcp else row["strategy"])
                self.assertEqual(result["top_strategies"], ranked)
                self.assertEqual(result["exit"], row["exit_mode"])
                self.assertEqual(result["trades"][-1]["status"], "OPEN")
                self.assertEqual(result["summary"]["n"], row["trades"])
                self.assertEqual(result["summary"]["avgR"], row["avgR"])
                self.assertEqual(row["avgR"], round(3 - S.COST * 20, 3))
                for prev, following in zip(result["trades"], result["trades"][1:]):
                    self.assertLess(prev["t_out"], following["t_in"])
            self.assertEqual(chart("Pending only")["summary"]["n"], 0)

    def test_cached_scores_follow_both_file_versions_and_evict_old_keys(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(live.B, "ROOT", Path(tmp)), \
             patch.object(live, "_refresh"), patch.object(live, "_daily_bars", return_value=range(260)), \
             patch.object(S, "nifty_table"), patch.object(S, "features"), patch.object(live, "_rank") as rank:
            stock, nifty = (live.B.path(name, "1d") for name in ("TEST", "NIFTY"))
            stock.parent.mkdir()
            for path in (stock, nifty):
                path.touch()
            limit = live._disk_ranking.cache_info().maxsize
            self.addCleanup(live._disk_ranking.cache_clear)
            for path in (None, stock, nifty):
                if path:
                    stamp = path.stat().st_mtime_ns + 1_000_000_000
                    os.utime(path, ns=(stamp, stamp))
                rank.return_value = [rank.call_count]
                expected = rank.return_value
                self.assertEqual(live.top_strategies("TEST"), expected)
                self.assertEqual(live.top_strategies("TEST"), expected)
            self.assertEqual(rank.call_count, 3)
            for i in range(limit):
                live.top_strategies(f"T{i}")
            self.assertEqual(live._disk_ranking.cache_info().currsize, limit)
            live.top_strategies("TEST")
            self.assertEqual(rank.call_count, limit + 4)


if __name__ == "__main__":
    unittest.main()
