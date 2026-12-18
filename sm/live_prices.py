"""Live dashboard ticks from the selected market data source."""
from lab import angel

from .upstox_live import MONITOR


def source():
    mode = angel.mode()
    if mode == "upstox":
        return mode, MONITOR.dashboard_active and MONITOR.state == "streaming"
    return mode, mode == "angel" and angel.STATUS["state"] == "live"


def snapshot(mode, since=-1):
    if mode == "upstox":
        return MONITOR.dashboard_snapshot(since)
    return angel.snapshot(since) if mode == "angel" else {}


def quote(sym, choice=None):
    mode, ready = source() if choice is None else choice
    if ready:
        return MONITOR.dashboard_quote(sym) if mode == "upstox" else angel.HUB.get(sym)
    return None


def minute_closes(sym, choice):
    mode, ready = choice
    if ready:
        return MONITOR.minute_closes(sym) if mode == "upstox" else angel.minute_closes(sym)
    return {}


def public_status():
    data = {**angel.public_status(), "upstox_configured": MONITOR.configured()}
    if data["mode"] == "upstox":
        current = MONITOR.status()
        state = current["state"]
        ready = state == "streaming" and MONITOR.dashboard_active
        data.update(state="live" if ready else state, error=current["detail"],
                    subscribed=MONITOR.dashboard_size() if ready else 0,
                    usage=current["usage"])
    return data
