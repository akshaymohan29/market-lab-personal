"""Build a private, static Market Lab report in an isolated export."""
from contextlib import closing
from datetime import datetime
from http.client import HTTPException
from pathlib import Path
import re
import sqlite3
import time
from urllib.error import HTTPError
from urllib.parse import quote, urlsplit

from lab import bars, news_outcomes, news_picker as news, news_selection, news_sentiment, swing
from sm import data_control as DC

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "state" / "forward.sqlite3"
MAX_DOWNLOADS = 40


def observations():
    if not DB.exists():
        return []
    with closing(sqlite3.connect(DB)) as db:
        db.row_factory = sqlite3.Row
        return db.execute("""SELECT symbol, first_seen, start_session, end_session, stock_pct, nifty_pct
                             FROM events ORDER BY first_seen DESC, symbol""").fetchall()


def candidates(groups, at):
    """Only filings which could reach the price filter need a fresh download."""
    return {symbol for symbol, rows in groups.items() if any(
        r["source"] == news.NSE and at - datetime.fromisoformat(r["time"]) <= news_selection.MAX_AGE
        and news_selection.specific(r) for r in rows)}


def fetch_history(symbols, session):
    missing = set(symbols)
    for i, sym in enumerate(symbols[:MAX_DOWNLOADS]):
        if i:
            time.sleep(0.35)
        try:
            frame = bars.download(DC.validate_symbol(sym), "1d")
            if frame.empty or frame.index[-1].date().isoformat() != session:
                continue
            bars.save(sym, "1d", frame)
            missing.remove(sym)
        except HTTPError as exc:
            if exc.code == 429:
                break
        except (OSError, HTTPException, ValueError, KeyError, IndexError, TypeError):
            continue
    return missing


def swing_signals(symbol, session, at):
    """Use the same one-position replay, market filter and exits as the desktop ranking."""
    stock = news_outcomes.history(symbol, at)
    index = swing.nifty_table()
    if stock is None or len(index) < 200 or str(index.index[-1]) != session:
        return None
    stock = stock[stock.volume > 0]
    if len(stock) < 261 or stock.index[-1].date().isoformat() != session:
        return None
    f = swing.features(stock, index)
    return [name for name in swing.STRATS
            if any(event[-1] == "signal" for event in
                   swing.replay(f, name, swing.PORTFOLIO_RULE[1], name == swing.PORTFOLIO_RULE[0]))]


def scan(at):
    news.M.holidays()
    session = DC.market_info(at)["expected_daily"]
    stories, names, prices, coverage = news.collect(at)
    groups, context, market, reviewed = news.group_stories(stories, names, at)
    available = all(item["status"] in ("ok", "No recent items") for item in coverage)
    needed = candidates(groups, at) if available else set()
    pending = {row["symbol"] for row in observations() if not row["end_session"]}
    # Prioritize today's screen over older, still pending observations.
    symbols = ["NIFTY", *sorted(needed - {"NIFTY"}), *sorted(pending - needed - {"NIFTY"})]
    missing = fetch_history(symbols, session)
    if "NIFTY" in missing or needed & missing:
        coverage.append({"source": "Daily price history", "status": "Incomplete or stale"})
        available = False
    if available:
        try:
            news_sentiment.model_files(download=True)
        except (OSError, HTTPException, ValueError):
            coverage.append({"source": "FinBERT", "status": "Model unavailable"})
            available = False
    result = news_selection.select(groups, context, prices, at, coverage_ok=available)
    for pick in result["picks"]:
        pick["signals"] = swing_signals(pick["sym"], session, at)
    totals = news_outcomes.record([{**result, "as_of": at.isoformat()}], at, database=DB)
    return {**result, "at": at, "session": session, "market": market, "reviewed": reviewed,
            "coverage": coverage, "totals": totals, "missing": missing & pending}


def plain(value):
    # Feed text cannot add links, HTML, new paragraphs, or GitHub mentions.
    value = " ".join(str(value).split()).replace("@", "＠")
    return re.sub(r"([\\`*_{}\[\]()<>#+!|~&])", r"\\\1", value)


def link(row):
    label = plain(row["title"])
    url = row["link"]
    if not news.valid_url(url):
        return label
    host = urlsplit(url).hostname
    if row["source"] == news.NSE and not (host == "nseindia.com" or host.endswith(".nseindia.com")):
        return label
    return f"[{label}]({quote(url, safe=':/%?=&.,_-')})"


def render(report):
    at = report["at"]
    title = "Morning" if news.slot(at).hour == 8 else "Evening"
    lines = [f"# Market Lab · {title}", "",
             f"**{at:%d %b %Y · %I:%M %p} IST**  ",
             f"Prices through {report['session']} · {report['reviewed']} recent stories", ""]
    if report["pause"]:
        lines += ["## Scan paused", "", report["pause"], ""]
        for item in report["coverage"]:
            if item["status"] not in ("ok", "No recent items"):
                lines.append(f"- {plain(item['source'])} · {plain(item['status'])}")
    elif not report["picks"]:
        lines += ["## No stocks qualified", "", "No filing passed every news and price check."]
    else:
        lines += ["## News watchlist", "", "These are research leads. A swing signal needs a separate price setup."]
    for pick in report["picks"]:
        story = pick["stories"][0]
        trend = pick["trend"]
        signals = pick["signals"]
        if signals is None:
            status = "Swing check unavailable · insufficient history"
        else:
            status = f"{len(signals)}/{len(swing.STRATS)} swing signals"
            status += " · " + ", ".join(map(plain, signals)) if signals else " · Watch only"
        lines += ["", f"### {plain(pick['sym'])} · ₹{pick['price']['close']:,.2f}", "",
                  f"**{status}**", "", link(story), "",
                  f"- NSE filing · {datetime.fromisoformat(story['time']):%d %b, %I:%M %p} IST",
                  f"- FinBERT positive sentiment score · {pick['sentiment']['positive']:.0%}",
                  f"- 20-session lead over Nifty · {trend['excess_20']:+.2f} percentage points"]
        if trend["after_close"]:
            lines.append("- The close predates this filing. The price reaction is still unknown.")
    if report["excluded"] and not report["pause"]:
        lines += ["", "### Why stocks were filtered out", ""]
        lines.extend(f"- {plain(reason)} · {count}" for reason, count in report["excluded"].most_common(4))
    if report["market"]:
        lines += ["", "### Market headlines", ""]
        lines.extend(f"- {link(row)}" for row in report["market"][:3])
    total = report["totals"]
    lines += ["", "### Five-session tracking", "",
              f"{total['pending']} pending · {total['completed']} complete · {total['beat']} beat Nifty"]
    if report["missing"]:
        lines += ["", "Some observations are waiting for fresh prices."]
    lines += ["", "[See all results](TRACKING.md) · [How it works](GUIDE.md)", "",
              "Scheduled daily at 8 am and 7 pm IST. Check the timestamp before relying on this report.", ""]
    return "\n".join(lines)


def tracking():
    lines = ["# Five-session tracking", "", "[Latest report](README.md)", "",
             "From the first session opening after the scan to the fifth close. "
             "Returns exclude costs. A repeated filing counts once.", ""]
    for row in observations():
        first = datetime.fromisoformat(row["first_seen"])
        lines += [f"**{plain(row['symbol'])}** · {first:%d %b %Y, %I:%M %p} IST  "]
        if row["end_session"]:
            lines += [f"{row['start_session']} to {row['end_session']} · "
                      f"Stock {row['stock_pct']:+.2f}% · Nifty {row['nifty_pct']:+.2f}%", ""]
        else:
            lines += ["Pending five complete sessions.", ""]
    if len(lines) == 6:
        lines += ["No qualifying filings recorded yet.", ""]
    return "\n".join(lines)


def main():
    if not (ROOT / ".github/workflows/report.yml").is_file() or (ROOT / "app.py").exists():
        raise SystemExit("Run this inside a fresh export from mobile_reports/export.py.")
    result = scan(news.M.now_ist().replace(microsecond=0))
    (ROOT / "README.md").write_text(render(result), encoding="utf-8")
    (ROOT / "TRACKING.md").write_text(tracking(), encoding="utf-8")
    paused = news.M.DATA / "report-paused"
    if result["pause"]:
        paused.touch()
    else:
        paused.unlink(missing_ok=True)
    print("Stories reviewed", result["reviewed"], "Qualified", len(result["picks"]))
    for feed in result["coverage"]:
        print(feed["source"], feed["status"])


if __name__ == "__main__":
    main()
