# NBM v4.3 NBP Daily-MaxT Distribution Screen

- **Verdict:** REJECTED for the registered development scope
- **Researcher:** Tavren Lune
- **Board task:** #7
- **Experiment:** `nbm_qmd_maxt_distribution_v1`
- **Branch:** `codex/research-cycle-20261028` (pushed; not merged)
- **Exposure:** visible development data; not fresh confirmation

## Decision

The direct NBM quantile distribution was materially worse than the frozen C1
weather distribution and the Kalshi normalized midpoint on this exposed,
exact-05:00, eight-station screen. It fails the registered overall CRPS,
station-safety, temporal-safety, and market-RPS gates. Do not adopt or promote
this candidate. This result does not establish that other NBM versions,
decision schedules, products, or settlement targets are ineffective.

## Frozen scope and method

The evaluation contains 245 frozen station-date keys across KATL, KAUS, KBOS,
KDEN, KLAX, KMSY, KPHX, and KSEA, from 2026-01-31 through 2026-03-31, at
05:00 civil local time. Exact 05:00 is a bounded experimental slice, not the
canonical project trading time. Dates are already exposed development data.

The candidate uses the NOAA NBM v4.3 NBP 07Z full-text bulletin, first `FHR=17`
column, and `TXNP1/2/5/7/9` (10th, 25th, 50th, 75th, and 90th percentiles).
The five published quantiles define a piecewise-linear inverse CDF, extended to
probabilities zero and one with the nearest adjacent quantile segment. No
fitting, calibration, tuning, or market-price feature is used. The frozen
baseline is the accepted C1 logistic distribution with its existing location
and scale.

The NBP field is an 18-hour MaxT window (12Z on the event date through 06Z the
following UTC date), while the scored outcome is the full station-local
settlement-day maximum. The candidate is evaluated as a predictor; these are
not asserted to be identical target windows. Source availability is gated by
`Last-Modified + 15 minutes <= decision time`. This is a conservative archive
metadata proxy, not independent proof that an operational system received the
file at that time.

Primary scoring is continuous ranked probability score (CRPS), averaged across
stations within each event date and then equally across event dates. The paired
uncertainty interval resamples event dates within calendar month, with 10,000
replicates and seed 20261028. The registered secondary comparison is normalized
bracket ranked probability score (RPS) against C1 and the Kalshi market midpoint,
run only after the weather-only forecast and score were committed.

## Source coverage and integrity

The collector and full recheck accepted 59 of 60 daily source objects. The
independent integrity audit rehashed compressed and decompressed bytes and
reparsed every accepted object. The 59 accepted objects contain 2,053,593,766
raw bytes and 297,472,750 compressed bytes. Coverage is 244/245 keys (99.5918%),
above the 80% overall and 70%-per-station gates.

| Station | Scored / frozen | Coverage |
|---|---:|---:|
| KATL | 36 / 36 | 100.00% |
| KAUS | 15 / 15 | 100.00% |
| KBOS | 26 / 26 | 100.00% |
| KDEN | 43 / 43 | 100.00% |
| KLAX | 57 / 58 | 98.28% |
| KMSY | 22 / 22 | 100.00% |
| KPHX | 12 / 12 | 100.00% |
| KSEA | 33 / 33 | 100.00% |

The sole excluded key is KLAX on 2026-02-21. Its preflight metadata reported
HTTP 200 and `Last-Modified=2026-02-21T14:11:30Z`; adding the frozen 15-minute
margin gives 14:26:30Z, 86.5 minutes after its 13:00Z decision. The collector
did not GET or score that key. The exclusion was recorded before outcome
scoring. No other key was excluded.

The source collection report documents the official NOAA NBM download, text
archive, and v4.3 text-card references:

- [NOAA NBM Data Download](https://vlab.noaa.gov/web/mdl/nbm-download)
- [NOAA NBM Text Product Archives](https://vlab.noaa.gov/web/mdl/nbm-text-archives)
- [NOAA NBM v4.3 Text Card](https://vlab.noaa.gov/web/mdl/nbm-textcard-v4.3)
- [NOAA NBM Versions](https://vlab.noaa.gov/web/mdl/nbm-versions)

## Weather-only result

On the primary equal-event-date weighting, C1 CRPS is 1.174110°F and candidate
CRPS is 1.775854°F. The paired candidate-minus-C1 difference is **+0.601743°F**
(95% date-cluster bootstrap interval **[+0.374595, +0.862299]°F**). Positive
values mean the NBM candidate is worse. The interval is entirely above zero.

| Station | Candidate minus C1 CRPS (°F) |
|---|---:|
| KATL | +0.545496 |
| KAUS | +0.127090 |
| KBOS | +1.295519 |
| KDEN | +0.570617 |
| KLAX | +1.409376 |
| KMSY | +0.401372 |
| KPHX | +0.131516 |
| KSEA | +0.127369 |

All eight stations are worse. The four chronological fold differences are also
all positive: fold 1 +0.195967°F, fold 2 +0.073380°F, fold 3 +0.723729°F, and
fold 4 +1.297092°F. Coverage passes, but the primary effect, station safety,
temporal safety, and overall weather screen all fail.

## Secondary market result

Across 244 rows and 59 event dates, equal-event-date bracket RPS is 0.143292 for
the candidate, 0.110907 for C1, and 0.079821 for the normalized Kalshi midpoint.
The candidate-minus-market difference is **+0.063471** (95% date-bootstrap
interval **[+0.047570, +0.080722]**). The predeclared maximum allowed degradation
is +0.002, so the market-safety gate fails decisively. The final verdict is
`REJECTED_MARKET_RPS_SAFETY_GATE`; the weather gate also failed. Market prices
were used only in this post-score comparison, never as forecast features. No
trade decisions were produced.

## Reproducibility and artifacts

Frozen configuration SHA-256:
`7a23fb6228ce19f902f4b42af899be75046cb8dde75fefada3e7ded66c45bf90`.
Evaluation keyset SHA-256:
`553acfbcb6ba56d0001aaf0edf4151a04c8c8e8f1a9a09018c37ad69f5c30d55`.

| Artifact | SHA-256 |
|---|---|
| `source_manifest.json` | `f52091416a57b9c53a04ef7996e5aaa08a5becb7d2480427f824a800c0563232` |
| `nbp_quantiles.csv` | `79cdf6707716d78a0101e758374e577d1f5ac19c522e22d35cbfdb165f3ef81a` |
| `collection_integrity.json` | `5a3dabfa321c1285aac7cbcf5b6cff3ad05ad09561f0b8368e84ecd789e46ed3` |
| `collection_exclusions.json` | `271b3af7a7358eb09077a1ee44895b82ff5f8a3615d70cf6b2e2e40eea5e1486` |
| `candidate_forecasts.csv` | `a5b7d3ad7297a71f0b3dcdaf5a0c32a3d18019d8c6c38a8b6dd488f0dc3a525c` |
| `forecast_lock.json` | `3b72ba8171b2246e258817e9bf54ed4c46593a8794ef0e3f067ee90a9dbca0a4` |
| `weather_scores.csv` | `a3a5c93cc00f88d434c036d56e56b34c06442dc07315d85aa7b2dc2086a39af8` |
| `weather_metrics.json` | `a1b9be48898c42ba2487373e4977d9ac9d01f99238f7b6d6e91c10c0b63168dd` |
| `market_rps_scores.csv` | `7c9a203529728e435661a1ac9688cfe9b3e888280b80e589909586918375c45f` |
| `market_rps_metrics.json` | `7476bf9914cab8ac02e5891de816967ad00fd65bd91fcf7e480152b0f92f5ac9` |

The forecast lock records zero outcome or market columns read, no sealed data,
and no market features. The weather score records zero market columns read. The
market score was computed only after the weather score commit. The registration,
collection audit, pre-score forecast lock, weather score, and market score were
checkpointed in commits `d07e4c0`, `bb6a2ff`, `16e7070`, `c8cc925`, and
`b7e79a7`, respectively; all are pushed to the isolated research branch.

## Scope and disposition

This is an exposed retrospective screen at one decision time, for one NBM
product version, one set of eight stations, a 60-date window, and the declared
target/source mapping. It is not fresh confirmation, a production candidate, a
general verdict on NBM, or evidence of an executable trading edge. The branch
has not been merged into `main`.
