"""Chart series and readings from the features used by each swing rule."""

import numpy as np
import pandas as pd

from .features import shift
from .swing_breadth import NAME as BREADTH_NAME


# Price overlays and the latest readings for inputs that use a different scale.
PRICE_SERIES = {
    "20-day breakout": (("Prior 20-day high", "hh20"),),
    "55-day breakout (Turtle)": (("Prior 55-day high", "hh55"),),
    "52-week high + volume": (("Prior 52-week high", "hh252"),),
    "Pullback to 20 EMA": (("20 EMA", "ema20"),),
    "Pullback to 50 SMA": (("50 SMA", "sma50"),),
    "RSI(2) dip": (("200 SMA", "sma200"),),
    "3 down days in uptrend": (("20 EMA", "ema20"), ("50 SMA", "sma50"), ("200 SMA", "sma200")),
    "Close under lower Bollinger": (("Lower Bollinger band", "bbl"), ("200 SMA", "sma200")),
    "Volatility squeeze break": (("Upper Bollinger band", "bbu"), ("Lower Bollinger band", "bbl")),
    "NR7 breakout": (("Previous high", "previous_high"),),
    "Inside-day breakout": (("Mother bar high", "mother_high"),),
    "Bull flag": (("Flag high", "flag_high"),),
    "EMA20/SMA50 cross": (("20 EMA", "ema20"), ("50 SMA", "sma50")),
    "Golden cross": (("50 SMA", "sma50"), ("200 SMA", "sma200")),
    "MACD cross > 0": (("20 EMA", "ema20"), ("50 SMA", "sma50"), ("200 SMA", "sma200")),
    "Supertrend flip": (("Supertrend", "stl"), ("200 SMA", "sma200")),
    "ADX trend dip-buy": (("10 EMA", "ema10"),),
    "Bullish engulfing @EMA": (("20 EMA", "ema20"),),
    "Hammer @MA": (("20 EMA", "ema20"), ("50 SMA", "sma50")),
    "Pocket pivot": (("10 EMA", "ema10"), ("50 SMA", "sma50")),
    "Earnings-style gap & go": (("50 SMA", "sma50"),),
    "VCP tightening break": (("Prior 10-day high", "vcp_high"),),
    "RS leader dip-buy": (("10 EMA", "ema10"),),
    BREADTH_NAME: (("5 SMA", "sma5"),),
}
READINGS = {
    "52-week high + volume": (("Volume / prior 50-day avg", "volume_ratio", "×"),),
    "RSI(2) dip": (("RSI(2)", "rsi2", ""),),
    "Volatility squeeze break": (("Bollinger bandwidth", "bandwidth_pct", "%"),),
    "MACD cross > 0": (("MACD", "macd", ""), ("Signal line", "macds", "")),
    "ADX trend dip-buy": (("ADX", "adx", ""), ("+DI", "pdi", ""), ("−DI", "mdi", "")),
    "Earnings-style gap & go": (("Opening gap", "gap", "%"), ("Volume / prior 50-day avg", "volume_ratio", "×")),
    "VCP tightening break": (("Volume / prior 50-day avg", "volume_ratio", "×"),),
    "RS leader dip-buy": (("63-day strength vs Nifty", "rs63", " pp"),),
    BREADTH_NAME: (("Stocks above 5 SMA", "breadth_pct", "%"), ("RSI(2)", "rsi2", ""),
                   ("ATR(14) / close", "atr_pct", "%"), ("63-day strength vs Nifty", "rs63", " pp")),
}
DERIVED = {
    "previous_high": lambda f: shift(f["h"]),
    "mother_high": lambda f: shift(f["h"], 2),
    "flag_high": lambda f: shift(pd.Series(f["h"]).rolling(5).max().to_numpy()),
    "vcp_high": lambda f: shift(pd.Series(f["h"]).rolling(10).max().to_numpy()),
    "volume_ratio": lambda f: f["v"] / np.where(f["vavg"] > 0, f["vavg"], np.nan) if "v" in f else None,
    "bandwidth_pct": lambda f: f["bbw"] * 100,
    "atr_pct": lambda f: 100 * f["atr"] / f["c"],
}


def indicators(f, strategy, times):
    series, readings = [], []
    for label, key in PRICE_SERIES.get(strategy, ()):
        values = DERIVED[key](f) if key in DERIVED else f.get(key)
        if values is None:
            continue
        valid = np.isfinite(values)
        points = list(zip(times[valid].tolist(), np.round(values[valid], 2).tolist()))
        series.append({"label": label, "points": points})
    for label, key, unit in READINGS.get(strategy, ()):
        values = DERIVED[key](f) if key in DERIVED else f.get(key)
        if values is not None and np.isfinite(values[-1]):
            readings.append({"label": label, "value": round(float(values[-1]), 2), "unit": unit})
    return {"series": series, "readings": readings}
