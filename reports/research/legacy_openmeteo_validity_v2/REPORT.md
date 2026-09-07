# Legacy Open-Meteo validity audit v2

Date: 2026-09-06  
Decision: **HARD DROP**

## Bottom line

The legacy rolling-ridge score is not a valid 05:00 forecast benchmark. Its
target-day inputs were full-day maxima computed from Open-Meteo's stitched
short-lead historical series. Every aggregate examined hours after the 05:00
decision, and the selected maximum itself occurred after the decision for
73.0% to 94.0% of rows, depending on model. The apparent ridge advantage
disappears and reverses when the same rolling procedure is replayed with
values forecast 24 hours before each valid hour.

This is not a finding that the data are merely imperfect or only useful as a
research proxy. The benchmark must be excluded from every claim about what
could have been predicted or traded at 05:00.

## Exact construction recovered

The construction chain is recoverable from Git history and reproduces against
the retained component columns:

1. Commit `5b29d5f` (2026-07-05) ran
   `scripts/research/ecmwf_backfill_and_ensemble.py`. It requested the entire
   2024-01-01 through 2026-07-05 history retrospectively from
   `https://archive-api.open-meteo.com/v1/archive` using station coordinates,
   `daily=temperature_2m_max`, models GFS Seamless, ICON Global, GEM Global,
   ECMWF IFS04 and IFS025, and `timezone=GMT`.
2. Commit `55a3d58` (2026-07-07) ran
   `scripts/research/hrrr_ensemble_integration.py`. It requested HRRR
   retrospectively from Open-Meteo's Historical Forecast API using
   `daily=temperature_2m_max`, Fahrenheit, and
   `timezone=America/New_York` for every station.
3. Commit `2b901be` (2026-07-08) produced
   `rolling_ridge_predictions.csv`. For each station/date it merged the four
   global daily maxima and HRRR daily maximum with the ACIS label. ECMWF IFS04
   was used when present and IFS025 otherwise.
4. For each target date, the ridge used labels from only the preceding 120
   calendar days. It standardized the five inputs, selected alpha from
   `[0.1, 0.5, 1, 5, 10, 50, 100]` on the final 20% of that trailing window,
   refit on the entire window, and predicted the target date.

The regression's label split was backward-looking. The failure is in the
target-date forecast inputs.

## What Open-Meteo supplied

Open-Meteo documents the Historical Forecast API as a continuous hourly series
built by stitching the first hours of successive model runs. It is designed to
track conditions closely, not to preserve a forecast issued at a chosen
decision time. Open-Meteo documents daily maxima as simple 24-hour aggregates
of those hourly values.

The original global collector used the Historical Weather host, but with
operational forecast-model identifiers. On the six-station audit range, that
host and the Historical Forecast host now return identical normalized payloads
for every global-model request. This is not ERA5 in the retained ridge: the
retained values are the GFS/ICON/GEM/ECMWF stitched model series exposed by
both routes for those parameters.

The original day definitions were also wrong for the intended settlement
comparison:

- All global models used a GMT calendar day rather than each station's local
  day.
- HRRR used America/New_York for all stations. That is wrong for KDEN, KLAX,
  KPHX, and KSEA in the 647-row comparison.

These timezone defects are additional reasons not to reuse the artifacts, but
the temporal look-ahead alone is decisive.

## Direct reproduction

The audit replayed the original requests over the exact 647 station-dates.

| component | retained values checked | exact within 0.011 F | maximum difference |
|---|---:|---:|---:|
| GFS | 647 | 647 | floating-point zero |
| ICON | 647 | 647 | floating-point zero |
| GEM | 647 | 647 | floating-point zero |
| ECMWF | 647 | 647 | floating-point zero |
| HRRR | 647 | 608 | 0.1 F |

All 647 HRRR values reproduce within 0.1 F. The small HRRR difference is API
rounding or archive-serving drift and is immaterial to source identification.
The four global series reproduce exactly.

## Post-decision exposure

For each component, the audit requested the stitched hourly series, located
the first occurrence of the daily maximum, converted it to UTC, and compared
it with the recorded 05:00 decision.

| component | first maximum after decision | percent | median hours after decision |
|---|---:|---:|---:|
| HRRR | 608 / 647 | 94.0% | 10 |
| ECMWF IFS025 | 493 / 647 | 76.2% | 9 |
| GFS | 482 / 647 | 74.5% | 9 |
| GEM | 482 / 647 | 74.5% | 10 |
| ICON | 472 / 647 | 73.0% | 9 |

Even when the maximum happened before 05:00, the full-day operation still
examined the post-decision hours to establish that no later value was higher.
Consequently, every target-day feature violated the 05:00 information cutoff;
the table quantifies cases where the selected value was directly taken from a
post-decision valid hour.

## Fixed-lead falsification replay

To test whether the ridge machinery rather than same-day information explained
the score, the audit replaced all five inputs with Open-Meteo
`temperature_2m_previous_day1`. Each hourly value in that product was predicted
24 hours before its valid time. The audit retained the original, flawed GMT and
America/New_York day boundaries so that lead time was the primary change, then
ran the same 120-day rolling ridge and alpha selection.

There are 620 complete common rows; 27 rows lack a complete fixed-lead input
set.

| prediction | common-row MAE |
|---|---:|
| Legacy stitched ridge | **1.069 F** |
| V5 corrected center | **1.625 F** |
| Fixed-24-hour rolling ridge | **2.164 F** |

The equal-station paired differences are:

| comparison | MAE difference | paired bootstrap 95% interval |
|---|---:|---:|
| Legacy stitched minus V5 | -0.562 F | [-0.706, -0.414] |
| Fixed-24-hour minus V5 | +0.533 F | [+0.399, +0.674] |
| Fixed-24-hour minus legacy stitched | +1.096 F | [+0.949, +1.244] |

The fixed-lead ridge is worse than V5 at every one of the six stations. The
24-hour product is earlier than an exact 05:00 snapshot and is not offered as
the replacement production benchmark. It is a falsification test: the legacy
win does not survive removal of the short-lead/full-day information advantage.

## Decision and required cleanup

1. Remove the legacy ridge from model-ranking, benchmark, and launch-readiness
   claims. Do not describe its 1.062 F MAE as forecast skill.
2. Preserve the files only as a documented leakage case; do not delete the
   evidence.
3. The rolling-ridge algorithm itself is not rejected. It can be rebuilt on
   exact, availability-bound V6 inputs and evaluated as a new model.
4. Do not spend additional work trying to certify these legacy values. Their
   construction is now identified, reproduced, and disqualifying.

## Official source semantics

- Open-Meteo Historical Forecast API:
  https://open-meteo.com/en/docs/historical-forecast-api
- Open-Meteo Previous Runs API:
  https://open-meteo.com/en/docs/previous-runs-api
- Open-Meteo Forecast API daily aggregation and timezone semantics:
  https://open-meteo.com/en/docs

## Audit artifacts

- `summary.json`: verdict, request URLs, normalized response hashes, scores,
  timing results, and bootstrap intervals.
- `api_reproduction_rows.csv`: all 3,235 retained-versus-replayed component
  comparisons.
- `daily_max_peak_timing.csv`: peak time relative to each decision.
- `fixed_day1_replay_predictions.csv`: row-level causal falsification replay.
- `scripts/research/audit_legacy_openmeteo_validity_v2.py`: reproducible audit.
