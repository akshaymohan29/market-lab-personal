"""Historical intraday bars for the strategy lab: Yahoo 5-minute (last 60 days) and 1-hour (last 2 years)
for every Nifty 500 / F&O stock and the main indices, cached on disk. Plain polite requests, one symbol
at a time; on HTTP 429 we wait, we do not work around it."""
import csv
import io
import re
import sys
import threading
import time
import urllib.parse
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from sm import market as M          # noqa: E402
from sm import data_control as DC

ROOT = M.DATA / "bars"
SYMBOL = re.compile(r"[A-Za-z0-9&_-]{1,30}\Z")
INDICES = {"NIFTY": "^NSEI", "BANKNIFTY": "^NSEBANK", "SENSEX": "^BSESN", "FINNIFTY": "NIFTY_FIN_SERVICE.NS",
           "MIDCPNIFTY": "NIFTY_MID_SELECT.NS", "NIFTYIT": "^CNXIT", "NIFTYAUTO": "^CNXAUTO", "NIFTYPHARMA": "^CNXPHARMA",
           "NIFTYMETAL": "^CNXMETAL", "NIFTYFMCG": "^CNXFMCG", "NIFTYREALTY": "^CNXREALTY", "NIFTYENERGY": "^CNXENERGY",
           "NIFTYPSUBANK": "^CNXPSUBANK", "NIFTYINFRA": "^CNXINFRA", "NIFTYMIDCAP": "NIFTY_MIDCAP_100.NS", "INDIAVIX": "^INDIAVIX"}
RANGE = {"1m": "5d", "5m": "60d", "15m": "60d", "60m": "730d", "1d": "5y"}
_LOCKS = {}
_LOCKS_GUARD = threading.Lock()


def bar_lock(sym, tf):
    with _LOCKS_GUARD:
        return _LOCKS.setdefault((sym, tf), threading.RLock())


def completed_bars(df, tf, now=None):
    """Only candles whose session/bar close was observable at the supplied instant."""
    if df is None or df.empty:
        return df
    now = pd.Timestamp(now if now is not None else M.now_ist())
    now = now.tz_localize(M.IST) if now.tzinfo is None else now.tz_convert(M.IST)
    idx = df.index
    idx = idx.tz_localize(M.IST) if idx.tz is None else idx.tz_convert(M.IST)
    session_end = idx.normalize() + pd.Timedelta(hours=15, minutes=30)
    if tf == "1d":
        ends = session_end
    else:
        duration = {"1m": 1, "5m": 5, "15m": 15, "60m": 60}[tf]
        ends = (idx + pd.Timedelta(minutes=duration)).where(idx + pd.Timedelta(minutes=duration) <= session_end, session_end)
    return df.loc[ends <= now].copy()


def cache_needs_refresh(p, tf, fresh_hours=18, now=None):
    if not p.exists():
        return True
    now = pd.Timestamp(now if now is not None else M.now_ist())
    now = now.tz_localize(M.IST) if now.tzinfo is None else now.tz_convert(M.IST)
    saved = pd.Timestamp(p.stat().st_mtime, unit="s", tz="UTC").tz_convert(M.IST)
    if (now - saved).total_seconds() >= fresh_hours * 3600:
        return True
    if tf == "1d":
        try:
            frame = load(p.stem, tf)
            expected = DC.market_info(at=now.to_pydatetime())["expected_daily"]
            if frame is None or frame.empty or str(frame.index[-1].date()) < expected:
                return True
        except (OSError, ValueError, EOFError):
            return True
    # A pre-close snapshot is not an end-of-day cache, even after a restart.
    return tf == "1d" and saved < saved.normalize() + pd.Timedelta(hours=15, minutes=30) <= now


def valid_symbol(sym):
    return isinstance(sym, str) and SYMBOL.fullmatch(sym) is not None


def yahoo(sym):
    return INDICES.get(sym, sym + ".NS")


def universe():
    """Nifty 500 plus every F&O stock (NSE's own lists)."""
    b = M.get("https://nsearchives.nseindia.com/content/indices/ind_nifty500list.csv").decode()
    syms = {r["Symbol"] for r in csv.DictReader(io.StringIO(b))}
    try:
        q = urllib.parse.quote("SECURITIES IN F&O")
        rows = M.get_json(f"https://www.nseindia.com/api/NextApi/apiClient/marketWatchApi?functionName=getIndicesData&symbol={q}")["data"]["data"]
        syms |= {r["symbol"] for r in rows if r.get("series") == "EQ"}
    except Exception:
        pass
    return sorted(syms)


def download(sym, tf):
    y = urllib.parse.quote(yahoo(sym))
    d = M.get_json(f"https://query1.finance.yahoo.com/v8/finance/chart/{y}?interval={tf}&range={RANGE[tf]}", 30)["chart"]["result"][0]
    o = d["indicators"]["quote"][0]
    df = pd.DataFrame({k: o[k] for k in ("open", "high", "low", "close", "volume")},
                      index=pd.to_datetime(d["timestamp"], unit="s", utc=True).tz_convert(M.IST)).dropna(subset=["open", "high", "low", "close"])
    df["volume"] = df["volume"].fillna(0)
    if tf != "1d":       # regular session only
        t = df.index.hour * 60 + df.index.minute
        df = df[(t >= 555) & (t < 930)]
    return completed_bars(df[~df.index.duplicated(keep="last")], tf)


def path(sym, tf):
    if not valid_symbol(sym):
        raise ValueError("Invalid stock symbol.")
    if not isinstance(tf, str) or tf not in RANGE:
        raise ValueError("Invalid bar timeframe.")
    root = ROOT.resolve()
    p = (root / tf / f"{sym.upper()}.pkl").resolve()
    if not p.is_relative_to(root):
        raise ValueError("Bar cache path is outside the configured data directory.")
    return p


def daily_sessions(df):
    """Keep one row per IST session, preferring the newly appended download."""
    if not isinstance(df, pd.DataFrame) or not isinstance(df.index, pd.DatetimeIndex):
        raise ValueError("Daily candles require a datetime index.")
    df = df.tz_localize(M.IST) if df.index.tz is None else df.tz_convert(M.IST)
    sessions = df.index.normalize()
    if not sessions.is_unique:
        df = df.loc[~sessions.duplicated(keep="last")]
    return df if df.index.is_monotonic_increasing else df.sort_index()


def save(sym, tf, df):
    """Merge with what is already on disk so the history keeps growing day after day."""
    with bar_lock(sym, tf):
        p = path(sym, tf)
        p.parent.mkdir(parents=True, exist_ok=True)
        if tf == "1d":
            df = daily_sessions(df)
        if p.exists():
            old = load(sym, tf)
            df = pd.concat([old, df])
            df = daily_sessions(df) if tf == "1d" else df[~df.index.duplicated(keep="last")].sort_index()
        tmp = p.with_suffix(".tmp")
        completed_bars(df, tf).to_pickle(tmp)
        tmp.replace(p)


def refresh(sym, tf, force=False):
    with bar_lock(sym, tf):
        if force or cache_needs_refresh(path(sym, tf), tf):
            save(sym, tf, download(sym, tf))
    return load(sym, tf)


def load(sym, tf):
    p = path(sym, tf)
    if not p.exists():
        return None
    # A midday candle in a legacy file never becomes complete merely by aging.
    saved = pd.Timestamp(p.stat().st_mtime, unit="s", tz="UTC")
    df = pd.read_pickle(p)
    if tf == "1d":
        df = daily_sessions(df)
    return completed_bars(completed_bars(df, tf, saved), tf)


def fetch_all(syms, tfs=("5m", "60m", "1d"), fresh_hours=6, log=print):
    done = 0
    for i, s in enumerate(syms):
        if not DC.allowed(s):
            continue
        for tf in tfs:
            p = path(s, tf)
            if not cache_needs_refresh(p, tf, fresh_hours):
                continue
            for attempt in range(4):
                try:
                    save(s, tf, download(s, tf))
                    done += 1
                    break
                except Exception as e:
                    if "429" in str(e):
                        log(f"429 from Yahoo, waiting 90s ({s} {tf})")
                        time.sleep(90)
                        continue
                    log(f"skip {s} {tf}: {str(e)[:80]}")
                    break
            time.sleep(0.4)
        if i % 25 == 0:
            log(f"{i}/{len(syms)} symbols, {done} files")
    log(f"done: {done} files")


if __name__ == "__main__":
    syms = list(INDICES) + universe()
    print(len(syms), "symbols", flush=True)
    fetch_all(syms, log=lambda m: print(m, flush=True))
