# Canonical FORECAST Adapter V6 — Acceptance Report (Repair)

**Component:** `intraday_probability_forecast_adapter_v6` (Scalable Canonical FORECAST Source Adapter, Step 2A)
**Verdict after repair:** **GO** — scalable adapter *mechanics* only, and only for the models actually implemented (HRRR temperature, HRRR supplemental, GFS, GEFS). RAP is explicitly **unsupported/deferred**.
**Prior verdict:** GO (**REJECTED by independent Codex audit**, see below).

> What GO means (and does not mean): it certifies the *adapter mechanics* —
> streaming bounded-memory build, deterministic shards, idempotent
> lineage-bound resume, fail-closed validation, exact semantic equivalence to
> the accepted V4 bounded output, correct date/station scoping, and honest gap
> evidence. It does **not** certify full historical coverage, model quality,
> trading alpha, or RAP support.

## Prior GO was rejected — reproduced failures

The initial build was audited by an independent Codex agent, which reproduced
the following concrete failures on `git checkout 597d080`:

1. **CLI date bounds ignored.** A one-day request still read all 276 five-day
   artifacts and emitted all 24,500 rows:
   `--start-local-date 2026-06-15 --end-local-date 2026-06-15` returned
   `rc=0 ROWS=24500`.
2. **Fail-open on corrupt required input.** Corrupting one required GFS gzip
   still returned `rc=0` with `rejected_artifacts=1` and silently emitted a
   smaller `24,483`-row table.
3. **Unbounded open file descriptors.** `ShardRecorder` kept every
   model/station/month gzip writer open until the end of the run; a 2018–2026,
   20-station run could exceed OS file-descriptor limits.
4. **Unbounded RAM.** `seen_keys`, `input_artifacts`, and manifest records
   accumulated over the entire history.
5. **Fabricated gaps.** Arbitrary absent cycles were accepted as
   `status=missing_cycle` with no terminal-ledger / transfer-manifest proof.
6. **Premature acceptance.** `accepted_by_family` marked a cycle accepted
   before station/payload parsing succeeded; a missing requested station that
   returned `[]` could still count as accepted.
7. **Duplicate keys silently skipped** — required fail-closed behavior is a
   nonzero exit with no published run.
8. **Weak lineage checks.** Missing `collection_id` / `model_key` / lineage
   hashes were accepted because checks only compared nonempty values; configured
   physical ranges were never enforced.
9. **False RAP claim.** RAP was described as supported, but any supplied RAP
   artifact was rejected while the run still succeeded. RAP support was claimed
   without a real payload parser or fixture.

## Repair scope (requirements A–H)

### A. Date/station scope
- Each selected station's UTC cycle window is derived from its IANA timezone
  and the requested inclusive local dates (`configs/…/v6.json` → `station_timezones`;
  the checked-in 20-station catalog is bound by canonical hash
  `2776d218…80417d`, any drift refuses to run).
- A cycle is in scope when its UTC timestamp maps to a local date within
  `[start_local_date, end_local_date]` in that station's timezone.
- Artifacts are filtered by the embedded cycle in the filename/path *before*
  hashing/decompression where possible; after decompression the embedded cycle
  must exactly match the filename cycle, and an unscoped (no-cycle) path or an
  out-of-window embedded cycle is fail-closed.

**One-day black-box reproduction (the audit's failure #1):**
```
.venv\Scripts\python.exe scripts/research/build_intraday_probability_forecast_adapter_v6.py \
  --stations KLAX --start-local-date 2026-06-15 --end-local-date 2026-06-15 --output <tmp>
```
Result: **`rc=0`, rows = 4,936** (`hrrr 552, hrrr_supp 2208, gfs 68, gefs 2108`),
with **220 of 276 five-day artifacts excluded** as out-of-window. Only that
day's cycles are processed; only that day's rows are emitted. (Previously
`ROWS=24500`.)

### B. Truly bounded resources
- Processing is **partitioned by year-month**: one source-family/year-month is
  processed at a time, writers for that month are opened, then atomically
  closed/committed before the next month.
- Open writers at any instant ≤ selected stations × models present that month
  (`peak_open_shards` instrumented). Duplicate detection is scoped to the
  current partition (per-month seen-set), never retaining all history in RAM
  (`peak_in_memory_keys` instrumented).
- Per-artifact lineage is streamed to deterministic **JSONL.gz** shards
  (`lineage.jsonl.gz`, hash-bound) referenced by a compact `source_manifest.json`;
  input records are never accumulated in RAM.

**36-month stress:** a synthetic run spanning 2026-06–2029-05 holds
`peak_open_shards` ≤ 4 and `peak_in_memory_keys` bounded to one partition
(far below the multi-year total), with no `too many open files`.

### C. Fail closed
All of the following now exit nonzero, publish nothing, and write a separate
`failure_report.json`: corrupt gzip/JSON, absent/wrong collection_id or
model_key, absent/wrong required lineage hashes, missing selected station,
lead/valid-time mismatch, duplicate canonical key, non-finite or out-of-range
values, supplemental temperature, artifact cycle/path mismatch, unscoped
paths, and unproven required gaps. The build runs in a `.staging` namespace and
final manifests/shards are only promoted on total success.

**Corrupt-required-artifact reproduction (audit failure #2):**
corrupting one required GFS gzip now returns **`rc≠0`**, publishes **zero**
shards/manifests, and writes `failure_report.json` with `published=false`.

### D. Gap evidence
- A missing required cycle is accepted **only** when an exact terminal ledger /
  gap inventory / transfer manifest records that family/cycle/status with bound
  source identity. Unproven gaps **fail**.
- Bounded V4 smoke gaps are hash-bound to the checked-in evidence:
  - HRRR temperature `2026-06-17T23Z`, `2026-06-19T23Z` ←
    `gcs_transfer_manifest_partial.json`
    (`2edb9d81…c8313f`, `summary.hrrr_v1.missing_cycles`).
  - HRRR supplemental `2026-06-17T23Z`, `2026-06-19T23Z` ←
    `hrrr_supp_v1/progress_manifest.json`
    (`b214f750…d4c546`, `failed_cycles_utc`).
- `accepted_by_family` updates only **after every in-scope selected station** in
  the artifact validates and emits its expected rows.
- Bounded evidence limitation: the same two cycle gaps are evidence-backed for
  the KLAX bounded smoke; a broader historical run would need matching evidence
  for every proven gap.

### E. Resume
- Lineage binds config, program, station catalog/hash, requested stations/dates,
  raw root, gap-evidence hashes, and source identities. Any drift refuses.
- Complete `--resume` verifies compact manifests + source stat/hash evidence,
  processes **zero payload artifacts**, rewrites **zero data shards**, reports
  `bytes_read_payload=0` and **`bytes_verification` = 4,798,661** (nonzero —
  source rehash evidence is not called zero).

### F. Validation
- Independent validator remains **stdlib-only** and imports **nothing** from the
  builder. It supports a **generic streaming mode** (no full history in RAM) and
  the **bounded exact V4 equivalence** mode.
- Preserved exact bounded semantics: **24,500** five-day KLAX rows, **118/120**
  HRRR & supplemental with exact evidence-backed gaps, **20/20** GFS, **20/20**
  GEFS with exact `c00,p01–p30` member identity.
- Added real **one-day scope acceptance**, **immediate resume proof**, **two clean
  builds with identical shard hashes**, and **semantic mutations** for every
  defect (corrupt gzip, wrong collection/model/lineage-hash, missing station,
  non-finite/range value, duplicate key, supplemental temperature, cycle/path
  mismatch, unscoped path, valid-time mismatch, unproven gap, modified
  evidence, resume mutation).
- Tests that codified the wrong behavior (duplicate-skipping, corrupt-input
  success) were **replaced** with fail-closed assertions.

### G. RAP honesty
RAP Grid-130 is explicitly **`unsupported_deferred`** in the config. Supplying
a `rap_grid130_v1` root (or any RAP payload) **hard-fails**. `not_supplied` is
never reported as evidence that RAP parsing works — no RAP support is claimed.

## Gates run

| Gate | Command | Result |
|---|---|---|
| Focused pytest | `pytest tests/test_intraday_probability_forecast_adapter_v6.py` | **27 passed** |
| Ruff (owned files) | `ruff check build…v6.py validate…v6.py tests/…v6.py scripts/research/forecast_adapter_v6/` | **All checks passed** |
| Fresh five-day build (clean temp out) | `build…v6.py --stations KLAX 2026-06-15..19` | rc=0, **24,500 rows** |
| Real one-day scope (audit #1 repro) | `--start/--end 2026-06-15` | rc=0, **4,936 rows**, 220 excluded |
| Corrupt-required-artifact black box (audit #2 repro) | corrupt one GFS gzip | **rc≠0**, no publish, failure_report |
| 36-month bounded-resource stress | pytest `test_bounded_resources_36_months` | peak_open_shards ≤ 4, keys < total |
| Deterministic clean rebuild (×2) | two clean builds, distinct outputs | **identical shard hashes** |
| Immediate resume | `--resume` after full build | **no-op**, 0 payload bytes, 4,798,661 verification bytes |
| Independent validator | `validate…v6.py` | **PASS**, 0 errors (streaming + exact + one-day + resume + determinism) |
| git diff --check | owned files | clean (no whitespace errors) |

## Byte / resource accounting (bounded V4 smoke, KLAX)

- Input payload bytes read (fresh build): **4,638,613**
- Output bytes written: **286,896**
- `peak_open_shards`: **4** (models present that month × selected station)
- `peak_in_memory_keys`: **24,500** (single-month partition == whole run; the
  multi-month stress proves it stays bounded per partition)
- Resume: `bytes_read_payload = 0`, `bytes_verification = 4,798,661`,
  `bytes_written = 0`

## Lineage binding (bound in coverage/source manifests)

| Item | Value |
|---|---|
| Config canonical SHA-256 | `be860984788efbb1064d259d216a6d579ed17484b6ffd5fdb4d85adeb85156ed` |
| Builder program raw SHA-256 | `792983e50c032c7da82e49286dd32bdbb8e8483876b31d7d56906849bc076a6d` |
| Station catalog raw SHA-256 | `2776d218f2a38f320be170746d990ecb887164ae642495810290a806bf80417d` |
| Gap evidence (hrrr_temp) | `gcs_transfer_manifest_partial.json` = `2edb9d81…c8313f` |
| Gap evidence (hrrr_supp) | `progress_manifest.json` = `b214f750…d4c546` |
| Lineage JSONL.gz shard | `lineage.jsonl.gz` = `ddbefbd2ee32cd7d9545e0406897a27e7892b7bc38bc6c082fb7f455899aa443` |

## Shards (deterministic gzip CSV, mtime=0, model/station/year-month)

| Shard (relative) | Rows | Size (B) | SHA-256 (prefix) |
|---|---|---|---|
| `model=gefs/station=KLAX/2026-06/forecast_2026-06.csv.gz` | 10,540 | 98,431 | `2b55c9275be4…` |
| `model=gfs/station=KLAX/2026-06/forecast_2026-06.csv.gz` | 340 | 6,746 | `473e00270a57…` |
| `model=hrrr/station=KLAX/2026-06/forecast_2026-06.csv.gz` | 2,724 | 45,726 | `5af9ead8f047…` |
| `model=hrrr_supp/station=KLAX/2026-06/forecast_2026-06.csv.gz` | 10,896 | 135,993 | `5a81b752eb2c…` |

By model: hrrr 2,724; hrrr_supp 10,896; gfs 340; gefs 10,540. By variable:
temperature_2m 13,604; dewpoint_2m 2,724; u_wind_10m 2,724; v_wind_10m 2,724;
total_cloud_cover 2,724.

## Accepted source gaps (evidence-backed, bounded KLAX smoke)

- hrrr_temp `2026-06-17T23Z`, `2026-06-19T23Z` — `gcs_transfer_manifest_partial.json`
- hrrr_supp `2026-06-17T23Z`, `2026-06-19T23Z` — `hrrr_supp_v1/progress_manifest.json`
- GFS / GEFS: 0 gaps.
- RAP: **unsupported/deferred**, hard-fails if a root is supplied.

## Truthful availability

Every forecast row carries `availability_certified=false`,
`availability_method=configured_delay_assumption`, empty
`certified_available_at_utc`, and `assumed_available_at_utc = cycle +
configured delay` (HRRR 45 min, HRRR supp 45 min, GFS 210 min, GEFS 240 min).
Arrival timestamps are not certified; no receipt time is invented.

## Limitations

- Bounded smoke only (KLAX 2026-06-15..2026-06-19); not a full historical run.
- `forecast_records` only; no observation/label tables (out of scope for a
  FORECAST adapter).
- RAP Grid-130 is **not implemented** — explicitly unsupported/deferred, hard-fails
  if a root is supplied. No RAP support is claimed.
- Interrupted-run partial-month resume is conservatively refused (fail-fast);
  only a complete run resumes cleanly. (Requirement allows resuming only
  completed month partitions; this build treats any incomplete state as needing
  a fresh run rather than risking partial-month publication.)
- GO certifies scalable adapter mechanics only — **never** coverage, model
  quality, or alpha.

## Assets

- Manifests: `data/processed/intraday_probability_forecast_adapter_v6/{coverage,source}_manifest.json`,
  `data/processed/intraday_probability_forecast_adapter_v6/lineage.jsonl.gz`
- Machine-readable result: `reports/research/intraday_probability_forecast_adapter_v6/validation_result_v6.json`
