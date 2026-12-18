import unittest
from unittest.mock import patch

from app import U, search


class SearchTests(unittest.TestCase):
    def test_exact_ticker_is_first_even_when_there_are_many_matches(self):
        catalog = {f"ALT{i:02}": {"name": f"Alternative {i}"} for i in range(20)}
        catalog["LT"] = {"name": "Larsen & Toubro"}
        with patch.dict(U.U, {"list": {}, "cls": catalog}):
            results = search(" lt ", stocks_only=True)
        self.assertEqual(results[0]["sym"], "LT")
        self.assertEqual(len(results), 15)

    def test_stock_search_uses_the_nse_list_before_classification_finishes(self):
        universe = {"TATAPOWER": {"name": "Tata Power Company"}}
        with patch.dict(U.U, {"list": universe, "cls": {"OLD": None}}):
            results = search("power company", stocks_only=True)
        self.assertEqual([(row["sym"], row["name"]) for row in results],
                         [("TATAPOWER", "Tata Power Company")])

    def test_sector_map_can_still_search_sectors(self):
        with patch.dict(U.U, {"list": {}, "cls": {"AUTOCO": {"name": "Auto Company"}}}):
            mixed = search("auto")
            stocks = search("auto", stocks_only=True)
        self.assertEqual(mixed[0], {"type": "sector", "name": "Auto"})
        self.assertEqual(mixed[1:], stocks)
