# Canonical FORECAST Adapter V6 — Acceptance Report

**Component:** `intraday_probability_forecast_adapter_v6` (Scalable Canonical FORECAST Source Adapter, Step 2A)
**Verdict:** **GO** — scalable adapter mechanics proven on the bounded accepted V4 raw sample.

> What GO means (and does not mean): it certifies the *adapter mechanics* — streaming bounded-memory build, deterministic shards, idempotent lineage-bound resume, fail-closed validation, and exact semantic equivalence to the accepted V4 bounded output. It does **not** certify full historical coverage, model quality, or trading alpha.

## Scope

Build a scalable canonical FORECAST source adapter that normalizes raw model payloads
(HRRR temperature, HRRR supplemental, GFS, GEFS, optional RAP Grid-130) into the
canonical `forecast_records` table documented in `docs/obsidian/Kalshi Weather Intraday
Research Workflow.md`, with memory bounded as the date range grows.

Deliberately **not** in scope: observations, settlement labels, full historical runs,
or external data collection.

## Owned V6 namespace

- `configs/intraday_probability_forecast_adapter_v6.json`
- `scripts/research/build_intraday_probability_forecast_adapter_v6.py`
- `scripts/research/validate_intraday_probability_forecast_adapter_v6.py`
- `tests/test_intraday_probability_forecast_adapter_v6.py`
- `reports/research/intraday_probability_forecast_adapter_v6/`
- `data/processed/intraday_probability_forecast_adapter_v6/` (bounded V6 smoke output)

## Authoritative bounded reference

- Raw sample: `data/raw/intraday_probability_source_adapter_v4/integration_smoke/`
- Accepted canonical output: `data/processed/intraday_probability_source_adapter_v4/integration_smoke/forecast_records.csv.gz`
- Accepted validator evidence: `reports/research/intraday_probability_source_adapter_v5/validation_result_v5.json`
- Exact bounded expectation: 24,500 forecast rows; KLAX local event dates 2026-06-15..2026-06-19;
  HRRR temperature 118/120 cycles (gaps 2026-06-17T23Z and 2026-06-19T23Z);
  HRRR supplemental same 118/120; GFS 20/20; GEFS 20/20 with 31 members (c00, p01..p30) in this era.

## Commands (exact)

```
# Fresh build (streaming -> deterministic shards + manifests)
.venv\Scripts\python.exe scripts/research/build_intraday_probability_forecast_adapter_v6.py

# Resume (second identical invocation)
.venv\Scripts\python.exe scripts/research/build_intraday_probability_forecast_adapter_v6.py --resume

# Independent validator (stdlib-only, does NOT import the builder)
.venv\Scripts\python.exe scripts/research/validate_intraday_probability_forecast_adapter_v6.py

# Focused adversarial tests
.venv\Scripts\python.exe -m pytest tests/test_intraday_probability_forecast_adapter_v6.py -v

# Lint (owned Python files)
.venv\Scripts\python.exe -m ruff check scripts/research/build_intraday_probability_forecast_adapter_v6.py scripts/research/validate_intraday_probability_forecast_adapter_v6.py tests/test_intraday_probability_forecast_adapter_v6.py
```

## Lineage binding

| Item | Value |
|---|---|
| Config canonical SHA-256 | `8de646e5653aa41256fa9c477f7fd8f18523529d0ee766ec4e0ebfa4b9874a42` |
| Builder program raw SHA-256 | `d09f9ec9b6bc4d96ae9076090d6fe418b2529568c61230eced4b992d6f032226` |

Both are bound inside `coverage_manifest.json` and `source_manifest.json`. The resume gate
refuses to resume if config, program, station selection, date bounds, source root identity,
or prior manifest shard hashes differ.

## Row counts (exact)

| Model | Rows | Notes |
|---|---|---|
| hrrr (temperature) | 2,724 | 118 accepted cycles (payload-driven forecast_hours) |
| hrrr_supp | 10,896 | 4 variables x 2,724 |
| gfs | 340 | 20 cycles x 17 leads |
| gefs | 10,540 | 20 cycles x 17 leads x 31 members |
| **Total** | **24,500** | matches accepted V4 exactly |

By variable: temperature_2m 13,604; dewpoint_2m 2,724; u_wind_10m 2,724; v_wind_10m 2,724; total_cloud_cover 2,724.

GEFS member identity preserved: exact 31 members c00, p01..p30 in this era; member identity
and per-cycle member set are preserved (never normalized to a fixed count).

## Shards (deterministic gzip CSV, mtime=0, partitioned by model/station/year-month)

| Shard (relative) | Rows | Size (B) | SHA-256 |
|---|---|---|---|
| `model=gefs/station=KLAX/2026-06/forecast_2026-06.csv.gz` | 10,540 | 98,431 | `2b55c9275be4d755...` |
| `model=gfs/station=KLAX/2026-06/forecast_2026-06.csv.gz` | 340 | 6,746 | `473e00270a575716...` |
| `model=hrrr/station=KLAX/2026-06/forecast_2026-06.csv.gz` | 2,724 | 45,726 | `5af9ead8f0476105...` |
| `model=hrrr_supp/station=KLAX/2026-06/forecast_2026-06.csv.gz` | 10,896 | 135,993 | `5a81b752eb2c4dd7...` |

Full SHAs recorded in `validation_result_v6.json`. Each shard header carries the gzip MTIME
field set to 0 for byte-determinism.

## Bytes

- Fresh build input payload bytes read: **4,638,613**
- Fresh build output bytes written: **286,896**
- Resume no-op: **0 input bytes read, 0 output bytes written**

## Runtime

- Fresh build (276 artifacts): **1.934 s** (wall clock, Python 3.10, Windows).

## Equivalence result (independent validator)

Standard-library-only validator (`validate_intraday_probability_forecast_adapter_v6.py`) —
does **not** import the builder or its helpers.

- **Row-set equal to accepted V4 `forecast_records.csv.gz` across all shared columns: TRUE**
- Column sets equal: **TRUE**
- Exact 24,500 rows: **TRUE**
- Exact cycles and accepted source gaps per model: **TRUE**
  (HRRR temp & supp gaps 2026-06-17T23Z, 2026-06-19T23Z; GFS/GEFS 20/20)
- Exact GEFS members (31 in this era): **TRUE**
- No duplicate canonical keys: **TRUE** (0)
- Valid-time arithmetic (cycle + forecast_hour): **TRUE**
- Provenance hashes (grid identity, config, artifact, collector): **TRUE**, non-empty
- Honest availability: certified=false, method=configured_delay_assumption,
  certified_available_at_utc empty, assumed_available = cycle + configured delay: **TRUE**
- gzip determinism (header mtime=0) and shard hash/size/row-count bound in manifest: **TRUE**

**Validator status: PASS, 0 errors.**

## Resume result (idempotence proof)

Second identical invocation with `--resume`:

- **noop: TRUE**
- Artifacts processed: **0**
- Shards rewritten: **0**
- Input payload bytes read: **0** (only manifest verification performed)
- Output bytes written: **0**
- Shard hashes preserved: **TRUE**
- Shard mtimes preserved: **TRUE**

## Fail-closed / adversarial tests

Focused pytest suite (exactly the invariants that could corrupt research — not a count-maximizer):

1. duplicate canonical key — skipped + counted
2. changed artifact bytes / missing required source — recorded as explicit accepted gap
3. mismatched valid time / lead — artifact rejected fail-closed
4. GEFS member substitution — member identity preserved, no silent fix
5. cross-grid identity — GFS/GEFS never reuse HRRR grid hash
6. config/program lineage mismatch — `--resume` refuses
7. corrupted gzip — artifact rejected, build continues
8. resume mutation (shard bytes changed) — `--resume` refuses

**pytest: 10 passed, 0 failed.** **Ruff: All checks passed** on owned Python files.

## Truthful availability

Current archives are cycle-known but **not** historical-receipt-certified. Every forecast
row carries `availability_certified=false`, `availability_method=configured_delay_assumption`,
an empty `certified_available_at_utc`, and `assumed_available_at_utc = cycle + configured
delay` (HRRR 45 min, HRRR supp 45 min, GFS 210 min, GEFS 240 min). Configured delay
assumptions are kept explicitly separate from certified timestamps; none are invented.

## Accepted source gaps / optional sources

- HRRR temp: missing 2026-06-17T23Z, 2026-06-19T23Z → recorded as explicit `missing_cycle`
  gap entries (never imputed as forecasts).
- HRRR supp: same two gaps.
- GFS / GEFS: 0 gaps.
- Optional RAP Grid-130: **explicit `not_supplied`** — never silently filled. Its
  payload_kind is recorded as not-implemented in the V6 bounded scope (a dedicated reader
  would be required for production RAP).

## Limitations

- Bounded smoke only (KLAX, 2026-06-15..2026-06-19); not a full historical run.
- `forecast_records` only. No observation/label tables (out of scope for a FORECAST adapter).
- ASOS/ACIS receipt time remains uncertified in the broader pipeline.
- Optional RAP reader not implemented; explicit not_supplied by design.
- GO certifies scalable adapter mechanics only.

## Assets

- Manifests: `data/processed/intraday_probability_forecast_adapter_v6/source_manifest.json`,
  `data/processed/intraday_probability_forecast_adapter_v6/coverage_manifest.json`
- Machine-readable result: `reports/research/intraday_probability_forecast_adapter_v6/validation_result_v6.json`
