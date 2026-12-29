"""Local storage of confirmed portfolio snapshots, with no screenshot bytes."""
import json
import os
import sqlite3
from contextlib import contextmanager

from sm import data_control as DC
from . import portfolio_review as review

DATABASE = DC.DATA / "portfolio-bookmarks.sqlite3"


def name_key(value):
    if not isinstance(value, str):
        raise ValueError("Enter a bookmark name.")
    name = value.strip()
    if not 1 <= len(name) <= 80 or not name.isprintable():
        raise ValueError("Use a bookmark name of up to 80 characters.")
    return name, name.casefold()


@contextmanager
def connect():
    DATABASE.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(DATABASE, os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0), 0o600)
    os.close(fd)
    db = sqlite3.connect(DATABASE, timeout=5)
    try:
        with db:
            db.execute("""CREATE TABLE IF NOT EXISTS bookmarks (
                key TEXT PRIMARY KEY, name TEXT NOT NULL, saved_at TEXT NOT NULL,
                holdings INTEGER NOT NULL, snapshot TEXT NOT NULL
            )""")
            yield db
    except sqlite3.Error:
        raise ValueError("The local portfolio bookmarks could not be read or saved.") from None
    finally:
        db.close()


def snapshot(body):
    rows, source = body.get("rows"), body.get("source")
    if not isinstance(rows, list) or not 1 <= len(rows) <= review.MAX_ROWS or source not in ("snapshot", "daily"):
        raise ValueError("Add 1 to 100 holdings and choose a valuation source.")
    date = review.iso(body.get("captured"), optional=True)
    expected = body.get("expected")
    if expected is not None and (type(expected) is not int or not 1 <= expected <= review.MAX_ROWS):
        raise ValueError("Expected holdings must be between 1 and 100.")
    total = review.number(body.get("broker_total"), optional=True)
    saved = []
    for i, row in enumerate(rows, 1):
        try:
            name, sym, kind, quantity, average, price, plan = review._holding(row)
            if plan:
                entry = review.iso(plan.get("date"), optional=True)
                fill = review.number(plan.get("fill"), optional=True)
                stop = review.number(plan.get("stop"), optional=True)
                plan = {"date": entry.isoformat() if entry else None,
                        "fill": str(fill) if fill else None, "stop": str(stop) if stop else None,
                        "at_open": plan.get("at_open") is True, "confirmed": plan.get("confirmed") is True}
        except ValueError as exc:
            raise ValueError(f"Holding {i}. {exc}") from None
        warnings = row.get("warnings", [])
        if not isinstance(warnings, list):
            warnings = []
        saved.append({"name": name, "symbol": sym, "kind": kind, "quantity": int(quantity),
                      "average": str(average), "price": str(price) if price else None, "plan": plan,
                      "warnings": [text[:150] for text in warnings[:3] if isinstance(text, str) and text.isprintable()]})
    return {"rows": saved, "source": source, "captured": date.isoformat() if date else None,
            "expected": expected, "broker_total": str(total) if total else None}


def saved_bookmarks():
    if not DATABASE.exists():
        return {"bookmarks": []}
    with connect() as db:
        rows = db.execute("SELECT name, saved_at, holdings FROM bookmarks ORDER BY saved_at DESC, name").fetchall()
    return {"bookmarks": [{"name": name, "saved_at": saved_at, "holdings": holdings}
                          for name, saved_at, holdings in rows]}


def update(body):
    operation = body.get("action")
    name, key = name_key(body.get("name"))
    if operation == "view":
        # Only read persisted holdings. Unverified changes in the editor stay separate.
        saved = update({"action": "load", "name": name})
        source = body.get("source", saved["source"])
        result = review.analyse({**saved, "source": source, "confirmed": True}, include_comparisons=False,
                                exchange_closes=body.get("exchange_closes") is True)
        for position, entry in zip(result["rows"], saved["rows"], strict=True):
            position["saved_price"] = float(entry["price"]) if entry["price"] else None
        return {**result, "name": saved["name"], "captured": saved["captured"],
                "expected": saved.get("expected"), "broker_total": saved.get("broker_total")}
    if operation == "save":
        data = snapshot(body)
        saved_at = DC.now()
        with connect() as db:
            cursor = db.execute("""INSERT INTO bookmarks VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET name=excluded.name, saved_at=excluded.saved_at,
                holdings=excluded.holdings, snapshot=excluded.snapshot WHERE ?""",
                (key, name, saved_at, len(data["rows"]), json.dumps(data), body.get("replace") is True))
            if cursor.rowcount != 1:
                raise RuntimeError("This name already exists. Choose that bookmark to update it, or use another name.")
        return {"name": name, "saved_at": saved_at, "holdings": len(data["rows"])}
    if operation not in ("load", "delete"):
        raise ValueError("Choose save, view, load or delete.")
    with connect() as db:
        if operation == "delete":
            if db.execute("DELETE FROM bookmarks WHERE key = ?", (key,)).rowcount != 1:
                raise ValueError("That bookmark is no longer available.")
            return {"deleted": True}
        row = db.execute("SELECT name, saved_at, snapshot FROM bookmarks WHERE key = ?", (key,)).fetchone()
    if row is None:
        raise ValueError("That bookmark is no longer available.")
    return {"name": row[0], "saved_at": row[1], **json.loads(row[2])}
