# Market-wide dip in an uptrend

**Strategy #24 · Research as of 29 December 2026.** Open **Swing Lab → Market-wide dip in an uptrend** above Stocks in Radar. On a stock chart, select **Trades → Market-wide dip in an uptrend** in purple. **Trade history** shows which closed trades met the goal. This simulation places no broker orders and leaves the paper accounts alone.

## Reading the latest table

Open **Trade history** to see one row per closed swing trade. The goal for each trade is a net profit of at least 10% of its own cost within 30 sessions. For example, a trade costing ₹10,000 including estimated costs needs at least ₹1,000 net profit. **Closed in** selects trades by sale date. **Result** filters the visible rows while the score continues to include every closed trade in the selected period. **Rules and settings** contains the version selector. The revised experiment is described in [the growth research](swing-growth.md).

Select a stock in the table to focus the chart on that entry date. **Swing Lab** shows the saved portfolio trades for that stock across all years. The highlighted trade uses the table’s exit, share count, costs and net profit. **View details** shows the price move before costs and the net result after costs. Choose a **Stock only** exit to test all of the stock’s signals independently with a ₹1 lakh cost estimate.

Through 29 December 2026, seven of 13 simulations closed in 2026 met the goal. SHRIRAMFIN earned 10.13% in 22 sessions. CRAFTSMAN earned 3.44% in 30 sessions and missed the goal. Five trades lost money. All 13 averaged 3.27% net. The last purchase was 22 January and the final position closed 24 February.

The saved comparison ranks the share of closed trades that earned at least 10% net within 30 sessions. Both exit settings use this measure. With chart exits, a gain realized after session 30 counts as a miss. Other strategies retain their usual scoring outside this comparison. These comparisons are retained in the research files and omitted from the compact dashboard.

## Six-month account test

The 30 December 2026 retest kept the entry rules, ten-position limit, stops and targets fixed. Cached completed prices end on 29 December 2026. It rebuilt all 24 accounts from 2023 onward and measured six-calendar-month changes in total equity after estimated costs, including unused cash and the closing marks of open positions.

**Strategy #24 failed the goal of doubling the account within six months.** None of its 861 overlapping windows gained 100%. Its median six-month return was 3.51%. The latest window, from the 29 June 2026 close through 29 December 2026, returned 0%, with no entries and all 125 sessions ending in cash. The best window, from 31 May to 2 December 2024, gained 32.35%. The worst, from 26 April to 26 October 2023, lost 4.50%.

It ranked 20th of 24 by median six-month account return when the other 23 rules used their chart exits, and tenth with matching 30-session exits. No strategy in either comparison doubled in any measured six-month window. A 10% return on a position sized at 10% of the account adds about 1% to the whole account. Rare entries and concurrent trades limit compounding.

The saved six-month data includes the latest, best and worst windows and the comparison. The dashboard shows the latest return, a dated account test and that test’s largest fall. A window compares the last available close on or before six calendar months earlier with its ending close. These windows overlap and are not independent experiments. The accounts run continuously, without resetting to cash every six months. The dates were already available during strategy development, so these results remain historical research.

## Other account views

The research files retain yearly account returns and drawdowns for the ₹10 lakh simulation starting in 2023. Each annual return uses the previous year’s closing equity. Open positions contribute at their last recorded prices. Entry days count dates with at least one purchase. The original historical checks and alternative exits remain separate research data.

After a full Radar scan for a new completed session, Market Lab recomputes the recent tables from cached daily candles and saves the comparison and simulated exits under `data/reports/swing-robustness/run-30/recent.json`. The server uses the newer of that file and [the bundled comparison](../web/swing-recent.json). Watched-only scans skip this step. The study date stays visible while an update is pending. The historical check remains a separate research snapshot.

## What counts as success

Count a hit only when the simulated sale earns **at least 10% after estimated costs**. Use the unrounded result. A 1% gain still adds to account value, but counts as a miss. Pending and open trades have no score. A price gain of 10% measures the move from entry to the simulated sale, excluding any later rally.

The default exit aims for a **10.5% price gain within 30 trading sessions**. For a ₹100 entry, sell at ₹110.50 to leave room for estimated costs. A sale at ₹110 would typically earn around 9.6% net in the study. Use the exit selector to compare the exact 10% price target or the original one-ATR target. All three use the same net goal. Other chart strategies retain their own scoring.

## Results on the same five historical periods

| Exit and screen | Price gain ≥10% | Net gain ≥10% | Hit rate | Mean net / trade | Average hold | Entry dates | Median gap |
|---|---:|---:|---:|---:|---:|---:|---:|
| Original 1 ATR or 10 sessions | 1 / 406 | 0 / 406 | 0.0% | +1.80% | 3.7 sessions | 48 | 62 days |
| 10% price or 30 sessions | 232 / 352 | 15 / 352 | 4.3% | +3.64% | 9.3 sessions | 44 | 79 days |
| **10.5% price or 30 sessions** | **228 / 352** | **228 / 352** | **64.8%** | **+3.89%** | **9.5 sessions** | **44** | **79 days** |
| 10.5% or 30 sessions, wider screen | 498 / 962 | 498 / 962 | 51.8% | +1.57% | 11.2 sessions | 177 | 13 days |

The old 77.8% figure counted all 316 profitable trades in 406 closes. The revised default had 228 target exits, 106 stops including 14 opening gaps, and 18 time exits. Twelve trades earned a smaller profit. The average loss was 9.47% and the worst was 20.91%. The test does **not** establish a reliable 70% success rate.

Entry dates count distinct dates represented by closed trades. The gaps between them are calendar days. The longest was 528 days. The wider screen relaxed the share of stocks above their five-day average from below 10% to below 20%. It gave more entries and lower average net returns per trade. Only the stricter screen runs in Radar.

| Period | Hits / closed | Entry dates | Open at end | Mean net / trade | Account return | Max drawdown |
|---|---:|---:|---:|---:|---:|---:|
| 2011–14 | 23 / 38 | 5 | 3 | +3.43% | +14.36% | −5.74% |
| 2015 | 1 / 10 | 1 | 0 | −8.66% | −8.63% | −8.63% |
| 2016–21 | 111 / 176 | 22 | 4 | +3.56% | +78.96% | −17.25% |
| 2022 | 26 / 33 | 4 | 5 | +6.59% | +26.40% | −4.82% |
| 2023 through 29 Dec 2026 | 67 / 95 | 12 | 0 | +5.08% | +58.45% | −4.50% |

Each period starts with ₹10 lakh. Account returns include open positions at their last marks. Twelve positions were still open across the five end dates and are excluded from closed-trade statistics. A longer hold changes which future entries fit into the portfolio. Mean return per closed trade gives each trade equal weight. It is not an annualized return.

The latest period reached 70.5% on 12 dates. In 2026 alone, 7 of 13 closed trades met the goal. The three entries by date were 12, 21 and 22 January. The ten-stock portfolio concentrates exposure on a few market days. Before ranking and slot limits, 4,021 of 8,547 closed stock signals earned at least 10% net (47.0%). A stock chart shows all sequential trades for that stock. Its score can differ substantially from the portfolio.

**Cost sensitivity matters.** The model reserves about 0.3222452% of entry value plus ₹18.7974 per round trip, including estimated slippage. Stock charts use a ₹1 lakh reference trade. Portfolio returns use the actual simulated debit for whole shares. Taxes on personal gains, dividends, execution queues and interest on idle cash are excluded. Capping favorable opening gaps at the target and charging another 0.20 percentage points per trade dropped average net return to +3.49% and the share earning at least 10% net to zero. At the target, most fills had only about 0.12 percentage points to spare above the goal.

## Historical comparison with the 23 other rules

The comparison uses 2011–14, 2015 and 2022. These periods were used to check the original rule and were already known before this revision. The matching test gives every rule the same volatility filter, 10.5% price target, 2 ATR stop and 30-session limit. The other view uses each existing rule’s usual stop and 3R or 40 sessions. Both views score a hit at ≥10% net on a closed trade, even when the selected chart exit has a different target.

Strategy #24 ranked first on the share of trades reaching the goal, with 50 of 81 closes (61.7%) across ten entry dates. Its combined account return was +32.08%. Nine rules earned more with matching exits and eleven with their usual chart exits. Combined return multiplies the three independent account growth factors. It skips 2016–21. A future test on new dates is still needed.

## How the replay works

1. At a completed close, require Nifty 50 above its 200-session average, at least 200 eligible stocks, and fewer than 10% above their own five-session average. The watchlist pauses in watched-stocks mode.
2. Require two-session RSI below 10 and a 14-session average true range (ATR) of 1.5–6% of the close. Exclude a daily move over 35% in the last six sessions. Rank by 63-session return minus Nifty’s return, breaking ties alphabetically.
3. Enter at the next session’s open. Keep the stop two signal-day ATR below the fill. Count the entry as session one. Sell at the first barrier reached, or at session 30’s close. An opening gap fills at the open. When the same daily candle touches both levels after the open, assume the stop first. These are model assumptions. The [NSE trading system](https://www.nseindia.com/products-services/equity-market-trading-system) releases a triggered stop into the order book for matching.
4. For the original exit, use one signal-day ATR above entry and up to ten sessions. All variants use the same ranking, sizing and cash constraints.

- The archive uses [NSE equities from tejhq](https://huggingface.co/datasets/tejhq/indian-markets) with [split and bonus adjustments](https://github.com/tejhq/tej-bazaar) and [Yahoo Finance Nifty 50 closes](https://finance.yahoo.com/quote/%5ENSEI/history/). For each signal date it ranks trailing 63-session average turnover, keeps regular EQ shares within the first 500, and requires 260 prior stock bars. Earlier candles may include BE and BZ. It uses historical trading activity as a proxy for liquidity. Symbol changes, missing records, corporate actions and securities that stop trading can distort results. The 2023–26 test and daily screen use Market Lab’s cached list, which can favor surviving stocks.
- Each rule generates sequential signals per stock. A pending trade blocks that stock until its modeled exit, even if the portfolio lacked a slot. The simulator skips an absent next open, sorts remaining candidates by signal-day strength, buys whole shares, allows up to ten concurrent positions, and budgets at most 10% of prior equity per entry. Same-day exit proceeds cannot fund new entries. Suspended holdings keep their last observed mark.

## Local files and reproduction

[Default trades](../data/reports/swing-robustness/run-30/default-trades.csv) · [Exact 10% price target](../data/reports/swing-robustness/run-30/price-10-trades.csv) · [Original exit](../data/reports/swing-robustness/run-30/original-trades.csv) · [Wider screen](../data/reports/swing-robustness/run-30/wider-trades.csv) · [Comparison CSV](../data/reports/swing-robustness/run-30/checks.csv)

The local `run-30` directory is ignored by Git. Each period includes per-signal statistics, portfolio results, selected trades and equity ledgers. The recent comparison bundles simulated exits for strategy #24. The [historical study](../web/swing-study.json) bundles aggregates. Both use market data and simulated capital only. The original logs remain in the parent directory.

From the project root, use the Python environment with Market Lab’s requirements. This command reads only local daily candles and updates the recent study.

```sh
python -m lab.swing_challenge --publish
```

With the prepared archive already present, run the following to rebuild all five comparisons and update the dashboard file.

```sh
python -m lab.swing_challenge --all --publish
```

On a new machine, first populate Market Lab’s daily cache and prepare the older archive. Only the preparation step needs PyArrow in addition to NumPy and pandas. Omit `--download` to reuse local source files. Historical providers and local caches can change over time.

```sh
python -m lab.swing_archive --download
```
