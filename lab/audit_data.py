"""Offline snapshot inventory and causal replay. Run in a frozen copy only."""
from pathlib import Path
import pandas as pd
import numpy as np
from . import bars, swing, swing_live

def main():
    rows = []
    nifty = swing.nifty_table()
    for path in sorted(bars.ROOT.glob("*/*.pkl")):
        sym, tf = path.stem, path.parent.name
        raw = pd.read_pickle(path)
        d = bars.load(sym, tf)
        if d is None or d.empty:
            print('empty or unavailable',tf,sym,len(raw))
            continue
        prices = d[['open','high','low','close']]
        bad = (~np.isfinite(prices)).any(axis=1) | (prices <= 0).any(axis=1) | (d.high < prices.max(axis=1)) | (d.low > prices.min(axis=1))
        dates = pd.Index(d.index.date)
        daily = tf == '1d'
        missing = nifty.loc[dates.min():dates.max()].index.difference(dates) if daily else []
        rows.append(dict(symbol=sym, tf=tf, first=dates.min(), last=dates.max(), bars=len(d),
                         excluded=len(raw)-len(d), duplicates=raw.index.duplicated().sum(),
                         unsorted=int(not raw.index.is_monotonic_increasing), bad_ohlc=bad.sum(),
                         invalid_volume=((d.volume < 0) | ~np.isfinite(d.volume)).sum(),
                         zero_volume=(d.volume==0).sum(), missing_vs_nifty=len(missing),
                         large_moves=(d.close.pct_change().abs()>.35).sum()))
    report = pd.DataFrame(rows)
    report.to_csv("inventory.csv",index=False)
    print(report.groupby('tf').sum(numeric_only=True).to_string())
    print(report.groupby('tf').size())
    checks = 0
    for sym in ['IGIL','GROWW','STLTECH','SONACOMS','RELIANCE','TCS']:
        d = swing_live._daily_bars(sym)
        if d is None or len(d)<262:
            print('insufficient',sym)
            continue
        full = swing.features(d,nifty)
        for n in sorted({260,261,262,len(d)-1,max(260,len(d)//2)}):
            prefix = d.iloc[:n]
            cutoff = prefix.index[-1].date()
            f = swing.features(prefix,nifty.loc[:cutoff])
            for key, arr in f.items():
                if key not in ('n','date'):
                    np.testing.assert_allclose(arr,full[key][:n],atol=1e-10,rtol=1e-10,err_msg=f'{sym} {key}')
            truncated = {k:v[:n] if k!='n' else n for k,v in full.items()}
            assert swing_live._chart_scores(prefix,f) == swing_live._chart_scores(prefix,truncated), (sym,n)
            for rule in swing.STRATS:
                for exit_mode in swing.EXITS:
                    def fills(x):
                        return list(swing_live._replay(x,rule,exit_mode,rule==swing_live.CAND['strat']))
                    assert fills(f)==fills(truncated), (sym,n,rule,exit_mode)
                    checks+=1
    print('Prefix comparisons',checks)

if __name__ == '__main__':
    main()
