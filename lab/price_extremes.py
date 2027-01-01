"""Daily NSE price records, normalized for exchange-reported splits and bonuses."""

import argparse
import csv
import io
import json
import re
import time
import zipfile
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.error import HTTPError
from urllib.parse import quote, urlencode

from . import bars
from sm import market

CACHE = market.DATA / "research" / "price-extremes"
PUBLIC = Path(__file__).resolve().parents[1] / "web" / "price-extremes"
TTL = 20 * 60
NSE = "https://www.nseindia.com/api/"
LISTING_VERSION = 3
LISTING_SEARCH_DAYS = 7
SYMBOL_CHANGES = "https://nsearchives.nseindia.com/content/equities/symbolchange.csv"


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


def archive_url(listed):
    if listed >= date(2024, 7, 8):
        return "https://nsearchives.nseindia.com/content/cm/BhavCopy_NSE_CM_0_0_0_" + listed.strftime("%Y%m%d") + "_F_0000.csv.zip"
    stamp = listed.strftime("%d%b%Y").upper()
    return f"https://nsearchives.nseindia.com/content/historical/EQUITIES/{listed.year}/{stamp[2:5]}/cm{stamp}bhav.csv.zip"


def listing_rows(listed):
    """One immutable daily exchange file, shared by stocks listed on that date."""
    cached = CACHE / "listing-days" / (str(listed) + ".json")
    with bars.bar_lock("NSE", "listing-" + str(listed)):
        if cached.exists():
            return json.loads(cached.read_text())["rows"]
        raw = market.get(archive_url(listed), 10)
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            members = [info for info in archive.infolist() if info.filename.lower().endswith(".csv")]
            if len(members) != 1 or members[0].file_size > 10_000_000:
                raise ValueError("Unexpected NSE listing-day archive.")
            text = archive.read(members[0]).decode("utf-8-sig")
        rows = [{key.strip().upper(): value.strip() for key, value in row.items() if key and isinstance(value, str)}
                for row in csv.DictReader(io.StringIO(text))]
        if not rows:
            raise ValueError("The NSE listing-day archive is empty.")
        write(cached, dict(date=str(listed), rows=rows))
        return rows


def symbol_at_listing(symbol, listed):
    cached = CACHE / "symbol-changes.json"
    with bars.bar_lock("NSE", "symbol-changes"):
        if cached.exists() and time.time() - cached.stat().st_mtime < 7 * 86400:
            changes = json.loads(cached.read_text())
        else:
            text = market.get(SYMBOL_CHANGES, 8).decode("utf-8-sig")
            changes = list(csv.DictReader(io.StringIO(text)))
            write(cached, changes)
    dated = []
    for row in changes:
        try:
            dated.append((day(row["EFFECTIVE DATE"].strip()), row))
        except (KeyError, ValueError):
            continue
    for when, row in sorted(dated, key=lambda item: item[0], reverse=True):
        if when > listed and row["NEW SYMBOL"].strip().upper() == symbol:
            symbol = row["OLD SYMBOL"].strip().upper()
    return symbol


def archive_listing_price(symbol, listed):
    def matching(rows, ticker, when):
        matches = []
        series = ("EQ", "BE", "BZ", "SM", "ST")
        for row in rows:
            if row.get("SYMBOL", row.get("TCKRSYMB")) != ticker:
                continue
            group = row.get("SERIES", row.get("SCTYSRS"))
            stamp = row.get("TIMESTAMP", row.get("TRADDT"))
            if group not in series or not stamp or day(stamp) != when:
                continue
            opening = number(row.get("OPEN", row.get("OPNPRIC")))
            high = number(row.get("HIGH", row.get("HGHPRIC")))
            low = number(row.get("LOW", row.get("LWPRIC")))
            volume = number(row.get("TOTTRDQTY", row.get("TTLTRADGVOL")))
            if None in (opening, high, low) or not (0 < low <= opening <= high) or volume == 0:
                continue
            matches.append((series.index(group), opening, group))
        return matches

    for offset in range(LISTING_SEARCH_DAYS + 1):
        when = listed + timedelta(days=offset)
        if when.weekday() >= 5:
            continue
        try:
            rows = listing_rows(when)
        except HTTPError as error:
            if error.code == 404:
                continue
            raise
        ticker = symbol
        matches = matching(rows, ticker, when)
        if not matches:
            ticker = symbol_at_listing(symbol, when)
            matches = matching(rows, ticker, when) if ticker != symbol else []
        if not matches:
            continue
        priority = min(item[0] for item in matches)
        selected = [item for item in matches if item[0] == priority]
        if len({item[1] for item in selected}) != 1:
            raise ValueError("Conflicting NSE listing-day opening prices.")
        _, opening, group = selected[0]
        record = dict(price=float(opening.quantize(Decimal(".01"), rounding=ROUND_HALF_UP)), date=str(when),
                      source="NSE listing-day bhavcopy", source_url=archive_url(when), symbol=ticker, series=group)
        if when != listed:
            record.update(listing_date=str(listed), kind="first_recorded_after_listing", source="NSE daily bhavcopy")
        return record
    raise LookupError("No verified opening quote in the listing week's exchange files.")


def add_listing_price(result):
    """Fill missing first-day history independently from the 2010-onward price range."""
    symbol, listed = result["sym"], day(result["coverage"]["listing"])
    cached = CACHE / "listing-prices" / (symbol + ".json")
    opening = result.get("listing_price")
    saved = None
    if cached.exists():
        saved = json.loads(cached.read_text())
        if (saved.get("version") != LISTING_VERSION or saved.get("sym") != symbol or
                saved.get("listing_date", saved.get("date")) != str(listed) or
                saved.get("status") not in ("ready", "not_found", "temporarily_unavailable") or
                (saved.get("status") == "ready" and (number(saved.get("price")) or 0) <= 0)):
            saved = None
    if opening and opening.get("date") == str(listed) and (number(opening.get("price")) or 0) > 0:
        record = dict(status="ready", price=float(number(opening["price"])), date=str(listed),
                      source=result["source"], source_url=result["source_url"])
    elif saved and (saved.get("status") == "ready" or time.time() - saved.get("fetched", 0) < TTL):
        record = saved
    else:
        try:
            record = dict(status="ready", **archive_listing_price(symbol, listed))
        except KeyError:
            record = dict(status="temporarily_unavailable", price=None, date=str(listed))
        except LookupError:
            record = dict(status="not_found", price=None, date=str(listed))
        except (OSError, ValueError, csv.Error, zipfile.BadZipFile):
            record = dict(status="temporarily_unavailable", price=None, date=str(listed))
    record.update(sym=symbol, version=LISTING_VERSION)
    record.setdefault("fetched", int(time.time()))
    write(cached, record)
    # A separate immutable snapshot also supports a server that has not been restarted yet.
    write(PUBLIC.parent / "listing-prices" / (symbol + ".json"), record)
    write(PUBLIC.parent / f"listing-prices-v{LISTING_VERSION}" / (symbol + ".json"), record)
    result["listing_price"] = {key: record[key] for key in ("price", "date", "listing_date", "kind") if key in record} if record["status"] == "ready" else None
    result["listing_price_status"] = record["status"]
    result["listing_price_version"] = LISTING_VERSION
    if record["status"] == "ready":
        result["listing_price_source"] = {key: record[key] for key in ("source", "source_url", "symbol", "series") if key in record}
    return result


def report(symbol, fresh=False):
    if not bars.valid_symbol(symbol) or symbol.upper() in bars.INDICES:
        raise ValueError("Choose an NSE stock symbol.")
    symbol = symbol.upper()
    cached = CACHE / (symbol + ".json")
    with bars.bar_lock(symbol, "price-extremes"):
        if not fresh and cached.exists() and time.time() - cached.stat().st_mtime < TTL:
            saved = json.loads(cached.read_text())
            if saved.get("listing_price_version") == LISTING_VERSION and "listing_price" in saved:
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
        add_listing_price(result)
        result["fetched"] = int(time.time())
        write(cached, result)
        write(PUBLIC / (symbol + ".json"), result)
        return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("symbol")
    args = parser.parse_args()
    print(json.dumps(report(args.symbol, fresh=True), indent=2))
