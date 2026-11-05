# Existing-data GEFS spread-conditioned scale experiment

**Experiment:** `researcher2_gefs_spread_conditional_scale_v1`

**Board task:** #92

**Owner:** Researcher 2

**State:** frozen before candidate scoring

**Branch/base:** `codex/researcher2-gefs-spread-conditional-scale-v1` / `392209f8e69b4a2e01093180af1d79dc76b13c3c`

## Question

Does the archived GEFS member peak-time interquartile range add information
about row-specific uncertainty in the remaining daily maximum after #53's
prequential center and conditional width are fixed? The candidate changes only
scale. This is distinct from the earlier GEFS center-feature test and from
global scale multipliers.

## Frozen inputs

- #53 OOF predictions: commit `ac17457c97db5069acb16c74c2d8aba00fff6a4a`,
  `reports/research/researcher7_prequential_width_v1/scored/predictions.csv.gz`,
  SHA-256 `41dc2784d466a56ed46a03e4b52a604c6ebca05dcde7d69ff96f83de7e2a5264`.
- GEFS member-shape sidecar: commit `74b9ae4a13a85f371dfc1fcd77f7f9ab3971cf79`,
  `reports/research/gefs_member_shape_timing_v1/gefs_member_shape_timing.csv.gz`,
  SHA-256 `e2ad37a3f89c8b9700b6ff754fe1dfc4506985829c7b6d1e7179474043bbfa1e`.
  The only candidate feature is `gefs_member_peak_time_iqr_hours`. Because the
  source commit is not currently reachable from an origin branch, the exact
  6,548,812-byte committed blob is preserved at
  `reports/research/researcher2_gefs_spread_conditional_scale_v1/inputs/gefs_member_shape_timing.csv.gz`;
  its SHA-256 is unchanged.
- Corrected market benchmark: commit
  `79768185f2a97ed9381e2f9e6b3c033eff791c9a`,
  `reports/research/weather_vs_kalshi_root_cause_audit_v1/decomposition_rows.csv.gz`,
  SHA-256 `0f6cf97fc4f069cf2d598253f0abe1a6fab0c1ae8e67950d9a828e8de1331f77`.
- Fixed-LST rule file: `configs/intraday_settlement_window_rules_v1.json`,
  SHA-256 `0d009c36e645d915f0e9e9d96787b138c36f7ec7f1108d39e5cdc66120e056bb`.

The GEFS sidecar's historical issue/availability timing is assumed from
archived cycle timing and is not certified by receipt logs. Labels are exposed
ACIS-proxy development outcomes. This experiment cannot establish exact
settlement performance or executable trading value.

## One candidate and one fit rule

For each target UTC date, fit one pooled coefficient at 00:00 UTC using only
matched earlier rows whose fixed-LST settlement window ended at least seven
full days earlier. Require at least 200 distinct feature-bearing station-dates
across at least six stations; otherwise use the exact #53 scale for that UTC
date.

On eligible training rows, standardize the IQR using the training-only mean and
population standard deviation and clip the resulting z-score to [-3, 3]. Choose
beta from the fixed grid -0.50 through +0.50 in 0.05 increments by minimizing
equal-station/equal-station-date D011 RPS. The fit uses forecast bracket
probabilities and the realized winning bracket only. It does not use market
midpoints, quotes, or prices. A tie chooses the coefficient closest to zero,
then the lower value.

Apply only `candidate_scale_f * exp(beta * z)`; keep
`prequential_location_f` and the logistic survival shape unchanged. Missing
IQR uses the exact #53 distribution. For benchmark rows without #53 predictions,
both candidate and comparator use the corrected C1 distribution.

## Evaluation and decision rule

The primary metric is candidate-minus-frozen-#53-with-C1-fallback D011 RPS on
all 31,412 corrected benchmark rows. Average decisions within station-date,
then dates equally within station, then stations equally. Use a paired
station-date-within-station bootstrap with 4,000 draws and seed 20261105.

Secondary metrics are weather threshold CRPS on all 42,657 #53 keys, RPS against
the evaluation-only midpoint distribution, and station, clock-band, tail,
missingness, and prequential beta-support diagnostics.

Proceed only to fresh untouched confirmation if market RPS improves by at least
0.001 with a paired 95% interval wholly below zero, at least six of eight
station means improve, no station worsens by more than 0.010, and weather CRPS
does not worsen by more than 0.005°F. Otherwise reject or mark inconclusive as
defined in the registry. Any result remains exposed development evidence.

The scorer must verify all input identities and keys, run a key-only preflight,
and require this registration, scorer, and focused tests to match committed
HEAD before the single score attempt. No new data will be collected.
