# Intraday Market / Microstructure Forensic Audit

**Audit date:** 2026-07-28
**Scope:** `marginal_ev_persistence`, `h11_order_flow_state_prediction`,
`h13_fair_value_gated_passive_execution`, `intraday_drift_executable`,
`settlement_time_convergence`, and scripts that directly generated or supplied
their results.
**Restrictions observed:** no API access; no strategy-code changes; no access
to or edits of NBM, geographic, or H9 files.

## Bottom Line

**No positive PnL result in scope survives all required gates.** In particular,
none simultaneously has:

1. a causal, operationally defined timestamp;
2. an exact executable entry and exit price after the signal exists;
3. the applicable exact fee calculation;
4. an observed or defensible fill;
5. a valid settlement outcome or a fully closed round trip;
6. a genuinely untouched evaluation sample; and
7. inference clustered by event date.

The strongest result worth carrying forward is descriptive, not economic:
spread-expansion rows in H13 are followed by a lower YES ask five subsequent
observations later often enough that the script's quote-to-quote arithmetic is
positive in all 19 city files. The six-city diagnostic appears to have selected
SELL, five observations, and the 5% tail. In the other 13 cities, the same
arithmetic covers 219,814 rows and sums to $1,043.142, or $0.004746 per row,
with 13/13 city aggregates positive. This is a cross-city quote-path
association. It is **not passive-order PnL**, because the entry order is assumed
filled at the just-observed ask with no queue, size, trade-through, inventory,
or order-lifecycle evidence.

The safest strategy decision from the present evidence is:

- Reject H11 taker compression and the executable intraday-drift branch as
  currently formulated.
- Treat H6 checkpoint repricing and settlement-time convergence as exploratory
  arithmetic only.
- Permit exactly one next experiment: prospective H13 SELL-on-expansion fill
  validation under a frozen protocol specified below.

## Gate Matrix

`PASS` means the surviving artifact is sufficient for that gate. `FAIL` means
the positive economic claim cannot use that gate. `N/A` means a closed
round-trip does not require settlement outcome.

| Branch / claimed result | Causal time | Exact prices | Exact fees | Fill | Outcome | Frozen split | Date-cluster inference | Economic verdict |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| H6 marginal EV / add PnL | FAIL | FAIL | FAIL | FAIL | PASS | FAIL | FAIL | Invalid PnL claim |
| H11 compression prediction / taker PnL | FAIL | FAIL | FAIL | FAIL | N/A | PASS for thresholds only | FAIL | Directional description only; PnL is negative anyway |
| H13 SELL-on-expansion +$1,609.98 | FAIL | FAIL | FAIL | FAIL | N/A | FAIL for final selected rule | FAIL | Invalid PnL claim |
| Executable intraday drift -$113.07 | FAIL | Conditional | FAIL | FAIL | N/A | FAIL | FAIL | Negative descriptive result; no branch to advance |
| Settlement T-9 momentum +$33.10 / +$18.24 | FAIL | FAIL | FAIL | FAIL | PASS | FAIL | FAIL | Invalid PnL claim |

## 1. H6 Marginal EV Persistence

### What the artifacts actually contain

- `checkpoint_ev.csv` has 4,002 rows for 667 selected contracts, of which 2,226
  rows have a checkpoint quote. There are 646 T-12 rows, 636 T-9 rows, 636 T-6
  rows, and 308 T-18 rows across 175 distinct dates (149 at T-18).
- The saved arithmetic medians are $0.04945, $0.06130, $0.06140, and $0.07325
  per contract at T-6, T-9, T-12, and T-18. The report calls these values
  cents at `analysis_report.md:21-26,36-39,49-52,62-65`. The code computes
  dollar EV as `p_hit - price - fee` at
  `scripts/research/marginal_ev_persistence.py:131-156`. Therefore, for
  example, `0.0614` is **$0.0614 = 6.14 cents**, not `0.0614 cents`.
- The reported `$857.98` T-24 reference PnL at `analysis_report.md:8` is a
  sixfold row-duplication sum. `compute_summary_stats` sums `settle_pnl` over
  every checkpoint row (`marginal_ev_persistence.py:441`). Deduplicating the
  667 contracts gives **$142.9973**. Deduplicating the 664 contracts with at
  least one checkpoint quote gives **$143.4599**, matching the later PnL
  report's approximately $143.46.
- The per-checkpoint settlement arithmetic in `pnl_impact_estimates.md:9-25`
  is reproducible from the CSV under the script's ask and flat-fee assumptions:
  T-12 +$107.557, T-18 +$47.686, T-6 +$75.252, and T-9 +$102.612.
- An independent CR1 intercept calculation clustered by `date` still gives
  positive means under those same assumptions: T-12 $0.166497
  (cluster SE $0.019255, t=8.647), T-18 $0.154825 (SE $0.027159, t=5.701),
  T-6 $0.118321 (SE $0.018064, t=6.550), and T-9 $0.161340
  (SE $0.019621, t=8.223). This does **not** rescue the claim because the
  upstream sample, timestamps, fees, and fills fail.

### Why the economic claim fails

1. **Causal probability failure.** H6 imports `p_hit` from
   `reports/research/unified_ev_pipeline/full_stack_trades.csv`
   (`marginal_ev_persistence.py:38,95-101,216-223`). The core rolling Ridge and
   rolling ECDF use earlier dates, but the source pipeline fits non-core
   isotonic calibrators on the outcomes of all selected non-core trades and
   reruns those same dates (`ev_pipeline_unified.py:568-574,582-604,1307-1338`).
   H6 therefore inherits outcome leakage for 289 of the 714 source trades.
2. **Checkpoint-time failure.** The code declares settlement to be midnight
   UTC after `event_date` and subtracts hours from it
   (`marginal_ev_persistence.py:225-230`). That is not a demonstrated exchange
   close or settlement-publication timestamp. It then selects the quote with
   minimum *absolute* distance within five minutes
   (`marginal_ev_persistence.py:159-197`), permitting a prior or future row.
   Of 2,226 priced rows, 578 have a nonzero gap. The selected quote timestamp is
   not retained in `checkpoint_ev.csv`, so direction and latency cannot be
   audited from the result artifact.
3. **Execution and fill failure.** A displayed `yes_ask_open` is charged as a
   completed one-contract taker fill (`marginal_ev_pnl_estimate.py:57-76`).
   There is no size, order acknowledgement, trade-through, or fill record.
4. **Fee failure.** Every contract is charged the same $0.0055
   (`marginal_ev_persistence.py:51-53`; `marginal_ev_pnl_estimate.py:32-34`).
   No applicable fee schedule, price/quantity formula, rounding rule, or
   account-ledger reconciliation is present.
5. **Selection failure.** There is no untouched H6 holdout. The claimed
   "optimal per-trade checkpoint" chooses the maximum EV after observing all
   checkpoint rows for each contract
   (`marginal_ev_pnl_estimate.py:110-160`). That is an oracle entry policy, not
   an executable rule. The +102% claim at `pnl_impact_estimates.md:27-33` is
   invalid.
6. **Inference failure.** Published t-tests are row-level one-sample tests
   (`marginal_ev_persistence.py:357-363`), despite multiple cities and
   checkpoints sharing the same weather date.
7. **Exit-policy failure.** Comments say exit should be compared with hold EV,
   but the code marks an exit when realized exit PnL is below zero
   (`marginal_ev_persistence.py:267-291`). The 1,165 "exit signals" are not the
   decision described in the report.
8. **Maker result failure.** The deep diagnostic creates a hypothetical maker
   entry from the midpoint and adds a constant rebate
   (`marginal_ev_persistence_deep.py:58-69`). It has no fill model. Its maker EV
   is descriptive arithmetic only.

### Valid descriptive facts vs invalid claims

**Valid descriptive facts:** the selected brackets' saved probability-minus-ask
arithmetic is positive at all four available checkpoint labels; actual
settlement PnL under a displayed-ask plus flat-fee proxy is positive in aggregate
at each label; the edge proxy declines toward T-6.

**Invalid claims:** "HYPOTHESIS CONFIRMED" (`analysis_report.md:123-125`),
maker viability, the `$857.98` reference PnL, the +102% optimal-checkpoint
improvement, and the recommended add/exit policy.

## 2. H11 Order-Flow State Prediction

### Valid descriptive facts

- Thresholds are estimated on events through 2026-02-14 and evaluated after
  that date (`h11_order_flow_state_prediction.py:93-127`). This is the cleanest
  sample split in scope for the threshold-only descriptive question.
- The saved results show compression mean return above the random-row baseline
  in 13/19 cities and expansion mean return below baseline in 18/19 cities.
- Expansion mean return is nevertheless positive in all 19 cities, and the
  compression median return is exactly zero in all 19 cities. The report
  eventually acknowledges the first point at `analysis_report.md:83`; the
  headline language "expansion -> fall" at `analysis_report.md:66,76` is too
  strong.
- The saved JSON test periods end on 2026-07-02 or 2026-07-03, while
  `analysis_report.md:13-15` states the data end on 2026-02-27. The narrative
  does not describe the artifact that is present.

### Why neither inference nor PnL survives

1. `mid_next_5m = groupby(...).shift(-5)` is five **rows**, not five elapsed
   minutes (`h11_order_flow_state_prediction.py:57-89`). The merged source has
   gaps; for example the first Los Angeles bracket rows go 08:00, 08:01, 08:03,
   10:01. No horizon-gap check is made.
2. The row-level Welch tests at
   `h11_order_flow_state_prediction.py:155-170` treat overlapping rows from the
   same bracket/date as independent. No date-clustered or date-block inference
   is reported, and city-level multiple testing is unadjusted.
3. Taker entry uses the current ask, while exit is synthesized as future
   midpoint minus half the current spread rather than the actual future bid
   (`h11_order_flow_state_prediction.py:177-190`).
4. Fees are a hard-coded $0.007 on both legs (`h11_order_flow_state_prediction.py:30,189`)
   with no exact fee reconciliation.
5. Quote size and actual fills are absent.

**Valid description:** extreme spread changes are associated with different
subsequent five-observation midpoint paths in the post-Feb-14 rows.

**Invalid claim:** a causal five-minute microstructure mechanism has been
statistically established. The branch's taker PnL is negative even under its
optimistic exit proxy: -$14,195.777 over 299,543 rows, or -$0.047391 per row.

## 3. H13 Fair-Value-Gated Passive Execution

### What survives descriptively

- The final positive artifact `h13_maker_sell_h5_p05.json` sums to 308,359
  rows, +$1,609.977, and +$0.005221 per row, with 19/19 city aggregates
  positive.
- `h13_phase2_diag.json` contains a six-city parameter diagnostic. Excluding
  those six cities from the final JSON leaves 13/13 positive city aggregates,
  219,814 rows, +$1,043.142, and +$0.004746 per row. This cross-city
  replication is the strongest descriptive result in scope.
- The result is not fair-value-gated. The report explicitly says the gate was
  dropped (`analysis_report.md:93-97`), and the phase-3 script reads only
  ticker, timestamp, date, bid, ask, and midpoint
  (`h13_phase3_honest_grid.py:18-31`).

### Why +$1,609.98 is not PnL

1. **No passive fill event exists.** After observing spread expansion at the
   current ask, the script credits a maker YES sale at that same ask for every
   signal row (`h13_phase3_honest_grid.py:42-61`). There is no post-signal order,
   queue position, ask-side trade, trade-through, size, cancellation, or
   exchange fill.
2. **The horizon is five rows.** Exit is `idx + 5`, not timestamp plus five
   minutes (`h13_phase3_honest_grid.py:50-61`). This inherits the source gaps
   and creates many overlapping, unconstrained positions.
3. **No inventory/capital process exists.** All 308,359 overlapping signals are
   summed as independent one-contract trades. There is no collateral,
   per-bracket inventory limit, order exclusivity, or forced-flat handling.
4. **Fees are not exact.** Maker fee is assumed zero and only a flat $0.007 exit
   charge is deducted (`h13_phase3_honest_grid.py:8,59-61`).
5. **The selected final rule is not untouched.** The six-city phase-2 JSON
   compares directions, horizons 1/3/5/10, and tail probabilities 3%/5%/10% on
   the same post-Feb-14 period. Phase 3 then applies the selected SELL/h5/p05
   rule to all 19 cities, including the six discovery cities. The 13-city
   subset is useful replication, but it is not a date holdout.
6. **Inference is not date-clustered.** Phase 4 runs row-level Welch and
   permutation tests (`h13_phase4_falsification.py:125-147`) and a t-test across
   19 city means (`h13_phase4_falsification.py:176-187`). Neither handles
   common event dates.
7. **The placebo does not test fills.** It merely samples random rows and
   applies the same assumed-entry arithmetic
   (`h13_phase4_falsification.py:105-123`).

### Provenance breaks

- `analysis_report.md:103` names
  `reports/research/h13_fair_value_gated_passive_execution/h13_phase3_results.json`;
  that file is absent.
- `analysis_report.md:105` names `scripts/research/h13_phase2_diag.py`; that
  script is absent and has no history in the current Git repository.
- The surviving phase-3 outputs are `h13_maker_buy_h5_p05.json` and
  `h13_maker_sell_h5_p05.json`.
- The report says the test period is 2026-02-15 through 2026-02-27
  (`analysis_report.md:42-44`), while `h13_results.json` says through
  2026-06-30 and the merged files used by phase 3 extend into July.

**Valid description:** after large spread expansions, the recorded ask tends to
be lower five subsequent observations later, broadly across cities.

**Invalid claims:** +$1,609.98 PnL, 0.52-cent executable edge, 19/19 profitable
maker markets, fee robustness, and proof that passive microstructure execution
is viable (`analysis_report.md:17-28,47-55,83-88,109-115`).

## 4. Executable Intraday Drift

The saved result is negative: 1,644 event trades, -$113.070267 total,
-$0.068778 mean, 41.00% positive, and one-sided random-bracket p=1.0. All ten
series aggregates are negative. This is a useful rejection fact under the
script's definitions.

It is not a fully causal executable backtest:

- `close` is each event's maximum observed timestamp, known only after the
  event, and T-8/T-1 are defined relative to it
  (`backtest_intraday_drift_executable.py:62-66`).
- Entry and exit use the first recorded ask/bid at or after the retrospective
  cutoffs with no maximum latency (`backtest_intraday_drift_executable.py:40-59`).
- Best-quote size and fills are absent.
- The fee is an unreconciled `0.007 * price * (1-price)` per leg
  (`backtest_intraday_drift_executable.py:35-37,119`), with no schedule version,
  quantity treatment, or rounding.
- There is no development/evaluation split.
- The random-bracket null samples independently within city-event and does not
  cluster common dates (`backtest_intraday_drift_executable.py:138-154`).

No positive result survives here, and the negative direction is strong enough
that this branch should not be the next experiment.

## 5. Settlement-Time Convergence

### Valid descriptive facts

Under the scripts' retrospective snapshots:

- The biggest T-24-to-T-9 midpoint increase picks the eventual YES bracket in
  2,278/2,973 city-events (76.62%).
- The highest T-9 midpoint bracket is even more accurate at 78.57% and has
  higher synthetic PnL (+$44.01 versus +$33.10). Thus the claimed momentum
  mechanism is not shown to beat the simpler contemporaneous market-price rule.
- Accuracy rises toward the final observed rows while synthetic PnL falls,
  which is a valid description of convergence and diminishing remaining payout.

### Why the T-9 PnL claim fails

1. Each bracket's `max_dt`, a future endpoint, defines T-24/T-12/T-9/T-6/T-3;
   the nearest row on either side is then selected with no tolerance
   (`midday_momentum_final.py:47-64`). The earlier convergence and momentum
   scripts use the same retrospective construction.
2. Entry is midpoint or midpoint plus/minus a fixed half-cent based on a
   hard-coded one-cent spread (`midday_momentum_final.py:29-30,102-119`), not
   the recorded contemporaneous ask. Calling this "worst-case fill" is
   unsupported.
3. A flat $0.005 fee is used without exact schedule or rounding.
4. T-9 is selected after comparing four timepoints and several methods on the
   same 2,973 observations (`midday_momentum_final.py:138-188`). There is no
   holdout.
5. The binomial null of 50% is not an economic null for a multi-bracket market
   and ignores price-dependent asymmetric gains/losses
   (`midday_momentum_final.py:214-229`). It also treats multiple cities on the
   same weather date as independent.
6. "Reversed PnL" is computed by negating PnL rather than executing the opposite
   contract at its price (`midday_momentum_final.py:211`).
7. No quote size or fill evidence is present.

The +$33.10 midpoint and +$18.24 fixed-spread claims at
`analysis_report.md:18-27,51-59` are invalid PnL claims. The report's statement
that the signal is "real, validated" (`analysis_report.md:160-173`) is not
supported.

### Provenance breaks

`source_register.md` cites `_explore_compact.py`, `_explore_midday.py`,
`_explore_settlement.py`, and `_explore_settlement2.py`. None is present or has
history in the current Git repository. The generated JSON/CSV artifacts exist,
but the exploratory claims cannot be exactly reproduced from the cited files.

## Frozen Minimal Experiment

### Name

**H13-E1: Prospective SELL-on-expansion passive-fill validation**

### Why this experiment

It tests the single strongest replicated descriptive fact while directly
measuring the gate that invalidates H13: whether an order submitted *after* the
spread-expansion signal actually fills at a profitable price. It does not
require modifying strategy code for this audit. The required BBO, order
acknowledgement, fill, cancellation, trade, and fee-ledger records are clearly
collectable prospectively.

### Freeze before collection

1. **Universe:** the same 19 KXHIGH series; one contract maximum per bracket;
   no new order while a bracket position or order is open.
2. **Evaluation sample:** first 60 complete new event dates after collector
   activation. No interim rule changes and no stopping on PnL.
3. **Clock:** exchange/server UTC. A signal at time `t` may use only messages
   received by `t`. No use of event-last timestamps.
4. **Signal:** YES spread at `t` minus YES spread at the latest BBO at or before
   `t-60s`. Both BBOs must be no more than five seconds stale. Trigger when the
   change is at least the city-specific 95th-percentile threshold already
   estimated from events through 2026-02-14. Freeze those 19 numeric thresholds
   in the experiment manifest before the first evaluation date.
5. **Entry:** after computing the signal, submit one SELL-YES limit order at the
   then-current ask. Record local receive time, signal time, send time, exchange
   acknowledgement, order ID, price, displayed size ahead if available, every
   orderbook update, fill, partial fill, cancel, and rejection. Cancel any
   unfilled remainder after 60 seconds. The signal-row ask is never credited
   unless an exchange fill confirms it after submission.
6. **Exit:** for filled quantity only, submit a marketable IOC BUY-YES exactly
   five elapsed minutes after each fill. Use actual fill price(s). If not flat,
   continue marketable attempts and charge the worst eventual fill; unresolved
   quantity is marked to the maximum contractual liability.
7. **Fees and cash:** use the actual account ledger for maker/taker fees,
   rebates, rounding, and quantity. Reconcile order-level PnL to account cash.
8. **Outcome:** this is a closed round trip, so settlement is normally N/A.
   Any quantity not closed is scored from actual settlement with full fees and
   liability.
9. **Estimands:** (a) intent-to-trade PnL per signal, assigning zero entry PnL
   to unfilled orders but including any cancellation/other costs; (b) PnL per
   filled contract; (c) fill probability within 60 seconds; (d) adverse
   selection from signal BBO to fill and from fill to five minutes.
10. **Inference:** aggregate all cash PnL within event date, then use a
    two-sided date-block bootstrap and CR1 standard errors clustered by event
    date. Also report city leave-one-out results. Rows/orders are never treated
    as independent.
11. **Pass gate:** after 60 dates, the lower 95% date-clustered confidence bound
    for intent-to-trade net PnL is above zero, the filled-contract bound is
    above zero, and at least 12/19 city point estimates are nonnegative. Failure
    of any condition rejects the branch. No secondary configuration may
    replace the frozen rule in this experiment.

## Exact Files Reviewed

### Target reports and artifacts

- `reports/research/marginal_ev_persistence/analysis_report.md`
- `reports/research/marginal_ev_persistence/checkpoint_ev.csv`
- `reports/research/marginal_ev_persistence/summary_results.json`
- `reports/research/marginal_ev_persistence/deep_diagnostic.md`
- `reports/research/marginal_ev_persistence/deep_diagnostic_results.json`
- `reports/research/marginal_ev_persistence/pnl_impact_estimates.md`
- `reports/research/marginal_ev_persistence/pnl_estimates.json`
- `reports/research/h11_order_flow_state_prediction/analysis_report.md`
- `reports/research/h11_order_flow_state_prediction/h11_results_summary.json`
- `reports/research/h13_fair_value_gated_passive_execution/analysis_report.md`
- `reports/research/h13_fair_value_gated_passive_execution/h13_results.json`
- `reports/research/h13_fair_value_gated_passive_execution/h13_phase2_diag.json`
- `reports/research/h13_fair_value_gated_passive_execution/h13_maker_buy_h5_p05.json`
- `reports/research/h13_fair_value_gated_passive_execution/h13_maker_sell_h5_p05.json`
- `reports/research/intraday_drift_executable/executable_drift_summary.json`
- `reports/research/intraday_drift_executable/executable_drift_trades.csv`
- `reports/research/intraday_drift_executable/executable_drift_by_series.csv`
- `reports/research/settlement_time_convergence/analysis_report.md`
- `reports/research/settlement_time_convergence/midday_momentum_final_results.json`
- `reports/research/settlement_time_convergence/midday_momentum_v2_results.json`
- `reports/research/settlement_time_convergence/midday_convergence_results.json`
- `reports/research/settlement_time_convergence/midday_convergence_v2_results.json`
- `reports/research/settlement_time_convergence/midday_convergence_trades.csv`
- `reports/research/settlement_time_convergence/midday_convergence_v2_trades.csv`

The research briefs and source registers in each of the four named report
directories were reviewed for data lineage and cited-file provenance.

### Direct scripts

- `scripts/research/ev_pipeline_unified.py`
- `scripts/research/marginal_ev_persistence.py`
- `scripts/research/marginal_ev_persistence_deep.py`
- `scripts/research/marginal_ev_pnl_estimate.py`
- `scripts/research/h11_order_flow_state_prediction.py`
- `scripts/research/h13_fair_value_gated_passive_execution.py`
- `scripts/research/h13_phase3_honest_grid.py`
- `scripts/research/h13_phase4_falsification.py`
- `scripts/research/backtest_intraday_drift_executable.py`
- `scripts/research/midday_convergence_analysis.py`
- `scripts/research/midday_convergence_analysis_v2.py`
- `scripts/research/midday_momentum_analysis.py`
- `scripts/research/midday_momentum_v2.py`
- `scripts/research/midday_momentum_final.py`

### Primary in-scope data lineage

- `reports/research/unified_ev_pipeline/full_stack_trades.csv`
- `data/raw/kalshi_1min/*.csv`, traced through the H6 loader
- `data/processed/merged_1min/*.csv`, traced through the H11, H13, drift, and
  settlement loaders; the Los Angeles file was spot-checked for timestamp gaps

No API was called. No file outside this audit report was changed.
