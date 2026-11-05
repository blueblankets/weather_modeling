# Researcher 3 — GEFS future-peak phase

**Experiment:** researcher3_gefs_future_peak_phase_v1
**Status:** predeclared; candidate test score not run.
**Board task:** #93
**Branch/base:** codex/researcher3-gefs-future-peak-phase-v1 / ac17457c97db5069acb16c74c2d8aba00fff6a4a

## Hypothesis

At each intraday decision, the share of GEFS members whose forecast maximum for the full fixed-LST settlement day still lies ahead may reveal whether the frozen #53 location should move upward or downward. A single pooled location adjustment will reduce CRPS on the later May–June interval by at least 0.005°F.

The signal uses the full-day maximum phase from a pre-day GEFS cycle. Task #2 tested remaining-window shape summaries; task #92 tests peak-time IQR as a width input. This experiment changes the center using a same-source but different, causally pre-day phase representation. It does not claim independent information sources.

## Frozen feature and candidate

For each station/event date, select the newest 6-hourly GEFS cycle within the previous 12 hours whose recorded assumed availability is at or before fixed-LST day start. Use that same run through the entire event day. GEFS values are archived every three hours, so use the eight valid times in the 24-hour event window without interpolation. For each member with all eight values, use the earliest time of its tied daily maximum. A station-date requires max(15, ceil(75% of observed members)) complete members.

At each #53 decision, q is the fraction of member maxima strictly after that timestamp. Candidate location is:

    location_candidate = prequential_location_f + beta * (q - 0.5)

The logistic scale remains the frozen #53 scale. Fit one pooled beta on the fixed 41-value grid from −2.0°F to +2.0°F in 0.1°F steps using training dates only, with equal station/event-date CRPS. Ties choose the smallest absolute beta, then the lower beta. Missing feature values preserve the exact #53 forecast.

Historical issue availability is recorded as an assumption and remains unverified. Any cycle issued after fixed-LST day start is excluded.

## Evaluation

- Baseline: frozen #53 location plus online width, prediction artifact SHA-256 41dc2784d466a56ed46a03e4b52a604c6ebca05dcde7d69ff96f83de7e2a5264.
- Training: February 3 through April 23, 2026.
- Embargo: April 24 through April 30, 2026.
- One test: May 1 through June 29, 2026.
- Primary: paired candidate-minus-#53 CRPS over integer thresholds 40–110°F, grouped by station/event-date and equally averaged over eight stations. Date bootstrap is stratified by station, 4,000 draws, seed 20261104.
- Advance requires at least −0.005°F improvement, a primary interval wholly below zero, at least six improved stations, and all station, p99-tail, central-90% coverage, key-parity, probability-normalization and baseline-reconstruction checks.
- Report early/midday/late and monthly splits as diagnostics; no post-score gates or tuning.
- This test translates distributions to integer-high contract masses but uses no market prices, exchange settlement labels or trade execution evidence.

The result will be exposed development evidence only. A positive result would require independent audit and genuinely fresh confirmation before any promotion claim.
## Pre-score coverage check

The outcome-free materializer verified the pinned full-history panel manifest and all required GEFS cache shard hashes. It produced 42,657 feature rows with no missing features across the exact #53 key population; its manifest records that labels, outcomes and market data were not accessed. The sidecar SHA-256 is c1ee132993defa16e3b8118ffe5ea020a76a2544744d0a5e79cb3b01a94c5bf6.

| Station | Feature rows / #53 keys | Coverage |
|---|---:|---:|
| KATL | 4,966 / 4,966 | 100% |
| KAUS | 3,067 / 3,067 | 100% |
| KBOS | 6,077 / 6,077 | 100% |
| KDEN | 6,485 / 6,485 | 100% |
| KLAX | 6,835 / 6,835 | 100% |
| KMSY | 4,577 / 4,577 | 100% |
| KPHX | 4,325 / 4,325 | 100% |
| KSEA | 6,325 / 6,325 | 100% |
