"""Forward-only observation of qualified filings using completed local daily bars."""
from contextlib import closing
from datetime import datetime, timedelta
import math
import sqlite3

from lab import bars
from sm import data_control as DC

DB = DC.DATA / "reports" / "news-picker" / "forward-v2.sqlite3"


def history(symbol, at):
    frame = bars.load(DC.validate_symbol(symbol), "1d")
    if frame is None:
        return None
    frame = bars.completed_bars(frame, "1d", at)
    if frame.empty or not frame.index.is_monotonic_increasing or not frame.index.normalize().is_unique:
        return None
    return frame.set_axis(frame.index.normalize())


def outcome(benchmark, stock, seen):
    """Use the same five sessions for both legs. A missing bar must not move the window."""
    if benchmark is None or stock is None or benchmark.index[0] > seen:
        return None
    opens = benchmark.index + timedelta(hours=9, minutes=15)
    days = benchmark.index[opens > seen][:5]
    if len(days) < 5 or not days.isin(stock.index).all():
        return None
    returns = []
    for frame in (stock, benchmark):
        start, end = float(frame.at[days[0], "open"]), float(frame.at[days[-1], "close"])
        if not all(0 < x < math.inf for x in (start, end)):
            return None
        returns.append((end / start - 1) * 100)
    return days[0].date().isoformat(), days[-1].date().isoformat(), *returns


def record(runs, at, *, database=None):
    database = DB if database is None else database
    database.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(database)) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS events (
            symbol TEXT, link TEXT, first_seen TEXT, positive REAL,
            start_session TEXT, end_session TEXT, stock_pct REAL, nifty_pct REAL,
            PRIMARY KEY (symbol, link))""")
        for run in sorted(runs, key=lambda r: r["as_of"]):
            for pick in run["picks"]:
                db.execute("INSERT OR IGNORE INTO events(symbol,link,first_seen,positive) VALUES (?,?,?,?)",
                           (pick["sym"], pick["stories"][0]["link"], run["as_of"], pick["sentiment"]["positive"]))
        pending = db.execute("SELECT symbol,link,first_seen FROM events WHERE end_session IS NULL").fetchall()
        if pending:
            benchmark = history("NIFTY", at)
            for sym, link, first in pending:
                result = outcome(benchmark, history(sym, at), datetime.fromisoformat(first))
                if result:
                    db.execute("""UPDATE events SET start_session=?,end_session=?,stock_pct=?,nifty_pct=?
                                  WHERE symbol=? AND link=?""", (*result, sym, link))
        total, done, beat, excess = db.execute("""SELECT count(*),count(end_session),
            sum(stock_pct>nifty_pct),avg(stock_pct-nifty_pct) FROM events""").fetchone()
    return {"pending": total - done, "completed": done, "beat": beat or 0,
            "mean_excess": round(excess, 2) if done else None}
