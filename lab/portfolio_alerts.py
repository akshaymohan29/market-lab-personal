"""Daily alerts for the exit plans in a saved portfolio."""
import json
from decimal import Decimal

from sm import data_control as DC
from . import capital, portfolio_bookmarks, portfolio_review

DEFAULT_NEAR = "2"
GROUP_ORDER = {"exit": 0, "near": 1, "review": 2, "data": 3}


def _sector_values(positions):
    try:
        catalog = json.loads((DC.DATA / "classification.json").read_text())
    except (OSError, ValueError):
        return {}
    if not isinstance(catalog, dict):
        return {}
    totals = {}
    for row in positions:
        if row["kind"] != "equity":
            continue
        entry = catalog.get(row["symbol"], {})
        sector = entry.get("sector") if isinstance(entry, dict) else None
        if sector:
            totals[sector] = totals.get(sector, 0) + row["value"]
    return totals


def collect(result, near):
    alerts = []
    counts = {"exit": 0, "near": 0, "review": 0, "data": 0, "clear": 0, "other": 0}
    for row in result["rows"]:
        plan = row["review"]
        status = plan["status"]
        alert = {"name": row["name"], "symbol": row["symbol"], "note": plan["note"],
                 "date": plan.get("through")}
        if row["kind"] in ("fund", "other", "bse"):
            counts["other"] += 1
            continue
        if status == "Exit condition met":
            alert.update(kind="exit", label="Exit condition met", reason=plan["reason"],
                         entry=plan["entry"], stop=plan["stop"], target=plan["target"],
                         simulated_price=plan["simulated_price"])
        elif status == "Review plan":
            alert.update(kind="review", label="Review plan")
        elif status == "Data incomplete" or row["price"] is None or row["price_date"] != result["as_of"]:
            alert.update(kind="data", label="Data incomplete")
            if status != "Data incomplete":
                alert["note"] = "The latest expected completed close is unavailable."
        elif status == "Continue under plan":
            close = capital.money(Decimal(str(row["price"])))
            stop = Decimal(str(plan["stop"]))
            distance = close - stop
            percent = distance * 100 / stop
            if distance <= 0:
                alert.update(kind="data", label="Data incomplete",
                             note="The completed close conflicts with the plan replay. Check the daily chart.")
            elif percent <= near:
                alert.update(kind="near", label="Near your stop", entry=plan["entry"],
                             date=row["price_date"], stop=float(stop), close=float(close),
                             distance=float(capital.money(distance)), distance_pct=float(capital.money(percent)),
                             risk_to_stop=float(capital.money(distance * row["quantity"])))
                alert["note"] = "Distance from the completed close to your saved stop."
            else:
                counts["clear"] += 1
                continue
        else:
            continue
        counts[alert["kind"]] += 1
        alerts.append(alert)
    alerts.sort(key=lambda row: (GROUP_ORDER[row["kind"]], row.get("distance_pct", 0), row["name"].casefold()))
    return alerts, counts


def concentration(result):
    priced = [row for row in result["rows"] if row["value"] is not None]
    value = result["value"]
    if not priced or not value:
        return None
    largest = max(priced, key=lambda row: row["value"])
    sectors = _sector_values(priced)
    top_sector = max(sectors, key=sectors.get) if sectors else None
    return {"largest": largest["name"], "largest_weight": largest["weight"],
            "ten_pct_impact": round(largest["value"] * .1, 2),
            "sector": top_sector, "sector_weight": round(100 * sectors[top_sector] / value, 2) if top_sector else None,
            "sector_coverage": round(100 * sum(sectors.values()) / value, 2)}


def review_bookmark(name, near=DEFAULT_NEAR):
    try:
        threshold = portfolio_review.number(near)
        if threshold > 20:
            raise ValueError
    except ValueError:
        raise ValueError("Enter a stop distance from 0.01% to 20%.") from None
    saved = portfolio_bookmarks.update({"action": "load", "name": name})
    result = portfolio_review.analyse({**saved, "source": "daily", "confirmed": True}, include_comparisons=False)
    alerts, counts = collect(result, threshold)
    return {"name": saved["name"], "captured": saved["captured"], "saved_at": saved["saved_at"],
            "checked_at": DC.now(), "as_of": result["as_of"], "near": float(threshold),
            "holdings": len(result["rows"]), "priced": result["priced"],
            "alerts": alerts, "counts": counts, "concentration": concentration(result)}
