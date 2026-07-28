# NBM Timestamp-Native Feature Development Pre-Registration

## Status and scope

**Design status:** locked pre-access. The original
fixed-weight screen was frozen before decoding any NBM temperature value for
the panel below. This amendment freezes the decisive rolling-Ridge comparison
before that comparison is evaluated. The evaluator must not open collected
panel values until the parent integration updates and verifies the policy hash
pins.

This experiment asks one decisive question:

> In a strictly causal station-level walk-forward model, does adding
> timestamp-native NBM improve daily-maximum predictions over the same model
> trained with timestamp-native HRRR and GFS alone?

The original fixed 50/50 HRRR-GFS versus 37.5/37.5/25 HRRR-GFS-NBM comparison
is retained as a diagnostic. It cannot determine the development pass.

This is a feature screen, not a trading backtest and not evidence of market
alpha. It must not read prices, order books, candles, Kalshi settlement values,
or market outcomes.

The experiment does **not** touch the currently sealed geographic replication
in `configs/geographic_rich_native_transfer_v1.json`: KAUS, KMDW, KDFW, KLAS,
KMSP, KMSY, KOKC, and KSAT for 2026-04-01 through 2026-06-30. Those
station-dates remain reserved for their already-locked policy.

Archive reconnaissance before this design was limited to directory listings,
HTTP headers, and one GRIB index. No station forecast value or verifying
temperature was decoded.

## Why NBM is not an independent ensemble member

NBM is a statistically post-processed blend of other guidance, not another
independently initialized numerical weather prediction member. NOAA describes
it as calibrated guidance made from both NWS and non-NWS model output. NOAA
also states that NBM ingests and bias-corrects available model guidance and
assigns weights to the inputs. Its published temperature lineage includes
high-resolution and ensemble systems, and NBM v4.1 calibrated daily MaxT/MinT
inputs to METAR observations.

Consequences for this experiment:

1. NBM shares atmospheric initial conditions, model families, observations,
   and post-processing targets with HRRR/GFS and related guidance.
2. Its error cannot be counted as an independent ensemble draw.
3. Adding NBM at equal weight to HRRR and GFS would double-count overlapping
   information and artificially suggest more ensemble diversity than exists.
4. This experiment therefore tests NBM as a **correlated calibrated
   meta-model correction**, with a fixed 25% shrinkage weight, rather than as a
   third independent member.
5. NBM spread, percentiles, or any implied member count are outside this
   experiment. Only deterministic 2 m temperature is used.

## Fixed data lineage

### NBM source and version regime

Use only the public NOAA Open Data Dissemination GRIB2 archive:

`s3://noaa-nbm-grib2-pds`

For this experiment, the exact object pattern is:

```text
blend.YYYYMMDD/CC/core/blend.tCCz.core.fXXX.co.grib2
blend.YYYYMMDD/CC/core/blend.tCCz.core.fXXX.co.grib2.idx
```

`CC` is the two-digit UTC NBM cycle, `XXX` is the three-digit forecast
projection, and `co` is the CONUS domain.

The panel is confined to NBM v4.1. NOAA implemented v4.1 beginning with the
2023-01-17 12Z cycle and v4.2 beginning with the 2024-05-15 12Z cycle. No
forecast initialized before v4.1 or at/after v4.2 may enter the experiment.
This avoids silently pooling forecasts produced by different NBM versions.

The required GRIB index record is the deterministic record matching exactly:

```text
:TMP:2 m above ground:XXX hour fcst:
```

It must not have a trailing qualifier such as `ens std dev`. For example, the
2023-01-17 13Z f024 index contains adjacent deterministic and ensemble
standard-deviation records; only the former is admissible. The byte range
starts at the deterministic record's offset and ends one byte before the next
index record's offset.

### HRRR and GFS comparators

Use NOAA-native HRRR CONUS and GFS 0.25-degree objects under the same source,
range-extraction, station-grid, and availability rules already established by
`scripts/research/collect_noaa_native_core_t24.py`. Open-Meteo historical,
Open-Meteo single-run, reconstructed daily files, and legacy five-model files
are prohibited.

### Availability certificate and gate

Nominal initialization time is not proof that a forecast was available. For
each model run and every forecast projection used to construct a local-day
maximum:

1. Issue `HEAD` for both the GRIB2 object and its `.idx`.
2. Persist the full URL/key, model, nominal cycle, forecast projection,
   valid time, HTTP status, `Last-Modified`, `ETag`, and `Content-Length` for
   both objects.
3. Set the projection availability time to the later of the GRIB2 and index
   `Last-Modified` values.
4. Set the run/day availability time to the latest projection availability
   time across every projection used in that local day.
5. Require

   ```text
   run_day_available_at + 15 minutes <= decision_time_utc
   ```

6. Select the latest nominal model cycle that passes the complete gate.
   Selection is made independently for NBM, HRRR, and GFS.

A run with one missing projection, missing index, missing metadata field, a
non-200 `HEAD`, or an object that misses the 15-minute margin is unavailable.
It cannot be repaired with a later cycle, interpolated from neighboring
forecast hours, or replaced by another provider.

The index download must return HTTP 200. Each GRIB byte-range request must
return HTTP 206 with the exact requested `Content-Range`. Persist SHA-256 for
the complete index body and extracted GRIB message, plus the response ETag.
Before evaluation, repeat `HEAD` and fail closed if an ETag or content length
has changed.

`Last-Modified` certifies availability in the public AWS mirror, not merely
theoretical production at NOAA. The 15-minute margin is deliberately
conservative and matches the sealed native policy.

## Fixed development panel

### Stations

Use exactly three original core stations:

| Station | Location | Time zone | Latitude | Longitude |
| --- | --- | --- | ---: | ---: |
| KATL | Atlanta Hartsfield-Jackson | America/New_York | 33.6407 | -84.4277 |
| KDEN | Denver International | America/Denver | 39.8561 | -104.6737 |
| KLAX | Los Angeles International | America/Los_Angeles | 33.9425 | -118.4081 |

These stations provide humid-subtropical, high-plains, and marine/coastal
regimes. They are not members of the sealed eight-city geographic panel.
Station coordinates, time zones, and nearest-grid selection are frozen; no
station substitution or coordinate tuning is allowed.

### Dates

Use exactly 120 target dates: for every month from 2023-02 through 2024-01,
use local calendar days:

```text
02, 05, 08, 11, 14, 17, 20, 23, 26, 28
```

This yields 360 scheduled station-dates and distributes observations across
all seasons while remaining wholly inside NBM v4.1. There is no random
sampling and no date may be added after results are observed.

### Decision timestamp and local day

For target local date `D`:

1. Construct local midnight immediately after `D` in the station's IANA time
   zone.
2. Convert that timestamp to UTC.
3. Subtract exactly 24 elapsed hours. That is `decision_time_utc`.
4. The target interval is `[D 00:00 local, D+1 00:00 local)`.

This definition is unambiguous on daylight-saving transitions. Forecast
valid times are converted from UTC to the station time zone, and all hourly
valid times whose local date is `D` are used. A 23- or 25-hour local day is
not coerced to 24 observations.

For each model, convert Kelvin to Fahrenheit without intermediate rounding,
select the nearest model grid point to the frozen station coordinates, and
take the maximum instantaneous 2 m temperature across the target interval.
No lapse-rate adjustment, spatial search, bilinear interpolation, or
post-hoc station bias correction is allowed.

## Weather-only target

The target is the exact-station local-calendar-day maximum dry-bulb
temperature from NOAA/NCEI Local Climatological Data (LCD), in degrees
Fahrenheit. Persist the raw NOAA row, station identifier, target date,
retrieval timestamp, and source URL.

For a prediction on target date `D`, only exact-station NOAA LCD targets with
`target_date < D` may enter that station's training window. The NOAA LCD target
for `D` is withheld until both predictions for `D` have been generated and is
then used only for scoring. Kalshi `expiration_value`, `settlement_value`,
market labels, and ACIS values are prohibited as target substitutes. ACIS may
be retained only as a separately labelled integrity cross-check and can never
overwrite NOAA LCD.

If NOAA LCD is missing or nonnumeric, that station-date is missing. No METAR
reconstruction, neighboring station, Kalshi value, interpolation, or manual
correction may replace it after the panel is opened.

## Frozen model comparisons

There is one baseline feature set and exactly **one** NBM-augmented candidate
feature set. Both comparisons use the same complete station-date inputs.

### Diagnostic fixed-weight screen

For each valid station-date, let:

```text
H = timestamp-native HRRR local-day maximum
G = timestamp-native GFS local-day maximum
N = timestamp-native NBM local-day maximum
B = 0.50 * H + 0.50 * G
C = B + 0.25 * (N - B)
  = 0.375 * H + 0.375 * G + 0.25 * N
```

`B` is the fixed diagnostic baseline and `C` is its sole diagnostic candidate.
The fixed 25% NBM weight recognizes that NBM is correlated with the inputs
represented in `B`. This screen is reported independently and cannot pass or
fail the decisive experiment.

### Decisive causal rolling-Ridge screen

Fit separate models for each station and prediction target date. The baseline
features are exactly `[H, G]`; the candidate features are exactly `[H, G, N]`.
The target is NOAA LCD daily maximum.

For each station and prediction date `D`:

1. Start from complete station-date rows with `target_date < D`.
2. For every possible training target, derive
   `outcome_available_at_utc` as UTC(local midnight immediately after that
   target date) using the station's frozen IANA timezone. Require

   ```text
   outcome_available_at_utc + 24 elapsed hours
       <= prediction_decision_time_utc
   ```

   A row that passes the date comparison but fails this availability-lag gate
   is excluded from training. The exact 24-hour boundary is eligible.
3. Retain at most the most recent 60 eligible observations.
4. Require at least 40 observations; otherwise `D` is training-only warm-up
   and receives no prediction.
5. Use the identical training target rows for baseline and candidate.
6. Separately standardize each model's features using population mean and
   population standard deviation (`ddof=0`) from its training window only.
   A constant training feature is represented by standardized zero and gets a
   zero coefficient.
7. Fit Ridge with an unpenalized intercept and fixed `alpha = 1.0`. Alpha is
   never tuned. No cross-validation, candidate search, or evaluation-period
   selection is permitted.
8. Generate both predictions for `D` before exposing its target to either
   model.

With all 120 dates complete, the first 40 dates per station are warm-up and
the remaining 80 dates enter the decisive comparison. If source exclusions
leave the minimum permitted 114 complete dates, at least 74 prediction dates
and 222 station-date predictions must remain. The sparse frozen schedule makes
every intended prior row at least 24 hours old; the closest intended rows land
exactly on the inclusive boundary.

The candidate count is one. Prohibited alternatives include:

- other NBM weights;
- NBM-only forecasts;
- station-, month-, season-, or regime-specific weights;
- any feature set other than the frozen `[H, G]` and `[H, G, N]` sets;
- any Ridge alpha other than 1.0 or any alpha tuning;
- expanding windows, windows longer than 60 observations, pooled-station
  fitting, lasso, tree, neural-network, or stacking fits;
- using the prediction date or any later target in fitting, scaling, feature
  selection, imputation, or model selection;
- treating a lexicographically earlier target date as available without
  deriving its local-day end and checking the 24-hour elapsed lag;
- using NBM percentiles or ensemble standard deviation;
- selecting between NBM cycles after seeing errors;
- changing the baseline feature set after opening target values.

Any such idea is a separate future experiment and cannot rescue either screen.

## Metrics and inference

### Primary metric

The decisive estimand is paired walk-forward MAE improvement over all eligible
post-warm-up station-dates:

```text
delta_MAE_Ridge =
    MAE(Ridge[H,G], Y) - MAE(Ridge[H,G,N], Y)
```

Positive values favor NBM. All station-dates have equal weight.

For inference, first compute one paired improvement per scheduled date:

```text
d_t = mean over the three stations of
      (abs(Ridge[H,G] - Y) - abs(Ridge[H,G,N] - Y))
```

A date enters inference only if all three stations have NOAA target, HRRR,
GFS, and NBM values that pass every lineage gate. This preserves the fixed
cross-city composition and prevents model-specific missingness from changing
weights. It must also be post-warm-up for all three station models.

The fixed-weight screen computes the analogous `MAE(B,Y) - MAE(C,Y)` and
date-level improvement on all source-complete dates. Its bootstrap is reported
as a diagnostic only.

### Date-block bootstrap

Use a centered circular moving-block bootstrap over the chronologically
ordered eligible prediction dates:

- block length: 7 scheduled dates;
- draws: 100,000;
- seed: 20260726;
- sample length: the number of valid dates, truncating the last block;
- resampling unit: whole date blocks, never individual stations;
- null: mean paired improvement is zero;
- alternative: mean paired improvement is positive.

For the one-sided p-value, center `d_t` by subtracting its observed mean,
bootstrap the centered series, and compute:

```text
p = (1 + count(bootstrap_mean >= observed_mean)) / (100000 + 1)
```

Also report the one-sided 95% percentile lower confidence bound for the mean
using the uncentered block bootstrap. Blocks wrap at the end of the ordered
date series. Seven scheduled dates span roughly three weeks and are more
conservative than treating the season-stratified dates as independent. Run
the same procedure separately for the diagnostic fixed screen, without using
that result in the decisive pass.

### Secondary diagnostics

Report separately for the decisive Ridge and fixed diagnostic screens, without
additional hypothesis tests:

- RMSE, median absolute error, and mean signed error for each baseline and
  candidate;
- MAE and paired MAE improvement by station;
- number of stations with positive improvement;
- MAE by calendar month;
- rolling training row count, start date, end date, maximum training target
  date, common-training-row SHA-256, feature means, feature scales, and
  coefficients for every prediction;
- prediction decision timestamp, each training target's timezone-derived
  outcome-availability timestamp and elapsed lag, minimum observed lag, and
  every otherwise-prior target rejected as too recent;
- Pearson correlation of `N - Y` with `H - Y`, `G - Y`, and `B - Y`;
- correlation of the NBM correction `N - B` with the baseline error `B - Y`;
- coverage and every exclusion reason by station and date.

These diagnostics cannot redefine the primary result or authorize a
subgroup-only claim.

## Pass, fail, and coverage gates

The NBM feature passes development only if **all** decisive rolling-Ridge
conditions hold:

1. Every source, timestamp, version, object-integrity, target, and
   no-market-data gate passes.
2. At least 114 of 120 complete dates (95%), therefore at least 342 paired
   source station-dates, are available before warm-up.
3. At least 74 complete post-warm-up prediction dates and 222 paired
   station-date predictions enter decisive inference.
4. Every Ridge training target date is strictly earlier than its prediction
   date; every target local day ended at least 24 elapsed hours before the
   prediction decision; and baseline and candidate use identical eligible
   rows.
5. `delta_MAE_Ridge > 0`.
6. The practical improvement is either at least 0.10 F absolute or at least
   2.0% relative to baseline MAE.
7. The centered date-block bootstrap has one-sided `p < 0.05`.
8. The one-sided 95% date-block lower confidence bound is greater than zero.
9. At least two of three stations improve.
10. No station is degraded by more than 0.10 F MAE.

Otherwise the experiment fails. A coverage failure is not a neutral or
inconclusive result that permits looser dates; it is a failed execution that
must be repeated from the same frozen schedule after fixing collection.
The fixed-weight diagnostic can neither rescue a Ridge failure nor overturn a
Ridge pass.

There is one analysis look after the full panel is complete. Optional
stopping, interim performance checks, and extending the sample until
significance are prohibited.

## Anti-leakage audit requirements

The evaluator must fail closed unless its machine-readable audit proves:

1. The design file and implementation were hashed before any station NBM
   value or target was decoded.
2. The scheduled station-date universe was generated from this document,
   not discovered from available files.
3. No sealed-eight station appears and no 2026-04-01 through 2026-06-30 row
   appears.
4. No Kalshi endpoint, file, ticker, price, candle, volume, order book,
   settlement value, or outcome was read.
5. Every selected forecast run passed the object-level availability gate
   before its station-date decision.
6. Every selected run is inside the NBM v4.1 regime.
7. Every GRIB record is deterministic `TMP:2 m above ground`, not standard
   deviation or a probabilistic field.
8. All source keys, headers, byte ranges, hashes, station coordinates, grid
   indices, run times, valid times, and unit conversions are preserved.
9. HRRR, GFS, and NBM share the same target interval and missing-row mask.
10. The target is NOAA LCD from the exact station. A target is used for model
    training only after its date has passed and for its own date only after
    both predictions are generated.
11. Every Ridge output certifies a maximum training target date strictly
    earlier than its prediction date, a timezone-derived target-day-end
    timestamp and lag of at least 24 hours for every training outcome, 40-60
    common training rows, training-only scaling statistics, fixed alpha, and
    separate station fit.
12. The fixed diagnostic formulas, decisive Ridge feature sets, metrics,
    bootstrap settings, and distinct gates match this document exactly.
13. Failed requests and exclusions remain in the manifest; collection never
    silently drops them.
14. Results include all scheduled dates, including dates excluded before
    inference and their exact reasons.

Prior Open-Meteo comparisons, legacy five-model ensemble claims, and prior
market PnL are context only. They are not accepted as evidence that this
experiment passed.

## Next untouched market validation

If and only if every development gate passes, preserve this result and create
a separate immutable market-policy lock **before reading any validation
quotes or outcomes**.

The next market test is a prospective temporal holdout:

- stations: the 12 original core stations KATL, KBOS, KDCA, KDEN, KHOU,
  KLAX, KMIA, KNYC, KPHL, KPHX, KSEA, and KSFO;
- dates: 2026-08-01 through 2026-10-31;
- current sealed-eight April-June panel: never reused or rescored;
- policy count: one NBM augmentation plus its already-frozen no-NBM
  comparator;
- weather forecasts: station-specific causal rolling-Ridge predictions using
  the exact baseline `[H,G]` and candidate `[H,G,N]` feature sets, 60-row
  trailing window, 40-row minimum history, training-only standardization, and
  `alpha=1.0` defined here;
- prediction timing:

  ```text
  every training target date < market prediction target date
  and training target local-day end + 24h <= market prediction decision
  ```

  with both weather predictions materialized before reading that date's
  market quote or outcome;
- execution: exact Kalshi T-24 signal BBO and exact +60-second execution BBO,
  one between-bracket taker trade per station-date, with the locked fee and
  whole-cent balance accounting;
- primary validation: positive net NBM-policy PnL and positive incremental
  PnL versus the paired no-NBM comparator;
- inference: all 92 calendar dates including zero-trade dates, one-sided
  event-date sign-flip and centered seven-calendar-day moving-block tests,
  both `p < 0.05`;
- no model, threshold, city, bracket, date, fee, execution, or test changes
  after the market lock.

The separate market lock must also specify minimum quote coverage,
station-concentration limits, leave-one-station-out diagnostics, exact
residual calibration, seeds, and implementation hashes. If that lock is not
sealed before any 2026-08 quote or outcome is accessed, the August-October
window is forfeited; use the next untouched contiguous 92-day window rather
than retrospectively declaring it a holdout.

A weather-development pass is permission to run this market validation. It
is not itself a trading result.

## Sources

### Repository controls

- `configs/geographic_rich_native_transfer_v1.json`
- `reports/research/geographic_rich_native_transfer_v1/LOCK.md`
- `configs/locked_t24_native_policy.json`
- `scripts/research/collect_noaa_native_core_t24.py`
- `scripts/research/rich_native_market_development.py`

The repository's native policies supply the 15-minute availability margin,
station metadata, sealed geographic boundary, and fail-closed provenance
standard. Prior performance claims are not imported.

### Primary external documentation

- [NOAA National Blend of Models in the Registry of Open Data on AWS](https://registry.opendata.aws/noaa-nbm/)
- [NWS SCN 22-131: NBM v4.1, effective January 17, 2023](https://www.weather.gov/media/notification/pdf2/scn22-131_nbm_v4.1.pdf)
- [NWS SCN 24-41: NBM v4.2, effective May 15, 2024](https://www.weather.gov/media/notification/pdf_2023_24/scn24-41_nbm_v4.2.pdf)
- [NWS explanation of NBM blending and bias correction](https://www.weather.gov/news/200318-nbm32)
- [NOAA NBM data-download and file-naming documentation](https://vlab.noaa.gov/web/mdl/nbm-download)
- [NOAA documentation of NBM model inputs for temperature guidance](https://www.weather.gov/media/mdl/nbm/New%20and%20adjusted%20models%20NBM%20v3.2.pdf)
- [Example NOAA NBM v4.1 deterministic-temperature index](https://noaa-nbm-grib2-pds.s3.amazonaws.com/blend.20230117/13/core/blend.t13z.core.f024.co.grib2.idx)
