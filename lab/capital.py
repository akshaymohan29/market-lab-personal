"""Cash accounting for a single stock's sequential swing chart fills."""
import re
from decimal import Decimal, ROUND_HALF_UP

from . import swing

PAISA = Decimal("0.01")
VARIABLE = Decimal(str(swing.VARIABLE_COST))
FIXED = Decimal(str(swing.FIXED_COST))


def parse_amount(value):
    if not re.fullmatch(r"[0-9]{1,12}(?:\.[0-9]{1,2})?", str(value)) or Decimal(str(value)) <= 0:
        raise ValueError("Enter a positive rupee amount with up to 12 digits and two decimal places.")
    return Decimal(str(value))


def money(value):
    return value.quantize(PAISA, rounding=ROUND_HALF_UP)


def position(cash, price):
    """Reserve both sides of the modelled costs using only the entry price."""
    def debit(qty):
        principal = price * qty
        return money(principal) + money(principal * VARIABLE + FIXED)

    # Largest whole quantity affordable after rounding the two cash debits.
    lo, hi = 0, int(cash // price) + 1
    while hi - lo > 1:
        mid = (hi + lo) // 2
        if debit(mid) <= cash:
            lo = mid
        else:
            hi = mid
    return (lo, debit(lo)) if lo else (0, Decimal(0))


def replay(initial, fills, *, mode="compound"):
    """Use exact chart fills before display rounding. A final mark never funds an entry."""
    if mode not in ("compound", "fixed"):
        raise ValueError("Choose compound or fixed sizing.")
    cash = initial
    added = Decimal(0)
    first = last = open_pnl = None
    closed = skipped = 0
    for start, end, entry, exit_price, is_open in fills:
        buy, sell = Decimal(str(entry)), Decimal(str(exit_price))
        if (not buy.is_finite() or not sell.is_finite() or min(buy, sell) <= 0
                or end < start or (last is not None and start <= last) or open_pnl is not None):
            raise ValueError("Cannot calculate from invalid or overlapping trades.")
        last = end
        qty, debit = position(initial if mode == "fixed" else cash, buy)
        if not qty:
            skipped += 1
            continue
        first = first or start
        # Fixed sizing can require fresh money after losses. Only fund the
        # actual shortfall for whole shares and costs, never count it as P&L.
        if debit > cash:
            added += debit - cash
            cash = debit
        pnl = money(sell * qty) - debit
        if is_open:
            open_pnl = pnl
        else:
            cash += pnl
            closed += 1
    value = cash + (open_pnl or 0)
    contributed = initial + added
    return {"initial": float(initial), "mode": mode, "added": float(added),
            "first_entry": first, "closed": closed, "skipped": skipped,
            "closed_pnl": float(cash - contributed), "open_pnl": float(open_pnl) if open_pnl is not None else None,
            "value": float(value), "pnl": float(value - contributed),
            "return_pct": float(money((value - contributed) * 100 / contributed))}
