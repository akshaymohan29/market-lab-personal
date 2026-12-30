import datetime
import io
import json
import os
import unittest
from collections import Counter
from urllib.parse import urlencode
from unittest.mock import patch

import numpy as np

from app import Handler, U
from lab import bars, swing, swing_breadth, swing_challenge, swing_live


VCP = "VCP tightening break"
EXIT = "rr3_40"


def expected_top_five(features, breadth, calendar):
    """Score historical setups independently of the chart's replay and ranking."""
    scores, active = [], {}
    for strategy in swing.STRATS:
        closed_r = []
        next_entry = 0
        for signal, stop in swing.entry_candidates(features, strategy, market_only=strategy == VCP):
            entry_day = signal + 1
            if entry_day >= features["n"]:
                break
            if entry_day < next_entry:
                continue
            entry = features["o"][entry_day]
            risk = swing.entry_risk(entry, stop)
            if risk is None:
                continue
            exit_day, price, reason = swing.follow(features, entry_day, stop, EXIT, details=True)
            if reason == "open":
                active[strategy] = (features["date"][entry_day].isoformat(), len(closed_r))
                break
            next_entry = exit_day + 1
            net_return = (price - entry) / entry - swing.COST
            closed_r.append(float(net_return * entry / risk))
        if len(closed_r) >= 3:
            scores.append((strategy, float(np.mean(closed_r)), len(closed_r),
                           sum(r > 0 for r in closed_r), float(np.sum(closed_r))))
    # Cross-check the market-wide chart against the offline replay before allocation.
    dates = features["date"]
    consecutive = np.array([calendar.get(a) == b for a, b in zip(dates, dates[1:])] + [False])
    mask = (breadth.reindex(dates).to_numpy() < 0.10) & swing_breadth.dip(features) & consecutive
    closed_r, hits = [], 0
    for _, ie, _, entry, stop, _, price, reason in swing_challenge.replay(features, mask):
        if reason == "open":
            active[swing_breadth.NAME] = (dates[ie].isoformat(), len(closed_r))
            break
        net_return = (price - entry) / entry - swing.COST
        hits += int(net_return >= .10)
        closed_r.append(float(net_return * entry / (entry - stop)))
    if len(closed_r) >= 3:
        scores.append((swing_breadth.NAME, float(np.mean(closed_r)), len(closed_r),
                       hits, float(np.sum(closed_r))))
    ordered = sorted(scores, key=lambda row: (-row[1], -row[2], row[0]))
    return ordered[:5], active, [row[0] for row in ordered if row[0] in active][:2]


@unittest.skipUnless(os.environ.get("MARKETLAB_TEST_STOCK_HISTORY") == "1",
                     "Set MARKETLAB_TEST_STOCK_HISTORY=1 to audit cached stock history")
class CachedStockRankingTest(unittest.TestCase):
    def chart(self, symbol, strategy="", exit_mode="", timeframe="1d"):
        query = urlencode({"sym": symbol, "tf": timeframe, "strat": strategy, "exit": exit_mode})
        handler = Handler.__new__(Handler)
        handler.rfile = io.BytesIO(f"GET /api/lab/trades?{query} HTTP/1.1\r\nHost: localhost\r\n\r\n".encode())
        handler.wfile = io.BytesIO()
        handler.handle_one_request()
        header, _, body = handler.wfile.getvalue().partition(b"\r\n\r\n")
        self.assertIn(b"200 OK", header, body[:500].decode(errors="replace"))
        return json.loads(body)

    def test_chart_top_five_matches_backtest_for_every_stock(self):
        cached = {path.stem for path in (bars.ROOT / "1d").glob("*.pkl")} - bars.INDICES.keys()
        self.assertTrue(cached, "The stock ranking audit requires cached daily stock candles")
        self.assertIsNotNone(bars.load("NIFTY", "1d"), "The audit requires cached Nifty daily candles")
        nifty = swing.nifty_table()
        breadth = swing_live._breadth_history(swing_live._breadth_stamp())
        calendar = dict(zip(nifty.index, nifty.index[1:]))
        self.assertTrue(nifty["sma200"].notna().any(), "The audit requires Nifty's 200-day average")
        catalogue = set(json.loads(U.CLS.read_text())) if U.CLS.exists() else set()
        symbols = sorted((cached | catalogue) - bars.INDICES.keys())
        counts = Counter()
        swing_live._disk_ranking.cache_clear()
        self.addCleanup(swing_live._disk_ranking.cache_clear)

        with patch.object(swing_live, "_refresh"), patch.object(swing, "nifty_table", return_value=nifty):
            for symbol in symbols:
                with self.subTest(stock=symbol):
                    result = self.chart(symbol)
                    daily = bars.load(symbol, "1d")
                    if daily is not None:
                        positive_volume = daily[daily.volume > 0]
                        daily = positive_volume[~positive_volume.index.duplicated(keep="last")]
                    if daily is None or len(daily) < 260:
                        self.assertEqual(result["trades"], [])
                        self.assertFalse(result.get("top_strategies"))
                        self.assertIn("Not enough daily history", result["note"])
                        counts["short history"] += 1
                        continue

                    scores, active, picks = expected_top_five(swing.features(daily, nifty), breadth, calendar)
                    opened_rows = result["open_strategies"]
                    self.assertEqual(len(opened_rows), len(active))
                    self.assertEqual({r["strategy"]: (r["entry_date"], r["trades"]) for r in opened_rows}, active)
                    self.assertEqual([(r["pick"], r["strategy"]) for r in opened_rows if r["pick"]],
                                     list(enumerate(picks, 1)))
                    counts["all_open"] += len(active)
                    counts["picks"] += len(picks)
                    ranked = result["top_strategies"]
                    self.assertEqual([row["strategy"] for row in ranked], [row[0] for row in scores])
                    counts[len(ranked)] += 1
                    counts["VCP first"] += bool(scores and scores[0][0] == VCP)

                    for rank, (row, score) in enumerate(zip(ranked, scores), start=1):
                        name, average, trades, wins, total = score
                        with self.subTest(rank=rank, strategy=name):
                            dip = name == swing_breadth.NAME
                            mode = swing_breadth.EXIT if dip else EXIT
                            self.assertEqual(row["exit_mode"], mode)
                            self.assertEqual(row["trades"], trades)
                            self.assertEqual(row["avgR"], round(average, 3))
                            self.assertEqual(row["win"], round(100 * wins / trades, 1))
                            self.assertEqual(row["totalR"], round(total, 1))
                            chart = self.chart(symbol, "" if name == VCP else name, row["exit_mode"],
                                               "15m" if counts["selections"] % 2 else "1d")
                            self.assertEqual((chart["sym"], chart["strat"], chart["exit"]), (symbol, name, mode))
                            self.assertEqual(chart["candidate"], name == VCP)
                            self.assertEqual(chart["top_strategies"], ranked)
                            self.assertEqual(chart["summary"]["n"], trades)
                            self.assertEqual(chart["summary"]["wins"], wins)
                            self.assertEqual(chart["summary"]["avgR"], row["avgR"])
                            self.assertEqual(chart["summary"]["totR"], row["totalR"])
                            opened = next((t for t in chart["trades"] if t["status"] == "OPEN"), None)
                            self.assertEqual(row["open_trade"], opened is not None)
                            if opened:
                                counts["open"] += 1
                                dates = daily.index.date
                                entry = dates.tolist().index(datetime.date.fromisoformat(opened["entry_date"]))
                                self.assertEqual(opened["signal_date"], dates[entry - 1].isoformat())
                                self.assertEqual(opened["days"], len(daily) - entry)
                                self.assertEqual(opened["sessions_left"], (30 if dip else 40) - opened["days"])
                                self.assertEqual(row["open_as_of"], chart["as_of"])
                            counts["selections"] += 1

        self.assertGreater(counts["selections"], 0, "No ranked strategy selections were checked")
        self.assertGreater(counts["open"], 0, "No open ranked trades were checked")
        print(f"Open ranked trades checked: {counts['open']}.")
        print(f"All open positions: {counts['all_open']}. Eligible picks: {counts['picks']}.")
        print(f"Stock ranking audit checked {len(symbols)} stocks and {counts['selections']} ranked selections. "
              f"Full Top 5: {counts[5]}. Partial: {sum(counts[n] for n in range(1, 5))}. "
              f"None eligible: {counts[0]}. Short or missing history: {counts['short history']}. "
              f"VCP ranked first: {counts['VCP first']}.", flush=True)
