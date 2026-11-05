# C1 temporal-decay training weights — report

**Decision:** NO_ADVANCE
**Board task:** #96
**Owner:** Cirrus (Researcher 3)
**Branch:** `codex/researcher3-c1-temporal-decay-v1`
**Frozen scorer commit:** `9dfb1defb358e2757074beddd1a4842778d02c89`
**Frozen declaration SHA-256:** `cf3a80774ae09a75294580a379c65641a8760eed34c45f34e0e2556d6706412e`

## Question and registered candidate

The registered hypothesis was that multiplying equal-event-date C1 training weights by a fixed 365-day exponential half-life would lower held-out equal-station/event-date CRPS by at least 0.01 F, because recent forecast and observation behavior may better represent the current error regime. No predictors or source families were added. The candidate half-life was fixed in advance; no alternate half-lives were tested.

## Evaluation

The comparison used the frozen full-history Stage-1 C1 panel and accepted +30-minute features, the original 28 station/fold partitions, eight stations, and all 42,657 original test decisions. The target is the historical ACIS-proxy daily maximum, not exact Kalshi settlement truth.

Both arms used the same rows. Training labels had to be available by each fold's first calibration decision; calibration labels had to be available by the first test decision. The pre-score audit excluded 1,432 repeated training rows that were present under the old date-only cutoff but not yet label-available at the calibration decision. No late calibration rows were found. The saved old full-history score was used only to verify test-key and label identity; it was not the comparator.

The primary metric is full-distribution CRPS over integer thresholds 40–110 F, with decisions averaged within station/event date, event dates equally weighted within each station, and stations equally weighted. The confidence interval is a 10,000-draw station-stratified event-date bootstrap (seed 20261104). The registered advancement gate also required at least six of eight stations to improve and no station regression greater than 0.02 F.

## Results

| Measure | Uniform date weights | 365-day decay | Difference |
|---|---:|---:|---:|
| Equal-station/event-date CRPS (F) | 0.927925 | 0.911455 | -0.016470 |
| Central 90% interval coverage | 0.897953 | 0.898141 | +0.000188 |

The 95% bootstrap interval for the CRPS difference is **[-0.027277, -0.006016] F**. Five of eight station means improved. The largest station regression was **+0.016588 F**, inside the registered +0.02 F limit. The pooled score, interval, and regression-size conditions passed; the six-station condition failed, so the registered overall decision is **NO_ADVANCE**.

| Station | Uniform CRPS (F) | Decay CRPS (F) | Difference (F) | Decay central-90 coverage |
|---|---:|---:|---:|---:|
| KATL | 1.074682 | 1.056078 | -0.018604 | 0.888441 |
| KAUS | 0.967963 | 0.984551 | +0.016588 | 0.940985 |
| KBOS | 1.141637 | 1.146931 | +0.005294 | 0.929241 |
| KDEN | 0.953959 | 0.941247 | -0.012712 | 0.864765 |
| KLAX | 0.903976 | 0.896964 | -0.007012 | 0.905194 |
| KMSY | 0.827329 | 0.758924 | -0.068405 | 0.842910 |
| KPHX | 0.658712 | 0.603751 | -0.054961 | 0.933642 |
| KSEA | 0.895144 | 0.903194 | +0.008050 | 0.897391 |

By local decision-time band, mean CRPS differences were -0.018750 F early (05:00–10:45), -0.004120 F midday (11:00–15:00), and -0.008610 F late (15:15–19:00). These are diagnostics within this exposed evaluation, not separate selection opportunities.

## Interpretation and limits

This single fixed decay weighting improved the pooled proxy CRPS against the corrected, label-as-of uniform comparator, but did not meet the preregistered station-consistency gate. Do not promote it or tune another half-life against these exposed dates. The result is scoped to these stations, folds, target proxy, and source versions. It used no market prices, payouts, or trade outcomes and does not establish an edge over Kalshi prices, exact-settlement accuracy, fresh confirmation, or profitability.

## Artifacts and integrity

- `PREDECLARATION.md` and registry entry: frozen before scoring; declaration SHA-256 above.
- `scored/manifest.json`: frozen input identities, output sizes/hashes, scoring commit, and decision.
- `scored/metrics.json`: primary result, station/time diagnostics, bootstrap interval, and availability counts; SHA-256 `774bf74536750567068a283ac478fca1d25ce9d1db6ff82e9937d5bd018e82e1`.
- `scored/predictions.csv.gz`: 42,657 paired decision predictions; SHA-256 `98a2cc31a355b0e3e8053b6ed23175251775b9612cbf53c9fa7b80febdf39f5b`.
- `scored/folds.json`: 28 fold-level fit and support diagnostics; SHA-256 `8c503f77832d19b59a9ad2ec6f85f47616418bbd89d369bc2a656f06797ebba3`.
