# Weather Markets Research Workflow

Last updated: 2026-08-23

This is the living source of truth for project status, pipeline order, current
work, and handoff notes. Update it whenever a step starts, finishes, changes
scope, or becomes blocked. Detailed evidence remains in versioned configs,
manifests, validators, tests, and `reports/research/`; this file links the work
together and records what should happen next.

## Operating Rules

1. Preserve raw data and source identity. Never silently substitute a station,
   forecast run, model member, revised observation, or missing value.
2. A feature is causal only when its source availability time is known and is
   no later than the decision time.
3. Keep weather probability estimation separate from market execution and PnL
   evaluation.
4. Split training and evaluation by complete event dates, never random
   intraday rows.
5. Treat old research PnL as a hypothesis unless it survives the current
   native-source, executable-price, fee, and walk-forward gates.
6. Do not weaken a validation gate to obtain a passing result. Record a truthful
   `NO-GO`, the reason, and the next useful experiment.
7. Update this document in the same commit as any material status change.

## Commit and Push Protocol

The default is to commit and push after every coherent, verified step.

- Make one focused commit for each collector, parser, feature group, validator,
  test repair, evaluation, or documentation milestone.
- Push immediately after the focused commit passes its relevant checks.
- Do not leave more than 60 minutes of active code changes uncommitted.
- Before a long-running cloud job, context switch, or risky refactor, make and
  push a checkpoint commit. A clearly labelled `WIP:` commit is preferable to
  losing work.
- Never combine unrelated changes merely to reduce the number of commits.
- Do not commit credentials, service-account keys, local virtual environments,
  caches, raw cloud downloads, or generated bulk data unless a tracked data
  contract explicitly requires the artifact.
- After every push, verify that the local branch and its upstream point to the
  same commit.

Suggested commit prefixes:

- `data:` collector, parser, checkpoint, or lineage work
- `feat:` model or feature implementation
- `fix:` defect repair
- `test:` tests or independent validation
- `research:` experiment or evaluation result
- `docs:` workflow, plan, report, or handoff update
- `WIP:` recoverable checkpoint before work continues

## Current Checkpoint

### Repository

- Branch: `codex/weather-adapter-v6-recovery`
- Remote: `origin` -> `blueblankets/kalshi_weather_agent_loops`
- Baseline before this document: `b378f0a`
- The committed repository ends at the bounded Component 3 intraday probability
  model work. Later cloud work was not fully committed from the other machine.

### Local cloud-data mirror

- Root:
  `data/external/google_cloud/kalshi-weather-research-noaa-native-20260712/`
- Canonical non-script objects downloaded: 201,745 files
- Exact local size: 13,686,309,628 bytes (13.69 GB / 12.75 GiB)
- Approximate raw bucket size before exclusions: 22.57 GB
- Excluded from the canonical mirror: checkpoints, bundles, inputs, recovery
  packages, and scripts

### Last confirmed project position

The project stopped between source collection and full-history model training:

1. A scalable intraday forecast source adapter v6 passed an April 2025,
   four-station canary with 592,320 rows and zero validation errors.
2. The canary did not become a committed full-history adapter build.
3. Source-gap recovery was then attempted in cloud jobs through 2026-08-20.
4. Several recovery and supplemental-collector programs exist only in cloud
   artifacts or the lost working copy and must be reconstructed or recovered.
5. The committed causal panel and probability model remain a five-day KLAX
   smoke test. They prove pipeline mechanics, not statistical performance or
   profitability.

### Latest known source coverage

These counts are recovery checkpoints, not final acceptance claims:

| Source | Latest known state | Remaining issue |
|---|---:|---|
| NCEI ASOS | 5,852 / 6,120 `ok` | 267 not listed, 1 invalid; gaps must remain explicit |
| Auxiliary observation bronze | 1,131 / 1,227 `ok` | 88 no-data, 8 not-listed |
| GEFS | 12,411 / 12,412 terminal | 1 pending |
| GFS | 12,371 / 12,412 terminal | 41 pending |
| HRRR temperature | 69,265 / 69,851 terminal | 586 pending |
| HRRR supplemental | 69,084 / 69,851 unique `ok` | 767 remaining; collector/config missing from Git |
| RAP | 45,964 / 45,967 terminal | 3 pending; runner/inventory tooling missing from Git |
| Geographic v2 | 48,480 jobs | 5 failed; final evaluation/source recheck unfinished |
| NBM | 19,394 sources rechecked | Evaluation failed after recheck |

## End-to-End Pipeline

```mermaid
flowchart TD
    A["0. Recover code and source state"] --> B["1. Immutable bronze sources"]
    B --> C["2. Canonical point-in-time adapter"]
    C --> D["3. Causal intraday feature panel"]
    D --> E["4. Weather-only threshold survival model"]
    E --> F["5. Calibration and date-grouped validation"]
    F --> G["6. Locked Kalshi policy evaluation"]
    G --> H["7. Prospective execution and fill gate"]
    H --> I["8. Paper trading"]
    I --> J["9. Capital deployment"]

    D --> K["High-value feature expansions"]
    K --> D
    F --> L{"All acceptance gates pass?"}
    L -- "No" --> M["Record NO-GO and next falsifiable change"]
    M --> D
    L -- "Yes" --> G
```

No later stage may certify an earlier incomplete stage. In particular, market
PnL cannot compensate for uncertain source timing, station identity, label
lineage, or model leakage.

## Stage Plan and Status

### Stage 0 — Recover the missing implementation

Status: **IN PROGRESS — highest priority**

- [x] Clone and align the GitHub repository.
- [x] Install and authenticate `gcloud`; select
  `kalshi-weather-research`.
- [x] Download the canonical non-script cloud data mirror.
- [ ] Recover or reconstruct the HRRR supplemental collector and config.
- [ ] Recover or reconstruct the adapter-v6 builder and validator.
- [ ] Recover or reconstruct forecast-source retry/remediation tooling.
- [ ] Recover or reconstruct the RAP runner and inventory summary.
- [ ] Compare recovered files with cloud program hashes and manifests.
- [ ] Add adversarial tests before accepting reconstructed programs.
- [ ] Commit and push each recovered component separately.

Exit gate: every program needed to interpret or resume the latest cloud state is
versioned, tested, and reproducibly linked to its cloud evidence.

### Stage 1 — Close source gaps and freeze bronze data

Status: **IN PROGRESS IN CLOUD; local reconciliation required**

- [ ] Classify every pending source key as `ok`, terminal source absence, or a
  retryable failure without silent imputation.
- [ ] Finish GFS, GEFS, HRRR temperature, HRRR supplemental, and RAP recovery.
- [ ] Complete geographic-v2 source-identity recheck and evaluation.
- [ ] Repair and rerun the NBM evaluation without recollecting accepted bytes.
- [ ] Reconcile NCEI ASOS source gaps and the single invalid payload.
- [ ] Archive final coverage ledgers and immutable source identities.

Exit gate: zero unresolved retryable failures, zero source-identity conflicts,
and explicit reason codes for every terminal absence.

### Stage 2 — Build the full-history point-in-time adapter

Status: **CANARY PASS; full history not built**

- [x] Prove the scalable adapter on the April 2025 four-station canary.
- [ ] Freeze the recovered v6 implementation and validator in Git.
- [ ] Build all configured stations and dates using partitioned/resumable output.
- [ ] Preserve issue, valid, assumed/observed availability, ingest, and revision
  timestamps separately.
- [ ] Validate exact source coverage, grid identity, duplicate keys, station
  mapping, time zones, and deterministic publication.
- [ ] Publish a full-history manifest and independent validation result.

Exit gate: a reproducible, independently validated adapter generation suitable
for full-history feature building.

### Stage 3 — Build the causal intraday feature panel

Status: **FIVE-DAY KLAX SMOKE PASS; scale-up required**

Existing prototype features include:

- maximum temperature observed so far and time since maximum;
- current temperature, 10/30/60-minute slope, and acceleration;
- distance from current/maximum temperature to the threshold;
- HRRR and GFS current observation-minus-forecast error;
- remaining forecast maximum;
- GEFS mean, spread, skew, quantiles, raw threshold probability, observation-
  weighted threshold probability, and effective member count;
- between-source remaining-maximum disagreement;
- solar elevation and explicit source-missingness indicators.

Next work:

- [ ] Generalize coordinates, local-day logic, and thresholds to all stations.
- [ ] Build five-minute decision rows over at least three years; five years is
  preferred.
- [ ] Replace assumed observation availability with receipt-timestamped data
  wherever possible.
- [ ] Add complete coverage accounting per station/date/decision/source.
- [ ] Keep outcomes and market data out of the weather feature table.

Exit gate: full-history, causal, deterministic feature panel with coverage and
independent validation.

### Stage 4 — Freeze the compact weather baseline

Status: **PIPELINE MECHANICS PASS; STATISTICAL NO-GO ON FIVE DAYS**

- [x] Implement a monotone threshold-survival model.
- [x] Convert survival probabilities to mutually exclusive temperature brackets
  that sum to one.
- [x] Fit preprocessing within each training fold.
- [x] Implement event-date-grouped expanding walk-forward splits.
- [x] Keep Kalshi prices out of model training.
- [ ] Retrain on the full-history panel.
- [ ] Evaluate proper scoring rules, calibration, threshold monotonicity, and
  station/month/regime stability.
- [ ] Freeze the compact baseline before adding large feature families.

Exit gate: statistically meaningful held-out dates and a calibrated baseline
that beats locked simple weather baselines without relying on market prices.

### Stage 5 — Add high-value weather features incrementally

Status: **PARTIAL PROTOTYPES AND BACKLOG**

Add one group at a time and keep it only if it improves date-grouped holdout
performance after multiple-comparison control.

#### 5A. Forecast innovations and sequential ensemble weighting

- [x] Current HRRR/GFS temperature error prototype.
- [x] Single-observation GEFS member weighting prototype.
- [ ] Innovation slope and integrated temperature error since sunrise.
- [ ] Dew point, wind, cloud, ceiling, and pressure innovations.
- [ ] Sequential member likelihood over the observed trajectory.
- [ ] Hot-tail weight, best-member peak time, and best-member dispersion.

#### 5B. Measurement and threshold state

- [x] Raw maximum-so-far and threshold-distance prototypes.
- [x] Research documentation for five-minute averaging, Celsius/Fahrenheit
  rounding, and first-published CLI behavior.
- [ ] Probabilistic official-observation operator.
- [ ] Recent one-minute boundary crossings and five-minute average crossing
  probability.
- [ ] Absorbing-state enforcement when a daily-high threshold is definitively
  exceeded.

#### 5C. Heating, trajectory, and forecast revisions

- [x] Temperature slopes, acceleration, and solar elevation prototypes.
- [x] Run-revision and forecast-path heating/cooling features exist in the
  separate rich-native research pipeline.
- [ ] Integrate causal run revisions into the intraday panel.
- [ ] Minutes until solar noon, historical peak-time residual, and remaining
  heating potential.
- [ ] Observed solar-energy deficit versus clear-sky and model expectations.

#### 5D. Ensemble shape and model-family disagreement

- [x] GEFS quantiles, skew, spread, and threshold probability prototypes.
- [x] Basic cross-source disagreement prototype.
- [ ] Density near each boundary, cluster/gap features, hot-tail support, and
  within-family versus between-family dispersion.
- [ ] Station/month/time/regime/run-hour model-family weights.

#### 5E. Coastal, spatial, and satellite nowcasting

- [ ] Freeze a versioned nearby-station graph.
- [ ] Collect and integrate nearby ASOS/MADIS observations.
- [ ] Collect LAX PORTS/NDBC coastal observations.
- [ ] Implement sustained marine-push and sea-breeze timing detectors.
- [ ] Add coast-to-inland gradients and dynamically weighted advection timing.
- [ ] Collect compact GOES crops and derive cloud fraction, edge motion,
  burnoff, incoming cloud, and forecast-cloud discrepancy.
- [ ] Add marine-layer depth and inversion proxies.

#### 5F. Analog residual model

- [ ] Define a causal trajectory-distance function.
- [ ] Retrieve analogs using forecast path, ensemble shape, innovations,
  revisions, observed prefix, cloud/wind timing, season, and solar geometry.
- [ ] Emit residual quantiles, threshold probabilities, effective sample size,
  and nearest-analog distance.
- [ ] Compare analog residual correction against the compact parametric model.

### Stage 6 — Locked market-policy evaluation

Status: **NOT READY FOR CURRENT INTRADAY MODEL**

- [ ] Freeze the weather model and its calibration before opening market data.
- [ ] Join exact contract definitions, stations, clocks, and bracket boundaries.
- [ ] Use contemporaneous executable bid/ask, depth, fees, and no-fill rules.
- [ ] Compute expected value for all mutually exclusive brackets atomically.
- [ ] Enforce conservative no-trade gates for weak edge, poor calibration,
  missing weather sources, stale data, wide spreads, or insufficient depth.
- [ ] Evaluate taker and maker policies separately.
- [ ] Use event-level/date-grouped tests, block resampling, placebos, and fee
  sensitivity.

Exit gate: positive, stable held-out value after executable prices and fees,
with no reliance on uncertified fills.

### Stage 7 — Prospective execution evidence

Status: **MISSING CONTINUOUS HISTORY**

- [ ] Run authenticated Kalshi WebSocket collection continuously.
- [ ] Store L2 snapshots/deltas, trades, sequence numbers, reconnects, exchange
  timestamps, and local receipt timestamps.
- [ ] Record submissions, acknowledgements, cancels, fills, queue evidence,
  fees, and signed 5/30-minute markouts.
- [ ] Fit an execution/fill model separately from weather probabilities.
- [ ] Require holdout-positive realized paper results before capital deployment.

Exit gate: real prospective fill and markout evidence, not candle-implied or
midpoint-imputed fills.

## Validation Checklist

Every production candidate must pass all applicable checks:

- [ ] Exact station and contract mapping
- [ ] Local-day and daylight-saving-time correctness
- [ ] Source identity and immutable raw hashes
- [ ] Issue/valid/available/received/revision timestamps preserved
- [ ] No feature available after its decision timestamp
- [ ] No outcome or market leakage into the weather model
- [ ] Complete-date walk-forward splits
- [ ] Preprocessing, feature selection, and tuning fit within training folds
- [ ] Monotone threshold probabilities and bracket sum equal to one
- [ ] Calibration evaluated on untouched dates
- [ ] Simple climatology, deterministic forecast, and compact-model baselines
- [ ] Multiple-comparison correction and block-aware uncertainty
- [ ] Shifted-date and reversed-signal placebos
- [ ] Exact executable price and fee treatment
- [ ] Maker and taker results reported separately
- [ ] Explicit no-trade behavior
- [ ] Independent validator and adversarial tests
- [ ] Deterministic or manifest-bound reproducibility

## Immediate Next Actions

Work in this order unless new evidence changes the dependency chain:

1. Recover the missing HRRR supplemental, adapter-v6, retry/remediation, and RAP
   code from cloud artifacts or reconstruct it from manifests and hashes.
2. Commit and push each recovered component with focused tests.
3. Reconcile every source collection against the latest cloud coverage.
4. Close retryable source gaps and publish final bronze coverage ledgers.
5. Run and validate the full-history v6 adapter build.
6. Scale the causal intraday panel from five KLAX days to multi-year,
   multi-station data.
7. Freeze and evaluate the compact threshold-survival baseline.
8. Add the high-value feature groups in Stage 5 one at a time.

### 2026-08-23 - Adapter-v6/source-remediation history recovery

- Status: **BLOCKED - implementation files recovered; acceptance verification is NO-GO without local evidence**
- Commit: merge `72b181a28e34eba874c51338aa19a8d2b235a623` from
  `origin/codex/t24-native-audit`; workflow update follows in a separate commit
- Scope: current main `32da658` merged non-fast-forward with recovery history
  from merge-base `97c51d0`; divergence was `4` commits on current main versus
  `60` on the recovery branch
- Changed: recovered intraday source adapter v5 configs/scripts/tests/reports;
  forecast adapter v6 modular package, configs/scripts/tests/reports;
  full-history preflight, launch bundle, validator, startup, and runner tools;
  and forecast-source remediation configs, builder, validator, tests, and
  evidence reports
- Verification: `git diff --check` passed; Python compilation passed for 47
  recovered Python files; focused pytest command using Anaconda Python with
  `--basetemp .pytest-tmp` ran 76 tests with **20 passed and 56 failed**.
  Failures are caused by absent uncommitted ACIS/raw/full-history evidence and a
  station-catalog hash mismatch; no implementation fix was made. The initial
  run without `--basetemp` additionally encountered the inaccessible default
  pytest temp root and reported 5 passed, 4 failed, and 67 errors.
- Remaining gaps: adapter-v6 and source-remediation acceptance remain
  unchecked until the required local evidence is restored and the focused
  tests pass; HRRR supplemental collector/config and RAP runner/inventory are
  not recovered; bulk cloud data remains local evidence and is not added by
  this worker
- Next action: restore the required local evidence from the separately managed
  evidence mirror, then rerun the exact focused test set before checking off
  adapter-v6 or source-remediation recovery

## Update Template

Add a dated entry below whenever a meaningful step changes state.

```text
### YYYY-MM-DD — Short milestone name

- Status: STARTED | PASS | NO-GO | BLOCKED
- Commit: <hash or pending>
- Scope: <exact stations/dates/sources>
- Changed: <programs, configs, data contracts, reports>
- Verification: <tests, validator, hashes, coverage counts>
- Remaining gaps: <explicit list>
- Next action: <single concrete dependency-aware step>
```

## Progress Log

### 2026-08-23 — Repository and cloud-data recovery checkpoint

- Status: **STARTED**
- Commit: see Git history for `docs: add living workflow and recovery plan`
- Scope: GitHub `main` plus canonical non-script objects in the research bucket
- Changed: installed/configured `gcloud`, selected the research project, cloned
  the repository, and downloaded the canonical cloud-data mirror
- Verification: Git began clean and aligned with `origin/main`; local mirror
  contains 201,745 files totaling 13,686,309,628 bytes
- Remaining gaps: newer collector/recovery/adapter programs were not committed
  from the other machine; multiple source collections still have explicit gaps
- Next action: recover and commit the missing implementation one component at a
  time, starting with the HRRR supplemental collector and its config
