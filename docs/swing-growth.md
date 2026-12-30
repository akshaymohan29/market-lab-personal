# Strategy 24 growth experiment

The existing strategy remains available. In Swing Lab, select **Revised experiment · 20.5% target** under strategy 24. The revised simulation and its own trade history appear by default. Select **Previous version** to inspect the earlier results. The revised stock exit appears in the chart selector after restarting the Python server.

The dashboard keeps the dated watchlist and three performance figures visible. **Trade history** opens the closed trades, including losses, with stock links to their charts and full details. **Rules and settings** contains the version selector and technical filters. The training headline and comparison tables remain in the saved research and are omitted from this compact view.

## Revised rules

- Nifty must close above its 200-session average.
- At least 200 stocks must have valid breadth readings. Fewer than 80% may be above their five-session averages.
- A stock must close above its 50-session average, with that average above its 200-session average.
- Two-session RSI must be below 20. Its 63-session return must exceed Nifty’s by at least 10 percentage points.
- ATR must be between 1.5% and 6% of the close. The existing six-session exclusion after a daily move exceeding 35% remains.
- Rank qualifying stocks by relative strength and enter at the next market session’s open.
- Use a fixed target 20.5% above the actual entry, a stop two signal-day ATR below it, or the 30th session’s close. The entry session counts as session one.
- Buy whole shares using available cash. Hold at most five positions. Each entry has a maximum budget of 20% of equity and planned stop risk of at most 2% of equity. Opening gaps and costs can exceed planned stop risk.
- A trade meets the original goal only if it earns at least 10% net within 30 sessions. Smaller gains and losses remain in all statistics.

The execution assumptions match the chart engine. Opening gaps fill at the open. When a daily candle touches both barriers after the open, the stop takes precedence. Sale proceeds cannot fund another entry at that same session’s open.

## What the research established

Tests used cached completed prices through **29 December 2026**, with estimated delivery costs and no borrowing.

Sixteen declared configurations varied breadth, relative strength, price target and position count. They were compared on 2023–24. The configuration published here had the most six-month doubling periods in that training sample. An initial choice based on median return was also tested, and lost 17.34% on the later 2025–26 period. That failure remains in the local research report.

| Measure | Revised experiment |
|---|---:|
| Best training six months, 17 April–17 October 2023 | +116.74% |
| Training six-month periods that doubled | 21 of 369 |
| Separate 2025–26 account return | −5.75% |
| Separate 2025–26 maximum drawdown | −22.35% |
| Separate 2025–26 six-month periods that doubled | 0 of 369 |
| Continuous 2023–26 latest six months | +10.99% |
| Continuous 2023–26 median six months | +4.07% |
| Continuous 2023–26 maximum drawdown | −27.33% |

The continuous account gained 159.59% across almost four years. This is a different measurement from its best six-month gain. A fresh account starting in 2025 has different whole-share sizes, so its latest six-month return is 10.91%.

A separate comparison selected among 32 configurations using 2016–21 historical data. That selected rule lost 4.42% during 2022 and did not double in a six-month period during its 2023–26 check. Those results remain included in the published research metadata.

The experiment exceeded 100% in part of the training history and **failed the later doubling test**. It does not establish a dependable 100% return or a 70% goal-hit rate. These dates have been inspected during development. The overlapping windows are not independent tests, and this is not an untouched forward test. The recent universe uses surviving cached symbols and can favor surviving companies.

## Reproduction and updates

Run these commands from the project root with the existing Python environment. They read cached market data and write research reports.

~~~sh
python -m lab.swing_growth
python -m lab.swing_growth --extended
python -m lab.swing_growth --publish
~~~

The first two retain every candidate result under data/reports/swing-robustness/growth-revision. The final command publishes the chosen experiment, including losing trades and later results, to web/swing-growth.json. Its frozen training metadata is also bundled there so a subsequent full daily scan can refresh the current simulation without requiring the original archive.

After a new completed full scan, the revised report updates alongside the earlier comparison. The report date remains visible while a refresh is pending.
