# Market Lab on your phone

Open the private repository while signed in to GitHub. Bookmark the [latest report](README.md) and [five-session results](TRACKING.md). The report updates after the scheduled build at 8 am and 7 pm India time. GitHub may delay or skip a scheduled run. Check the report date and time first. The Actions tab shows the last build and can rerun a missed scan.

## How to read a stock

- **News watchlist** means the stock passed the filing, sentiment, liquidity and price checks. Up to three companies can qualify. The list can be empty.
- **0/23** means no swing rule signalled at the last completed close. A filing after that close has no price reaction yet. The sentiment score describes the text. It does not predict the chance of a price increase.
- **Swing signals** count new setups for the listed stocks only, using the desktop strategy ranking rules. They exclude simulations already holding a position. This report never places an order.
- **Scan paused** means a required source or model could not be verified. The report withholds picks. If the build fails before publishing, the earlier report stays visible with its original time.

The news scan reviews recent NSE filings and business headlines from the past 36 hours. It requires a specific filing within 24 hours, FinBERT positive sentiment of at least 80%, no conflicting reports, and current price confirmation or a qualifying pre-announcement trend. The report uses NSE closing prices and Yahoo daily bars. The [tracking log](TRACKING.md) starts with this private project. The Mac has a separate history.

## Running costs and maintenance

Use the included [GitHub Actions allowance](https://docs.github.com/en/billing/concepts/product-billing/github-actions) with paid usage blocked. Keep the repository private. This workflow uses a standard Linux runner, stops after eight minutes and saves no Actions artifacts. You can pause it in Actions by selecting the workflow, opening its menu and choosing Disable workflow.

Each publication runs the tests before rebuilding this project's report. To see older reports, open README.md and select History. Code updates from the Mac are separate from the twice-daily builds. The tracking database lives in state/forward.sqlite3 and should be preserved on updates.
