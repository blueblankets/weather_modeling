# GOES-18 LST skin-air gradient: coverage STOP report

**Experiment:** `goes_lst_skin_air_gradient_v1`
**Owner:** Cumulus
**Branch / latest code commit:** `codex/goes-lst-skin-air-v1` / `95697f5`
**Status:** `STOP_BEFORE_FIT`; no candidate or score produced.

## Frozen source and outputs

- The experiment selected 2,440 public GOES-18 ABI-L2-LSTC M6 objects, 2,824,786,084 bytes in total. Object scans and their currently observed S3 `LastModified` times passed the declared as-of selector. Every downloaded object was size/ETag checked and SHA-256 recorded in the ignored local download ledger.
- Feature extraction generated 42,657 rows with exact parity to the frozen C1+B reference keys. Feature SHA-256: `5d8c35703a8b080f3ae55cf2c0fb48d16c6219c4a72239a78dc2a8c336452acc`.
- Key-only market alignment on the fixed held-out dates passed: 12,276 of 12,540 keys (97.8947%). The 264 unmatched rows were KLAX. The preflight verified the frozen market artifact identity and projected only `station`, `event_local_date`, and `decision_time_utc`; market prices, probabilities, and settlement outcomes were not accessed.

## Coverage gate

| Split | Frozen rows / dates | Valid feature rows | Coverage | Stations with ≥20 valid station-dates | Result |
|---|---:|---:|---:|---:|---|
| Train, before 2026-05-01 | 24,084 / 82 | 2,488 | 10.3305% | 2 (KLAX 57, KPHX 38) | Fail |
| Held-out, 2026-05-01–2026-06-29 | 18,573 / 59 | 2,544 | 13.6973% | 2 (KLAX 46, KPHX 43) | Fail |

The fixed requirements were at least 25% valid features in each split and at least 20 valid station-dates in at least six of eight stations in each split. Both split gates failed, so the candidate was not fit.

## Geographic and retrieval diagnostics

The projected airport coordinates for KATL, KAUS, KBOS, and KMSY were outside the 2,500 × 1,500 grid in the inspected LST-C objects. Their nearest grid-cell-center distances were about 1,345 km, 777 km, 1,294 km, and 1,223 km, respectively; the prior implementation had incorrectly clamped them to the image edge, which was fixed before the final feature extraction. KBOS also exceeded the declared 70° viewing-zenith cutoff.

KDEN and KSEA were inside the image grid, but their selected scans yielded no feature-valid pixel after the fixed raw-range and DQF=0 checks. KLAX and KPHX alone met the minimum station-date count. Missingness remained explicit; no feature-completeness filtering changed the fixed key population.

## Interpretation and follow-up boundary

This is a source/coverage stop, not a model-performance result. No training coefficient was fitted, held-out weather-proxy labels were not opened for evaluation, and there is no evidence here that the feature helps or hurts weather probabilities or Kalshi scores. The initial single-pixel smoke test was insufficient to establish all-station feasibility; the full grid check exposed the limit.

Any follow-up using GOES-East or multiple satellites needs a new experiment ID, a new preregistered source/coverage check, and fresh evaluation dates before any tuning. This exposed spring sample cannot serve as confirmation. The historical ASOS archive still uses an assumed +15-minute availability delay with certification false, and current S3 `LastModified` is not a historical version ledger, so even a coverage-passing retrospective result would not be receipt-time-certified or immediately tradeable.
