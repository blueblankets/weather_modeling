# Weather Markets Research Workflow

Last updated: 2026-09-09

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

### 2026-09-09 — Operational OMO access correction and timing gate

- Status: **CORRECTION RECORDED; HISTORICAL/LIVE PARITY UNRESOLVED**
- Correction: one-minute ASOS/OMO must not be described as categorically
  unavailable in real time. The user supplied a current KLAX Wethr view with
  consecutive one-minute observations; Wethr documents real-time OMO use in
  its high/low state and specialized FAA/ASOS access, while raw OMO remains
  absent from its REST Observations API.
- Timing interpretation: the roughly three-minute lock/countdown in the free
  Wethr view is evidence of a Wethr access-tier delay, not upstream FAA/ASOS
  latency. Observation time, upstream issue time, first receipt, paid
  visibility, free visibility, parsing, and decision time are separate clocks.
- Precision interpretation: the example Fahrenheit value is an exact
  whole-Celsius conversion. Treat transmitted units/precision and the internal
  ASOS climate state as distinct until field-level parity is established.
- Backtest decision: the Page-2 `+15 minute` rule remains uncertified. It may be
  later than specialist availability, but it is not automatically leakage.
  Existing assumption-conditioned weather results remain usable within their
  stated limits; no historical executable Kalshi conclusion may rely on this
  timing.
- Required gate: prospectively compare synchronized Wethr paid/free, MADIS
  OMO/HF-METAR using the user's credentials, public METAR/SPECI/five-minute,
  and later NCEI Page-2 records. Verify value, timestamp, coverage, revisions,
  recovery insertions, and first-arrival timing separately, then align source
  receipts with Kalshi order-book sequence timestamps.
- Evidence: `reports/research/operational_omo_access_correction_v1/NOTE.md`.
- Next action: feed this correction into the in-progress source-parity and
  market-latency audit; do not freeze an observation availability rule before
  receipt evidence and sensitivity bounds exist.

### 2026-09-06 — Independent research consultation brief

- Status: **BRIEF READY; EXTERNAL RESEARCH PENDING**
- The user will run a separate Deep Research agent and relay its questions to
  the coding agent. No research agent was launched and no experiment was run.
- Prepared `reports/research/deep_research_consultation_v1/BRIEF.md` from the
  verified V5, legacy comparison, V6 source, geographic-v2, and ACIS reports.
  It distinguishes V5 the model from V6 the adapter, observed score differences
  from causal evidence, and timestamp integrity from expected accuracy gains.
- Consultation goal: rank explanations for the legacy/V5 gap and recommend a
  small sequence of experiments separating adaptation, model form, forecast
  diversity, run/horizon differences, and potential legacy timing advantages.
- Next action: answer the external research agent's evidence questions through
  the user, then review its recommendations before freezing another experiment.

### Repository

- Branch: `main`
- Remote: `origin` -> `blueblankets/kalshi_weather_agent_loops`
- Baseline before this document: `b378f0a`
- Adapter v6, full-history launch engineering, source-remediation tooling, the
  bounded market evaluator, and end-to-end integration history are recovered
  in Git. The audited recovery branch is merged into `main` through `a32251e`.
- The complete 17-file full-history evidence set is published locally at its
  ignored canonical path and verifies against the unchanged reviewed lock. The
  five-day KLAX raw sample is also repaired and ledger-bound. Bulk evidence
  remains intentionally untracked.

### Local cloud-data mirror

- Root:
  `data/external/google_cloud/kalshi-weather-research-noaa-native-20260712/`
- Canonical non-script objects downloaded: 201,745 files
- Exact local size: 13,686,309,628 bytes (13.69 GB / 12.75 GiB)
- Approximate raw bucket size before exclusions: 22.57 GB
- Excluded from the canonical mirror: checkpoints, bundles, inputs, recovery
  packages, and scripts

### Last confirmed project position

The project is now between the completed full-history forecast adapter and
full-history causal-panel construction:

1. The scalable intraday forecast adapter V6 completed all 96 months from
   2018-07 through 2026-06 and was independently verified. The exact 15,568
   data-file selection is also downloaded locally and bound to the final
   checkpoint.
2. The immutable V6 output is the canonical forecast table used by downstream
   feature engineering. It is not raw recollection and does not include the
   separately collected observations or daily outcome labels.
3. Source-remediation and full-history launch tooling are recovered. Targeted
   retries recovered 1,522 of the 1,588 non-OK family/cycle jobs. The remaining
   66 exact cycles are individually bound to reviewed source-absence evidence.
   The generation-pinned overlay is integrated and source-data readiness is
   `GO`. The dedicated restricted cloud identity and immutable runtime image
   are also verified `GO`; overall execution remains `NO-GO` only until the
   owner supplies the separate execution authorization.
4. The exact HRRR supplemental collector/config and RAP V2 runner/inventory
   toolchain are recovered from their immutable cloud bundles and hash-linked
   to the mirrored attempts. Source coverage is still incomplete.
5. The four-family five-day KLAX raw smoke sample passes independent source
   fidelity validation. Its old downstream forecast byte pin still represents
   unavailable KLAX-only supplemental provenance, so the causal panel and model
   remain a mechanics test rather than statistical or profitability evidence.

### Latest known source coverage

These counts are recovery checkpoints, not final acceptance claims:

| Source | Latest known state | Remaining issue |
|---|---:|---|
| NCEI ASOS | 5,852 / 6,120 `ok` | 267 not listed, 1 invalid; gaps must remain explicit |
| Auxiliary observation bronze | 1,131 / 1,227 `ok` | 88 no-data, 8 not-listed |
| GEFS | 18 exact gaps reviewed | 17 source-absent and 1 wrong embedded identity; accepted only by per-cycle evidence |
| GFS | All 37 targeted gaps recovered | 0 remaining |
| HRRR temperature | 742 targeted gaps recovered | 24 exact native/Zarr absences, individually evidenced |
| HRRR supplemental | 743 targeted gaps recovered | 24 exact native/Zarr absences, individually evidenced |
| RAP | 45,964 / 45,967 terminal | 3 pending; exact V2 runner/inventory recovered |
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

Status: **COMPLETE — listed implementation recovery is hash verified**

- [x] Clone and align the GitHub repository.
- [x] Install and authenticate `gcloud`; select
  `kalshi-weather-research`.
- [x] Download the canonical non-script cloud data mirror.
- [x] Recover the exact HRRR supplemental collector and config.
- [x] Recover or reconstruct the adapter-v6 builder and validator.
- [x] Recover or reconstruct forecast-source retry/remediation tooling.
- [x] Recover the exact RAP V2 runner and inventory summary.
- [x] Compare recovered files with cloud program hashes and manifests.
- [x] Add focused adversarial tests for recovered program contracts.
- [x] Commit and push each recovered component separately.

Exit gate: every program needed to interpret or resume the latest cloud state is
versioned, tested, and reproducibly linked to its cloud evidence.

### Stage 1 — Close source gaps and freeze bronze data

Status: **IN PROGRESS IN CLOUD; local reconciliation required**

- [ ] Classify every pending source key as `ok`, terminal source absence, or a
  retryable failure without silent imputation.
- [x] Finish the required V6 GFS, GEFS, HRRR-temperature, and
  HRRR-supplemental recovery or bind each terminal absence to exact-cycle
  evidence.
- [ ] Finish the separately deferred RAP recovery (3 pending cycles).
- [ ] Complete geographic-v2 source-identity recheck and evaluation.
- [ ] Repair and rerun the NBM evaluation without recollecting accepted bytes.
- [ ] Reconcile NCEI ASOS source gaps and the single invalid payload.
- [ ] Archive final coverage ledgers and immutable source identities.

Exit gate: zero unresolved retryable failures, zero source-identity conflicts,
and explicit reason codes for every terminal absence.

### Stage 2 — Build the full-history point-in-time adapter

Status: **COMPLETE — 96-MONTH BUILD INDEPENDENTLY VERIFIED**

- [x] Prove the scalable adapter on the April 2025 four-station canary.
- [x] Freeze the recovered v6 implementation and validator in Git.
- [x] Build all configured stations and dates using partitioned/resumable output.
- [x] Preserve issue, valid, assumed/observed availability, ingest, and revision
  timestamps separately.
- [x] Validate exact source coverage, grid identity, duplicate keys, station
  mapping, time zones, and deterministic publication.
- [x] Publish a full-history manifest and independent validation result.

Exit gate: a reproducible, independently validated adapter generation suitable
for full-history feature building.

### Stage 3 — Build the causal intraday feature panel

Status: **EIGHT-STATION TEN-MONTH QC PANELS AND TRAINING VIEWS PASS**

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

- [x] Assemble the bounded KLAX V6 forecast source without recollection:
  1,490,672 rows from 76 checkpoint-selected shards, deterministic across two
  builds, with the real final event date constrained to 2026-06-29.
- [x] Audit the recovered NCEI ASOS bronze collection over the V6 window:
  5,760 unique station/product/month keys, with 5,532 `ok`, 227 explicit
  source-not-listed keys, one invalid payload, and zero unresolved keys.
- [x] Normalize the accepted observation bytes into a canonical point-in-time
  table with product and source identity retained for the bounded KLAX pilot.
- [x] Prove recorded-byte Page-2 normalization on the bounded KLAX 2025-09
  through 2026-06 overlap: 267,498 canonical temperature rows, deterministic
  across two clean builds, with malformed/missing/conflicting source records
  accounted for explicitly.
- [x] Collect the full-history daily maximum-temperature outcome table for all
  20 exact stations, 2018-07 through 2026-06: 58,424 valid values and 16 explicit
  missing station-dates. Normalization and as-of label contracts remain separate.
- [x] Normalize and bind all 303 daily outcomes in the bounded KLAX overlap;
  preserve them as non-authoritative ACIS research proxies with DST-aware
  assumed availability.
- [x] Build and independently validate the first real V2 causal panel: 51,642
  rows over 302 KLAX dates, 57 local decision times, and three thresholds;
  the LCD-bound generation reproduces SHA-256 `37cc50aba1ab...`.
- [x] Add a locked Page-2 -> five-minute temperature fallback policy. It adds
  445 source-identified rows and recovers 117 decision states, reducing
  missing fresh observations from 5,227 to 5,110.
- [x] Exclude Page-1 from temperature fallback: the official DSI-6405 contract
  contains visibility and wind, but no temperature element.
- [x] Add an exact-station, ledger-bound NCEI LCD hourly fallback. It adds 3,329
  rows and recovers 5,076 of the remaining 5,110 decision states. The
  271,272-row output reproduces SHA-256 `a3f4a636465a...` across two builds.
- [x] Handle the remaining 34 missing fresh-observation decisions with a
  declared complete-decision-group training policy; never interpolate them
  silently. LCD availability remains a conservative 60-minute assumption,
  not a receipt-timestamped certification.
- [x] Materialize and independently validate a one-row-per-decision training
  view. It retains 17,180 of 17,214 decisions across all 302 dates, excludes
  the 34 missing-observation states as whole groups, and reproduces SHA-256
  `47bc793df2b2...` across two builds.
- [x] Add a frozen, decision-time-causal isolated-spike guard and rebuild all
  eight bounded panels. All 8 validators pass; the correction changes at least
  one feature in 736 of 137,712 decision states (0.534%) while leaving raw
  observations, forecasts, and labels untouched.
- [x] Regenerate and independently validate all eight training views from the
  corrected panels.
- [ ] Generalize coordinates, local-day logic, and thresholds to all stations.
- [ ] Build five-minute decision rows over at least three years; five years is
  preferred.
- [ ] Replace assumed observation availability with receipt-timestamped data
  wherever possible.
- [x] Add complete coverage accounting for the bounded KLAX pilot by
  date/decision/source; repeat this gate when station scope expands.
- [x] Keep outcomes and market data outside the weather feature allowlist;
  labels are carried only as explicitly identified targets and metadata.
- [x] Audit the bound observation-stream daily maximum against the ACIS proxy
  across eight stations. On 1,068 fully covered, spike-screened station-days,
  mean absolute difference is 0.526 F and mean signed difference is +0.418 F.
  Eight isolated raw Page-2 spikes are now handled by the validated causal
  feature guard without altering source bytes.
- [x] Audit 6,912 captured Kalshi contract records across eight series against
  their exact rules and the bound ACIS proxy. All bracket results reproduce
  with strict Greater semantics, but one of 1,132 comparable events proves
  ACIS is not an exact payout-label substitute: KLAX 2026-01-04 paid 63 F
  before a later CLILAX correction/ACIS value of 62 F.
- [x] Materialize and independently validate a dual-target label layer over all
  2,424 station-dates. It retains 1,132 exact Kalshi payouts, preserves 20
  captured missing expirations and 1,272 uncaptured dates as missing, and keeps
  the ACIS weather proxy explicitly non-authoritative.

Exit gate: full-history, causal, deterministic feature panel with coverage and
independent validation.

### Stage 4 — Freeze the compact weather baseline

Status: **V5 LOCATION + CONDITIONAL WIDTH RETROSPECTIVE GATES PASS; CONFIRMATION REQUIRED**

- [x] Implement a monotone threshold-survival model.
- [x] Convert survival probabilities to mutually exclusive temperature brackets
  that sum to one.
- [x] Fit preprocessing within each training fold.
- [x] Implement event-date-grouped expanding walk-forward splits.
- [x] Keep Kalshi prices out of model training.
- [ ] Retrain on the full-history panel.
- [x] Fit and independently validate the first V2 KLAX walk-forward baseline
  on the accepted 302-date training view. Across 150 once-only held-out dates,
  calibrated Brier is 0.0904 versus 0.1604 for training-fold climatology; the
  date-block 95% interval for the difference is [-0.0898, -0.0512].
- [ ] Evaluate proper scoring rules, calibration, threshold monotonicity, and
  station/month/regime stability.
- [x] Audit the first V2 baseline by threshold, fold, month, and local decision
  band. All 17 point estimates beat climatology; 15 of 16 eligible date-block
  intervals are below zero. The 65 F interval crosses zero and remains
  non-definitive.
- [ ] Freeze the compact baseline before adding large feature families.
- [x] Run predeclared same-fold feature-family diagnostics. The 17-feature
  no-slope/no-HRRR-supplemental variant nearly matches the full model (0.09069
  versus 0.09035 Brier), but must be tested on untouched data before selection.
- [x] Predeclare a market-alignable dense-distribution V3 experiment over the
  one-degree 40-110 F survival grid. Seasonal climatology is not a selection
  gate; the corrected date-weighted climatology remains a sanity reference.
- [x] Fit and independently validate dense fixed-width and conditional-width
  models on the unchanged V2 KLAX folds, using CRPS as the primary score. The
  conditional model improves from 2.8570 to 2.7691 F CRPS with a date-block
  95% interval of [-0.1067, -0.0694] F for its difference from fixed width.
- [x] Test V3 without refitting its architecture on KATL, KAUS, and KSEA. The
  conditional-width model loses to fixed width at every station; pooled
  equal-station difference is +0.3268 F CRPS with 95% interval
  [+0.2844, +0.3709], so V3 is rejected rather than frozen.
- [x] Predeclare and run consensus-centered V4 on KLAX, KATL, KAUS, and KSEA.
  Across 420 held-out station-dates it improves equal-station CRPS by 1.9715 F
  versus deterministic consensus and 0.9424 F versus an unadjusted consensus
  distribution; both uncertainty intervals are wholly favorable and every
  station passes the non-degradation gate.
- [x] Run the frozen V4 method once on reserved KBOS, KDEN, KMSY, and KPHX.
  Across 420 held-out station-dates it improves equal-station CRPS by 2.1653 F
  versus deterministic remaining maximum and 1.0390 F versus its unadjusted
  probabilistic version; all station intervals are favorable.
- [x] Audit V4 against the stronger causal operator-aware baseline centered on
  `max(max_temp_so_far_f, consensus_remaining_max_f)` before promotion. This
  supplemental audit rejects V4: pooled difference versus the probabilistic
  baseline is +0.4715 F CRPS with 95% interval [+0.3288, +0.6365].
- [x] Rerun the frozen V4 and stronger comparator after observation QC. V4
  remains rejected at +0.4718 F CRPS [0.3290, 0.6370]; its predictions are
  byte-identical and the QC correction changes the gap by only +0.0003 F.
- [x] Predeclare V5 around the mandatory operator-aware base. The candidate
  learns a date-weighted, station-specific weather residual and retains an
  absorbing maximum-so-far floor; its method, features, folds, tuning grid,
  gate, and limitations are frozen before execution.
- [x] Run and independently validate the predeclared V5 retrospective gate. On
  44,367 held-out decisions across 840 station-dates, V5 improves equal-station
  CRPS by 0.3390 F versus the strong operator-aware probabilistic baseline,
  with 95% interval [-0.3730, -0.3057]. All eight station point estimates
  improve; seven station intervals are wholly favorable.
- [x] Freeze the V5 conditional-width experiment before execution. It keeps
  every parent V5 location fixed, fits only six causal width features, and adds
  an all-station leave-one-out influence requirement to the advancement gate.
- [x] Run and independently validate the conditional-width gate. It improves
  equal-station CRPS by 0.01620 F (1.64%) with interval
  [-0.02131, -0.01120], improves seven station point estimates, and remains
  favorable after removing any one station.
- [x] Compare V5 against the retained 120-day five-model rolling ridge on a
  strict matched 05:00-local sample. The old ridge is numerically much better:
  0.8229 F versus 1.2174 F CRPS and 1.0513 F versus 1.6238 F center MAE across
  647 station-dates; all six stations favor it and the CRPS-difference interval
  is wholly unfavorable to V5. This is not an accepted causal benchmark: the
  four global-model inputs came from a target-date historical archive backfill
  with no retained run/availability identity, and the existing leakage audit
  classifies that legacy corpus as 100% temporally unverifiable.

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
- [x] Quantify observation-stream versus ACIS operator disagreement with civil
  day coverage and raw-spike diagnostics; preserve ACIS as a proxy rather than
  silently equating the operators.
- [ ] Probabilistic official-observation operator.
- [x] Separate the revision-pinned NWS weather target from the immutable Kalshi
  payout target; never replace a historical payout with a later correction.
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

1. Use the independently validated full-history daily outcomes (58,424 valid,
   16 explicit missing) to expand observation/label/panel construction. Freeze
   normalization and label availability/revision limitations before training;
   reuse the immutable V6 forecast table rather than regenerating it.
2. First audit the separate geographic-v2 HRRR/GFS source certificates and
   qualify complete-day 05:00 candidate trajectories before choosing the rolling
   experiment's inputs. Geographic v2 retains recorded GRIB/index Last-Modified
   times; the NO-GO from the eight V6-derived views must not be generalized to
   that collection. The assumption-conditioned rolling draft is deferred and
   unexecuted. The eight V6 views have 1,949
   exact 05:00 decisions, but every forecast uses assumed availability and
   1,722 selected HRRR runs end before the last local hour. Strict causal
   baseline readiness is NO-GO. A separately predeclared conditional engineering
   comparison may use the bounded window with these limitations explicit.
   Hold HRRR/GFS/GEFS families constant for expanding versus 120-calendar-day
   fits before architecture/prior ablations; never use the old target-date
   archive as causal evidence. See `causal_rolling_source_readiness_v1/REPORT.md`.
3. Confirm the frozen V5 location plus conditional-width candidate on later or
   otherwise locked dates, including explicit KPHX and KMSY reporting.
4. Replace the ACIS weather proxy with revision/as-of-pinned NWS CLI history
   when the exact archive collector is ready; keep captured Kalshi payouts
   immutable and separate.
5. Finish the three deferred RAP cycles and remaining bronze observation
   coverage work without weakening exact identity checks.
6. Open contemporaneous Kalshi data only after the weather model and settlement
   operator are frozen, then compare proper scores and executable value.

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

### 2026-09-06 — Geographic-v2 timestamp evidence takes priority

- Status: **SOURCE QUALIFICATION STARTED; MODEL DRAFT DEFERRED**
- Correction: the source-readiness audit correctly identified assumed timing
  in V6 views, but did not inspect geographic rich native v2's separately
  recorded source certificates. Its NOAA collector retains GRIB/index
  Last-Modified, ETags, payload hashes, and complete-day trajectories. A mirrored
  KLAX GFS example has 2025-08-31 source timestamps and a 2026-07-29 retrieval
  timestamp, demonstrating these fields are distinct recorded evidence.
- Scope: one exact 20260730T072558Z geographic-v2 mirrored attempt; verify its
  manifest and local source evidence, qualify the eight research stations at
  05:00 using recorded source availability plus 15 minutes. Preserve its global
  dataset_complete=false and 5/48,480 incomplete-job residue.
- Handoff loop: Luna Max implements and executes the frozen source task; lead
  waits, audits, fixes local errors, and integrates the result before reporting.
- Next action: finish `geographic_v2_timestamp_readiness_v1/TASK.md`; do not run
  the deferred three-family model draft or silently replace V6 data.

### 2026-09-06 — Geographic-v2 timestamp readiness audit completed

- Status: **INTEGRITY PASS FOR SOURCE SUBSET; FULL EXPERIMENT NO-GO**
- Commits: implementation `07661ab`, `5d9a93d`, `16268af`, `744922b`;
  results `893d538`, `cc1ada7`
- Scope: one exact mirrored geographic-v2 attempt; eight stations, 303 dates,
  HRRR/GFS, four declared candidate cycles, and independent 05:00-local
  selection with a 15-minute whole-trajectory source-availability margin
- Verification: all 42 manifest files hash-match; 48,528 summary rows contain
  48,475 complete and 53 explicit error rows; 12,120 coverage rows reconcile;
  465,360 target snapshot rows validate; 4,848 / 4,848 full-day candidates
  selected; 116,352 selected source rows emitted; 9 focused tests pass; V6
  join is 1,949 decisions / 7,796 four-family rows with 3,898 HRRR/GFS joins
- Evidence: `reports/research/geographic_v2_timestamp_readiness_v1/REPORT.md`,
  `validation.json`, `manifest.json`, and `HANDOFF.md`; source manifest SHA
  `f765ab159e2a47362345232a543d75e961af334c0548fae8c57cf4fb6ca718ab`
- Limits: `dataset_complete=false` and 5 unresolved summary keys remain; the
  fresh live NOAA re-HEAD is unsatisfied offline; metadata Last-Modified is not
  contemporaneous receipt proof; HRRR/GFS evidence makes no GEFS claim and no
  model, market, or evaluator was run
- Remote: exact push to `origin/main` was attempted and rejected by automatic
  review as a high-impact default-branch publication; read-only destination and
  payload proof was recorded, with no workaround
- Next action: root independently audits and publishes the focused commits when
  the authorized remote path is available; do not launch the deferred model
  experiment from this source audit alone.

### 2026-09-06 — Lead geographic-v2 audit repair

- Status: **LEAD AUDIT PASS FOR OFFLINE SOURCE CHARACTERIZATION**
- Independent reconstruction agrees on all 4,848 selected runs, maxima,
  availability timestamps, and hour counts from 116,352 original source rows.
- Local repair: `utc_day_end` must be next local midnight, exclusive, rather
  than the last hourly valid timestamp. Added regression checks for 23-, 24-,
  and 25-hour days. Corrected the handoff snapshot count to 465,360; the
  machine validation already had this correct value.
- Process deviation: Luna committed implementation before execution but its
  required pre-execution push was rejected. Source characterization proceeded
  locally; no model evaluation occurred. Lead pushed the repaired code as
  `1d08125` before regenerating evidence, then verified all 4,848 daily rows
  and 116,352 original source-row identities. Candidate ledger and hourly
  evidence are unchanged; 12 focused tests and Ruff pass. See the report's
  `AUDIT.md` for acceptance, repairs, process deviation, and remaining gates.
- Next action: separately freeze model inputs and resolve applicable source
  recheck/completeness gates before scoring. Timestamp coverage alone does not
  explain earlier model performance; no model was fitted or evaluated here.

### 2026-09-06 — Rolling versus expanding daily ridge draft deferred

- Status: **DRAFT ONLY — DEFERRED BEFORE COMMIT/IMPLEMENTATION/TEST RESULTS**
- Scope: same three exact 05:00 HRRR/GFS/GEFS predictors and eight existing
  pinned station views; 120-calendar-day versus expanding direct ridge fits;
  test dates 2026-02-15 through 2026-06-29 with 30-day calibration and two
  separate two-day embargoes. Primary: equal-station analytic logistic CRPS
  difference; common seven-calendar-day block bootstrap and frozen advance gate.
- Decision: the proposed conditional comparison is deferred while separately
  collected geographic-v2 timing evidence is audited. No results were generated.
- Handoff: one Luna Max worker implements, tests, commits/pushes before scoring,
  executes, and separately commits results. Lead waits, independently audits,
  repairs local errors, and reports only after integration and remote checks.
- Next action: complete that handoff/audit loop without changing the frozen design.
- Evidence: `reports/research/rolling_daily_high_adaptation_v1/PREDECLARATION.md`.

### 2026-09-06 — Full-history ACIS collection completed and audited

- Status: **PASS FOR COLLECTION; NON-AUTHORITATIVE WEATHER PROXY**
- Scope: 180/180 exact-station requests, 20 stations, 2018-07-01 through
  2026-06-30, 58,440 station-date rows. Valid: 58,424; explicit source-missing:
  16 (KHOU 2, KLAX 2, KMDW 1, KSFO 11); unreturned dates: 0. No imputation.
- Work: bounded Luna worker executed the frozen collector and independently
  validated request, station/coordinate, raw/evidence, row, and output identities.
  Lead independently reconstructed every station CSV row directly from raw
  JSON, including numeric values, missing statuses, hashes, and retrieval times.
- Verification: all eight collector tests pass; independent validation and
  lead 58,440-row reconstruction pass. Manifest SHA-256 is
  `820e3c77032616119cdcfd51b4cbe91cf77ec0239cab3d9c423f11e59924f140`;
  evidence SHA-256 is
  `612929c6eb8cce9b588baeb53862028484df0a327032eb59fc9e527bd12ee17e`.
- Storage: raw responses and station tables remain local/ignored in
  `data/external/intraday_daily_outcomes_full_history_v1`; report, validation,
  and manifest are versioned. No cloud publication or paid compute was used.
- Limits: current retrieved ACIS values may include revisions. Retrieval times
  are not historical label availability; no settlement, causal model, or
  profitability claim is made, and existing bounded labels were not replaced.
- Next action: freeze daily forecast input/timing contracts for the rolling
  baseline while preparing full-history observation and outcome normalization.
- Evidence: `reports/research/intraday_daily_outcomes_full_history_v1/REPORT.md`.

### 2026-09-06 — Exact 05:00 rolling-source audit completed

- Status: **INTEGRITY PASS; STRICT HISTORICAL AVAILABILITY NO-GO**
- Scope: eight pinned QC views and their bound panels/forecast assemblies;
  11,925,376 forecast rows, 1,949 retained 05:00 station-dates, and 467 excluded
  05:00 states. All three temperature families are present on 1,945 dates.
- Result: all 7,788 selected nonmissing family/decision records meet assumed
  availability cutoffs, but none certifies historical publication timing.
  Eight family selections are explicitly missing. Selected HRRR horizons end
  before the final local hour on 1,722 decisions. No model results calculated.
- Verification: source byte pins and exact panel/view feature joins pass;
  six focused tests and Ruff pass; independent ledger aggregation reproduces
  coverage, timing counts, and horizon counts.
- Interpretation: source-bound conditional engineering is feasible without
  waiting for full-history labels; strict causal claims require more timing
  evidence. Record forecast horizons explicitly before daily-high modeling.
- Next action: freeze the daily input contract and assess publication evidence;
  finish the independently delegated frozen outcome collection separately.
- Evidence: `reports/research/causal_rolling_source_readiness_v1/REPORT.md`.

### 2026-09-06 — Rolling-baseline source readiness and outcome collection

- Status: **STARTED — SOURCE AUDIT BEFORE MODEL PREDECLARATION**
- Starting checkout: clean `main` at `be9c396`; live remote confirms the same
  commit. No prior full-history ACIS output directory exists locally.
- Scope: assess the eight existing QC training views at exactly 05:00 local,
  tracing forecast run and availability identity through their bound panels;
  independently execute the already frozen 20-station ACIS collection.
- Decision: source readiness precedes choosing the rolling-model experiment.
  Existing panel manifests explicitly use assumed forecast availability, so
  exact run identity alone must not be described as observed publication proof.
  No model fitting, test scoring, or legacy archive substitution is authorized
  by this source audit. Full-history outcomes need not block bounded readiness.
- Next action: finish source/coverage audit and collect/validate the frozen
  outcome surface; then specify the smallest defensible model comparison.
- Continuation: one-time wakeup scheduled in this task for 2026-09-06 at
  03:00 America/Chicago, resuming from the latest committed checkpoint.

### 2026-09-06 — V5 versus legacy rolling-ridge comparison

- Status: **NUMERICAL LOSS; LEGACY COMPARATOR CAUSAL NO-GO**
- Scope: strict 05:00-local matched evaluation on 647 held-out station-dates
  across KATL, KBOS, KDEN, KLAX, KPHX, and KSEA; 41 otherwise overlapping days
  without a 05:00 V5 row were not replaced with later forecasts
- Result: V5 conditional-width CRPS 1.2174 F versus probabilized legacy ridge
  0.8229 F, difference +0.3946 F with station-stratified date-bootstrap 95%
  interval [+0.2855, +0.4963]. V5 center MAE is 1.6238 F versus 1.0513 F.
  Every station favors the old ridge on both scores.
- Method: preserved the rolling-ridge centers; selected only a logistic width
  on each station-fold's earlier 30 calibration dates; exact labels agree on
  all matched rows; no market prices, payouts, PnL, or test-label tuning used
- Audit: the old ridge's GFS/ICON/GEM/ECMWF inputs were backfilled from a
  target-date historical archive endpoint without model-init or availability
  identities. Existing audit evidence marks the relevant legacy corpus 100%
  temporally unverifiable. The numerical loss is a strong feature hypothesis,
  not proof that a tradable 05:00 forecast beat V5.
- Verification: four focused tests pass; a separate reconstruction from the
  emitted matched rows reproduces all station and equal-station headline
  scores exactly; deterministic input hashes and legacy residual identities
  pass
- Next action: after full-history daily labels are ready, reconstruct the
  rolling multi-model prior from exact V6 point-in-time inputs and test whether
  its information improves V5 on a genuinely causal matched sample.

### 2026-09-05 — Full-history daily outcome collection frozen

- Status: **PREDECLARED — COLLECTION NOT YET RUN**
- Scope: 20 stations, 2018-07-01 through 2026-06-30, 58,440 station-dates
- Collection shape: 180 resumable station-year ACIS requests with exact ICAO,
  coordinate, raw-byte, and request-body identity checks
- Missingness: missing and unreturned values remain explicit; no observation,
  neighboring-date, or cross-station imputation
- Guardrail: ACIS remains a non-authoritative weather proxy and cannot replace
  exact Kalshi payout or revision/as-of-pinned NWS CLI labels
- Next action: implement, test, and run the frozen collection, then validate its
  raw evidence and coverage before panel construction
- Evidence:
  `reports/research/intraday_daily_outcomes_full_history_v1/COLLECTION_PLAN.md`

### 2026-09-05 — Conditional uncertainty width clears its frozen gate

- Status: **PASS — ENGINEERING CANDIDATE, NOT PROMOTED**
- Scope: the same 44,367 V5 held-out decisions and 840 station-dates; every V5
  location and fixed-width probability remained frozen
- Result: conditional-minus-fixed equal-station CRPS is -0.01620 F (1.64%)
  with interval [-0.02131, -0.01120]; seven station point estimates improve
- Influence: KPHX is +0.00106 F with an interval crossing zero; removing any
  station leaves the pooled point estimate favorable
- Time bands: favorable early, midday, and late; the gain is smallest midday
- Verification: independent reconstruction confirms every fit, calibration
  selection, row-specific scale, probability vector, score, bootstrap, and
  gate; 15 focused tests pass; a second full run is byte-deterministic
- Guardrails: no parent-location changes and no market prices or payouts used
- Next action: build the full-history observation/label/panel layer around the
  immutable V6 forecast table, then run a locked confirmation
- Evidence:
  `reports/research/intraday_probability_model_v5_conditional_width/REPORT.md`

### 2026-09-05 — V5 conditional-width extension frozen before execution

- Status: **PREDECLARED — NOT YET RUN**
- Scope: the same parent V5 folds and rows; parent locations and fixed-width
  probabilities are immutable
- Candidate: date-weighted log-linear logistic scale using local-time progress,
  remaining headroom, GEFS spread, model disagreement, source missingness, and
  absolute frozen V5 correction
- Selection: training-only log-absolute-error ridge fitting; four L2 choices
  and one multiplicative scale grid selected only on calibration-date CRPS
- Gate: favorable pooled interval, at least six station point improvements, no
  clearly adverse station, and favorable point estimate after removing any one
  station
- Evidence:
  `reports/research/intraday_probability_model_v5_conditional_width/PREDECLARATION.md`

### 2026-09-05 — Exact-payout sensitivity leaves V5 pooled result unchanged

- Status: **NO OBSERVED LABEL EFFECT — NARROW CAPTURED SUBSET CLAIM**
- Scope: 41,299 frozen V5 decisions on 778 station-dates with exact captured
  Kalshi payouts; 93.1% of all held-out V5 decisions
- Result: every exact payout in the represented held-out subset equals its ACIS
  proxy, so the label-choice effect is exactly 0.00000 F; V5 still improves
  pooled equal-station CRPS by 0.30339 F with interval [-0.34346, -0.26215]
- Important limit: the known KLAX 2026-01-04 revision mismatch predates V5's
  held-out period, so this is not evidence that revisions are irrelevant
- Selection warning: KMSY is adverse by 0.06630 F on its 49 captured dates even
  though its full held-out point estimate is favorable; this is a capture-date
  composition effect, not a payout-label effect
- Guardrails: frozen probabilities only; no refit, recalibration, payout
  imputation, threshold selection, or market prices
- Evidence:
  `reports/research/intraday_probability_model_v5_payout_sensitivity/REPORT.md`

### 2026-09-05 — V5 clears the strong retrospective weather gate

- Status: **PASS — ENGINEERING CANDIDATE, NOT PROMOTED**
- Scope: 44,367 held-out decisions, 840 station-dates, eight corrected
  training views, 28 chronological walk-forward folds
- Result: equal-station V5-minus-operator CRPS is -0.33897 F with
  station-stratified date-bootstrap interval [-0.37300, -0.30571]; all eight
  station point estimates improve and no station is clearly degraded
- Station caveat: seven station intervals are wholly favorable; KMSY's point
  estimate is favorable but its interval crosses zero. KPHX contributes the
  largest improvement and should receive explicit robustness diagnostics.
- Verification: independent validator reconstructs every held-out key,
  operator location, probability vector, daily/station/pooled score, bootstrap,
  and gate; 13 focused trainer/validator tests pass; a second complete run
  reproduces prediction, fold, metric, and model-manifest hashes byte-exact
- Guardrails: exact Kalshi payouts and all market prices were excluded from fit
  and tuning; the ACIS target remains a weather proxy; this previously inspected
  period cannot alone promote V5
- Next action: run the frozen-prediction exact-payout sensitivity diagnostic,
  then predeclare conditional uncertainty width
- Evidence:
  `reports/research/intraday_probability_model_v5_operator_residual/REPORT.md`

### 2026-09-05 — V5 operator-residual experiment frozen

- Status: **PREDECLARED — NOT YET RUN**
- Scope: corrected eight-station training views; weather-only residual model
  centered on `max(max_temp_so_far_f, consensus_remaining_max_f)`
- Changed: froze exact inputs, 21 causal/derived features, date-equal training
  weights, train-only preprocessing, ridge/scale grids, folds, embargo,
  absorbing-state projection, bootstrap, and the three-part advance gate
- Implementation checkpoint: the frozen trainer is implemented; 6 focused
  weighting, preprocessing, absorbing-floor, clipping, monotonicity, and
  date-aggregation tests pass. No V5 training result has been generated yet.
- Guardrails: no market price/result/payout may enter fitting or tuning; the
  exact payout layer remains sealed until predictions are frozen; this already
  inspected window cannot by itself promote the model
- Deferred: conditional uncertainty width is a separate experiment and is not
  attempted unless the residual-location candidate first clears its gate
- Next action: implement the trainer and independent validator exactly from the
  frozen config, then run once
- Evidence:
  `reports/research/intraday_probability_model_v5_operator_residual/PREDECLARATION.md`

### 2026-09-05 — Dual weather/payout target layer

- Status: **PASS — TARGET ROLES SEPARATED**
- Scope: eight stations, 303 dates, bound ACIS proxy labels, and 6,912 captured
  market records
- Result: deterministic 2,424-row layer with 1,132 exact Kalshi payouts, 20
  captured missing payouts, and 1,272 station-dates without a captured event;
  the KLAX 2026-01-04 62 F versus 63 F disagreement remains explicit
- Identity: output is 72,279 bytes with SHA-256 `950fbfa7...`; every weather
  source and market-record set remains hash-bound
- Verification: independent source reconstruction `PASS`; 9 focused tests
  pass; missing market payouts cannot be filled from ACIS and captured payouts
  cannot be replaced by the proxy
- Next action: predeclare V5 around the operator-aware base center, then run it
  without changing its method after seeing evaluation results
- Evidence: `reports/research/intraday_dual_target_labels_v1/REPORT.md`

### 2026-09-05 — Exact settlement rules and label-version audit

- Status: **NO-GO FOR ACIS AS AN EXACT PAYOUT LABEL**
- Scope: 6,912 captured market records, 1,152 station-date events, eight
  high-temperature series, corrected eight-station ACIS proxy labels, and the
  archived CLILAX revision timeline for 2026-01-04
- Result: all recorded market outcomes reproduce under Less `< cap`, Between
  `floor <= T <= cap`, and Greater `> floor`; every settled event has one
  winner. Of 1,132 market/ACIS comparisons, 1,131 match and one does not.
- Revision finding: KLAX 2026-01-04 paid 63 F, matching the overnight CLILAX;
  a later corrected CLILAX transmission and ACIS report 62 F. The three exact
  archive responses are bound by product ID, byte count, and SHA-256.
- Rule coverage: all eight primary rules uniquely name the daily climate
  product and settlement location. Five series also capture explicit CLI/WFO
  links and latest-version wording; KAUS, KDEN, and KLAX do not, so revision
  policy is not silently copied between series.
- Verification: the end-to-end audit returns
  `NO_GO_PROXY_LABEL_MISMATCH`; 8 focused parsing/boundary tests pass; all
  6,912 nested market hashes and outcomes validate; `git diff --check` passes
- Correction: replaced the repository's obsolete inclusive-Greater/overlap
  description with the captured strict-Greater rule.
- Next action: materialize the dual-target label layer, then predeclare V5 with
  the operator-aware center as its mandatory base predictor.
- Evidence:
  `reports/research/intraday_kalshi_settlement_rule_audit_v1/REPORT.md`

### 2026-09-05 — Observation-QC V4 benchmark rerun

- Status: **NO-GO V4 — EARLIER REJECTION CONFIRMED**
- Scope: unchanged V4 method and walk-forward folds on corrected KBOS, KDEN,
  KMSY, and KPHX training-view identities
- Result: V4 is worse than the operator-aware probabilistic baseline by
  +0.47184 F CRPS with station-stratified 95% interval [+0.32902, +0.63704];
  its +0.01535 F difference from the deterministic operator baseline remains
  non-definitive with interval [-0.15199, +0.19766]
- Correction impact: V4 prediction bytes are identical to the pre-QC run
  (`634bc526...`) because V4 uses consensus forecast only. The corrected
  maximum-so-far comparator changes the pooled probabilistic gap by just
  +0.000325 F and the deterministic gap by +0.001985 F; the decision remains
  unchanged
- Verification: the independent validator reconstructed 21,464 held-out rows
  and 1,523,944 probabilities per model; two complete reruns reproduce operator
  audit SHA-256
  `74096f13808628c2f663f742e87f8070f84a108fa3777e3662b58ebbd780a52c`
- Guardrail: the trainer's legacy reserved gate still passes against its frozen
  weaker references, but that result is superseded by this stronger causal
  comparator audit; do not advance V4
- Next action: bind exact Kalshi settlement observation rules before selecting
  or evaluating the next model candidate
- Evidence:
  `reports/research/intraday_probability_model_v4_consensus/reserved_observation_qc_v1/REPORT.md`

### 2026-09-05 — Corrected eight-station training views

- Status: **PASS — READY FOR UNCHANGED BENCHMARK RERUN**
- Scope: eight observation-QC panels over 2025-09-01 through 2026-06-29
- Result: 111,577 of 137,712 complete decision groups retained; 26,135 groups
  excluded by the existing missing-observation policy; total compressed view
  size is 3,597,760 bytes
- Changed: only the upstream panel identities and output namespace changed;
  decision keys, thresholds, feature allowlist, target contract, and complete-
  group exclusion policy remain identical to their frozen station configs
- Verification: all eight views pass independent row-by-row reconstruction;
  two complete builds produce identical index SHA-256
  `d9057c3842724a86f20defaf7a89b2becaaaba6e1a545ab4f076cc5f3fa1caf2`
- Guardrail: this proves deterministic training-input construction only; it is
  not a model-performance, settlement, or market claim
- Next action: rerun the unchanged operator-aware probabilistic benchmark on
  the exact corrected view identities
- Evidence:
  `reports/research/intraday_probability_training_view_observation_qc_v1/REPORT.md`

### 2026-09-05 — Eight-station causal observation-QC panel rebuild

- Status: **PASS — CORRECTED PANELS READY FOR TRAINING-VIEW CONSTRUCTION**
- Scope: KLAX, KATL, KAUS, KSEA, KBOS, KDEN, KMSY, and KPHX over 302 dates
  from 2025-09-01 through 2026-06-29; 137,712 decision states and 413,136
  threshold rows
- Changed: panel feature construction now excludes an isolated observation
  more than 5 F from the prior-ten-minute median unless an observation already
  available by the decision confirms it within the next five observation
  minutes and within 2 F; raw observations, forecasts, and labels are unchanged
- Impact: the policy produces QC-exclusion context in 2,424 decision states,
  but only 736 decision states (0.534%) have any feature
  change; maximum-so-far changes in 577 states. Four of the eight previously
  identified daily-maximum spikes affect 185 in-window decisions, while four
  arrive after the configured decision window and affect none
- Verification: all eight panels independently reconstruct and validate PASS;
  combined compressed panel size is 11,985,612 bytes; final rebuild index
  SHA-256 is `0c34687cd6d50060c47c442934117d1fe617d422a17346bebdea6d44edc1f07b`
- Impact audit SHA-256:
  `4aa51730a4862fa17d2c828f24bb4bf2db7eb6a3c93afbcc03c842f6eec9f077`
- Guardrail: the correction is a predeclared feature-quality policy, not a
  label change, model improvement claim, settlement claim, or market claim
- Next action: build and independently validate corrected training views, then
  rerun the unchanged operator-aware benchmark on their exact identities
- Evidence:
  `reports/research/intraday_probability_observation_qc_v1/REPORT.md`

### 2026-09-04 — Observation-versus-label operator audit

- Status: **PASS AUDIT; CAUSAL OBSERVATION QC REBUILD REQUIRED**
- Scope: KLAX, KATL, KAUS, KSEA, KBOS, KDEN, KMSY, and KPHX over the bound
  2025-09 through 2026-06 observation/ACIS overlap
- Result: 1,068 fully covered, spike-screened station-days have 0.526 F pooled
  mean absolute difference and +0.418 F mean observation-minus-ACIS difference;
  99.6% are within 2 F, but 549 days differ at one or more integer boundaries
- Data defect: eight isolated locked Page-2 values jump 6-51 F above the
  second-highest daily reading and can permanently contaminate maximum-so-far
  features; raw records prove these are source anomalies, not parser artifacts
- Guardrail: all 2,221 comparable days and all anomalous values remain in the
  audit evidence; incomplete and spike-screened summaries are separate
- Verification: all eight panel/observation/label manifests and bytes verified,
  civil-hour coverage is DST-aware, three focused tests pass, and audit SHA-256
  is `2cfa082ce0ea191b7787a858c68691aa70954ae973b34310593408101cc4cb94`
- Next action: implement a causal past-only spike rule, rebuild the bounded
  panels/views, and rerun the operator-aware benchmark before model selection
- Evidence:
  `reports/research/intraday_probability_label_operator_v1/REPORT.md`

### 2026-09-04 — Stronger causal baseline rejects V4

- Status: **NO-GO FOR V4; BENCHMARK DEFECT IDENTIFIED AND CORRECTED**
- Audit: unchanged reserved-station V4 versus a causal baseline centered on
  `max(max_temp_so_far_f, consensus_remaining_max_f)`, with width chosen only
  on the same calibration dates
- Result: V4 is worse than the operator-aware probabilistic baseline by
  +0.4715 F CRPS, with station-stratified 95% interval [+0.3288, +0.6365]; its
  +0.0134 F difference versus the deterministic baseline is non-definitive
- Stability: KDEN and KMSY are clearly worse against both operator-aware
  references, KBOS is clearly worse against the probabilistic reference, and
  only KPHX improves
- Interpretation: the earlier reserved pass was calculated correctly but used
  references that forgot the maximum already observed; V4's band bias mainly
  repaired that weak comparator rather than adding stable predictive skill
- Verification: exact model/prediction/fold/input hashes checked, six focused
  tests pass, and two complete audit runs produce identical SHA-256
  `d70dcb00f1b5f9425f3aea917dd11dcd457a0ae371361efd4d4eaebe64e80c57`
- Next action: audit the disagreement between one-minute ASOS maximum-so-far
  and ACIS daily labels, then align both features and labels to the exact
  first-published settlement observation operator before market comparison
- Evidence:
  `reports/research/intraday_probability_model_v4_consensus/OPERATOR_BASELINE_AUDIT_REPORT.md`

### 2026-09-04 — Frozen V4 replicates on four reserved stations

- Status: **PASS PREDECLARED GATE; PROMOTION HELD FOR STRONGER-BASELINE AUDIT**
- Scope: KBOS, KDEN, KMSY, and KPHX; 14 walk-forward folds, 420 held-out
  station-dates, and 21,464 decisions; all source and fold contracts committed
  before scores were generated
- Result: adjusted V4 improves equal-station CRPS by 2.1653 F versus the
  deterministic remaining-maximum forecast (95% interval
  [-2.3400, -1.9916]) and 1.0390 F versus its unadjusted probabilistic form
  ([-1.1455, -0.9289]); every station improves against both
- Verification: the independent validator reconstructed 21,464 rows and
  1,523,944 threshold probabilities per model, all fitted states, scores,
  uncertainty intervals, and the exact predeclared verdict
- Audit finding: both predeclared references ignore the maximum already
  observed during the day; V4's large late-day bias partly repairs that
  operator mismatch, so this pass alone is insufficient for model promotion
- Next action: compare unchanged V4 against a causal baseline centered on the
  greater of maximum-so-far and consensus remaining maximum, using the same
  folds and calibration-only width selection
- Evidence:
  `reports/research/intraday_probability_model_v4_consensus/reserved_validation/REPORT.md`

### 2026-09-02 — Consensus-centered V4 passes development gate

- Status: **PASS DEVELOPMENT; RESERVED-STATION VALIDATION NEXT**
- Scope: unchanged causal views for KLAX, KATL, KAUS, and KSEA; 14 expanding
  walk-forward folds, 420 held-out station-dates, and 22,903 decisions
- Result: adjusted V4 improves equal-station CRPS by 1.9715 F versus the
  deterministic consensus (95% interval [-2.1362, -1.8052]) and 0.9424 F
  versus the unadjusted consensus distribution ([-1.0444, -0.8345])
- Stability: all four stations improve against both references; adjusted 90%
  interval coverage is 89.3% to 94.2% by station
- Method: training-only residual bias by three local-time bands and a single
  calibration-only logistic scale around the causal consensus forecast
- Verification: the independent validator reconstructed 22,903 rows and
  1,626,113 probabilities per model, including all folds, fitted states,
  metrics, uncertainty intervals, and the final gate
- Guardrail: the large late-day bias is partly an explicit correction for the
  remaining-maximum versus full-day-maximum operator mismatch; this is not yet
  a settlement-grade or market-performance result
- Next action: build and independently validate the reserved KBOS, KDEN, KMSY,
  and KPHX panels, then execute the frozen V4 gate exactly once
- Evidence:
  `reports/research/intraday_probability_model_v4_consensus/REPORT.md`

### 2026-09-02 — Dense KLAX conditional-width distribution passes pilot gate

- Status: **PASS FOR BOUNDED KLAX DENSE RESEARCH; NOT FROZEN OR MARKET READY**
- Scope: 71 integer survival thresholds from 40 through 110 F on the unchanged
  302-date / 17,180-decision KLAX training view and five V2 walk-forward folds
- Result: calibrated conditional-width CRPS 2.769055 F versus calibrated
  fixed-width 2.856962 F; held-out-date difference -0.087904 F with 95%
  date-block interval [-0.106725, -0.069380]
- References: corrected date-weighted climatology 3.259617 F and deterministic
  consensus 3.968871 F; neither is the V3 selection gate
- Uncertainty: conditional 50% interval coverage 63.4% at 6.77 F mean width;
  90% coverage 91.4% at 18.15 F mean width; test scales remain inside 2.68-4.18 F
- Stability: all five folds and early/mid/late decision bands have improvement
  intervals below zero. The low 40-64 F region has a non-definitive +0.0012 F
  point difference; core and high regions improve.
- Interpretation: cross-model disagreement widens the distribution in every
  fold and decision progress narrows it modestly in every fold
- Verification: 12 focused V2/V3 tests pass; two clean fits reproduce all four
  artifact hashes; the independent validator refits both models and rebuilds
  606,695 probabilities per model, calibration, brackets, and all scores
- Publication: the 13,324,785-byte dense prediction artifact is stored at an
  immutable, generation-pinned GCS URI and independently downloaded/hash-checked
  against SHA-256 `40413e9c7a93...bd2a`; Git retains its publication lock and
  compact evidence rather than the bulk row-level file
- Guardrail: ASOS maximum-so-far and ACIS labels are different operators, so no
  absorbing-state projection or Kalshi claim is allowed in this pilot
- Next action: normalize settlement-compatible observations and labels for
  earlier KLAX history and untouched V6 stations, build their causal panels,
  and repeat fixed-versus-conditional selection on station/date holdouts
- Evidence:
  `reports/research/intraday_probability_model_v3_dense/REPORT.md`

### 2026-09-02 — Dense KLAX distribution V3 predeclared

- Status: **PREDECLARED; IMPLEMENTATION NOT YET RUN**
- Decision: retain V2 65/70/75 F as a coarse pipeline benchmark, but require a
  coherent one-degree 40-110 F survival distribution before contract mapping
- Primary comparison: conditional-width candidate versus the dense fixed-width
  reference on the same five walk-forward folds; date-block CRPS uncertainty
  is the selection gate
- Calibration: one shared positive-slope logit transform per fold rather than
  independent per-threshold isotonic maps with only 30 calibration dates
- Baselines: corrected date-weighted climatology as a sanity reference and
  deterministic consensus as a forecast reference; seasonal climatology is
  not a gating requirement
- Reuse: derive targets from the already-bound `label_max_temp_f`; do not rerun
  the immutable V6 cloud forecast job
- Claim limit: single station, ten months, non-authoritative ACIS outcome proxy,
  no Kalshi prices or profitability conclusion
- Operator audit: an absorbing-state projection is unsafe in this pilot because
  ASOS maximum-so-far exceeds the ACIS label in 3,520 rows across 141 dates;
  exact settlement-observation alignment is required before that constraint
- Evidence:
  `reports/research/intraday_probability_model_v3_dense/RESEARCH_BRIEF.md`

### 2026-09-02 — KLAX V2 feature-family ablation audit

- Status: **PASS FOR DIAGNOSTICS; NO RETROACTIVE MODEL SELECTION**
- Control: the 23-feature rerun exactly reproduces accepted Brier 0.090351
- Main finding: removing the two high-missingness slopes and four HRRR
  supplemental fields yields 0.090686; an 11-feature core yields 0.093310
- Source contribution: forecast-only yields 0.099291 and observation-only
  0.126742; both clear aggregate climatology, but observation-only fails fold 5
- Interpretation: complex/high-missingness fields are not driving the accepted
  gain; combined forecast and observation state is more useful than either
  family alone
- Guardrail: all variants reuse already inspected held-out dates, so the
  17-feature candidate must be declared and evaluated on untouched stations or
  later time before it can replace the baseline
- Verification: exact input/trainer/model identities, exact full-control
  reproduction, deterministic output across two runs, and three focused tests
- Evidence:
  `reports/research/intraday_probability_model_v2_pilot/ABLATION_AUDIT.md`

### 2026-09-02 — KLAX V2 post-fit stability audit

- Status: **PASS WITH ONE NON-DEFINITIVE SLICE**
- Scope: exact validated held-out predictions only; no refit or model selection
- Result: model Brier beats climatology in point estimate for all 17 threshold,
  month, fold, and local-time slices
- Supported stability: all five folds, February-June months, and early/mid/late
  decision bands have date-block intervals entirely below zero; January has
  only one held-out date and receives no interval
- Remaining weakness: 65 F improves from 0.0671 to 0.0458 Brier, but its 95%
  interval [-0.0527, 0.0053] crosses zero because held-out positives are 94.7%;
  70 F and 75 F gains remain supported
- Next action: run compact predeclared feature-family ablations and investigate
  weaker late-history/June performance before expanding stations and history
- Evidence:
  `reports/research/intraday_probability_model_v2_pilot/STABILITY_AUDIT.md`

### 2026-09-02 — First real KLAX V2 walk-forward model

- Status: **GO FOR BOUNDED KLAX MODEL RESEARCH; NOT PRODUCTION OR PNL**
- Scope: weather-only monotone survival probabilities at 65/70/75 F using the
  accepted 302-date training view
- Design: five expanding folds; 120-240 training dates, 30 later calibration
  dates, two label-embargo dates, and 30 still-later test dates per fold; 150
  test dates / 8,545 decisions are each held out once
- Result: calibrated model Brier 0.090351, raw model 0.121720, training-fold
  climatology 0.160435, and deterministic consensus 0.222430
- Uncertainty: held-out-date mean model-minus-climatology difference -0.070081;
  deterministic 10,000-resample date-block 95% interval [-0.089829, -0.051154]
- Verification: 25,635 probabilities, every fold-local transform, raw model,
  calibration state, baseline, bracket, daily metric, and the verdict were
  independently reconstructed; two full training runs are byte-identical;
  seven focused tests pass
- Defect fixed before acceptance: the inherited 0 F latent-location start made
  the first uncommitted optimizer run fail; V2 now uses a fixed 70 F intercept
  start and retains the same convex objective
- Claim limit: one station, ten months, three coarse thresholds, assumed LCD
  availability, and non-authoritative ACIS outcome proxies; no market data or
  profitability claim
- Next action: audit per-threshold/time/season stability and compact feature
  ablations, then expand stations/history before freezing a production model
- Evidence:
  `reports/research/intraday_probability_model_v2_pilot/REPORT.md`

### 2026-09-02 — KLAX V2 complete-group training view

- Status: **PASS; ready for a bounded walk-forward baseline**
- Scope: turn the accepted LCD-bound panel into one row per decision without
  treating three threshold rows as independent observations
- Result: retained 17,180 of 17,214 decision groups across all 302 dates;
  excluded exactly 34 missing-observation groups; output is 540,148 bytes /
  SHA-256 `47bc793df2b2...`
- Features/targets: 23 weather/observation features and three recomputed
  survival targets at 65/70/75 F; no market or execution fields
- Verification: two real builds are byte-identical; independent reconstruction
  accepted all rows; four focused tests include a refreshed-hash semantic
  mutation that is still rejected
- Caveat: slope features are missing on roughly 35-37% of rows and HRRR
  supplemental state on 24.6%; preprocessing must be fit inside each training
  fold and carry explicit missing indicators
- Next action: define, fit, and independently validate the first 302-date V2
  expanding walk-forward baseline; score by held-out event dates
- Evidence:
  `reports/research/intraday_probability_full_history_panel_v2/TRAINING_VIEW_PILOT_V1.md`

### 2026-09-02 — KLAX exact-station LCD temperature fallback

- Status: **PASS for bounded pilot coverage; receipt-time limitation remains**
- Scope: recover missing causal observation states in the ten-month KLAX panel
  without interpolation or station substitution
- Changed: added a fail-closed LCD normalizer and config that verify the exact
  auxiliary terminal ledger plus stored and decompressed identities for the
  `USW00023174` 2025/2026 annual objects; Page-2 and five-minute observations
  retain precedence at every overlapping timestamp
- Result: 3,329 LCD rows added to the 267,943-row primary table; missing fresh
  observation decisions fell from 5,110 to 34 out of 17,214; output is 271,272
  rows / 2,485,362 bytes / SHA-256 `a3f4a636465a...`
- Verification: output reproduced byte-for-byte across two real builds; three
  focused tests cover determinism/precedence, changed source bytes, and station
  substitution; the adjacent five-minute suite also passes
- Limitation: LCD rows use a conservative 60-minute assumed delay and remain
  explicitly uncertified because the historical source lacks receipt times
- Follow-up: the panel rebound is complete in the next entry. Construct a
  complete-decision-group training view that excludes the 34 unresolved states
  without silently filling them.
- Evidence:
  `reports/research/intraday_probability_full_history_panel_v2/OBSERVATION_LCD_FALLBACK_PILOT_V1.md`

### 2026-09-02 — KLAX panel rebound to LCD observation generation

- Status: **PASS**
- Scope: rotate only the observation input contract of the bounded causal panel
  from Page-2/five-minute bytes to the verified LCD-backed generation
- Result: 51,642 rows across 302 dates, 57 decision times, and three thresholds;
  output is 1,600,768 bytes / SHA-256 `37cc50aba1ab...`
- Coverage: ASOS missingness is 34 unique decision states on four dates; GEFS
  remains missing for 16 and GFS for 14; both HRRR families remain complete
- Verification: two full builds reproduced the exact compressed SHA-256 and the
  independent validator reconstructed and accepted every row and source choice
- Next action: materialize and validate a hash-bound training view with an
  explicit complete-decision-group rule, followed by a date-grouped baseline
  fit and honest walk-forward evaluation
- Evidence:
  `reports/research/intraday_probability_full_history_panel_v2/PANEL_BUILD_PILOT_V1.md`

### 2026-09-01 — KLAX five-minute temperature fallback

- Status: **PASS WITH LIMITED COVERAGE RECOVERY**
- Format correction: official NCEI DSI-6405 Page-1 contains visibility and
  wind but no temperature, so the valid priority is Page-2 -> five-minute.
- Identity: all ten five-minute month objects match the terminal ledger at
  stored-gzip and decompressed-payload levels.
- Result: parsed 53,473 five-minute temperatures; 53,028 overlap Page-2 and
  Page-2 remains primary. Added 445 absent timestamps for a combined 267,943
  rows, 2,388,453 bytes, SHA-256 `44f984726f4d...`.
- Coverage: missing fresh-observation decisions improve only from 5,227 to
  5,110 (117 recovered out of 17,214). Large gaps are shared across the two
  temperature products.
- Guardrails: no averaging, interpolation, station substitution, or Page-1
  temperature inference; 168 five-minute records without the required METAR
  `T` group remain explicitly excluded.
- Evidence:
  `reports/research/intraday_probability_full_history_panel_v2/OBSERVATION_TEMPERATURE_FALLBACK_PILOT_V1.{md,json}`.
- Next action: rotate the bounded panel to this improved input, revalidate it,
  and then decide between another recorded temperature source and a
  complete-decision-group training policy for the remaining gaps.

### 2026-09-01 — KLAX causal Panel V2 pilot

- Status: **PASS FOR BOUNDED PANEL MECHANICS; OBSERVATION FALLBACK REQUIRED**
- Scope: 302 dates from 2025-09-01 through the true common V6 boundary of
  2026-06-29, 57 local decision times per date, three thresholds, and 51,642
  rows.
- Output: current fallback-bound generation is 1,451,260 deterministic gzip
  bytes, SHA-256 `3ec16abd9983...`; repeated real builds are byte-identical.
- Independent validation: reconstructed the exact key surface and verified
  every selected forecast cycle/grid, observation time/source artifact,
  same-day maximum, threshold label, and availability relationship. All rows
  pass; no daily outcome is available by its decision.
- Coverage finding: the Page-2 -> five-minute generation leaves 5,110 of
  17,214 decision states without a fresh observation (54 fully missing dates,
  127 partially missing, 121 complete). It recovers 117 states relative to
  Page-2 alone. GEFS has 16 missing states and GFS 14; HRRR temperature and
  supplemental have zero.
- Evidence:
  `reports/research/intraday_probability_full_history_panel_v2/PANEL_BUILD_PILOT_V1.md`,
  `PANEL_BUILD_PILOT_V1.json`, and `PANEL_VALIDATION_PILOT_V1.json`.
- Next action: implement an identity-preserving Page-2 -> five-minute
  observation fallback, rebuild this same bounded panel, and quantify the
  recovered decision coverage before prototype training. Page-1 is reserved
  for later wind/visibility features because it has no temperature element.

### 2026-09-01 — KLAX checkpoint-bound forecast source assembly

- Status: **PASS FOR BOUNDED PANEL CONSTRUCTION**
- Scope: assembled all KLAX forecast shards selected by the final V6
  checkpoint for cycle-month partitions 2025-09 through 2026-06, including
  next-month valid-time spillover shards.
- Identity: 76 shard sizes and SHA-256 values were reverified against final
  checkpoint `f705931e22c...`; model and station identity were checked on all
  1,490,672 output rows.
- Output: 17,087,292 deterministic gzip bytes, SHA-256 `11ced6d0486a...`;
  636,616 GEFS, 20,536 GFS, 166,704 HRRR-temperature, and 666,816
  HRRR-supplemental rows.
- Boundary correction: the `2026-06` checkpoint partition ends on local date
  2026-06-29. The pilot will not claim June 30 merely from the partition name.
- Verification: three focused tests and Ruff pass; two full real-data builds
  are byte-identical.
- Evidence:
  `reports/research/intraday_probability_full_history_panel_v2/FORECAST_SOURCE_ASSEMBLY_PILOT_V1.{md,json}`.
- Next action: join the now-complete bounded forecast, observation, and outcome
  source layers into the first V2 causal decision-time panel.

### 2026-09-01 — KLAX daily outcome normalization pilot

- Status: **PASS FOR BOUNDED WEATHER-MODEL LABEL USE**
- Scope: normalized all 303 KLAX event dates from 2025-09-01 through
  2026-06-30 from the recovered ACIS geographic-v2 daily-maximum source.
- Identity: exact 5,775-byte source SHA-256 `f19b9161b802...` matches the
  recovery evidence map. The derived deterministic gzip is 2,489 bytes with
  SHA-256 `337ec765036b...`.
- Causality: label availability is modeled as 24 hours after local day end
  using `America/Los_Angeles`; daylight-saving transitions are handled by the
  IANA time zone rather than a fixed UTC offset.
- Guardrail: every label remains `authoritative_for_kalshi=false` and carries
  the ACIS-proxy reason. This is a weather-training label gate, not settlement
  or PnL certification.
- Verification: four focused tests and Ruff pass; two real-data builds are
  byte-identical.
- Evidence:
  `reports/research/intraday_probability_full_history_panel_v2/DAILY_OUTCOME_NORMALIZATION_PILOT_V1.{md,json}`.
- Next action: build the bounded V2 decision-time panel by joining these labels
  and normalized observations to the immutable V6 forecast shards.

### 2026-09-01 — KLAX recorded-byte observation normalization pilot

- Status: **PASS FOR BOUNDED PANEL CONSTRUCTION**
- Scope: normalized ten accepted KLAX NCEI Page-2 station-month objects from
  2025-09 through 2026-06 under the official DSI-6406 fixed-width contract.
- Output: 267,498 one-minute temperature rows in deterministic gzip bytes;
  2,380,733 bytes, SHA-256 `2661f5197505...`.
- Real-data findings: 426 missing temperatures remained missing; 443 identical
  timestamp/value retries collapsed to one row; all values at four conflicting
  timestamps were excluded; four impossible numeric values were excluded;
  bracketed numeric source values remain marked rather than silently retyped.
- Causality: original receipt time is not certified. Every row retains the
  conservative 15-minute assumed observation delay and an uncertified
  availability marker.
- Verification: eight focused tests and Ruff pass; two clean rebuilds produced
  the same gzip SHA-256. NOAA format documentation and its retrieved SHA-256
  are bound in the config and manifest.
- Evidence:
  `reports/research/intraday_probability_full_history_panel_v2/OBSERVATION_NORMALIZATION_PILOT_V1.{md,json}`.
- Next action: normalize/bind the ten-month KLAX daily outcome table, then join
  outcomes, observations, and immutable V6 forecasts into the first V2 causal
  panel pilot.

### 2026-09-01 — Full-history observation coverage byte audit

- Status: **PASS; NORMALIZATION MAY PROCEED WITH EXPLICIT GAPS**
- Scope: audited the immutable NCEI ASOS terminal ledger and accepted raw
  objects for all 20 V6 stations, three observation products, and 96 months
  from 2018-07 through 2026-06.
- Contract: research brief committed as `e96cba1`; the new audit refuses
  changed ledger bytes, changed object bytes or sizes, path traversal,
  conflicting retry status, silent month fallback, and station substitution.
- Verification: 5,760 expected keys are terminal. There are 5,532 accepted
  objects and 228 explicit gaps (227 source-not-listed and one invalid KSEA
  page-2 payload). Full SHA-256 readback passed for all 5,532 objects totaling
  1,685,448,133 stored bytes. One append-only duplicate key has the same
  terminal status and is reported rather than hidden. Four focused
  adversarial tests and Ruff pass.
- Evidence:
  `reports/research/intraday_probability_full_history_panel_v2/OBSERVATION_COVERAGE_AUDIT_V1.json`.
- Remaining gap: no accepted daily-outcome table yet covers all 20 stations
  over the V6 period. The currently materialized ACIS overlap is KLAX
  2025-09-01 through 2026-06-30.
- Next action: implement and independently test the canonical NCEI temperature
  parser, then build the bounded KLAX observation/label pilot without changing
  the completed V6 forecast bytes.

### 2026-09-01 — V6 full-history production run completed and independently verified

- Status: **PASS; 96 / 96 MONTHS COMPLETE; COMPUTE CLEANUP COMPLETE**
- Scope: completed the approved V6 production run from 2018-07 through
  2026-06, resumed only from the exact authorized 60-month predecessor, and
  independently audited the final append-only checkpoint plus every selected
  cloud output generation.
- Final state: unique deepest checkpoint SHA-256 `f705931e22c4...` contains 96
  contiguous months and binds repaired bundle `c91994ef8a57...`, authorization
  `02a1d3fddd8c...`, and predecessor checkpoint `081bfc5f9fd2...`. The final
  checkpoint was published at `2026-09-01T18:09:31Z`.
- Independent verification: all 98 append-only checkpoint documents matched
  their filename SHA-256 and parsed successfully; 36 matched the repaired
  lineage and exactly one was deepest at 96 months. Exact-generation readback
  then hashed all 15,568 selected objects / 3,336,015,348 bytes; every object
  matched its pinned generation, size, and SHA-256, and every selected monthly
  generation had the exact expected object set.
- Audit history: 333 live objects belong to superseded, unreferenced generation
  folders from earlier interrupted attempts. They are not selected by the final
  checkpoint and were excluded from production identity; no expected object is
  missing or substituted.
- Runtime: the production worker exited cleanly and the VM automatically
  reached `TERMINATED` at `2026-09-01T18:11:54Z`. After the verification trust
  point was pushed as commit `0fbde08`, the terminated instance and retained
  80 GB boot disk were deleted and independently confirmed absent. The recurring
  run monitor was also deleted.
- Evidence:
  `reports/research/intraday_probability_forecast_adapter_v6/FULL_HISTORY_COMPLETION_20260901.json`.
- Local copy: downloaded the exact 96-month checkpoint selection to ignored
  path `data/processed/v6_full_history_20260829T040324Z/`. All 15,568 data files
  / 3,336,015,348 bytes were downloaded by pinned object generation and matched
  their checkpoint SHA-256 during transfer. The independent local inventory
  matches the receipt exactly; receipt SHA-256 is `a117342f6244...`, and the
  bundled checkpoint reproduces final state SHA-256 `f705931e22c4...`.
- Next action: consume the immutable full-history outputs in downstream panel,
  model, and evaluation work. Do not regenerate this 96-month foundation for a
  downstream-only feature change; create a derived layer bound to this final
  checkpoint instead.

### 2026-08-29 — HRRR retry-duplicate blocker repaired and cloud-verified

- Status: **PASS; CHECKPOINT PROTOCOL REPAIRED; V6 RELAUNCH PENDING**
- Commit: `ccd0553` (narrow semantic retry handling), plus the package-lock
  rotation containing this entry
- Scope: investigated the first failed July 2018 full-history month against the
  exact generation-locked, read-only GCS source roots
- Finding: the locked HRRR-supplemental checkpoint contains repeated collector
  attempts for the same cycle. The compared artifacts have identical station
  payloads and source object identities; only top-level `recorded_at_utc` and
  `source_lineage[].source_accessed_at_utc` differ by about one second.
- Changed: the V6 builder now skips only byte-distinct HRRR-supplemental retries
  whose complete parsed payload is identical after excluding those two volatile
  timestamp fields. It records both artifact hashes, the accepted artifact, and
  a semantic fingerprint in lineage. Exact byte copies, other families, changed
  source identities, and changed weather values still fail closed.
- Verification: 45 V6 adapter tests pass. A disposable VM then rebuilt the real
  2018-07-13 through 2018-07-31 partition for all 20 stations from the read-only
  cloud mount: zero conflicting duplicates, 10 safely recorded semantic retries,
  1,076 inventoried artifacts, and successful atomic generation publication in
  174.026 seconds. The diagnostic VM was stopped after the check.
- Launch binding: deterministic V5 bundle SHA-256 `eba536aa83da...`; refreshed
  external authorization SHA-256 `bf5d259202eb...`; authorizing commit
  `c201ec7`; authorization expires `2026-09-01T22:00:30Z`. The independent
  launch validator and ZIP validator pass, and the wrapper dry run reached only
  the deliberate `-Execute` gate.
- Launch attempt 3: the clean V4 VM passed bundle, authorization, image, and
  read-only-mount verification, then stopped before building because the current
  `gcloud storage cat` reports an absent first-run checkpoint as `matched no
  objects or files`; the runner recognized only older not-found wording. No run
  object was published. The classifier now accepts that exact live absence while
  retaining fail-closed behavior for every other cloud error. Fourteen launch
  tests and a read-only probe from the dedicated VM identity pass.
- Launch attempt 4: clean V5 VM launched with bundle generation
  `1788040945734605` and authorization generation `1788040954669981`. The first
  production partition (2018-07-13 through 2018-07-31) completed, published 163
  generation-pinned objects, and passed full cloud readback. Atomic checkpoint
  `CURRENT` now binds state SHA-256 `5bc75b00a25e...` and July generation
  `gen_348d4a2e82_2018-07-13_2018-07-31_20260829T220605Z`; its lineage matches
  the V5 bundle and authorization hashes exactly. The VM remains `RUNNING` and
  has started the 2018-08 partition.
- Checkpoint incident: August 2018 also completed, uploaded, and passed cloud
  readback, including immutable checkpoint version `b2dbc2228823...`. The VM
  then stopped because replacing mutable `checkpoint/CURRENT` requires object
  delete permission, which the intentionally create-only runtime identity does
  not have. No source or monthly output failed, and no permission was broadened.
- Changed: checkpoint publication is now append-only and content-addressed.
  Resume discovers every immutable checkpoint version, verifies each filename
  against its raw SHA-256, filters on the exact authorized lineage, and selects
  the unique deepest state. It fails closed on malformed names, content drift,
  or competing states at the same depth. The obsolete mutable pointer is no
  longer read or changed.
- Verification: 16 focused launch/checkpoint tests pass, including first-run
  absence, deepest-compatible resume, incompatible-lineage isolation, and a
  create-only publication regression that forbids `CURRENT` mutation.
- Relaunch binding: deterministic V6 bundle SHA-256 `4bc80cb590aa...` and
  refreshed external authorization SHA-256 `757b1213146e...`, authorizing commit
  `0944199`. Both independent validators pass, and the wrapper reached only its
  deliberate `-Execute` gate. Authorization scope, output namespace, immutable
  image, create-only runtime identity, expiry, and $10 ceiling are unchanged.
- Launch attempt 5: uploaded the exact V6 bundle as generation
  `1788058428921308` and authorization as generation `1788044602628454`, then
  restored production startup metadata on the retained stopped VM. Startup
  independently passed ZIP validation, authorization/hash/image bindings, and
  the read-only source-mount write probe. The VM is `RUNNING`; the monitor now
  treats only hash-verified immutable checkpoint versions with this exact V6
  lineage as durable resume state and ignores the stale `CURRENT` pointer.
- First V6 checkpoint: July 2018 published 163 generation-pinned objects under
  generation `gen_348d4a2e82_2018-07-13_2018-07-31_20260830T025741Z` and
  immutable state SHA-256 `4f6a22e086b9...`. Independent readback verified the
  state bytes against its filename and the exact V6 bundle/authorization
  lineage. The VM remains `RUNNING` and has advanced to August 2018.
- Transient stop at 60 months: the unique immutable checkpoint through 2023-06
  contains 60 contiguous months (62.5%) and has raw SHA-256
  `081bfc5f9fd2...`; its exact V6 bundle/authorization lineage is intact. The
  next 2023-07 build completed locally, but the process stopped during upload
  verification when `gcloud storage objects describe` returned a single HTTP
  503 Service Unavailable. Disk usage was only 4%; computation and source
  validation did not fail. The uncheckpointed partial upload is excluded from
  resume state and cannot substitute for a published month.
- Changed: generation-pinned cloud reads, descriptions, listings, and hash
  readbacks now retry only explicit transient HTTP/connection failures with a
  bounded backoff. Permission, identity, content, generation, and object-set
  failures remain immediate fail-closed errors. Cloud writes remain one-shot so
  an uncertain create is never repeated into a replacement generation.
- Resume rotation: the repaired bundle may inherit months only from checkpoint
  `081bfc5f9fd2...` with predecessor bundle `4bc80cb590aa...` and authorization
  `757b1213146e...`, all three bound in the new external authorization. The
  loader requires the predecessor's entire remaining lineage to equal the new
  lineage after substituting only those two authorized hashes; a different
  checkpoint or older version is ignored. Object entries remain untouched and
  are reverified before new months are built.
- Relaunch binding: deterministic repaired bundle SHA-256 `c91994ef8a57...`,
  refreshed external authorization SHA-256 `02a1d3fddd8c...`, and authorizing
  commit `df1578f`. Nineteen focused checkpoint/launch tests, lint, compile, ZIP
  validation, and the external-launch dry run pass; the dry run reached only
  the deliberate execution gate.
- Relaunch: uploaded bundle generation `1788225193062148` and authorization
  generation `1788225200580951`; generation-pinned cloud readback reproduced
  both SHA-256 values exactly. Production startup passed ZIP, authorization,
  image, and read-only-mount checks. The VM is `RUNNING` with the exact
  predecessor checkpoint/bundle/authorization arguments and is reverifying all
  60 inherited months before rebuilding the uncheckpointed 2023-07 partition.
- Next action: continue monitoring immutable monthly checkpoints through
  2026-06 and investigate only if progress stops.

### 2026-08-28 — Full-history launch approved; external gate repaired

- Status: **APPROVED; PRE-LAUNCH VALIDATION PASS; EXECUTION NOT YET STARTED**
- Approval: owner message `approve full-history launch` in the active Codex task
- Scope: audited the final authorization-to-launch path before VM creation
- Correction: removed an impossible circular trust dependency in which the
  authorization file had to bind the bundle hash while its own hash was also
  required inside that bundle. The immutable readiness bundle now remains
  `NO-GO` only for external authorization. A separate generation-pinned
  authorization file binds the bundle, readiness manifest, evidence lock,
  unique run prefix, service account, immutable image, VM shape, expiry, and
  $10 budget ceiling; VM startup independently verifies all bindings before
  reading source payloads.
- Hardening: the monthly runner now requires the external authorization hash in
  resumable lineage; the launcher resolves the installed `gcloud`, uses
  `us-central1-a`, refuses output-prefix reuse, and uploads bundle and approval
  with create-only preconditions.
- Verification: 13 focused launch/resume tests pass; shell, PowerShell, and
  Python syntax checks pass; independent launch validator and raw-free ZIP
  validator pass. After the read-only mount fix in `fa70a27`, the rebuilt
  authorization-ready bundle SHA-256 is `ab27022687fe...`.
- Authorization: `FULL_HISTORY_EXECUTION_AUTHORIZATION_20260829.json`, SHA-256
  `effdd1c5c1b6...`, expires `2026-09-01T04:03:24Z`, binds commit `fa70a27`, the
  corrected bundle, and the unique run prefix
  `runs/20260829T040324Z-77692de-approved`, VM
  `v6-full-history-forecast-v1-20260829t040324z`, and $10 ceiling. A complete
  dry-run reached only the deliberate `-Execute` stop after validating every
  binding.
- Launch attempt 1: stopped before bundle/authorization upload or VM creation
  because Windows PowerShell promoted the expected empty-prefix `gcloud` result
  to a terminating native error. The wrapper now distinguishes only the exact
  `matched no objects` absence from genuine collision-check failures; 13 tests
  still pass. The bundle and authorization were re-hashed and rebound before
  retry; no cloud launch state was reused.
- Launch attempt 2: immutable inputs uploaded and the authorized VM was created,
  but startup failed closed before any output object was published. A retained-
  disk diagnostic proved the GCSFuse mount was genuinely read-only and rejected
  an otherwise IAM-authorized write; the failure was the `pipefail`-unsafe
  mount-table parsing pipeline. The replacement captures the mount line without
  an early-exit pipeline and also performs the live negative write probe.
- Next action: launch the authorized VM and confirm its first healthy month
  checkpoint.

### 2026-08-28 — Restricted cloud runtime verified and pinned

- Status: **IAM/runtime GO; overall launch remains NO-GO for authorization**
- Commits: `e6039c7` (live canary evidence), plus the launch-contract commit
  containing this entry
- Scope: provisioned a dedicated V6 service account; applied source-read and
  derived-create-only bucket bindings; ran the April 2025 four-station canary
  on an `e2-standard-4`; froze the exercised environment as an immutable image;
  rotated the launch config, preflight, independent validator, and package lock
- Verification: successful canary exit 0; 592,320 rows; four source families;
  validator `PASS` with zero errors; 224.641-second build; 39,571,163 payload
  bytes read; 7,633,287 bytes written; raw-area write denied and independently
  confirmed absent; derived create succeeded; overwrite denied; failed-build
  atomicity probe published no generation; service account has no project-level
  roles; immutable image status `READY`; temporary canary VM and boot disk
  deleted after evidence capture
- Readiness: package engineering `GO`, source data `GO`, IAM/runtime `GO`,
  execution authorization `NO-GO`, overall `NO-GO`; preflight internal manifest
  SHA-256 `2e1eb04c...`; independent launch validator and raw-free bundle
  validator both `PASS`; 57 focused V6/capture/launch/resume tests pass
- Estimate: 30.25 hours from the new canary, 39.14 hours from the older
  conservative benchmark; approximately $4.54-$5.87 for VM/disk/IP, with a
  practical $6-$8 budget and $10 review threshold
- Remaining gap: the separate, expiring execution-authorization artifact has
  intentionally not been supplied. No full-history execution was started.
- Next action: obtain the owner's explicit launch decision, then create the
  artifact bound to the reviewed manifest, bundle, output prefix, service
  account, image, expiry, and approval identity.
- Details:
  `reports/research/intraday_probability_forecast_adapter_v6/GCP_IAM_CANARY_20260828.md`.

### 2026-08-28 — Canonical source recovery completed and readiness rerun

- Status: **Source data GO; overall full-history launch remains NO-GO**
- Commits: `cca11e2` (canonical generation-pinned overlay), plus the final
  readiness/documentation commit containing this entry
- Scope: retried all 1,588 reviewed GEFS, GFS, HRRR-temperature, and
  HRRR-supplemental family/cycle gaps; recovered native files where available;
  independently proved the exact terminal source absences; published a clean
  immutable recovery overlay; reran full-history preflight
- Result: 1,522 cycles recovered. GFS has zero residual gaps. The 66 residuals
  are GEFS 18, HRRR temperature 24, and HRRR supplemental 24, each accepted
  only through exact-cycle, exact-lineage evidence. No broad status allowlist
  is permitted.
- Publication: the runnable V3 prefix contains exactly 1,526 objects / 24,559,712
  bytes (1,522 accepted artifacts plus four control files). Receipt canonical
  SHA-256 is `735cf1bf...`; reviewed overlay-lock SHA-256 is `a35eeb51...`.
  The earlier 1,541-object V2 upload is retained as superseded audit history
  because it also contained 15 prior retry outputs; it is not referenced by the
  launch configuration.
- Verification: the regenerated preflight manifest is `4773f8b2...`; the
  independent validator reports `PASS`, package engineering `GO`, source data
  `GO`, IAM/runtime `NO-GO`, execution authorization `NO-GO`, overall
  `NO-GO`, and zero raw payload reads.
- Remaining gaps: supply and independently verify a least-privilege runtime
  service account, then provide a separate pinned execution authorization if a
  launch is intended. RAP's three pending cycles and non-V6 observation-source
  work remain separate Stage-1 tasks.
- Next action: complete IAM/runtime preparation. Do not start full-history
  execution until all four readiness verdicts are `GO`.
- Details:
  `reports/research/intraday_probability_forecast_adapter_v6/SOURCE_RECOVERY_OVERLAY_V3.md`.

### 2026-08-25 — Historical source retries and readiness rerun

- Status: **1,174 / 1,588 family/cycle gaps recovered; launch remains NO-GO**
- Commits: `07a5a6e` (targeted runner), `dd0beb9` (Windows-safe
  checkpoints), `dd2f1ed` (independent audit/readiness), `cb51f72` (HRRR
  unconsolidated-metadata recovery), plus the final receipt/report commit
- Scope: executed the exact reviewed GEFS, GFS, HRRR-temperature, and
  HRRR-supplemental retry manifests without scheduling prior successful cycles;
  shared 766 HRRR probes; independently verified successful artifacts;
  published generation-pinned retry evidence; reran canonical preflight
- Result: GEFS recovered 0/18; GFS recovered 22/37; HRRR temperature recovered
  576/766; HRRR supplemental recovered 576/767. The effective remaining
  residue is 414 family/cycle jobs across 224 unique timestamps; the HRRR
  residues overlap on 190 cycles.
- HRRR correction: 577 paired failures were caused by empty consolidated
  `.zmetadata` catalogs while exact direct Zarr arrays remained live. The V2
  fallback binds 6 direct metadata objects for temperature and 12 for
  supplemental variables, preserves V1 decoding/identity checks, and rejects
  the embedded-cycle mismatch instead of substituting another run.
- Immutable evidence: 1,177 objects / 17,349,810 bytes at
  `gs://kalshi-weather-research-noaa-native-20260712/intraday-data-foundation-v1/source-gap-retries-v1/20260825T220316Z-cb51f72`;
  publication manifest `e8a0bb5d...`; internal generation-receipt hash
  `ecac3360...`; retry-attempt ledger `68b4d14b...`.
- Verification: all 1,588 attempts reconciled; every recovered artifact passed
  compressed and decompressed hash checks; every published object matched local
  size/MD5 before generation capture; 27 focused tests, Ruff, and
  `git diff --check` pass.
- Readiness: canonical package engineering remains `GO`; source, IAM runtime,
  execution authorization, and overall launch remain `NO-GO`. The unmodified
  canonical preflight still sees its original eight evidence objects and hence
  reports 1,588 old non-OK rows; the audited overlay reduces the effective
  residue to 414 but must be integrated into the checkpoint-root and evidence-
  lock contract before it can change the canonical verdict.
- Next action: integrate the generation-pinned overlay into the canonical
  checkpoint resolver/evidence lock, then decide whether the 414 explicit
  archive/identity gaps are accepted by a per-cycle policy or require a new
  authoritative source. Do not use a broad status-level allowlist. Supply and
  independently verify the least-privilege runtime identity and separate
  execution authorization before launch.
- Details:
  `reports/research/intraday_probability_forecast_adapter_v6/source_gap_retry_v1/REPORT.md`.

### 2026-08-25 — Five-day KLAX smoke repair and byte-difference resolution

- Status: **PASS for four-family raw identity; legacy forecast byte pin remains NO-GO**
- Commits: `6f4491a` (manifest/provenance repair), plus the documentation commit
  containing this entry
- Scope: merged the audited recovery chain into `main`; repaired the bounded
  KLAX raw manifest; restored locked HRRR-supp progress evidence; bound all 276
  local run artifacts to generation-locked terminal-ledger identities; isolated
  both rebuilt-output hash differences
- Repaired inventory: HRRR temperature 118, HRRR supplemental 118, GFS 20,
  GEFS 20. Manifest SHA-256 `a03934a0...`; supplemental progress SHA-256
  `6d831b3d...`. Every record binds local compressed/plain hashes, ledger
  generation/content hash, run-record hash, stored-object hash/path, and GCS URI.
- Observation finding: old ASOS source was CRLF (`0c9554a5...`), current Git
  source is LF (`53dc691b...`). Because the raw source hash is embedded in every
  row, that identity alone explains the output difference; substituting the old
  hash reproduces accepted `1fd69d17...` exactly.
- Forecast finding: fresh family shards reproduce the old GEFS, GFS, and HRRR
  temperature hashes exactly. Only HRRR supplemental differs. The legacy run
  used a canonical KLAX-only station selection (`a8e2f177...`); the exact
  recoverable reviewed cloud checkpoint uses all 20 stations (`0cae249e...`).
  Its source artifact paths/hashes are genuinely different even though the KLAX
  rows and counts pass independent fidelity validation.
- Verification: 8 V5 tests, 42 V6 tests, and 9 full-history launch/package-lock
  tests pass. Details:
  `reports/research/intraday_probability_evidence_restoration/KLAX_SMOKE_REPAIR_V1.md`.
- Remaining decision: do not silently rotate panel/model/end-to-end forecast
  pins. A future re-pin must explicitly accept the stronger 20-station
  supplemental provenance. Full-history collection remains NO-GO for the
  separately documented 1,588 non-OK cycles and IAM/authorization blockers.
- Next action: run the targeted source retries, or explicitly review and approve
  a downstream bounded-sample re-pin as a new acceptance rather than recovery.

### 2026-08-25 — Independent audit of canonical evidence recovery v2

- Status: **PARTIAL PASS; full-history evidence restored, launch remains NO-GO**
- Commits: `c480e02` (ignore canonical runtime evidence), `535da11`
  (decouple immutable object identity from volatile capture receipt)
- Scope: audited Ox commits `19b4e7a` through `bf3e44b`; independently queried
  all eight versioned GCS objects, captured and hashed the complete evidence
  set, published it to the ignored canonical evidence directory, ran preflight,
  and regenerated the offline source-remediation reports
- Verification: 17 canonical evidence files / 219,640,318 bytes; all eight
  content and metadata hashes equal the unchanged reviewed lock; fresh receipt
  hash `47d9e1b8...`; launch validator `PASS` with readiness `NO-GO`; remediation
  validator `PASS` with 1,588 rows; 23 focused capture/launch/remediation tests
  passed, plus 7 V5 source-adapter tests and 15 initial capture/materializer/
  launch tests
- Audit correction: the historical transfer receipt is not the object trust
  root, so the evidence lock and launch package pins did not need wholesale
  rotation. Exact versioned URI + generation + size + content/metadata hashes
  remain the immutable identity. The remediation chain now pins the new receipt
  while comparing every object against the unchanged lock.
- Remaining gaps: source coverage is genuinely NO-GO (GEFS 18, GFS 37, HRRR
  supplemental 767, HRRR temperature 766 final non-OK cycles); IAM and execution
  authorization remain absent. The integration-smoke reconstruction is not yet
  canonical because it omits HRRR-supp transfer rows, uses unversioned run URIs,
  and produces forecast/observation bytes different from accepted pins.
- Next action: strengthen the four-family integration-smoke provenance against
  the locked terminal ledgers, explain the two byte mismatches, then perform
  targeted source retries. Do not launch full history or re-pin downstream
  artifacts yet. See `reports/research/intraday_probability_evidence_restoration/AUDIT_V2.md`.

### 2026-08-24 — Canonical evidence recovery v2 (cloud audit + bounded restoration)

- Status: **PARTIAL PASS; three trust-root decisions remain for the owner**
- Commits: `19b4e7a` (verified cloud inventory + evidence-map corrections),
  `97395ca` (smoke-evidence reconstruction tooling + materializer tests)
- Scope: read-only GCS audit of `kalshi-weather-research-noaa-native-20260712`
  (the only bucket across five accessible projects), independent re-verification
  of the `c005d8f` evidence map, and bounded recovery of verifiable evidence
- Changed: corrected `evidence_map_v1.json` verdicts/sizes/hashes; added
  `CLOUD_SEARCH_LOG_V2.md` (reproducible absence claims);
  `scripts/research/reconstruct_integration_smoke_extracts_v1.py`; focused
  materializer behavior tests. No canonical publication occurred; all downloads
  stayed in ignored staging (`data/raw/evidence_recovery_staging/`) plus the two
  gitignored runtime destinations (`data/external/acis_geographic_v2/...`,
  `data/raw/intraday_probability_source_adapter_v4/integration_smoke/`).
- Verification: full suite now 416 passed / 32 failed (was 408/36). Recovered
  and verified: HRRR-supp launch pair (106,550,079 bytes, lock-exact),
  all 8 sidecars derived deterministically from live describe output
  (7,802 bytes, every locked metadata hash reproduced),
  acis_KLAX_daily_max.csv (5,775 bytes, `f19b9161…`), 276 smoke run slices
  (filename-SHA + locked-ledger `run_record_sha256` verified). Rebuilt smoke
  outputs match counts exactly and labels byte-exact. Environment repair only:
  one LF-restored worktree file unblocked both NBM tests.
- Remaining gaps (all require owner approval to rotate a byte-exact trust root;
  regeneration cannot reproduce original timestamps):
  1. `transfer_manifest.json` (`476f20cd…`, pinned by the reviewed lock) blocks
     the 7 remediation tests and launch validation; smallest workflow is
     rerunning `capture_v6_full_history_gcs_evidence.py --verify-reviewed-lock`
     then refreshing the lock binding in one explicit commit.
  2. Gap-evidence pair (`2edb9d81…` partial manifest, `b214f750…` supp progress)
     blocks the 2 v6 production-config tests.
  3. Accepted Component-1 forecast/observation bytes (`44358013…`/`1fd69d17…`)
     block panel→model→evaluator→end-to-end acceptance (23 tests); inputs were
     recovered ledger-exact, so rotation would re-pin onto stronger provenance.
  4. Geographic-holdout-v3 coverage (`357be2a4…`, 364,589 bytes) is absent from
     cloud and mirror; it feeds the evaluator-v3 test only (map attribution
     corrected). Recollection requires an approved market-data capture run.
- Next action: owner decides on trust-root rotation for items 1–3; then publish
  staged launch evidence via the materializer and rerun the full-history
  remediation + launch validators.

### 2026-08-24 — Canonical evidence restoration audit

- Status: **BLOCKED — exact evidence map complete; canonical contracts remain incomplete**
- Commit: `c005d8f` (`data: map canonical evidence restoration state`)
- Scope: read-only audit of the shared 13.69 GB mirror against the source adapter, panel, end-to-end, v6 full-history launch/evidence-lock, and geographic holdout/walk-forward contracts
- Changed: added `reports/research/intraday_probability_evidence_restoration/evidence_map_v1.json` and the fail-closed, dry-run, hash-verified atomic materializer `scripts/research/materialize_canonical_evidence.py`; no evidence bytes were copied locally
- Verification: six of eight v6 content objects are exact locked bytes in the mirror (HRRR temperature, GFS, and GEFS progress/terminal objects: 14,168 + 89,890,268 + 1,620 + 11,452,826 + 730 + 11,711,053 bytes). The HRRR supplemental pair, all eight metadata sidecars, and `transfer_manifest.json` are absent. The integration smoke outputs/source manifest, ACIS KLAX daily-max CSV, bounded end-to-end run, geographic-holdout-v3 coverage, and causal-panel handoffs are absent. The materializer dry-run correctly fails closed on the incomplete map; `git diff --check` passes.
- Acceptance results: full-history/end-to-end suites remain blocked by missing canonical evidence; walk-forward remains blocked at the panel gate. The Anaconda run reported 17 failures and 19 setup errors (the setup errors were Windows temp-directory permission failures); 8 focused tests passed. The bundled workspace Python has no pytest module.
- Remaining gaps: retrieve the exact missing objects and sidecars through read-only cloud access, then rerun the materializer and acceptance checks. Do not substitute the available v2 geographic holdout, canary source manifest, NCEI LCD manifest, or unrelated causal panels.
- Next action: push this checkpoint, then separately record the handoff and re-audit after the missing cloud objects are available.

### 2026-08-23 — HRRR supplemental and RAP V2 programs recovered exactly

- Status: **PASS for exact code recovery; NO-GO for source completion**
- Commits: `a370d40` (HRRR supplemental), `82bbcf1` (RAP V2),
  `24cd603` (fresh-checkout HRRR cloud byte lock), and `58c1d05`
  (independent audit repair)
- Scope: the missing HRRR supplemental collector/config and the RAP online
  Grid-130 V2 collector, config, inventory summary, artifact-resume guard, and
  immutable startup runner
- Changed: recovered source bytes from the GCS bundles referenced by mirrored
  attempt metadata, recorded object generations and raw/canonical hashes, and
  added focused multivariable, inventory-mutation, artifact-integrity, and
  startup-lock tests; the independent audit added the missing locked
  `numcodecs==0.13.1` runtime dependency and a direct HRRR program/config/grid/
  station-catalog hash regression
- Verification: the HRRR collector raw cloud hash is `97944a73e837...` and its
  config canonical hash is `7644baf74a1c...`; the RAP runner, inventory summary,
  config, and collector exactly match `df66ffae140f...`, `7f0a37e3a606...`,
  `97fbf69548b9...`, and `a461931b07c8...`; 12 focused HRRR tests, 31 focused
  RAP/inventory/index tests, and 3 adjacent native/Zarr audit tests pass; the
  project lock resolves and recovered Python programs compile
- Remaining gaps: HRRR supplemental has 69,084 / 69,851 unique `ok` cycles
  with 767 unresolved; RAP has 45,964 / 45,967 `ok` cycles with three pending;
  the absent canonical adapter/label/panel/end-to-end evidence still blocks the
  full-history launch
- Next action: restore or explicitly remap the canonical acceptance evidence,
  then reconcile source ledgers before any full-history launch

### 2026-08-23 — Adapter-v6 and remediation history recovered

- Status: **PASS for code recovery; BLOCKED for canonical evidence acceptance**
- Commits: `8ceb763` (recovery merge) and `97ddc28` (Windows-stable
  byte-locked HTML evidence)
- Scope: adapter v6, source adapter v5, source remediation v1, deterministic
  full-history packaging/launch safety gates, and recovered bounded integration
  history
- Changed: merged the 60-commit recovery history, normalized byte-sensitive
  line endings, refreshed reviewed package locks, and made the PowerShell launch
  helper resolve an explicit or environment-provided Python runtime
- Verification: 61 focused tests pass (40 adapter-v6, 9 launch, 5 source-adapter
  v5, 5 remediation, and 2 end-to-end fail-closed checks); recovered Python
  programs compile; 74 additional historical checks pass
- Remaining gaps: 18 broader historical checks and the excluded canonical
  acceptance checks require absent local evidence rather than code changes,
  including the cloud transfer manifest, bounded source-adapter output and ACIS
  label source, canonical causal-panel/end-to-end run, and geographic coverage
  table; HRRR-supplemental and RAP implementation files are also still missing
- Next action: recover HRRR-supplemental and RAP tooling, then restore and hash-
  reconcile the canonical evidence paths before any full-history launch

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

### 2026-09-06 — Weather-model next-experiment audit v1

- Status: **AUDIT COMPLETE; FINAL EXPERIMENT NOT RUN**
- Branch: `codex/luna-max-weather-research-audit-v1`
- Scope: read the required research docs and code; reproduce diagnostics; audit source capability and provenance; freeze one next experiment.
- Changed: added the versioned audit directory; preserved the pre-existing exploratory outputs and scripts; no prior artifact was overwritten.
- Verification: requested and follow-up diagnostics reproduced byte-for-byte; source-ablation CSVs reproduced byte-for-byte with only path-dependent manifest differences; focused suite passed 74 tests with 17 warnings using a repository-local temp root because the default Windows pytest temp root was inaccessible.
- Findings: the legacy comparison is not causal because its historical-forecast availability is unproven; geographic-v2 GFS is better against labels while HRRR is slightly worse; 05:00 residual fields exist in the panel but are absent from the V5 training view; the latest NBM attempt stopped before scoring because of source-recheck identity binding.
- Limitations: ACIS is configured as a non-authoritative proxy; V6 availability is uncertified; legacy raw API/run receipts are absent; no retained native TMAX, probabilistic MaxT, MOS, LAMP, or NDFD capability was established.
- Next action: lead approval, repair NBM input identity without recollection, then run only the predeclared residual experiment under a new experiment ID.

### 2026-09-06 — Audit checkpoint

- Commit: `0b7385f` (`research: audit weather model next experiment`)
- Verification recorded in the committed manifest: the requested diagnostics and follow-up diagnostics reproduced byte-for-byte; source-ablation CSVs reproduced byte-for-byte; focused tests `74 passed, 17 warnings` with repository-local pytest temp.
- Remaining action: push this branch, then obtain lead approval before any NBM identity repair or model fitting.

### 2026-09-06 — Lead audit of weather-model research checkpoint

- Status: **PARTIAL PASS FOR EVIDENCE PRESERVATION; MODEL EXECUTION NO-GO**
- Independent verification: committed deliverable/input hashes match; the
  reported focused suite reproduces at 74 passed / 17 pre-existing warnings.
- Corrections: KATL fold 1 has 29 unique exact-05:00 decisions, not 116;
  missing legacy receipts make causality unverifiable rather than proving
  noncausality; the source ablation uses reconstructed full-day maxima that
  differ from V5 remaining maxima on 28 HRRR and 88 GFS rows.
- Gap: the worker did not complete the external NOAA archive/capability audit
  or geographic extraction decomposition. The lead added a bounded official-
  source feasibility audit; the geographic decomposition remains required
  before any source migration.
- Decision: preserve the diagnostics as exploratory. The corrected residual-
  augmentation predeclaration now specifies paired arms, residual missingness,
  one primary CRPS contrast, and frozen advance/reject/inconclusive rules. Do
  not execute until this correction is separately committed and reviewed.
### 2026-09-06 — Legacy Open-Meteo benchmark resolved: HARD DROP

- Recovered the exact legacy construction from Git history: global inputs were
  retrospectively backfilled on 2026-07-05 as GMT daily maxima; HRRR was
  retrospectively backfilled on 2026-07-07 using America/New_York for every
  station; the rolling ridge was produced on 2026-07-08.
- Replayed the exact API parameters against all 647 matched station-dates.
  GFS, ICON, GEM, and ECMWF reproduce exactly for all rows; HRRR reproduces
  within 0.1 F for all rows.
- Confirmed the inputs are full-day maxima over Open-Meteo's stitched
  first-hours series, not forecasts frozen at 05:00. The selected maximum is
  post-decision for 73.0%-94.0% of rows by model, with a median peak 9-10 hours
  after decision.
- Rebuilt the same rolling ridge with fixed-24-hour inputs. On 620 common rows,
  leaked legacy MAE is 1.069 F, V5 is 1.625 F, and fixed-lead ridge is 2.164 F.
  The fixed-lead ridge loses to V5 at all six stations; its equal-station paired
  loss is +0.533 F, bootstrap 95% interval [+0.399, +0.674].
- Decision: remove the legacy score from model ranking and launch-readiness
  claims. Preserve it only as a documented leakage case. The rolling-ridge
  algorithm may be rebuilt later using exact availability-bound V6 inputs.
- Evidence: `reports/research/legacy_openmeteo_validity_v2/REPORT.md` and
  `summary.json`; reproducible program:
  `scripts/research/audit_legacy_openmeteo_validity_v2.py`.
