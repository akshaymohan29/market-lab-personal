# Market Lab audit · 18 December 2026

**Decision — continue paper testing.** The repaired software passed the checks below. The evidence does not establish a repeatable trading advantage. No live orders or broker credentials were used. No fresh performance period has been evaluated.

| Checklist item | Result and evidence |
|---|---|
| 1. Data and timing | **Partial.** [Inventory](inventory.csv) of 586,583 usable daily bars and 33,016 intraday bars. [4,508 prefix comparisons](inventory.log) on six stocks passed. One NIFTYMIDCAP file had no completed bars. 24 series had 132 possible missing sessions relative to Nifty and 10 daily moves exceeded 35% across nine series. These are flags for investigation. There is no point-in-time universe, full corporate-action reconciliation or delisting archive. |
| 2. Signals, entries and exits | **Pass for tested cases.** [Swing](swing.md) covers 23 rules, seven exit types and 141 supported raw combinations. [Intraday](intraday.md) covers 39 rules, 109,280 cached exit comparisons and 20,289 Nifty chart exits. One-minute and 15-minute coverage is synthetic. Close-dependent fills at the same close remain an execution assumption. |
| 3. Capital and costs | **Repaired and reconciled under the modeled tariff.** [Portfolio results](portfolio-results.md) and [Astra review](astra.md). Fees are now reserved at entry on actual sized orders. Strategy score comparisons still assume ₹100,000 reference notional. Real brokerage charges, taxes and slippage need confirmation against dated contract notes. |
| 4. Rankings and UI | **Pass for sampled workflows.** [Python suite](final.log) covered 507 stocks including 11 short or missing histories, 2,300 ranked selections, 1,575 open positions and 427 eligible picks. Ranking checks share production signals and fills. Independent synthetic cases test these components separately. [Browser evidence](browser-results.txt) used frozen API fixtures on both standalone chart pages, plus the picker fixture. [Smart Money](smart.png) and [Sector Map](sector.png) show the final MAHACOAL state. This does not test every dashboard launch path, in-session refresh or a live broker connection. |
| 5. Unseen performance | **Inconclusive.** [Predefined comparison](portfolio-plan.md) and [results](portfolio-results.md) used 485 previously researched sessions. All paired intervals for excess return include zero. The proposed 252-session prospective evaluation after 18 December is pending. No collection job has been started. |

## Data cross-check

The [NSE 17 Dec cash file](https://archives.nseindia.com/products/content/sec_bhavdata_full_17122026.csv) was retrieved separately after the initial archive failed. [Comparison](nse-check.log) and [cache minus NSE](nse-differences.csv) cover 504 matched EQ symbols for one day, excluding other series such as STLTECH in BE. 503 matched all four prices to a paisa, 355 also matched volume. CHOICEIN had approximately half the quoted prices and double the volume, consistent with a different adjustment basis that needs verification. Across 144 eligible stocks with matching prices and differing volume, substituting the NSE volume for that day changed no raw swing signals. Past volume, split and dividend histories remain unverified. No source candles were overwritten.

## Reproduce on the frozen copy

Run from the sibling audit-work directory using the original environment. Its input bars were copied before the audit. Only the NSE comparison needs the separately saved nse.csv. Preserve original file modification times for candle completion. The [input manifest](baseline.sha256) records initial files. The [final source hashes](source-after.sha256) identify audited code. Base commit 42e2a8b98a58ab6c6cd8522dc2fe6f6447bd5799, initial tracked diff SHA-256 12e7d82d8c181fd432eb62cf4135831dd36bd1ed0c21c5eb2ea2e573aaebff2b. Python 3.15.2, NumPy 2.5.5, pandas 3.1.2. [Initial suite](baseline.log) had two capital errors from running unrelated strategies when rankings were disabled. [Final suite](final.log) passed 151 tests without skips. [Node](final-node.log) passed 14.

```bash
MARKETLAB_TEST_STOCK_HISTORY=1 MARKETLAB_AUDIT_BARS=./data/bars ../market-lab/.venv/bin/python -m unittest discover -s tests -v
node --test tests/*.test.js
../market-lab/.venv/bin/python -m lab.audit_data
PYTHONPATH=. ../market-lab/.venv/bin/python ../market-lab/docs/audit/compare_nse.py data/bars/1d nse.csv
PYTHONPATH=. ../market-lab/.venv/bin/python tests/audit_browser.py
../market-lab/.venv/bin/python -m lab.setup --cached --intraday
```

Open tests/strategy_picker.html and the generated tests/smart-offline.html and tests/sector-offline.html in isolated Chrome. Inspect #result or #audit-result for PASS. [Rebuild](rebuild-final.log) produced 641,025 swing records including overlapping portfolio candidates, distinct from the 629,745 realized independent trades in the summary. The five generated research files were copied to market-lab/data after matching cache bytes, checking effective candles where timestamps differed and verifying installed bytes. Prior swing files are in audit-work/pre-rebuild. No running broker session was restarted.
