# Second review of strategy timing and money

**PASS for the specific regressions below.** The review used synthetic candles and the isolated frozen cache in `../audit-work`. No network, credentials, brokerage execution or prospective sessions were used. Dates are in Asia/Kolkata. The intraday failure logs, production entry points, cash model and original portfolio ledgers were checked separately from the builder's passing tests. Expected dates, directions, status and cash amounts here compare exactly. The [protocol](portfolio-plan.md) predates this rerun.

## Additional defects found and repaired

The [five regression tests](../../tests/test_audit_astra.py) reproduced each failure before the corresponding repair. The original failures remain in `../audit-work/astra-before.log` and `../audit-work/astra-index-before.log`.

| Fixture and decision | Expected and observed before repair | Repair |
|---|---|---|
| ASTRA, 26–27 March 2025, daily filter for intraday rules | A rising stock had 60 prior sessions on the 26th and 61 on the 27th. The historical trend flag changed from false to true on the 26th after adding future daily data. | Apply the existing greater-than-60 requirement separately at each decision after normalizing and deduplicating the daily input. |
| ASTRA, 1 January 2026, 20-day breakout with 3R or 40-day exit | The first eligible breakout closed at ₹103 after 260 warm-up bars. The next open was ₹104 and the low of ₹96 crossed the stop. The batch replay omitted this realized stop at 262 rows and introduced it after the series reached 400. | Require the requested warm-up, a signal and the next open in the batch replay. At 261 rows there is no fill. |
| Synthetic NIFTY, 2 April 2025, hourly bars | Six observed candles were unavailable to the chart and research loaders until the entire input reached 60 or 300 rows respectively. | Allow nonempty histories in both loaders. Indicator windows and the prior daily warm-up still operate at each bar. This makes short histories visible, with limited history for recursively seeded indicators. |
| ASTRA, 2 April 2025, hourly DIX trend | The stock passed the daily and intraday conditions. A missing benchmark also passed the required Nifty alignment in both the batch loader and chart timeout path. | Missing stock benchmarks now have no aligned timestamps. Both directions fail the index gate, and relative strength is unavailable. Index instruments retain their existing behavior. |
| NAVA, 22 August 2025, stressed VCP and synthetic ASTRA equivalents | ₹675.675 × 43 rounds to ₹29,054.03. The exported principal was ₹29,054.02. A ₹450.549 exit × 75 rounded to ₹33,791.17 instead of ₹33,791.18. | Convert to decimal before multiplying quantities, computing stressed prices and assessing charges. Round the individual ledger movements half up to paisa. |

The extended intraday replay now changes and physically truncates the daily inputs along with intraday data. Final focused runs passed five review tests, nine swing tests, twelve intraday execution tests and six money tests, with zero skips.

## Walk-forward review

The [independent check](verify_astra.py) uses a single synthetic trigger to isolate decision timing. Two profitable trades closed in training. A third signal on 31 December 2024 entered on 1 January 2025 and hit its target on 2 January. Only two outcomes counted in training. After the 3 January signal, stock-best ordered for 6 January. The new ranked open position could first produce a Top 2 order on 7 January. Removing the subsequent candle or making it hit either barrier left those decisions unchanged. This case found no use of the future exit in ranking.

I recalculated principal, modeled fees, proceeds and net amounts for all 1,341 closed trades using decimal rates from the written protocol. Nine rows disagreed with exact multiplication of the originally reported fills. The [corrected ledger](astra-portfolio.ledger.json) had zero discrepancies. All 3,880 daily records had nonnegative cash and equity equal to cash plus marked holdings. This verifies those identities and does not independently reconstruct each open position. All closed trade identities, reasons, quantities and base ending equities were unchanged. Correcting stressed prices as well as ledger multiplication reduced final equity by ₹0.04 for fixed VCP, ₹0.04 for training-fixed, ₹0.12 for stock best and ₹0.10 for Top 2. See [verification output](astra-verification.log) and [updated portfolio report](portfolio-results.md).

## Reproduction

Run from Market Lab with the trusted frozen cache. The original builder ledger remains in the sibling workspace.

```sh
.venv/bin/python -m unittest discover -s tests -p test_audit_astra.py -v
.venv/bin/python -m unittest discover -s tests -p test_audit_swing.py -v
.venv/bin/python -m unittest discover -s tests -p test_audit_intraday_execution.py -v
.venv/bin/python -m unittest discover -s tests -p test_audit_money.py -v
.venv/bin/python -m lab.audit_walk ../audit-work/data/bars ../audit-work/astra-portfolio.json
.venv/bin/python docs/audit/verify_astra.py ../audit-work/data/bars ../audit-work/portfolio.ledger.json ../audit-work/astra-portfolio.ledger.json
```

**Remaining limits.** Historical membership and delisting coverage, independent price adjustments and actual charges are unverified. Same-close conditional exits and missing candles still limit fill evidence. Frozen intraday data covers five-minute and hourly bars. The other intervals have synthetic checks. Performance remains **INCONCLUSIVE** on reused history, and prospective paper execution remains unverified. This review gives no clearance to rely on the strategy for trading.
