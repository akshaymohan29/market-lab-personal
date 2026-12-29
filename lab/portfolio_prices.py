"""Public market-wide closing files. No holdings are included in the requests."""
import csv
import io
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from http.client import HTTPException

from lab import daily_check
from sm import market


def bse_closes(raw, day):
    rows = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")), skipinitialspace=True)
    prices, ambiguous = {}, set()
    for row in rows:
        if row["TradDt"] != day.isoformat() or row["Src"] != "BSE" or row["Sgmt"] != "CM":
            continue
        code = row["FinInstrmId"]
        if not code or len(code) != 6 or not code.isdigit():
            continue
        quote = dict(open=row["OpnPric"], high=row["HghPric"], low=row["LwPric"],
                     close=row.get("ClsPric") or row.get("ClsgPric"), volume=row["TtlTradgVol"])
        try:
            if not daily_check.valid(quote):
                continue
        except (ValueError, TypeError):
            continue
        if code in prices:
            ambiguous.add(code)
        prices[code] = float(quote["close"])
    return {code: price for code, price in prices.items() if code not in ambiguous}


@lru_cache(maxsize=4)
def exchange_file(exchange, day):
    if exchange == "BSE":
        url = f"https://www.bseindia.com/download/BhavCopy/Equity/BhavCopy_BSE_CM_0_0_0_{day:%Y%m%d}_F_0000.CSV"
        prices = bse_closes(market.get(url, timeout=10), day)
    else:
        url = f"https://nsearchives.nseindia.com/products/content/sec_bhavdata_full_{day:%d%m%Y}.csv"
        quotes = daily_check.reference(market.get(url, timeout=10), day)
        prices = {symbol: float(row.close) for symbol, row in quotes.iterrows() if daily_check.valid(row)}
    if not prices:
        raise ValueError("No valid closing prices for this session.")
    return prices


def closes(day, exchanges):
    prices, missing = {}, []
    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs = {key: pool.submit(exchange_file, key, day) for key in sorted(exchanges)}
        for exchange, task in jobs.items():
            try:
                prices[exchange] = task.result()
            except (OSError, HTTPException, csv.Error, KeyError, ValueError, TypeError, AttributeError):
                missing.append(exchange)
    return prices, missing
