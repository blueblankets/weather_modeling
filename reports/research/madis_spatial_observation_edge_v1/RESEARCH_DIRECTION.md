# MADIS Spatial Observation Edge V1

Status: **APPROVED RESEARCH DIRECTION — NOT A PRODUCTION INPUT**
Added: **2026-09-09**

## Research question

Test whether causal, high-frequency MADIS observations surrounding each Kalshi
settlement station add information beyond the corrected frozen weather comparator.

The core hypothesis is **not** that MADIS provides a secret or faster copy of the
settlement-station temperature. The current pipeline already has dense target-
station temperature state. The hypothesis is that nearby/upwind observations can
identify local atmospheric changes before they are fully reflected at the target
station or in an earlier numerical forecast run.

Examples include:

- a marine push or sea-breeze front approaching a coastal airport;
- a cold/warm boundary propagating toward the settlement station;
- observed moisture or wind changes inconsistent with the selected HRRR/GFS run;
- cloud/radiation deficits reducing remaining daytime heating;
- spatial temperature residuals that show the model is wrong coherently upstream.

## Why this can be incremental

The corrected intraday model already contains target-station current/max
temperature state, short-term temperature slopes, forecast remaining maxima,
same-time HRRR/GFS temperature residuals, forecast dewpoint/wind/cloud, ensemble
state, solar/time variables, and missingness controls. Therefore another raw MADIS
temperature reading at the target station is expected to have low incremental
value.

MADIS is potentially useful because it aggregates dense surface networks and can
materialize observed spatial state that is currently missing from the canonical
feature panel.

## Priority feature families

Ranked initial hypotheses:

1. **Nearby/upwind temperature innovation and spatial gradients — HIGH**
   - observation minus same-valid-time selected forecast;
   - distance/elevation-adjusted residual field;
   - upwind versus downwind residual contrast;
   - coast-to-inland gradient where relevant;
   - 15/30/60-minute gradient change and boundary propagation.

2. **Observed moisture state — HIGH**
   - dewpoint and dewpoint-depression innovation;
   - spatial moisture gradient;
   - 15/30/60-minute moisture tendency;
   - interactions with temperature innovation and local solar regime.

3. **Observed wind/advection state — HIGH-MEDIUM**
   - u/v wind innovation;
   - wind shifts and convergence;
   - dynamically weighted upstream station summaries;
   - approximate boundary/advection arrival time.

4. **Observed solar-radiation deficit — MEDIUM-HIGH where coverage permits**
   - observed versus clear-sky/model-expected radiation;
   - integrated 15/30/60-minute radiation deficit;
   - use only networks with stable, auditable historical coverage.

5. **Pressure tendency / cloud / ceiling / visibility / present weather — MEDIUM**
   - test only where source coverage and causal availability are sufficient.

6. **Target-station MADIS OMO/ASOS temperature — LOW incremental priority**
   - useful for provenance/latency validation and redundancy;
   - do not assume it adds predictive information already absent from the panel.

## Frozen experiment design

Do not rewrite or retrain the corrected C0 comparator merely to add MADIS.

Build a separate augmentation keyed by:

`(station, event_local_date, decision_time_utc)`

for the canonical 57 civil-local decision points from 05:00 through 19:00. The
same as-of logic must later support arbitrary event-driven decisions.

Freeze at least these arms before scoring:

- **S:** spatial temperature innovations/gradients;
- **M:** observed moisture + wind innovations;
- **SM:** combined S + M;
- **R:** radiation deficit only if coverage clears a predeclared threshold.

Keep duplicate target raw temperature out of the incremental arms except as an
explicit control. Test incremental value by fitting a second-stage correction to
`Y - C0` or by fold-local orthogonalization against the frozen C0 feature set.

Use the existing chronological folds, embargoes, date weighting, CRPS scoring,
station-equal aggregation, and station-date block bootstrap. Dense intraday rows
from one day must not be treated as independent samples.

No market prices, payouts, or contract outcomes may be model inputs.

## Causal availability requirement

Historical MADIS files are not automatically point-in-time truth. Observation
time alone is insufficient because MADIS can ingest delayed observations and can
later recover observations into historical files.

Every accepted observation must satisfy both:

`observation_time_utc <= decision_time_utc`

and

`qualified_first_available_time_utc <= decision_time_utc`.

If first-ingest/publication time cannot be reconstructed or conservatively
bounded for a source, that source is **not eligible for the primary causal
backtest**. Do not use a finalized historical archive as if all rows were visible
at their observation timestamps.

Retain network, station identifier, coordinates, elevation, QC state,
observation time, qualified availability time, raw object identity, and parser
identity for every materialized feature.

## Access and licensing guardrail

Research-level MADIS access must not be interpreted as permission to use every
restricted dataset for real-money trading.

- Prefer unrestricted/public MADIS sources first, including public OMO/1-minute
  ASOS and Category-3/full-distribution surface networks.
- Treat Category-2/2* research-restricted mesonet data as **research-only** until
  MADIS gives written confirmation that the intended live Kalshi trading/model
  use is permitted.
- Do not use proprietary restricted real-time Aircraft Based Observations for
  live trading without explicit written permission. NOAA's aircraft restrictions
  explicitly limit commercial access/use.
- Do not redistribute non-full-distribution observations.

Official references:

- MADIS restrictions: https://madis.ncep.noaa.gov/madis_restrictions.shtml
- MADIS mesonet providers: https://madis.ncep.noaa.gov/mesonet_providers.shtml
- MADIS OMO / 1-minute ASOS: https://madis.ncep.noaa.gov/madis_OMO.shtml
- MADIS surface processing/latency: https://madis.ncep.noaa.gov/madis_sfc.shtml
- MADIS database/QC latency: https://madis.ncep.noaa.gov/madis_database.shtml
- Aircraft restrictions: https://madis.ncep.noaa.gov/acars_restrictions.shtml

## Promotion gate

MADIS is promoted only if a frozen incremental arm improves the corrected
comparator on held-out station-date blocks with practically meaningful effect,
uncertainty that supports the gain, no material station-level failure hidden by
pooling, and fully causal availability evidence.

Extra coverage, cleaner QC, lower missingness, or an appealing physical story is
not by itself evidence of predictive edge.

