# Canonical FORECAST Adapter V6 — Final Acceptance Report (Scalable Repair)

**Component:** `intraday_probability_forecast_adapter_v6` (Scalable Canonical FORECAST Source Adapter, Step 2A)
**Verdict:** **GO** — scalable adapter *mechanics* only, for the implemented models (HRRR temperature, HRRR supplemental, GFS, GEFS). **RAP is explicitly unsupported/deferred** and hard-fails if a root is supplied.
**Prior verdict history:** three delegated implementations failed independent audit. The third still accepted a coordinated omission of a required cycle and coordinated fabricated source provenance after manifests were rehashed. Commit `ef7fc3f` is the direct Codex repair after the required escalation threshold.

> What GO means (and does not mean): it certifies the *adapter mechanics* —
> genuine scalability across requested dates/stations via source cadence +
> availability bounds, dataset-level atomic publication, immortal-generation
> resume, fail-closed validation, exact semantic equivalence to the accepted
> V4 bounded output, correct date/station timezone scoping, and honest
> evidence-verified gaps. It does **not** certify full historical coverage,
> model quality, trading alpha, or RAP support.

## The 10 audit defects and how they were fixed

1. **Fixed June-2026 `expected_cycle_windows` → source cadence + availability era.**
   `expected_cycle_windows` is gone. Each source family declares a cadence
   lattice (`source_cadence[*].cadence_hours`, epoch-anchored so GFS/GEFS yield
   exactly the 00/06/12/18Z grid and HRRR the top-of-hour grid) and an
   `availability.era` (`start_date`/`end_date`). Expected cycles are derived per
   station from its IANA timezone + requested inclusive local dates, enumerated
   **month-at-a-time**. Any requested date within a declared era generates
   expectations; **outside the era the build fails**. Success with empty
   expectations or zero rows is forbidden by construction. No 2018/2026
   special-casing: the 2018 production-config synthetic test and the 2026 real
   regression use the same logic.
2. **Production-config 2018-07-13 KLAX synthetic test + outside-era nonzero exit.**
   A schema-real synthetic 2018-07-13 KLAX tree, run through the **production
   config** (era covers 2018), emits **2,796 rows** with exact local-date scope.
   A request outside the era (`--start/--end 2031-01-01`) makes the production
   CLI **exit nonzero**. The real June five-day V4 **exact 24,500-row**
   regression is retained (byte-for-byte row-set equality, 0 missing / 0 extra).
3. **Generic independent validator.** The primary streaming path no longer
   imports the builder and has **no hardcoded KLAX / June / 24,500 / fixed-31
   GEFS**. It independently derives cadence/date/station expectations, rehashes
   every accepted raw source artifact, and enforces exact cycle completeness,
   source identity, manifests, keys, ranges, dates, valid time, and historical
   GEFS member identity. Expected/observed cycle accounting, duplicate keys,
   source row counts, and GEFS membership are **SQLite-backed** instead of
   global history sets. The
   24,500 exact equivalence is an **optional `--exact-equivalence` bounded
   regression mode**.
4. **gaps.py explicit per-schema parsers.** Bare string-list `cycles_field`
   trust is gone. `immutable_transfer_manifest` and
   `terminal_gap_inventory` parsers reconstruct the expected cadence inventory,
   require exact found/missing partitioning and summary counts, bind station,
   checkpoint URI/generation, and exact collector/config/grid/catalog lineage,
   and recognize only fully accounted terminal non-success records. Evidence
   that lacks sufficient identity **fails honestly** rather than fabricating a
   gap.
5. **Range-bounded inventory + month-at-a-time cycles.** The whole-range
   in-memory `artifacts_by_month` dict and whole-range station cycle sets are
   gone. The artifact ledger lives in a **disk-backed SQLite inventory**
   (`artifact_inventory.sqlite`, one row per in-scope artifact keyed by family/
   month). Expected cycles are generated strictly month-at-a-time. A **>=36-month
   production inventory/partition stress test** proves `peak_open_shards` stays
   ≤ 4 and `peak_in_memory_keys` stays bounded to one partition (336 ≪ 11,696)
   across 36 distinct year-month partitions — not faked by a monthly cadence.
6. **Dataset-level atomic publication.** Per-file `os.replace` is removed.
   Every successful build materializes an **immutable generation** under
   `output/generations/<gen_id>/` (shards + lineage + coverage/source manifests)
   and atomically flips a **`CURRENT`** pointer only after the generation is
   complete and hashed. Consumers/validator/resume resolve CURRENT. A failed
   rebuild leaves the accepted generation's shards/manifests/CURRENT **bytes and
   mtimes unchanged** (asserted in tests). A successful narrower rescope
   publishes a NEW generation and does **not** expose stale prior shards
   through CURRENT.
7. **Resume = true no-op with full lineage+hash validation.** Resume validates
   exact program/config/catalog/source/gap lineage and re-verifies every
   current-generation **source artifact sha256** (now recorded in lineage) and
   every shard hash. It processes **zero** payload artifacts, rewrites **zero**
   data shards, leaves the generation manifest + CURRENT byte-for-byte and
   mtime-for-mtime untouched. Interrupted staging is discarded; only a complete
   generation resumes.
8. **All fail-closed payload gates preserved.** Corrupt gzip/JSON, wrong/missing
   collection/model/config/collector lineage, missing station, duplicate keys,
   non-finite/out-of-range values, supplemental temperature, lead/valid-time
   mismatch, cycle/path mismatch, out-of-window embedded cycle, unproven gap,
   missing required root, and unsupported RAP all raise → nonzero exit, no
   publish, `failure_report.json`.
9. **Focused Ruff/pytest + black-box evidence.** See the Gates/Evidence
   sections below: 2018 nonzero, outside-era CLI nonzero, real 24,500 V4
   equality, one-day scope, corrupt-GFS no-publish, deterministic clean builds,
   complete resume, failed-rebuild leaves gen unchanged, generic validation over
   two ranges **and two timezones** (KLAX + KNYC), 36+ month bounded stress.
   Artifacts/hashes are inspected, not just exit codes.
10. **Truthful ACCEPTANCE_REPORT.** This report. No historical coverage or RAP
    claims.

## Availability / cadence model

- Per source family, `source_cadence[<family>].cadence_hours` is the cycle
  lattice; `availability.era` is the declared archive horizon. The noted era
  (`2018-01-01` … `2026-12-31`) is an **authorization boundary for expected
  cycle generation**, **not** a claim of historical receipt certification.
- Per station, `utc_interval_for_station(tz, start, end)` derives the UTC
  window from the requested inclusive local dates in that station's IANA
  timezone (e.g. KLAX `America/Los_Angeles`, KNYC `America/New_York`). A cycle
  is in scope iff its UTC instant is inside the window.
- GFS/GEFS 6 h cadence anchored at unix epoch yields the 00/06/12/18Z grid;
  HRRR 1 h yields top-of-hour. No per-window start/end in the config.

## Gates run (final)

| Gate | Command | Result |
|---|---|---|
| Focused pytest | `pytest tests/test_intraday_probability_forecast_adapter_v6.py` | **37 passed** |
| Ruff (all owned files) | `ruff check forecast_adapter_v6/ build…v6.py validate…v6.py tests/…v6.py` | **All checks passed** |
| Fresh five-day KLAX build (production config) | `build…v6.py --stations KLAX 2026-06-15..19 --output <r3>` | rc=0, **24,500 rows**, gen published |
| Exact V4 equivalence | `validate…v6.py --exact-equivalence --expected-total 24500` | **row-set identical** (0 missing, 0 extra) |
| Generic streaming validation (5-day KLAX) | `validate…v6.py` generic path | **PASS, 0 errors** |
| One-day scope (audit #1 repro) | `--start/--end 2026-06-15` (5-day raw root) | rc=0, only that day's rows emitted |
| Corrupt-required-artifact black box (audit #2 repro) | corrupt one required GFS gzip | **rc=1**, no CURRENT, no shards, `failure_report.json` FAIL/published=false |
| Production-config 2018 synthetic | `build…v6.py --stations KLAX 2018-07-13..2018-07-13` (schema-real tree) | rc=0, **2,796 rows**, generic validate PASS |
| Outside-availability CLI | `--start/--end 2031-01-01` | **rc≠0**, `outside declared availability era`, no CURRENT |
| Two-timezone generic validation | KLAX + KNYC, 2026-06-15..16 (synthetic full-coverage tree) | build rc=0; `validate_generic` **PASS** over 2 tz |
| Single-range generic validation | KLAX one-day (different range) | `validate_generic` **PASS** |
| Deterministic clean builds | two clean builds, distinct outputs | **identical shard hashes** (via validator `--run-determinism`) |
| Complete resume | `--resume` after fresh build | **no-op**, 0 payload bytes, 4,798,661 verification bytes, 0 shards rewritten, gen manifest + CURRENT untouched |
| Failed rebuild leaves gen unchanged | corrupt rebuild into same output | shard/manifest/CURRENT **bytes + mtimes unchanged** |
| Narrower rescope hides stale shards | 5-day → 1-day into same output | CURRENT→new gen; active shards only cover the 1-day scope |
| 36+ month bounded-resource stress | `test_bounded_resources_36_months` | 36 months; builder and independent validator PASS; peak_open_shards=4; peak_in_memory_keys=336 < 11,696; inventory_db_rows=2,924 |
| Coordinated omitted-cycle mutation | remove one complete cycle and refresh shard/coverage/source-manifest hashes and counts | **validator FAIL** on independently derived completeness |
| Coordinated fake-provenance mutation | change a row source-config hash and refresh shard/coverage/source-manifest hashes and counts | **validator FAIL** against rehashed raw source lineage |
| git diff --check | owned files | clean (no whitespace errors) |

## Byte / resource accounting (five-day KLAX, production config, `_r3`)

- Input payload bytes read: **4,638,613** · Output bytes written: **286,896**
- `peak_open_shards`: **4** · `peak_in_memory_keys`: **24,500** (single-month
  partition == the whole 5-day run; the 36-month stress proves per-partition
  boundedness across many months)
- SQLite inventory rows (whole-range disk ledger): **276**
- Resume: `bytes_read_payload=0`, `bytes_verification=4,798,661`,
  `bytes_written=0`, `shards_rewritten=0`

## Canonical evidence `_r3` generation (immutable)

Output: `data/processed/intraday_probability_forecast_adapter_v6_r3/`
`CURRENT` → `gen_767e1bd6a5_2026-06-15_2026-06-19_20260816T070354Z`

| Shard (under `generations/<gen>/shards/`) | Rows | Size (B) | SHA-256 (prefix) |
|---|---|---|---|
| `model=gefs/station=KLAX/2026-06/forecast_2026-06.csv.gz` | 10,540 | 98,431 | `2b55c9275be4…` |
| `model=gfs/station=KLAX/2026-06/forecast_2026-06.csv.gz` | 340 | 6,746 | `473e00270a57…` |
| `model=hrrr/station=KLAX/2026-06/forecast_2026-06.csv.gz` | 2,724 | 45,726 | `5af9ead8f047…` |
| `model=hrrr_supp/station=KLAX/2026-06/forecast_2026-06.csv.gz` | 10,896 | 135,993 | `5a81b752eb2c…` |

By model: hrrr 2,724 · hrrr_supp 10,896 · gfs 340 · gefs 10,540. GFS/HRRR/
GEFS/HRRR-supp row sets are **byte-identical** (as full CSV record multisets) to
`data/processed/intraday_probability_source_adapter_v4/integration_smoke/
forecast_records.csv.gz` (24,500 rows).

## Lineage binding (bound in the `_r3` coverage manifest)

| Item | Value |
|---|---|
| Config canonical SHA-256 | `767e1bd6a5fafdb85174801b1bc7ee4783d5f43b955b047d747a5d1ea6a44a1e` |
| Builder program raw SHA-256 | `308488127f44707799fdfb81f750b7a3514751bc5f39effafd52cff175f9af0f` |
| Station catalog raw SHA-256 | `2776d218f2a38f320be170746d990ecb887164ae642495810290a806bf80417d` |
| Gap evidence (hrrr_temp) | `gcs_transfer_manifest_partial.json` = `2edb9d81…c8313f` (type `immutable_transfer_manifest`) |
| Gap evidence (hrrr_supp) | `hrrr_supp_v1/progress_manifest.json` = `b214f750…d4c546` (type `terminal_gap_inventory`) |
| Lineage JSONL.gz shard | `lineage.jsonl.gz` = `22292b1ad942…0a` |

## Accepted source gaps (evidence-backed, bounded KLAX smoke)

- hrrr_temp `2026-06-17T23Z`, `2026-06-19T23Z` ← `gcs_transfer_manifest_partial.json` (`immutable_transfer_manifest`)
- hrrr_supp `2026-06-17T23Z`, `2026-06-19T23Z` ← `hrrr_supp_v1/progress_manifest.json` (`terminal_gap_inventory`)
- GFS / GEFS: 0 gaps. RAP: unsupported/deferred, hard-fails if supplied.

## Truthful availability

Every row carries `availability_certified=false`,
`availability_method=configured_delay_assumption`, empty
`certified_available_at_utc`, and `assumed_available_at_utc = cycle +
configured delay` (HRRR +45 min, HRRR supp +45 min, GFS +210 min, GEFS +240
min). The `availability.era` is a declared authorization horizon, not a
historical receipt-certification claim.

## Limitations

- Canonical evidence is the bounded five-day KLAX smoke republished into the
  immutable generation layout at `data/processed/intraday_probability_forecast_adapter_v6_r3`
  (the pre-repair flat-layout directory
  `data/processed/intraday_probability_forecast_adapter_v6` was left untouched;
  consumers should resolve generations via `CURRENT`). The 2018 and two-timezone
  builds are synthetic schema-real trees, not real 2018 receipted data.
- `forecast_records` only; no observation/label tables (out of scope for a
  FORECAST adapter).
- RAP Grid-130 is **not implemented** — `unsupported_deferred`, hard-fails if a
  root is supplied. No RAP support is claimed.
- Resume requires a completed generation; interrupted partial-month staging is
  honestly discarded and a fresh build required (no partial-month publication).
- GO certifies scalable adapter mechanics only — **never** historical coverage,
  model quality, or alpha.

## Assets

- Canonical generation: `data/processed/intraday_probability_forecast_adapter_v6_r3/`
  (`CURRENT` + `generations/<gen>/shards/*`, `coverage_manifest.json`,
  `source_manifest.json`, `lineage.jsonl.gz`)
- Machine-readable validator result: `reports/research/intraday_probability_forecast_adapter_v6/validation_result_v6.json` (PASS, 0 errors)
- Synthetic acceptance cases are reproducible through the focused test suite.
  The worker's `_evidence_2018/` and `_evidence_corrupt/` trees remain untracked
  and are explicitly non-canonical pending separately authorized cleanup.
