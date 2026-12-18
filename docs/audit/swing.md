# Swing signals and fills

**Builder result — synthetic checks pass after repair.** The independent reference agrees with production on every exercised rule and exit combination. Executability of same-close exits remains unverified.

| Evidence | Result |
|---|---|
| Raw signal registry | 23 rules with both positive and negative observations. Compared 80,040 rule decisions and stop prices at 3,480 bar positions. |
| Entry and exit replay | Positive trade replay for all 141 supported raw rule and exit pairs and six filtered VCP exit pairs. Compared exact signal and exit indices and reasons alongside unrounded stop, entry, initial risk and exit prices. Exercised the batch entry point through a fixture-load patch, including the filtered allocation candidates. |
| Hand-calculated exit cases | 25 cases across seven exits. Included equality at stop and target, both barriers touched, inclusive gap stop, gap target, next-session trailing-stop activation, high-versus-close trailing treatment and session-limit boundaries. |
| Entry boundaries | Exercised first eligible signal index 260, pending latest-close signal, next-open fill at a different price, overlap suppression, missing or flat market regime, exact prior high, exact breakout volume and exact 25% initial risk. Exact threshold fixtures do not cover each individual predicate across the 23 rules. |
| Repaired failures | Two confirmed percentage-boundary discrepancies are recorded below. Tests now pass at exact thresholds and on either side. |

| Synthetic symbol and signal date | Rule | Expected | Before repair | Regression |
|---|---|---|---|---|
| AUDIT-SWING, 2022-01-03 IST | Earnings-style gap & go | Previous close ₹100 and open ₹103 produce exactly +3%. The strict greater-than threshold rejects the signal. | A computed gap of 3.0000000000000027% triggers the signal. | `test_exact_three_percent_open_gap_is_not_above_threshold` |
| AUDIT-SWING, 2022-01-03 IST | 20-day breakout | Previous close ₹100 and close ₹135 produce exactly +35%. The breakout survives the filter for absolute changes greater than 35%. | A computed change of 35.00000000000001% suppresses the signal. | `test_exact_thirty_five_percent_close_change_is_not_above_filter` |

Production now allows 1e-12 percentage points for numerical error at the strict 3%, 12%, 15-point and 35% comparisons. Before repair the focused suite had six passes and two expected failures. The added bull-flag and relative-strength fixture checks both sides of their strict thresholds and the exact boundary.

For an ambiguous candle touching both barriers after the open, both the reference and production assume the stop traded first. In the adverse target-fill variant, a gap to ₹134 on a ₹130 target fills at ₹130, reducing the gain by ₹4 per share. For close-based exits, the next-open variant changed ₹99 to ₹93 for EMA20, ₹101 to ₹93 for MR5 and ₹100 to ₹93 for the fixed five-session exit. EMA20 and MR5 depend on the close that provides the simulated fill. The time exit is scheduled before the close, but the quoted close still provides a distinct execution assumption. These are deterministic sensitivities, with no estimate of how often they occur in market data.

The reference uses raw in-memory OHLCV fixtures, a scalar price and volume calculation and an independent replay. The main fixture uses Python's seeded generator with seeds 0–9 and 600 synthetic weekdays per seed from 2021-01-04 through 2023-04-21 in Asia/Kolkata. Each synthetic benchmark omits every 79th row and changes regime over time. Dates and reasons compare exactly. Price and risk comparisons use absolute tolerance ₹1e-8 and relative tolerance 1e-10. The hand cases compare exact prices. The test neither opens local candle caches nor uses live data. No historical symbols, broker or sealed final-period inputs were used.

Run the focused suite from the Market Lab directory.

```sh
.venv/bin/python -m unittest discover -s tests -p test_audit_swing.py -v
```

The command exits 0 with nine passing tests and no skips.
