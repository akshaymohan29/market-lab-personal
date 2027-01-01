# Market Lab: an NSE market dashboard you run on your own computer

[Resume development](#session-handoff) · [Start the app](#run) · [Upstox live charts](#upstox-live-charts) · [Radar alerts](#radar-alerts) · [Use the calculator](#starting-amount-calculator-12-december-2026)

[News Picker](#news-picker) · [Connect Meta Muse to the Market Lab API](docs/muse-market-lab-api.md)

Beginner guide: [Market Lab Beginner Handbook](docs/Market-Lab-Beginner-Handbook.pdf). See chapter 8 for a step-by-step VCP walkthrough from chart data date to setup state, ranking, simulated trade, stop and target.

A free, open-source dashboard for the Indian stock market. It runs on **your** computer, fetches **public**
data, and does every calculation locally. Nobody sends you tips:
you look at the market and decide for yourself.

> **Educational software, not investment advice.** The authors are not SEBI-registered investment advisers or
> research analysts. Patterns, backtests and research notes are produced by fixed rules from public data and may be
> wrong or delayed. Backtests are not promises: past results do not predict future returns. You are responsible for
> every trade you take.

![Smart Money: every F&O stock's move since the open, the strongest and weakest stocks, sectors and live tiles](docs/smart-money.jpg)

<table><tr>
<td width="50%"><img src="docs/swing-chart.png" alt="Daily chart with the swing rules' past signals, stop and target boxes, and the current setup"><br><sub><b>Charts:</b> past signals of the swing rules with stop/target boxes, and where today's setup stands</sub></td>
<td width="50%"><img src="docs/research-note.png" alt="Plain-language company note: business, results, valuation"><br><sub><b>Research note:</b> what the company does in plain words, quarterly results and valuation from NSE filings</sub></td>
</tr></table>

![Sector Map: which sectors are beating Nifty today](docs/sector-map.jpg)

⭐ **If this helps you, please star the repo.** It helps other traders find it.

## Quick start (no coding needed)

**You do not need Claude or any AI subscription.** No paid account of any kind. This is ordinary free software that runs on your own computer.

**What you need**
- Any Windows, Mac or Linux computer with an internet connection
- **Python** (free) from [python.org/downloads](https://www.python.org/downloads/)
  - On Windows, tick **"Add python.exe to PATH"** at the bottom of the installer
- About **1 GB** of free disk space, and **10-20 minutes** for the first setup

**Windows**
1. Click the green **Code** button at the top of this page, then **Download ZIP**
2. Right-click the ZIP file and choose **Extract All**
3. Open the **extracted** folder (not the ZIP itself) and double-click **`install.bat`**. The first run takes 10-20 minutes; keep the window open
   - If a blue **"Windows protected your PC"** box appears, click **More info**, then **Run anyway**. It shows for any script downloaded from the internet
   - If it says Python was not found, install Python from python.org with **"Add python.exe to PATH"** ticked, then run `install.bat` again
4. When it finishes, double-click **`run.bat`**. The dashboard opens in your browser at **http://localhost:8810**

**Mac**
1. Click **Code**, then **Download ZIP**, then double-click the ZIP to unpack it
2. Open **Terminal** (press Cmd+Space, type "Terminal") and run:
   ```bash
   cd ~/Downloads/market-lab-main
   bash install.sh
   ```
3. After that, start it any time with:
   ```bash
   cd ~/Downloads/market-lab-main && bash run.sh
   ```

The dashboard keeps running while the window (or Terminal) stays open, and prices update on their own.
To refresh the history and re-run the backtest, run `install.bat` (Windows) or `bash install.sh` (Mac) again.

## Live prices: Free data, Upstox, or Angel One

Use **Live prices** at the top of the dashboard to choose **Free data**, **Upstox**, or **Your own Angel One API**.

To use Upstox across the dashboard, start Market Lab with `bash run.sh --upstox` and choose **Upstox**. Smart Money, Sector Map, and regular charts use the streamed prices for supported symbols and indices. The dashboard follows your **Only watched stocks** setting and shares one connection with the dedicated 1-minute chart and pinned stocks. News, historical research, replay, and public fallback prices keep their usual sources.

The dashboard subscribes over the stream. It does not request historical candles for every stock. Connection setup and the backfill for a dedicated live chart still count against the shared usage budget. At the 80% cutoff, the stream pauses and the dashboard switches to free prices. The configured budget is shared with IndiaTrade. See the [Upstox setup](#upstox-live-charts) for the token and local usage details.

The screenshots and video below show the original Free data and Angel One controls.

### Daily FII and DII activity

Select **FII / DII** next to **Replay** in Smart Money to show or hide the strip beneath the three index cards. It starts off and remembers your choice in the browser. Cyan **Net buy** and orange **Net sell** show the difference between gross buying and selling, in ₹ crore. Reports from the same date share a date label and the comparison bars use the same scale. Reports from different dates keep their own labels. **High** marks net activity whose size is at or above the 90th percentile of up to 60 earlier reports. It needs at least 20 earlier reports.

The strip shows market-wide cash totals and is hidden during intraday Replay. Today's report becomes eligible at **18:30 IST**. Until Upstox publishes it and Market Lab fetches it, the strip shows the latest available date. A morning request for a missing previous report can use the authenticated API's allowance for that day. [Upstox cash report](https://upstox.com/fii-dii-data/)

The strip caches reports locally. With an Upstox Analytics Token, it uses the API and makes at most one request per group per IST day across tabs and restarts. The app honours the shared 80% cutoff and provider cooldown. A request blocked locally can retry after the pause. A failed request that reached Upstox counts for the day and the strip shows a refresh error. Without a token, the strip checks Upstox's public cash report when a session is missing and retries at most once every five minutes.

[See the toggle and colour labels in the Smart Money screenshot](docs/fii-dii-smart-money.png).

![The Live prices bar at the top of the dashboard: Free data or your own Angel One API](docs/live-prices-bar.jpg)

[![Watch the 2-minute tutorial: free data or your own Angel One API](docs/live-prices-tutorial.jpg)](docs/live-prices-tutorial.mp4)

▶ **[Watch the tutorial video (2 min)](docs/live-prices-tutorial.mp4)**

| | 1. Free public data (default) | 2. Your own Angel One SmartAPI |
|---|---|---|
| Account needed | None | An Angel One demat account (SmartAPI itself is free) |
| Where prices come from | [Yahoo Finance](https://finance.yahoo.com/) (charts, intraday candles) and the [NSE website](https://www.nseindia.com/) (quotes, index lists, filings) | Angel One's WebSocket feed, straight from the exchange |
| How fresh | Fetched every few seconds; can be a few seconds to a minute or more behind | Tick-by-tick, pushed to the page 4 times a second |
| Coverage | Everything on the page | About 500 stocks + Nifty, Bank Nifty, Fin Nifty, Midcap Select, Sensex on one connection |
| Limits | Public sites sometimes slow down or block heavy use | No Yahoo/NSE website limits |

**Benefits of using your own API:** real-time prices instead of delayed ones, Smart Money / Sector Map / charts move the
moment the price moves, today's 1-minute candles are built from real ticks, and nothing depends on public websites
that can slow down. The app only reads market data; it never places orders.

![The Live prices panel: free public data or your own Angel One API](docs/live-prices.jpg)

**How to get your Angel One keys (about 5 minutes)**
1. Log in at [smartapi.angelone.in](https://smartapi.angelone.in/) with your Angel One client code (sign up there once if asked).
2. Open **My Apps** → **Create an App** → choose **Market Feeds API**, any name, redirect URL `https://127.0.0.1`, save. Copy the **API key**.
3. Open [smartapi.angelone.in/enable-totp](https://smartapi.angelone.in/enable-totp), enter your client ID, PIN and the OTP, and copy the **text key shown under the QR code** (your TOTP secret).
4. In Market Lab, click **Your own Angel One API** at the top, paste the API key, client code, MPIN and TOTP secret, and click **Test & save**.

**Your keys are safe:** they are checked with a real Angel One login before anything is saved, and then stored only
on your computer in `data/settings.json`. They are sent to one place, Angel One's own login server; the page never
shows them again; the `data` folder is never uploaded to GitHub. Switch back to free data or delete your keys from the
same panel at any time.

## What's inside

- **Search stocks** in the dashboard and Portfolio headers finds companies by name or NSE ticker and opens their daily charts.
- **Bookmarks** opens your saved stocks from the dashboard toolbar. Star a stock on its chart or in Sector Map. Click its ticker in Bookmarks to reopen the daily chart, or click its filled star to remove it. The browser and desktop app share one saved list on this computer. To import earlier stars, open Market Lab once in the same browser profile and at the same address where you saved them.
- **Smart Money:** every F&O stock's move since the open, the waterfall of strongest and weakest stocks, sector chips,
  live tiles, and smart-money structure (break of structure, order blocks, fair-value gaps, liquidity sweeps).
- **Smart Money Replay:** pick any saved day and replay the tape minute by minute (Play, speed 1-8x, time slider).
  The 5-minute history grows every evening while the dashboard runs.
- **Intraday research:** use Smart Money to find strong or weak stocks since the open, then inspect their 5-minute candles. **NIFTY → 5m → Trades → ORB 15m** shows simulated index longs and shorts. SENSEX and the other supported indices can also show both directions when intraday data and qualifying signals are available. Individual stock trade overlays show long-only daily swing simulations across chart intervals.
- **Sector Map:** which sectors are beating Nifty today, this week and this month; drill into a sector and its stocks.
- **Charts:** 1-minute to daily candles with the smart-money layers. Stock charts open on the daily view and show
  the swing rules' past signals with their stop and target boxes (you can switch this layer off).
  The strategy picker numbers up to five rules for the current stock. It ranks average net R after costs
  across at least three closed trades, with one position open per rule. The 23 single-stock rules use
  `rr3_40` for ranking. Market-wide dip uses its 10.5% price target and 30-session limit.
  Selecting a numbered rule applies that exit. The starred VCP row uses its Nifty 200-day market filter.
  Turn on **Trades** in a stock chart to see how many rules qualify or why ranks are unavailable.
  On the daily chart, changing the strategy updates its price lines, readings and simulated trades.
  **SIGNAL** marks the signal close while the next opening price is unknown. **OPEN** shows the simulated
  entry and initial stop, plus a target when the selected exit uses one. **FORMING** is a VCP preview.
  **View details → Price by session** plots each completed daily close during the trade. The dashed line marks entry. Hover to see the date, price and signed percentage move from entry before costs. A closed trade's line ends at its recorded simulated exit fill. The return summary above the graph includes modeled costs.
  Click a **SIGNAL** row, its date or **View details** to open the pending signal's date, estimated entry, stop, target, risk per share, selected exit and available setup context. Entry and returns remain marked pending until a simulated fill exists.
  New to the chart? Follow the [VCP beginner walkthrough](#vcp-beginner-walkthrough).
  From Upstox Live, **Top 5 in chart history** opens daily history for the selected stock.

  **Finances & Valuation** shows the recorded high and low with dates, the NSE listing date and the original first-day NSE opening price. Highs and lows account for splits and bonuses. Full listing history is required for the all-time label; otherwise the available range is labelled recorded. Generated per-stock records stay local and are excluded from Git.

  When the main history omits the listing day, the app checks the dated NSE bhavcopy and official ticker-change records. Listing prices have a separate local cache so older server responses can still display verified prices. Missing or temporarily unavailable archives receive an explicit status. Recovering a listing-day price leaves the high/low coverage dates unchanged.

  If no traded quote is found on the listing date, the lookup checks the following seven calendar days. A later quote is labelled **First recorded price**, with its actual date, while **NSE listing date** remains unchanged. If those exchange records still cannot verify a quote, the price remains unavailable.

### Market-wide dip in an uptrend

Open **Swing Lab → Market-wide dip in an uptrend** above Stocks in Radar. Strategy #24 counts a hit when an individual trade earns **at least 10% after estimated costs within 30 trading sessions**. The table shows each simulated sale, including smaller gains and losses. Filter by closing year or result to inspect individual trades. The default simulates a 10.5% price target, a stop two average true ranges below entry and a maximum hold of 30 sessions. Charts also offer an exact 10% price target and the original one-ATR exit. The [historical test and trade logs](docs/swing-breadth.md) compare the results with the other 23 rules.

The **Revised experiment** adds more frequent relative-strength pullbacks, a 20.5% target and five positions with planned stop risk capped at 2% of equity per entry. Its best training six months gained 116.74%. Its later 2025–26 account test lost 5.75% and did not double in six months. Both versions remain selectable. Read the [growth experiment results and limitations](docs/swing-growth.md).

Charts remember the chosen version when switching to another strategy and back. **Experimental revision** and **Earlier version** are labelled separately in the selector and trade details because their entry rules and targets differ.

### Swing opportunities

Open **Swing Lab → Swing opportunities** above Stocks in Radar. Select **₹3 lakh · Reinvest profits**, choose **70 / 30** or **50 / 50**, then click **Start paper test** once. With 70/30, the starting budgets are ₹2,10,000 and ₹90,000. Each new order uses current equity and available cash. Sales return proceeds to the account for future entries. Open positions keep their original share count, stop and target.

The daily scan looks for stocks in an uptrend that close above their prior 20-session high on at least 1.5× the prior 50-session average volume. Nifty must be above its 200-day average. The app ranks eligible stocks by how much they outperformed Nifty over 63 sessions and uses the strongest signals for free slots.

| What Swing opportunities shows | How to read it |
| --- | --- |
| **Reference only** | The latest scan found a qualifying stock. The account is waiting for a new entry decision, for example after a start during trading hours. |
| **Queued** | A paper order is scheduled for the next trading session's open. The next completed daily candle lets the app check the opening fill and size the entry. |
| **Open** | The stock is held in the paper ledger until it hits the initial stop, the target at three times initial price risk, or the 20-session limit. |
| **Profit breakdown** | Compare each open stock's buy price with the last completed close. The simulator deducts estimated buy and sell costs once at entry. Open gains and losses can change. Closed trades contribute their realised result. |
| **Daily performance** | Each day's rupee and percentage changes use the previous trading session's closing value. Total P&L measures the gain or loss since the account started. Totals include money withdrawn. Older dates use saved trades and cached closing prices. Missing values appear as a dash. |
| **Closed trades / Skipped entries** | Expand the closed trades to check each sale price, exit reason, costs and net result. The skipped count records entries that failed opening risk or affordability checks. |

Check the ledger after the scan around **4 PM IST**. The shortlist can change daily. A held position follows its own exit rules. Use **Monthly performance** for changes in equity and **Max drawdown** for the largest fall from a prior daily equity peak. The **₹1 lakh · Monthly withdrawals** account runs separately. Both plans lock their allocation at start. Keep the server running for the scan and the dashboard open for notifications. All orders in these accounts are simulated. [Rules, research and limitations](docs/swing-opportunities.md) · [Original 64 historical comparisons](docs/swing-opportunity-results.csv)

### Monthly momentum paper test

Open **Swing Lab → Monthly momentum** to test ₹1 lakh against two separate goals, a ₹20,000 monthly gain and a 20% monthly return. The simulator reinvests gains, so the two goals can diverge. The expandable panel shows monthly changes in portfolio value after estimated costs, losses, maximum drawdown and a Nifty comparison. It reads local completed daily candles and never places orders.

**Start ₹1 lakh paper account** optionally tracks future decisions in `data/momentum-paper.json`. Keep Market Lab running with daily downloads current for the after-close Radar scan. The first decision is on the next month's first completed session. [Research, assumptions and historical results](docs/monthly-momentum.md).

### VCP beginner walkthrough

1. Open a stock and use **D** for daily candles. Check the chart's data-through date.
2. Turn on **Trades** and select the starred **VCP tightening break**. The star identifies the VCP version with the Nifty 200-day filter.
3. Read the setup state. **FORMING** means the pattern is close and has not triggered. **SIGNAL** means a completed daily candle triggered it, with simulated entry waiting for the next session's open. **OPEN** is a simulated entry already in progress. **CLOSED** is a completed simulation.
4. Check the trigger, entry, initial stop and target as applicable. **FORMING** shows a trigger level. A **SIGNAL** does not yet know the next opening price. **OPEN** shows its simulated entry. These rule levels are useful for understanding the setup, but they do not predict the next price move.
5. Open **Top 5** to see how eligible strategies performed on this stock's own past trades. Compare rank, average net R, win rate and trade count. Rankings use the same 3R or 40-session exit. They summarize history and do not predict the outcome of the current setup.
6. Click **View details** on an open trade for the signal date, entry date, sessions held, sessions remaining, stop, target, latest close and return after modeled costs. Hover over **Price by session** to see how far the price moved from entry on each day.
7. Before making a decision, check the daily data date and Nifty filter, and work out the rupee loss at the initial stop. Practice with paper trades and record outcomes while learning.

The VCP rank describes how its historical sample compared with other rules for that stock. The setup state describes what the rule sees in current completed data. Keep those two readings separate when studying a possible trade.
- **Starting amount calculator** lets you replay a stock's swing trades with a rupee budget, filter by entry year and compare reinvesting the balance with using a fixed budget per trade.
- **Data & Downloads** shows which downloads are running, when the last candle completed and whether the provider's prices are delayed. You can refresh a single chart or limit background downloads to watched stocks.
- **Research note under every stock chart:** what the company does in plain words, results for the last quarters
  (from NSE filings), valuation against its sector, peers, which parts of the economy move it, and a strengths /
  weaknesses list built from the numbers.
- **Swing Lab:** a backtest of 23 swing strategies on 5 years of daily data **that you run yourself**, a radar of
  stocks whose pattern is forming, and what kind of stocks the rules worked best in, on your data.
- **Portfolio analyser** imports a holdings screenshot, CSV or manually entered rows, then calculates position weights and reviews confirmed swing plans.

## Portfolio analyser

Open **Portfolio** on the browser dashboard. Add one or more PNG or JPEG screenshots of a holdings table. The first importer supports the split-row layout with a stock name, share count and average price on the left, and market price, return and position value in columns on the right. Use **View source** beside a row to check the screenshot. CSV with `name,symbol,quantity,average,price,kind` columns and manual entry are available as alternatives. Name or ticker, quantity and average cost are required. Kind and the snapshot mark are optional.

Review the extracted entries, suggested tickers and row count before running the analysis. If the extracted average cost conflicts with the displayed row value and return, the importer leaves it blank. Use **View source** to enter the average from the screenshot. Enter the broker total if available to check whether the uploaded rows reconcile. The valuation uses either your snapshot prices or the latest completed close in the local cache. It displays the coverage and calculates weights and unrealised returns for priced holdings. OCR uses Apple Vision on your Mac and compiles a small helper on first use. The original images stay in the active browser tab and local recognition request. Closing the page clears the unsaved snapshot. No model download or Upstox requests are used.

**Portfolio bookmarks** save the holdings, snapshot fields and entry plans under a name in the local `data/portfolio-bookmarks.sqlite3` database. Enter a name and choose **Save bookmark**. Later, select it from **Saved portfolios** and choose **Load**. Load restores the inputs so you can check the quantities and run a fresh analysis. The file uses local access permissions. It stores no original images, calculated results or broker credentials. Image previews stay available only in the tab where you imported them. **Delete** removes the saved bookmark.

**Add plan** takes the actual entry fill and initial stop for a holding you entered at the session open. The first version reviews the fixed 3R target and 40-session exit with completed daily bars. The result lists the first exit condition, simulated price when available and coverage limits. Positions with an unconfirmed entry or missing price history receive a review or incomplete-data status. Holdings declared as funds or other instruments can be valued with a snapshot price. Swing rules apply to confirmed NSE equities.

**Portfolio Review Alerts** checks the bookmark selected under **Saved portfolios**. Choose **Check now** after setting the stop distance, or leave the default at 2%. A nearby stop means the completed close is above the recorded stop by at most that percentage of the stop price. The amount shown multiplies the per-share difference by the saved share count and excludes fees and price gaps. Exit alerts show the first completed session that met the recorded stop, 3R target or 40-session limit. The price shown is the simulated exit. **Review plan** means the saved plan or symbol needs checking. **Data incomplete** means available bars could not verify the plan. Keep your bookmark updated when quantities change.

The panel checks once per minute while visible and highlights newly detected stop and exit alerts in the page. Its source is the local daily cache. It makes no Upstox requests and places no orders. Use **Data & Downloads** to check cache freshness. Concentration uses only holdings with the expected completed close and reports the share of priced value with a known equity sector. The 10% fall example changes only the largest priced holding.

The historical comparison shows VCP, Bull flag and 20 EMA pullback for verified equity symbols with enough cached history. It shows the earlier and later sample counts and average net R independently of the holding's plan. Values are historical and the plan status does not place an order. See the [portfolio case report](docs/portfolio-analyzer-case-report.md).

## Radar alerts

Open **Radar alerts** beside **Data & Downloads** or in **Stocks in Radar**. The bell covers general stock simulations and events from the two Swing opportunities accounts. Search **Current** for a stock or strategy. Use **`reinvestment`** to find the ₹3 lakh account's events. Select an alert to open its daily chart.

| Alert type | When it appears |
| --- | --- |
| VCP setup ready | A new stock meets the VCP setup conditions while waiting for the trigger. |
| Confirmed daily signal | The completed daily scan confirms VCP, Bull flag or Pullback to 20 EMA. The simulation awaits the next open. |
| Historical warning | The strategy won fewer than 25% of its closed trades on that stock, or has fewer than five closed trades. Zero trades appears as **No history**. |
| Risk warning | The average net R is negative across at least three closed trades, or the simulation exited at a stop or through a gap below it in the latest session. |
| Paper queued / entry / exit | A Swing opportunities account queued an order, opened a position, or recorded an exit. The Signal switch covers queued orders, entries and exits at breakeven or better. Risk covers exits at a loss. |

The first scan populates **Current** quietly. Later changes appear in **History**, with the scan time in IST. The bell counts unread entries. Each scan groups new alerts into one notification. A low win rate describes past simulations and cannot tell you the odds of the next trade. Warnings leave every stock visible.

- Choose **All scanned stocks**, **Watched in Data & Downloads** or **Bookmarked stocks**. The scope applies to both general alerts and paper-account alerts. Use **All scanned stocks** to see account events across the scanned universe. **Only watched stocks** in Data & Downloads restricts the underlying scan.
- **Desktop notifications** start off. Enable them in the panel and allow the browser prompt. In-app alerts work even if desktop permission is denied. The browser saves settings and the last 100 alerts locally. Use the same browser profile and address, such as `http://localhost:8810`, to keep that history.
- Keep the browser dashboard open for notifications. It checks the scanner every 30 seconds. The scanner normally runs at startup, on download setting changes and around 4 PM IST. It uses completed daily data and pauses alerts while the scan is behind. After reopening the dashboard, **Current** shows the latest available scan. Notifications from earlier scans can be missed while the dashboard is closed.

## Install (once)
You need **Python 3.10 or newer** ([python.org/downloads](https://www.python.org/downloads/); on Windows tick
"Add Python to PATH").

**Mac / Linux**
```bash
git clone https://github.com/heysanjeevv/market-lab.git   # or: Code > Download ZIP
cd market-lab
bash install.sh
```

**Windows:** download the repository as ZIP (green *Code* button, *Download ZIP*), unzip it, and double-click
`install.bat`.

The installer creates a private Python environment inside the folder, installs numpy, pandas, tzdata and
websocket-client, downloads daily and 5-minute prices, and runs the daily backtest. Smart Money Replay uses the
5-minute cache. Setup time depends on how much data is already available.

## Run
- Mac / Linux: `bash run.sh`
- Windows: double-click `run.bat`

Then open **http://localhost:8810** (it opens by itself). Keep the window running while you use it.
Refresh the data and backtest any time with `.venv/bin/python -m lab.setup` (Windows: `.venv\Scripts\python -m lab.setup`).

## Upstox live charts

Use the [read-only Upstox Analytics Token](https://upstox.com/developer/api-documentation/analytics-token/) you use for IndiaTrade. Keep the two project folders next to each other so they can use the same data adapter and local usage counter. Install the optional SDK once. Stop the running Market Lab server before starting it with your token.

```bash
cd market-lab
.venv/bin/python -m pip install -r requirements-upstox.txt
bash run.sh --upstox
```

Paste the token at the hidden Terminal prompt. If the launching shell already has `UPSTOX_ACCESS_TOKEN`, the app uses that variable. The token stays on the Python server for the session.

The spelling `--upstock` also works. Unsupported options show usage instead of silently starting without a token. If Market Lab is already running, press **Ctrl+C** in its server Terminal, then run the command again to load the token.

1. Choose **Upstox** in the **Live prices** bar for dashboard prices. For dedicated charts and pinned stocks, open **Data & Downloads → Upstox live data**, enable live stock charts and save. Both use the same automatically configured daily limit.
2. Open an NSE stock and select **Upstox live · 1m**. It shows Upstox one-minute candles for the current session and the latest timestamped trade. Use **Top 5 in chart history** to open the historical chart with its swing trades and rankings.
3. Click **Monitor Live in background** to keep a stock subscribed after closing the chart. You can also edit monitored symbols in Data & Downloads, which shows their last reported prices. Up to 12 stocks have dedicated chart or pinned slots on the dashboard connection. Open live charts get priority when these slots are full. Temporary chart subscriptions expire within 40 seconds if the browser disappears without closing them.

**Upstox publishes rolling limits for standard API requests.** They are 50 per second, 500 per minute and 2,000 per 30 minutes. The public rate-limit page lists no daily request quota for the standard plan. Upstox documents the Analytics Token as free and read-only, with market data and streaming access. [API rate limits](https://upstox.com/developer/api-documentation/rate-limiting/) · [Analytics Token](https://upstox.com/developer/api-documentation/analytics-token/)

**Market Lab applies a shared local guard automatically.** It uses IndiaTrade's existing daily app limit of 4,500 requests and pauses at 3,600. A previously saved lower cap is kept. Stream authorization, connection attempts, candle backfill and failed calls all count. Incoming stream messages use no request slots. The apps also use smaller rolling limits than the provider publishes and back off when Upstox returns HTTP 429.

At the daily cutoff, Market Lab closes the stream, shows a paused banner and posts one in-app notification for that IST day. The cutoff resets at midnight IST. IndiaTrade's paper-position monitoring shares the same cutoff. Restart IndiaTrade if it was running before the shared guard was added. The meter covers these two apps on this computer through IndiaTrade's `trader/state/upstox-market.sqlite3`. It cannot measure account usage from other devices or clients.

Keep the Market Lab server running for pinned stocks. Keep the dashboard open for the alert to appear immediately. The feed reconnects with backoff during regular sessions and fills earlier minutes from the candle API when a live chart opens or reconnects. During pauses, the live chart keeps the data received so far with its timestamp. The integration uses read-only market data endpoints and the standard WebSocket feed.

## Mac desktop app

The Mac wrapper has a reported issue where stock charts can stay blank after a restart. Use the [browser dashboard](#run) for now. Work on the wrapper is paused.

After installing, build the native Mac wrapper once:

```bash
cd market-lab
./macos/build-app.sh
```

Then double-click **`MarketLab.app`**. It starts the local Python service automatically and shows the dashboard in its own Mac window; Terminal is not needed. The app still uses a private local connection internally, but you do not need to open or type the localhost URL yourself.

The generated app bundle stays local and is excluded from Git. Its source and build script are in `macos/`.

## Data sources

NSE's public website (index members, quotes, company filings), Yahoo Finance (price history), Google News RSS
(headlines) and Wikipedia (company summaries) are fetched by your computer. Optional live data sources include
Angel One SmartAPI and Upstox. Check each source's terms before using the data for anything else.

## Updating from an older version

Download the new ZIP, extract it, copy your old `data` folder into the new folder (keeps your history, backtest and
saved keys), then run `install.bat` (Windows) or `bash install.sh` (Mac) to pick up the current dependencies.

## Strategy verification and rebuilding results

### News Picker

Open **News Picker** on the dashboard or visit [the local shortlist](http://127.0.0.1:8810/news.html). The list holds zero to three stocks. Select a ticker for the daily chart and a disclosure for the source document. The exclusion counts show the first check each company failed. The latest and previous scans remain available.

**How a stock qualifies**

1. The screener checks 36 hours of [NSE disclosures](https://www.nseindia.com/companies-listing/corporate-filings-announcements), Business Standard, Mint and Economic Times headlines. The company must have its own linked NSE filing within 24 hours. The text needs event details such as a quantified order, a production start with capacity, a specified medicine approval, an earnings figure or a quantified approved buyback. A broker list, generic notice or speculative report cannot qualify alone.
2. [FinBERT](https://huggingface.co/ProsusAI/finbert) runs locally on the published filing descriptions and matched headlines. The selected filing needs a positive score of at least 0.80. A negative score of at least 0.65 or an adverse event such as a withdrawal or downgrade in any matched report vetoes the company. The score describes the language. It does not estimate the chance of a price increase. The program does not read the attached PDFs or full articles. Name matches and wording can be wrong.
3. The [NSE daily report](https://www.nseindia.com/all-reports) and cached completed stock and Nifty bars must agree on the latest session. Stocks without matching local history sit out. Both latest turnover and the 20-session median of close times volume must reach ₹10 crore. Nifty must close above its 50-session average. The stock must beat Nifty over 20 sessions and close above its own 20-session average by less than 10%. A daily move of 5% or more either way rules it out.
4. A close following the news must be positive on at least 1.2 times the previous 20 sessions’ average volume. When the latest close predates the filing, the page marks the price response as unconfirmed. The survivors rank by 20-session outperformance relative to Nifty, then positive sentiment. Reprints add no points.

These thresholds are research choices. **Five-session results** compares the stock and Nifty from the first regular session open after the scan to the fifth completed close. Each filing URL counts once per ticker, even across scans. Missing bars stay pending. Results are price changes before costs, with no brokerage orders. The local event history is in `data/reports/news-picker/forward-v2.sqlite3`.

**One-time local model setup**

The scanner uses Market Lab’s normal Python environment. For the [quantized ONNX model](https://huggingface.co/Xenova/finbert), set up a separate Python 3.13 environment in the project. The model download is about 111 MB and stays in `data/models/finbert`. Refer to the original model card for its CC BY-NC-SA 4.0 terms. Review the setup for your intended use.

```bash
python3.13 -m venv .venv/news
.venv/news/bin/python -m pip install -r requirements-news.txt
.venv/news/bin/python -m lab.news_sentiment --download
.venv/bin/python -m lab.news_picker
```

On Windows use `py -3.13` and the corresponding `Scripts\python.exe` paths. To refresh manually, repeat the last command. The page checks for a new snapshot every minute. An unavailable feed or model pauses selections. Stale lists stay off the current shortlist. Check **Scan coverage** for source errors.

**Schedule on macOS**

Run `bash macos/news-picker.sh enable` for daily scans at 8 AM and 7 PM. The Mac uses local time for triggers. Keep the system time zone on India Standard Time and stay logged in. Sleep can delay a run. The dashboard can be closed, though it needs to run regularly to update local stock and index histories. Run `bash macos/news-picker.sh disable` to stop the schedule.

The schedule log is `data/reports/news-picker/schedule.log`. The public-data snapshot is `web/news-picks.json`. Git ignores both files.

### Daily stock data check on macOS

Run from the market-lab directory. This small job runs eight offline safety tests first. It checks the latest completed daily session in India for existing stock caches against one public NSE EQ/BE/RR file. It also reports missing watched files. No AI subscription or broker token is needed.

```bash
# Manual check only
bash macos/daily-check.sh run
# Manual check and guarded repairs after market close
bash macos/daily-check.sh run --repair
# Install or replace the schedule, Monday–Friday at 19:30 Mac local time
bash macos/daily-check.sh enable --repair
# Switch to reporting only
bash macos/daily-check.sh enable
# Stop future runs
bash macos/daily-check.sh disable
```

The local LaunchAgent needs the user logged in. Sleep can delay execution. The app can be closed. Check data/reports/daily-check/schedule.log and the run timestamp in latest.json. A failed safety test stops the job before a new report. Exit 0 means no outstanding differences, 1 means review the listed rows, and 2 means an error. If the market is open or the holiday calendar cannot be refreshed when overdue, repair stops. A holiday may repeat the prior completed session.

Only a missing or invalid latest daily candle in an existing, permitted file can be repaired. Up to five Yahoo confirmations per run must agree with NSE on OHLC within ₹0.0051 and exact volume. The preceding session must agree with local history and NSE previous close. Each change is staged, backed up under the run's backups directory and checked after replacement. A failed verification attempts rollback. Avoid concurrent manual downloads. For manual recovery stop downloads and the schedule, preserve the current file, then restore the corresponding backup to data/bars/1d with its original timestamp using cp -p. Recheck and refresh charts. Previously generated research summaries require a separate cached rebuild.

Valid but conflicting quotes, volume-only differences, ambiguous corporate actions, unreadable files and older gaps require review. The job does not validate strategy profitability, change strategy code or place orders. To reproduce a historical check without repairs use bash macos/daily-check.sh run --date 2026-12-17 --csv ../audit-work/nse.csv. This writes offline.json.

**Prompt for any model**

> Run bash macos/daily-check.sh run in market-lab. Check the test result and report timestamp. Summarize counts, affected symbols, dates and evidence. If repairs are requested use only the guarded --repair command after close, then check again. Flag unresolved source differences without editing prices or strategy rules. If a test fails, preserve the failure log for independent review.

**18 December 2026** — [Five-check audit, fixes and outstanding limits](docs/audit/README.md). The rebuilt cache passed 151 Python and 14 JavaScript checks. The historical selection comparison remains exploratory.

Use the [five-point strategy audit checklist](docs/strategy-audit-checklist.md) for the implementation and independent review prompts, evidence requirements and pass criteria.

Run the local regression checks with:

```bash
.venv/bin/python -m unittest discover -s tests -v
```

Audit each stock chart's Top 5 against the backtest using cached daily stock and Nifty candles:

```bash
MARKETLAB_TEST_STOCK_HISTORY=1 .venv/bin/python -m unittest discover -s tests -p test_cached_stock_ranking.py -v
```

After changing strategy code, rebuild the daily research from existing data without network requests:

```bash
.venv/bin/python -m lab.setup --cached
```

Only completed candles are used. Legacy files saved during a session exclude that day's unfinished candle until a fresh download replaces it. The VCP threshold is 3.6 ATR, consistent with the displayed rule. Swing radar rows are independent stock simulations, not allocated positions in the ten-slot portfolio. Intraday research requires its own 5-minute/hourly history; daily results do not validate intraday performance. Restart the app's Python service after code changes.

## Session handoff

### Resume here · 21–22 December 2026

Open the [local dashboard](http://localhost:8810). On 22 December the Python service was running in Free mode. Start it with `bash run.sh` if it is stopped. Restart the service after Python changes and refresh the dashboard after web changes. On macOS, use **Cmd + Shift + R** if a chart or toolbar still shows an older version. Review `git status --short` before handing off this checkout. The session includes modified and untracked source, tests and research files.

**Paper-account state.** Before the 22 December close, the ₹3 lakh 70/30 account held ₹3,00,000 in cash. The ledger had **ENGINERSIN** queued with a ₹2,10,000 budget and **BELRISE** queued with a ₹90,000 budget from the 21 December close. Their opening fills and any same-day exits await the next completed scan. BSE and GROWW appeared as reference signals from the 18 December close. Check **Swing opportunities** for the current ledger and search **`reinvestment`** under [Radar alerts](#radar-alerts) for its notifications.

**FII/DII after the restart.** The dashboard had been serving the 18 December cache because its Upstox token was unavailable. Free mode now fetches Upstox's public cash table and keeps the existing cache and publication cutoff. On 22 December the running app fetched the 21 December report, with FII net selling of ₹9,429.67 crore and DII net buying of ₹7,654.64 crore. Upstox's public table can lag publication. The dashboard retains and dates the prior report while it awaits newer data. [Upstox cash report](https://upstox.com/fii-dii-data/)

**Where to continue**

| Feature | Code and saved state |
| --- | --- |
| Swing opportunities | `lab/opportunities.py`, `lab/opportunity_study.py`, `web/lab.html`. The two local ledgers are `data/swing-compound.json` and `data/swing-opportunities.json`. |
| Monthly momentum | `lab/momentum.py` and the **Monthly momentum** panel in `web/lab.html`. Its optional forward account is `data/momentum-paper.json`. |
| Radar alerts | `lab/swing_live.py`, `web/radar-alerts.js` and `web/alert-panel.js`. Settings and delivered history are stored per browser profile and address. |
| Stock bookmarks | `lab/stock_bookmarks.py`, `web/stock-bookmarks.js` and `/api/stock-bookmarks`. The shared list lives in `data/stock-bookmarks.sqlite3`. The first visit can import old stars. A star change that has yet to sync stays in that browser and is retried when you reopen Market Lab. |
| Trade price history | `lab/swing_live.py` provides the trade's daily price path. `web/strategy-picker.js`, `web/swing-chart.js` and `web/trade-details.css` render the popup and signed hover percentages in Smart Money and Sector Map. |
| FII/DII cash report | `sm/institutional_flows.py`, `web/smart.html` and `/api/sm/institutional-flows`. Both refresh paths use `data/institutional-flows.sqlite3`. |
| Meta Muse | The local bridge on `8811` supplies the swing shortlist, Radar, market breadth, sectors, cached FII/DII and daily candles. Route HTTPS to `lab/muse_oauth.py` on `8812`. Use public client ID `market-lab-muse` to skip automatic registration and approve the matching request on the Mac at `8813`. OAuth keeps bookmarks and paper accounts private. [Connector setup](docs/muse-market-lab-api.md#register-the-muse-custom-connector) |

**What the research established**

- The ₹2 lakh daily-income study's best of four portfolios averaged about ₹86 per session. Its best 20 consecutive sessions gained about ₹21,644 against a ₹60,000 target. [Case study and daily ledger](docs/market-lab-2-lakh-case-study.md)
- The ₹1 lakh monthly momentum replay reached a 20% gain in zero of 47 full months. [Monthly momentum study](docs/monthly-momentum.md)
- The ₹3 lakh 70/30 breakout replay with full reinvestment ended at ₹8,89,098 from January 2025 through November 2026. It had nine flat months and gained ₹20,000 or more in eight of 23 months. The continuous January 2023 through November 2026 replay had a 49.01% maximum drawdown. These results come from a historical sample used to select the rule. Keep the forward ledger as the record of what the paper account actually does. [Breakout study](docs/swing-opportunities.md)
- A separate offline withdrawal test kept surplus profits in the ₹3 lakh 70/30 account and capped payouts at ₹20,000 per month. It funded the full payout in 15 of 23 months from January 2025 through November 2026 and 10 of 24 months in 2023–24.

**Verification on 22 December.** All 178 Python and 18 JavaScript tests passed, including the cached stock-ranking and frozen intraday audits. Browser checks covered bookmark migration and persistence across restarts and addresses, the price graph and positive and negative hover percentages, and the daily-chart fallback for an older trade response. The public FII/DII refresh was also verified against the running server.

```bash
# Run from the project root. The full audit reads the existing frozen bars.
MARKETLAB_TEST_STOCK_HISTORY=1 MARKETLAB_AUDIT_BARS=../audit-work/data/bars .venv/bin/python -m unittest discover -s tests
node --test tests/*.test.js
.venv/bin/python -m lab.opportunity_study ../audit-work/data --compound
```

### Trade detail popups and open-state UI · 18 December 2026

- Smart Money and Sector Map now provide **View details** on completed swing-trade history rows. The popup shows whether the trade is closed, net return after estimated costs, signal and entry dates, exit date, sessions held, exit reason, entry and exit prices, stop-loss risk percentage and target potential percentage.
- Open trades keep their live-detail popup. Their **View details** control is a green pill, while historical detail controls remain blue so open and completed trades are easy to distinguish.
- The shared renderer is in `web/strategy-picker.js`; the chart history rows are in `web/smart.html` and `web/sector.html`; styling is in `web/trade-details.css`. A cache-busting stylesheet version is included so browser refreshes pick up the UI change.
- After web changes, restart the local service if needed and hard-refresh the browser with `Cmd + Shift + R` on macOS. The isolated historical-render check and JavaScript syntax check passed. A headless Chrome screenshot check was unavailable because Chrome exited in this environment.

### Institutional activity · 17 December 2026

- Smart Money saves the FII / DII toggle. The screenshot shows the cached 16 December report alongside a dashboard preview. Upstox returns cash amounts in crores. The cache stores hundredths of a crore and net equals gross buying minus gross selling.
- The 30-session audit from 4 November to 16 December matched all 180 gross and net figures against [Moneycontrol](https://www.moneycontrol.com/markets/fii-dii-data/cash/) and [Upstox](https://upstox.com/fii-dii-data/). The High check uses the nearest-rank 90th percentile of earlier absolute net amounts for each group. A flat net never qualifies.
- Regression checks cover temporary budget pauses, midnight IST, rejected or invalid reports, the [8 November Muhurat session](https://archives.nseindia.com/content/circulars/CMTR76941.pdf) and the publication cutoff. In Chrome both comparison bars used equal scales at 11 widths from 360 to 1600 pixels.

### Stock chart review · 17 December 2026

- Tested strategy switching in Smart Money and Sector Map. Charts can load their strategy lists without saved leaderboard reports. Trade labels follow the visible dates.
- The leaderboard opens unfiltered VCP with its selected exit. The starred VCP rule in the picker, radar and alerts uses the Nifty filter. The filter badge applies only to VCP.
- Daily downloads and cached history use one candle per Indian trading session. Upstox Live restores missing minutes when an unpinned chart reopens after dashboard-only tracking. This uses the existing request budget.
- Validation covered 501 cached stocks and 2,275 ranked strategy selections. There were 449 complete Top 5 lists, 13 partial lists, 29 stocks with no eligible strategy, and 10 with insufficient history. VCP ranked first for 30 stocks.
- The independent chart replay checked 11,293 stock-and-strategy combinations across all 23 swing rules. Entry dates, prices, stops, targets and trade states matched the backtest.
- The full local suite passed 103 Python tests and 12 JavaScript tests. Browser checks passed in both Smart Money and Sector Map, including all 23 strategy switches, indicator lines, trade markers, VCP variants, historical panning, SWIGGY's zero-ranking state, and the Upstox Live indicator layers.
- Upstox browser checks used an isolated simulated feed. Confirm the live broker stream during market hours after restarting the service with `bash run.sh --upstox` and refreshing the browser.

### Strategy review · 15 December 2026

The original review found six issues. The two VCP display issues are covered above. The remaining review notes concern intraday logic. Start with intraday candle continuity because the same execution logic feeds the chart and the backtest.

1. **Handle missing intraday candles.** On 20 April 2026, the cached AZAD hourly replay stepped from the 09:15 signal candle to a 14:15 fill across four missing candles. A separate case reported a 15:05 close as a 15:15 exit. Validate the expected next candle and square-off candle before scoring a trade. Build ORB 15m and ORB 30m from their scheduled opening intervals so a missing 09:15 candle cannot shift the range. Test complete sessions, a missing opening candle, an interior gap and a missing square-off candle in the chart and backtest. [Execution windows](lab/engine.py#L53) · [Opening-range features](lab/features.py#L128)
2. **Use the actual Double Bottom neckline.** A fixture with a high of 106 between the two lows signalled at 105.50 after a later swing high of 105 replaced the neckline. Another fixture carried yesterday’s two lows into the next session. Use the high between the confirmed lows and reset the setup at the session boundary. Test both cases alongside the existing equal-low regression. [Double Bottom rule](lab/strategies.py#L270) · [Strategy rule tests](tests/test_strategy_rules.py)
3. **Keep strategy reads usable when data is missing.** A simulated Yahoo timeout bypassed the populated Nifty intraday cache. Use completed cached intraday candles when a refresh fails. The stock chart now handles a missing Nifty daily file and reports unavailable benchmark data for filtered VCP. [Intraday data loader](lab/live.py#L28) · [Nifty daily loader](lab/swing.py#L79)
4. **Calculate intraday statistics before display rounding.** On the same 29 cached Nifty 5-minute BOS trades with a trailing exit, the chart showed a 34.5% win rate and the raw results gave 37.9%. Keep full-precision net R for the win rate, average and total. Round individual rows for display. [Chart statistics](lab/live.py#L131) · [Backtest statistics](lab/report.py#L24)

The audit baseline was 89 passing Python tests and six passing JavaScript tests. It exercised all 23 swing rules and 39 intraday rules and compared 625,846 swing outcomes and 119,080 intraday exits on cached data. Chart and backtest parity can miss a defect in shared logic, so add a targeted regression for each failure. Repeat the [local strategy checks](#strategy-verification-and-rebuilding-results) and rerun the affected replays before rebuilding their research summaries. The intraday audit used six cached symbol and timeframe combinations.

### Resume the portfolio analyser · 14 December 2026

The browser release includes screenshot and CSV import, local OCR, portfolio exposure, the fixed 3R / 40-session review, historical strategy comparisons, saved bookmarks and review alerts. The [case report](docs/portfolio-analyzer-case-report.md) records the design and remaining validation with redacted broker screenshots.

Apple Vision imported fictional holdings in light, dark and cropped screenshots. The importer flagged misread average costs that disagreed with the displayed value and return. An isolated Chrome check covered screenshot preview, manual corrections, CSV import, duplicate rejection, valuation, bookmark reload and review alerts. All 83 Python tests and six JavaScript tests passed.

At the 14 December handoff, the running server still returned 404 for the new portfolio endpoints. The Python service needed a restart to load those routes.

### Resume here · 12 December 2026

At the 12 December handoff, the focus was the **browser dashboard** and [Upstox live charts](#upstox-live-charts) with temporary chart subscriptions, background monitoring and an 80% shared usage cutoff. The Mac chart issue remains deferred.

To resume on this Mac, open [Market Lab](http://localhost:8810) or run the following commands. The launcher reuses a running service.

```bash
cd /Users/akshay/learn_and_test/daytrade/market-lab
bash run.sh
```

For development, run `git status --short` in the project folder before editing. This session includes modified and untracked source files and tests. Keep them together when moving to another checkout. Refresh the browser after web changes. After Python changes, restart the local service. Routine startup does not require rebuilding research or the Mac wrapper.

| Where to continue | Relevant files |
| --- | --- |
| Calculator inputs and display in both chart panels | `web/capital.js`, `web/capital.css`, `web/smart.html`, `web/sector.html` |
| Swing trade history, year cutoff, sizing and costs | `app.py` (`/api/lab/trades`), `lab/swing_live.py`, `lab/capital.py`, `lab/swing.py`, `tests/test_capital.py` |
| Radar filters, strategy selection and ranking | `web/lab.html`, `web/strategy-picker.js`, `lab/swing_live.py`, `tests/test_stock_ranking.py` |
| Radar warning rules, notification settings and history | `web/index.html`, `web/radar-alerts.js`, `web/alert-panel.js`, `web/alert-panel.css`, `web/data-updates.js`, `tests/radar_alerts.test.js` |
| Download controls, freshness and chart notifications | `web/data-admin.html`, `web/data-updates.js`, `sm/data_control.py`, `sm/feed.py`, `lab/bars.py`, `tests/test_data_control.py` |
| Upstox live charts and shared 80% cutoff · 14 December 2026 | `sm/upstox_live.py`, `web/upstox-live.js`, `../indiatrade/upstox_market.py`, `../indiatrade/market_store.py`, `tests/test_upstox_live.py` |

### Starting amount calculator (12 December 2026)

Open a stock from Smart Money, Sector Map or the swing radar. Turn on **Trades**, choose a swing strategy and exit, and scroll below the trade list. Enter a starting amount such as **10,000** and press **Calculate**. The amount stays in that chart panel while you compare strategies and exits. Editing it clears the previous result. The calculator uses daily stock trades even when you zoom in or change the chart interval. Index intraday trades use a different execution model and have no cash calculator.

**Entry year** defaults to **All years**. Select a calendar year to start with a fresh balance and include only trades entered that year. The calculator values any position still open at the last available daily close of that year, even if the chart shows an exit the following year. The first and latest years can be partial. The trade list and rankings keep their full history. Changing either filter recalculates the result.

- Leave **Compound** checked to use the available balance after every win or loss. No extra money is added.
- Uncheck **Compound** to use the same budget for every trade. If you enter ₹10,000 and earn ₹2,000, the next trade still has a ₹10,000 budget. If losses leave too little cash to buy the planned shares, **Extra cash needed** shows the total simulated top-ups. **Ending value** includes those deposits. **Net** subtracts them and the initial amount. The percentage is net profit or loss divided by all cash contributed.

The date range runs from the first affordable entry to the last available completed close in the period. Ending value includes unspent cash and any open position valued after estimated costs. Check **Data & Downloads** if daily data is behind. The simulation uses the chart's non-overlapping fills before display rounding. It buys whole shares, reserves estimated round-trip costs once per trade, skips unaffordable entries and ignores unfilled signals. Costs include a fixed sale charge. Cash debits and proceeds are rounded to paise. The chart's **Sum of trades** adds individual percentages using a reference ₹1 lakh trade size, so it will usually differ from the calculator. This single-stock simulation excludes dividends and personal income taxes. It does not simulate the ten-stock portfolio or predict future returns.

### Data & Downloads panel (12 December 2026)

Open **Data & Downloads** at the top of the browser dashboard or inside a stock chart. The panel is also available at `/data-admin.html`. It shows startup and download jobs, progress, request errors, saved candle counts, actual latest candle times, and current/stale/missing status. All times are displayed in IST. A daily candle timestamp such as Friday 09:15 labels its opening time; completion is evaluated at 15:30.

Enable **Only watched stocks**, enter up to 50 NSE symbols, and save. Settings persist in `data/download_settings.json`. This controls per-stock background classification, history, Smart Money levels and quotes, and radar refresh. Core index history and batch NSE quotes still support market context. Existing cached stocks can remain visible in historical panels. The default mode is all stocks. Stars on stock charts and in Sector Map feed the dashboard's Bookmarks list and its Radar alert scope.

Use **Refresh this chart** for one symbol/timeframe, **Refresh watched** for the saved list, or **Refresh chart now** inside an open chart. Downloads run in the background, reject concurrent manual batches, validate candle prices, and save completed bars atomically. Matching open charts update automatically when the download finishes, including across browser tabs. A notification reports success, delay, or failure and offers **View updated chart**. Refreshes preserve the selected strategy, layers, and chart zoom.

During market hours, visible charts fetch actual candle data every 60 seconds. A separate quote timestamp shows the provider's price time and its age against a two-minute freshness target. Delayed source data is labelled clearly. Completed candle freshness is evaluated using the selected interval, so a five-minute candle and its latest quote can have different timestamps. Full candles come from provider OHLC data; the quote-only price display continues updating between candle downloads. Opening a chart reuses a response for up to 30 seconds. Historical leaderboard rebuilding remains the `lab.setup` workflow.

The HTTP service now starts before remote initialization, so startup downloads can be observed inside the app. Status reads inspect local state and never initiate provider requests. New regression tests cover stale data, daily open timestamps, failures, scoped downloads, duplicate refreshes, and concurrent cache writes.

### Radar filters and strategy guidance (11 Dec 2026)

- **Simulation strategies** defaults to VCP, Bull flag and 20 EMA pullback. This filter applies only to the triggered, open and recently closed simulations. Bull flag and 20 EMA pullback appear after a confirmed daily signal. **Setup ready** and **Historical VCP returns** cover VCP only.
- All three simulation rules use a 3R target and a 40-session limit. VCP also requires Nifty above its 200-day average. Opening a row selects the matching strategy and exit, with a flag-high or 20 EMA marker at the signal candle when applicable.
- The Stocks in Radar section now has an independent sort control for each list: setup-ready stocks sort by distance to trigger, while triggered/open/recent and historical stock lists sort by net return from high to low or low to high.
- The page explains that setup match, market filter, exit, and sample size matter more than simply selecting the largest percentage. Pending signals are shown as “Return pending”; open results are marked returns and closed results are realized returns.

### Completed changes

- Added completed-candle handling so unfinished daily and intraday candles are excluded from signals and cached results.
- Fixed opening-range and Gap & Go first eligible-bar signals.
- Fixed mirrored short-side percentage and tolerance calculations.
- Fixed equal-price double-bottom detection, immediate FVG retests, and missing relative-volume handling.
- Fixed intraday gap-through-stop fills, entry-window handling, cost-gate ordering, and live/backtest consistency.
- Fixed swing portfolio sizing so morning purchases do not use later same-day information or proceeds.
- Excluded open trades from closed-trade statistics and marked censored trades correctly.
- Changed swing exit selection to use training data before showing holdout results.
- Updated dashboard wording so radar entries are independent stock simulations rather than allocated portfolio positions.
- Kept the VCP rule at 3.6 ATR because that matches the displayed rule; its old 1.8 ATR comment was corrected.
- Added stock-specific Top 5 strategy ranking. Each rule appears once, receives a colored rank badge numbered 1–5, requires at least three non-overlapping closed trades, and is scored by average net R after costs using the same 3R/40-day exit. The VCP row uses the Nifty 200-day filter.
- Built the native Mac wrapper at `MarketLab.app`; it starts the local Python service and opens the dashboard in its own window.

### Validation and data state · 12 December 2026

All **57 tests passed** with `.venv/bin/python -m unittest discover -s tests -q`. The calculator tests cover year-end valuation, fixed budgets after losses, estimated costs, skipped entries and pending signals.

The six radar alert tests passed with `node --test tests/radar_alerts.test.js`. They cover the 25% boundary, low sample counts, stale data, stop exits, watchlists, disabled categories and repeated scans. An isolated browser check also verified chart navigation and unread counts across tabs. The desktop permission and notification calls were simulated.

To repeat the browser check, select **CUPID → Trades → VCP tightening break** with the Nifty filter, **3R or 40 days**, and **₹10,000**. These historical results use the local data available on 12 December and may change if the provider revises prices or the cached history changes.

| Entry year | Compound | Expected result |
| --- | --- | --- |
| 2025 | On | Three closed trades, ending value ₹28,677.22 |
| 2025 | Off | Three closed trades, ending value ₹22,655.46, no extra cash |
| 2024 | Either | No trades entered that year |

**Why the dates can differ.** The calculator reads completed daily bars for the selected stock. CUPID had data through 11 December 2026. The saved leaderboard in `data/swing_summary.json` was built on 11 December using data through 10 December 2026 and contains 617,716 closed outcomes across 466 stocks and 23 strategies. Refreshing a chart leaves the saved leaderboard unchanged. Check `built` and `data_to` before comparing them. See [strategy verification](#strategy-verification-and-rebuilding-results) for the optional cached rebuild.

The original pre-repair files are backed up locally in `data/pre-strategy-fix.19pgBH/`. A full historical intraday study remains separate. Running `.venv/bin/python -m lab.setup --intraday` downloads 5-minute and hourly history and rebuilds research. It requires network access and can take substantially longer than a cached daily rebuild.

## License
MIT. See [LICENSE](LICENSE).
