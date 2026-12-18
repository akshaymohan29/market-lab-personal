"""Compare the frozen daily cache to unadjusted EQ prints on 17 Dec 2026."""
import sys
import hashlib
from pathlib import Path
import pandas as pd

root, source = map(Path,sys.argv[1:])
print(hashlib.sha256(source.read_bytes()).hexdigest())
nse=pd.read_csv(source,skipinitialspace=True)
assert set(nse.DATE1)=={'17-Dec-2026'}
eq=nse[nse.SERIES=='EQ'].set_index('SYMBOL')
assert eq.index.is_unique
rows=[]
for path in sorted(root.glob('*.pkl')):
    frame=pd.read_pickle(path)
    d=frame.loc['2026-12-17':'2026-12-17']
    if d.empty or path.stem not in eq.index:
        continue
    item={'symbol':path.stem}
    for field,column in zip(('open','high','low','close','volume'),('OPEN_PRICE','HIGH_PRICE','LOW_PRICE','CLOSE_PRICE','TTL_TRD_QNTY')):
        item[field]=round(float(d.iloc[-1][field]),2)-float(eq.loc[path.stem,column])
    rows.append(item)
delta=pd.DataFrame(rows).set_index('symbol').round(2)
delta.to_csv('nse-differences.csv')
print(len(delta),delta.ne(0).sum(), 'all exact',delta.eq(0).all(axis=1).sum())
print(delta.loc[delta.close!=0].head(10))
from lab import swing
nifty=swing.nifty_table()
changed=[]
checked=0
for sym in delta.index[(delta.volume!=0) & (delta.close==0)]:
    frame=pd.read_pickle(root/(sym+'.pkl')).loc[:'2026-12-17']
    frame=frame[frame.volume>0].copy()
    if len(frame)<261 or frame.index[-1].date().isoformat()!='2026-12-17':
        continue
    def signals():
        f=swing.features(frame,nifty)
        return {name for name,(rule,_) in swing.STRATS.items() if rule(f)[0][-1]}
    before=signals()
    frame.loc[frame.index[-1],'volume']=eq.loc[sym,'TTL_TRD_QNTY']
    after=signals()
    checked+=1
    if before!=after:
        changed.append((sym,sorted(before^after)))
print('Latest volume substitution, eligible symbols',checked,'raw signal changes',changed)
