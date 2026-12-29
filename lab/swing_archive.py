"""Prepare an offline NSE research sample. Only this step needs pyarrow."""

import argparse
import json
from pathlib import Path
from shutil import copyfileobj
from urllib.request import Request, urlopen

import numpy as np
import pandas as pd

FOLDER = Path(__file__).resolve().parents[1] / "data/reports/swing-robustness"


PERIODS = {"archive": (2015, 2021), "early": (2010, 2014), "bridge": (2020, 2022), "extra": (2013, 2015)}


def download(folder=FOLDER):
    """Download missing public source files only when explicitly requested."""
    source = folder / "source"
    source.mkdir(exist_ok=True, parents=True)
    stocks = "https://huggingface.co/datasets/tejhq/indian-markets/resolve/main/prices_adjusted"
    index = "https://query1.finance.yahoo.com/v8/finance/chart/%5ENSEI?interval=1d"
    urls = {f"nse_{y}.parquet": f"{stocks}/nse_{y}.parquet" for y in range(2010, 2023)}
    urls["nifty.json"] = index + "&period1=1420070400&period2=1640995200"
    urls["nifty_extended.json"] = index + "&period1=1262304000&period2=1672531200"
    for name, url in urls.items():
        path = source / name
        if path.exists():
            continue
        temporary = source / (name + ".part")
        request = Request(url, headers={"User-Agent": "Mozilla/5.0 MarketLab"})
        with urlopen(request, timeout=90) as data, temporary.open("wb") as out:
            copyfileobj(data, out)
        temporary.replace(path)


def prepare(sample, folder=FOLDER):
    source = folder / "source"
    frames = []
    start, end = PERIODS[sample]
    for year in range(start, end + 1):
        frame = pd.read_parquet(source / f"nse_{year}.parquet")
        frame = frame.loc[
            frame["isin"].str.startswith("INE", na=False)
            & frame.series.isin(["EQ", "BE", "BZ"])
            & (frame.volume > 0)
        ].copy()
        # The source has raw OHLC and an adjustment factor for each security and date.
        cols = ["open", "high", "low", "close"]
        frame[cols] = frame[cols].mul(frame.adj_factor_cumulative, axis=0)
        if not np.allclose(frame.close, frame.adj_close, atol=0.001):
            raise ValueError(f"Price adjustments disagree for {year}")
        frame["regular"] = frame.series == "EQ"
        frames.append(frame[["symbol", "date", *cols, "volume", "turnover", "regular"]])
    frame = pd.concat(frames, ignore_index=True)
    frame["date"] = pd.to_datetime(frame.date)
    frame = frame.sort_values(["symbol", "date", "regular"]).drop_duplicates(["symbol", "date"], keep="last")
    frame = frame[
        frame.close.gt(0)
        & frame.low.gt(0)
        & frame.low.le(frame[["open", "close"]].min(axis=1))
        & frame.high.ge(frame[["open", "close"]].max(axis=1))
    ].copy()
    # Rebuild membership from contemporaneous turnover. No current index member list.
    turnover = frame.pivot(index="date", columns="symbol", values="turnover")
    ranks = turnover.rolling(63).mean().rank(axis=1, ascending=False, method="first")
    idx = ranks.index.get_indexer(frame.date)
    col = ranks.columns.get_indexer(frame.symbol)
    frame["eligible"] = frame.regular & (ranks.to_numpy()[idx, col] <= 500)
    frame = frame[frame.symbol.isin(frame.loc[frame.eligible, "symbol"])].copy()
    symbols, ids = np.unique(frame.symbol.to_numpy(dtype=str), return_inverse=True)
    index_file = "nifty.json" if sample == "archive" else "nifty_extended.json"
    chart = json.loads((source / index_file).read_text())["chart"]["result"][0]
    index_dates = (
        pd.to_datetime(chart["timestamp"], unit="s", utc=True)
        .tz_convert("Asia/Kolkata")
        .tz_localize(None)
        .normalize()
    )
    np.savez_compressed(
        folder / f"{sample}.npz",
        symbols=symbols,
        ids=ids.astype("int32"),
        dates=frame.date.to_numpy(dtype="datetime64[D]"),
        eligible=frame.eligible.to_numpy(),
        prices=frame[cols + ["volume"]].to_numpy(dtype=float),
        index_dates=index_dates.to_numpy(dtype="datetime64[D]"),
        index_close=np.asarray(chart["indicators"]["quote"][0]["close"], dtype=float),
    )
    print(
        f"Saved {len(symbols)} historical symbols, {len(frame):,} candles, "
        f"{frame.date.min().date()} through {frame.date.max().date()}."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download", action="store_true", help="Fetch missing public archives")
    if parser.parse_args().download:
        download()
    for name in PERIODS:
        prepare(name)
