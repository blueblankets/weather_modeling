---
title: Kalshi Weather Intraday Research Workflow
status: historical-non-authoritative
aliases:
  - Intraday Weather Trading Master Workflow
tags:
  - kalshi
  - weather
  - intraday
  - research
  - workflow
  - source-of-truth
updated: 2026-08-16
---

# Kalshi Weather Intraday Research Workflow

> [!important] Final goal
> Build a production trading system for Kalshi daily-high temperature markets that makes intraday trades only when a leakage-resistant, out-of-sample weather probability exceeds the executable market price by enough to cover fees, delay, uncertainty, and risk.

Open [[docs/obsidian/Kalshi Weather Intraday Research Workflow.canvas]] for the visual map. Treat this note and the linked machine-readable validators as the explanation behind every node.

## How to read the map

| Status | Meaning |
|---|---|
| **DONE / ACCEPTED** | The bounded component passed its stated validator. This does not imply profitability. |
| **PARTIAL** | Useful data or code exists, but coverage, normalization, authority, or certification remains incomplete. |
| **BLOCKED / NO-GO** | A required gate failed. Downstream claims cannot use the component as proof. |
| **PLANNED** | Required future work with specified inputs and outputs. |
| **LEGACY / QUARANTINED** | May inform hypotheses, but cannot establish causal PnL or statistical significance. |

Status is scoped. For example, the five-day source adapter is **accepted as a bounded schema integration**, while the five-day model is a **statistical NO-GO**.

## Current answer in one page

We do **not** yet have the full unified historical research table. We have a real, accepted five-day KLAX vertical slice, an independently audited scalable forecast-adapter implementation, a real April 2025 four-station cloud canary, and an audited immutable full-history launch package. The launch engineering is accepted, but launch readiness is **NO-GO**: locked source evidence contains 18 GEFS, 37 GFS, 767 HRRR-supplemental, and 766 HRRR-temperature final non-OK cycles, and the required IAM/runtime/authorization bindings are not yet supplied. The multi-year forecast table has not been materialized; observations plus authoritative labels remain separate blockers.

The bounded end-to-end integration is complete. The project is now at **full-history table and causal-panel materialization**:

1. Large raw archives exist for HRRR, HRRR supplemental variables, GFS, GEFS, RAP, ASOS/LCD, station metadata, and some marine context.
2. A bounded KLAX source adapter passed for 2026-06-15 through 2026-06-19.
3. Scalable forecast adapter V6 passed direct Codex audit at commit `ef7fc3f`: exact 24,500-row V4 equality, independent raw-lineage verification, exact expected-cycle/gap accounting, atomic generations, no-op resume, and a 36-month builder+validator stress gate. The real April 2025 KLAX/KNYC/KATL/KDEN cloud canary then passed at commits `fb4b8e4` and `fc937cf`: 592,320 rows, 32 deterministic shards, exact no-op resume, read-only GCS access, independent validator PASS, and durable hash-verified evidence. This is a bounded scaling GO, not a full-history coverage claim.
4. The bounded KLAX causal panel and its reusable builder/validator handoff passed at commit `26239d6`. This accepts only the five-day integration slice, not a full training panel.
5. Component 3 passed software, lineage, fold, calibration, and distribution-shape checks at commit `950db32`, but its verdict is explicitly **NO-GO_FOR_STATISTICAL_EVALUATION** because it has only five event dates and only two held-out dates.
6. Component 4 is accepted for bounded market plumbing only. Its real June 18/19 Kalshi payloads, one-minute BBO candles, 39-unit transfer lineage, exact contract mapping, delayed quote selection, and fee arithmetic passed independent validation. It cannot establish alpha because Component 3 remains statistical NO-GO.
7. Component 5 passed two clean end-to-end runs and an independent validator. It binds Components 1-4 through eight production commands, exact data hashes, semantic volatile-field rules, and refreshed-hash mutation rejection.
8. Full corrected-window market recapture for historical T-24 and intraday evaluation remains incomplete and still needs independent validation.
9. Verified executable T-24 PnL remains **$0/day until a corrected rerun passes**. Intraday alpha remains unproven.

## Five-component implementation checkpoint

This is the current handoff ledger for the minimum bounded vertical slice. It supersedes older completion language elsewhere in the repository.

| Component | Status on 2026-08-16 | Exact accepted input | Exact output | Boundary / blocker |
|---|---|---|---|---|
| 1. Canonical source adapter | **BOUNDED DATA, SCALABLE FORECAST MECHANICS, APRIL CANARY, AND LAUNCH ENGINEERING ACCEPTED; LAUNCH NO-GO** | Real KLAX HRRR temperature, HRRR supplemental, GFS, GEFS, ASOS, and ACIS proxy data for 2026-06-15 through 2026-06-19; archived April 2025 forecasts for KLAX/KNYC/KATL/KDEN; eight immutable full-history GCS ledger objects | Bounded V4/V5 tables; V6 at `ef7fc3f`; April evidence at `fb4b8e4`/`fc937cf`; launch hardening/audit at `1f86803`/`fde4e7a`; `reports/research/intraday_probability_forecast_adapter_v6/FULL_HISTORY_LAUNCH_READINESS.md` | Reconcile 18/37/767/766 final non-OK GEFS/GFS/HRRR-supp/HRRR-temp cycles and pin service account, immutable image, and execution authorization. Full-history rows are not materialized; observations/labels remain unscaled; RAP remains deferred. |
| 2. Causal panel builder | **ACCEPTED, bounded only** at `26239d6` | Accepted Component 1 tables plus locked decision schedule | `data/processed/intraday_probability_panel_v1/panel_KLAX_2026-06-15_2026-06-19.csv` and `reports/research/intraday_probability_panel_v1/validation_result_v1.json` | Integration proof only; no multi-year/multi-city sample; nearby gradients absent from these dates |
| 3. Walk-forward probability model | **SOFTWARE ACCEPTED; STATISTICAL NO-GO** at `950db32` | Accepted five-day panel; weather-only allowlisted features | `reports/research/intraday_probability_model_v1/walk_forward_predictions.csv`, manifests, validation, and verdict | 114 predictions across two held-out dates cannot establish accuracy, calibration, alpha, or significance |
| 4. Kalshi contract/quote evaluator | **ACCEPTED, BOUNDED MARKET PLUMBING ONLY** | Real June 18/19 KXHIGHLAX events/candles plus frozen Component 3 probabilities | 684 contract-decision rows, 670 executable quote selections, 14 explicit exclusions, fee/cash costs, exact lineage, and independent lock | Every row remains `NO_TRADE_MODEL_NO_GO`; this validates mechanics, not accuracy, alpha, PnL, or deployability |
| 5. End-to-end integration | **ACCEPTED, BOUNDED MECHANICS ONLY** | Accepted bounded Components 1-4 | `reports/research/intraday_probability_end_to_end_v1/` plus the preserved 28-file run under `data/processed/intraday_probability_end_to_end_v1/bounded_klax_final_v1/` | Two clean runs passed; Component 3 remains statistical NO-GO and all 684 candidates remain NO-TRADE |

## End-to-end critical path

```mermaid
flowchart LR
    A[Immutable raw weather and observations] --> B[Canonical source tables]
    B --> C[Causal decision-time panel]
    C --> D[Weather-only walk-forward model]
    D --> E[Frozen out-of-sample probabilities]
    F[Kalshi contracts and corrected executable candles] --> G[Independent market evaluator]
    E --> G
    G --> H[Fee- and delay-adjusted trade results]
    H --> I[Statistical and robustness gates]
    I --> J[Shadow execution and prospective L2/fill study]
    J --> K[Risk-gated live trading script]
```

The split between `D` and `G` is mandatory. Weather history from 2018 onward can train the weather model without Kalshi data. Kalshi data enters only after predictions for market-era event dates have been generated and frozen.

## Stage ledger

| Stage | Current status | Exact input | Exact output | Acceptance gate | Next action |
|---|---|---|---|---|---|
| 0. Research governance | PARTIAL | Hypothesis, frozen policy, source contract | Config, validator lock, manifest, falsification criteria | Real-payload smoke; causal time fields; immutable hashes; independent validator | Apply this contract to every full-history build |
| 1. Raw forecast archive | PARTIAL, high coverage | NOAA/AWS/GDEX operational model cycles | Immutable cycle artifacts plus terminal/progress ledgers | Source identity, model cycle, forecast lead, grid, station, hashes | Resolve retryable gaps; keep confirmed source gaps explicit |
| 2. Raw observations | PARTIAL | ASOS 1-minute/5-minute, LCD/METAR/SPECI, station metadata | Immutable station-period payloads | Station identity, observation time, report/QC fields, source hash | Normalize all variables and receipt/availability classifications |
| 3. Settlement labels | BLOCKED for authoritative history | NWS CLI/LCD candidate records, station metadata, Kalshi rules | One authoritative label per station/local date plus revision history | Exact settlement station/source; revision-aware availability; Kalshi equivalence | Build and audit 2018-2026 label table; retain ACIS only as proxy |
| 4. Canonical source adapter | BOUNDED DATA, FORECAST CANARY, AND FULL-HISTORY LAUNCH ENGINEERING DONE; LAUNCH NO-GO | HRRR, HRRR supplemental, GFS, GEFS, ASOS, ACIS proxy | Forecast, observation, label canonical tables plus source manifest | V5 bounded validator PASS; V6 mechanics PASS; April cloud canary PASS; exact eight-object evidence lock; deterministic raw-free package; independent launch validator PASS | Resolve locked source-cycle failures and IAM/runtime/authorization gates, then materialize forecast history; separately scale observations and authoritative labels |
| 5. Spatial/context features | PARTIAL | Nearby observations, station graph, GOES, marine/lake data | Time-aligned gradients and regime/context features | As-of availability; local-date alignment; no future observations | Materialize historical nearby gradients; collect/normalize GOES; keep marine optional |
| 6. Causal decision panel | DONE only for bounded KLAX sample | Canonical tables and decision schedule | One row per station, event date, decision time, diagnostic threshold | As-of joins, staleness, duplicate keys, missingness, label metadata; accepted at `26239d6` | Scale the accepted contract to multi-year, multi-city history and add aligned gradients |
| 7. Weather probability model | BLOCKED / statistical NO-GO | Accepted causal panel | `P(Tmax >= t)` and exact integer-bracket probabilities | Event-date walk-forward; train/cal/test separation; calibration and monotonicity | Train only after a multi-year, multi-city panel exists |
| 8. Frozen OOS prediction store | PLANNED | Held-out model outputs and fold manifests | Immutable probability rows keyed by event and decision time | Program/input/fold hashes; no market data in training | Generate predictions for every Kalshi-era eligible decision |
| 9. Canonical Kalshi market tables | BOUNDED ACCEPTED | June 18/19 event payloads and one-minute candles | Contract ladder, BBO quote lineage, fee evidence, exact source manifests | Exact endpoint semantics, raw provenance bijection, per-chunk retrieval time, no future quote | Use the accepted contract when scaling corrected-window recapture |
| 10. Independent strategy evaluator | BOUNDED END-TO-END MECHANICS ACCEPTED; historical rerun BLOCKED | Frozen probabilities plus canonical market tables | Candidates, exclusions, delay and fee diagnostics; no trade action while model is NO-GO | Exact bracket mapping, executable side, fees, causal quote timing, independent provenance rejection | Materialize adequate OOS history, retrain, then rerun locked T-24 and intraday policies |
| 11. Statistical proof | PLANNED | OOS trades grouped by event date | PnL/day, confidence interval, block p-value, stress tests | Untouched holdout; event blocks; multiple-testing discipline | Reject or retain policy before prospective trial |
| 12. Prospective execution | PLANNED | Live probabilities, L2 feed, order telemetry | Shadow decisions, queue/fill/adverse-selection records | Read-only first; explicit trading authorization; risk limits | Establish taker execution first; maker only from measured fills |
| 13. Production trader | PLANNED | Accepted model, policy, market feed, risk state | Orders, fills, reconciliation, audit log | Kill switch, limits, stale-data rejection, monitoring | Deploy only after all prior gates pass |

## Data foundation: what actually exists

### Forecast model archives

| Source | Intended canonical content | Current exact state | Missing or limited | Use in MVP |
|---|---|---|---|---|
| HRRR temperature V1 | Hourly cycles, 0-47h leads, 20 stations, 2m temperature, exact grid/cycle identity | 2018-07-12 13Z to 2026-06-30 23Z. Latest repository progress: 69,085 OK of 69,851 expected; 180 `source_not_listed`; 586 pending. | Retry/final audit still required for this V1 ledger. Pre-2018-07-12 absent. Historical publication time is classified/assumed, not receipt-certified. | Core high-resolution deterministic forecast |
| HRRR supplemental V1 | Same cycles/grid/stations with dewpoint, 10m U/V wind, total cloud cover | Cloud completion audit: 69,084 valid artifacts of 69,851 expected (98.90%). Every referenced artifact passed hash/gzip/lineage/station/variable/lead/range checks. | 767 unresolved: 181 404, 577 missing dewpoint metadata, 6 shape/chunk identity failures, 3 reference-time mismatches. Ten orphan artifacts excluded. | Core environmental/regime features; explicit missingness only |
| GFS GDEX V1 | 00/06/12/18Z cycles, 0-48h 3-hour leads, 20 stations, 2m temperature | 2018-01-01 to 2026-06-30 18Z. Latest repository progress: 12,371 OK of 12,412 expected. | 41 pending; final retry/audit needed. Temperature only. Publication time not historically receipt-certified. | Core synoptic deterministic forecast |
| GEFS operational V1 | Member-level temperature trajectories, 4 cycles/day, 20 stations | 2018-01-01 to 2026-06-30 18Z. Latest repository progress: 12,394 OK; 17 source-not-listed; 1 pending out of 12,412. 21 members in older era, 31 in GEFSv12 era. | Final gap reconciliation/audit. Temperature only. Do not silently treat eras as equal-sized ensembles. | Core uncertainty/spread/member probability source |
| RAP Grid-130 | Hourly station trajectories, temperature | AWS-online route fully audited: 45,964 OK of 45,967 online cycles; all artifacts passed full audit. | Three online failures remain. Full union is 74,472 cycles: 8,034 require THREDDS collector, 20,296 require HAS tape order, 175 verified source gaps. Temperature only. | Optional secondary high-frequency deterministic model until full union/variables exist |
| NBM | Native feature/forecast diagnostic | Partial KLAX/KATL/KDEN sampled panel exists; source recheck history is mixed. | Not a complete general 2018-2026 archive; not part of accepted five-day adapter. | Optional later diagnostic, not a blocker |
| ECMWF / ICON / GEM | Additional deterministic or ensemble forecasts | No accepted canonical timestamp-native archive in the current pipeline. | Availability, licensing, model-version continuity, and incremental value not established. | Backlog only after NOAA core model is credible |
| GEFS reforecast | Stable hindcast ensemble for climatology/error modeling | Not implemented. | Must remain a separate product from operational GEFS. | Optional weather-model enhancement, never a substitute for operational market-era cycles |

Authoritative starting points: [[reports/research/intraday_data_foundation_v1/SOURCE_MATRIX_2018]], [[reports/research/data/NOAA_MODEL_BACKFILL_AUDIT]], [[reports/research/data/DATA_INVENTORY_CURRENT]]. Those files are dated snapshots; later completion audits supersede their progress counts where noted above.

### Observations, labels, and context

| Source | What exists | What still has to happen |
|---|---|---|
| ASOS Page 1/Page 2 and 5-minute | Thousands of station-period files for settlement stations, with temperature and often dewpoint, wind, pressure, and related fields. | Build canonical long table with variable, value, units, QC, observation time, and honest availability classification. Historical archive time is not automatically original receipt time. |
| LCD annual / raw METAR/SPECI | 714 successful station-year payloads and raw report text/report type in the data foundation. | Parse all relevant observed variables and preserve raw report lineage; distinguish observation time, archive time, receipt certification, and corrections. |
| HOMR station metadata | 68 complete histories and explicit no-data cases. | Resolve station relocations/instrument changes by event date and bind each Kalshi series to the correct settlement station. |
| Nearby station graph | Three long-lived neighbors per settlement station have been frozen. A gradient builder and bounded smoke exist. | Materialize gradients across the same historical dates as the gold panel. Current gradient smoke does not overlap the five-day June KLAX panel. |
| ACIS daily maxima | Proxy daily labels for bounded experiments and broader recent periods. | Never call these authoritative Kalshi settlement labels. Preserve `authoritative_for_kalshi=false` and proxy reason. |
| NWS CLI/LCD settlement candidates | Raw ingredients exist in LCD and related archives. | Build revision-aware authoritative labels and prove equivalence to the exact Kalshi settlement source/station. This is a critical blocker. |
| GOES imagery/features | Config, collector prototype, tests, and design report exist. | No accepted historical feature archive. Collect era-aware GOES-16/17/18 imagery or compact crops, then derive causal cloud-motion/coverage features with source hashes. |
| LAX NDBC and PORTS | Small LAX coastal context collection exists. | Normalize only after core model; test incremental OOS value. Not a prerequisite for the first model. |
| Lake Michigan / GLCFS | KORD/KMDW context research and some recent lake data exist. | Optional station-specific feature. Confirm station mapping and incremental value before expanding; it is not on the critical path. |

### Kalshi market data

| Asset | Current reality | Required output |
|---|---|---|
| Event and market metadata | API payloads exist, but old validators made incorrect assumptions about `finalized`, `early_close_condition`, and airport/city terminology. Corrected KLAX evaluator handles the live schema. | Canonical event table with series, event, market ticker, station/city, local event date, exact bracket bounds, settlement rule, contractual latest trade time, and source hash. |
| Legacy 1-minute candles | Large local captures exist and are useful for exploratory microstructure. Gaps can exceed 5-30 minutes. | Quarantine from causal proof unless the exact policy decision window is covered and contract mapping is certified. |
| Corrected KLAX T-24 capture | Correct clock is 11:59 PM ET and decision time is 24h earlier. Old capture used 11:59 PM Pacific, exactly three hours late. Old tapes cover 0/147 corrected event windows. Read-only reconstruction of the newer cache finds 915/1,086 full-scope artifacts, 886 executable quotes and 130/181 complete events, but its manifest certifies only one out-of-scope market. | Complete all expected event/market artifacts, preserve immutable API payloads, and normalize first executable quote at/after the decision within the allowed delay. |
| Historical BBO/candles | Candle history can identify executable taker prices when bid/ask fields exist and timing is causal. | Canonical one-minute market table keyed by market and timestamp with bid, ask, trade, volume, source generation/hash, and explicit gaps. |
| L2/order telemetry | Historical snapshots and MM research exist, but historical candles cannot establish passive queue position or fills. | Prospective sequence-aware L2 snapshots/deltas/trades plus submitted order, acknowledgment, queue, fill, cancel, and settlement records. |

Corrected evaluator evidence: [[reports/research/kalshi_klax_evaluator_v2_corrected/ACCEPTANCE_AUDIT]], [[reports/research/kalshi_klax_evaluator_v2_corrected/KLAX_EVALUATOR_V2_CORRECTED_REPORT]], [[reports/research/kalshi_klax_evaluator_v2_corrected/validator_result_v2.json]].

## Canonical table contracts

These tables are the actual unification step. Full-history versions do not yet exist.

### 1. `forecast_records`

Primary identity:

```text
(model, member, station, cycle_utc, forecast_hour, valid_time_utc,
 variable, source_grid_identity_sha256, grid_x, grid_y)
```

Required provenance/time fields:

```text
source_collection_id
source_artifact_path
source_artifact_sha256
collector_sha256
source_config_canonical_sha256
availability_certified
availability_method
assumed_available_at_utc
certified_available_at_utc
assumed_delay_minutes
```

Never join forecast files by row order. A model cycle is usable at decision time only if its permitted availability timestamp is no later than that decision.

### 2. `observation_records`

Primary identity:

```text
(station, observation_time_utc, variable, source_artifact_sha256)
```

Required fields include `availability_method`, `causal_availability_certified`, `certified_available_at_utc`, value, unit, source collection/path/hash, report type, and QC/revision fields when present.

### 3. `daily_labels`

Primary identity:

```text
(station, event_local_date, settlement_source, revision_id)
```

Required fields include settlement maximum, authoritative flag, proxy reason, label availability time, station metadata version, source path/hash, and revision lineage. Labels are outcomes and must not enter features before their availability time.

### 4. `station_contract_map`

```text
(kalshi_series, effective_start, effective_end)
 -> settlement station, local timezone, NWS product/source,
    station metadata version, city/airport aliases
```

### 5. `market_contracts`

```text
(event_ticker, market_ticker)
 -> event_local_date, bracket lower/upper bounds, side semantics,
    contractual latest_trade_time_utc, close rule, fee schedule,
    raw metadata path/hash
```

### 6. `market_candles`

```text
(market_ticker, candle_end_utc)
 -> yes_bid, yes_ask, no_bid, no_ask, trade price, volume,
    source path/hash/generation, gap reason
```

### 7. `decision_panel`

Primary identity:

```text
(station, event_local_date, decision_time_utc)
```

Diagnostic threshold rows may be used internally, but the production table should avoid duplicating threshold-independent features unnecessarily.

## Accepted bounded vertical slice

### Canonical source adapter V5: ACCEPTED

Scope: KLAX, local dates 2026-06-15 through 2026-06-19.

Inputs and results:

| Input | Coverage |
|---|---|
| HRRR temperature | 118/120 cycles; missing 2026-06-17 23Z and 2026-06-19 23Z |
| HRRR supplemental | 118/120; same explicit source gaps |
| GFS | 20/20 cycles |
| GEFS | 20/20 cycles |
| ASOS observations | 6,233 rows |
| ACIS proxy labels | 5 rows |

V5 is the acceptance layer over V4-built data, not a separate V5 dataset. Outputs remain under `data/processed/intraday_probability_source_adapter_v4/integration_smoke/`:

```text
forecast_records.csv.gz       24,500 normalized rows
observation_records.csv.gz     6,233 rows
daily_labels.csv.gz                5 rows
source_manifest.json          immutable source inventory and hashes
```

Acceptance evidence: [[reports/research/intraday_probability_source_adapter_v5/INTEGRATION_REPORT]], [[reports/research/intraday_probability_source_adapter_v5/validation_result_v5.json]].

What acceptance means: schemas, lineage, deterministic output, expected bounded coverage, and explicit source gaps passed. It does **not** certify ASOS historical receipt time, ACIS as the Kalshi settlement source, full-history coverage, model quality, or trading profitability.

### Causal panel V1: ACCEPTED BOUNDED HANDOFF

Output: `data/processed/intraday_probability_panel_v1/panel_KLAX_2026-06-15_2026-06-19.csv`.

Counts:

```text
855 rows = 285 decision timestamps x 3 diagnostic thresholds
111 rows missing ASOS
0 rows missing HRRR after causal selection
0 rows missing HRRR supplemental after causal selection
42 rows missing GFS
48 rows missing GEFS
0 rows with integrated nearby gradients
2,475 forecast value checks
```

Features already materialized in this slice:

- Current temperature and maximum-so-far.
- Minutes since maximum, current-minus-maximum, near-max counts and duration.
- Temperature slopes over 10/30/60 minutes and 30-minute acceleration.
- Observed dewpoint, wind components, cloud, and pressure where available.
- HRRR/GFS remaining maximum and observation error.
- HRRR supplemental dewpoint, wind components, and cloud.
- GEFS member count, mean/std/skew/quantiles, raw and effective-member-weighted exceedance probabilities.
- Model disagreement, consensus remaining maximum, solar elevation.
- Source missingness/age flags and selected model cycle identities.
- Outcome and label provenance fields retained for later evaluation.

Machine result for the accepted default bytes: [[reports/research/intraday_probability_panel_v1/validation_result_v1.json]]. Commit `26239d6` is the accepted bounded builder/validator handoff. Treat older report generations as historical when their hashes disagree with the machine result.

Important limitations:

- Five dates are an integration smoke, not a training set.
- Nearby gradients were unavailable because the gradient smoke used different dates.
- ACIS labels are proxies. In the sample, ACIS and ASOS maximums differ by 1F on several dates, which reinforces the need for authoritative settlement labels.
- Historical observation availability is not receipt-certified; it must be handled by a locked conservative policy or prospective receipt timestamps.
- Nine panel columns are entirely blank in the current sample: observed 10-minute slope, 30-minute acceleration, observed dewpoint, U/V wind, cloud, pressure, and gradient mean/std. HRRR supplemental forecast fields are separate and populated.
- Targets remain ex-post outcomes and must stay categorically excluded from feature columns at every decision timestamp.
- Nearby-gradient artifacts still do not overlap this bounded sample, so the accepted panel proves the base join contract rather than the final feature-complete historical table.
- Full-history scaling must preserve the accepted hashes, as-of policy, duplicate/missingness gates, and explicit source exclusions rather than silently broadening the contract.

The bounded handoff is accepted. The next panel task is scaling and feature completion, not another five-day repair.

## Weather probability model

### Required training design

1. Split by whole local event date, never random rows.
2. Use expanding training dates, a disjoint calibration block, and a later untouched test block.
3. Fit imputation/scaling/feature selection on training only.
4. Fit calibration on calibration dates only.
5. Treat every decision from one weather day as correlated; inference blocks by event date and preferably weather regime/city.
6. Train the weather model without Kalshi prices, outcomes, volume, or market-derived priors in the first locked specification.
7. Emit survival probabilities `P(Tmax >= t)` across integer thresholds.
8. Enforce monotonic survival probabilities and convert differences into exact Kalshi bracket probabilities summing to one.
9. Freeze held-out predictions and bind them to input/program/fold hashes before joining market data.

### Current model V1 status: STRUCTURAL PASS, STATISTICAL NO-GO

Authoritative evidence: [[configs/intraday_probability_model_v1.json]], [[reports/research/intraday_probability_model_v1/fold_manifests.json]], [[reports/research/intraday_probability_model_v1/validation_result_v1.json]], [[reports/research/intraday_probability_model_v1/verdict.json]]. The current [[reports/research/intraday_probability_model_v1/REPORT]] describes an older generation and is **stale narrative, not authoritative evidence**.

```text
5 event dates
2 causal folds
114 held-out decision predictions
71 survival thresholds (40F through 110F)
72 exact-temperature/tail brackets
0 monotonicity violations
0 bracket-sum violations
only threshold 71F has label variation
verdict: NO-GO_FOR_STATISTICAL_EVALUATION
```

This proves only that the software can train, calibrate, serialize, and validate a probability distribution without the previously identified fold leakage. It says nothing reliable about accuracy, calibration, alpha, PnL, or p-value.

Current generation details:

- Eight allowlisted threshold-independent inputs: consensus remaining maximum, GEFS mean maximum, max-so-far, current temperature, near-max count, solar elevation, ASOS missing flag, and GEFS missing flag.
- A shared-location ordinal logistic model emits 71 integer-threshold survival probabilities.
- Current folds are: train June 15 / calibrate June 16 / test June 18; then train June 15-16 / calibrate June 17 / test June 19. The skipped dates satisfy the proxy label availability embargo.
- Threshold calibrators fell back to identity because calibration labels were degenerate.
- Baseline probabilities are emitted, but the current metrics do not yet provide paired baseline scores and event-clustered uncertainty.
- The trainer currently hashes its default panel path rather than the actual panel argument, so custom-panel runs require a manifest-binding repair before acceptance.
- The stated all-missing feature behavior and statistical variance gate are weaker in code than their names imply; these must be repaired before the full experiment.

### Minimum viable full-history model

Start with a controlled baseline ladder:

1. Climatology by station/day-of-year and decision time.
2. Raw deterministic consensus plus empirical residual distribution.
3. GEFS member empirical distribution with effective-member correction.
4. Regularized weather-only model using the accepted core features.
5. Add feature families one at a time under event-date OOS evaluation.

Primary weather metrics: log loss, Brier score, reliability/calibration error, CRPS or distribution score, daily maximum MAE, and performance versus climatology/raw model/market-free baselines. Feature importance is secondary; retain features based on stable OOS incremental value and physical plausibility, not in-sample coefficient size.

The first full experiment should compare one frozen minimum model against a strong train-only baseline: deterministic consensus plus an empirical historical residual distribution. Score paired per-event differences and require nondegenerate train/calibration/test labels in every central threshold being claimed.

## Research result ledger

This section prevents old positive headlines from silently becoming project truth.

| Result | Current adjudication |
|---|---|
| Narrow 12-core-city legacy T-24 result: +$16.27, p=0.001 | Interesting hypothesis only. Forecast availability, selection and corrected contractual clock were not jointly certified. |
| Timestamp-native locked T-24 result: +$9.18, p=0.2153 with CI crossing zero | Valid narrow negative/inconclusive evidence under its own scope; not statistically significant and still not the corrected-clock end-to-end rerun. |
| H13 spread expansion followed by lower asks across non-discovery cities | Replicated descriptive association, not executable fill or PnL evidence. |
| Maximum-drift T-8 ask to T-1 bid rule: -$113.07 across 1,644 trades | Reject that specific rule; do not generalize to every intraday policy. |
| H11 taker compression proxy: -$14,195.78 | Reject that taker implementation; spread cost overwhelms the descriptive directional effect. L2 order-flow remains untested. |
| Unconditional ASOS warming/boundary buy-YES heuristic | Reject the unconditional heuristic. A conditional causal settlement nowcast remains open. |
| Legacy market-making +$0.0419/fill, repriced to -$0.0103/fill | No verified maker edge; fillability and queue position remain unproven. |
| Corrected H9 mixed signal: +$13.97, seven-day p=0.0198 | Inconclusive lead because it depends on uncertified Open-Meteo lineage. Observation-only result was +$8.32, p=0.1330. |
| H6 marginal EV persistence claimed confirmation | Invalid as confirmation due to leaked probabilities, wrong clocks, oracle checkpoint choices, fee/fill assumptions and row-level inference. Re-test only after a valid T-24 foundation. |
| H8 publication-latency broad falsification | Invalid as a broad falsification because duplicated forecast-hour rows created pseudo-events, bracket signs were wrong, and exits were non-executable. Native event-time study remains open. |
| Five-day adapter, panel, model and corrected evaluator | Bounded infrastructure results only. Adapter/panel mechanics passed; model statistical gate and corrected historical market coverage did not. |

## Kalshi evaluator and trading policy

### Component 4 bounded evaluator status

The V4 namespace contains real `KXHIGHLAX-26JUN18` and `KXHIGHLAX-26JUN19` event payloads plus one-minute candlesticks for all six contracts per date. The intended bounded output is:

```text
114 frozen Component 3 decision rows
x 6 real contracts
= 684 canonical candidate rows
670 rows with an executable quote in the locked window
14 explicit quote exclusions
684 rows forced to NO_TRADE_MODEL_NO_GO
```

These counts certify the bounded Component 4 market-plumbing contract, not a strategy. The final direct audit proved exact 39-attempt endpoint semantics, a one-to-one transfer manifest, byte-true raw evidence, true read-only replay, the selected candle chunk's retrieval timestamp, and deterministic clean-directory regeneration. Component 5 subsequently connected all four bounded components in two clean runs and independently rejected coordinated refreshed-hash mutations. Every row remains `NO_TRADE_MODEL_NO_GO`, so no diagnostic EV is a trading result.

### Contract clock correction

For the audited KLAX series:

```text
contractual latest trade time = 11:59 PM America/New_York
T-24 decision = contractual latest trade time - 24 hours
legacy capture decision = 11:59 PM America/Los_Angeles - 24 hours
observed legacy error = +3 hours
```

The corrected evaluator verified 147 events and 588 brackets. The old capture had **zero** events with any corrected-window coverage. Therefore no prior T-24 PnL based on those old tapes can answer the corrected policy question.

Current newer-cache reconstruction, which is not yet manifest-certified:

```text
Full collector scope:     915 / 1,086 raw artifacts
                           886 / 1,086 executable quotes
                           130 / 181 complete six-contract events

Accepted evaluator scope: 502 / 588 raw artifacts
                           493 / 588 executable quotes
                           117 / 147 complete four-bracket events
                             9 / 147 partial events
                            21 / 147 events with no corrected quotes
```

The existing manifest was created with an effective one-market limit, does not record that limit, and certifies a Jan 1 market outside the accepted 147-event surface. It therefore certifies zero target-surface rows. Complete-case evaluation of the 117 events is not allowed because missingness is strongly time-skewed and would alter the frozen denominator.

The accepted evaluator freezes a 0.07 fee-rate formula with specific upward rounding. Its arithmetic is mechanically tested, but the formula still needs an independent check against the exchange fee schedule applicable to each historical contract.

### Executable quote rule

For each frozen decision:

1. Resolve exact event and full bracket ladder from captured API metadata.
2. Compute the contractual decision timestamp from the event rule.
3. Select the first executable quote at or after the decision, bounded by the locked delay window. The accepted corrected V2 evaluator currently uses **five minutes inclusive**. A 15- or 30-minute policy would be a new locked policy and must refresh or explicitly age the weather state.
4. Never backfill with a stale pre-decision quote merely to create coverage.
5. Never select a future quote outside the locked window.
6. Use the correct side: ask to buy, bid to sell.
7. Apply the exact fee schedule and record entry delay/slippage assumptions.
8. Exclude missing, duplicated, ambiguous, crossed, or schema-invalid markets with explicit reason codes.

Waiting a few minutes for the next quote is causal if the policy explicitly waits and still uses only information available at that later execution time. It changes the policy decision timestamp and must also refresh the weather/observation feature vector at execution time or freeze it by rule and record its age.

### T-24 gate before intraday expansion

The first corrected market experiment must be a locked rerun of the simplest fixed T-24 policy. Its purpose is not to spend months tuning T-24; it is to establish whether the foundational weather probability has executable value under the correct clock.

Required outputs:

```text
candidate_trades.csv
executed_taker_trades.csv
exclusions.csv
event_level_pnl.csv
summary.json: trades, event dates, PnL, dollars/day, block CI, p-value
manifest.json: every input/program/config hash
```

Verified current executable PnL is **not yet known**. Until the corrected recapture and rerun complete, the certified answer is `$0/day`, not because zero has been proven, but because no positive value has passed the required gate.

## Intraday research sequence

Do not begin with a giant feature search against PnL. First establish calibrated weather probabilities, then test a small, locked policy family.

| Direction | Question | Inputs | Output/gate |
|---|---|---|---|
| H6: marginal EV persistence | After an accepted T-24 signal, is the same bracket still valuable at +30m, +1h, +3h, or after new data? | Frozen probability path plus executable quotes at each time | Add/hold/reduce/exit policy evaluated by event-date blocks |
| H8: model update assimilation | Does a newly available HRRR/GFS/GEFS cycle move fair value before the market fully adjusts? | Source-available forecast cycles, probability deltas, quotes before/after publication | Event study using native availability policy; old H8 test is not decisive |
| H9: observation nowcast | Do receipt-timestamped ASOS/METAR updates improve remaining-max probabilities? | Live/prospectively timestamped observations, forecast residuals, market path | Incremental OOS probability and PnL versus model-only baseline |
| H10: cross-bracket distribution | Does the full bracket distribution contain relative-value opportunities? | Monotonic exact bracket probabilities and full ladder BBO | Coherent multi-bracket candidates; no independent binary probabilities that fail to sum to one |
| H11: order flow | Does L2/trade flow predict short-horizon repricing conditional on weather value? | Prospective sequence-aware book/trade data plus frozen weather fair value | Separate microstructure overlay; no contamination of base weather model |
| Maker execution | Can passive orders realize the modeled edge? | Actual submitted orders, queue state, fills/cancels and post-fill price path | Measured fill/adverse-selection model; historical candles are insufficient |

## Statistical acceptance gates

A strategy is not accepted because a row-level test reports a small p-value. The effective sample is weather event dates, not minute bars or bracket rows.

Required gates:

- Predictions are generated strictly out of sample by event date.
- The policy, thresholds, delay, fees, and city set are locked before the final test.
- PnL is aggregated by event date before confidence intervals or permutation/bootstrap tests.
- A final geography and/or time holdout remains untouched during feature and policy search.
- Results survive realistic fee, quote-delay, missing-data, and price perturbations.
- Results are not driven by one city, month, temperature regime, or a handful of dates.
- Placebo timing and label-permutation checks do not reproduce the edge.
- Multiple hypotheses are tracked and adjusted or confirmed on a fresh holdout.
- Capacity and contract availability are reported separately from statistical edge.

## Live deployment path

```mermaid
flowchart LR
    A[Accepted historical weather model] --> B[Live source adapters]
    B --> C[Shadow probability service]
    C --> D[Read-only Kalshi scanner]
    D --> E[Shadow orders and reconciliation]
    E --> F[Prospective L2 and fill telemetry]
    F --> G[Tiny authorized live trial]
    G --> H[Risk-gated production trader]
```

Production requirements:

- Live collectors record source URL, request/receipt time, model cycle, valid time, object hash, and parser version.
- The probability service rejects stale, missing, duplicated, or lineage-mismatched inputs.
- The scanner records every candidate, non-trade reason, executable quote, fee, and model version.
- Shadow mode runs long enough to measure latency, gaps, and reconciliation against settled outcomes.
- Taker assumptions are validated before maker assumptions.
- Maker mode requires prospective order acknowledgments, queue/fill outcomes, cancellations, and adverse-selection measurements.
- Risk controls include per-event exposure, city/day correlation caps, total daily loss, stale-data kill switch, order-rate cap, position reconciliation, and an immediate manual kill switch.
- Live order placement remains blocked without explicit authorization.

## Legacy research quarantine

The repository contains a great deal of useful exploratory research. The following cannot be treated as final proof unless reproduced through the canonical path:

- Open-Meteo historical/Single Runs substitutions used as if they were exact operational publication snapshots.
- Daily-max forecast rows that erase intraday model issuance/lead structure.
- Kalshi evaluations using the old Pacific decision clock for the audited KLAX contract.
- Candle-based maker fill estimates presented as actual queue/fill probabilities.
- Random row splits, overlapping date folds, or label availability after the test decision.
- Row-level p-values that count thresholds, brackets, or intraday timestamps as independent events.
- Results joined by row order, city text alone, or an assumed station mapping.
- ACIS maxima described as authoritative Kalshi settlement labels.
- Historical archive timestamps described as original publication or receipt certification without evidence.

These artifacts can generate hypotheses and debugging fixtures. They cannot certify PnL.

`NEXT_ACTIONS.md` contains stale deployment-ready and "confirmed" language from before the later forensic audits. Keep it accessible for provenance, but use this workflow, `RESEARCH_DIRECTIONS.md`, machine validators, and later forensic reports as the current control surface.

## Ordered work plan

### Phase A: finish and normalize the data foundation

- [ ] Reconcile/final-audit HRRR temperature, GFS, and GEFS remaining retryable gaps.
- [x] Complete and audit HRRR supplemental collection; preserve 767 explicit unresolved cycles.
- [x] Complete and audit the RAP AWS-online route; preserve three explicit unresolved cycles.
- [ ] Decide whether RAP THREDDS/HAS residual coverage is worth the effort before ordering tape data.
- [ ] Normalize ASOS/LCD/METAR variables into the full observation table.
- [ ] Build authoritative revision-aware settlement labels and station-contract mapping.
- [ ] Materialize nearby-station gradients over the full training dates.
- [ ] Collect and normalize compact GOES cloud features if storage/network estimates remain acceptable.
- [ ] Treat GFS/GEFS/RAP multivariable expansion as a measured incremental task, not a prerequisite to the first full model.

### Phase B: build the full weather research tables

- [ ] Scale the accepted source adapter from five KLAX dates to all eligible cities/dates.
- [ ] Emit coverage ledgers by source, station, date, cycle, variable, and reason code.
- [ ] Build one causal panel row per station/event/decision time.
- [ ] Run independent duplicate, availability, staleness, grid, label, and determinism validators.
- [ ] Freeze a versioned gold panel and manifest before model selection.

### Phase C: weather-only model development

- [ ] Lock event-date train/calibration/test folds.
- [ ] Establish climatology, deterministic-consensus, and GEFS empirical baselines.
- [ ] Fit the minimum regularized probability model.
- [ ] Add feature families only through event-date OOS ablations.
- [ ] Calibrate, enforce monotonicity, and emit exact bracket distributions.
- [ ] Freeze OOS predictions for market-era dates before opening market data.

### Phase D: executable market evaluation

- [ ] Finish and independently validate corrected-clock event/market candle recapture.
- [ ] Materialize canonical contract and market tables.
- [ ] Rerun the fixed T-24 taker policy with fees and bounded quote delay.
- [ ] Report PnL/day, event-block confidence interval and p-value, exclusions, capacity, and robustness.
- [ ] Only after that, evaluate H6/H8/H9/H10/H11 as locked experiments.

### Phase E: prospective and production

- [ ] Run live read-only data and probability shadowing.
- [ ] Capture prospective L2, trade, decision, and fill telemetry.
- [ ] Reconcile model predictions, candidate trades, simulated orders, and settlement daily.
- [ ] Pass explicit risk and authorization gates.
- [ ] Deploy the production trading script with monitoring and kill switches.

## Definition of done

The project is done only when a fresh checkout can reproduce, from immutable inputs and locked programs:

1. Full canonical weather, observation, metadata, and authoritative label tables.
2. A causal multi-year, multi-city decision panel.
3. Frozen walk-forward probability forecasts for an untouched market-era holdout.
4. Correct contract/bracket/candle tables at executable timestamps.
5. Fee-adjusted event-level PnL with credible uncertainty and robustness results.
6. A prospective shadow/fill record consistent with the historical assumptions.
7. A risk-controlled live service whose every decision and order is auditable.

Anything short of that can be valuable progress, but it is not yet a verified positive-EV intraday trading system.

## Primary repository links

- [[RESEARCH_DIRECTIONS]]
- [[NEXT_ACTIONS]] - legacy/stale control surface; do not dispatch from its old confirmation claims
- [[reports/research/intraday_data_foundation_v1/SOURCE_MATRIX_2018]]
- [[reports/research/intraday_data_foundation_v1/DATA_AUDIT]]
- [[reports/research/data/DATA_INVENTORY_CURRENT]]
- [[reports/research/intraday_probability_source_adapter_v5/INTEGRATION_REPORT]]
- [[reports/research/intraday_probability_panel_v1/validation_result_v1.json]]
- [[reports/research/intraday_probability_model_v1/verdict.json]]
- [[reports/research/kalshi_klax_evaluator_v2_corrected/ACCEPTANCE_AUDIT]]
- [[reports/research/intraday_microstructure_forensic_audit_codex]]
