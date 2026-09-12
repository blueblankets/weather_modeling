# Weather-versus-Kalshi root-cause audit V1

Verdict: **BENCHMARK_DEFECT_FOUND**.

The V2 benchmark translated the weather head's survival curve into contracts
one degree too low. Repairing only that mapping improves C1 RPS from `0.09592`
to `0.08820` and removes 19.6% of the original C1-minus-market gap. It does not
reverse the result: Kalshi remains better by `0.03166` RPS, with a 95%
station-stratified station-date bootstrap interval of `[0.02787, 0.03560]`.

After the repair, the failure mechanism is **mixed center and distribution**.
Center error is the larger overall upper-bound mechanism and explains nearly
all of the gap's growth in large-error rows. The fixed, single-logistic
distribution is independently consequential and becomes at least as important
as center error after 14:00. The two effects interact and their oracle recovery
fractions must not be added.

## Headline reconstruction

| Quantity | Equal-station / equal-station-date result |
|---|---:|
| Rows / station-dates / stations | 31,412 / 840 / 8 |
| Original shifted C1 RPS | 0.09592 |
| Corrected C0 RPS | 0.09109 |
| Corrected C1 RPS | 0.08820 |
| Kalshi normalized-midpoint RPS | 0.05654 |
| Original C1-minus-Kalshi gap | +0.03938 |
| Corrected C1-minus-Kalshi gap | **+0.03166** |
| Corrected gap 95% interval | **[+0.02787, +0.03560]** |
| Original gap removed by mapping repair | 19.6% |
| Market RPS reduction relative to corrected C1 | 35.9% |

C1 still improves on C0 by `0.00289` RPS, with a paired 95% interval of
`[0.00197, 0.00381]`. LAV's incremental direction therefore survives the
mapping repair, but C1 remains far behind the market distribution.

## The benchmark defect

The weather trainer defines its target at integer threshold `k` as

`S(k) = P(T >= k)`.

For Kalshi contracts with integer settlement, the coherent six-bracket mapping
is therefore:

- lower tail `T < c`: `1 - S(c)`;
- inclusive interior `f <= T <= c`: `S(f) - S(c + 1)`;
- upper tail `T > f`: `S(f + 1)`.

V2 instead used `1-S(c-1)`, `S(f-1)-S(c)`, and `S(f)`. Every saved C0/C1
vector was shifted down one degree. The earlier independent V2 audit faithfully
recomputed those formulas, so it could not detect that the formulas conflicted
with the trainer's target semantics.

The repair changed all 31,412 C1 vectors and nothing else: row eligibility,
locations, scales, outcomes, quote selection, quote normalization, weighting,
and bootstrap procedure are unchanged. All corrected vectors are nonnegative
and sum to one.

## Independent construction gate

The repaired benchmark passed these checks:

- all 840 raw station-date events independently reconstruct one lower tail,
  four consecutive two-integer interiors, and one upper tail;
- the weather label and captured Kalshi payout choose the same contract on all
  31,412 rows;
- all selected quote epochs are at or after the weather decision, the last of
  the six is at most 15 minutes after it, and exact-minute flags reproduce;
- all quote completions are on the event's local date and no later than 19:15
  local;
- the six raw BBO midpoints and their normalization exactly reproduce the
  frozen market vectors;
- 188,464 of 188,472 selected contract quotes have a later candle in the raw
  event; the remaining eight are the event's final raw candle and affect six
  decision rows. Excluding those six rows changes the gap only from `0.0316643`
  to `0.0316633`;
- no selected quote is after the final raw candle. The archive has no separate
  exchange close-state field, so the eight final-candle selections cannot be
  certified by a later-candle witness; the exclusion sensitivity resolves
  their materiality;
- the C1 fit contains exactly 25 weather/LAV fields and no price, bid, ask,
  payout, result, settlement, label, or future field. Training, calibration,
  embargo, and test dates are disjoint and chronological. Outcomes are used
  only for evaluation after the frozen predictions exist.

The exact-minute subset also retains a gap of `0.02946`
(`[0.02526, 0.03375]`), versus `0.03091` (`[0.02698, 0.03498]`) for positive
forward delays. Forward matching is not the cause of the result.

## Exact weather probability head

Both C0 and C1 are station-specific, walk-forward ridge residual models around
the same operator base:

`operator_base = max(consensus_remaining_max_f, max_temp_so_far_f)`

`location = max(max_temp_so_far_f, operator_base + clip(ridge_residual, -8, 8))`.

C0 uses 21 inputs. C1 refits the same construction with four LAV inputs added.
Each training date receives equal total weight. Ridge alpha and one logistic
scale are jointly selected on calibration dates by continuous integer-grid
CRPS; the selected pair is then frozen for the fold's test dates.

The 21 C0 residual inputs are:

`hrrr_minus_operator_base_f`, `gfs_minus_operator_base_f`,
`gefs_mean_minus_operator_base_f`, `gefs_std_max_f`, `current_minus_max_f`,
`mins_since_max_temp`, `near_max_count_1f`, `near_max_duration_mins`,
`temp_slope_30m`, `temp_slope_60m`, `current_minus_dewpoint_f`,
`hrrr_supp_wind_speed_ms`, `hrrr_supp_cloud_pct`,
`model_disagreement_std_f`, `solar_elevation_deg`, `local_hour_sin`,
`local_hour_cos`, `is_missing_hrrr`, `is_missing_hrrr_supp`,
`is_missing_gfs`, and `is_missing_gefs`.

C1 adds `lav_remaining_max_minus_operator_base_f`,
`lav_first_remaining_minus_current_temp_f`, `lav_forecast_age_minutes`, and
`is_missing_lav`.

All of those variables can affect location. **No row variable affects scale or
shape.** C1 uses one scale per station/fold, constant across decision time,
weather state, forecast disagreement, current observations, remaining heating
time, and date. The probability head is one translated logistic survival curve.
It was optimized on thresholds 40–110°F using `label >= threshold`; an explicit
integer settlement/rounding operator was not present in the production head and
contract probabilities were translated only in the market benchmark.

## Controlled decomposition

Each result below uses the same rows and labels. Oracle arms use the settlement
outcome and are noncausal upper bounds, not candidate models.

| Arm | RPS | Change from corrected C1 | Corrected gap recovered (95% interval) |
|---|---:|---:|---:|
| Corrected C1 center + fixed scale | 0.08820 | — | 0% |
| Oracle center + fixed scale | **0.03589** | -0.05232 | **165.2% [151.2%, 181.8%]** |
| Fixed center + oracle per-row scale | **0.05986** | -0.02834 | **89.5% [81.2%, 99.5%]** |
| Oracle center + oracle scale | 0.02120 | -0.06700 | 211.6% [193.3%, 233.6%] |
| Point mass at nearest center integer | 0.12017 | +0.03197 | -101.0% [-117.3%, -87.1%] |
| OOF empirical residual distribution | 0.08747 | -0.00073 | 2.3% [-2.7%, 7.1%] |
| OOF conditional logistic scale | 0.08685 | -0.00135 | 4.3% [2.7%, 5.8%] |
| Kalshi normalized midpoint | 0.05654 | -0.03166 | 100% |

The oracle-center arm more than erases the market gap, so center errors are
sufficient to explain it in an upper-bound sense. The oracle-scale arm almost
erases the gap while holding the center fixed, proving that the distribution
head also leaves substantial recoverable score on the table. These are
interacting counterfactuals: an outcome-chosen scale can partly compensate for
a wrong center, so `165% + 90%` is not an attribution.

Two non-oracle diagnostics sharply limit the interpretation. A training-only
empirical residual shape recovers no statistically stable fraction. A
training-only conditional scale using the same 25 frozen inputs recovers only
4.3%. Thus the system's static uncertainty is a real structural defect, but
simple historical residual reshaping or a conditional logistic width does not
reproduce the oracle-scale bound. Collapsing to a point mass is actively worse.

## Time-of-day diagnosis

| Local time | C1 RPS | Market RPS | Gap (95% interval) | Center oracle recovery | Scale oracle recovery | OOF conditional recovery |
|---|---:|---:|---:|---:|---:|---:|
| Before 08:00 | 0.11040 | 0.08312 | 0.02727 [0.02147, 0.03325] | 272% | 122% | 7.5% |
| 08:00–10:00 | 0.11097 | 0.08079 | 0.03018 [0.02428, 0.03604] | 248% | 108% | 5.8% |
| 10:00–12:00 | 0.10593 | 0.07285 | 0.03309 [0.02738, 0.03892] | 212% | 94% | 5.0% |
| 12:00–14:00 | 0.08686 | 0.05626 | 0.03059 [0.02553, 0.03576] | 167% | 88% | 2.9% |
| 14:00 or later | 0.05662 | 0.02141 | 0.03522 [0.03221, 0.03842] | 58.7% | 65.1% | 4.3% |

Before 08:00, the market remains better after the distribution diagnosis: the
OOF conditional-scale RPS is `0.10835`, leaving 92.5% of the observed gap. The
market is actually more diffuse than C1 early (entropy `1.217` versus `1.155`),
so the early failure is not a simple failure to concentrate quickly enough.
The much larger center-oracle bound points primarily to forecast location and
its interaction with shape in that regime.

After 14:00, mean absolute center error improves from `1.63°F` before 08:00 to
`0.95°F`, yet the RPS gap grows. Center repair still recovers 58.7%, scale repair
recovers 65.1%, and their joint oracle recovers 100.5%. This is a genuinely
mixed late-day failure. C1's mean winning-bracket probability is only 45.3%
versus Kalshi's 78.1%; C1 entropy is `1.115` versus Kalshi's `0.486`.

## Center-error diagnosis

| Absolute C1 center error | Rows | C1 RPS | Market RPS | Gap (95% interval) | Center recovery | Scale recovery |
|---|---:|---:|---:|---:|---:|---:|
| ≤0.5°F | 7,866 | 0.03782 | 0.03475 | 0.00307 [0.00012, 0.00591] | 27% | 779% |
| 0.5–1°F | 7,701 | 0.04713 | 0.03588 | 0.01126 [0.00863, 0.01378] | 97% | 236% |
| 1–2°F | 9,246 | 0.08002 | 0.05010 | 0.02992 [0.02638, 0.03347] | 147% | 50% |
| >2°F | 6,599 | 0.17275 | 0.08752 | 0.08523 [0.07806, 0.09241] | 163% | 47% |

When the center is within 0.5°F, the absolute market advantage is only 0.00307.
The gap expands monotonically to 0.08523 beyond 2°F. Fractions become unstable
when the denominator is tiny—the 779% scale number in the first row is an
upper-bound artifact, not a literal allocation—but the absolute pattern is
strong evidence that large center misses drive the overall deficit.

## Station, contract, and matching slices

| Station | C1 RPS | Market RPS | Gap (95% interval) | Center recovery | Scale recovery |
|---|---:|---:|---:|---:|---:|
| KATL | 0.09686 | 0.06471 | 0.03215 [0.02107, 0.04427] | 190% | 101% |
| KAUS | 0.09465 | 0.05819 | 0.03646 [0.02152, 0.05195] | 152% | 75% |
| KBOS | 0.11000 | 0.06959 | 0.04041 [0.02852, 0.05456] | 155% | 105% |
| KDEN | 0.08174 | 0.05861 | 0.02313 [0.01328, 0.03320] | 214% | 111% |
| KLAX | 0.08251 | 0.04078 | 0.04172 [0.03363, 0.04989] | 114% | 62% |
| KMSY | 0.07972 | 0.05574 | 0.02399 [0.01405, 0.03477] | 216% | 106% |
| KPHX | 0.06898 | 0.04488 | 0.02410 [0.01697, 0.03103] | 150% | 84% |
| KSEA | 0.09118 | 0.05983 | 0.03135 [0.02168, 0.04083] | 173% | 88% |

Every station retains a positive gap with an interval above zero. KLAX and KBOS
have the largest point gaps, but the phenomenon is not KLAX-specific.

Interior winners account for 26,580 rows and a `0.03482` gap
(`[0.03078, 0.03891]`). Tail winners account for 4,832 rows and a smaller
`0.01350` gap (`[0.00018, 0.02687]`). The fixed logistic interior-bracket
ceiling is therefore operationally relevant to most of the sample.

## Uncertainty audit

- C1 uses 28 station/fold scales: 13 are at the `0.75°F` lower search bound,
  nine are `1.00°F`, four are `1.25°F`, one is `1.50°F`, and one is `1.75°F`.
- Every station/fold has exactly one scale, and all 840 station-dates contain
  exactly one distinct scale. Any pooled scale change by time is composition,
  not row adaptation.
- Mean fixed scale is `0.958°F` before 08:00 and `0.967°F` after 14:00. It does
  not contract. Fixed-head entropy changes only from `1.155` to `1.115`, while
  market entropy contracts from `1.217` to `0.486`.
- Current temperature, already-observed maximum, remaining-heating indicators,
  forecast disagreement, and ensemble spread can shift the center through the
  ridge inputs. None can alter C1 scale or distribution family.
- Kalshi's probability on the winning bracket exceeds the maximum attainable
  probability of C1's fixed logistic head on 12,912 rows: 41.1% of all rows and
  48.6% of interior-winner rows.
- Raw fixed-scale correlations with absolute center error (`0.116`), GEFS
  spread (`0.193`), and model disagreement (`0.061`) arise only from station/
  fold composition; the code cannot respond to those fields row by row.
- The diagnostic OOF conditional scale does respond, shrinking from a mean
  `1.19°F` early to `0.89°F` late, but its RPS recovery is only 4.3% overall.

## Root-cause judgment

1. **A real scoring/alignment defect existed.** It overstated C1 RPS by 0.00772
   and the market gap by 19.6%. This requires the enumerated benchmark-defect
   verdict.
2. **The repaired gap is not a timestamp, label, normalization, or isolated
   station artifact.** It survives exact-minute matching, all eight stations,
   and independent reconstruction.
3. **Center errors are the dominant overall failure mechanism.** The gap is
   nearly absent when the center is within 0.5°F and becomes very large beyond
   2°F; the center oracle more than erases the overall gap.
4. **The distribution head is also materially misspecified.** It cannot adapt
   its width or shape to any live state and its interior probability ceiling is
   below Kalshi's winning probability on almost half of interior rows.
5. **The late-day failure is mixed, with distribution slightly larger in the
   isolated oracle comparison.** Better late centers do not close the gap, and
   the market concentrates far more sharply. A simple OOF conditional width,
   however, captures only a small fraction of this deficit.
6. **The early-day gap remains.** It is not explained by missing late-day
   uncertainty contraction; center/shape interactions remain before 08:00.

This audit establishes the failure mechanism; it does not establish tradable
alpha, executable fills, profitability, or market inefficiency.

