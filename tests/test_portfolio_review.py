import unittest
from unittest.mock import patch

import pandas as pd

from lab import portfolio_import, portfolio_review


class ScreenshotTests(unittest.TestCase):
    @staticmethod
    def token(text, x, y):
        return {"text": text, "confidence": .98, "box": [x, y, .07, .014]}

    def test_columns_are_grouped_even_if_recognized_out_of_order(self):
        tokens = [self.token(*args) for args in [
            ("Holdings (2)", .08, .03), ("Example Bank", .08, .20),
            ("10 shares", .08, .225), ("Avg. ₹100.50", .18, .225),
            ("₹102.50", .55, .201), ("+₹20.00", .74, .20), ("₹1,025.00", .90, .20),
            ("Fund Sample", .08, .31), ("5 units • Avg. ·600.00", .08, .335),
            ("·520.00", .54, .31), ("−·400.00", .74, .31), ("·2,605.00", .90, .31)
        ]]
        result = portfolio_import.parse(tokens[::-1], {"examplebank": "EXBANK"})
        self.assertEqual(result["expected_count"], 2)
        a, b = result["rows"]
        self.assertEqual((a["name"], a["symbol"], a["quantity"], a["average"], a["price"]),
                         ("Example Bank", "EXBANK", "10", "100.50", "102.50"))
        self.assertEqual(a["warnings"], [])
        self.assertEqual((b["name"], b["price"]), ("Fund Sample", "520.00"))
        self.assertIn("displayed row value", b["warnings"][0])

    def test_missing_price_is_empty_instead_of_guessing(self):
        r = portfolio_import.parse([self.token("Mixed Fund", .1, .3),
                                    self.token("2 units Avg. 1,42,331.05", .1, .325),
                                    self.token("₹500", .92, .3)], {})
        self.assertIsNone(r["rows"][0]["price"])
        self.assertEqual(r["rows"][0]["average"], "142331.05")

    def test_misread_average_needs_manual_entry_even_at_high_ocr_confidence(self):
        tokens = [self.token(*args) for args in [
            ("Maple Systems", .08, .20), ("10 shares • Avg. 2500.00", .08, .225),
            ("·464.00", .55, .20), ("−₴360.00", .74, .20), ("₴4,640.00", .90, .20),
        ]]
        row = portfolio_import.parse(tokens, {})["rows"][0]
        self.assertEqual(row["price"], "464.00")
        self.assertIsNone(row["average"])
        self.assertIn("Enter the average", row["warnings"][0])

    def test_cost_check_allows_rounding_in_the_displayed_average(self):
        tokens = [self.token(*args) for args in [
            ("Nova Bank", .08, .20), ("100 shares • Avg. ₹1,000.00", .08, .225),
            ("₹1,080.00", .55, .20), ("+₹7,999.51", .74, .20), ("₹1,08,000.00", .90, .20),
        ]]
        row = portfolio_import.parse(tokens, {})["rows"][0]
        self.assertEqual(row["average"], "1000.00")
        self.assertEqual(row["warnings"], [])

    def test_cropped_title_links_to_the_visible_share_count(self):
        token = self.token("20 shares • Avg. ₹1,000.00", .08, .01)
        row = portfolio_import.parse([token], {})["rows"][0]
        self.assertEqual(row["name"], "")
        self.assertAlmostEqual(row["image_y"], .017)
        self.assertTrue(row["warnings"])

    def test_repairs_currency_glyphs_only_when_the_row_reconciles(self):
        def read(average, price, pnl, value, cost):
            tokens = [self.token(*args) for args in [
                ("Sample", .08, .20), ("10 shares Avg. " + average, .08, .225),
                (price, .55, .20), (pnl, .74, .20), (value, .90, .20), (cost, .90, .225),
            ]]
            return portfolio_import.parse(tokens, {})["rows"][0]

        for args in [("₹100.00", "$110.00", "+7100.00", "₹1,100.00", "₹1,000.00"),
                     ("7100.00", "₹110.00", "+₹100.00", "₹1,100.00", "₹1,000.00"),
                     ("₹100.00", "₹110.00", "+₹100.00", "₹1,100.0ł", "₹1,000.00")]:
            row = read(*args)
            self.assertEqual((row["price"], row["average"]), ("110.00", "100.00"))
            self.assertTrue(row["warnings"])
        mismatch = read("7100.00", "₹110.00", "+₹100.00", "₹1,100.00", "₹1,500.00")
        self.assertIsNone(mismatch["average"])
        mismatch = read("₹100.00", "₹110.00", "+₹20.00", "₹1,100.0ł", "₹1,000.00")
        self.assertIsNone(mismatch["price"])
        real_seven = read("7100.00", "₹7110.00", "+₹100.00", "₹71,100.00", "₹71,000.00")
        self.assertEqual(real_seven["average"], "7100.00")
        self.assertFalse(real_seven["warnings"])


class ReviewTests(unittest.TestCase):
    def setUp(self):
        idx = pd.bdate_range("2025-01-01", periods=45, tz="Asia/Kolkata")
        self.sessions = list(idx.date)
        self.frame = pd.DataFrame({"open": 100, "high": 110, "low": 99, "close": 105}, index=idx, dtype=float)
        self.plan = {"date": str(self.sessions[0]), "fill": "105", "stop": "95", "at_open": True, "confirmed": True}

    def review(self, end=4, frame=None, plan=None):
        return portfolio_review.review_plan(plan or self.plan, self.frame if frame is None else frame,
                                            self.sessions, self.sessions[end])

    def test_actual_entry_and_cutoff(self):
        self.frame.iloc[6, self.frame.columns.get_loc("high")] = 135
        before = self.review()
        self.assertEqual(before["status"], "Continue under plan")
        self.assertEqual(before["target"], 135)
        self.assertEqual(before, self.review(frame=self.frame.iloc[:5]))
        self.assertEqual(self.review(6)["simulated_price"], 135)

    def test_gap_and_same_bar_exit(self):
        self.frame.iloc[2] = [90, 96, 89, 95]
        gap = self.review()
        self.assertEqual((gap["reason"], gap["simulated_price"]), ("gap_stop", 90))
        self.frame.iloc[2] = [100, 136, 95, 110]
        mixed = self.review()
        self.assertEqual((mixed["reason"], mixed["simulated_price"]), ("stop", 95))
        self.assertIn("Both levels", mixed["note"])

    def test_missing_session_and_intraday_entry_cannot_confirm_continue(self):
        self.assertEqual(self.review(frame=self.frame.drop(self.frame.index[2]))["status"], "Data incomplete")
        self.assertEqual(self.review(plan={**self.plan, "at_open": False})["status"], "Review plan")
        self.assertEqual(self.review(frame=self.frame.iloc[:3])["status"], "Data incomplete")

    def test_40_session_limit_and_later_stale_candle(self):
        self.assertEqual(self.review(38)["status"], "Continue under plan")
        closed = self.review(44, frame=self.frame.iloc[:41])
        self.assertEqual((closed["reason"], closed["sessions"], closed["simulated_price"]), ("time", 40, 105))

    def test_valuation_totals_exclude_unpriced_cost_from_return(self):
        body = {"source": "snapshot", "confirmed": True, "rows": [
            {"name": "Test shares", "quantity": "20", "average": "1,000.00", "price": "1,080.00"},
            {"name": "Unknown price", "quantity": "5", "average": "100.00"},
        ]}
        with patch.object(portfolio_review, "completed", return_value=None):
            r = portfolio_review.analyse(body)
            self.assertEqual((r["cost"], r["value"], r["pnl"], r["return_pct"]), (20500, 21600, 1600, 8))
            self.assertEqual(r["rows"][0]["review"]["status"], "Review plan")
            self.assertIsNone(r["rows"][1]["weight"])
            with self.assertRaisesRegex(ValueError, "duplicates"):
                portfolio_review.analyse({**body, "rows": [body["rows"][0]] * 2})
            with self.assertRaisesRegex(ValueError, "Confirm"):
                portfolio_review.analyse({**body, "confirmed": False})

    def test_conflicting_known_ticker_is_never_used_for_a_plan_or_price(self):
        body = {"source": "daily", "confirmed": True, "rows": [
            {"name": "Example Bank", "symbol": "WRONG", "kind": "equity",
             "quantity": "10", "average": "100", "plan": self.plan}
        ]}
        with (patch.object(portfolio_import, "symbol_suggestions", return_value={"examplebank": "EXBANK"}),
              patch.object(portfolio_review, "completed", return_value=None) as load):
            r = portfolio_review.analyse(body)
        self.assertEqual(r["rows"][0]["review"]["status"], "Review plan")
        self.assertIn("matches EXBANK", r["rows"][0]["review"]["note"])
        self.assertIsNone(r["rows"][0]["price"])
        load.assert_called_once()
        self.assertEqual(load.call_args.args[0], "NIFTY")
