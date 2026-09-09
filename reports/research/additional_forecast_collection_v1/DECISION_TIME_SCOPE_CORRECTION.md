# Additional forecast collection v1 — decision-time scope correction

Date: 2026-09-07

## Verdict

The existing 480-object LAV plan is **superseded for project-wide collection**.
It was intentionally narrowed to five UTC source hours around a 05:00-only
station-local research slice. Treating that single time as the basis for source
acquisition is a legacy/testing assumption. The checked-in current intraday
panels instead cover a broader 05:00-through-19:00 local surface at 15-minute
spacing, and source-cycle eligibility is resolved per decision downstream. The
already collected objects remain valid NOAA source bytes, but the five-cycle
plan is not a valid general LAV source layer.

The corrected collection policy is to retain every hourly LAV source-cycle
archive object for July 2018 through June 2026 (00:30Z through 23:30Z each
month), and to perform decision-time/as-of selection downstream.

## Evidence from the current repository

There is no single project-wide canonical decision timestamp that justifies
source-cycle pruning around 05:00.

* `configs/intraday_probability_panel_v1.json:5-6` labels itself a five-day KLAX
  causal sample. Its research panel grid is explicitly 05:00 through 19:00 at
  15-minute spacing (`:21-33`). This is a panel/model surface, not a source
  archive definition.
* `configs/intraday_probability_panel_v2_pilot.json:3-10` is a KLAX pilot and
  likewise materializes 05:00 through 19:00 at 15-minute spacing (`:11-20`).
* Reserved/validation station panels such as
  `configs/intraday_probability_panel_v4_kmsy.json:1` repeat that same
  experiment-specific 05:00-19:00 grid.
* `configs/intraday_probability_model_v3_dense_katl_validation.json:3-6` is an
  explicit station validation model; its `decision_grid` at `:11` is therefore
  not a project-wide source-collection contract.
* `configs/intraday_observation_lcd_fallback_v2_pilot.json:26-33` calls its
  05:00-19:00 range a `decision_coverage_audit`, again scoped to the pilot.
* By contrast, the forecast source adapter describes its canonical table as raw
  forecast records keyed by model/member/station/cycle/forecast-hour/valid-time
  (`configs/intraday_probability_forecast_adapter_v6.json:5,59-70`). It stores
  source cadence separately (`:76-95`) and does not define the reusable source
  layer by one decision time.
* `scripts/research/build_intraday_probability_panel_v2.py:710-744` converts each
  configured local decision timestamp to UTC at panel-build time, and
  `:835-838` performs forecast and observation availability selection against
  that decision timestamp. This is the correct downstream location for exact
  decision-time/as-of filtering.

References elsewhere such as `local_minutes_since_0500`, 05:00 geographic
source-readiness experiments, and V5/V6 model-specific grids are not evidence
that **05:00 alone** should define or prune the project-wide source-acquisition
layer.

## Corrected LAV source-cycle scope

The LAV archive is hourly. The general reusable source layer therefore keeps
all 24 nominal `HH30z` monthly archive objects rather than preselecting five
hours.

Planned interval: 2018-07 through 2026-06 inclusive = 96 months.

* Corrected archive hours/month: 24 (`00:30Z` ... `23:30Z`).
* Corrected monthly archive objects: 96 × 24 = **2,304**.
* Superseded objects: 96 × 5 = **480**.
* Scope expansion: **4.8×** the old object count.
* Calendar days in interval: **2,922**.
* Expected canonical station-runs before genuine upstream gaps:
  2,922 × 24 × 20 = **1,402,560**.
* At the historical standard 25 TMP horizons, expected temperature forecast
  values before genuine upstream gaps: **35,064,000**.

A fresh HEAD inventory has now completed for all 2,304 corrected objects with
**zero missing objects** and **25,317,451,620 exact compressed source bytes**.
The corrected immutable plan is
`reports/research/additional_forecast_collection_v1/frozen_collection_plan_full_source.json`,
SHA-256
`b1e939b5328046daebf505a59b059c209b633d2696b8a6df02eef5d81de1290f`.
Object existence and identity remain fail-closed; no missing archive hour may be
silently synthesized.

## Lineage and reuse

The old frozen plan remains immutable historical evidence:

* `reports/research/additional_forecast_collection_v1/frozen_collection_plan.json`
* SHA-256: `00f258a981e3e74676c0b6fb424823dfd71e96937bd51c5538b6224165b5c513`

The 311 accepted objects already present under
`data/external/additional_forecast_collection_v1/lamp_lav` are not invalidated
as **raw NOAA source evidence** by this scope correction. Their raw gzip bytes
may be reused under the superseding plan only after source URL/HTTP identity,
local source size/SHA-256, predecessor acceptance identity, and corrected-plan
membership are revalidated. Their legacy extracted JSONL files are preserved as
historical artifacts but do not count as corrected-plan completion: the current
collector reparses verified raw bytes into schema-v2 `extracted_v2/` records and
records an atomic `reextracted_accepted` supersession event rather than
pretending the old plan hash or extraction contract was the new one.

## Governing rule

Forecast source collection should preserve the reusable causal source surface;
decision-time/as-of filtering belongs downstream unless an explicit, justified
collection constraint says otherwise.
