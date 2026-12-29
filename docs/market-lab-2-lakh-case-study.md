# Can a ₹2 lakh account generate ₹3,000 per trading day?

**18 December 2026 · Historical simulation, before personal income tax**

Market Lab's existing evidence does not support budgeting for ₹3,000 of daily income. Individual days reached it. Even the best 20 consecutive sessions of the highest-return swing policy gained ₹21,644 against a ₹60,000 target. The cash-stock intraday example lost money. No orders were placed.

The target is 1.5% of initial capital per trading day. At a fixed ₹3,000 withdrawal, 250 sessions require ₹7,50,000 of net profit to keep the original ₹2 lakh intact. Over the 485 sessions studied, that requirement was ₹14,55,000. The simulations retained profits and absorbed losses, with no deposits, withdrawals or leverage.

## Swing portfolio replay

I reran the [existing comparison](audit/portfolio-plan.md) with ₹2,00,000 starting cash and the original frozen inputs. The input manifest matched [the audited run](audit/astra-portfolio.json). The sample covers 496 eligible stocks and 485 Nifty sessions from 1 January 2025 through 17 December 2026. Each row uses its own ₹2 lakh account. The four results cannot be added together.

| Selection policy | Net change in equity | Average per session | Largest peak-to-trough decline | Net change under higher costs |
|---|---:|---:|---:|---:|
| Highest-ranked rule for each stock | +₹41,679.65 | +₹85.94 | 15.62% | +₹9,710.32 |
| Top two eligible open rules per stock | +₹21,051.61 | +₹43.41 | 7.69% | +₹133.03 |
| VCP with Nifty filter | −₹3,550.86 | −₹7.32 | 5.61% | −₹8,247.72 |
| Golden cross selected on pre-2025 history | −₹3,801.81 | −₹7.84 | 10.72% | −₹17,009.12 |

Equity includes cash and open positions at their last available marks. The Nifty price index gained 8.52% over the same period, excluding dividends and fees. The stock-specific winner gained 20.84% in the base case and 4.86% under stress. Its approximate 95% block-bootstrap interval for excess return versus Nifty was −37.1 to +59.3 percentage points at base costs. A repeatable advantage remains unproven.

### Where the profits came from

The highest-return policy had 94 winning and 145 losing closed trades. Winners averaged about ₹1,799 and losses averaged ₹903. The gains depended on the larger size of winners. The strategy could still lose money for extended periods. January 2025 alone lost ₹16,198 in portfolio value.

| Measure for the highest-return policy | Base | Higher costs |
|---|---:|---:|
| Total completed trades | 239 | 235 |
| Total profit on completed trades | ₹38,159.57 | ₹7,143.10 |
| Days without any exits | 314 | 316 |
| Days with at least ₹3,000 in net closed profits | 13 | 4 |
| Days with at least ₹3,000 in equity gains | 2 | 1 |
| Days with at least ₹3,000 in equity losses | 11 | 11 |
| Best rolling 20 sessions by net closed profits | ₹17,680.80 | ₹15,192.48 |
| Best rolling 20 sessions by equity change | ₹21,644.31 | ₹15,138.20 |

The [daily ledger](market-lab-2-lakh-daily.csv) gives rupee amounts and exit counts. Daily change includes movements in open positions. Closed P&L assigns a trade's entire net result to its exit date. Adding the two measures double-counts gains. Neither measure establishes how much a broker makes available to withdraw on that date.

**Example from 15 May 2025.** Two simulated 20 EMA pullbacks closed that day. Ten BHARTIARTL shares entered on 12 March earned ₹1,698.74 at the time exit. Twenty ASTERDM shares entered on 8 April earned ₹2,396.65 at the target. The combined ₹4,095.39 took weeks to accumulate. Total portfolio value rose by ₹1,091.89 that day. On 27 January 2025 the same policy booked a ₹4,324.91 net loss.

## Same-day cash-stock test

The frozen five-minute files contained one cash equity, AZAD, and two indices. Market Lab's default index opening-range breakout had eight simulated trades totaling approximately −3.2 times the individual trades' risk units. Index candles cannot establish executable prices or affordable futures quantities. I excluded those trades from the rupee calculations.

For AZAD I applied the existing 15-minute opening-range rule as a separate experiment. Use the first eligible long or short each session, with the intraday trend filter, next five-minute open, range-midpoint stop, 3R target and 15:15 square-off. R means the distance from entry to the initial stop. Use whole shares, reserve estimated round-trip costs, apply the app's 0.2R cost ceiling and cap exposure at the lower of available equity and ₹2 lakh. The two sizing cases are alternatives.

| 18 September to 17 December 2026 | Stop risk plus costs capped at 0.5% of budget | Largest affordable position |
|---|---:|---:|
| Scorable sessions including 19 with no trade | 60 | 60 |
| Winning / losing trades | 17 / 24 | 17 / 24 |
| Days gaining at least ₹3,000 | 0 | 5 |
| Best / worst day | +₹2,520 / −₹999 | +₹7,117 / −₹4,099 |
| Net result after estimated costs | −₹5,172 | −₹12,648 |

One additional session, 15 October, lacked three consecutive candles during a trade. I excluded that result and carried the prior balance forward. Even assuming a full target fill for the missing path and recalculating subsequent sizes, the two samples lost approximately ₹2,577 and ₹2,858 respectively. A stop fill instead produced losses of ₹6,080 and ₹16,151. This is a small single-stock illustration. No inference about the whole market follows from it. Short availability, actual spreads, queue position and fills remain unverified.

## Using the existing app for a paper test

1. After the close, check **Data & Downloads** for current stock and Nifty bars. On the daily chart open **Trades → Top 5**. For the highest-ranked policy record only a fresh **SIGNAL** from the first-ranked rule with at least three completed historical trades. Keep the selected 3R or 40-session exit. Skip stale data and earlier entries already marked **OPEN**.
2. Record the decision and original stop before the next session. The replay prioritizes 63-session relative strength versus Nifty, with ticker as a tie-breaker. Use the next observable opening price for a paper entry. Do not use the prior signal close as a fill. Skip unavailable opens and invalid stops. Record missed opportunities too.
3. To reproduce the study's limits, allow ten positions, one symbol allocation up to 10% of opening equity including estimated charges, and initial price risk up to 0.5% per symbol. At ₹2 lakh these start at ₹20,000 and ₹1,000. Size down to the whole-share limit that satisfies both. Gaps and costs can increase losses beyond planned price risk.
4. For example, a ₹500 paper entry and ₹475 stop allow 40 shares by price risk, but only 39 fit the ₹20,000 allocation after costs. At ₹575 the modeled 3R gain is ₹2,925 gross and about ₹2,843 net. Even a full target win can fall short of ₹3,000. Record the first stop, target or 40th-session exit and reconcile costs.
5. Keep a dated spreadsheet of all sessions, including zeros. Track closed profits and total equity separately, with the CSV as a template. The browser shows individual stocks. The multi-stock allocation here comes from the offline audit runner. A manually selected watchlist tests a different universe.

### Decision and limitations

Keep this as a paper experiment. The best historical return was identified after comparing policies, exceeded the study's 15% drawdown limit and dropped below Nifty under stress. The original 252-session forward protocol also requires at least 100 closures, 30 stocks and 30 observed paper fills. Keep the rules fixed and evaluate the sealed sample once. A positive result on those checks alone would still leave the daily income target to verify.

Swing costs follow the [audit assumptions](audit/portfolio-results.md). Stress doubles modeled statutory and fixed depository charges, adds 0.10% adverse slippage per fill and caps favorable target gaps at the target. Sizing and trade selection can change. Intraday charges use [the engine's stock model](../lab/engine.py) on actual entry notional. Broker contract notes were unavailable. The history lacks a complete delisted-stock archive and point-in-time membership. The sample was previously researched. As wider context, [SEBI's July 2024 study](https://www.sebi.gov.in/media-and-notifications/press-releases/jul-2024/sebi-study-finds-that-7-out-of-10-individual-intraday-traders-in-equity-cash-segment-make-losses_84948.html) found seven in ten individual equity cash intraday traders lost money in FY23.

To reproduce the swing scenarios from the project root with the original trusted frozen cache, run this in the project environment. It changes capital only in the temporary Python process.

```python
from pathlib import Path
from lab import audit_walk

audit_walk.CAPITAL = 200_000
summary, ledgers = audit_walk.comparison(Path("../audit-work/data/bars"))
for policy, cases in summary["results"].items():
    for label, metrics in cases.items():
        print(policy, label, metrics["net_return_pct"], metrics["max_drawdown_pct"])
```
