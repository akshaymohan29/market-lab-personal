"""High-selectivity news screen. Each condition can veto a candidate independently."""
import math
import re
import subprocess
from collections import Counter
from datetime import datetime, timedelta

import numpy as np

from lab import bars, news_sentiment
from sm import data_control as DC

NSE = "NSE filing"
VERSION = 2
MAX_PICKS = 3
MIN_POSITIVE = 0.80
NEGATIVE_VETO = 0.65
MAX_AGE = timedelta(hours=24)
MIN_TURNOVER_CR = 10

# An administrative filing category alone says nothing about business impact.
# Look for terms in the published text itself, without feeding invented context to FinBERT.
MONEY = r"(?:₹|\$|\b(?:inr|rs\.?|usd|eur)\s*)\s*[\d,.]+|\b[\d,.]+\s*(?:crore|lakh|million|billion|cr)\b"
UNITS = r"\b[\d,.]+\s*(?:mw|gw|gwh|dwt|mtpa|tonnes?|units?|vehicles?|coaches|vessels?|aircraft)\b"
DETAIL = {
    "New orders": re.compile(MONEY + "|" + UNITS, re.I),
    "Earnings": re.compile(r"\b(?:net profit|profit|earnings|ebitda)\b.{0,45}\d+(?:\.\d+)?\s*%|"
                           r"\bbeats? (?:analyst |consensus )?(?:estimates|expectations)\b", re.I),
    "Production start": re.compile(UNITS, re.I),
    "Buyback": re.compile(MONEY, re.I),
    "Approval": re.compile(r"\b(?:usfda|fda|ema|dcgi|drug|biosimilar|tablets?|injection|vaccine|capsules?)\b", re.I),
}
ADVERSE = re.compile(
    r"\b(?:fraud|default(?:s|ed)?|penalt(?:y|ies)|tax demand|show cause|adjudication|"
    r"warning letter|recall|downgrad\w*|profit warning|reject\w*|suspend\w*|"
    r"cancell?ed|cancellation|terminat\w*|withdraw\w*|revok\w*|denies|denied|"
    r"postpon\w*|debar\w*|cuts? (?:its )?guidance|miss(?:es|ed)? estimates|investigation|"
    r"called off|on hold|falls? through|rescinded|retract\w*|corrigendum|"
    r"(?:not|never|didn't|hasn't) (?:been )?(?:won|win|award\w*|approv\w*|receiv\w*|secur\w*)|"
    r"net loss|insolvency|orders passed|(?:profit|sales|revenue) (?:falls?|drops?|down|declines?))\b", re.I)
UNCERTAIN = re.compile(r"\b(?:non.binding|tentative|conditional|in.principle|subject to|"
                       r"pending|preliminary|intent|l1 bidder|lowest bidder|reportedly|"
                       r"rumou?rs?|to consider|not yet|draft|clarification|corrigendum|"
                       r"capital raise|fundraise|allotment|record date|buyback (?:closes|completion))\b", re.I)


def specific(row):
    category, text = row["category"], row["title"]
    pattern = DETAIL.get(category)
    if not pattern or not pattern.search(text) or UNCERTAIN.search(text):
        return False
    if category == "Buyback":
        return bool(re.search(r"\b(?:approves?|approved|clears?|authorises?)\b", text, re.I))
    if category == "New orders":
        return bool(re.search(r"\b(?:wins?|won|secures?|secured|bags?|bagged|awarded|received|"
                              r"receives?|letter of award)\b", text, re.I))
    return True


def completed(sym, at, length):
    try:
        frame = bars.load(sym, "1d")
        if frame is None:
            return None
        frame = bars.completed_bars(frame, "1d", at).tail(length)
        if (len(frame) < length or not frame.index.is_monotonic_increasing
                or not frame.index.normalize().is_unique):
            return None
        close = frame["close"].to_numpy(dtype=float)
        if np.isfinite(close).all() and (close > 0).all():
            return frame
    except (OSError, ValueError, TypeError, KeyError, EOFError, AttributeError):
        pass
    return None


def technicals(sym, price, index, at, session, published):
    """Use only completed sessions, aligned to the same Nifty trading dates."""
    if (not price or price.get("session") != session
            or any(price.get(k) is None for k in ("turnover_cr", "change", "close"))):
        return None, "Missing current NSE close or turnover"
    if not math.isfinite(price["turnover_cr"]) or price["turnover_cr"] < MIN_TURNOVER_CR:
        return None, "Low daily turnover"
    if index is None or index.index[-1].date().isoformat() != session:
        return None, "Missing current Nifty history"
    benchmark = index["close"]
    if benchmark.iat[-1] <= benchmark.mean():
        return None, "Nifty below its 50-session average"
    stock = completed(sym, at, 21)
    if (stock is None or "volume" not in stock or
            not stock.index.normalize().equals(index.index[-21:].normalize())):
        return None, "Missing or misaligned stock history"
    close, volume = stock["close"], stock["volume"]
    if (not np.isfinite(volume).all() or (volume <= 0).any()
            or not math.isclose(close.iat[-1], price["close"], rel_tol=.005)
            or not math.isclose(100 * (close.iat[-1] / close.iat[-2] - 1), price["change"], abs_tol=.5)):
        return None, "Inconsistent prices or volume"
    median = (close * volume).tail(20).median() / 1e7
    if median < MIN_TURNOVER_CR:
        return None, "Low typical turnover"
    excess = 100 * (close.iat[-1] / close.iat[-21] - benchmark.iat[-1] / benchmark.iat[-21])
    distance = 100 * (close.iat[-1] / close.tail(20).mean() - 1)
    if distance <= 0 or excess <= 0:
        return None, "Weak trend or relative strength"
    if distance >= 10 or abs(price["change"]) >= 5:
        return None, "Extended or volatile price move"
    volume_ratio = volume.iat[-1] / volume.iloc[:-1].mean()
    after_close = published > datetime.fromisoformat(session + "T15:30:00+05:30")
    # A pre-announcement close is context only. Do not imply a market reaction.
    if not after_close and (price["change"] <= 0 or volume_ratio < 1.2):
        return None, "No positive close with increased volume"
    return {"excess_20": round(float(excess), 2), "above_average": round(float(distance), 2),
            "median_cr": round(float(median), 2), "volume_ratio": round(float(volume_ratio), 2),
            "after_close": after_close}, None


def select(groups, context, prices, at, *, coverage_ok=True):
    """Rank by evidence and relative strength, never by how many headlines there are."""
    session = DC.market_info(at)["expected_daily"]
    reasons = Counter()
    result = {"picks": [], "considered": len(groups), "excluded": reasons, "model": "FinBERT",
              "version": VERSION, "pause": None}
    if not coverage_ok:
        result["pause"] = "A required feed is unavailable. Selection is paused until the next successful scan."
        return result
    primary = {}
    for sym, items in groups.items():
        filings = [r for r in items if r["source"] == NSE]
        fresh = [r for r in filings if timedelta(0) <= at - datetime.fromisoformat(r["time"]) <= MAX_AGE]
        if not filings:
            reasons["No supporting NSE filing"] += 1
        elif not fresh:
            reasons["Filing over 24 hours old"] += 1
        else:
            primary[sym] = fresh
    if not primary:
        return result

    texts = [row["title"] for sym in primary for row in context[sym]]
    try:
        scores = news_sentiment.score(texts)
    except (OSError, subprocess.SubprocessError, ValueError):
        result["pause"] = "FinBERT unavailable. Selection is paused. Check the local news model setup."
        return result

    index = completed("NIFTY", at, 50)
    qualified = []
    for sym, filings in primary.items():
        # Every linked report, including one excluded by the positive rules, can veto.
        if any(ADVERSE.search(row.get("subject", "") + " " + row["title"]) or
               scores[row["title"]]["negative"] >= NEGATIVE_VETO for row in context[sym]):
            reasons["Conflicting or adverse news"] += 1
            continue
        detailed = [row for row in filings if specific(row)]
        if not detailed:
            reasons["Insufficient event detail"] += 1
            continue
        positive = [row for row in detailed if scores[row["title"]]["positive"] >= MIN_POSITIVE]
        if not positive:
            reasons["Weak or neutral sentiment"] += 1
            continue
        # Newest qualifying primary event per issuer. Reprints do not raise its score.
        event = max(positive, key=lambda row: row["time"])
        price = prices.get(sym)
        trend, failed = technicals(sym, price, index, at, session, datetime.fromisoformat(event["time"]))
        if failed:
            reasons[failed] += 1
            continue
        sentiment = scores[event["title"]]
        related = [r for r in groups[sym] if r["category"] == event["category"] and r["link"] != event["link"]]
        qualified.append({"sym": sym, "name": event.get("name") or sym, "stories": [event] + related[:3],
                          "sentiment": {k: round(v, 4) for k, v in sentiment.items()}, "price": price,
                          "trend": trend, "reports_checked": len(context[sym])})
    qualified.sort(key=lambda p: (-p["trend"]["excess_20"], -p["sentiment"]["positive"], p["sym"]))
    if len(qualified) > MAX_PICKS:
        reasons["Outside top three by relative strength"] = len(qualified) - MAX_PICKS
    result["picks"] = qualified[:MAX_PICKS]
    return result
