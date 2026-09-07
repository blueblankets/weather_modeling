# Proposed fail-closed Wethr acquisition contract

Status: **PROPOSED / NOT YET AUTHORIZED FOR BULK COLLECTION**  
Purpose: qualify Wethr forecast rows for historical causal weather-model research without using future information.

## 1. Scope and non-goals

This contract applies only to the requested forecast families:

- LAV-MOS
- ECMWF-IFS
- NAM4KM
- GEM-GDPS
- GFS-MOS as the control

Initial qualification is limited to a small, bounded sample. This contract does not authorize model fitting/scoring, market-price use, daily-summary ingestion as a feature, credential acquisition, subscription purchase, or broad archive download.

## 2. Time conventions are separate invariants

### Decision time

The project decision is `05:00:00` **civil station-local wall-clock time** using the station's IANA timezone. Convert that instant to UTC using the timezone rules in effect on the event date.

Do not reinterpret the decision itself as Local Standard Time.

### Daily-maximum window

The forecast daily maximum is reconstructed over the NWS/Kalshi **Local Standard Time** climate day. Use the fixed standard offset year-round:

| Zone | Fixed LST offset |
|---|---:|
| Eastern | UTC-05:00 |
| Central | UTC-06:00 |
| Mountain / Phoenix | UTC-07:00 |
| Pacific | UTC-08:00 |

For event date `D`, the raw forecast window is `[D 00:00 LST, D+1 00:00 LST)`, exactly 24 hours even on DST transition dates.

## 3. Authentication handling

1. Accept a credential only if it is already supplied to the process/project through an approved secret mechanism.
2. Never print, log, hash into an artifact, serialize, or commit a credential.
3. Never inspect browser cookies, password stores, unrelated home-directory files, or external accounts to find one.
4. If authentication is absent or a 401/403 is returned, mark the qualification `BLOCKED_AUTH` and stop. Do not request broader credentials or purchase a tier.

## 4. Bounded qualification acquisition

Before any archive acquisition, perform at most the declared qualification sample:

- stations: KATL, KDEN, KLAX
- two dates inside the V5 period selected to exercise standard-time and daylight-time decisions
- five model IDs in scope
- exact historical `run=<ISO run_time>` requests only
- target: 30 pinned responses; no broad date-range query

For each response retain:

- sanitized request parameters (never auth headers)
- UTC request/capture timestamp
- HTTP status
- non-secret response headers, including provider Date and run-identifying headers when present
- exact raw response bytes
- raw byte count
- SHA-256 of raw bytes

If the sample's cumulative byte ceiling is reached, stop and report partial coverage. Do not auto-expand the ceiling.

## 5. Run identity requirements

A candidate response fails unless all retained rows agree on:

- requested `model`
- requested `location_name`
- exact pinned `run_time`
- coordinates within a predeclared station-coordinate tolerance

For each `(model, location_name, run_time, valid_time)` there must be exactly one retained logical temperature row unless Wethr explicitly documents a different cardinality. Duplicate keys fail closed.

Retain provider `id` for every row. A missing/invalid `id`, `run_time`, `valid_time`, `forecast_hour`, coordinate, temperature, or `inserted_at` on a required row is a hard failure.

## 6. Causal availability gate

For every feature derived from a pinned model run:

1. Build the exact required valid-time set first.
2. Require every required row to have a parseable UTC `inserted_at`.
3. Compute `run_required_rows_available_at_utc = max(inserted_at)` across those rows.
4. The run is eligible only if:

   `run_required_rows_available_at_utc <= decision_time_utc`

5. A model's published schedule lag may be used to identify candidate cycles, but **must never override the row-level inserted_at gate**.
6. `run_time <= decision_time_utc` by itself is insufficient.
7. A later row may not be used because an earlier subset of the run was available.
8. If Wethr exposes partial ingestion for a run, eligibility is feature-specific: all rows required for that exact feature must satisfy the gate.

The output must carry both:

- `availability_gate_passed`
- `availability_certified`

Until Wethr's mutation/backfill semantics are independently qualified, a historical row may pass the numeric inserted_at gate while `availability_certified` remains `false`.

## 7. Coverage and missingness gate

For each model, establish expected raw `valid_time` spacing and forecast horizon from actual pinned payloads before defining completeness.

Never assume every priority model is hourly simply because the endpoint returns raw forecast rows. Wethr explicitly notes that guidance products can have coarser intervals.

For an LST daily maximum:

- selected run must span the complete 24-hour LST day
- every expected valid-time point inside the LST window must be present exactly once
- every required temperature must be non-null
- no missing point may be silently forward-filled, interpolated, replaced by another run, replaced by Wethr daily summary, or replaced by another model

If the model's native guidance is coarser than hourly, store the derived feature as `sampled_guidance_max_f` with its point count/spacing; do not mislabel it as an hourly maximum.

For any distinct `remaining_day_max` feature, predeclare its valid-time interval separately. Do not reuse the full-day reconstruction rules without changing the feature name and contract.

## 8. Raw LST maximum reconstruction

For a complete eligible pinned run:

1. Convert the LST day boundary to UTC with the fixed standard offset.
2. Filter raw rows to that half-open UTC interval.
3. Verify the complete expected model-specific valid-time grid.
4. Verify all causal inserted_at gates.
5. Compute `max(temperature_f)` from raw rows only.
6. Retain:
   - max temperature value
   - argmax `valid_time`
   - argmax provider `id`
   - number of raw points
   - raw cadence signature
   - selected `run_time`
   - maximum required-row `inserted_at`
   - raw-response SHA-256

Wethr `mode=daily&tz_mode=standard` may be queried only in a bounded validator to compare date boundaries/point counts. Its high value must not replace the raw reconstruction in the research feature table.

## 9. Mutation, backfill, and historical stability gate

Before historical causal use, obtain evidence for all of the following:

1. `inserted_at` is actual first database ingestion of that record.
2. A row inserted by a later historical backfill receives the later insertion timestamp, not an inferred historical timestamp.
3. Whether an existing row can be overwritten in place.
4. If overwritten, whether `id` changes, whether `inserted_at` changes, and whether an `updated_at` or version history exists.
5. Archive retention/deletion/migration behavior.

Independently perform repeated pinned-run retrievals. Compare, sorted by a canonical row key:

- row count
- `id`
- `run_time`
- `valid_time`
- `forecast_hour`
- coordinates
- temperature values
- `inserted_at`
- canonicalized payload hash

Any unexplained change fails the historical-stability gate and quarantines the affected model/run. Do not choose whichever version produces a better model result.

## 10. Upstream source identity gate

The generic Wethr forecast schema does not document a row-level source file/object/product/version. Before treating a Wethr model ID as equivalent to a direct-provider source, bind each identifier to:

- producing center
- exact upstream product / grid / guidance name
- horizontal interpolation / station extraction rule
- temporal interpolation or postprocessing, if any
- upstream access path (direct vs intermediary such as Open-Meteo)
- product/version change history where material

If exact identity is unavailable, preserve `source_identity_certified=false`. Do not silently merge Wethr rows with direct NOAA/ECMWF/ECCC rows under the same feature-family identity.

## 11. Archive acquisition gate

Bulk acquisition is not permitted until qualification passes. Before a V5-window archive request plan is enabled, require:

- authenticated bounded sample complete
- model-by-station coverage table complete
- earliest retained run known for every model
- model-specific horizon and valid-time cadence known
- historical missingness characterized
- causal inserted_at semantics reviewed
- historical stability check passed
- upstream identity mapping recorded
- projected request and byte budget recorded
- destination paths and deterministic naming predeclared

If any prerequisite is unresolved, output `NO_GO` and do not download the archive.

## 12. Deterministic archive artifact contract

If a later approved acquisition proceeds, each raw response must be write-once and content-addressed by SHA-256. A manifest row must bind at minimum:

`provider, model, station, run_time, request_valid_window, capture_time_utc, http_status, response_bytes, raw_sha256, row_count, min_valid_time, max_valid_time, min_inserted_at, max_inserted_at, source_identity_certified, availability_certified`

Derived tables must reference raw hashes, never only file paths. Existing raw files with the same logical request but different bytes are a conflict requiring audit, not an overwrite target.

## 13. Forbidden shortcuts

- No `run=latest` for historical backtest rows.
- No run selection based on final temperature accuracy or target label.
- No provider daily high as the final research input.
- No use of `run_time` as a substitute for `inserted_at`.
- No schedule-average timestamp substituted for a missing `inserted_at`.
- No silently imputed raw forecast rows.
- No later run substituted for a missing historical run.
- No market prices, Kalshi outcomes, or settlement values used to choose source/run/coverage rules.
- No mutation of existing V5/V6/geographic-v2 model code or artifacts during source qualification.

## 14. Approval states

Only these states are valid:

- `BLOCKED_AUTH`
- `BLOCKED_ARCHIVE_COVERAGE`
- `BLOCKED_CAUSAL_SEMANTICS`
- `BLOCKED_SOURCE_IDENTITY`
- `NO_GO_MISSING_OR_MUTABLE_HISTORY`
- `QUALIFIED_FOR_BOUNDED_CAUSAL_RESEARCH`

No state in this contract means the forecast feature improves a model. That requires a separately predeclared experiment after source qualification.
