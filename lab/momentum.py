"""Long-only monthly momentum experiment. Local completed bars, no order API."""
import json
import threading
from decimal import Decimal
from pickle import UnpicklingError

import numpy as np
import pandas as pd

from sm import data_control as DC
from . import bars as B, capital

INITIAL = 100_000
SLOTS = 10
EXTRA = Decimal("52")  # Additional fixed round-trip cost over the chart tariff.
LOCK = threading.Lock()
ACCOUNT = B.ROOT.parent / "momentum-paper.json"


def panels():
    """Align to Nifty's IST trading dates. Never forward-fill a missing quote."""
    def read(symbol):
        df = B.load(symbol, "1d")
        if df is None or df.empty:
            raise ValueError(f"Missing {symbol} daily candles.")
        dates = df.index
        if dates.tz is not None:
            dates = dates.tz_convert("Asia/Kolkata").tz_localize(None)
        df = df.set_axis(dates.normalize()).sort_index()
        df = df.loc[~df.index.duplicated(keep="last")]
        return df[["open", "close", "volume"]].astype(float)

    nifty = read("NIFTY").close
    if len(nifty) < 254 or not (np.isfinite(nifty) & (nifty > 0)).all():
        raise ValueError("Need at least 254 valid Nifty daily closes.")
    opens, closes, skipped = {}, {}, []
    for path in sorted((B.ROOT / "1d").glob("*.pkl")):
        sym = path.stem
        if sym in B.INDICES or not B.valid_symbol(sym):
            continue
        try:
            df = read(sym)
        except (OSError, EOFError, UnpicklingError, ValueError, KeyError, TypeError, AttributeError):
            skipped.append(sym)
            continue
        opens[sym] = df.open.where(np.isfinite(df.open) & (df.open > 0) & (df.volume > 0))
        closes[sym] = df.close.where(np.isfinite(df.close) & (df.close > 0) & (df.volume > 0))
    if len(closes) < SLOTS:
        raise ValueError("Need at least ten daily stock histories. Check Data & Downloads.")
    return nifty, pd.DataFrame(opens, index=nifty.index), pd.DataFrame(closes, index=nifty.index), skipped


def picks(nifty, closes, i):
    """Rank on the first completed session of a month, using no later data."""
    if i < 252:
        raise ValueError("Momentum needs 253 completed sessions.")
    # Require observed endpoints and at most two missing sessions inside the
    # year. Omit both returns adjacent to a missing close from volatility.
    if nifty.iloc[i] <= nifty.iloc[i-199:i+1].mean():
        return []
    prices = closes.iloc[i-252:i+1].dropna(axis=1, thresh=251)
    prices = prices.loc[:, prices.iloc[[0, -127, -1]].notna().all()]
    changes = prices.pct_change(fill_method=None).iloc[1:]
    vol = changes.std()
    valid = (vol > 0) & (prices.ffill().pct_change(fill_method=None).abs().max() <= .35)
    if valid.sum() < SLOTS:
        raise ValueError(f"Too few complete stock histories on {nifty.index[i].date()}.")
    prices = prices.loc[:, valid]
    score = ((prices.iloc[-1] / prices.iloc[-127] - 1)
             + (prices.iloc[-1] / prices.iloc[0] - 1)) / vol[valid]
    return score[score > 0].sort_index().sort_values(ascending=False, kind="stable").head(SLOTS).index.tolist()


def account():
    return dict(cash=INITIAL, equity=INITIAL, holdings={}, pending=None, fills=[], as_of=None,
                marks={}, carried=0, delayed=0, skipped_buys=0)


def step(book, nifty, opens, closes, i, *, decide=True, slip=0):
    """Process yesterday's plan before marking today and making new decisions."""
    date = str(nifty.index[i].date())
    cash = Decimal(str(book["cash"]))
    held = book["holdings"]
    pending = book["pending"]
    if pending:
        target = pending["symbols"]
        selling = pending["stage"] == "sell"
        symbols = [s for s in held if s not in target] if selling else [s for s in target if s not in held]
        budget = min(Decimal(str(pending["budget"])), cash / max(1, len(symbols)))
        for sym in symbols:
            price = opens.iloc[i].get(sym)
            if price is None or not np.isfinite(price):
                if selling:
                    book["delayed"] += 1
                else:
                    book["skipped_buys"] += 1
                continue
            price = Decimal(str(price)) * (1 + Decimal(str(-slip if selling else slip)))
            if selling:
                qty = held.pop(sym)
                book["marks"].pop(sym)
                cash += capital.money(price * qty)
            else:
                qty, debit = capital.position(max(Decimal(0), budget - EXTRA), price)
                if not qty:
                    continue
                cash -= debit + EXTRA
                held[sym] = qty
                book["marks"][sym] = float(price)
            book["fills"].append(dict(date=date, symbol=sym, side=pending["stage"], qty=qty,
                                      price=float(capital.money(price)), signal=pending["signal"]))
        if selling and any(sym not in target for sym in held):
            pending["stage"] = "sell"
        elif selling and any(sym not in held for sym in target):
            pending["stage"] = "buy"
        else:
            book["pending"] = None
    equity = cash
    book["stale"] = []
    for sym, qty in held.items():
        price = closes.iloc[i].get(sym)
        if price is None or not np.isfinite(price):
            price = book["marks"][sym]
            book["stale"].append(sym)
            book["carried"] += 1
        else:
            book["marks"][sym] = float(price)
        equity += capital.money(Decimal(str(price)) * qty)
    book.update(cash=float(cash), equity=float(equity), as_of=date)
    if decide and nifty.index[i].month != nifty.index[i-1].month:
        target = picks(nifty, closes, i)
        book["decision"] = dict(date=date, symbols=target)
        book["pending"] = None
        if set(target) != set(held):
            book["pending"] = dict(signal=date, symbols=target, stage="sell", budget=float(equity / SLOTS))


def replay(nifty, opens, closes, *, slip=0):
    book = account()
    months = []
    peak, drawdown = INITIAL, 0
    for i in range(252, len(nifty)):
        day = nifty.index[i]
        if day.year < 2023:
            continue
        if day.month != nifty.index[i-1].month:
            months.append(dict(month=day.strftime("%Y-%m"), start=book["equity"], index=nifty.iloc[i-1]))
        if not months:
            continue
        step(book, nifty, opens, closes, i, slip=slip)
        peak = max(peak, book["equity"])
        drawdown = min(drawdown, book["equity"] / peak - 1)
        row = months[-1]
        row["pnl"] = round(book["equity"] - row["start"], 2)
        row["pct"] = round(row["pnl"] / row["start"] * 100, 2)
        row["nifty"] = round((nifty.iloc[i] / row["index"] - 1) * 100, 2)
    if not months:
        raise ValueError("No eligible monthly decisions in the cached history.")
    # Require evidence of the following month before counting a full month.
    full = months[:-1]
    return dict(as_of=book["as_of"], equity=book["equity"], drawdown=round(drawdown * 100, 2),
                benchmark=round(INITIAL * nifty.iloc[-1] / months[0]["index"], 2),
                months=months, hits=sum(m["pnl"] >= 20000 for m in full),
                pct_hits=sum(round(m["pnl"] * 100) * 5 >= round(m["start"] * 100) for m in full),
                losses=sum(m["pnl"] < 0 for m in full), fills=len(book["fills"]),
                carried=book["carried"], delayed=book["delayed"], skipped_buys=book["skipped_buys"])


def saved():
    if not ACCOUNT.exists():
        return None
    return json.loads(ACCOUNT.read_text())


def update(*, start=False):
    """Advance an opt-in paper account. Never invent decisions during downtime."""
    with LOCK:
        book = saved()
        if book is None and not start:
            return None
        expected = DC.market_info()["expected_daily"]
        if book and book["as_of"] == expected:
            return book
        nifty, opens, closes, _ = panels()
        if str(nifty.index[-1].date()) != expected:
            raise ValueError(f"Paper paused. Refresh Nifty through {expected}.")
        if book is None:
            book = account()
            book.update(started=expected, as_of=expected)
        else:
            last = nifty.index.get_indexer([pd.Timestamp(book["as_of"])])[0]
            if last < 0:
                raise ValueError("Paper paused. Last recorded session is missing from Nifty history.")
            for i in range(last + 1, len(nifty)):
                current = i == len(nifty) - 1
                if current and nifty.index[i].month != nifty.index[i-1].month:
                    now = B.M.now_ist()
                    current = str(now.date()) == expected or (now.hour, now.minute) < (9, 15)
                if current and (book["pending"] or nifty.index[i].month != nifty.index[i-1].month):
                    if closes.iloc[i].notna().mean() < .9:
                        raise ValueError("Paper paused. Refresh daily prices for at least 90% of cached stocks.")
                step(book, nifty, opens, closes, i, decide=current)
        ACCOUNT.parent.mkdir(parents=True, exist_ok=True)
        tmp = ACCOUNT.with_suffix(".tmp")
        tmp.write_text(json.dumps(book, allow_nan=False))
        tmp.replace(ACCOUNT)
        return book


def report():
    nifty, opens, closes, skipped = panels()
    return {**replay(nifty, opens, closes), "expected": DC.market_info()["expected_daily"],
            "stocks": len(closes.columns), "skipped": skipped, "paper": saved()}
