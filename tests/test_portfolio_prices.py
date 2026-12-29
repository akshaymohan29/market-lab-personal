import unittest
from datetime import date
from unittest.mock import patch

from lab import portfolio_prices as prices, portfolio_review as review


class ClosingPriceTests(unittest.TestCase):
    def test_bse_rejects_wrong_dates_duplicates_and_invalid_bars(self):
        raw = b"""TradDt,Src,Sgmt,FinInstrmId,OpnPric,HghPric,LwPric,ClsPric,TtlTradgVol
2026-11-05,BSE,CM,500001,100,120,90,112,50
2026-11-04,BSE,CM,500002,100,120,90,112,50
2026-11-05,BSE,CM,500003,100,120,90,112,0
2026-11-05,BSE,CM,500004,100,120,90,125,50
2026-11-05,BSE,CM,500005,100,120,90,112,50
2026-11-05,BSE,CM,500005,100,120,90,113,55
"""
        self.assertEqual(prices.bse_closes(raw, date(2026, 11, 5)), {"500001":112})

    def test_lookup_only_requests_bulk_files_and_leaves_unpriced_values_missing(self):
        rows = [dict(symbol="SAMPLEETF", kind="fund", quantity=2, average="98", price="101"),
                dict(symbol="500001", kind="bse", quantity=1, average="105", price="109")]
        payload = {"rows":rows, "source":"daily", "confirmed":True}
        def sample(exchange, day):
            if exchange == "NSE":
                raise TimeoutError()
            return {"500001":112}

        with patch.object(prices, "exchange_file", side_effect=sample) as get, \
                patch.object(review, "completed", return_value=None):
            local = review.analyse(payload)
            self.assertEqual(local["priced"], 0)
            get.assert_not_called()
            report = review.analyse(payload, exchange_closes=True)
            self.assertEqual(report["missing_exchanges"], ["NSE"])
            self.assertEqual((report["priced"], report["value"], report["pnl"]), (1, 112, 7))
            self.assertEqual(report["rows"][1]["price_source"], "BSE")
            self.assertIsNone(report["rows"][0]["price"])
            self.assertEqual({c.args for c in get.call_args_list},
                             {(x, date.fromisoformat(report["as_of"])) for x in ("NSE", "BSE")})
            with self.assertRaisesRegex(ValueError, "six-digit"):
                review._holding({**rows[1], "symbol":"BAD"})
