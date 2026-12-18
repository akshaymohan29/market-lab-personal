"""Summarize cached intraday trade logs and the index ORB simulation."""
import json
from datetime import datetime

import numpy as np
import pandas as pd

from . import bars as B
from .engine import MAX_COST_R, cost_frac
from .strategies import STRATEGIES

OUT = B.ROOT.parent / "lab_summary.json"
TRADABLE = ["NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY", "SENSEX"]      # indices with futures
CANDIDATE = {"strat": "ORB 15m", "trend": "I", "exit": "rr3",
             "label": "Index ORB 15m · intraday trend · 3R target",
             "rules": ["Nifty / Bank Nifty / Fin Nifty / Midcap Select / Sensex only (futures)",
                       "Opening range = first 15 minutes (09:15–09:30)",
                       "Long: a 5-min candle CLOSES above the range high while price is above VWAP and EMA21 > EMA50; short = mirror",
                       "Enter at the next candle's open; stop = middle of the opening range; target = 3 × risk",
                       "Skip if the stop is too tight (cost would be over 0.2R); one trade per index per side per day",
                       "No new entries after 14:30. Remaining trades square off by 15:15"]}


def stats(net):
    net = np.asarray(net, float)
    if not len(net):
        return {"n": 0}
    pos, neg = net[net > 0].sum(), -net[net < 0].sum()
    return {"n": int(len(net)), "win": round(float((net > 0).mean() * 100), 1), "avgR": round(float(net.mean()), 3),
            "PF": round(float(pos / neg), 2) if neg else None, "totR": round(float(net.sum()), 1)}


def per_strategy(t):
    t = t.copy()
    t["yr"] = pd.to_datetime(t.ts, unit="s").dt.year
    raw = t[t.trend == "DI"]
    raw = raw[raw.cost_r <= MAX_COST_R]
    fixed = raw[raw.mins <= 795]
    out = {}
    for s in STRATEGIES:
        a, b = raw[raw.strat == s], fixed[fixed.strat == s]
        out[s] = {"raw": {**stats(a.rr2 - a.cost_r), "gross": round(float(a.rr2.mean()), 3) if len(a) else None,
                          "cost": round(float(a.cost_r.mean()), 3) if len(a) else None},
                  "fixed": {**stats(b.trail - b.cost_r), "gross": round(float(b.trail.mean()), 3) if len(b) else None,
                            "cost": round(float(b.cost_r.mean()), 3) if len(b) else None,
                            "years": {int(k): round(float(v), 3) for k, v in (b.trail - b.cost_r).groupby(b.yr).mean().items()}}}
    return out


def candidate_curve(t):
    c = CANDIDATE
    g = t[(t.strat == c["strat"]) & (t.trend == c["trend"])]
    g = g[(g.cost_r <= MAX_COST_R) & g.sym.isin(TRADABLE)].sort_values("ts")
    net = g[c["exit"]] - g.cost_r
    day = pd.to_datetime(g.ts, unit="s").dt.tz_localize("UTC").dt.tz_convert("Asia/Kolkata").dt.date
    d = net.groupby(day.values).sum()
    eq = d.cumsum()
    yrs = net.groupby(pd.to_datetime(g.ts, unit="s").dt.year.values).agg(["sum", "count", "mean"])
    return {"stats": stats(net), "gross": round(float(g[c["exit"]].mean()), 3) if len(g) else None,
            "cost": round(float(g.cost_r.mean()), 3) if len(g) else None,
            "curve": [[str(k), round(float(v), 2)] for k, v in eq.items()],
            "maxDD_R": round(float((eq.cummax().clip(lower=0) - eq).max()), 1) if len(eq) else 0,
            "years": {int(k): {"R": round(float(r["sum"]), 1), "n": int(r["count"]), "avgR": round(float(r["mean"]), 3)} for k, r in yrs.iterrows()}}


def build():
    t60 = pd.read_pickle(B.ROOT.parent / "trades_60m.pkl")
    t5 = pd.read_pickle(B.ROOT.parent / "trades_5m.pkl")
    def date(ts):
        return str(pd.to_datetime(ts, unit="s", utc=True).tz_convert("Asia/Kolkata").date()) if pd.notna(ts) else None

    m5 = candidate_curve(t5)
    n = m5["stats"]["n"]
    verdict = (f"The cached 5-minute index ORB simulation averaged {m5['stats']['avgR']:+.3f}R net over {n:,} trades."
               if n else "The cached 5-minute trade log contains no qualifying index ORB trades.")
    out = {"built": datetime.now().isoformat(timespec="minutes"),
           "data": {"symbols_5m": int(t5.sym.nunique()), "symbols_60m": int(t60.sym.nunique()),
                    "trades_5m": int(len(t5)), "trades_60m": int(len(t60)),
                    "from_5m": date(t5.ts.min()), "from_60m": date(t60.ts.min()),
                    "to": date(t5.ts.max()), "to_60m": date(t60.ts.max()), "strategies": len(STRATEGIES)},
           "costs": {"stock_pct": round(cost_frac("RELIANCE") * 100, 3), "index_pct": round(cost_frac("NIFTY") * 100, 3)},
           "strategies": {"h60": per_strategy(t60), "m5": per_strategy(t5)},
           "strategy_variants": {"raw": "2R target through the engine entry window", "fixed": "Trailing stop with entries through 13:15",
                                 "max_cost_r": MAX_COST_R},
           "candidate": {**CANDIDATE, "h60": candidate_curve(t60), "m5": m5},
           "findings": [["Execution assumptions", "The curves sum net R across simulated trades. The paper journal contains retrospective simulations."]],
           "verdict": verdict}
    OUT.write_text(json.dumps(out, allow_nan=False))
    return out


if __name__ == "__main__":
    o = build()
    print(json.dumps(o["candidate"]["h60"]["years"]), o["candidate"]["h60"]["stats"], o["candidate"]["m5"]["stats"])
