# Kalshi Calendar Coverage Expansion V1

Status: **PASS for historical market-data inventory, deterministic normalization, causal quote-coverage accounting, and bounded live-source recovery feasibility.** No predictive model was fit, no weather-model outcome was inspected to tune inclusion, and no forward candle is treated as causal state.

## Executive answer

The complete usable historical project archive is the recovered 19-series `kalshi_1min` collection under `data/external/legacy_gce_20260703/`. Per the user's clarification, no larger hidden archive exists. The raw archive contains **14,847,431 rows, 19 series, 3,156 station-dates, and 184 unique calendar dates from 2026-01-01 through 2026-07-03**. Every one of the 3,156 station-dates has a coherent six-contract ladder.

The older **3,126 station-dates / 182 calendar dates** number was not the raw archive size. It was the settlement-evaluable subset. Exactly **30 raw station-dates** were outside that subset: 26 July 2-3 events had no resolved captured result in the recovered file, and four events had malformed multi-winner result states (`KDCA` 2026-01-23, 2026-01-24, 2026-01-25 and `KMIA` 2026-02-09). Excluding those rows removes July 2-3 from the evaluable calendar union and leaves **3,126 station-dates on 182 dates, 2026-01-01 through 2026-07-01**.

Thus the previous calendar limit was principally an **outcome/settlement-evaluation filter plus the actual archive horizon**, not normalization loss, six-contract loss, failure to use another archive, or a hidden station-mapping drop. The raw archive provides 30 additional station-dates (0.95% of its station-date surface) and two additional calendar dates, but those 30 are not valid outcome-scoring rows without trustworthy settlement repair.

## Source inventory and identity

The recovered extracted CSVs total **3,045,243,298 bytes**. `all_weather_data.zip` is **151,304,149 bytes**, SHA-256 `4c99b1d0dd8d01d9bf7559e8697913d9a091d990f6b06364fdbdac66419c4612`; all 19 ZIP member hashes and byte sizes match the extracted CSVs exactly. `SOURCE_INVENTORY.json` records every file hash, byte count, station/series coverage and the relevant downloaded Google Cloud artifacts.

The downloaded Google Cloud geographic-holdout material is not an additional historical candle archive. The two geographic-v2 manifests inspected report `analysis_eligible_station_dates: 0` and `dataset_complete: false`, and their `geographic_holdout_v2_quotes.csv` files contain zero quote rows. Their coverage/evidence files are useful provenance for prior collection attempts, but they add no independently usable one-minute BBO dataset to this reconstruction.

The repository's older `data/processed/merged_1min` files are derived products built from the same market archive plus weather fields, not an independent raw source. The clean Git worktree itself contains no tracked `data/raw/kalshi_1min` archive.

## Station/date coverage

Raw and settlement-evaluable coverage are:

| Station | Raw station-dates | Raw first | Raw last | Evaluable station-dates | Evaluable first | Evaluable last |
|---|---:|---|---|---:|---|---|
| KATL | 150 | 2026-02-04 | 2026-07-03 | 148 | 2026-02-04 | 2026-07-01 |
| KAUS | 183 | 2026-01-01 | 2026-07-02 | 182 | 2026-01-01 | 2026-07-01 |
| KBOS | 149 | 2026-02-05 | 2026-07-03 | 147 | 2026-02-05 | 2026-07-01 |
| KDCA | 168 | 2026-01-14 | 2026-07-03 | 163 | 2026-01-14 | 2026-07-01 |
| KDEN | 183 | 2026-01-01 | 2026-07-02 | 182 | 2026-01-01 | 2026-07-01 |
| KDFW | 142 | 2026-02-11 | 2026-07-02 | 141 | 2026-02-11 | 2026-07-01 |
| KHOU | 142 | 2026-02-11 | 2026-07-02 | 141 | 2026-02-11 | 2026-07-01 |
| KLAS | 171 | 2026-01-14 | 2026-07-03 | 169 | 2026-01-14 | 2026-07-01 |
| KLAX | 183 | 2026-01-01 | 2026-07-02 | 182 | 2026-01-01 | 2026-07-01 |
| KMDW | 183 | 2026-01-01 | 2026-07-02 | 182 | 2026-01-01 | 2026-07-01 |
| KMIA | 183 | 2026-01-01 | 2026-07-02 | 181 | 2026-01-01 | 2026-07-01 |
| KMSP | 150 | 2026-02-04 | 2026-07-03 | 148 | 2026-02-04 | 2026-07-01 |
| KMSY | 171 | 2026-01-14 | 2026-07-03 | 169 | 2026-01-14 | 2026-07-01 |
| KNYC | 183 | 2026-01-01 | 2026-07-02 | 182 | 2026-01-01 | 2026-07-01 |
| KOKC | 143 | 2026-02-11 | 2026-07-03 | 141 | 2026-02-11 | 2026-07-01 |
| KPHL | 183 | 2026-01-01 | 2026-07-02 | 182 | 2026-01-01 | 2026-07-01 |
| KPHX | 149 | 2026-02-04 | 2026-07-02 | 148 | 2026-02-04 | 2026-07-01 |
| KSEA | 170 | 2026-01-14 | 2026-07-02 | 169 | 2026-01-14 | 2026-07-01 |
| KSFO | 170 | 2026-01-14 | 2026-07-02 | 169 | 2026-01-14 | 2026-07-01 |

The differing starts (January 1, January 14, February 4/5, or February 11) are real series/archive availability differences. Within each series' observed span, every series is calendar-continuous except `KDCA`, which is missing 2026-02-08 through 2026-02-10. A live recovery probe for `KXHIGHTDC-26FEB08` returned HTTP 200 from both historical and standard market enumerators but zero markets, so that date is currently unrecoverable from the public API. February 9-10 were not individually probed and remain unverified rather than assumed recoverable or unrecoverable.

## Deterministic normalization and conflicts

`scripts/research/kalshi_calendar_coverage_expansion_v1.py` reads all 19 raw files, verifies `candle_ts_utc == end_period_ts`, fails closed on series/station mismatches, preserves raw market/event/bracket/strike/timestamp/quote identity, adds source SHA-256 and acquisition location, and writes one zstd Parquet partition per series. It never synthesizes a quote and retains raw duplicate rows rather than silently rewriting source history.

The normalized 19 partitions contain the same **14,847,431 rows** and total **111,789,088 bytes**. The audit found **254,466 exact duplicate rows**, but **zero conflicting duplicate quote keys** and **zero contract-definition conflicts**. Philadelphia accounts for 224,591 exact duplicates; the remainder are distributed across the other series. All 3,156 events retain exactly six coherent contracts.

The canonical series/station map follows the identities in the raw archive, including `KXHIGHCHI -> KMDW`. Older project code disagreed between KMDW and KORD; this normalizer does not guess through that ambiguity and fails closed if raw identity disagrees with the locked mapping.

## Causal quote-state coverage

Coverage is computed on a **full local-event-day diagnostic grid** of 96 quarter-hour decisions from 00:00 through 23:45. This is a reusable coverage surface, not a claim that production has a single fixed decision time. The older 05:00-19:00 grid is retained only as a labeled reproduction slice.

At each decision time `t`, each of the six contracts independently selects the latest two-sided close quote timestamped **at or before `t`**. A six-contract state passes an age limit only when all six selected quotes pass it. No later candle is used to fill a causal bracket.

On the 3,126 settlement-evaluable station-dates (300,096 full-day decision buckets):

| Maximum per-contract quote age | Usable six-contract buckets | Fraction |
|---:|---:|---:|
| exact minute (0 min) | 84,467 | 28.1% |
| <=1 min | 103,200 | 34.4% |
| <=2 min | 114,965 | 38.3% |
| <=5 min | 141,581 | 47.2% |
| <=10 min | 169,096 | 56.3% |
| <=15 min | **187,740** | **62.6%** |
| <=30 min | 218,827 | 72.9% |
| <=60 min | 248,245 | 82.7% |

For the legacy 05:00-19:00 slice (178,182 decision buckets), exact-minute coverage is 51,314 (28.8%), <=5 minutes is 93,975 (52.7%), <=15 minutes is 126,059 (70.7%), <=30 minutes is 146,171 (82.0%), and <=60 minutes is 163,170 (91.6%). `COVERAGE_BY_LOCAL_DECISION_BUCKET.csv` provides every station x local-quarter-hour coverage cell rather than collapsing to one assumed production time.

## Forward matching is diagnostic only

Forward matching is kept in a separate informational path. For every contract it selects the **first strictly later** two-sided candle, records the exact delay, and never contributes to causal coverage or a causal performance claim. There is no fixed `t+5` substitution and no weighting intended to make future-advantaged states appear causal.

The row-level exact diagnostics contain **302,976 decision buckets** in `.local_kalshi_normalized/decision_bucket_match_detail.parquet`, SHA-256 `4ad394152ff746a855ec5d3b14ac0505ae69d90fc97b4991423ca6c87988e100`. That file is intentionally ignored by Git; its path, byte count, row count and hash are bound in `NORMALIZED_DATASET_MANIFEST.json`. `FORWARD_DELAY_STRATA.csv` is the compact committed summary. Across all raw station-dates, the first-later six-contract state is available in 291,831 buckets (96.3%); 88,094 buckets complete within 1 minute, 108,820 within 2, 140,697 within 5, and 169,575 within 10. These numbers are **future-advantaged diagnostics only**.

## Settlement and label semantics

This work keeps five concepts separate:

- **Kalshi settlement:** captured expiration/result/market-rule evidence where available.
- **Captured payout:** the winning-bracket/result state embedded in the recovered Kalshi archive.
- **Preliminary CLI:** an initially issued NWS climate report, which can later be corrected.
- **Corrected CLI:** a later corrected NWS climate report; it need not equal the value on which Kalshi already paid.
- **ACIS proxy:** a weather-training/evaluation proxy and never treated as authoritative Kalshi settlement.

The existing settlement-rule audit demonstrates why this distinction is material. For KLAX on 2026-01-04, the overnight preliminary CLILAX reported 63 F and agrees with the captured Kalshi payout; a later corrected CCA transmission changed the maximum to 62 F and agrees with ACIS. Therefore an ACIS value cannot safely be substituted for captured exchange settlement merely because it is meteorologically corrected later.

## Why the previous 182-day surface existed

The decomposition is unambiguous:

1. **Actual archive horizon:** the recovered raw archive ends July 2 or July 3 depending on series and starts at staggered dates depending on series.
2. **Settlement/evaluation filtering:** 30 raw station-dates are not settlement-evaluable under the captured result field. Twenty-six are unresolved July 2-3 events; four contain malformed multi-winner result states. This converts 184 raw dates / 3,156 station-dates to the previously reported 182 dates / 3,126 station-dates.
3. **Normalization loss:** none detected. All 14,847,431 source rows are identity-bound into the normalized partitions.
4. **Six-contract completeness:** not a date-loss mechanism; all 3,156 raw station-dates have six coherent contracts.
5. **Station mapping:** not a date-loss mechanism in this reconstruction. The historical Chicago KORD/KMDW disagreement is made fail-closed rather than silently dropping dates.
6. **Quote completeness/staleness:** materially reduces usable *decision buckets* at strict quote-age thresholds, but does not explain why the base outcome-evaluable calendar has 182 dates.
7. **Missing larger archive:** none exists per the user's clarification. The recovered 19-series archive is the historical project archive to use.

## What can still be collected

Additional collection is genuinely useful for **post-archive dates**, not for discovering a nonexistent older bulk archive. `scripts/research/collect_missing_kalshi_weather_candles_v1.py` is a resumable, target-only public-read collector. It content-addresses raw responses, records exact endpoints/status/hashes, validates a coherent six-contract ladder, preserves empty results, and never nearest/future-fills a missing minute.

The bounded real-source smoke test in `LIVE_SOURCE_SMOKE_TEST.json` found the public Kalshi historical cutoff at **2026-07-14T00:00:00Z**. `KXHIGHLAX-26JUL04` still enumerates six historical markets and returned real one-minute candles from `/historical/markets/{ticker}/candlesticks`. `KXHIGHLAX-26AUG01` enumerates six finalized standard markets and returned candles from `/series/KXHIGHLAX/markets/{ticker}/candlesticks`. By contrast, `KXHIGHTDC-26FEB08` returns zero markets from both enumerators and fails closed.

Therefore the demonstrably collectible gap is **post-July-3 market history that Kalshi still exposes**. A broad targeted backfill can be run resumably with this collector. It was not launched here because the task required first establishing what was actually missing, and no approved destination for a new large raw archive was authorized. Historical gaps whose events no longer enumerate cannot be recreated legitimately; absent minutes must remain absent.

## Is the dataset sufficient for modest improvements?

Only for relatively **large** market-residual improvements with comfortable power. The prior no-fit feasibility/power audit on the same 182-date evaluable calendar estimated a central minimum detectable effect of about **0.00762 absolute RPS, or 12.2% relative to the reference market RPS**, if all 182 calendar dates were available. Its 150-date benchmark MDE was about 13.5% relative. Sensitivity assumptions moved the 182-date relative MDE roughly from 6.1% to 18.3%.

That means the current historical calendar is useful for detecting a large incremental signal and rejecting large regressions, but it is **not reliable evidence for modest single-digit-percent improvements**. The millions of candle rows and hundreds of thousands of decision buckets do not create hundreds of thousands of independent experimental dates; statistical power remains constrained by roughly 182 independent calendar days and station/date dependence. Expanding post-July history is valuable primarily because it adds genuinely new dates.

## Artifact contract

`SOURCE_INVENTORY.json` binds source locations, hashes and raw calendar coverage. `CONTRACT_MAPPING_AUDIT.json` records all event ladders and semantics. `COVERAGE_BY_STATION_DATE.csv` is the station-date coverage table. `COVERAGE_BY_LOCAL_DECISION_BUCKET.csv` reports station/time-bucket causal coverage. `FORWARD_DELAY_STRATA.csv` reports only future-advantaged delay diagnostics. `MISSINGNESS_AND_CONFLICTS.json` records duplicate/conflict and causal/forward totals. `NORMALIZED_DATASET_MANIFEST.json` binds all normalized partition hashes plus the ignored exact-delay diagnostic artifact. `LIVE_SOURCE_SMOKE_TEST.json` is the real public-source recovery receipt.

No model was fit and no market price, payout, settlement, or weather-model outcome was used to tune any inclusion rule.
