"""Persist dashboard stock bookmarks across browser and server restarts."""
import sqlite3
from contextlib import closing, contextmanager

from sm import data_control as DC

DATABASE = DC.DATA / "stock-bookmarks.sqlite3"


@contextmanager
def _connect():
    with closing(sqlite3.connect(DATABASE)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS stock_bookmarks (symbol TEXT PRIMARY KEY, starred INTEGER NOT NULL)")
        yield db


def _symbols(db):
    rows = db.execute("SELECT symbol FROM stock_bookmarks WHERE starred = 1 ORDER BY symbol")
    return {"symbols": [symbol for (symbol,) in rows]}


def saved():
    if not DATABASE.exists():
        return {"symbols": []}
    with _connect() as db:
        return _symbols(db)


def update(body):
    action = body.get("action")
    if action == "set":
        symbol = DC.validate_symbol(body.get("symbol"))
        starred = body.get("starred")
        if type(starred) is not bool:
            raise ValueError("Choose whether to bookmark this stock.")
    elif action == "import":
        legacy = body.get("symbols")
        if not isinstance(legacy, list):
            raise ValueError("Send a list of previously bookmarked stocks.")
        legacy = [(DC.validate_symbol(symbol),) for symbol in legacy]
    else:
        raise ValueError("Unknown stock bookmark action.")

    DATABASE.parent.mkdir(parents=True, exist_ok=True)
    with _connect() as db:
        if action == "set":
            db.execute("""INSERT INTO stock_bookmarks VALUES (?, ?)
                        ON CONFLICT(symbol) DO UPDATE SET starred = excluded.starred""", (symbol, starred))
        else:
            # Import can run from several browser profiles. Keep explicit removals.
            db.executemany("INSERT OR IGNORE INTO stock_bookmarks VALUES (?, 1)", legacy)
        return _symbols(db)
