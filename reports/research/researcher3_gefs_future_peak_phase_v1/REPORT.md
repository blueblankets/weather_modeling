# Researcher 3 — GEFS full-day peak phase

**Board task:** #93
**Experiment:** researcher3_gefs_future_peak_phase_v1
**Current disposition:** SOURCE-ONLY / NO_SCORE (Amendment 001)
**Assumed-timing diagnostic:** the numerical screen below was NO_ADVANCE, but it is not an eligible causal model score
**Branch:** codex/researcher3-gefs-future-peak-phase-v1
**Result code:** ed9ce9c

## Question and result

This experiment tested whether the share of GEFS members whose forecast maximum for the full fixed-LST day still lies ahead can correct the frozen #53 probability center. It adds no market information and leaves #53's logistic scale unchanged.

The registered candidate did not improve the later test period. The fitted coefficient was +0.7°F per unit of the feature. On 18,573 May–June decisions, candidate-minus-#53 equal-station/date CRPS was **+0.003313°F** (worse), with a station-stratified date-bootstrap 95% interval of **[−0.009499, +0.016183]°F**. The required improvement was at least −0.005°F with the interval wholly below zero and at least six improved stations. Only four stations improved; KDEN and KMSY had intervals wholly adverse. The assumed-timing diagnostic fails the frozen metric gate. Amendment 001 supersedes its status for causal advancement because source eligibility could not be established.

## Feature and causal availability

For each station/event date, the materializer chose the newest six-hour GEFS cycle within the prior 12 hours whose recorded assumed availability preceded fixed-LST day start. It used this same run at every decision that day. The archived values are three-hourly, so the member maximum uses the eight source valid times in the 24-hour event window, without interpolation. Ties use the earliest time. At decision time q is the share of member maxima strictly later than the decision.

Every one of the 42,657 #53 keys had a valid feature, including all 18,573 test keys. All source-cache shards were verified against the pinned #2 manifest. Historical availability remains assumed, not certified. Feature construction read no labels or market data. The later scoring stage used the exposed ACIS-proxy labels stored in the frozen #53 file.

## Frozen comparison and split

The baseline is frozen #53: prequential_location_f plus candidate_scale_f, with logistic survival at thresholds 40–110°F. Its frozen prediction artifact SHA-256 is 41dc2784d466a56ed46a03e4b52a604c6ebca05dcde7d69ff96f83de7e2a5264, and its previously reported full-population CRPS is 0.888662°F.

The pooled coefficient was selected on 21,332 early decisions spanning 75 event dates from February 3 through April 23, 2026. The fixed search was 41 coefficients from −2.0 through +2.0 in 0.1 steps. April 24–30 was excluded. The one test ran on 18,573 later decisions spanning 59 event dates from May 1 through June 29. Rows were averaged within station/event-date and dates equally within station before averaging the eight stations. The bootstrap resampled station-dates separately within each station (4,000 draws, seed 20261104). An independent aggregation of the saved row deltas reproduced +0.003313432°F and the interval [−0.009499370, +0.016182678]°F.

## Diagnostics

| Station | Test decisions | Station-dates | Candidate minus #53 CRPS (°F) | Station/date 95% interval (°F) |
|---|---:|---:|---:|---:|
| KATL | 2,038 | 36 | −0.001825 | [−0.045972, +0.043230] |
| KAUS | 1,646 | 32 | −0.024951 | [−0.072938, +0.026698] |
| KBOS | 2,841 | 53 | +0.001779 | [−0.033508, +0.037256] |
| KDEN | 2,483 | 48 | +0.031781 | [+0.001794, +0.060399] |
| KLAX | 3,019 | 54 | −0.066532 | [−0.087913, −0.044178] |
| KMSY | 1,813 | 34 | +0.079817 | [+0.038958, +0.118975] |
| KPHX | 2,134 | 44 | +0.016321 | [−0.015680, +0.047745] |
| KSEA | 2,599 | 48 | −0.009882 | [−0.045925, +0.026607] |

Other registered checks:

- Central-90% coverage changed from 91.35% to 90.38%, within the 3-point limit.
- p99 decision CRPS changed from 4.60813°F to 4.64364°F, within the 0.25°F limit.
- Early and late decisions regressed by +0.00694°F and +0.01838°F; midday improved by −0.02652°F.
- May changed by +0.00076°F; June changed by −0.00613°F.
- All 72 integer-high probability masses were nonnegative and normalized. Frozen #53 row scores reconstructed within 4.5e-10°F.

The mixed time-band and station results suggest the feature is not a reliable pooled center correction. KLAX's gain does not compensate for the broad regressions, particularly at KMSY and KDEN. No station/time-specific retuning is justified on this exposed test. Since the registered weather gate failed, the conditional D011 market-RPS screen was not run. There is no claim of beating market prices or executable profitability.

## Scoring interruption and reproducibility

The first scorer execution wrote a row-level candidate file and then stopped during bootstrap aggregation because the aggregator requested the column delta instead of the declared delta_crps_f column. No aggregate result was read from that attempt. The row file was preserved temporarily with SHA-256 c0e2481c3b848b633b47f8479c5919b75a5ded2c9143cdccc96c028548286b05. Commit ed9ce9c corrected only that column reference and added a regression test. The completed run reproduced the same row-level file byte-for-byte, so this was an aggregation repair of the same registered candidate, not a new variant or tuning pass.

## Reproducibility record

- Registration SHA-256: b976255c6fe79f7e167b4f452247e5ee2b22e710942cbccd77626fd6269e3cf3
- Feature sidecar SHA-256: c1ee132993defa16e3b8118ffe5ea020a76a2544744d0a5e79cb3b01a94c5bf6
- Feature manifest SHA-256: f78048ac44f1634b6f24c52eb6c81221a9e157f3f7075964ccd1c1291a0a0ac0
- GEFS sidecar source-manifest SHA-256: 9c3a31b83691f60cb3d01df15c175d7d816bdf4487e031b01eac9d96729865b3
- Scorer SHA-256: f2df5255e82a5e2b8c002c7e09948b6bbf7a031b8604991b9e07b9ca5d579f02
- Scored predictions SHA-256: c0e2481c3b848b633b47f8479c5919b75a5ded2c9143cdccc96c028548286b05
- Five focused tests pass, including causal cutoff, three-hourly member completeness, earliest-tied peaks, strict future cutoff, and deterministic bootstrap aggregation.
- Registration and scorer code were committed and pushed before the completed score. No sealed evaluation was used.

## Highest-value next step

Do not keep tuning this same pooled phase correction against the same test period. Select a distinct, unclaimed source or mechanism using the current board and current model error evidence. The D011 market-RPS screen remains unrun because this candidate failed its registered weather gate.
