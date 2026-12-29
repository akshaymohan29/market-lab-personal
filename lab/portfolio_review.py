"""Private, read-only review of explicitly confirmed holdings and swing exit plans."""
from datetime import date
from decimal import Decimal
from statistics import mean

import numpy as np

from sm import data_control as DC
from . import bars, capital, portfolio_import, portfolio_prices, swing, swing_an, swing_live

MAX_ROWS = 100
PLAN_EXIT = "rr3_40"
STRATEGIES = (swing.PORTFOLIO_RULE[0], "Bull flag", "Pullback to 20 EMA")
EXIT_REASON = {"gap_stop": "Stop crossed at the session open", "stop": "Stop reached",
               "target": "3R target reached", "time": "40-session limit reached"}


def number(value, *, optional=False, whole=False):
    if optional and value in ("", None):
        return None
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        raise ValueError("Enter an amount with up to two decimal places.")
    parsed = portfolio_import.amount(str(value))
    if parsed is None or len(parsed) > 16:
        raise ValueError("Enter an amount with up to two decimal places.")
    result = Decimal(parsed)
    if result <= 0 or result > 1_000_000_000 or (whole and result != result.to_integral_value()):
        raise ValueError("Share quantities must be positive whole numbers." if whole else "Enter a positive amount.")
    return result


def iso(value, *, optional=False):
    if optional and value in ("", None):
        return None
    try:
        parsed = date.fromisoformat(value)
        if parsed.isoformat() != value:
            raise ValueError
        return parsed
    except (ValueError, TypeError):
        raise ValueError("Use a date in YYYY-MM-DD format.") from None


def completed(sym, as_of):
    data = swing_live._daily_bars(sym)
    if data is None:
        return None
    return data.loc[data.index.date <= as_of].sort_index()


def review_plan(plan, frame, sessions, as_of):
    def review(note):
        return {"status": "Review plan", "note": note}

    def incomplete(note):
        return {"status": "Data incomplete", "note": note}

    if not plan:
        return review("Add the original entry, fill and stop to review the holding.")
    if plan.get("at_open") is not True:
        return review("An intraday entry needs price history after the fill. This review supports entries at the session open.")
    if plan.get("confirmed") is not True:
        return review("Confirm the plan applies to all shares in this row and uses the same split-adjusted price basis as the chart.")
    try:
        entry = iso(plan.get("date"))
        fill = number(plan.get("fill"))
        stop = number(plan.get("stop"))
    except ValueError as exc:
        return review(str(exc))
    risk = swing.entry_risk(float(fill), float(stop))
    if risk is None:
        return review("The stop must be below the entry, with initial risk of at most 25% under this rule.")
    if entry > as_of:
        return incomplete("The entry session is beyond the latest expected daily close.")
    if frame is None or frame.empty or not sessions or sessions[0] > entry:
        return incomplete("Daily stock and Nifty history must cover the entry and subsequent sessions.")
    if entry not in sessions:
        return review("The recorded entry date does not match a completed Nifty session.")
    held = frame.loc[frame.index.date >= entry]
    expected = [session for session in sessions if entry <= session <= as_of]
    actual = list(held.index.date)
    if not actual or actual[0] != entry:
        return incomplete("The stock's completed entry candle is missing.")
    target = fill + 3 * (fill - stop)
    first = held.iloc[0]
    if not np.isfinite([first.open, first.high, first.low, first.close]).all():
        return incomplete("The opening candle could not be verified.")
    # Daily vendor bars can arrive as float32 approximations of tick prices.
    # Compare the recorded fill and simulated thresholds in integer paise.
    scaled = lambda value: round(value * 100)
    if not (scaled(first.low) <= scaled(fill) <= scaled(first.high)) or not (
            scaled(stop) < scaled(first.open) < scaled(target)):
        return review("The recorded opening fill or stop conflicts with the entry candle. Verify the session and price basis.")

    # Stop replay at the first missing expected session, invalid candle or large discontinuity.
    # A trigger established before a later gap is still useful evidence.
    valid = 0
    previous = None
    for k, session in enumerate(expected):
        if k >= len(actual) or actual[k] != session:
            break
        row = held.iloc[k]
        if (not np.isfinite([row.open, row.high, row.low, row.close]).all()
                or not 0 < row.low <= min(row.open, row.close) <= max(row.open, row.close) <= row.high):
            break
        if previous is not None and (abs(row.open / previous - 1) > .35 or abs(row.close / previous - 1) > .35):
            break
        previous = row.close
        valid += 1
        if valid == 40:
            break
    if not valid:
        return incomplete("The opening candle could not be verified.")
    data = held.iloc[:valid]
    features = {key: np.rint(data[column].to_numpy(dtype=float) * 100)
                for key, column in (("o", "open"), ("h", "high"), ("l", "low"), ("c", "close"))}
    features["n"] = valid
    index, mark, reason = swing.follow(features, 0, scaled(stop), PLAN_EXIT, details=True, entry_price=scaled(fill))
    evidence = {"entry": entry.isoformat(), "fill": float(fill), "stop": float(stop), "target": float(target),
                "through": data.index[index].date().isoformat(), "sessions": index + 1}
    if reason != "open":
        candle = data.iloc[index]
        ambiguous = reason == "stop" and scaled(candle.high) >= scaled(target)
        return {"status": "Exit condition met", "note": EXIT_REASON[reason] +
                (". Both levels traded that day. Simulation gives the stop priority." if ambiguous else "."),
                "reason": reason, "simulated_price": float(mark) / 100, **evidence}
    if valid < len(expected) or not expected or actual[valid - 1] != as_of:
        return {**evidence, **incomplete("A missing or stale daily candle, or a large price discontinuity, interrupts the review.")}
    return {"status": "Continue under plan", "note": "The confirmed stop, target and session limit are still active.", **evidence}


def comparisons(sym, frame, nifty):
    if frame is None or len(frame) <= 260 or nifty is None or nifty.empty:
        return []
    features = swing.features(frame, nifty)
    split = date.fromisoformat(swing_an.CUT)
    def stats(values):
        return {"trades": len(values), "avg_r": round(mean(values), 3) if values else None}
    output = []
    for rule in STRATEGIES:
        earlier, later = [], []
        for i, _, e, r, j, price, reason in swing_live._replay(
                features, rule, PLAN_EXIT, rule == STRATEGIES[0]):
            if reason in ("open", "signal"):
                continue
            result = swing_live._net_r(e, r, price)
            if features["date"][j] < split:
                earlier.append(result)
            elif features["date"][i + 1] >= split:
                later.append(result)
        output.append({"symbol": sym, "strategy": rule, "earlier": stats(earlier), "later": stats(later),
                       "limited": min(len(earlier), len(later)) < 10,
                       "through": frame.index[-1].date().isoformat()})
    return output


def analyse(body, *, include_comparisons=True, exchange_closes=False):
    if body.get("confirmed") is not True:
        raise ValueError("Confirm the extracted quantities and prices before running the review.")
    rows, source = body.get("rows"), body.get("source")
    if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_ROWS or source not in ("snapshot", "daily"):
        raise ValueError("Add 1 to 100 holdings and choose a valuation source.")
    market = DC.market_info()
    as_of = iso(market["expected_daily"])
    captured = iso(body.get("captured"), optional=True)
    if captured and captured > iso(market["now"][:10]):
        raise ValueError("The screenshot date cannot be in the future.")
    reference = completed("NIFTY", as_of)
    sessions = [] if reference is None else list(reference.index.date)
    nifty = swing.nifty_table().loc[:as_of] if include_comparisons and sessions else None
    suggestions = portfolio_import.symbol_suggestions()
    prices, missing = {}, []
    if exchange_closes and source == "daily":
        exchanges = {"BSE" if row["kind"] == "bse" else "NSE" for row in rows
                     if row["kind"] in ("equity", "fund", "bse") and row.get("symbol")}
        prices, missing = portfolio_prices.closes(as_of, exchanges)
    marks, cost_total, marked_cost = [], Decimal(0), Decimal(0)
    results, evidence, seen = [], [], set()
    for i, row in enumerate(rows, 1):
        try:
            result = _holding(row)
        except ValueError as exc:
            raise ValueError(f"Holding {i}. {exc}") from None
        name, sym, kind, quantity, average, photo_price, plan = result
        key = sym or name.casefold()
        if key in seen:
            raise ValueError(f"Holding {i} duplicates another row. Check overlapping screenshots or combine the shares and average cost.")
        seen.add(key)
        suggested = suggestions.get(portfolio_import.normal_name(name))
        conflict = bool(kind != "bse" and sym and suggested and suggested != sym)
        frame = completed(sym, as_of) if sym and not conflict and kind != "bse" else None
        latest = None if frame is None or frame.empty else frame.index[-1].date()
        price = photo_price if source == "snapshot" else (
            Decimal(str(frame.close.iloc[-1])) if latest == as_of else None)
        exchange = "BSE" if kind == "bse" else "NSE"
        quote = prices.get(exchange, {}).get(sym) if kind in ("equity", "fund", "bse") and not conflict else None
        if quote is not None:
            price, latest = Decimal(str(quote)), as_of
        cost = capital.money(quantity * average)
        value = capital.money(quantity * price) if price is not None and price.is_finite() and price > 0 else None
        cost_total += cost
        if value is not None:
            marks.append(value)
            marked_cost += cost
        if conflict:
            verdict = {"status": "Review plan", "note": f"The holding name matches {suggested} in the local catalogue. Verify the ticker."}
        elif sym and kind == "equity":
            verdict = review_plan(plan, frame, sessions, as_of)
            if include_comparisons:
                evidence.extend(comparisons(sym, frame, nifty))
        else:
            note = ("Confirm an NSE cash-equity ticker to apply a swing plan." if kind == "unknown" or not sym
                    else "Swing rules in this view apply to NSE cash equities.")
            verdict = {"status": "Review plan", "note": note}
        price_date = captured if source == "snapshot" else latest
        results.append({"name": name, "symbol": sym, "kind": kind, "quantity": int(quantity), "average": float(average),
                        "price": float(price) if value is not None else None, "cost": float(cost),
                        "value": float(value) if value is not None else None,
                        "pnl": float(value - cost) if value is not None else None,
                        "price_date": price_date.isoformat() if price_date else None, "review": verdict,
                        "price_source": exchange if quote is not None else source})
    net_value = sum(marks, Decimal(0))
    for row in results:
        row["weight"] = round(100 * row["value"] / float(net_value), 2) if row["value"] is not None and net_value else None
    return {"rows": results, "source": source, "as_of": as_of.isoformat(), "split": swing_an.CUT,
            "priced": len(marks), "value": float(net_value) if marks else None, "cost": float(cost_total),
            "pnl": float(net_value - marked_cost) if marks else None,
            "return_pct": float(capital.money((net_value - marked_cost) * 100 / marked_cost)) if marked_cost else None,
            "strategies": evidence, "missing_exchanges": missing}


def _holding(row):
    if not isinstance(row, dict):
        raise ValueError("Confirm this row.")
    name, sym = row.get("name", ""), row.get("symbol", "")
    if not isinstance(name, str) or not isinstance(sym, str) or len(name) > 100 or not (name.strip() or sym.strip()):
        raise ValueError("Enter a company name or ticker.")
    sym = sym.strip().upper()
    if sym and (not bars.valid_symbol(sym) or sym in bars.INDICES):
        raise ValueError("Use a stock or fund ticker without an exchange suffix.")
    kind = row.get("kind", "unknown")
    plan = row.get("plan") or {}
    if kind == "bse" and (len(sym) != 6 or not sym.isdigit()):
        raise ValueError("Use a six-digit BSE scrip code.")
    if kind not in ("equity", "fund", "other", "unknown", "bse") or not isinstance(plan, dict):
        raise ValueError("Confirm the instrument type and plan.")
    return (name.strip() or sym, sym, kind, number(row.get("quantity"), whole=True), number(row.get("average")),
            number(row.get("price"), optional=True), plan)
