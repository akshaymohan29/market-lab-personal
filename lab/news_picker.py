"""Build Market Lab's twice-daily watchlist from public filings and headlines."""
import argparse
import csv
import io
import json
import math
import os
import re
import sqlite3
import tempfile
import xml.etree.ElementTree as ET
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime
from html import unescape
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit

from lab import news_outcomes, news_selection
from lab.news_selection import NSE
from sm import data_control as DC
from sx import market as M

OUTPUT = M.DATA.parent / "web" / "news-picks.json"
HOURS = (8, 19)
WINDOW = timedelta(hours=36)
FEEDS = {
    "Business Standard · Markets": "https://www.business-standard.com/rss/markets-106.rss",
    "Business Standard · Companies": "https://www.business-standard.com/rss/companies-101.rss",
    "Mint": "https://www.livemint.com/rss/markets",
    "Economic Times": "https://economictimes.indiatimes.com/markets/stocks/rssfeeds/2146842.cms",
}
# These are issuer disclosures. A tax or enforcement order is a different subject.
SUBJECTS = {
    "bagging/receiving of orders/contracts": "New orders",
    "commencement of commercial production/operations": "Production start",
    "capacity addition": "Expansion",
    "buyback": "Buyback",
}
RULES = {
    "New orders": r"\b(?:wins?|bags?|secures?|clinches?|lands?|awarded|won|bagged|secured)\b.{0,58}\b(?:orders?|contracts?|deal|tender|project)\b|\bletter of award\b",
    "Approval": r"\b(?:gets?|secures?|receives?|obtains?|wins?)\b.{0,28}\b(?:approval|clearance)\b.{0,55}\b(?:for|fda|usfda|dcgi|ema)\b|\b(?:usfda|fda|dcgi|ema) (?:approves|clears)\b",
    "Earnings": r"\b(?:net profit|profit|earnings|ebitda|revenue|sales)\s+(?:rises?|grows?|jumps?|soars?|surges?|doubles?|climbs?|up|beats?)\b|\b(?:beats? (?:estimates|expectations)|turns profitable|raises (?:revenue |profit )?guidance)\b",
    "Production start": r"\b(?:starts?|begins?|commences?) commercial (?:production|operations?)\b|\bcommissions?\b.{0,45}\b(?:plant|facility|project|mw|gw)\b",
    "Expansion": r"\b(?:expands?|doubles?|increases?)\b.{0,25}\b(?:manufacturing |production )?capacity\b",
    "Buyback": r"\b(?:approves?|announces?|clears?)\b.{0,45}\b(?:buyback|share repurchase)\b|\bbuyback approved\b",
    "Partnership": r"\b(?:signs?|inks?) (?:an? |strategic )?(?:mou|partnership|pact|agreement)\b|\bpartners with\b",
    "Analyst view": r"\b(?:upgrades? .{0,50} to ['‘]?(?:buy|outperform|overweight)|raises? (?:the )?(?:price )?target|initiates? .{0,35}with (?:a )?['‘]?buy|top (?:stock )?picks?|stocks? to buy|buy rating|buy call)\b",
}
RULES = {label: re.compile(pattern, re.I) for label, pattern in RULES.items()}
NEGATIVE = re.compile(
    r"\b(?:no|not|denies|denied|fails?|failed|loss(?:es)?|fraud|default|penalt\w*|fine[ds]?|"
    r"tax demand|demand notice|show cause|adjudication|regulatory action|orders? passed|court order|"
    r"cancel\w*|terminat\w*|postpon\w*|delay\w*|reject\w*|withdraw\w*|revok\w*|suspend\w*|"
    r"recall\w*|warning|probe|raid|downgrad\w*|cuts?|miss(?:es|ed)?|fall\w*|declin\w*|"
    r"slump\w*|drop\w*|crash\w*|plunge\w*|tumble\w*|sell|despite|but|however|"
    r"rumou?rs?|may|could|might|likely|await\w*|seeks?|considers?|expects?|plans? to|"
    r"propos\w*|reportedly|in talks|yet to|aims? to|set to|to consider|lost|loses?)\b|\?", re.I)
MARKET = re.compile(r"\b(?:sensex|nifty|rbi|sebi|rupee|crude oil|fpis?|fiis?|tariffs?|"
                    r"interest rates?|budget|inflation|policy|sector|cabinet|stocks rally)\b", re.I)


def slot(at):
    at = at.astimezone(M.IST)
    if at.hour < HOURS[0]:
        at -= timedelta(days=1)
        hour = HOURS[1]
    else:
        hour = HOURS[0] if at.hour < HOURS[1] else HOURS[1]
    return at.replace(hour=hour, minute=0, second=0, microsecond=0)


def clean(value):
    return " ".join(unescape(value or "").split())


def valid_url(url):
    try:
        parsed = urlsplit(url)
        return (parsed.scheme == "https" and bool(parsed.hostname) and not parsed.username
                and not re.search(r"[\s\\]", url))
    except ValueError:
        return False


def story(source, title, link, published, **extra):
    title, link = clean(title), clean(link)
    if title and valid_url(link) and published.tzinfo is not None:
        return dict(title=title[:500], source=source, link=link,
                    time=published.astimezone(M.IST).isoformat(timespec="seconds"), **extra)


def headlines(source):
    root = ET.fromstring(M.get(FEEDS[source], timeout=12))
    result = []
    for item in root.iter("item"):
        try:
            date = parsedate_to_datetime(item.findtext("pubDate", ""))
            row = story(source, item.findtext("title"), item.findtext("link"), date)
        except (ValueError, TypeError, OverflowError):
            continue
        if row:
            result.append(row)
    return result


def filings(at):
    params = urlencode({"index": "equities", "from_date": (at - WINDOW).strftime("%d-%m-%Y"),
                        "to_date": at.strftime("%d-%m-%Y")})
    data = M.get_json("https://www.nseindia.com/api/corporate-announcements?" + params, timeout=15)
    if not isinstance(data, list):
        raise ValueError("Unexpected NSE response")
    result = []
    for item in data:
        try:
            date = datetime.strptime(item.get("exchdisstime") or item["an_dt"], "%d-%b-%Y %H:%M:%S").replace(tzinfo=M.IST)
            symbol = DC.validate_symbol(item["symbol"])
            subject = clean(item.get("desc"))
            title = clean(item.get("attchmntText")) or subject
            # Keep the actual press release title when the rest is boilerplate.
            title = re.split(r'\btitled\s+["“]', title, maxsplit=1, flags=re.I)[-1].rstrip('"”.')
            row = story(NSE, title, item.get("attchmntFile"), date, sym=symbol,
                        name=clean(item.get("sm_name")) or symbol, subject=subject)
            if row is None and title:
                # A disclosure with no usable attachment can still invalidate a pick.
                row = dict(title=title[:500], source=NSE, time=date.isoformat(), sym=symbol,
                           subject=subject, risk_only=True)
        except (ValueError, TypeError, KeyError, AttributeError):
            continue
        if row:
            result.append(row)
    return result


def companies():
    raw = M.get("https://nsearchives.nseindia.com/content/equities/EQUITY_L.csv", timeout=12)
    records = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")), skipinitialspace=True)
    names = {row["SYMBOL"]: clean(row["NAME OF COMPANY"]) for row in records
             if re.fullmatch(r"[A-Z0-9&_-]{1,30}", row["SYMBOL"])}
    if not names:
        raise ValueError("Empty NSE equity list")
    return names


def daily_prices(at):
    session = DC.market_info(at)["expected_daily"]
    day = datetime.fromisoformat(session)
    url = f"https://nsearchives.nseindia.com/products/content/sec_bhavdata_full_{day:%d%m%Y}.csv"
    raw = M.get(url, timeout=15).decode("utf-8-sig")
    prices = {}
    for row in csv.DictReader(io.StringIO(raw), skipinitialspace=True):
        if row["DATE1"] != day.strftime("%d-%b-%Y") or row["SERIES"] not in ("EQ", "BE", "BZ", "SM", "ST"):
            continue
        try:
            last, prev, turnover = (float(row[key]) for key in ("CLOSE_PRICE", "PREV_CLOSE", "TURNOVER_LACS"))
        except (ValueError, TypeError):
            continue
        if all(0 < x < math.inf for x in (last, prev, turnover)):
            prices[row["SYMBOL"]] = {"session": session, "close": last, "change": round(100 * (last / prev - 1), 2),
                                     "turnover_cr": round(turnover / 100, 2), "link": url}
    if not prices:
        raise ValueError("No matching prices for the completed session")
    return prices


def normalize(text):
    return " ".join(re.findall(r"[a-z0-9]+", text.lower().replace("&", " and ")))


# Short ticker strings and common words are rarely unambiguous in a news headline.
ALIASES = {"L&T": "LT", "SBI": "SBIN", "RIL": "RELIANCE", "TCS": "TCS", "HUL": "HINDUNILVR",
           "HAL": "HAL", "BEL": "BEL", "M&M": "M&M", "Paytm": "PAYTM", "Medanta": "MEDANTA",
           "RailTel": "RAILTEL", "GMDC": "GMDCLTD", "BHEL": "BHEL", "NTPC": "NTPC",
           "JBM Auto": "JBMA", "HCL Tech": "HCLTECH", "Bharat Electronics": "BEL", "BEML": "BEML",
           "GNFC": "GNFC", "ICICI Bank": "ICICIBANK", "HDFC Bank": "HDFCBANK",
           "Adani Ports": "ADANIPORTS", "Maruti Suzuki": "MARUTI", "Sun Pharma": "SUNPHARMA",
           "Dr Reddy's": "DRREDDY", "Waaree Energies": "WAAREEENER", "Sudarshan Chemical": "SUDARSCHEM"}


def company_matcher(names):
    """Match whole, unique names. Prefer the longer name when two overlap."""
    index = defaultdict(set)
    for sym, name in names.items():
        name = re.sub(r"\s+(?:limited|ltd\.?)$", "", name, flags=re.I)
        phrase = normalize(name)
        if " " in phrase or (len(phrase) >= 5 and phrase not in {
                "eternal", "titan", "central", "choice", "network", "signature", "persistent", "reliance"}):
            index[phrase].add(sym)
    for name, sym in ALIASES.items():
        if sym in names:
            index[normalize(name)].add(sym)
    by_first = defaultdict(list)
    for phrase, symbols in index.items():
        if phrase and len(symbols) == 1:
            words = phrase.split()
            by_first[words[0]].append((words, next(iter(symbols))))
    for entries in by_first.values():
        entries.sort(key=lambda x: len(x[0]), reverse=True)

    def match(title):
        words, found, pos = normalize(title).split(), set(), 0
        while pos < len(words):
            for phrase, symbol in by_first.get(words[pos], ()):
                if words[pos:pos + len(phrase)] == phrase:
                    found.add(symbol)
                    pos += len(phrase)
                    break
            else:
                pos += 1
        return found
    return match


def catalyst(row):
    text = row["title"]
    subject = row.get("subject", "").lower()
    if NEGATIVE.search(subject + " " + text):
        return None
    if subject in SUBJECTS:
        return SUBJECTS[subject]
    if subject and subject not in {"updates", "general updates", "press release", "agreements",
                                   "outcome of board meeting", "press release (revised)"}:
        return None
    for label, pattern in RULES.items():
        if pattern.search(text) and not (label == "Analyst view" and row["source"] == NSE):
            return label
    return None


def group_stories(stories, names, at):
    """Collect candidates and opposing evidence separately, before sentiment analysis."""
    match = company_matcher(names)
    groups, context, market = defaultdict(list), defaultdict(list), []
    recent = [row for row in stories if at - WINDOW <= datetime.fromisoformat(row["time"]) <= at]
    seen = set()
    for row in sorted(recent, key=lambda r: r["time"]):
        title = row["title"]
        symbols = {row["sym"]} if row.get("sym") else match(title)
        if len(symbols) == 1:
            # Keep conflicts even when a newer version reuses an earlier story URL.
            context[next(iter(symbols))].append(row)
        if row.get("risk_only"):
            continue
        key = (row.get("sym"), normalize(title))
        if row["link"] in seen or key in seen:
            continue
        seen.update((row["link"], key))
        label = catalyst(row)
        if label == "New orders" and row["source"] != NSE:
            supplier = re.split(r"\bfrom\b", title, maxsplit=1, flags=re.I)[0]
            if re.search(r"\b(?:awards|places)\b", title, re.I) or not match(supplier):
                continue
        if not label or len(symbols) != 1:
            if row["source"] != NSE and MARKET.search(title):
                market.append(row)
            continue
        groups[next(iter(symbols))].append({**row, "category": label})
    return groups, context, market[::-1][:6], len(recent)


def screen(stories, names, at, prices, coverage=()):
    groups, context, market, reviewed = group_stories(stories, names, at)
    coverage_ok = all(item["status"] in ("ok", "No recent items") for item in coverage)
    result = news_selection.select(groups, context, prices, at, coverage_ok=coverage_ok)
    return {**result, "market": market, "reviewed": reviewed}


def collect(at):
    jobs = {NSE: lambda: filings(at), **{s: lambda source=s: headlines(source) for s in FEEDS},
            "NSE equity list": companies, "NSE daily prices": lambda: daily_prices(at)}
    stories, coverage, names, prices = [], [], {}, {}
    with ThreadPoolExecutor(max_workers=3) as pool:
        work = {source: pool.submit(load) for source, load in jobs.items()}
        for source, task in work.items():
            try:
                rows = task.result()
                if source == "NSE equity list":
                    names = rows
                elif source == "NSE daily prices":
                    prices = rows
                else:
                    if not rows:
                        raise ValueError("No usable records in feed")
                    rows = [r for r in rows if at - WINDOW <= datetime.fromisoformat(r["time"]) <= at]
                    stories.extend(rows)
                status = "ok" if rows else "No recent items"
                count = len(rows)
            except (OSError, ValueError, TypeError, KeyError, AttributeError, ET.ParseError, HTTPException, csv.Error) as exc:
                status = f"HTTP {exc.code}" if isinstance(exc, HTTPError) else "Feed unavailable"
                count = 0
            coverage.append({"source": source, "status": status, "count": count})
    if not names:
        try:
            cls = json.loads((M.DATA / "classification.json").read_text())
            names = {s: v["name"] for s, v in cls.items() if v.get("name")}
        except (OSError, ValueError, AttributeError):
            pass
    return stories, names, prices, coverage


def save(payload):
    # Serve only this public snapshot through the dashboard's existing static handler.
    # A reader always gets one whole generation, even during an automatic scan.
    tmp = tempfile.NamedTemporaryFile("w", dir=OUTPUT.parent, suffix=".tmp", encoding="utf-8", delete=False)
    try:
        with tmp as out:
            json.dump(payload, out, ensure_ascii=False, allow_nan=False)
        os.replace(tmp.name, OUTPUT)
    finally:
        Path(tmp.name).unlink(missing_ok=True)


def refresh(at, due=False):
    at = at.astimezone(M.IST).replace(microsecond=0)
    current = slot(at)
    try:
        history = json.loads(OUTPUT.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        history = {}
    runs = [r for r in history.get("runs", []) if r.get("version") == news_selection.VERSION]
    if due and runs and not history.get("failed") and not runs[0]["pause"] and runs[0]["slot"] == current.isoformat():
        return history
    previous = runs
    stories, names, prices, coverage = collect(at)
    # Empty feeds during a closure or outage do not turn yesterday's picks into today's.
    if stories:
        result = screen(stories, names, at, prices, coverage)
        run = {**result, "as_of": at.isoformat(), "slot": current.isoformat(),
               "coverage": coverage, "companies": len(names),
               "expected_session": DC.market_info(at)["expected_daily"]}
        runs = [run] + [r for r in runs if r["slot"] != run["slot"]][:1]
    payload = {"runs": runs, "attempt": at.isoformat(), "coverage": coverage,
               "window_hours": int(WINDOW.total_seconds() / 3600),
               "next": (current.replace(hour=HOURS[1]) if current.hour == HOURS[0] else
                        current.replace(hour=HOURS[0]) + timedelta(days=1)).isoformat(),
               "failed": not stories}
    try:
        payload["forward"] = news_outcomes.record(previous + runs, at)
    except (OSError, ValueError, TypeError, KeyError, EOFError, AttributeError, sqlite3.Error):
        payload["forward"] = None
    save(payload)
    return payload


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--due", action="store_true", help="Skip a completed morning or evening scan.")
    args = parser.parse_args()
    data = refresh(M.now_ist(), due=args.due)
    print("Latest attempt", data["attempt"])
    for feed in data["coverage"]:
        print(feed["source"], feed["count"], feed["status"])
    if data["failed"]:
        raise SystemExit("No recent stories received. Any previous list is preserved.")
    run = data["runs"][0]
    if run["pause"]:
        raise SystemExit(run["pause"])
    print("Considered", run["considered"], "Selected", len(run["picks"]), "Excluded", dict(run["excluded"]))
    for pick in run["picks"]:
        first = pick["stories"][0]
        print(pick["sym"], first["category"], first["source"], first["time"])


if __name__ == "__main__":
    main()
