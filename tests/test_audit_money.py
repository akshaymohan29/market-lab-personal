"""Independent reconciliation against the frozen 2026-12-18 synthetic tariff."""
from decimal import ROUND_HALF_UP, Decimal
from unittest import TestCase
from unittest.mock import patch

import numpy as np
import pandas as pd

from lab import capital, swing, swing_live, swing_pf


def cash(value):
    return Decimal(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def trade(quantity, entry, stop, fill):
    principal = entry * quantity
    tax = principal * Decimal("0.00215")
    exchange_and_sebi = principal * Decimal("0.0000614") * Decimal("1.18")
    dp = Decimal("15.93") * Decimal("1.18")
    slippage = principal * Decimal("0.001")
    charge = cash(tax + exchange_and_sebi + dp + slippage)
    risk = quantity * (entry - stop)
    gross = cash(fill * quantity) - cash(principal)
    return {"debit": cash(principal) + charge, "tax": tax, "exchange_sebi_gst": exchange_and_sebi,
            "dp_gst": dp, "slippage": slippage, "charge": charge, "gross": gross,
            "net": gross - charge, "target": entry + 3 * (entry - stop), "risk": risk,
            "net_r": (gross - charge) / risk, "net_pct": (gross - charge) / principal * 100}


def row(symbol, opened, closed, gross, rs, reason="stop"):
    return dict(sym=symbol, d_in=opened, d_out=closed, gross=gross, rs63=rs, strat="fixture", reason=reason)


class MoneyReconciliation(TestCase):
    def test_fee_breakdown_and_one_r_across_order_sizes(self):
        entry, stop, fill = map(Decimal, ("100", "95", "115"))
        for quantity, charge, net in [(1, "19.12", "-4.12"), (1000, "341.04", "14658.96"),
                                      (10000, "3241.25", "146758.75")]:
            with self.subTest(quantity=quantity):
                expected = trade(quantity, entry, stop, fill)
                self.assertEqual(expected["charge"], Decimal(charge))
                self.assertEqual(expected["net"], Decimal(net))
                self.assertEqual(expected["target"], Decimal("115"))
                self.assertEqual(expected["risk"], quantity * 5)
                self.assertAlmostEqual(swing.cost_frac(float(entry * quantity)) * float(entry * quantity),
                                       float(expected["charge"]), delta=0.005)
                result = capital.replay(expected["debit"], [("2025-01-02", "2025-01-03", entry, fill, False)])
                self.assertEqual(result["closed_pnl"], float(expected["net"]))
        reference = trade(1000, entry, stop, fill)
        self.assertAlmostEqual(swing_live._net_r(100, 5, 115), float(reference["net_r"]), delta=0.000002)
        self.assertEqual(cash(reference["net_pct"]), Decimal("14.66"))

    def test_chart_reconciles_closed_pnl_and_year_end_mark(self):
        idx = pd.date_range("2025-12-29", periods=6, tz="Asia/Kolkata")
        data = pd.DataFrame(index=idx)
        prices = np.array([100, 100, 100, 102, 103, 115], dtype=float)
        f = {"n": len(prices), "c": prices, "rs63": np.zeros(len(prices)), "mkt_up": np.ones(len(prices))}
        with patch.object(swing_live, "_replay", return_value=iter([(0, 95, 100, 5, 5, 115, "target")])):
            result = swing_live._stock_replay("AUDIT", data, f, "fixture", "rr3_40", False,
                                              amount=Decimal("1000"), year=2025)
        expected = trade(9, Decimal("100"), Decimal("95"), Decimal("100"))
        self.assertEqual(result["capital"]["open_pnl"], float(expected["net"]))
        self.assertEqual(result["capital"]["closed"], 0)
        self.assertEqual(result["capital"]["closed_pnl"], 0)
        self.assertEqual(result["capital"]["as_of"], "2025-12-31")
        self.assertEqual(result["trades"][0]["status"], "CLOSED")

    def test_compounding_and_fixed_contributions(self):
        fills = [("2025-12-30", "2025-12-31", 100, 80, False), ("2026-01-02", "2026-01-05", 100, 120, False),
                 ("2026-01-06", "2026-01-06", 200, 201, True)]
        initial = Decimal("1000")
        first = trade(9, Decimal(100), Decimal(95), Decimal(80))
        for mode, second_qty, open_qty in [("compound", 7, 4), ("fixed", 9, 4)]:
            second = trade(second_qty, Decimal(100), Decimal(95), Decimal(120))
            final = trade(open_qty, Decimal(200), Decimal(190), Decimal(201))
            added = max(Decimal(0), second["debit"] - initial - first["net"])
            expected = initial + added + first["net"] + second["net"] + final["net"]
            actual = capital.replay(initial, fills, mode=mode)
            self.assertEqual(actual["added"], float(added))
            self.assertEqual(actual["closed_pnl"], float(first["net"] + second["net"]))
            self.assertEqual(actual["open_pnl"], float(final["net"]))
            self.assertEqual(actual["value"], float(expected))

    def test_portfolio_rank_slots_open_marks_and_year_boundaries(self):
        d0, d1, d2 = pd.to_datetime(["2025-12-31", "2026-01-02", "2026-01-05"]).date
        opens = pd.DataFrame(100, index=[d0, d1, d2], columns=["A", "B", "C"])
        closes = opens.copy()
        closes.at[d1, "B"] = 90
        closes.at[d2, "C"] = 105
        trades = pd.DataFrame([row("A", d0, d1, -20, 3), row("B", d0, d2, 20, 2),
                               row("C", d0, d2, 99, 1, "open"), row("C", d1, d2, 99, 1, "open"),
                               row("C", d2, d2, 99, 1, "open")])
        equity, realized = swing_pf.simulate(trades, opens, closes, k=2, capital=1000)
        first = trade(4, Decimal(100), Decimal(95), Decimal(80))
        second = trade(4, Decimal(100), Decimal(95), Decimal(120))
        open_position = trade(4, Decimal(100), Decimal(95), Decimal(105))
        cash_before_exits = Decimal(1000) - first["debit"] - second["debit"]
        self.assertEqual(realized.sym.tolist(), ["A", "B"])
        self.assertEqual(realized.sh.tolist(), [4, 4])
        self.assertEqual(realized.pnl.tolist(), [float(first["net"]), float(second["net"])])
        self.assertEqual(equity.loc[d0], float(cash_before_exits + 800))
        self.assertEqual(equity.loc[d1], float(cash_before_exits + 320 + 360))
        self.assertEqual(equity.loc[d2], float(1000 + first["net"] + second["net"] + open_position["net"]))
        self.assertEqual(swing_pf.metrics(equity)["years%"], {2025: -4.0, 2026: 0.0})
        self.assertEqual(swing_pf.metrics(equity)["maxDD%"], -16.0)

    def test_portfolio_flat_fee_applied_at_actual_small_notional(self):
        day = pd.Timestamp("2026-01-05").date()
        prices = pd.DataFrame({"A": [100.0]}, index=[day])
        trades = pd.DataFrame([row("A", day, day, 0, 1)])
        equity, realized = swing_pf.simulate(trades, prices, prices, k=1, capital=150)
        expected = trade(1, Decimal(100), Decimal(95), Decimal(100))["net"]
        self.assertAlmostEqual(realized.pnl.iloc[0], float(expected), delta=0.005)
        self.assertAlmostEqual(equity.iloc[0], 150 + float(expected), delta=0.005)

    def test_portfolio_cannot_spend_cash_needed_for_costs(self):
        day = pd.Timestamp("2026-01-05").date()
        prices = pd.DataFrame({"A": [100.0]}, index=[day])
        trades = pd.DataFrame([row("A", day, day, 0, 1)])
        equity, realized = swing_pf.simulate(trades, prices, prices, k=1, capital=100)
        self.assertEqual(equity.iloc[0], 100)
        self.assertTrue(realized.empty)
