# Exact-time midpoint temperature calibration

- **Status:** NO ADVANCE
- **Task:** R1 #82
- **Scoring commit:** `c649fb28be160b61b77a87e09f98a25df141b719`
- **Branch:** `codex/r1-r7-composite-market-rps-v1`
- **Date:** 2026-11-04

## Result

The frozen scalar temperature calibration made the raw midpoint slightly
better on the ACIS proxy target, but it did not meet the preregistered market
gate. Equal-station-date RPS fell from `0.0563235392` to `0.0559891777`, a
candidate-minus-market change of `-0.0003343614`. The paired, station-stratified
event-date 95% interval was `[-0.0007102292, +0.0000549549]`: it crosses zero
and the point estimate misses the required `-0.001` practical improvement.
The result is **NO ADVANCE**. Do not retune this calibration on these exposed
rows.

The candidate was better than raw midpoint at seven of eight stations, and the
open-tail slice improved. Both are useful diagnostics, but they do not reverse
the failed primary gate. The candidate also scored substantially better than
C1 on this proxy target; C1 is context here and was not used to fit or blend the
market model.

## Frozen data and method

The only input was the existing compressed market panel from commit
`79768185f2a97ed9381e2f9e6b3c033eff791c9a`,
`reports/research/weather_vs_kalshi_root_cause_audit_v1/decomposition_rows.csv.gz`
(16,518,194 bytes; SHA-256
`0f6cf97fc4f069cf2d598253f0abe1a6fab0c1ae8e67950d9a828e8de1331f77`). The
scorer selected 10,652 `exact_minute` rows only when all six quote epochs and
market completion equaled the decision epoch. They cover 755 station-dates,
all eight stations, and 149 event dates from 2026-01-31 to 2026-06-29. The
key-set SHA-256 is
`27bb3a5475f92737c7546ecabfce49d250b1fab891817cdd2c76c09c537467a0`.

The model applied `p_i = q_i^gamma / sum(q_j^gamma)` to the six-category
normalized midpoint PMF. Gamma was selected on a fixed `0.50` to `2.00` grid
in `0.05` steps, using only rows at least seven calendar days earlier than
each test block. The fit minimized six-category RPS with equal station-date
weighting. The first 74 dates (8,236 rows) were warmup; the remaining 75 dates
(2,416 decisions, 408 station-dates) formed five contiguous held-forward
blocks. The proxy `winner_index` was treated as an ACIS daily-high category,
not as an exact Kalshi settlement label.

| Block | Test dates | Test rows | Training rows | Training station-dates | Inclusive cutoff | Gamma | Candidate − midpoint RPS |
|---:|---|---:|---:|---:|---|---:|---:|
| 1 | Apr 16–30 | 472 | 7,953 | 319 | Apr 9 | 1.10 | +0.0000377 |
| 2 | May 1–15 | 697 | 8,515 | 389 | Apr 24 | 1.15 | -0.0011543 |
| 3 | May 16–30 | 533 | 9,072 | 490 | May 9 | 1.15 | +0.0002896 |
| 4 | May 31–Jun 14 | 520 | 9,751 | 598 | May 24 | 1.15 | -0.0003530 |
| 5 | Jun 15–29 | 194 | 10,256 | 695 | Jun 8 | 1.15 | +0.0001584 |

All blocks met the frozen training support requirements. Gamma was nonidentity
in all five blocks, but that stability did not yield a large or statistically
clear pooled improvement.

## Diagnostics and gates

| Measure | Candidate | Baseline / context | Candidate − baseline |
|---|---:|---:|---:|
| All outer-test rows, equal station-date RPS | 0.0559892 | 0.0563235 | -0.0003344 |
| Paired station-stratified date bootstrap 95% CI | — | — | [-0.0007102, +0.0000550] |
| C1 context, equal station-date RPS | 0.0559892 | 0.0795487 | -0.0235596 vs C1 |
| Open-tail rows (401), equal station-date RPS | 0.0617672 | 0.0643096 | -0.0025423 |

Station point differences (candidate minus midpoint) were KATL `+0.0003872`,
KAUS `-0.0006260`, KBOS `-0.0002528`, KDEN `-0.0008683`, KLAX `-0.0007887`,
KMSY `-0.0003964`, KPHX `-0.0001050`, and KSEA `-0.0000249`. Seven stations
improved. No station interval was wholly adverse; the KATL point difference
was the largest regression and remained inside the `+0.005` safeguard.

Time-band candidate-minus-market RPS changes were `-0.0005034` before 08,
`+0.0000407` from 08–10, `+0.0002438` from 10–12, `-0.0001289` from 12–14,
and `-0.0002721` from 14 onward.

| Preregistered gate | Result |
|---|---|
| All 2,416 exact-minute held-forward rows scored | Pass |
| Mean improvement at least 0.001 RPS | **Fail** |
| 95% interval upper endpoint below zero | **Fail** |
| At least 6/8 station point improvements | Pass (7/8) |
| Station regression and interval safeguards | Pass |
| Open-tail regression no worse than +0.001 | Pass (improved by 0.002542) |
| Nonidentity gamma in at least 4/5 blocks | Pass (5/5) |

## Execution record

The frozen protocol and key-only preflight were committed and pushed before
outcome scoring. Two scorer invocations then aborted due to implementation
errors. The first stopped during warmup/test-block membership after fitting
the first block on past-only rows. The second computed row-level scores and
equal-station-date means in process, then failed at the bootstrap-settings
lookup before producing an interval or writing any result artifact. Neither
attempt emitted or persisted performance values. Because the second attempt
had already computed held-forward means, it consumed the one-score allowance
at the computational level. A reviewer advised stopping before another run;
that advice was missed and a third invocation later produced the saved output.
The result therefore has an execution-protocol deviation and must be treated
only as a development diagnostic, not as clean single-run confirmation. No
failed-run values were observed or used to change the model, source rows,
split, fitting rule, or gates. Both implementation errors and corrections are
recorded in `PREDECLARATION.json` and `PREDECLARATION.md`.

No forecast, weather, market, or outcome data was collected, refreshed,
recovered, or backfilled. The scored rows and labels came only from the frozen
repository artifact above.

## Interpretation limits

This tests a market-only calibration transform, not an improvement to the
weather-feature model. The proxy labels and market panel are exposed
retrospective evidence. Historical quote-time rule lineage and exact
settlement-source parity are uncertified, so the result does not establish
Kalshi settlement accuracy or a tradable edge. Midpoint RPS does not include
bid/ask execution, fees, spread, liquidity, latency, fills, or risk limits.

The fixed global temperature calibration is rejected for advancement. Do not
retune gamma or add station/time-specific variants on this exposed panel. Any
future market-edge claim requires a genuinely untouched confirmation set and
settlement-aligned labels; this assignment collected no new data.

## Artifacts

- Frozen protocol: `PREDECLARATION.json` (SHA-256 `52f7f156725004397ac1c0eb7f887c264cc632d9f9b89548eccc07548699f39c`)
- Key-only preflight: `PREFLIGHT.json` (SHA-256 `27b9defccb56901823c194e76c3436744d781da7402c233ffcf414f5b92145b4`)
- Scorer: `scripts/research/score_r1_exact_time_midpoint_temperature_v1.py` (SHA-256 `803a5c63bc11f139a9fb6be318320524c16127e56f28a82ea10df74c1912edd0`)
- Metrics: `scored/metrics.json` (SHA-256 `e765d60406656142d1fb3a681208d9cb8de60d438dcfd5fccb4743836f32d9e8`)
- Per-row results: `scored/scored_rows.csv.gz` (SHA-256 `df6e797558b0d3c599cf5bf67ecdc467261e067ac1ee4aabeeecf941fb00ef35`)
- Artifact manifest: `scored/manifest.json` (SHA-256 `4981480314bb5b7d7a8e8075788f1a803a51b1399ec3a2f6ed6b2b1b877f51ce`)
