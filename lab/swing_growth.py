"""A fixed comparison of cash-only revisions to strategy 24. No parameter search on evaluation dates."""

import argparse
import json
from dataclasses import asdict, dataclass
from itertools import product
from pathlib import Path
from tempfile import NamedTemporaryFile

import numpy as np
import pandas as pd

from . import swing, swing_breadth as model, swing_challenge as study

FOLDER = study.REPORTS.parent / "growth-revision"
TRAIN = ("2023-01-01", "2024-12-31")
EVALUATE = ("2025-01-01", "2026-12-29")
HISTORICAL_TRAIN = ("2016-01-01", "2021-12-31")


@dataclass(frozen=True)
class Candidate:
    breadth: float
    strength: int
    target: float
    slots: int
    setup: str = "leader"
    regime: int = 200

    @property
    def key(self):
        return (f"{self.setup}_market-{self.regime}_breadth-{self.breadth:g}_rs-{self.strength}"
                f"_target-{self.target:g}_slots-{self.slots}")


# Declare every trial before running. Choose solely by training median
# six-month equity return, breaking ties by lower drawdown then this key.
CANDIDATES = [Candidate(*values) for values in product((.5, .8), (0, 10), (10.5, 20.5), (3, 5))]
RISK = .02
EXPERIMENTAL = Candidate(.8, 10, 20.5, 5)
WEB = study.RECENT.with_name("swing-growth.json")
EXTENDED = [*CANDIDATES, *[
    Candidate(.8, 0, target, slots, setup, regime)
    for setup, regime, target, slots in product(("dip", "breakout"), (50, 200), (10.5, 20.5), (3, 5))
]]


def candidate_signal(f, candidate):
    regime = f["mkt_up"] if candidate.regime == 200 else f["market50"]
    valid = model.eligible(f) & regime & (f["rs63"] >= candidate.strength)
    if candidate.setup == "leader":
        return model.leader_pullback(f, candidate.strength) & regime
    if candidate.setup == "dip":
        return valid & (f["rsi2"] < 20) & (f["c"] > f["sma200"])
    return valid & f["uptrend"] & (f["c"] > f["hh20"]) & (f["v"] > 1.5 * f["vavg"])


def prepare(sample):
    frames, nifty = study.universe(sample)
    market = study.breadth(frames)
    market50 = nifty.c > nifty.c.rolling(50).mean()
    features = {s: {**swing.features(d, nifty), "member": d.eligible.to_numpy(),
                    "market50": market50.reindex(d.index.date).fillna(False).to_numpy()} for s, d in frames.items()}
    closes = pd.DataFrame({s: d.close for s, d in frames.items()}).sort_index()
    return features, market, closes


def trials(features, market, candidate, start, end):
    """Next-open fills with the same gap and stop-first rules used by stock charts."""
    rows = []
    calendar = dict(zip(market.index.date, market.index.date[1:]))
    first_day, last_day = pd.Timestamp(start).date(), pd.Timestamp(end).date()
    for symbol, original in features.items():
        n = int(np.searchsorted(original["date"], last_day, side="right"))
        if n <= 260:
            continue
        f = {k: value[:n] if isinstance(value, np.ndarray) else value for k, value in original.items()}
        f["n"] = n
        dates = f["date"]
        eligible = f["member"] & candidate_signal(f, candidate)
        eligible &= market.reindex(pd.to_datetime(dates)).to_numpy() < candidate.breadth
        eligible[:max(260, np.searchsorted(dates, first_day) - 1)] = False
        busy = -1
        for i in np.flatnonzero(eligible):
            ie = i + 1
            if ie >= n or ie <= busy or dates[ie] < first_day or calendar.get(dates[i]) != dates[ie]:
                continue
            entry = f["o"][ie]
            stop = entry - model.STOP_ATR * f["atr"][i]
            if swing.entry_risk(entry, stop) is None:
                continue
            target = entry + entry * candidate.target / 100
            busy, fill, reason = swing.follow(f, ie, stop, "fixed", target=target, session_limit=30, details=True)
            net = (fill / entry - 1) * 100 - study.COST
            rows.append(dict(
                symbol=symbol, signal_day=dates[i], entry_day=dates[ie], last_day=dates[busy],
                entry=entry, stop=stop, target=target, fill=fill, reason=reason, sessions=busy - ie + 1,
                rs=f["rs63"][i], net=net, stress=net - .2,
            ))
    return pd.DataFrame(rows)


def evaluate(group, closes, candidate):
    stats, closed, ledger = study.allocate(group, closes, slots=candidate.slots, risk=RISK)
    score = study.six_month_scores(ledger)
    return dict(config=asdict(candidate), **stats, six_month=score), closed, ledger


def run():
    FOLDER.mkdir(exist_ok=True, parents=True)
    frames, nifty = study.universe("local")
    market = study.breadth(frames)
    last = str(market.index[-1].date())
    if last < EVALUATE[1]:
        raise ValueError("Not enough cached prices for the declared evaluation period")
    features = {s: {**swing.features(d, nifty), "member": d.eligible.to_numpy()} for s, d in frames.items()}
    closes = pd.DataFrame({s: d.close for s, d in frames.items()}).sort_index()
    training = []
    cache = {}
    for candidate in CANDIDATES:
        key = (candidate.breadth, candidate.strength, candidate.target)
        if key not in cache:
            cache[key] = trials(features, market, candidate, *TRAIN)
        data = closes.loc[TRAIN[0]:TRAIN[1]].copy()
        data.index = data.index.date
        score, _, _ = evaluate(cache[key], data, candidate)
        training.append(dict(key=candidate.key, **score))
        print("Train", candidate.key, f"median6m {score['six_month']['median_pct']:+.2f}%",
              f"account {score['return_pct']:+.2f}%, drawdown {score['max_drawdown_pct']:.2f}%", flush=True)
    selected = sorted(training, key=lambda s: (-s["six_month"]["median_pct"], -s["max_drawdown_pct"], s["key"]))[0]
    candidate = Candidate(**selected["config"])
    print("Locked from training", candidate.key, flush=True)
    checks = {}
    for name, (start, end) in {"evaluation": EVALUATE, "continuous": (TRAIN[0], EVALUATE[1])}.items():
        group = trials(features, market, candidate, start, end)
        data = closes.loc[start:end].copy()
        data.index = data.index.date
        score, closed, ledger = evaluate(group, data, candidate)
        group.to_csv(FOLDER / f"{name}-signals.csv", index=False)
        closed.to_csv(FOLDER / f"{name}-trades.csv", index=False)
        ledger.to_csv(FOLDER / f"{name}-equity.csv", index=False)
        checks[name] = score
        print(name, f"account {score['return_pct']:+.2f}%, drawdown {score['max_drawdown_pct']:.2f}%",
              score["six_month"], flush=True)
    report = dict(training_dates=TRAIN, evaluation_dates=EVALUATE, training=training, selected=selected,
                  checks=checks, risk_per_trade=RISK, candidate_count=len(CANDIDATES), through=last)
    (FOLDER / "research.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    return report


def extended():
    """A second declared family, selected on the historical sample before evaluating recent dates."""
    FOLDER.mkdir(exist_ok=True, parents=True)
    features, market, closes = prepare("archive")
    training = []
    cache = {}
    for candidate in EXTENDED:
        key = (candidate.breadth, candidate.strength, candidate.target, candidate.setup, candidate.regime)
        if key not in cache:
            cache[key] = trials(features, market, candidate, *HISTORICAL_TRAIN)
        data = closes.loc[HISTORICAL_TRAIN[0]:HISTORICAL_TRAIN[1]].copy()
        data.index = data.index.date
        score, _, _ = evaluate(cache[key], data, candidate)
        training.append(dict(key=candidate.key, **score))
        z = score["six_month"]
        print("Archive train", candidate.key, f"double {z['doubled']}/{z['windows']}",
              f"median6m {z['median_pct']:+.2f}%, drawdown {score['max_drawdown_pct']:.2f}%", flush=True)
    selected = sorted(training, key=lambda s: (
        -s["six_month"]["doubled"] / s["six_month"]["windows"],
        -s["six_month"]["median_pct"], -s["max_drawdown_pct"], s["key"]))[0]
    candidate = Candidate(**selected["config"])
    print("Locked from historical training", candidate.key, flush=True)
    # Release the older universe before loading the recent one.
    del features, closes, cache
    checks = {}
    for sample, start, end in [("bridge", "2022-01-01", "2022-12-30"),
                                ("local", "2023-01-01", "2026-12-29")]:
        features, market, closes = prepare(sample)
        group = trials(features, market, candidate, start, end)
        data = closes.loc[start:end].copy()
        data.index = data.index.date
        score, closed, ledger = evaluate(group, data, candidate)
        group.to_csv(FOLDER / f"extended-{sample}-signals.csv", index=False)
        closed.to_csv(FOLDER / f"extended-{sample}-trades.csv", index=False)
        ledger.to_csv(FOLDER / f"extended-{sample}-equity.csv", index=False)
        checks[sample] = score
        print("Extended check", sample, f"return {score['return_pct']:+.2f}%",
              f"drawdown {score['max_drawdown_pct']:.2f}%", score["six_month"], flush=True)
        del features, closes
    report = dict(training_dates=HISTORICAL_TRAIN, training=training, selected=selected, checks=checks,
                  risk_per_trade=RISK, candidate_count=len(EXTENDED), through=str(market.index[-1].date()))
    (FOLDER / "extended.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    return report


def publish():
    """Publish the goal-selected revision with both its training and later results."""
    FOLDER.mkdir(exist_ok=True, parents=True)
    bundled = json.loads(WEB.read_text()) if WEB.exists() else None
    previous = (json.loads((FOLDER / "research.json").read_text())
                if (FOLDER / "research.json").exists() else {"training": bundled["experiment"]["trials"]})
    selected = max(previous["training"], key=lambda s: (
        s["six_month"]["doubled"] / s["six_month"]["windows"], s["six_month"]["median_pct"]))
    if Candidate(**selected["config"]) != EXPERIMENTAL:
        raise ValueError("The published experiment must match the declared training selection")
    selected = {**selected, "config": asdict(EXPERIMENTAL)}
    features, market, closes = prepare("local")
    latest = str(market.index[-1].date())
    assessments = {}
    active = None
    for name, (start, end) in {"later": EVALUATE, "all": (TRAIN[0], latest)}.items():
        group = trials(features, market, EXPERIMENTAL, start, end)
        data = closes.loc[start:end].copy()
        data.index = data.index.date
        stats, closed, ledger = evaluate(group, data, EXPERIMENTAL)
        assessments[name] = stats
        closed.to_csv(FOLDER / f"experiment-{name}-trades.csv", index=False)
        ledger.to_csv(FOLDER / f"experiment-{name}-equity.csv", index=False)
        if name == "all":
            active = dict(rule=model.NAME, mode=study.COMPARE, periods=study.period_scores(closed, ledger),
                          simulations=study.simulated_exits(closed), six_month=study.six_month_scores(ledger))
        print("Experiment", name, f"account {stats['return_pct']:+.2f}%",
              f"drawdown {stats['max_drawdown_pct']:.2f}%", stats["six_month"], flush=True)
    readings = [model.observe(symbol, f) for symbol, f in features.items() if str(f["date"][-1]) == latest]
    index = swing.nifty_table().loc[pd.Timestamp(latest).date()]
    up = bool(index.c > index.sma200)
    snapshot = model.screen(latest, readings, up, full_market=True)
    snapshot.update(enabled=False, qualifying=0, rows=[])
    if snapshot["ready"] and up and snapshot["above"] / snapshot["count"] < EXPERIMENTAL.breadth:
        rows = [dict(symbol=s, close=float(f["c"][-1]), rsi=float(f["rsi2"][-1]),
                     atr=float(f["atr"][-1]), rs=float(f["rs63"][-1]))
                for s, f in features.items()
                if str(f["date"][-1]) == latest and candidate_signal(f, EXPERIMENTAL)[-1]]
        rows.sort(key=lambda x: (-x["rs"], x["symbol"]))
        snapshot.update(enabled=True, qualifying=len(rows), rows=rows[:EXPERIMENTAL.slots])
    report = dict(
        name=model.NAME, exit=model.GROWTH_EXIT, exit_label=model.EXIT_LABELS[model.GROWTH_EXIT],
        goal_pct=10, limit=30, through=latest, rows=[active], snapshot=snapshot,
        experiment=dict(config=asdict(EXPERIMENTAL), risk_per_trade=RISK, training=selected,
                        training_dates=TRAIN, later_dates=EVALUATE, later=assessments["later"],
                        trials=previous["training"],
                        archive=(json.loads((FOLDER / "extended.json").read_text())
                                 if (FOLDER / "extended.json").exists() else bundled["experiment"]["archive"])),
    )
    with NamedTemporaryFile(mode="w", dir=WEB.parent, delete=False, encoding="utf-8") as out:
        out.write(json.dumps(report, indent=2, allow_nan=False) + "\n")
    Path(out.name).replace(WEB)
    return report


def refresh(scan):
    if not scan["ready"]:
        return
    try:
        if json.loads(WEB.read_text()).get("through", "") >= scan["session"]:
            return
    except (OSError, ValueError):
        pass
    publish()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--extended", action="store_true", help="Select on 2016–21 and evaluate in 2022 and 2023–26")
    parser.add_argument("--publish", action="store_true", help="Publish the declared experiment with its later test")
    args = parser.parse_args()
    publish() if args.publish else extended() if args.extended else run()
