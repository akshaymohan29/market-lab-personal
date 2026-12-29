# Can ₹1 lakh earn ₹20,000 each month?

The monthly momentum simulation reached **20% in zero of 47 full months** from January 2023 through November 2026. It earned ₹20,000 once, in December 2025, when it started the month at ₹1,91,824 and gained 11.67%. The historical results do not support a monthly income plan.

## Research and rule

[IIM Ahmedabad's research on Indian equity factors](https://faculty.iima.ac.in/iffm/legacy/four-factors-India-90s-onwards-IIM-WP-Version.pdf) studies momentum as a factor and discusses liquidity and survivorship. [NSE Indices' Nifty200 Momentum 30 methodology](https://www.niftyindices.com/Methodology/Method_NIFTY_Equity_Indices.pdf#page=166) uses volatility-adjusted six- and twelve-month price returns. Market Lab borrows that ranking idea. Its universe, portfolio size, trend filter, weighting and monthly schedule differ from the index. Neither source establishes a 20% monthly return for this algorithm.

1. At the first completed Nifty session of each month, check whether Nifty closed above its trailing 200-session average. Otherwise target cash. Between reviews the portfolio can remain invested through a decline.
2. For each cached stock, add its trailing 126- and 252-session percentage changes and divide by the standard deviation of daily returns over the last 252 sessions. Keep up to ten positive scores, highest first, breaking ties by symbol. The screen requires all three endpoints, at least 251 of 253 closes with positive volume, positive volatility and no observed price jump over 35%. Missing closes and their adjacent returns are omitted from volatility.
3. Keep shares that remain selected. Sell departures at the following session's open. Buy additions one further session later, using whole shares, available cash and a budget of up to 10% of decision equity per new holding. Weights can drift. There is no leverage, daily stop, profit target or withdrawal. A 20% target is measured only after the fact.
4. Reserve estimated round-trip costs at purchase. The [existing delivery model](../lab/swing.py) charges about 0.322% plus ₹18.80. Adding ₹52 approximates an extra two ₹20 orders plus GST and the difference in depository charges using [Upstox's published rates](https://upstox.com/brokerage-charges/). This is an illustrative estimate applied to all years. Actual contract notes, gaps, partial fills and taxes can change results.

## Historical evidence from the local cache

The 21 December 2026 run used 507 cached stock files, Nifty dates and completed daily data through 18 December. The last month contributes to the ending balance and daily drawdown but is excluded from full-month counts. All gains include open holdings.

| Measure | Result |
|---|---:|
| Ending value after reinvesting from January 2023 | ₹2,03,644.50 |
| Nifty price index on the same starting amount | ₹1,42,105.07 |
| Ending value with another 0.10% adverse price change on each buy and sell | ₹1,97,742.82 |
| Largest peak-to-trough fall | 28.11% |
| Best and worst full months | +19.71% and −17.07% |
| Median full month | 0.00% |
| Losing months | 13 of 47 |

The longer result depends heavily on the starting date. A second comparison started every policy in cash with **₹1 lakh on 1 January 2025** and ended on **17 December 2026** using the frozen audit cache. The same ₹52 cost adjustment was applied to each stock purchase. All stock simulations missed 20% in every full month in this window.

| Simulation over 485 sessions | Ending value | Maximum drawdown |
|---|---:|---:|
| Nifty price index, before costs | ₹1,08,524 | 15.56% |
| Monthly momentum | ₹1,07,468 | 10.55% |
| One daily candidate from the stock's highest-ranked rule, Nifty above 200-day average | ₹1,03,297 | 7.52% |
| VCP with Nifty filter | ₹97,717 | 6.16% |
| Top two eligible open rules | ₹87,116 | 16.19% |
| Highest-ranked rule per stock | ₹87,067 | 18.73% |
| Training-selected Golden Cross | ₹86,769 | 16.15% |

The [audit rules](audit/portfolio-plan.md) define the comparison strategies. The one-candidate variant retains only the strongest 63-session relative strength among the eligible bullish-market signals before allocating. The two windows overlap and have already been researched. Neither is an independent forward test.

**Data limits.** The historical universe uses the current cache and lacks historical membership and delisted stocks. Prices may reflect corporate actions inconsistently. The model assumes opening fills and uses daily volume to reject untradable bars. Missing sales retry, delaying purchases until all departures can be sold or a new monthly list supersedes them. Missing buys are skipped. The long run carried older marks for 77 holding-days, 74 from FORCEMOT, and had 69 delayed sale attempts. Both portfolio and Nifty comparisons exclude dividends, cash interest and personal taxes. [NSE Indices explains the difference between price and total returns](https://www.niftyindices.com/resources/index-concepts/total-return-index).

## Running the paper account

In Swing Lab open **Monthly momentum**. Refreshing the historical report reads all cached stocks, even if background downloads are limited to a watchlist. A fresh Nifty file alone cannot establish stock coverage. The optional **Start ₹1 lakh paper account** button starts in cash on the latest completed session. New monthly decisions begin after activation. The local account file keeps simulated fills and positions through restarts. Repeated starts preserve it.

Leave the server running through the after-close Radar scan with stock and Nifty downloads current. Missed monthly decisions are skipped. Previously recorded plans can be replayed from completed daily bars after downtime. These prices are simulated. On a decision or pending execution day, low current coverage can pause tracking. Check **Data & Downloads** and use **Refresh paper tracking** if behind. The system cannot send broker orders.

To reproduce the main replay in the project environment, run `.venv/bin/python -c 'from lab import momentum as m; print(m.report())'`. The result moves with the cache. The additional slippage scenario is available as `m.replay(*m.panels()[:3], slip=0.001)`.
