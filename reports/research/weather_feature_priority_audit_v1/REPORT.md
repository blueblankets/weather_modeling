# Exploratory audit: next V5 weather-feature priority

Status: **EXPLORATORY / AUDIT ONLY**  
Branch: `codex/feature-priority-audit-v1`  
Production-model action: **NONE**  
Candidate-model fitting/scoring: **NONE**

## Decision

Prioritize the next feature work in this order:

1. **B — newly observed weather-state residuals**
2. **C — additional raw forecast variables, but only narrowly targeted variables that V5 does not already encode**
3. **A — ordinary seasonal/calendar features**

The immediate next predeclared experiment should test only the compact
**selected-run temperature-residual family** already materialized in the frozen
panel:

- `hrrr_obs_error_f`
- `gfs_obs_error_f`
- `is_missing_hrrr_obs_error`
- `is_missing_gfs_obs_error`

The second family worth preparing is **observed dewpoint error + short-term
dewpoint tendency**, but it should not enter an experiment until the raw
ASOS/METAR/LCD dewpoint observations have a canonical as-of normalizer and
availability validation. Exact definitions are frozen in
`proposed_feature_definitions.json`.

Do **not** make ordinary month, day-of-year, or broad-season main effects the
next experiment. The current OOF window contains only January 31 through June
29, January is represented by one KLAX station-date, and “JJA” is June only.
After station/rolling-fold, solar-elevation, and local-time controls, calendar
terms explain some **directional bias**, but they do not show a reliable CRPS
effect. A half-year day-of-year harmonic is not identified as an annual cycle;
it can simply act as a smooth chronological trend.

Model-error × season interactions are conceptually more defensible than raw
calendar main effects, because they ask whether a physical forecast error
persists differently by regime. However, the two temperature-residual × season
tests performed here do **not** survive multiplicity control. Therefore even
those interactions should be deferred rather than added to the immediate next
experiment.

## Data and scope

The analysis uses the frozen V5 out-of-fold artifact:

`reports/research/intraday_probability_model_v5_operator_residual/predictions.csv.gz`

- SHA-256: `a2d2a9ab5fc3f9cea681508225f21270d857a640d265a592f642b72f710d6f95`
- OOF decisions: **44,367**
- station-dates: **840**
- stations: **8**
- first OOF date: **2026-01-31**
- last OOF date: **2026-06-29**

Each prediction row was joined by exact
`station,event_local_date,decision_time_utc` key to the corresponding frozen
observation-QC panel under
`data/processed/intraday_probability_observation_qc_v1/`. The V5 model manifest
binds its eight training views and prediction artifact by hash.

The error target throughout this report is the V5 research target
`label_max_temp_f`, an ACIS/NWS-style **non-authoritative proxy**, not a claim
about exact Kalshi settlement. The V5 config itself labels this target as a
non-authoritative weather proxy. No market price, payout, PnL, or candidate
model score was used here.

Definitions used in the diagnostics:

- signed center error = `label_max_temp_f - v5_location_f`; positive means V5
  was too cool;
- absolute center error = absolute signed center error;
- V5 CRPS = the frozen one-degree threshold survival-vector squared error sum;
- statistical block = one `station × event_local_date`;
- all statistical conclusions below are exploratory.

## 1. V5 error structure

### By station

The table below uses equal station-date weighting within each station.

| Station | OOF dates | Signed center error (°F) | Absolute center error (°F) | V5 CRPS (°F) |
|---|---:|---:|---:|---:|
| KATL | 90 | -0.038 | 1.482 | 1.124 |
| KAUS | 60 | -0.433 | 1.462 | 1.018 |
| KBOS | 120 | +0.292 | 1.712 | 1.264 |
| KDEN | 120 | -0.026 | 1.340 | 1.018 |
| KLAX | 150 | +0.181 | 1.210 | 0.926 |
| KMSY | 90 | -1.125 | 1.404 | 0.823 |
| KPHX | 90 | -0.320 | 1.038 | 0.677 |
| KSEA | 120 | +0.096 | 1.355 | 1.044 |

KMSY has the clearest directional warm bias in V5's center; KBOS and KLAX have
cool-center bias on average. Station identity therefore remains an important
part of any bias diagnostic. This is not evidence for hard-coded station
corrections: V5 already fits station-specific residual models.

### By month and broad season

Descriptive equal-station/equal-date summaries show the signed error moving
from too-cool in late winter toward too-warm by late spring/June:

| Month | Station-date blocks | Signed error (°F) | Absolute error (°F) | CRPS (°F) |
|---|---:|---:|---:|---:|
| January | 1 | +2.657 | 2.657 | 2.470 |
| February | 85 | +0.648 | 1.486 | 1.019 |
| March | 226 | +0.071 | 1.344 | 1.002 |
| April | 173 | -0.386 | 1.502 | 1.086 |
| May | 243 | -0.405 | 1.438 | 1.015 |
| June | 112 | -0.584 | 1.230 | 0.799 |

The January row is a single KLAX station-date and is excluded from inferential
calendar tests. Broad-season summaries are similarly unbalanced: DJF has 86
station-dates, MAM 642, and JJA 112; the JJA sample is **June only**.

### By solar regime and local hour

Solar position is already a V5 feature and explains a visibly important part of
the error surface. In the audit bins, station/date-weighted CRPS is about 1.172
at night, 1.007 at low sun, 0.937 at mid sun, and 0.965 at high sun. Absolute
center error is also largest at night (about 1.616°F).

Local time shows a stronger and highly structured pattern. The equal-date CRPS
is roughly 1.24–1.27 from 05:00–09:00 local, then declines through the day to
about 0.49 at 19:00. Signed center error changes from modestly positive around
late morning to materially negative after 15:00. This is expected in a daily-
maximum problem: as observations accumulate, the remaining uncertainty shrinks
and the absorbing observed-maximum constraint becomes more informative.

This is a reason **not** to interpret a raw month association without controlling
for solar/local-time state. V5 already contains `solar_elevation_deg` and first
local-hour sine/cosine terms.

### By forecast age

Forecast-age effects are present but modest relative to the observation-state
signal:

| Model | Selected-cycle age | OOF rows | Blocks | Signed error (°F) | Abs. error (°F) | CRPS (°F) |
|---|---|---:|---:|---:|---:|---:|
| HRRR | ≤1 h | 22,582 | 840 | -0.115 | 1.358 | 0.985 |
| HRRR | 1–2 h | 21,785 | 840 | -0.096 | 1.383 | 1.004 |
| GFS | 3–6 h | 20,540 | 839 | -0.146 | 1.357 | 0.975 |
| GFS | 6–9 h | 22,087 | 835 | -0.079 | 1.380 | 1.008 |
| GFS | 9–12 h | 1,740 | 829 | -0.096 | 1.373 | 1.006 |
| GEFS | 4–6 h | 15,151 | 839 | -0.155 | 1.355 | 0.972 |
| GEFS | 6–9 h | 22,087 | 835 | -0.079 | 1.380 | 1.008 |
| GEFS | 9–12 h | 5,228 | 832 | -0.109 | 1.353 | 0.985 |

The actual selected-cycle age ranges are narrow because of the causal cycle
selection policy: HRRR is 0.75–1.50 h old, GFS 3.5–9.25 h, and GEFS
4.0–9.75 h. This audit does not find a reason to prioritize generic forecast
age over newly observed model error.

## 2. Does season remain after station, sun, clock time, and rolling folds?

Yes for **signed bias**, but not convincingly for **forecast skill**.

The inferential diagnostic excludes the January singleton and uses 44,310 OOF
decision rows / 839 station-date blocks. It is an OLS residual diagnostic, not a
candidate forecasting model. Covariance is clustered by station-date with a
small-sample correction. The controls are:

- `station × V5 rolling fold` fixed effects;
- a cubic B-spline of `solar_elevation_deg` (`df=5`, degree 3);
- first and second local-time harmonics.

Calendar terms are added only for the exploratory hypothesis test.

| Outcome | Month omnibus p | Broad-season omnibus p | DOY sin/cos joint p |
|---|---:|---:|---:|
| Signed center error | **0.00327** | **0.02391** | **4.12e-7** |
| Absolute center error | 0.24269 | 0.55970 | **0.01009** |
| V5 CRPS | 0.25199 | 0.16224 | 0.16313 |

Interpretation:

1. There is a real-looking **directional drift** in V5 center error over this
   particular February–June interval.
2. Discrete month/season terms do **not** explain a statistically clear change in
   absolute error or CRPS after the controls.
3. A two-term day-of-year harmonic is associated with absolute error, but there
   is no full annual cycle in the OOF sample. On a February–June-only support,
   sine/cosine DOY can represent a smooth monotone time trend, changes in V5 fold
   composition, changing weather-regime mix, or genuine seasonality. These are
   not separately identified here.
4. Rolling-fold structure and calendar are strongly entangled. Several
   station-folds lie almost entirely within one month; for example, consecutive
   KLAX folds are essentially March, April, May, and June. Fixed effects reduce
   but cannot create missing cross-season support.

### Multiple comparisons

Pairwise calendar contrasts were Holm-adjusted within family. For signed bias,
the clearest adjusted differences were February vs April (`p=0.0222`), February
vs May (`p=0.00364`), February vs June (`p=0.000702`), March vs May
(`p=0.0222`), and March vs June (`p=0.00490`). The DJF-vs-JJA signed-bias
contrast had Holm `p=0.0189`. No month pair for absolute error survived Holm;
all broad-season absolute-error pairwise adjusted p-values were 1.0.

These comparisons reinforce the same conclusion: the strongest “seasonal”
evidence is a center-bias direction change, not a demonstrated gain in the
probabilistic objective.

### Are model-error × season interactions better supported?

They are a better **scientific specification** than naked month effects, but the
current sample does not support adding them now.

Using the same controls and station-date clustered covariance:

- `gfs_obs_error_f × broad_season`: raw joint p = 0.1578; Holm-adjusted across
  the two residual families = **0.3156**;
- `hrrr_obs_error_f × broad_season`: raw joint p = 0.5921; Holm-adjusted =
  **0.5921**.

The corresponding conditional main-residual slopes are also not conventionally
significant in this diagnostic (`gfs_obs_error_f` p = 0.310; `hrrr_obs_error_f`
p = 0.109). This is important: ranking the temperature-residual family first is
a recommendation for the **next controlled test**, based on its causal novelty,
coverage, independence, and low implementation cost. It is not a claim that the
OOF diagnostic has already demonstrated incremental predictive value.

Therefore the correct current conclusion is stronger than “only interactions
are defensible”: **ordinary calendar main effects are not justified for the
next experiment, and the currently testable residual×season interactions are
not justified either.** If calendar is revisited on a full-year or later-date
locked sample, interactions with a physical error state should be preferred to
standalone month/day-of-year terms.

## 3. What V5 already knows

The V5 trainer already uses:

- HRRR/GFS/GEFS remaining-day temperature departures from the operator base;
- GEFS temperature spread;
- current-minus-observed-max, time since max, near-max persistence;
- 30- and 60-minute observed temperature slopes;
- observed temperature minus **forecast HRRR dewpoint**;
- HRRR 10-m **wind speed** (`hypot(u,v)`);
- HRRR total cloud cover;
- model disagreement;
- solar elevation and local-time harmonics;
- source missingness.

See `configs/intraday_probability_model_v5_operator_residual.json:38-69` and
`scripts/research/train_intraday_probability_model_v5_operator_residual.py:118-162`.

This materially changes the A/B/C decision. “Add raw dewpoint, wind, and cloud”
is not a new feature program: V5 already has forecast dewpoint, wind magnitude,
and cloud. A broad raw-forecast expansion is likely to duplicate existing state
unless it adds a missing mechanism such as wind **orientation**, vertical
stability, or a causally new model source.

## 4. Field-family audit

The complete representation-by-representation matrix is in
`coverage_table.csv`. Key findings follow.

### Temperature

This is the only observed-state family that is already mature in the frozen V5
gold panel.

- `current_temp_f`: 44,367 / 44,367 OOF decisions, all 8 stations.
- `hrrr_obs_error_f`: 33,463 / 44,367 = **75.42%**.
- `gfs_obs_error_f`: 44,367 / 44,367 = **100%**.
- `temp_slope_30m`: **89.14%**.
- `temp_slope_60m`: **90.30%**.

The panel builder constructs the residual as the current observed temperature
minus the **same causally selected model cycle's latest temperature forecast
valid at or before the decision**. The selected cycle itself must be available
by the decision. See
`scripts/research/build_intraday_probability_panel_v2.py:284-300,380-408,459-664`
and `build_intraday_probability_panel_causal_v1.py:392-420`.

V5 does **not** use `hrrr_obs_error_f` or `gfs_obs_error_f`, despite using many
of the raw temperature-state components. This is the cleanest new information
family because the observation arrives after the model initialization and the
residual directly measures how the selected run is already failing locally.

### Dewpoint / humidity

The selected HRRR forecast dewpoint is already materialized at 75.42% OOF
coverage and V5 already uses it through `current_temp_f - hrrr_supp_dewpoint_f`.
That is **not** an observed dewpoint residual: it mixes observed temperature with
forecast dewpoint.

NOAA ASOS/METAR/LCD raw archives have been collected, but the canonical current
observation normalizer used by the V5 panel accepts only `temperature_2m`.
Observed dewpoint therefore has no validated gold as-of coverage yet. The next
useful moisture feature is observed-dewpoint minus selected-run forecast
dewpoint, not another copy of raw forecast dewpoint.

### Cloud / ceiling

HRRR total cloud cover is already in V5 at 75.42% OOF coverage. Raw METAR/SPECI
payloads capable of describing sky/ceiling state have been collected, but there
is no canonical as-of cloud/ceiling field in the V5 panel; GOES cloud features
are not implemented.

Do not define a numeric “cloud residual” as station ceiling/sky cover minus
HRRR entire-atmosphere total cloud percentage. Those are different physical
quantities. A future experiment should first define a semantically matched
low-cloud/ceiling regime or categorical model-observation mismatch.

### Wind vector

HRRR `u` and `v` are materialized at 75.42% OOF coverage, but V5 collapses them
to wind speed. Thus raw vector orientation is one of the few low-cost C-family
features with genuine novelty. It is especially plausible at KDEN and coastal
stations, but it contains no information that arrived after the HRRR run was
initialized.

Observed wind exists in the raw METAR/LCD source layer but lacks the canonical
causal parser. An observed-minus-HRRR **vector** residual would be more
informative than raw direction once that parser exists.

### Pressure and pressure tendency

Raw station observations are available in source products but not in the V5
gold layer. The current compact HRRR supplemental package contains dewpoint,
u/v wind, and total cloud cover—not pressure. Therefore an observation-minus-
forecast pressure residual is **blocked** until both sides are normalized with
matching pressure definitions. A causal observed pressure tendency could be
implemented sooner, but it is still parser work.

### Precipitation

There is no selected-run, causally aligned intraday precipitation field in the
V5 package. Legacy daily precipitation collectors are not a substitute.
Observed trace/accumulation semantics and forecast accumulation windows must be
matched exactly before a residual is meaningful. This is high-cost and should
not be next.

### Nearby / upwind stations

The auxiliary foundation has frozen three long-lived LCD neighbors within
150 km of each settlement station and collected settlement/neighbor LCD/HOMR
raw data. However, there is no gold decision-time as-of neighbor materializer
or dynamic upwind selector. The strongest eventual spatial feature is likely a
same-run **neighbor model-error** or flow-weighted residual, rather than raw
neighbor temperature. This is highly novel but higher cost than the current
temperature residual.

## 5. Availability and leakage audit

The V5 panel enforces the right **logical** causal gates:

- observation time <= decision;
- observation assumed-availability time <= decision;
- selected model cycle assumed-availability time <= decision;
- latest available cycle within model staleness bounds;
- forecast valid-time identity checks;
- labels must not be available at the decision.

However, historical source receipt is not fully certified. The HRRR-Zarr
contracts explicitly state that archive `Last-Modified` is not guaranteed to be
operational publication time. The V6 adapter marks HRRR-supplemental historical
availability `certified: false` and uses a configured 45-minute delay assumption
(`configs/intraday_probability_forecast_adapter_v6.json:136-190`). The data
foundation's gold standard is stricter: later revisions must not enter earlier
rows, every feature needs a known availability time, and unknown availability
must fail closed (`reports/research/intraday_data_foundation_v1/COLLECTION_PLAN.md:68-83,115-128`).

Therefore this audit describes the existing temperature residuals as
**causal under the locked historical delay assumptions**, not as
receipt-timestamp-certified historical features. Any next predeclaration should
state this limitation explicitly.

## 6. Ranked candidate families

Ratings are qualitative and exploratory. “Post-init information” means weather
information that can arrive after the selected forecast run was initialized.

| Rank | Candidate family | Causal coverage | Post-init information | Independence from V5 | Station relevance | Implementation cost |
|---:|---|---|---|---|---|---|
| **1** | **Current temperature − selected-run temperature residuals (HRRR/GFS)** | **High: GFS 100%, HRRR 75% OOF** | **Very high** | **High** | **All stations** | **Low** |
| **2** | **Observed dewpoint residual + 60-min tendency** | Unknown until parser; forecast side 75% | **Very high** | **High** | All; especially humid/coastal/desert PBL regimes | Medium |
| 3 | Observed wind-vector residual/tendency | Unknown until parser | Very high | High | KDEN, coastal, frontal regimes | Medium |
| 4 | Raw HRRR u/v orientation | 75% | Low | Medium: speed already in V5 | KDEN/coastal strongest | Low |
| 5 | Observed ceiling/cloud mismatch | Unknown until parser | Very high | High | Coastal/cloud-sensitive | Medium-high |
| 6 | Observed pressure tendency | Unknown until parser | High | High | Front-sensitive | Medium |
| 7 | Nearby/upwind station residual state | Raw source coverage broad; gold coverage unbuilt | Very high | Very high | Front/coastal/terrain | High |
| 8 | Precipitation state/residual | Unbuilt | High | Medium-high | Convective/humid regimes | High |
| **9** | **Ordinary month/day-of-year main effects** | Calendar itself 100% | **None** | **Low**: overlaps solar/time/fold chronology | Unclear | Low |

The ranking deliberately penalizes a feature that is easy to compute if it does
not contain genuinely new causal information. Calendar terms are nearly free to
implement, but that does not make them high-value features.

## 7. Recommended next experiment families

### Family 1 — run next: selected-run temperature residual

Use exactly the four columns defined in `proposed_feature_definitions.json`:

1. `hrrr_obs_error_f`
2. `gfs_obs_error_f`
3. `is_missing_hrrr_obs_error`
4. `is_missing_gfs_obs_error`

The two residuals are already present in the frozen panel, are excluded from V5,
have explicit selected-run lineage, and measure information arriving after
forecast initialization. Any future candidate evaluation must still be a new
predeclared experiment with fold-local missing-value handling and no reuse of
these exploratory findings to tune post-result thresholds or interactions.

This report does **not** score that candidate.

### Family 2 — prepare, then test separately: observed dewpoint error + tendency

Only after a canonical observed-dewpoint parser passes as-of/leakage validation,
predeclare:

1. `hrrr_dewpoint_obs_error_f`
2. `dewpoint_slope_60m_f_per_h`
3. their two explicit missingness indicators.

This is preferable to adding raw forecast dewpoint because V5 already has raw
HRRR dewpoint information. It also preserves the main principle behind family
1: **measure what the atmosphere has revealed since the model run initialized**.

If observation parsing must be deferred, the best C-family fallback is a tiny
HRRR wind-orientation experiment using the already materialized `u` and `v`
components. It should be treated as a fallback, not as equal priority to the
observation residual family.

## 8. What not to do next

1. Do not add month + day-of-year + season together. They are redundant and the
   current OOF support is not a full annual cycle.
2. Do not interpret the February–June signed-bias drift as evidence that a
   calendar feature will improve CRPS.
3. Do not add temperature-residual × season interactions in the immediate next
   experiment; the current interaction tests are not significant after Holm.
4. Do not add raw HRRR dewpoint, wind **speed**, or cloud as “new” variables;
   V5 already uses them.
5. Do not subtract unlike cloud/pressure/precipitation definitions to manufacture
   a residual.
6. Do not use a later forecast cycle, later METAR revision, final CLI/LCD value,
   Kalshi payout, or market price to build a weather feature.
7. Do not treat historical archive timestamps as certified operational receipt
   times where the source contract explicitly says otherwise.

## Reproducibility artifacts

- `analysis.py` — audit-only reconstruction and diagnostics; no candidate-model
  fitting or scoring.
- `exploratory_error_by_factor.csv` — station/month/season/solar/local-hour/
  forecast-age descriptive error summaries.
- `exploratory_factor_contrasts.csv` — exploratory station-date-clustered simple
  factor contrasts with within-factor Holm correction.
- `forecast_age_by_model.csv` — HRRR/GFS/GEFS age-bin diagnostics.
- `seasonality_tests.json` — controlled station-fold/solar/local-time calendar
  tests plus temperature-residual × season diagnostics.
- `calendar_pairwise_holm.csv` — all controlled month and broad-season pairwise
  contrasts with station-date clustered 95% intervals and within-outcome/factor
  Holm correction.
- `frozen_panel_coverage.csv` — exact OOF coverage for fields already present in
  the frozen panel.
- `coverage_table.csv` — machine-readable family/representation availability,
  leakage, independence, relevance, and cost audit.
- `proposed_feature_definitions.json` — exact proposed next-family definitions
  and causal gates.

## Source-lineage evidence used

- V5 feature contract:
  `configs/intraday_probability_model_v5_operator_residual.json:38-69`.
- V5 transformations:
  `scripts/research/train_intraday_probability_model_v5_operator_residual.py:118-162`.
- Observation parsing/gating:
  `scripts/research/build_intraday_probability_panel_v2.py:304-349,459-517`.
- Forecast cycle selection and residual construction:
  `scripts/research/build_intraday_probability_panel_v2.py:284-300,380-408,519-664`.
- Current-valid selected-run forecast semantics:
  `scripts/research/build_intraday_probability_panel_causal_v1.py:392-420`.
- HRRR supplemental variables and historical timestamp limitation:
  `configs/hrrr_zarr_supplemental_variables_v1.json:27-131`.
- GFS/GEFS current collectors are temperature-only:
  `configs/gfs_gdex_every_cycle_v1.json:3-52` and
  `configs/gefs_operational_every_cycle_v1.json:3-22`.
- Historical HRRR supplemental availability assumption:
  `configs/intraday_probability_forecast_adapter_v6.json:136-190`.
- Raw ASOS/METAR/neighbor source readiness:
  `reports/research/intraday_data_foundation_v1/SOURCE_MATRIX_2018.md:18-33`.
- Required as-of and leakage gates:
  `reports/research/intraday_data_foundation_v1/COLLECTION_PLAN.md:68-83,115-128`.
- Frozen neighbor graph contract:
  `configs/intraday_auxiliary_bronze_v1.json:13-43`.

## Final audit verdict

**B should be the next feature-work priority.** The already-materialized
temperature observation-minus-selected-run residual is the highest-value,
lowest-cost test because it captures genuinely new local information after model
initialization and is absent from V5.

**C should be selective, not broad.** Raw HRRR wind orientation is the clearest
cheap fallback; most obvious raw forecast state is already in V5, while pressure
and precipitation require new causal source work.

**A should not be prioritized.** The current sample contains directional
calendar drift but not a robust month/season effect on CRPS, lacks half the
annual cycle, and is entangled with rolling chronology. Model-error × season is
the more defensible eventual formulation, but even those interactions do not
have enough evidence in this OOF window to enter the next experiment.
