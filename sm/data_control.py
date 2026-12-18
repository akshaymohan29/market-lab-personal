"""Download preferences and observable data freshness for the local dashboard."""
import copy
import json
import re
import threading
from collections import deque
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import unquote, urlparse
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")
DATA = Path(__file__).resolve().parent.parent / "data"
SETTINGS = DATA / "download_settings.json"
LOCK = threading.RLock()
STARTED = datetime.now(IST).isoformat()
CORE = {"NIFTY", "BANKNIFTY", "SENSEX", "^NSEI", "^NSEBANK", "^BSESN"}
TIMEFRAMES = {"1m": 1, "5m": 5, "15m": 15, "60m": 60, "1d": 375}
LIVE_DELAY_TARGET = 120
_settings = None
_revision = 0
_jobs = {}
_active = {}
_recent = deque(maxlen=40)
_series = {}
_counts = {"success": 0, "failed": 0}
_request_id = 0
_refresh = {"state": "idle", "completed": 0, "total": 0, "errors": 0}
_updates = deque(maxlen=100)
_update_sequence = 0

for _key, _label in (("startup", "Application startup"), ("classification", "Company classifications"),
                     ("history", "Sector Map daily history"), ("levels", "Smart Money daily levels"),
                     ("radar", "Swing radar and daily candles"), ("quotes", "Smart Money quotes and index data")):
    _jobs[_key] = {"key": _key, "label": _label, "state": "idle", "total": 0, "completed": 0,
                   "errors": 0, "current": None, "error": None, "last_success": None, "message": "Waiting to start"}


def now():
    return datetime.now(IST).isoformat(timespec="seconds")


def settings():
    global _settings
    with LOCK:
        if _settings is None:
            try:
                _settings = validate_settings(json.loads(SETTINGS.read_text()))
            except FileNotFoundError:
                _settings = {"mode": "all", "watched": []}
            except (OSError, ValueError, TypeError) as exc:
                _settings = {"mode": "watched", "watched": [], "error": "Download settings could not be read. Broad downloads are paused until settings are saved. " + str(exc)[:160]}
        return copy.deepcopy(_settings)


def validate_symbol(sym):
    if not isinstance(sym, str) or not re.fullmatch(r"[A-Za-z0-9&_\-]{1,30}", sym):
        raise ValueError("Enter an NSE symbol such as RELIANCE or NIFTY.")
    return sym.upper()


def validate_settings(value):
    if not isinstance(value, dict) or value.get("mode") not in ("all", "watched"):
        raise ValueError("Download mode must be all or watched.")
    watched = value.get("watched")
    if not isinstance(watched, list) or len(watched) > 50:
        raise ValueError("Choose up to 50 watched symbols.")
    return {"mode": value["mode"], "watched": list(dict.fromkeys(validate_symbol(s) for s in watched))}


def save_settings(value):
    global _settings, _revision
    value = validate_settings(value)
    with LOCK:
        SETTINGS.parent.mkdir(parents=True, exist_ok=True)
        tmp = SETTINGS.with_suffix(".tmp")
        tmp.write_text(json.dumps(value))
        tmp.replace(SETTINGS)
        _settings = value
        _revision += 1
    return settings()


def revision():
    with LOCK:
        return _revision


def set_total(key, total):
    with LOCK:
        _jobs[key]["total"] = total


def set_current(key, current):
    with LOCK:
        _jobs[key]["current"] = current


def allowed(sym):
    pref = settings()
    return pref["mode"] == "all" or sym in pref["watched"] or sym in CORE or sym.startswith("IDX:")


def selected(symbols):
    return [s for s in symbols if allowed(s)]


def begin(key, label, total=0, message=""):
    with LOCK:
        last = _jobs.get(key, {}).get("last_success")
        _jobs[key] = {"key": key, "label": label, "state": "running", "total": total,
                      "completed": 0, "errors": 0, "current": None, "error": None,
                      "started_at": now(), "finished_at": None, "last_success": last, "message": message}


def advance(key, current=None, error=None):
    with LOCK:
        job = _jobs[key]
        job["completed"] += 1
        job["current"] = current
        if error:
            job["errors"] += 1
            job["error"] = str(error)[:250]


def finish(key, error=None, message=None):
    with LOCK:
        job = _jobs[key]
        if error:
            job["errors"] += 1
            job["error"] = str(error)[:250]
        job["state"] = "partial" if job["errors"] else "complete"
        job["finished_at"] = now()
        if not job["errors"]:
            job["last_success"] = job["finished_at"]
        if message is not None:
            job["message"] = message


@contextmanager
def request(url):
    global _request_id
    parsed = urlparse(url)
    label = unquote(parsed.netloc + parsed.path)[:160]
    with LOCK:
        _request_id += 1
        key = _request_id
        item = {"label": label, "started_at": now(), "state": "running"}
        _active[key] = item
    try:
        yield
    except Exception as exc:
        with LOCK:
            item.update(state="error", error=str(exc)[:250])
            _counts["failed"] += 1
        raise
    else:
        with LOCK:
            item["state"] = "complete"
            _counts["success"] += 1
    finally:
        with LOCK:
            item["finished_at"] = now()
            _recent.appendleft(item)
            _active.pop(key, None)


def market_info(at=None):
    """Use the cached holiday calendar so status reads never trigger downloads."""
    at = at or datetime.now(IST)
    holidays = set()
    try:
        calendar = json.loads((DATA / "holidays.json").read_text())
        holidays = set(calendar["days"])
        fresh = datetime.fromtimestamp(calendar["fetched"], IST)
        note = "Cached NSE calendar, checked " + fresh.strftime("%d %b %Y")
        if (at - fresh).days >= 7:
            note += "; refresh overdue"
    except (OSError, ValueError, KeyError, TypeError):
        note = "Holiday calendar unavailable; weekday schedule assumed"
    def trading(day):
        return day.weekday() < 5 and day.isoformat() not in holidays
    session = at.date()
    while not trading(session):
        session -= timedelta(days=1)
    mins = at.hour * 60 + at.minute
    expected = session
    if session == at.date() and mins < 930:
        expected -= timedelta(days=1)
        while not trading(expected):
            expected -= timedelta(days=1)
    is_day = trading(at.date())
    status = "open" if is_day and 555 <= mins < 930 else "closed"
    reason = "Weekend" if at.weekday() >= 5 else "NSE holiday" if not is_day else "Trading hours" if status == "open" else "Outside trading hours"
    return {"now": at.isoformat(), "status": status, "reason": reason, "session": session.isoformat(),
            "expected_daily": expected.isoformat(), "calendar_note": note}


def describe(sym, tf, df, kind, source, updated_at=None, error=None, quote_time=None):
    import pandas as pd
    from lab import bars as B
    info = market_info()
    row = {"sym": sym, "tf": tf, "kind": kind, "source": source, "updated_at": updated_at,
           "rows": 0, "latest_bar": None, "latest_completed": None, "completed_through": None,
           "status": "missing", "error": str(error) if error else None}
    if df is None or df.empty:
        row["message"] = "No saved candles for this symbol and timeframe."
        if error:
            row["status"] = "error"
        return row
    completed = B.completed_bars(df, tf)
    row.update(rows=len(df), latest_bar=pd.Timestamp(df.index[-1]).isoformat(),
               latest_completed=pd.Timestamp(completed.index[-1]).isoformat() if len(completed) else None)
    if row["latest_completed"]:
        start = pd.Timestamp(row["latest_completed"])
        start = start.tz_localize(IST) if start.tzinfo is None else start.tz_convert(IST)
        close = start.normalize() + pd.Timedelta(hours=15, minutes=30)
        end = close if tf == "1d" else min(close, start + pd.Timedelta(minutes=TIMEFRAMES[tf]))
        row["completed_through"] = end.isoformat()
    row["status"] = current_status(row["latest_completed"], tf, info)
    row["message"] = ("Daily times label the session open; completed candles include the session through 15:30 IST."
                      if tf == "1d" else "Candle times label the start of each interval. A short final interval ends at 15:30 IST.")
    if row["status"] == "stale":
        row["message"] += " Latest completed data is behind the expected session or interval."
    set_quote_age(row, quote_time, info)
    return row


def current_status(latest, tf, info):
    import pandas as pd
    if not latest:
        return "stale"
    latest = pd.Timestamp(latest)
    latest = latest.tz_localize(IST) if latest.tzinfo is None else latest.tz_convert(IST)
    if tf == "1d":
        return "current" if latest.date().isoformat() >= info["expected_daily"] else "stale"
    if info["status"] == "open":
        at = datetime.fromisoformat(info["now"])
        opening = at.replace(hour=9, minute=15, second=0, microsecond=0)
        intervals = int((at - opening).total_seconds() // (TIMEFRAMES[tf] * 60))
        expected_end = opening + timedelta(minutes=intervals * TIMEFRAMES[tf])
        if intervals == 0:
            expected_end = datetime.fromisoformat(info["expected_daily"] + "T15:30:00+05:30")
        actual_end = latest.to_pydatetime() + timedelta(minutes=TIMEFRAMES[tf])
        return "current" if actual_end >= expected_end - timedelta(seconds=LIVE_DELAY_TARGET) else "stale"
    close = datetime.fromisoformat(info["expected_daily"] + "T15:30:00+05:30")
    return "current" if latest.to_pydatetime() + timedelta(minutes=TIMEFRAMES[tf]) >= close else "stale"


def set_quote_age(row, quote_time, info):
    row["quote_time"] = quote_time
    row["live_target_seconds"] = LIVE_DELAY_TARGET
    row["market"] = info["status"]
    row["quote_delay_seconds"] = None
    if quote_time:
        stamp = datetime.fromtimestamp(quote_time, IST) if isinstance(quote_time, (int, float)) else datetime.fromisoformat(quote_time)
        row["quote_time"] = stamp.isoformat()
        row["quote_delay_seconds"] = max(0, int((datetime.fromisoformat(info["now"]) - stamp).total_seconds()))
        if info["status"] == "open" and row["quote_delay_seconds"] > LIVE_DELAY_TARGET:
            row["status"] = "stale"


def record_chart(sym, tf, df, error=None, quote_time=None):
    row = describe(sym, tf, df, "chart", "Yahoo chart response", now(), error, quote_time)
    with LOCK:
        if error and (sym, tf) in _series:
            row = {**_series[(sym, tf)], "error": str(error)[:250], "status": "error", "message": "Latest request failed; timestamps show the previous successful response."}
        _series[(sym, tf)] = row
        if len(_series) > 150:
            del _series[next(iter(_series))]
    return row


def snapshot(sym=None):
    from lab import bars as B
    pref = settings()
    with LOCK:
        series = copy.deepcopy(list(_series.values()))
        result = {"started_at": STARTED, "settings": pref, "market": market_info(),
                  "jobs": copy.deepcopy(list(_jobs.values())), "refresh": copy.deepcopy(_refresh),
                  "requests": {**_counts, "active": copy.deepcopy(list(_active.values())), "recent": copy.deepcopy(list(_recent))}}
    symbols = [validate_symbol(sym)] if sym else list(dict.fromkeys(pref["watched"] + [r["sym"] for r in series]))[:20]
    if not symbols:
        symbols = ["NIFTY"]
    series = [r for r in series if r["sym"] in symbols]
    # Evidence is fixed at download time; freshness can change as the clock advances.
    for row in series:
        if row["status"] != "error":
            row["status"] = current_status(row["latest_completed"], row["tf"], result["market"])
            set_quote_age(row, row.get("quote_time"), result["market"])
    for symbol in symbols:
        for tf in TIMEFRAMES:
            p = B.path(symbol, tf)
            try:
                updated = datetime.fromtimestamp(p.stat().st_mtime, IST).isoformat() if p.exists() else None
                row = describe(symbol, tf, B.load(symbol, tf), "cache", "Saved backtest candles", updated)
            except Exception as exc:
                row = describe(symbol, tf, None, "cache", "Saved backtest candles", error=exc)
            series.append(row)
    result["series"] = series
    result["summary"] = {"watched": len(pref["watched"]), "cached_files": sum(1 for _ in B.ROOT.glob("*/*.pkl"))}
    return result


def updates_snapshot():
    with LOCK:
        return {"started_at": STARTED, "market": market_info(), "refresh": copy.deepcopy(_refresh),
                "updates": copy.deepcopy(list(_updates))}


def publish_update(sym, tf, result=None, error=None):
    global _update_sequence
    freshness = copy.deepcopy((result or {}).get("freshness", {}))
    with LOCK:
        _update_sequence += 1
        item = {"id": _update_sequence, "sym": sym, "tf": tf, "at": now(),
                "state": "error" if error and not result else "stale" if error else "complete",
                "error": str(error)[:250] if error else None, "freshness": freshness}
        _updates.append(item)
    return item


def start_refresh(body):
    global _refresh
    if not isinstance(body, dict) or body.get("tf") not in TIMEFRAMES:
        raise ValueError("Choose a valid candle timeframe.")
    tf = body["tf"]
    symbols = settings()["watched"] if body.get("watched") is True else [validate_symbol(body.get("sym"))]
    if not symbols:
        raise ValueError("Add watched stocks first.")
    with LOCK:
        if _refresh["state"] == "running":
            raise RuntimeError("A chart refresh is already running. Wait for it to finish.")
        _refresh = {"state": "running", "total": len(symbols), "completed": 0, "current": None, "errors": 0, "error": None}
    threading.Thread(target=_refresh_worker, args=(symbols, tf, body.get("watched") is True), daemon=True).start()
    return {"queued": True, "total": len(symbols)}


def _refresh_worker(symbols, tf, watched_batch=False):
    from sm import feed
    from lab import live
    begin("manual", "Requested chart downloads", len(symbols))
    for sym in symbols:
        if watched_batch and sym not in settings()["watched"]:
            advance("manual", sym)
            with LOCK:
                _refresh["completed"] += 1
            continue
        with LOCK:
            _refresh["current"] = sym + " " + tf
        error = None
        result = None
        try:
            result = feed.chart(sym, tf, force=True)
            freshness = (result or {}).get("freshness", {})
            if freshness.get("status") == "stale":
                error = "Provider returned older candles. Completed data through " + str(freshness.get("completed_through"))
            with live._LOCK:
                live._CACHE.pop((sym, tf), None)
        except Exception as exc:
            error = str(exc)
        publish_update(sym, tf, result, error)
        advance("manual", sym, error)
        with LOCK:
            _refresh["completed"] += 1
            if error:
                _refresh["errors"] += 1
                _refresh["error"] = error[:250]
        if error and "429" in error:
            break
    finish("manual", message="Downloads finished. Matching open charts update automatically. A notification reports the latest data time.")
    with LOCK:
        _refresh["state"] = "partial" if _refresh["errors"] else "complete"
