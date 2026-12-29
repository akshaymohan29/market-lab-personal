# Swing opportunities · Two-stock paper test

**The research did not establish a ₹20,000 monthly income.** Both paper accounts use the same relative strength and volume breakout rule. The ₹3 lakh account reinvests profits. The original ₹1 lakh account simulates monthly withdrawals.

## Using the scanner

1. Check **Data & Downloads** after the daily close. The after-close Radar scan normally runs around 16:00 IST while the server is running. Watch-only mode restricts the scan. Only stocks with current candles and sufficient history can qualify.
2. In **Swing Lab → Swing opportunities**, review the session date, number scanned and up to two candidates. RS is the stock's 63-session gain minus Nifty's, in percentage points. Sector is context for the breakout rule. The Chart button opens the underlying stock chart. Chart strategy overlays have separate rules and exits.
3. Select **₹3 lakh · Reinvest profits** or **₹1 lakh · Monthly withdrawals**. Choose **70 / 30** or **50 / 50** and click **Start paper test**. The strongest eligible signal gets the first free slot. With 70/30 the first slot has the larger budget. Each account locks its split at start. Switching the view leaves both accounts running once started, and repeated starts preserve the ledger.
4. Review the estimated risk at the reference close. The simulation uses the next opening price to recompute quantity and target once that completed daily candle is available. A start during the following market session skips the missed open. Gaps can exceed planned losses. Entries can be skipped if unaffordable or the opening risk is invalid.
5. Check the panel for queued entries, open positions and recent exits. Radar alerts use the existing browser, scope and permission settings. The initial scan is quiet. Signals and non-loss exits use Signal alerts, losing exits use Risk. Keep the browser open for immediate notifications. Missed days can be replayed for recorded positions after restart. New decisions are never invented for those days. Missing required candles pause the ledger until repaired.

**Why can the account show qualified stocks and ₹0 change?** The baseline date is the latest completed close when tracking began. If you start during trading hours, the opening price for those signals has already passed. The panel shows up to two names for reference while the account waits in cash. The next after-close scan can queue fresh signals. The following trading day's completed candle lets the simulator check the opening fill, stop and target. You can leave the account running without starting it again.

## ₹3 lakh reinvestment

The default 70/30 test starts in cash, with up to ₹2,10,000 and ₹90,000 for the two slots. A rise to ₹3,30,000 would raise those limits to ₹2,31,000 and ₹99,000. Losses reduce the limits. Each new order is also limited to available cash after earlier reservations. Existing positions retain their quantity, stop and target. Profits become available for the next qualifying entry after the sale. There is no automatic purchase of more shares in an open position, monthly payout, borrowing or external deposit.

The app saves `data/swing-compound.json`. **Monthly performance** shows the change in equity including open gains and losses, starting on the day the account was created. The latest month runs through the displayed scan date. **Max drawdown** measures the largest percentage fall from a prior daily closing equity peak, including the starting balance. The original withdrawal plan continues to use `data/swing-opportunities.json`.

### Historical replay with no withdrawals

Each row starts with ₹3,00,000 in cash. The last two rows run continuously through both periods without a reset. The stress test adds 0.10% adverse slippage on each side. Figures include estimated costs and open positions. Personal taxes and dividends are excluded.

| Period | Split | Ending equity | Stress ending equity | Max drawdown | Months gaining ₹20k or more |
|---|---|---:|---:|---:|---:|
| Jan 2023–Dec 2024 | 50/50 | ₹4,03,903 | ₹3,80,452 | 37.32% | 11 of 24 |
| Jan 2023–Dec 2024 | 70/30 | ₹4,79,111 | ₹4,54,669 | 49.01% | 11 of 24 |
| Jan 2025–Nov 2026 | 50/50 | ₹6,52,923 | ₹5,75,005 | 22.99% | 7 of 23 |
| Jan 2025–Nov 2026 | 70/30 | ₹8,89,098 | ₹7,49,046 | 23.40% | 8 of 23 |
| Jan 2023–Nov 2026 | 50/50 | ₹9,63,921 | ₹7,94,402 | 39.39% | 18 of 47 |
| Jan 2023–Nov 2026 | 70/30 | ₹14,95,806 | ₹11,91,580 | 49.01% | 20 of 47 |

The 70/30 split earned more in these particular replays and had a deeper drawdown. In the later 23 months, nine months were flat and five lost money. The research used the same history to select and evaluate the strategy. These overlapping results cannot predict the outcome of a new account.

Run the compounding study from the project root with the preserved audit data.

```sh
.venv/bin/python -m lab.opportunity_study ../audit-work/data --compound
```

## Original ₹1 lakh study and shared trading rules

The [results CSV](swing-opportunity-results.csv) covers two separate ₹1 lakh portfolios per configuration. The first starts in January 2023 and ends in December 2024. The second covers January 2025 through November 2026, excluding partial December. All use 496 eligible frozen daily stock histories with membership changing as stocks reach the 260-bar warm-up. Sector tags come from a single cached classification snapshot. Historical constituents, historical sector changes and delisted stocks were unavailable. The earnings test was excluded because the local quarterly series dates represent quarter ends, without dependable publication timestamps.

All four rules require Nifty above its 200-session moving average and positive 63-session relative strength. Next-open orders are ranked by relative strength, then symbol.

| Rule | Additional conditions |
|---|---|
| Sector + RSI(2) | Existing RSI(2) dip and sector test below |
| Sector + VCP | Existing VCP tightening breakout and sector test below |
| Relative strength + volume breakout | Existing 20-day high breakout in an uptrend with at least 1.5× the prior 50-session average volume |
| Weekly momentum | First trading close of each week with the existing uptrend filter, initial stop two ATR below close |

The sector test requires at least five sector observations. The sector median 21-session return must be positive and beat Nifty. The stock must beat that median. Weekly signals are reviewed once per week, with stops and targets checked on each completed day.

Each rule uses both splits and 3, 5, 10 or 20 trading sessions including entry. The exit is the initial stop, three times price risk above entry, or the last permitted close. Opening gaps through stops use the opening price. Favorable target gaps fill at target. Stops take priority on ambiguous bars. No leverage or external deposits. Budgets use up to ₹1 lakh of portfolio value, available cash and whole shares. Same-day exits cannot fund morning entries. Each entry reserves the app's estimated round-trip charges including ₹52 extra for brokerage and depository cost sensitivity. Personal taxes and dividends are excluded. Stress adds 0.10% adverse slippage per side.

At month end the simulation withdraws the minimum of free cash, cumulative realised profit remaining and equity above ₹1 lakh, floored at zero. The forward ledger settles on the next observed month boundary. Gains include open positions. A withdrawal can include gains accumulated in prior months. Drawdown uses daily returns before withdrawals. Historical missing candles are counted and can leave positions marked at older prices. The selected breakout rows had zero such missing observations.

## Results and selection risk

| Rule, 20 sessions | Period | Average monthly change | Worst month | Max drawdown | ₹20k gain months | ₹20k withdrawal months |
|---|---|---:|---:|---:|---:|---:|
| Breakout 50/50 | 2023–24 | +₹1,515 | −₹22,085 | 38.30% | 1 | 1 |
| Breakout 70/30 | 2023–24 | +₹3,488 | −₹24,313 | 32.07% | 2 | 1 |
| Breakout 50/50 | 2025–Nov 2026 | +₹3,555 | −₹8,767 | 22.88% | 1 | 1 |
| Breakout 70/30 | 2025–Nov 2026 | +₹4,974 | −₹9,004 | 23.12% | 2 | 1 |

The 2023–24 leader was sector VCP with 50/50 and 20 sessions. It averaged +₹4,604 then fell to −₹1,184 in the later period. The scanner uses the volume breakout selected after viewing both periods. It is exploratory and fails the earlier audit's 15% drawdown criterion. Neither period constitutes independent validation. Track actual forward outcomes separately before evaluating it.

Reproduce from the project root with the preserved trusted audit copy:

```sh
.venv/bin/python -m lab.opportunity_study ../audit-work/data
```

CSV amounts are rupees. `start` identifies the period, `sessions` the holding limit and `first_pct` the first slot's allocation. `avg`, `worst`, `best` and `stress_avg` use monthly portfolio change. `gains20k` and `payouts20k` count months. `withdrawn` totals simulated distributions, which can exceed cumulative gains if the remaining account later loses value.
