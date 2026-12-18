# Market Lab strategy audit — five checks before relying on a result

Status **Reviewed 18 December 2026**. See the [audit report and remaining limits](audit/README.md). The cached Top 5 comparison in tests/test_cached_stock_ranking.py shares entry_candidates, entry_risk and follow with production. Agreement checks consistency but cannot rule out a shared error.

## Handoff

**Prompt for the smaller model**

> Implement the five checks below in order on an isolated copy of Market Lab with frozen local data. Record the commit, uncommitted diff hash, data hashes, date range, time zone, dependencies, commands, seeds and symbols included or excluded. Start with the baseline commands below. Build reproducible fixtures, independent reference calculations and reports. Preserve the original results. Save a failing example before proposing each fix. Keep the final evaluation period sealed for Astra. Do not tune strategies, relax assertions, use broker credentials or place orders. Deliver the evidence table and reproduction instructions, including skips and missing data.

**Prompt for GPT-6.3 Astra**

> Audit the implementation and the original app against this checklist. Inspect the actual diff and inputs. Independently derive expected results from raw candles and written rules before looking at the builder's expected outputs. Reproduce failures, add a regression for each confirmed defect, apply the smallest fix, rerun affected checks and the full suite, and compare before and after. Review the frozen evaluation plan before opening the final period once. If fixes depend on that period, label it used and require fresh data for independent confirmation. Report correctness, evidence of profitability and readiness for paper trading separately. Never infer a pass from missing or skipped evidence.

## Five checks

### 1. Could the app have known this at the time?

- [ ] Audit lab/bars.py, feature timestamps, Nifty alignment and stock membership as of each date. Check IST boundaries, unfinished candles, missing sessions, duplicate dates, stale caches, splits, dividends, delistings and newly listed stocks. Compare sampled OHLCV against a second source on the same adjustment basis.
- [ ] Replay prefixes of history. Change or remove future candles, then verify earlier features, decisions, rankings and realized fills remain unchanged. Compare open positions as known at the cutoff. Include the 260-bar warm-up boundary and the next eligible entry.
- **Pass when** there are zero unexplained differences or future inputs. Report missing historical membership or delisted stocks as a limitation blocking claims about the full historical universe.

### 2. Are signals, fills and exits correct?

- [ ] Inventory the actual strategy and exit registries. Cover all 23 swing rules and seven exits, including the filtered VCP candidate versus raw VCP. Separately cover all 39 intraday rules and supported timeframes. Report counts and any changes in scope.
- [ ] Use hand-calculated candles and an independent reference that does not import production indicators, entry, risk, exit or scoring helpers. Include positive, negative and exact threshold cases. Check next-open fills, gaps through stops and targets, both touched in one candle, trailing-stop timing, time exits, non-overlap and pending signals. Challenge fills at the same close that determined a signal.
- **Pass when** every supported combination has evidence. Match dates, status, direction and reason exactly. Declare numeric tolerances before comparison. Record ambiguous intrabar assumptions and rerun with adverse fills.

### 3. Does the money add up?

- [ ] Reconcile a trade ledger against lab/swing.py, lab/capital.py and lab/swing_pf.py. Show quantity, entry, initial risk, stop, target, actual fill, fees, taxes, slippage, gross and net rupees, percentage and R. One R is the initial rupee risk. Verify fixed charges at small and large order sizes against dated fee inputs. Check for double counting.
- [ ] Reconcile daily cash, holdings and equity. Check simultaneous entries, cash availability, position limits, compounding, year boundaries, open marks and drawdown. Separate independent radar simulations from actual portfolio allocations. Stress higher costs and worse fills.
- **Pass when** every cash movement reconciles to the declared rounding rule, no portfolio uses unavailable funds, and unrealized results never inflate closed-trade statistics.

### 4. Does every chart tell the same story?

- [ ] Compare the independent ledger with API responses and browser displays from search, Smart Money, Sector Map and Swing links. Check Top 5 and up to two open picks using unrounded average net R, then closed count and name. Require three closed trades under 3R or 40 sessions for eligibility. Rank open picks across all eligible open rules before the overall Top 5 cutoff. Keep recent entries visibly unranked.
- [ ] Exercise zero, one and multiple picks, stale or insufficient history, symbol switches, refresh, cache invalidation, alternative exits, date badges, detail popup and chart jump. Verify gross price changes versus net returns. Opened today must use the simulated entry date in IST and completed data. Pending signals cannot count as entries.
- [ ] Freeze the 17 Dec 2026 snapshot if available. Investigate IGIL (10 open, none eligible), GROWW (six open, no ranks), STLTECH (zero open) and MAHACOAL (insufficient history). These are earlier observations to investigate, never hard-coded expected trading outcomes. Use deterministic fixtures if the snapshot is unavailable.
- **Pass when** every discrepancy is resolved and API captures, browser screenshots and coverage counts are attached. A skipped historical replay stays marked unverified.

### 5. Did the selection method work on unseen data?

- [ ] Before evaluation, freeze the universe, dates, training windows, costs, portfolio constraints, benchmark, minimum evidence and maximum tolerable drawdown. Compare fixed VCP, a fixed rule selected only in training, per-stock historical selection and the actual Top 2 policy. Define how two simultaneous picks in one stock share capital. Apply identical risk budgets.
- [ ] Walk forward chronologically. At each decision use only outcomes already closed. Prevent trades spanning boundaries from leaking future exits. Keep a final untouched period. Identify prior research that already used those dates. If no fresh period exists, collect prospective paper trades.
- [ ] Report net returns, drawdown, average net R, profit factor, turnover, exposure, counts and uncertainty by period, regime and stock. Check dependence on a few winners, repeated strategy searches and higher costs. Compare simulated and observed paper fills.
- **Pass for performance evidence only when** predeclared criteria hold on fresh data under realistic costs and uncertainty. Report weak samples as inconclusive and failed criteria as failed. Passing software checks cannot establish future profitability.

## Baseline commands from the market-lab directory

Run against an isolated cache. Capture output, exit codes, skips and failures separately. Also run tests/strategy_picker.html in a browser and record the result.

```bash
.venv/bin/python -m unittest discover -s tests -v
MARKETLAB_TEST_STOCK_HISTORY=1 .venv/bin/python -m unittest discover -s tests -p test_cached_stock_ranking.py -v
node --test tests/*.test.js
```

## Required evidence

| Check | Builder result | Astra result | Evidence, discrepancies, fixes and remaining limits |
|---|---|---|---|
| Data and timing | Partial | Partial | [One-day comparison](audit/nse-check.log), historical coverage incomplete |
| Signals and fills | Repaired | Pass on fixtures | [Swing](audit/swing.md), [intraday](audit/intraday.md), [review](audit/astra.md) |
| Money and risk | Repaired | Pass under modeled fees | [Accounting](audit/portfolio-results.md) |
| Charts and rankings | Repaired | Pass on sampled paths | [Replay](audit/final.log), [browser](audit/browser-results.txt) |
| Unseen performance | Inconclusive | Inconclusive | [Prospective plan](audit/portfolio-plan.md) |

Use PASS, FAIL, BLOCKED or INCONCLUSIVE. Link each finding to a symbol, date, strategy, expected and actual result, reproduction command and regression. Block reliance on affected results for unresolved timing, execution, accounting or display errors. Keep performance conclusions separate even after repairs.
