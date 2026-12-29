# Market-wide dip in an uptrend

**Research snapshot from 29 December 2026.** Open **Swing Lab → Market-wide dip in an uptrend** just above Stocks in Radar. The panel compares the new rule with all 23 single-stock strategies. A full market scan supplies its watchlist. Using only watched stocks would change the meaning of a market-wide fall, so that mode pauses the screen. No broker orders or paper account changes occur.

For a single stock, open **Trades → Market-wide dip in an uptrend** on its daily chart. The purple price line shows the five-session average. Purple markers show signals and entries. The chart replays each qualifying signal for the selected stock, while the historical portfolio test ranks candidates across the market and allocates ten slots. The exit filter defaults to the tested ATR rule.

## What the test found

The new rule won **74 of 92 closed trades (80.4%)** after estimated costs in the expanded historical check. Those trades came from **10 entry dates**. Two of the dates were consecutive. Ten stocks can all be exposed to the same fall, so 92 trades give much less evidence than 92 independent market events. The test does not establish a future 70% win rate.

| Period | How it was used | Wins / closed | Entry dates | Win rate | Account return | Largest drawdown |
|---|---|---:|---:|---:|---:|---:|
| 2011–14 | Held back for the revised rule | 36 / 42 | 5 | 85.7% | +13.27% | −1.56% |
| 2015 | Additional check after the first two checks | 2 / 10 | 1 | 20.0% | −7.42% | −7.42% |
| 2016–21 | Development and revision | 157 / 207 | 25 | 75.8% | +33.27% | −16.22% |
| 2022 | Held back for the revised rule | 36 / 40 | 4 | 90.0% | +16.28% | −2.05% |
| 2023–29 Dec 2026 | Development and revision | 85 / 107 | 13 | 79.4% | +22.78% | −4.50% |

Each row starts with ₹10 lakh. The two original checks produced 72 wins in 82 trades. The extra 2015 test used fresh warm-up prices and the same rules. Its only entry date was 21 April, when the simulator bought ten stocks. Eight lost money, costing the basket ₹74,174.71 net of the two winners and estimated costs. There were no entries in 2011 or 2012.

Across **all five periods**, including the years used to choose rules, 316 of 406 trades won (77.8%) on 48 dates. The average gain was **4.47%**, the average loss was **7.59%**, and the worst individual trade lost **20.91%**. Average net return per trade was +1.80%. A tight target and a wider stop make frequent wins possible while leaving substantial downside. In 2026 alone, 16 of 22 trades won on only three entry dates.

## Did it beat the other rules?

The historical comparison covers 2011–14, 2015 and 2022. The table shows the closest competitors by win rate or combined account return. Switch **Compare exits** in Swing Lab for the complete table.

| Rule | Exit method | Wins / closed | Win rate | Average net per trade | Combined return |
|---|---|---:|---:|---:|---:|
| Market-wide dip in an uptrend | ATR | 74 / 92 | 80.43% | +2.25% | +21.94% |
| Volatility squeeze break | ATR | 1,039 / 1,589 | 65.39% | −0.13% | −21.05% |
| 3 down days in uptrend | ATR | 1,706 / 2,651 | 64.35% | +0.13% | +21.57% |
| 3 down days in uptrend | Chart | 238 / 522 | 45.59% | +3.17% | +379.51% |

With the **same volatility filter and exits**, the new rule ranked first on win rate and combined return. The return lead was only about 0.36 percentage points using unrounded values. It did not win every period. With the **usual chart exits**, 14 of the 23 existing strategies earned a higher combined return. For example, 3 down days in uptrend earned more in each check. The comparison uses the standard 3R / 40-session chart exit for each rule and does not optimize other exit choices.

Combined return multiplies the three account growth factors and subtracts one. It skips 2016–21, resets holdings between periods and is neither an annual rate nor a continuous portfolio history. Account returns include final marks on open positions. Only closed trades count toward win rates. An average trade percentage weights each trade equally, regardless of shares.

## What triggers a watchlist

1. Wait for a completed close when Nifty 50 is above its 200-session average and fewer than 10% of eligible stocks are above their own five-session average. Require at least 200 stocks.
2. Look for a two-session RSI below 10. Require a 14-session average true range (ATR) between 1.5% and 6% of the close. Exclude stocks with a daily move over 35% in the past six sessions.
3. Rank by the stock’s 63-session percentage return minus Nifty’s return. Break ties alphabetically. Show up to ten candidates. A live list cannot know the next opening prices or how many candidates will fill.
4. Model entry at the next session’s open. Keep the signal-day ATR fixed. For example, with a ₹100 entry and ₹3 ATR, the target is ₹103 and the stop is ₹94. Exit at the tenth session’s close if neither level has traded. A gap through a level fills at the open. If both levels trade after the open on one candle, assume the stop was hit first.

## How the experiment was run

- The first search tried 15 setups with three exit combinations in 2016–18 and 2023–25. The first candidate fell short when checked in 2019–21 and 2026. Those years then informed the revision, which compared four setups and two target sizes. The revised rule added the Nifty trend filter. Its settings stayed fixed through the historical checks, including the additional 2015 run. Older periods are retrospective checks. A prospective test remains outstanding.
- The archive uses [NSE equities from tejhq](https://huggingface.co/datasets/tejhq/indian-markets) with [split and bonus adjustments](https://github.com/tejhq/tej-bazaar) and [Yahoo Finance Nifty 50 closes](https://finance.yahoo.com/quote/%5ENSEI/history/). For each signal date it ranks trailing 63-session average turnover, keeps regular EQ shares within the first 500, and requires 260 prior stock bars. Earlier candles may include BE and BZ. It uses historical trading activity as a proxy for liquidity. Symbol changes, missing records, corporate actions and securities that stop trading can distort results. The 2023–26 test and daily screen use Market Lab’s cached list, which can favor surviving stocks.
- Each rule generates sequential signals per stock. A pending trade blocks that stock until its modeled exit, even if the portfolio lacked a slot. The simulator skips an absent next open, sorts remaining candidates by signal-day strength, buys whole shares, allows up to ten concurrent positions, and budgets at most 10% of prior equity per entry. Same-day exit proceeds cannot fund new entries. Suspended holdings keep their last observed mark.
- The model reserves approximately 0.3222452% of entry value plus ₹18.7974 per round trip, including estimated slippage, using Market Lab’s existing zero-brokerage assumptions. Personal taxes, dividends, execution queues and interest on idle cash are excluded. A second calculation capped favorable gap fills at the target and deducted an additional 0.20 percentage points per trade. Average net trade return in the expanded check fell from +2.25% to +2.04% with the original selection and sizing.
- Across all eligible stock signals before the ten-slot limit, 1,754 of 2,318 closed signals won (75.7%) in the expanded check, using ₹1 lakh to estimate costs. Another 29 were open. These signals overlapped heavily. The check is especially sensitive to what happens on a few market days.

## Local files and reproduction

[Comparison CSV](../data/reports/swing-robustness/checks.csv) · [92 checked trades](../data/reports/swing-robustness/checked-trades.csv) · [All 406 closed trades](../data/reports/swing-robustness/all-trades.csv)

The local report directory is ignored by Git. Each sample has a `-portfolio.csv` comparison, a `-selected.csv` trade log, a `-equity.csv` daily ledger and a `-v2.csv` table of individual signals before the slot limit. The dashboard bundles only [aggregate results](../web/swing-study.json).

From the project root, use the Python environment with Market Lab’s requirements. This command reads only local daily candles and updates the recent study.

```sh
python -m lab.swing_challenge
```

With the prepared archive already present, run the following to rebuild all five comparisons and update the dashboard file.

```sh
python -m lab.swing_challenge --all --publish
```

On a new machine, first populate Market Lab’s daily cache and prepare the older archive. Only the preparation step needs PyArrow in addition to NumPy and pandas. Omit `--download` to reuse local source files. Historical providers and local caches can change over time.

```sh
python -m lab.swing_archive --download
```
