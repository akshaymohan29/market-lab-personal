# Market Lab portfolio analyser

**Feasibility and design case report · 14 December 2026**

## Recommendation

Build a private portfolio review screen for NSE cash equity. Start with screenshot import, a confirmation table and a rules-based review of each holding. Market Lab can reuse its chart data, delivery cost model and swing exits. A small local model is optional and is most useful for difficult screenshot layouts. The validated rows and existing strategy code should determine the numbers and review status.

The most useful feature is answering **“Does this holding still meet the plan I chose?”** A holding can also be reviewed without a plan, but the app can only show exposure, data quality and separately labelled strategy evidence until it knows how the position was opened.

## How it would work

1. **Import.** Add a Portfolio tab in the browser dashboard. Drop in a cropped PNG or JPEG of the holdings table, paste a broker CSV where available, or type a row manually. Treat each import as a snapshot. Several screenshots can make up one snapshot only after the user confirms completeness and resolves duplicates.
2. **Confirm.** Show the extracted rows next to the corresponding area of the image. Let the user correct ticker, exchange, quantity, average buy price, product type and the date of the screenshot. Resolve the stock against an NSE instrument identifier. Keep ambiguous names, blank numbers and unreadable cells out of calculations until confirmed. Review an extracted total against the screenshot if both cover the same holdings.
3. **Value.** Use the saved daily close by default. Offer the existing timestamped Upstox price where available and clearly label the source and age. Recalculate market value, unrealised P&L and weights from the confirmed quantity and price. Display the share of holdings priced. Keep screenshot prices as original evidence and retain a common valuation timestamp, or flag a mixed or incomplete view.
4. **Attach a plan.** Ask whether each position is a swing trade or a longer-term holding. An existing swing plan needs the entry date and fill, the original strategy and exit, plus the original stop and any target that the selected rule uses. A manually entered plan can be monitored as a user-defined rule. CSV trade history can help reconstruct lots when the screenshot only shows an average.
5. **Review.** Show a stock table with the status, the reason, rule parameters, date of the evidence and a link to the chart. Put candidate strategies for future trades in a separate table with the backtest period, number of closed trades, average net R and later-period results. One R is the round trip's net result in units of the initial price risk per share.

### What the table would say

| Status | Evidence needed | Example note |
| --- | --- | --- |
| Continue under your plan | Confirmed plan and current completed data, with no exit condition met since entry | The stop and target remain active. The 40-session limit has 28 sessions left. |
| Exit condition met | A completed bar triggered the selected stop, target, time limit or other rule | The stop was crossed on the open. The recorded market price and your actual fill could differ. |
| Review plan | Entry, holding period, sizing, original rule or lot history is unclear, or the holding has a long-term objective | Average price is available. Add your entry and plan before applying a swing exit. |
| Data incomplete | Unresolved symbol, missing candle history, a material corporate action, or a price older than the expected session | Verify the position or update its daily history before evaluating the rule. |

Show **“Level touched intraday”** as a timestamped observation if Upstox reported it. A trade crossing a level during the session cannot establish whether a close-based exit condition was met, and a sampled last trade cannot prove the order in which a day's high and low occurred.

## What Market Lab can reuse

| Current component | Use in the analyser | Work needed |
| --- | --- | --- |
| [Swing rules](../lab/swing.py) | 23 long swing entry rules and seven exit modes. The engine already models next-open entries, gaps through a stop and ambiguous stop/target bars. | Replay a confirmed holding from its actual entry. The current engine uses the historical next open as its simulated entry. Feeding it a broker average cost as though it were that fill would give incorrect risk, targets and time limits. |
| [Stock ranking and trade replays](../lab/swing_live.py) | Fixed-rule histories with after-cost results and links to strategy charts. | Keep history evaluation separate from an attached holding plan. The chart ranking starts at just three closed trades, so publish sample sizes and treat sparse evidence accordingly. |
| [Swing leaderboard](../lab/swing_an.py) and [portfolio simulator](../lab/swing_pf.py) | Time-ordered research and a reference model for valuing open positions. | The simulator runs a strategy with its own cash and position slots. An imported portfolio needs its own lot, cash, valuation and fee accounting. |
| [Rupee calculator](../lab/capital.py) | Decimal-based cash and fee arithmetic. | Use the actual share counts and cash flows. An unrealised return on a snapshot is different from compounded backtest returns. Sale costs, taxes and dividends require their own inputs. |
| [Completed-bar cache](../lab/bars.py), [freshness controls](../sm/data_control.py) and [Upstox feed](../sm/upstox_live.py) | Time-stamped prices and programme limits. | Default to cached daily prices. Use Upstox for explicitly monitored stocks within the existing shared limit. Avoid opening a live subscription for every imported row. |

## Case 1. Screenshot mapping and the review table

This is a fictional portfolio. The recorded average prices equal the actual entry fills for A and B in this example only. C has no recorded entry plan.

I rendered this mock holdings table and ran Apple Vision on the Mac. Vision recovered the three symbols and the printed quantities, prices and signed P&L values, including the commas and decimals. It returned the text in column order. The importer therefore needs to group each value by its position on the image and verify the resulting rows. The clean sample checks feasibility. It gives no measured accuracy for real broker screenshots.

| Holding | Shares | Avg buy | Mark | Market value | Unrealised P&L | Review note |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| EXAMPLE-A | 20 | ₹1,000 | ₹1,080 | ₹21,600 | +₹1,600 | **Continue under plan.** Confirmed initial stop ₹950 and 3R target ₹1,150. The complete bar history shows neither exit was reached in the first 12 trading sessions. |
| EXAMPLE-B | 10 | ₹500 | ₹464 | ₹4,640 | −₹360 | **Exit condition met.** The recorded daily open of ₹470 crossed the ₹475 stop. The simulated exit would use ₹470 before costs. The table still shows the 10 shares from the uploaded snapshot. |
| EXAMPLE-C | 5 | ₹1,000 | ₹1,020 | ₹5,100 | +₹100 | **Review plan.** No confirmed entry date or stop. Show the position and P&L, with the strategy exit left blank. |
| **Total shown** | | | | **₹31,340** | **+₹1,340** | **+4.47%** versus the ₹30,000 cost of the visible positions, before fees and taxes. |

EXAMPLE-A accounts for **68.9% of the visible equity value**. A 10% drop in A with B and C unchanged reduces the visible portfolio value by ₹2,160, or about 6.9%. That exposure is worth showing regardless of A's historical strategy score. The example excludes cash, dividends, fees and any holdings outside the screenshot. With one image, the app can calculate a snapshot gain. It needs dated buys, sells and cash flows to assess realised returns, drawdown or a cash-flow-adjusted return.

## Case 2. A small check on the existing strategy evidence

I replayed three fixed Market Lab strategies on three stocks using cached completed daily bars through **11 December 2026**. Each uses the same 3R target and 40-session limit. VCP also uses the Nifty 200-day market filter. Earlier trades closed before **1 July 2024**. Later trades entered on or after that date. The calculation excludes open trades, unfilled signals and trades crossing the split from the earlier period. Average net R uses the existing chart cost model. This is a feasibility example using the existing research data.

| Stock | Rule | Earlier closed trades / avg net R | Later closed trades / avg net R |
| --- | --- | ---: | ---: |
| LODHA | VCP | 3 / −0.170R | 1 / −1.037R |
| LODHA | Bull flag | 1 / −1.034R | 5 / −0.788R |
| LODHA | 20 EMA pullback | 5 / +1.666R | 4 / −1.064R |
| TCS | VCP | 3 / −0.550R | 1 / +0.684R |
| TCS | Bull flag | 0 / — | 0 / — |
| TCS | 20 EMA pullback | 5 / +0.177R | 3 / +0.109R |
| RELIANCE | VCP | 3 / +0.685R | 2 / −0.235R |
| RELIANCE | Bull flag | 0 / — | 0 / — |
| RELIANCE | 20 EMA pullback | 7 / +1.124R | 2 / +0.859R |

LODHA's 20 EMA pullback had the highest earlier average among these three candidates and a negative average on the later trades. RELIANCE's later 20 EMA result comes from just two observations. These cases support showing separate periods and an **Insufficient evidence** label. They provide too little evidence to choose a future strategy for any of these stocks. Picking the best of many historical rules increases the risk of selecting a result that happened by chance. [Research on backtest overfitting](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2326253)

For a stronger strategy comparison, choose eligible rules using only information available at the review date. Then evaluate later trades in repeated training and test periods, with consistent exposure, cash and fees. Report the number of outcomes, average net R, worst drawdown and a matched buy-and-hold comparison. For the specific decision to **keep holding or exit**, run a separate historical comparison starting from the same entry date and fill. Compare holding through a defined horizon with following each exit and leaving the proceeds in cash for the rest of that horizon. Preselect horizons and costs. A strategy ranked on its own historical entries answers a different question.

## Does this require a local AI model?

| Method | Best use | Limitation |
| --- | --- | --- |
| **Apple Vision OCR** | First pass on supported Mac screenshots. Reads text locally and provides bounding boxes and confidence for linking rows and showing source regions. | Confidence applies to recognised text. A clear number can still attach to the wrong column or stock. Put a rules-based parser and a confirmation screen after OCR. [Apple Vision](https://developer.apple.com/documentation/vision/recognizing-text-in-images?changes=lat_2_6_8_8_1&language=objc) |
| **Small local vision model** | Optional fallback when OCR sees text but cannot group an unfamiliar layout. One candidate is Qwen2.5-VL 3B in Ollama. | The Ollama download is about 3.2 GB. Running memory and speed depend on the Mac and image. A JSON schema can enforce the structure while the answer can still contain incorrect numbers. Require source evidence and review. [Ollama model entry](https://ollama.com/library/qwen2.5vl:3b) · [Structured outputs](https://docs.ollama.com/capabilities/structured-outputs) |
| **CSV or manual entry** | Useful when a broker exports clean holdings or trade data, and when a screenshot is ambiguous. | Broker CSVs vary by product and can omit original risk plans. Match columns and instruments explicitly. |

Use template notes first. They can show the actual rule, price and date in plain English. A small local text model could later rewrite the note using only validated fields. Its output would have to preserve the rule status and all figures. Test the OCR and template flow before adding a model download.

## Important drawbacks

| Drawback | Practical response |
| --- | --- |
| **A screenshot can omit rows, costs and dates.** Quantity and total quantity can be different, a value may be from a prior close, and a comma or minus sign can be misread. | Require a review of each row and reconcile OCR against visible totals where possible. Display **Imported holdings** and coverage when the input may be partial. Never reconstruct a missing field from a model's guess. |
| **Average price can cover multiple entries.** The original stop, time limit and intention may differ by lot. A long-term holding can easily trigger irrelevant swing exits. | Track lots when available. Let the owner choose an existing confirmed plan or review the position without applying a swing rule. Never attach a historically high-scoring strategy retroactively. |
| **Price and position dates can disagree.** A position may have been sold since the image, a data source may be delayed or a split may change the price basis. | Date each input and show whether the user reconfirmed stale quantities. Treat split, bonus, symbol and series changes as material. Check that broker cost and historical price are on compatible bases before generating a rule result. |
| **Backtests can overstate a strategy's strength.** Thin samples, selection from 23 rules, survivorship bias and changing market conditions distort rankings. Positions can all fall together even if backtests look good one stock at a time. | Keep selection date, trade count and out-of-sample results visible. Separate stock history from portfolio concentration and scenarios. Label scenarios as assumptions. [Research on backtest overfitting](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2326253) |
| **An exit level is different from an execution.** Gaps, liquidity, trading costs and taxes can change realised results. Daily candles may hide which level was hit first. | Reuse the documented gap and ambiguous-bar rules for simulation. Show the chart evidence and the price timestamp. Keep actual and simulated P&L distinct. |
| **Images and tokens contain private data.** Screenshots may include account details unrelated to analysis. | Keep import and OCR on the local machine. Read only the selected file, show a crop step, avoid storing the original image by default and give the user a way to delete saved snapshots. Keep the broker token out of the model context. Public price requests can use the stock symbols already needed by the chart. |
| **Broker and distribution restrictions matter.** Upstox allows private use of its market data. Its Analytics Token account endpoints for broker holdings require a registered static IP. Personalised advice offered to others adds separate obligations. | Use screenshot or CSV import for this private screen. Review the broker's terms and SEBI requirements before any shared or advisory offering. [Upstox usage policy](https://upstox.com/developer/api-documentation/api-usage-policy/) · [Upstox account access](https://upstox.com/developer/api-documentation/announcements/analytics-token-static-ip/) · [SEBI investor guide](https://investor.sebi.gov.in/investment_advisor.html) |

## Build and acceptance plan

1. **First release.** Browser Portfolio tab, one supported screenshot layout, local OCR, editable review, an optional CSV or manual path, and a stock table with source, timestamp, weight and unrealised P&L. Show a strategy review for confirmed cash-equity swing plans. Provide chart links. Keep ETFs, derivatives, leverage, unsupported layouts and unclear lot histories visible with a review status where a calculation cannot be supported.
2. **Validate the importer separately.** Use redacted or fictional screenshots with known symbols, quantities and prices. Include dark mode, cropped rows, small text, overlapping screenshots, visually similar tickers, commas, minus signs, exchange aliases and mismatched totals. Measure exact ticker, quantity and price matches and count omitted rows. Require ambiguous critical fields to be reviewed before analysis.
3. **Validate the holding rules.** Compare replay to the existing simulator for exact simulated entries, then test real fill differences, a same-bar stop and target, a price gap, time stops, missing data, a stock split and unknown purchase dates. Verify that manually corrected holdings, portfolio totals and per-row reasons remain reproducible.
4. **Add comparisons after validation.** Start with VCP, Bull flag and 20 EMA as strategy research candidates. Expand only once the fixed comparison and data coverage are reliable. Add a local model fallback only if it improves exact extraction on unseen layouts without increasing incorrect confirmed rows.

The case examples demonstrate feasibility. They use fictional holdings and selected local historical data. A real broker screenshot, a complete portfolio ledger and a broader out-of-sample test are still needed to estimate extraction accuracy and strategy performance.
