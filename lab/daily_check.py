"""Check the most recent completed NSE session. Dry run unless --repair is supplied."""
import argparse
import hashlib
import io
import json
import os
import shutil
import tempfile
from collections import Counter
from datetime import date, datetime
from pathlib import Path

import numpy as np
import pandas as pd

from lab import bars
from sm import data_control as dc, market

FIELDS = ["open", "high", "low", "close", "volume"]
NSE = ["OPEN_PRICE", "HIGH_PRICE", "LOW_PRICE", "CLOSE_PRICE", "TTL_TRD_QNTY"]
MAX_CONFIRMATIONS = 5


def reference(payload, day):
    frame = pd.read_csv(io.BytesIO(payload), skipinitialspace=True)
    if frame.empty or set(frame.DATE1) != {day.strftime("%d-%b-%Y")}:
        raise ValueError("Missing or wrong NSE session")
    frame = frame[frame.SERIES.isin(["EQ", "BE", "RR"])].set_index("SYMBOL")
    if frame.empty or not frame.index.is_unique:
        raise ValueError("Missing or ambiguous NSE quotes")
    return frame[NSE + ["PREV_CLOSE"]].rename(columns=dict(zip(NSE, FIELDS))).astype(float)


def valid(row):
    o, h, l, c, v = (float(row[k]) for k in FIELDS)
    return (np.isfinite([o,h,l,c,v]).all() and 0 < l <= min(o,c)
            and max(o,c) <= h and v > 0 and v.is_integer())


def differences(row, ref):
    return [k for k in FIELDS if abs(row[k] - ref[k]) > (0 if k == "volume" else 0.0051)]


def version(path):
    st = path.stat()
    return st.st_ino, st.st_size, st.st_mtime_ns


def commit(path, frame, stamp, folder):
    """Preserve the original file and verify the staged and installed copies."""
    folder.mkdir(parents=True, exist_ok=True)
    backup = folder / path.name
    if backup.exists() or version(path) != stamp:
        raise RuntimeError("Cache changed during check")
    shutil.copy2(path, backup)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        staged = Path(tmp.name)
    try:
        frame.to_pickle(staged)
        pd.testing.assert_frame_equal(pd.read_pickle(staged), frame)
        if version(path) != stamp:
            raise RuntimeError("Cache changed during staging")
        inode = staged.stat().st_ino
        os.replace(staged, path)
        try:
            pd.testing.assert_frame_equal(pd.read_pickle(path), frame)
        except Exception:
            if path.stat().st_ino == inode:
                shutil.copy2(backup, staged)
                os.replace(staged, path)
            raise
    finally:
        staged.unlink(missing_ok=True)


def inspect(path, day, ref, repair, folder, budget):
    sym = path.stem
    if path.is_symlink() or not bars.valid_symbol(sym):
        raise ValueError("Unexpected cache path")
    stamp = version(path)
    raw = pd.read_pickle(path)
    frame = bars.daily_sessions(raw)
    if len(frame) != len(raw) or not raw.index.is_monotonic_increasing:
        return "review", "duplicate or unsorted dates"
    if not repair:
        frame = frame.loc[frame.index.date <= day]
    if frame.empty or frame.index[-1].date() > day:
        return "review", "empty or later session present"
    history = frame.loc[frame.index.date < day]
    current = frame.loc[frame.index.date == day]
    if sym not in ref.index:
        return "review", "no NSE EQ, BE or RR quote"
    quote = ref.loc[sym]
    if not valid(quote):
        return "review", "invalid NSE quote"
    if len(current):
        row = current.iloc[0]
        if datetime.fromtimestamp(path.stat().st_mtime, dc.IST) < datetime.combine(day, datetime.min.time(), dc.IST).replace(hour=15, minute=30):
            return "review", "saved before session completion"
        if valid(row):
            diff = differences(row, quote)
            if not diff:
                return "ok", ""
            detail = "; ".join(f"{k} cache={row[k]:g} NSE={quote[k]:g}" for k in diff)
            return ("volume" if diff == ["volume"] else "review"), detail
        reason = "invalid candle"
    else:
        reason = "missing candle"
    if not repair:
        return "review", reason
    saved = pd.Timestamp(path.stat().st_mtime, unit="s", tz="UTC")
    if len(bars.completed_bars(history, "1d", saved)) != len(history):
        return "review", reason + " / prior candle saved before completion"
    if (history.empty or not valid(history.iloc[-1]) or not np.isfinite(quote.PREV_CLOSE)
            or abs(history.close.iloc[-1] - quote.PREV_CLOSE) > 0.0051
            or set(frame.columns) != set(FIELDS) or not dc.allowed(sym)):
        return "review", reason + " / prior close, schema or download scope"
    if budget[0] <= 0:
        return "review", reason + " / confirmation limit"
    budget[0] -= 1
    other = bars.daily_sessions(bars.download(sym, "1d"))
    if (len(other) < 2 or other.index[-1].date() != day
            or other.index[-2].date() != history.index[-1].date()
            or not valid(other.iloc[-1]) or not valid(other.iloc[-2])
            or differences(other.iloc[-1], quote)
            or differences(other.iloc[-2], history.iloc[-1])):
        return "review", reason + " / sources disagree"
    fixed = pd.concat([history, other.iloc[-1:][frame.columns]])
    commit(path, fixed, stamp, folder / "backups")
    return "repaired", reason


def run(day, payload, repair, folder):
    ref = reference(payload, day)
    rows, budget = [], [MAX_CONFIRMATIONS]
    paths = sorted((bars.ROOT / "1d").glob("*.pkl"))
    known = {p.stem for p in paths}
    for sym in sorted(set(dc.settings()["watched"]) - known - set(bars.INDICES)):
        rows.append(dict(symbol=sym, status="review", detail="watched file missing"))
    for path in paths:
        if path.stem in bars.INDICES:
            continue
        try:
            status, detail = inspect(path, day, ref, repair, folder, budget)
        except Exception as exc:
            status, detail = "error", str(exc)[:200]
        rows.append(dict(symbol=path.stem, status=status, detail=detail))
    if not rows or not any(r["symbol"] in ref.index for r in rows):
        raise ValueError("No matching stock history")
    return dict(counts=dict(Counter(r["status"] for r in rows)), rows=rows,
                confirmations=MAX_CONFIRMATIONS-budget[0], sha256=hashlib.sha256(payload).hexdigest())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repair", action="store_true")
    parser.add_argument("--csv", type=Path, help="Offline NSE file, check only")
    parser.add_argument("--date", type=date.fromisoformat, help="Offline comparison date")
    args = parser.parse_args()
    if bool(args.csv) != bool(args.date) or args.csv and args.repair:
        parser.error("Use --csv and --date together, without --repair")
    if args.repair:
        market.holidays()
    info = dc.market_info()
    day = args.date or date.fromisoformat(info["expected_daily"])
    root = market.DATA / "reports" / "daily-check"
    folder = root / datetime.now(dc.IST).strftime("%Y%m%d-%H%M%S-%f")
    folder.mkdir(parents=True)
    report = dict(session=str(day), repair=args.repair, calendar=info["calendar_note"], run=folder.name)
    try:
        if args.repair and (info["status"] == "open" or "assumed" in info["calendar_note"] or "overdue" in info["calendar_note"]):
            raise ValueError("Repair requires closed market and fresh holiday calendar")
        url = f"https://archives.nseindia.com/products/content/sec_bhavdata_full_{day:%d%m%Y}.csv"
        payload = args.csv.read_bytes() if args.csv else market.get(url)
        report.update(run(day, payload, args.repair, folder))
        counts = report["counts"]
        code = 2 if counts.get("error") else 1 if counts.get("review") or counts.get("volume") else 0
    except Exception as exc:
        report["error"] = str(exc)[:300]
        code = 2
    report["exit_code"] = code
    out = folder / "report.json"
    out.write_text(json.dumps(report, indent=2))
    latest = folder / "latest.tmp"
    shutil.copyfile(out, latest)
    latest.replace(root / ("offline.json" if args.csv else "latest.json"))
    print(day, report.get("counts", report.get("error")), out)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
