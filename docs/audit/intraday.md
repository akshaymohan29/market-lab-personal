# Intraday strategy audit

**PASS** for the targeted synthetic timing and execution checks and the frozen five-minute and hourly execution replay. **BLOCKED** for full end-to-end timeframe coverage. The frozen sample has five-minute and hourly candles. The one-minute and 15-minute checks use synthetic fixtures. No broker, live market requests, or unseen evaluation data were used.

| Evidence | Coverage | Result |
|---|---|---|
| Strategy predicates and stops | 39 registered rules with positive, negative and threshold vectors. The fixture supplies precomputed feature values. | No mismatches after the Double Bottom repair. |
| Prefix and changed-suffix replay | 39 rules × four timeframes × both price orientations × two modifications. Checks the signal, stop and causal feature arrays after removing or mutating future stock, Nifty and daily candles across the daily warm-up boundary. The final-bar marker describes the supplied slice and is exempt from the comparison. | 624 rule comparisons. No mismatches. |
| Exact exit mechanics | Eight modes. Hand-computed stops, gaps, targets, same-bar stop/target collision, break-even activation, scaling, trailing, and square-off cases. | No mismatches. |
| Chart state and entry | Each of 1m, 5m, 15m and 60m. Next-open entry, pending and open status, missing entry candle, historical square-off, and one filled entry per side/rule/trend per day under the default. | No mismatches in tested paths. |
| Five-minute frozen execution | AZAD, NIFTY, SENSEX. All 39 rules produced eligible trades across the sample, 1,486 entries and 11,888 mode outcomes. NIFTY chart separately matched 2,041 exits. | No mismatches. |
| Hourly frozen execution | AZAD, CUPID, INDHOTEL, NIFTY, SENSEX. 32 rules produced eligible trades, 12,174 entries and 97,392 mode outcomes. NIFTY chart separately matched 18,248 exits. | No mismatches. |

The chart accepts four timeframes and has eight exit modes. A 60-minute candle cannot construct ORB 15m or ORB 30m. That makes both opening range rules, NR7 + ORB, ORB+VWAP+RVOL and OR-low sweep unavailable on the hourly chart. The first hourly Afternoon HOD signal could start at 14:15 and would require a 15:15 entry, which is outside the entry window. Double Bottom had no eligible hourly trade after the neckline repair. It has a manual fixture and hourly prefix coverage. Frozen execution uses the intraday trend filter, both orientations, and production signal and trend inputs. It does not constitute an independent indicator formula audit or cover every trade under all other trend selections.

## Saved counterexamples and repairs

All synthetic dates below are 5 October 2026 in Asia/Kolkata. The regression names are in [the execution audit suite](../../tests/test_audit_intraday_execution.py). Initial failures were observed in the untouched isolated audit copy. The separate neckline failure log is `../audit-work/intraday-neckline-before.log`.

| Defect | Expected and original result | Repair and regression |
|---|---|---|
| Entry skipped over a missing candle | An hourly signal at 09:15 with no 10:15 candle should have no fill. The chart filled at 11:15. Equivalent failures reproduced on 1m, 5m and 15m. | Require the exact same-session next candle. `test_missing_expected_open_is_never_substituted_with_later_open` |
| Unseen price path and premature square-off | An EOD exit requires the full path to the candle ending at 15:15. Missing the 09:30 or 15:10 five-minute candle still produced a closed time exit in the original chart. An old newest session could also be shown as open after square-off. | Use the continuous observed path, retain confirmed exits before its first gap, and suppress unresolved historical outcomes. A latest incomplete position can appear as open before 15:15. `test_missing_squareoff_does_not_emit_a_closed_trade` |
| Closed stop disappeared on a historical cutoff | A stop at 95 on an entry candle with low 94 was already realized. The original backtest returned zero rows until the session advanced. | Retain a multiexit row when every outcome and the initial-stop MFE are final. `test_already_realized_stop_retained_on_partial_session` |
| Missing opening candle shifted the ORB window | Removing 09:15 or 09:20 should invalidate the relevant opening window. Range values were generated from the first available bars by count. | Require the full scheduled opening interval with distinct minutes. `test_opening_ranges_keep_scheduled_clock_windows` |
| One-minute preparation used a 15-minute clock | The chart used one minute, while the backtest prepared the same timeframe as 15 minutes. | Share the declared timeframe durations. `test_timeframe_prepare_minute_duration` |
| Double Bottom kept prior-day pivots and the wrong neckline | A next-session close triggered from two old lows. On a same-day pattern with a between-pivot high of 104, the original rule accepted a close at 103 by comparing a different high of 102. A pivot from yesterday could also be confirmed today. | Clear patterns on date changes, require same-day pivot origins and use the high strictly between the confirmed lows. `test_double_bottom_does_not_keep_prior_session_lows`, `test_double_bottom_uses_between_pivot_high_and_same_session_pivots` |
| Display rounding changed win rate | A +0.004 R trade should display 0.00 R and count as a win. It was treated as a non-win. | Aggregate full-precision returns and round only the display values. `test_chart_win_rate_uses_net_r_before_display_rounding` |
| A quote timeout hid cached history | Completed five-minute history should remain readable on a timeout. It was bypassed. | Fall back to cached completed bars when a quote pull fails. `test_cached_chart_candles_survive_a_quote_timeout` |

## Reproduction

From the Market Lab checkout:

```sh
.venv/bin/python -m unittest discover -s tests -p 'test_audit_intraday*.py' -v
MARKETLAB_AUDIT_BARS=../audit-work/data/bars .venv/bin/python -m unittest discover -s tests -p 'test_audit_intraday*.py' -v
.venv/bin/python -m unittest discover -s tests -p 'test_execution_audit.py' -v
```

The default command skips the frozen replay. The opt-in log `../audit-work/intraday-frozen-after.log` emits each input SHA-256, row count, first date, last date and per-symbol outcome counts. Input times are IST. Intraday bars run from 29 December 2023 through 17 December 2026. Daily context runs from 13 December 2021 through 17 December 2026. Frozen inputs are strictly earlier than 18 December 2026. The seeded stock and benchmark fixtures use 4719 and 128. There is no random sampling of frozen files.

The reference ledger reads raw OHLC separately and calculates its own ATR, eligible scheduled fills, costs and return arithmetic. Exact fields include entry and exit timestamps, exit status and reason, and rounded display prices and R where the chart exposes them. Unrounded arithmetic uses a predeclared absolute tolerance of `1e-9` in price/R and `1e-12` in round-trip cost fraction. Exit defaults preserve an adverse same-bar stop/target order and fill a target gap at the limit price. When a 1R touch could be followed by a break-even retest on the same candle, the simulation assumes the retest; a trail calculated from a bar applies on the following bar. OHLC cannot distinguish these paths.

The adverse replay deducts 10 basis points from each simulated exit fill, including both scale legs. Across all repeated mode outcomes, gross R fell by 1,472.592 R on five-minute replay and 9,113.100 R on hourly replay before baseline round-trip costs. These aggregations repeat each entry across eight exits and describe fill sensitivity only. Exact sequencing, missed fills, and liquidity at the next open require finer observations or paper execution data.
