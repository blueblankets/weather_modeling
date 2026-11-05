# Next Actions

Status: **CANONICAL ACTIVE QUEUE**
As of: **2026-11-04**

This file contains only active, dependency-ordered work. Detailed history belongs
in research reports and the archive.

## Current user-directed scope

As of 2026-11-04, Researcher 1 must use existing project data only. Do not
collect, refresh, recover, or launch external data in this assignment. Existing
collector code and artifacts remain preserved.

## Active workers

| Priority | Task | Branch | Completion condition |
|---:|---|---|---|
| — | R6 task #72 operator-aware center | `codex/researcher6-operator-aware-center-v1` | Owner completes its one frozen weather score; no retuning or source work |
| — | R1 task #89 conditional #72 market-RPS screen | `codex/r1-r6-operator-aware-market-rps-v1` | Score only if #72's frozen weather verdict passes and hash-bound existing market inputs pass key-only preflight; no new weather or quote data |

## Model experiment status and gate

The existing-data C1+B annual-cycle modulation v2 result on branch `f926733`
is **NO ADVANCE**: CRPS improved by `0.00583°F`, below the frozen `0.01°F`
effect threshold, with only five station point improvements and a wholly
adverse KPHX interval. Do not promote or retune this feature set on its exposed
2023–2024 rows.

The adaptive discrete settlement head and bounded soft-prior successor have
also already been scored and rejected on exposed rows. The first lowered pooled
RPS but materially regressed KMSY and tail contracts; the successor repeated
those station/tail failures. Do not rerun either arm or treat the discrete head
as the active next experiment. C1 remains the comparator. Any new model work
must use existing data, have a materially distinct predeclared mechanism, and
avoid active experiments already registered on the board.

Task #66's saved-output weather-CRPS comparison passed its frozen gates: full-
history C1 `0.92775°F` versus #53 `0.88866°F` on identical 42,657 rows, delta
`-0.03909°F` (95% CI `[-0.04635, -0.03194]`). It overlaps R2's prior #53/C1
fallback screen and is not separate model evidence. R2's market-RPS comparison
on 31,412 market keys improved C1 by `0.004959` RPS but remained `0.026705`
worse than midpoint, with tail outcomes `0.004348` RPS worse. Do not call this
a Kalshi edge or retune the exposed data. R7 task #59 lowered CRPS but failed
its frozen central-90 calibration safeguard by `0.0728` percentage points
above the maximum allowed degradation; do not retune the skew on its exposed
folds. R1 task #69 was preregistered at
`codex/r1-r7-composite-market-rps-v1` commit `728a676` and ended NO_SCORE
because #59 did not pass its original weather gate. No market rows were loaded
by #69. R2 task #67 reports a C1-relative RPS improvement for #55 but remains
worse than midpoint, with adverse open-tail RPS. R5 task #68 also missed its
fixed `0.010°F` CRPS gate and retains only assumed historical availability.
R6 task #70 rejects the raw running maximum as a hard floor on the exposed
proxy target. R5 task #71 is now **REJECTED / NO ADVANCE**: its HRRR hourly
thermal-curvature correction improved CRPS by `0.007413°F`, below the frozen
`0.010°F` practical gate, with KDEN/KSEA adverse point estimates and nine
regressing folds. Historical first-receipt and settlement timing remain
uncertified; do not retune or open another station-specific curve search on
these exposed folds. See the report at `codex/researcher5-hrrr-thermal-curvature-v1`
commit `6b441bf`.

R6 task #72 is the current owner-scored weather candidate. R1 task #89 is a
separately frozen, one-score informational market-RPS screen on the existing
31,412-row panel; it remains NO_SCORE until #72 passes its original weather
gates and the exact candidate/market key preflight is committed. No market
outcomes may be opened before that preflight. The current no-collection
direction prevents starting the source-bound #21/#11 confirmation stream.

R1 task #73's preregistered HRRR cycle-to-cycle remaining-maximum correction
was **NO ADVANCE** on 42,657 exposed family-B test decisions: CRPS changed by
`+0.0000366°F` (95% date-bootstrap CI `[-0.0001529, +0.0002236]`), only four
stations improved, and the `0.010°F` effect gate failed. Do not retune these
dates or run a downstream market screen for this candidate. See the #73 report.

R1 task #77 stopped before market scoring: #45's saved forecast keys match
family B, but cover only 29,979 of the authoritative 31,412 market rows. Its
frozen protocol prohibited fallback and panel shrinkage; 1,433 KLAX keys over
34 station-dates are uncovered. No market prices, winner indices, or RPS
outcomes were used. See `reports/research/r1_online_width_market_rps_v1/REPORT.md`.

R1 task #78 then scored a separate frozen C1-fallback policy over all market
keys. Candidate RPS was `0.087711` versus midpoint `0.056540` (delta
`+0.031171`, 95% date-bootstrap CI `[+0.026968, +0.035663]`). It beat the
matched B+C1 fallback by only `0.000823`, below the `0.001` practical
threshold, and lost to midpoint at all eight stations, with adverse open-tail
RPS. Reject this exact policy; do not retune the exposed rows. See
`reports/research/r1_online_width_c1_fallback_market_rps_v1/REPORT.md`.

R1 task #79 then screened the already-scored R5 #51 HRRR path candidate with
the same exact C1 fallback policy. Candidate RPS was `0.086859`, improving
matched B by `0.001674` (95% date CI `[-0.002145, -0.001210]`), but remained
`+0.030320` worse than midpoint (95% CI `[+0.026154, +0.034782]`), with no
station gains versus midpoint and an adverse open-tail market difference.
Reject this fixed market policy; do not retune #51 on the exposed panel. Any
next market-facing model must be a distinct, separately registered use of
existing data, with strict point-in-time inputs and proxy-only interpretation.
See `reports/research/r1_r5_hrrr_path_market_rps_v1/REPORT.md`.

R1 task #82's exact-time market-midpoint temperature calibration is **NO
ADVANCE**: it improved midpoint RPS by only `0.000334` (candidate-minus-market
`-0.000334`; 95% CI `[-0.000710, +0.000055]`), missing both the `0.001` effect
gate and the interval gate. Seven of eight station points improved and
open-tail RPS improved, but the global result is too small and uncertain. Do
not retune gamma or add station/time variants on this exposed panel. The
experiment used only the frozen existing rows and collected no data. See
`reports/research/r1_exact_time_midpoint_temperature_v1/REPORT.md`. An aborted
scoring invocation computed held-forward means before a later invocation
produced the saved output, exceeding the execution-level one-score allowance;
retain the result as development diagnostic only and do not score these rows
again.

R1 task #85's frozen R7 #53-to-midpoint pool is **NO ADVANCE** on the exposed
exact-time panel. The all-row adapted-minus-midpoint delta was `-0.000101` RPS
(95% date-cluster CI `[-0.000244, +0.000038]`), missing both the `-0.001`
practical gate and the interval gate. The matched-only delta was `-0.000100`
(95% CI `[-0.000248, +0.000044]`). Six of eight station means improved and
the open-tail delta was `+0.000220`, but neither changes the primary failure.
The #53-only policy with midpoint fallback was `+0.022503` RPS worse than
midpoint after the secondary-label correction. Do not retune the weight grid
or reuse this panel for confirmation. This result is correlated with #82,
#83, #84, and #66 and establishes no executable edge. See
`reports/research/r1_r7_prequential_market_weather_pool_v1/REPORT.md` and its
`AMENDMENT_001_METRIC_LABEL_CORRECTION.md`. No new data were collected.

R1 task #86's frozen high-disagreement #53 overlay is **REJECTED** on the same
exposed exact-time panel. It worsened all-row midpoint RPS by `+0.00398222`
(95% date-cluster CI `[+0.00221569, +0.00591153]`), worsened matched-only RPS
by `+0.00420323`, and improved zero of eight station means. Do not retune the
trigger or reuse this panel as confirmation. The input-only preflight and one
score used only committed files; no collection occurred. See
`reports/research/r1_r7_disagreement_overlay_v1/REPORT.md` and
`COVERAGE_PREFLIGHT.md`.

R1 task #88's station-aware #53 pool is **INCONCLUSIVE / NO ADVANCE** on the
same exposed panel. All-row adapted-minus-midpoint delta was `-0.00002943` RPS
(95% date-cluster CI `[-0.00016711, +0.00010553]`), with only three of eight
station means improved. Matched-only delta was `-0.00002162` (95% CI
`[-0.00016691, +0.00011777]`). The #53-only policy with midpoint fallback is
`+0.02250331` worse than midpoint. Do not retune the weights or shrinkage rule
on this panel. The result used only committed data and one score; a diagnostic
label was corrected from saved aggregate means without reloading rows or
rerunning the score. See `reports/research/r1_r7_station_aware_pool_v1/REPORT.md`
and `AMENDMENT_001_METRIC_LABEL_CORRECTION.md`.

## Dependency-ordered queue

1. **Deferred under the current no-collection direction: recover the 32 missing Innovation V2 source records.**
   Recover genuine source-bound GFS plus all 31 GEFS-member records for the
   KDEN 2026-07-16 ledger row, validate their immutable identities, and rerun all
   393 original keys under the already-fixed method. Do not retune against the
   exposed July-August dates or reduce the full ledger to the 392-row diagnostic.

2. **Deferred under the current no-collection direction: repair NBM corrected-window source coverage.**
   Collect or recover the missing fixed-LST valid hours in a new version while
   retaining all source-certificate gates. The current 43-date / nine-ridge-row
   result is a source-coverage NO-GO and cannot support promotion.

3. **Deferred under the current no-collection direction: finish collector acceptance before bulk collection.**
   The LAV adapter and frozen local plan exist, but no bulk run is authorized by
   code completion alone. Require real-source overnight-readiness evidence and a
   measured estimate. Obtain explicit approval before new Google Cloud spending.

4. **Obtain fresh Residual V1 confirmation.**
   Predeclare an untouched temporal or geographic confirmation set for the
   corrected current-run residual feature. The narrow retrospective gate reversal
   on exposed dates is not promotion evidence.

5. **Resolve the ASOS five-minute operator limitation.**
   Bind the one-minute Page-2, running five-minute climate-extremum, final CLI,
   and payout revision semantics before certifying any hard lower bound or exact
   settlement label.

6. **Deferred under the current no-collection direction: complete the selected additional-forecast tranche.**
   Preserve official source identities and gaps. Add new model families to the
   modeling table only after source and causal-availability gates pass.

7. **Station-aware #53 adjustment completed with no advance.**
   Do not retune task #88's weights or shrinkage on the exposed panel. Any
   future station-aware model requires a distinct preregistration and genuinely
   untouched confirmation; KDEN/NBM and KSEA/HRRR-residual remain hypotheses,
   not automatic station overrides.

8. **Do not repeat the current exposed intraday-residual feature families.**
   The trajectory-state (#4), time-gated observation interaction (#40),
   lagged residual-memory (#49), and HRRR thermal-curvature (#71) attempts are
   already rejected or no-go on their registered scopes. A future weather
   score needs a materially distinct mechanism supported by existing, causal
   inputs; do not repackage those exposed features as a new full-residual
   representation.

9. **Complete the frozen R1 #89 informational screen only if R6 #72 passes.**
   Use the already-saved market panel and the exact all-row key/fallback policy.
   Any later claim about edge still requires bound settlement, executable
   prices, fresh dates, and prospective execution evidence.

## Do not start or repeat

- Do not treat exact 05:00 as the project's canonical decision point.
- Do not impose raw `max_temp_so_far_f` or a post-hoc buffer as a hard floor.
- Do not use the legacy Open-Meteo rolling ridge as a causal benchmark.
- Do not reuse the shifted weather-bracket formulas `1-S(c-1)`,
  `S(f-1)-S(c)`, and `S(f)`.
- Do not adopt NBM globally or at KDEN from the exposed development result.
- Do not promote KSEA residuals from the exposed exact-05 result.
- Do not promote corrected Residual V1 without fresh confirmation.
- Do not retune or promote C1+B annual-cycle modulation v2 on its exposed
  2023–2024 dates; it failed its frozen advance gate.
- Do not treat the 392-row Innovation V2 diagnostic or nine-row NBM ridge result
  as a complete corrected-window experiment.
- Do not rerun immutable V6 full history for ordinary feature additions.
- Do not launch paid/cloud collection without the applicable approval and cost
  boundary.

The previous queue is preserved at
`docs/archive/NEXT_ACTIONS_pre_2026-09-07.md`.
