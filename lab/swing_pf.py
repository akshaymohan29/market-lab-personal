"""Portfolio simulation for swing systems: Rs 10 lakh, at most K positions of equal size, signals taken in order
of relative strength when a slot is free, marked to market every day on closing prices, delivery costs on
every round trip. Benchmarks: Nifty 50 and the equal-weight universe (same survivorship bias as the tests)."""
from decimal import Decimal

import numpy as np
import pandas as pd

from . import bars as B
from . import capital as accounting
from . import swing as S


def panels():
    O, C = {}, {}
    for p in sorted((B.ROOT / "1d").glob("*.pkl")):
        if p.stem in B.INDICES:
            continue
        d = B.load(p.stem, "1d")
        if d is None:
            continue
        d = d[d.volume > 0]
        d = d[~d.index.duplicated(keep="last")]
        idx = [x.date() for x in d.index]
        O[p.stem] = pd.Series(d.open.values, index=idx)
        C[p.stem] = pd.Series(d.close.values, index=idx)
    return pd.DataFrame(O).sort_index(), pd.DataFrame(C).sort_index()


def simulate(trades, O, C, k=10, capital=1_000_000, start=None, mkt=None):
    """trades: rows with sym, d_in, d_out, gross (entry at d_in open, exit price implied by gross)."""
    t = trades.sort_values(["d_in", "rs63", "sym"], ascending=[True, False, True])
    if start is not None:
        t = t[pd.to_datetime(t.d_in) >= pd.Timestamp(start)]
    by_day = {d: g for d, g in t.groupby("d_in")}
    dates = [d for d in C.index if (start is None or pd.Timestamp(d) >= pd.Timestamp(start))]
    cash, pos, marks, eq, log = accounting.money(Decimal(str(capital))), {}, {}, [], []
    debits = {}
    O = O.reindex(index=dates, columns=C.columns)
    for d in dates:
        # Revalue overnight holdings at the open. Carry the last mark if an open is missing.
        for sym in pos:
            px = O.at[d, sym]
            if np.isfinite(px) and px > 0:
                marks[sym] = Decimal(str(px))
        if d in by_day and (mkt is None or mkt.get(d, True)):
            value = cash + sum(accounting.money(p["sh"] * marks[s]) for s, p in pos.items())
            for _, r in by_day[d].iterrows():
                if len(pos) >= k or r.sym in pos:
                    continue
                e = O.at[d, r.sym] if r.sym in O.columns else np.nan
                if not np.isfinite(e) or e <= 0:
                    continue
                entry = Decimal(str(e))
                sh, debit = accounting.position(min(value / k, cash), entry)
                if not sh:
                    continue
                cash -= debit
                marks[r.sym] = entry
                pos[r.sym] = {"sym": r.sym, "sh": sh, "entry": e, "d_in": d, "d_out": r.d_out,
                              "gross": r.gross, "strat": r.strat, "reason": r.get("reason")}
                debits[r.sym] = debit
        # All morning orders compete for the cash and slots available before today's exits.
        for sym in list(pos):
            p = pos[sym]
            if p["reason"] != "open" and p["d_out"] <= d:
                exit_price = Decimal(str(p["entry"])) * (1 + Decimal(str(p["gross"])) / 100)
                credit = accounting.money(p["sh"] * exit_price)
                cash += credit
                log.append({**p, "pnl": float(credit - debits.pop(sym))})
                del pos[sym], marks[sym]
            else:
                px = C.at[d, sym]
                if np.isfinite(px) and px > 0:
                    marks[sym] = Decimal(str(px))
        mtm = cash + sum(accounting.money(p["sh"] * marks[s]) for s, p in pos.items())
        eq.append((d, float(mtm)))
    e = pd.Series(dict(eq), dtype=float)
    e.attrs["initial_equity"] = capital
    return e, pd.DataFrame(log)


def metrics(e, initial_equity=None):
    e = e.dropna()
    if e.empty:
        return {"CAGR%": None, "maxDD%": None, "Sharpe": None, "years%": {}}
    if initial_equity is None:
        initial_equity = e.attrs.get("initial_equity", e.iloc[0])
    yrs = (pd.Timestamp(e.index[-1]) - pd.Timestamp(e.index[0])).days / 365.25
    r = e / e.shift(1, fill_value=initial_equity) - 1
    dd = (e / e.cummax().clip(lower=initial_equity) - 1).min() * 100
    year_ends = e.groupby(pd.to_datetime(e.index).year).last()
    year_returns = year_ends / year_ends.shift(1, fill_value=initial_equity) - 1
    return {"CAGR%": round(((e.iloc[-1] / initial_equity) ** (1 / yrs) - 1) * 100, 1) if yrs > 0 else None,
            "maxDD%": round(dd, 1), "Sharpe": round(r.mean() / r.std() * np.sqrt(252), 2) if r.std() > 0 else 0,
            "years%": {int(y): round(ret * 100, 1) for y, ret in year_returns.items()}}


def equal_weight_returns(C):
    r = C.pct_change(fill_method=None)
    return r.where(r.abs() < 0.35).mean(axis=1).fillna(0)


def bench(C, start):
    n = B.load("NIFTY", "1d").close
    n = pd.Series(n.values, index=[x.date() for x in n.index])
    dates = C.index[pd.to_datetime(C.index) >= pd.Timestamp(start)]
    prior = n[pd.to_datetime(n.index) < pd.Timestamp(start)]
    base = prior.iloc[-1] if len(prior) else n.iloc[0]
    nifty = n.reindex(dates, method="ffill") / base * 1e6
    equal_weight = (1 + equal_weight_returns(C).loc[dates]).cumprod() * 1e6
    nifty.attrs["initial_equity"] = equal_weight.attrs["initial_equity"] = 1e6
    return nifty, equal_weight


def momentum(C, start, top=20, every=21, regime=True):
    """Classic cross-sectional momentum: each month hold the top N by 6-month return (skipping the last week),
    only while Nifty is above its 200-day average; costs on every change."""
    n = B.load("NIFTY", "1d").close
    n = pd.Series(n.values, index=[x.date() for x in n.index])
    up = (n > n.rolling(200).mean()).reindex(C.index).ffill().fillna(False)
    R = C.pct_change(fill_method=None)
    R = R.where(R.abs() < 0.35)
    score = C.shift(5) / C.shift(126) - 1
    dates = [d for d in C.index if pd.Timestamp(d) >= pd.Timestamp(start)]
    hold, val, out = [], 1e6, []
    for i, d in enumerate(dates):
        if i:
            val *= 1 + (R.loc[d, hold].mean() if hold else 0)
        if i % every == 0:
            new = list(score.loc[d].dropna().sort_values(ascending=False).index[:top]) if (up.get(d, True) or not regime) else []
            changed = len(set(new) ^ set(hold)) / max(top, 1) / 2 if (new or hold) else 0
            val *= 1 - changed * S.COST
            hold = new
        out.append((d, val))
    e = pd.Series(dict(out))
    e.attrs["initial_equity"] = 1e6
    return e
