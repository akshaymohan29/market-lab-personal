import pandas as pd

from . import swing as S

CUT = "2024-07-01"


def ew_index():
    from . import swing_pf as P
    _, close = P.panels()
    return (1 + P.equal_weight_returns(close)).cumprod(), close


def table(t, ew, cut=CUT):
    """Summarize realized trades. Training uses only outcomes known before the cutoff."""
    t = S.realized(t).copy()
    t["d_in"] = pd.to_datetime(t.d_in)
    t["d_out"] = pd.to_datetime(t.d_out)
    e = pd.Series(ew.values, index=pd.to_datetime(ew.index))
    # benchmark: equal-weight universe from entry open (~prev close) to exit
    t["bench"] = (e.reindex(t.d_out, method="ffill").values / e.reindex(t.d_in - pd.Timedelta(days=1), method="ffill").values - 1) * 100
    t["excess"] = t.net - t.bench
    t["yr"] = t.d_in.dt.year
    c = pd.Timestamp(cut)
    g = t.groupby(["strat", "exit"])
    train = t[t.d_out < c].groupby(["strat", "exit"])
    test = t[t.d_in >= c].groupby(["strat", "exit"])
    out = pd.DataFrame({"n": g.size(), "win%": g.net.apply(lambda x: (x > 0).mean() * 100).round(1), "net%": g.net.mean().round(2),
                        "R": g.R.mean().round(3), "days": g.days.mean().round(1), "excess%": g.excess.mean().round(2),
                        "IS_n": train.size().reindex(g.size().index, fill_value=0),
                        "IS_net": train.net.mean(), "IS_exc": train.excess.mean(),
                        "OOS_n": test.size().reindex(g.size().index, fill_value=0),
                        "OOS_net": test.net.mean().round(2), "OOS_exc": test.excess.mean().round(2)})
    yrs = t.groupby(["strat", "exit", "yr"]).net.mean().unstack().round(2)
    out["yrs+"] = (yrs > 0).sum(axis=1)
    return out.join(yrs), t
