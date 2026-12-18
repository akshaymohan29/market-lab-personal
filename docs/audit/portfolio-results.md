# Portfolio accounting and walk-forward audit

| Check | Result | Evidence |
|---|---|---|
| 3. Money and risk | Original FAIL, repaired cases PASS | Two independently calculated failures reproduced before patching. Six ledger fixtures and 18 execution fixtures pass afterward. Broker tariff validation is blocked by the absence of dated contract notes or a verified broker fee schedule. |
| 5. Unseen performance | INCONCLUSIVE | 485 exploratory sessions. The paired intervals all cross zero. No untouched pre-existing period or observed prospective fills. |

## Accounting reconciliation

The synthetic delivery tariff effective for these fixtures is dated 18 December 2026. Positions have whole shares. The cost per round trip is computed on entry notional using 0.20% STT, 0.015% stamp, 0.0072452% exchange/SEBI including applicable GST, 0.10% aggregate slippage and ₹18.7974 DP including GST. The tariff assumes zero brokerage. Round principal, total costs and gross exit proceeds independently to ₹0.01, half up. Mark holdings at rounded market value. Reserve the full modeled round-trip cost in opening cash and credit the gross proceeds once. This tests the app's written pricing assumptions, whose percentages use buy notional as a proxy for both sides.

| Fixture quantity | Entry / stop / target / fill ₹ | Initial risk ₹ | Gross ₹ | Costs ₹ | Net ₹ | Net on principal | Net R |
|---:|---|---:|---:|---:|---:|---:|---:|
| 1 | 100 / 95 / 115 / 115 | 5.00 | 15.00 | 19.12 | −4.12 | −4.12% | −0.8240 |
| 1,000 | 100 / 95 / 115 / 115 | 5,000.00 | 15,000.00 | 341.04 | 14,658.96 | 14.66% | 2.9318 |
| 10,000 | 100 / 95 / 115 / 115 | 50,000.00 | 150,000.00 | 3,241.25 | 146,758.75 | 14.68% | 2.9352 |

For a ₹100 entry, the cost components before rounding are ₹0.215 of tax, ₹0.0072452 of exchange/SEBI fees including GST, ₹0.10 of slippage and ₹18.7974 of DP including GST. The test derives costs independently of the app constants.

- On 5 January 2026, fixture A bought and sold one ₹100 share in an account with ₹150. The original portfolio booked a loss of ₹0.3410426, using a fee fraction based on a ₹100,000 order. At actual notional the fee is ₹19.12 and ending equity is ₹130.88.
- The same candidate in an account with ₹100 entered and ended at ₹99.6589574. Including fees makes the share unaffordable. The repaired simulation skips the trade and holds ₹100.
- The simultaneous A/B/C fixture verifies ranking, whole quantities, cash available before exits, an open position excluded from the closed ledger, closes spanning 31 December and near 16% drawdown. Single-stock chart capital also reconciles a position marked in its entry year, compound sizing and incremental external contributions in fixed sizing.

The repaired portfolio uses the chart capital sizing routine and recognizes each position's modeled cost once. Radar rows and independent chart-trade percentages and R still represent the ₹100,000 reference-order analytics. Chart capital and portfolio allocation represent actual held quantities. The chart capital return uses contributed cash as its denominator.

A controlled rerun used identical frozen panels and saved trade rows from `data/swing_trades.pkl` (SHA-256 `9e512d893aff04c6b91c5af965df7ea55178f1514c64ef6b86a66cc679f95e46`). It compared the original snapshot's simulator with the repaired simulator from 1 November 2022 through 17 December 2026. The filtered candidate's last equity fell from ₹2,138,302.16 to ₹2,132,952.30, with 221 closures in both runs, CAGR rounding to 20.2% and drawdown changing from −17.4% to −17.3%. The unfiltered candidate's last equity fell from ₹2,078,671.92 to ₹2,069,062.19, with 281 closures in both runs, CAGR going from 19.4% to 19.3% and drawdown from −27.3% to −27.0%. Saved app summaries made before the repair carry their original portfolio numbers. The controlled rerun preserves those summaries and writes its comparison separately.

## Exploratory walk-forward

[Protocol and prospective seal](portfolio-plan.md). Pre-run SHA-256 `e5eca147b1492c9c1755fa077637c03a1bbacf4c0d311b9f3695e198252bac22`. Repository HEAD `42e2a8b98a58ab6c6cd8522dc2fe6f6447bd5799` with the accompanying audit working tree. Python 3.15.2, pandas 3.1.2, NumPy 2.5.5. Nifty-aligned Asia/Kolkata cache, 1 January 2025 through 17 December 2026 (485 sessions). 496 stocks qualified out of 523 files. Another 27 files were excluded as indices or due to insufficient valid history. The results JSON records every input's SHA-256 and modification time and each included or excluded symbol. Modification time determines whether a same-day candle was saved after market close. The evaluation period ended at the last available completed Nifty session in the cache.

Prior research includes the app's swing summary and saved swing trade rows, with the 2022 onward paper backtest plus the already studied daily cache. Golden cross won the 23-rule pooled training search with 445 closures across 323 stocks at +0.580 net R. Stock best and Top 2 also compare all 23 rules as they become eligible for each stock, so the uncertainty bands do not account for the rule search or wider prior exploratory selection. A simulated historical radar pick is eligible to generate an order only after an observable close. The portfolio uses the following open and rebases the target and risk to that executable price. Two simultaneous picks share the same symbol allocation and risk cap.

| Policy | Costs | Net return | Max drawdown | Avg net R | Profit factor | Turnover | Exposure | Entries / closed / open | 95% excess-return interval |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Fixed VCP | Base | 0.19% | −5.98% | −0.010 | 0.94 | 7.99× | 23.17% | 91 / 81 / 10 | [−56.77, 20.04] pp |
| Fixed VCP | Stress | −1.64% | −5.98% | −0.064 | 0.85 | 7.82× | 23.07% | 91 / 81 / 10 | [−58.29, 18.23] pp |
| Training-fixed | Base | −5.32% | −14.17% | −0.081 | 0.83 | 15.78× | 47.55% | 159 / 149 / 10 | [−59.79, 16.44] pp |
| Training-fixed | Stress | −6.76% | −13.64% | −0.103 | 0.80 | 15.24× | 46.97% | 157 / 147 / 10 | [−61.40, 14.31] pp |
| Stock best | Base | 14.12% | −16.21% | 0.094 | 1.17 | 32.96× | 58.75% | 248 / 239 / 9 | [−43.69, 48.17] pp |
| Stock best | Stress | 10.85% | −17.02% | 0.072 | 1.13 | 30.56× | 57.73% | 238 / 228 / 10 | [−47.38, 48.50] pp |
| Top 2 | Base | 19.68% | −8.68% | 0.195 | 1.34 | 22.79× | 41.60% | 213 / 203 / 10 | [−40.68, 48.62] pp |
| Top 2 | Stress | 7.61% | −9.56% | 0.058 | 1.08 | 23.02× | 42.03% | 223 / 213 / 10 | [−53.34, 31.10] pp |

Nifty returned 8.52% with −15.56% maximum drawdown. Base net returns in 2025 and in the partial 2026 period were 1.41% and −1.21% for fixed VCP, −6.06% and 0.79% for training-fixed, 2.65% and 11.18% for stock best, and 6.80% and 12.06% for Top 2. Top 2 had 86 base closures above the Nifty trend filter for +₹120,017.58, and 117 at or below it for +₹55,156.92. Its corresponding stress P&L was +₹108,423.69 and −₹64,126.56. The five best contributing stocks supplied ₹169,735.01 out of Top 2's ₹175,174.50 closed P&L at base costs. Under stress the five best supplied ₹141,777.62 against ₹44,297.13 total closed P&L. Interpreting this subtraction as attribution avoids assuming that removing these securities would preserve the same allocations. The JSON includes year, regime, symbol and rule breakdowns and a daily cash and holdings ledger.

Fixed VCP had fewer than 100 closures and lost money under stress. Training-fixed lost money in both runs. Stock best breached the 15% drawdown criterion. Top 2 trailed Nifty under stress and its bootstrapped excess-return intervals straddled zero. Missing point-in-time membership, delisted symbols, independent fill observations and an untouched test period preclude a performance pass. The prospective period is sealed by protocol after 18 December 2026. The runner applies the existing-history cutoff and ran no prospective sessions. There is no broker integration or paper-fill data in this audit.

The original prefix replay logged 57 exact order comparisons in `../audit-work/portfolio-prefix.log`. The [repeat check](verify_astra.py) compared IGIL, GROWW, STLTECH, SONACOMS, RELIANCE and TCS through 30 June and 31 December 2025, 30 June 2026 and 10 December 2026. Five short histories were excluded. The other 19 prefixes matched the complete-history training outcomes and all three order streams exactly.

The [second review](astra.md) corrected half-paisa rounding in stress simulations. The revised [results](astra-portfolio.json) and [ledger](astra-portfolio.ledger.json) preserve all closed trade identities and quantities. The two-decimal performance percentages above are unchanged.

## Reproduce

From `market-lab`, use the preserved workspace sibling `audit-work`. Do not refresh its bars. Use trusted local pickles only.

```sh
.venv/bin/python -m unittest discover -s tests -p test_audit_money.py -v
.venv/bin/python -m unittest discover -s tests -p test_execution_audit.py -v
.venv/bin/python -m lab.audit_walk ../audit-work/data/bars ../audit-work/astra-portfolio.json
```

The ledger test records each defect before the repair in `../audit-work/portfolio-money-before.log` and passing cases in `../audit-work/portfolio-money-after.log`. `../audit-work/portfolio-money-candidate.json` contains the comparable saved-strategy reruns. `../audit-work/astra-portfolio.json` contains the input manifest and detailed results, and `../audit-work/astra-portfolio.ledger.json` contains closed trades and daily balances in paisa.
