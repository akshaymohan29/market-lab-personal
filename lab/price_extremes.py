"""Daily NSE price records, normalized for exchange-reported splits and bonuses."""

import argparse
import json
import re
import time
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import quote, urlencode

from . import bars
from sm import market

CACHE = market.DATA / "research" / "price-extremes"
PUBLIC = Path(__file__).resolve().parents[1] / "web" / "price-extremes"
TTL = 20 * 60
NSE = "https://www.nseindia.com/api/"


def day(value):
    value = str(value)
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return datetime.strptime(value[:11], "%d-%b-%Y").date()


def number(value):
    try:
        result = Decimal(str(value).replace(",", ""))
        return result if result.is_finite() else None
    except InvalidOperation:
        return None


def split_factors(actions, through):
    factors = {}
    for action in actions:
        subject = str(action.get("subject") or "")
        if not re.search(r"split|bonus|consolidat", subject, re.I):
            continue
        when = day(action["exDate"])
        if when > through:
            continue
        split = re.search(r"from\s+(?:rs\.?|re\.?|₹)\s*([\d.]+).*?to\s+(?:rs\.?|re\.?|₹)\s*([\d.]+)", subject, re.I)
        bonus = re.search(r"bonus[^\d]*(\d+)\s*[:/]\s*(\d+)", subject, re.I)
        if split and number(split[1]) and number(split[2]):
            factor = number(split[2]) / number(split[1])
        elif bonus and int(bonus[1]) > 0 and int(bonus[2]) > 0:
            factor = Decimal(bonus[2]) / (Decimal(bonus[1]) + Decimal(bonus[2]))
        else:
            raise ValueError("An exchange corporate action could not be normalized.")
        if factor <= 0:
            raise ValueError("Invalid corporate action ratio.")
        # The same action can be repeated across exchange series.
        kind = "bonus" if bonus else "split"
        factors[(when, kind, factor)] = factor
    return factors


def summarize(symbol, rows, actions, listed, through):
    listed, through = day(listed), day(through)
    factors = split_factors(actions, through)
    sessions = {}
    listing_open = None
    rejected = 0
    for row in rows:
        when = day(row["date"])
        if when > through:
            continue
        high, low = number(row.get("high")), number(row.get("low"))
        if high is None or low is None or not (high >= low > 0):
            rejected += 1
            continue
        if number(row.get("volume")) == 0:
            continue
        opening = number(row.get("open"))
        if when == listed and opening is not None and low <= opening <= high:
            listing_open = opening
        factor = Decimal(1)
        for (ex_date, _, _), ratio in factors.items():
            if when < ex_date:
                factor *= ratio
        sessions[when] = (high * factor, low * factor)
    if not sessions:
        raise ValueError("No valid daily price history is available.")
    high_date, high_pair = max(sessions.items(), key=lambda item: (item[1][0], item[0]))
    low_date, low_pair = min(sessions.items(), key=lambda item: (item[1][1], -item[0].toordinal()))
    first, last = min(sessions), max(sessions)
    full = first <= listed and rejected == 0

    def record(price, when):
        return dict(price=float(price.quantize(Decimal(".01"), rounding=ROUND_HALF_UP)), date=str(when))

    return dict(
        sym=symbol, status="ready", scope="all_time" if full else "recorded",
        high=record(high_pair[0], high_date), low=record(low_pair[1], low_date),
        listing_price=record(listing_open, listed) if listing_open is not None else None,
        coverage=dict(start=str(first), end=str(last), listing=str(listed), sessions=len(sessions)),
        adjustment="Splits and bonuses", source="NSE bhavcopy via TejHQ; NSE corporate actions",
        source_url="https://tejhq.dev/stocks/" + quote(symbol.lower(), safe=""),
    )


def write(path, data):
    path.parent.mkdir(exist_ok=True, parents=True)
    with NamedTemporaryFile(mode="w", dir=path.parent, delete=False, encoding="utf-8") as out:
        out.write(json.dumps(data, allow_nan=False, indent=2) + "\n")
    Path(out.name).replace(path)


def report(symbol, fresh=False):
    if not bars.valid_symbol(symbol) or symbol.upper() in bars.INDICES:
        raise ValueError("Choose an NSE stock symbol.")
    symbol = symbol.upper()
    cached = CACHE / (symbol + ".json")
    with bars.bar_lock(symbol, "price-extremes"):
        if not fresh and cached.exists() and time.time() - cached.stat().st_mtime < TTL:
            saved = json.loads(cached.read_text())
            if "listing_price" in saved:
                return saved
        details = market.get_json(NSE + "NextApi/apiClient/GetQuoteApi?" + urlencode(
            dict(functionName="getSymbolData", marketType="N", series="EQ", symbol=symbol)), 20)
        equity = details["equityResponse"][0]
        listed = day(equity["secInfo"]["listingDate"])
        now = market.now_ist()
        today = now.date()
        params = urlencode(dict(index="equities", symbol=symbol, from_date=listed.strftime("%d-%m-%Y"),
                                to_date=today.strftime("%d-%m-%Y")))
        actions = market.get_json(NSE + "corporates-corporateActions?" + params, 20)
        if not isinstance(actions, list):
            raise ValueError("Exchange corporate actions are unavailable.")
        url = "https://api.tejhq.dev/v1/ohlcv/nse/" + quote(symbol, safe="") + "?" + urlencode(
            {"from":str(listed), "to":str(today)})
        history = market.get_json(url, 25)
        rows = history["data"]
        if not isinstance(rows, list):
            raise ValueError("Daily price history is unavailable.")
        completed = today if (now.hour, now.minute) >= (15, 30) else today - timedelta(days=1)
        result = summarize(symbol, [row for row in rows if day(row["date"]) <= completed], actions, listed, today)
        result["fetched"] = int(time.time())
        write(cached, result)
        write(PUBLIC / (symbol + ".json"), result)
        return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("symbol")
    args = parser.parse_args()
    print(json.dumps(report(args.symbol, fresh=True), indent=2))
