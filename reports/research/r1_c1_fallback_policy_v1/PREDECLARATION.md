# Researcher 1: #53 versus C1 with an all-key fallback

Status: **FROZEN BEFORE SCORING**  
Board task: **#66**  
Freeze date: **2026-11-04**

## Question

Does the already-scored #53 prequential center plus online width improve the
full-history C1 weather distribution on exactly shared decisions? Does a
deployed policy that falls back to C1 wherever #53 has no valid output preserve
that result on the full C1 decision set?

This is a saved-output comparison. It does not refit either model, change a
feature, or select a new weight. All scored dates are exposed development data.

## Frozen inputs and identities

- #53 predictions from commit `ac17457`, SHA-256
  `41dc2784d466a56ed46a03e4b52a604c6ebca05dcde7d69ff96f83de7e2a5264`.
- #53 metrics from commit `ac17457`, SHA-256
  `3752b128ae724983593ad7cfac8d81b480bfe54aabea18e27f65ab77606cb093`.
- Full-history C1 predictions from commit `a18556c`, SHA-256
  `3d067a6cea0da81163cf436423f52835c953de3b406254fd9c824c31fd91d489`.
- Full-history C1 independent audit from commit `a18556c`, SHA-256
  `217e9dc61fcf70a7a574173b8cd94065baab97e00e315c24340fd7dcdec84f85`.
- Independent #53 numerical reconstruction from commit `c5a7309`, SHA-256
  `9635130d22433d77178c9004a761a2037a6a45b627fd58cd178d62947fd55459`.

The evaluation script must load these exact Git blobs, verify every hash, and
fail closed on duplicates, label disagreement, invalid scores, or missing
required columns. The comparison key is `(station, fold_id, event_local_date,
decision_time_utc)` after canonical UTC parsing.
The exact required station set is KATL, KAUS, KBOS, KDEN, KLAX, KMSY, KPHX, and
KSEA. A missing common-key station is `NO_SCORE`.

## Frozen estimands and scoring

1. **Common-key model comparison:** compare saved #53 `composite_crps_f` with
   full C1 `full_crps_degf` on the exact intersection of keys. Do not remove a
   row from one arm independently.
2. **All-C1-key fallback policy:** use #53's saved score wherever the exact key
   exists and is finite; otherwise use that row's C1 score. The denominator is
   every unique key in the full C1 prediction file. Count candidate-only rows,
   fallback rows, and coverage by station and local time.

Both estimands use the already-computed weather CRPS over integer survival
thresholds 40–110°F. Average decisions within station-date, dates equally
within station, and stations equally. Report candidate-minus-C1; negative means
improvement. Use 20,000 paired bootstrap draws resampling station-dates within
each station, seed `20261104`, for two-sided 95% intervals. Also report station
and local-time summaries and the paired date count for each.

## Decision rule

Label the saved policy **DEVELOPMENT POSITIVE — FRESH CONFIRMATION ONLY** only
if both the common-key and all-C1-key fallback mean deltas are at most
`-0.010°F`, both paired 95% intervals lie below zero, at least six of eight
stations improve on the all-key policy, no station interval is wholly worse by
more than `+0.010°F`, and #53 covers at least 90% of C1 keys. Otherwise label
it **NO ADVANCE**. These gates do not permit retuning.

## Limits

No market prices, contract quotes, payouts, or trading decisions are used. This
cannot establish Kalshi bracket RPS, executable value, fresh confirmation,
settlement-exact performance, or production readiness. Historical publication
and receipt timing remains as documented in the #53 report. A positive result
only ranks this saved weather output above C1 for a future untouched test.
No data will be collected or refreshed for this task.
