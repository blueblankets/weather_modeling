# Intraday Probability Panel V1 — Causal KLAX Five-Day Sample (Repair Generation 4)

Status: **GO_FOR_BOUNDED_CAUSAL_PANEL_USE** (fail-closed handoff repaired)

This report SUPERSEDES the earlier narrative in this file. The builder now
enforces the accepted V5 source-adapter bytes and the declared causal
contract (latest valid time <= decision, no interpolation) before producing
any row. Scope remains strictly **KLAX, event local dates 2026-06-15 .. 2026-06-19**,
a five-day single-station sample. **No training, no Kalshi market work, no PnL,
no profitability analysis, and no full-history claim.**

---

## 1. Repairs from the previous handoff (defect -> fix)

| # | Defect | Repair |
|---|--------|--------|
| 1 | Builder did not require/verify V5 PASS, did not bind source bytes to V5. | Fail-closed `verify_v5_acceptance` loads the configured V5 result, determinism evidence, and validator lock. It requires PASS/zero errors, exact accepted row and per-model cycle/gap inventory, matching table hashes, a valid validator/config/test lock, and the exact configured source directory. |
| 2 | V5 accepts the V4-built tables; not a separate dataset. | The gate now binds the exact V4-integrity tables to V5. The manifest records `accepted_v5_evidence` (result/evidence/lock paths + hashes + PASS-status) and `source_manifest_bound`. |
| 3 | Config claimed smallest valid_time >= decision; code used latest <= decision. | Config `current_hour_selection` now states the conservative implemented rule: **latest valid_time_utc <= decision_time_utc** from an already-assumed-available cycle, **no interpolation**. Remaining max uses future valid times strictly after decision **only from that already-issued cycle**. |
| 4 | `label_available_by_decision` omitted. | Builder emits strict `label_available_by_decision = 1 iff label_available_at_utc <= decision_time_utc else 0`. All label/outcome fields (incl. `label_max_temp_f`) are metadata columns only, kept out of feature space. |
| 5 | Lock did not bind builder, actual `--config`, panel hash, coverage hash, or bound sources; no source-mutation detection. | `validate_lock` pins validator + actual `--config` + test + builder by content hash. `validate_manifest_and_coverage` verifies builder program hash, canonical config hash, panel CSV hash, coverage ledger hash + content, source-table hashes (mutation), resolved source-dir, and the bound V5 evidence. Filesystem mtimes are deliberately not treated as integrity evidence. |
| 9 | Validator checked remaining maxima but not selected cycles, HRRR/GFS current errors, or supplemental HRRR current values. | The independent validator now reconstructs selected cycles, latest-valid-at-or-before-decision temperatures, HRRR/GFS observation errors, and all four HRRR supplemental current values for every row. |
| 10 | Duplicate-key test never called production code. | Removed the tuple-only test. The real integration smoke now mutates a built panel, refreshes its manifest hash, and proves the validator rejects the semantic duplicate. The same smoke adversarially changes label availability and a current-forecast feature. |
| 6 | REPORT.md stale. | This rewritten report supersedes it with current counts/hashes/commands. |
| 7 | Gradients July vs panel June. | Gradients remain explicitly unavailable with `gradient_unavailable_reason = gradient_timing_window_mismatch` on every row; no fabricated or expanded gradient values. |
| 8 | Claimed full-directory determinism while manifests carry wall-clock. | Panel CSV and coverage ledger are **byte-identical** across consecutive builds; the manifest is NOT claimed byte-identical (its `created_at_utc` is wall-clock). |

---

## 2. Scope and provenance

- Station: **KLAX**. Event local dates: **2026-06-15 .. 2026-06-19** (single 5-day sample).
- Decision grid: local 05:00–19:00, 15-minute cadence = **285 decision times**; thresholds 65/70/75 °F = **855 panel rows**.
- Source: `data/processed/intraday_probability_source_adapter_v4/integration_smoke/`
  (forecast, observation, daily_labels, source_manifest). Accepted as the V5-validated bytes.
- V5 evidence read and bound (see manifest `accepted_v5_evidence`):
  `reports/research/intraday_probability_source_adapter_v5/{validation_result_v5.json, determinism_evidence_v5.json, validator_lock_v5.json}`.

## 3. Causality contract enforced

- Exact station and local-date windows via `ZoneInfo` (`America/Los_Angeles`, DST-aware).
- `valid_time == cycle + lead` validated for every forecast row.
- Model-specific grid identity carried and matched to the config.
- Assumed publication delays: availability = `cycle + delay`; never used before
  assumed availability.
- **Current-value comparison = latest valid_time <= decision** from an already
  available cycle; no interpolation.
- Remaining max uses future valid times (strictly after decision) **only from
  that already-issued cycle**.
- ASOS gated by `obs_time + 15m <= decision` and `decision - obs_time <= 3h`;
  no future observations.
- Duplicate `(station, event_local_date, decision_time_utc, threshold_f)` keys rejected.
- Explicit missingness via `is_missing_*` flags; no invented values.
- Two HRRR source gaps (`2026-06-17T23:00:00Z`, `2026-06-19T23:00:00Z`) preserved,
  never imputed, never used as a selected cycle.
- Gradients integrated only on exact station+decision key match; otherwise
  explicit `gradient_unavailable_reason = gradient_timing_window_mismatch`.

## 4. Exact commands and results

All commands run from the repo root (`E:\Projects\kalshi_weather_agent_loops`).

### 4.1 Focused tests
```
./.venv/Scripts/python.exe -m pytest tests/test_intraday_probability_panel_causal_v1.py -q
```
Result: **11 passed** in 20.59 s (exit 0). Adversarial coverage: non-PASS V5,
one-byte source mutation, source-dir mismatch, wrong output hash, wrong builder
hash, source mutation, exact V5 inventory mismatch, valid-time violation,
real duplicate-key and label-availability mutations, a current-forecast-value
mutation, plus a real five-day build + independent validator PASS.

### 4.2 Ruff
```
./.venv/Scripts/python.exe -m ruff check \
  scripts/research/build_intraday_probability_panel_causal_v1.py \
  scripts/research/validate_intraday_probability_panel_v1.py \
  tests/test_intraday_probability_panel_causal_v1.py
```
Result: **All checks passed!** (exit 0)

### 4.3 Real five-day build
```
./.venv/Scripts/python.exe scripts/research/build_intraday_probability_panel_causal_v1.py \
    --config configs/intraday_probability_panel_v1.json \
    --source-dir data/processed/intraday_probability_source_adapter_v4/integration_smoke \
    --output-dir data/processed/intraday_probability_panel_v1
```
Result: **BUILD OK**, 855 rows. The V5 gate is enforced before any row is built.

### 4.4 Independent locked validation
```
./.venv/Scripts/python.exe scripts/research/validate_intraday_probability_panel_v1.py \
    --config configs/intraday_probability_panel_v1.json \
    --accepted-dir data/processed/intraday_probability_source_adapter_v4/integration_smoke \
    --output-dir data/processed/intraday_probability_panel_v1 \
    --result-out reports/research/intraday_probability_panel_v1/validation_result_v1.json
```
Result: **status PASS, error_count 0, row_count 855, exit 0**.
`lock_status: checked` (validator + config + test + builder pinned).

### 4.5 Deterministic rerun / hash comparison
Two consecutive builds produced byte-identical panel and coverage CSVs
(reported to the nearest replicate run):
```
panel     4fc354b4b5d7914dd6ba257cc8804ec1fcc2e5ca88f5035f892bc0e0af7b74de   (identical across builds)
coverage  d6a4d7d9d9856ec080e8062246473adc177c6da5610a30d03f8ad958ed8e2077   (identical across builds)
```
Panel and coverage are byte-identical across builds. **The manifest is NOT
claimed byte-identical** because `created_at_utc` is wall-clock (defect #8).

## 5. Outputs

- `data/processed/intraday_probability_panel_v1/panel_KLAX_2026-06-15_2026-06-19.csv`
  (855 rows; 64 columns incl. `label_available_by_decision`, 0 duplicate keys).
- `data/processed/intraday_probability_panel_v1/coverage_ledger_KLAX_2026-06-15_2026-06-19.csv`.
- `data/processed/intraday_probability_panel_v1/panel_manifest.json`
  (binds program/config/panel/coverage/source/V5 evidence).

### Missingness (row-level, independent validator)
```
missing_asos=111, missing_hrrr=0, missing_hrrr_supp=0,
missing_gfs=42, missing_gefs=48, gradient_integrated=0
forecast_value_checks=2475
source_gaps_preserved_and_unimputed=true
```
`label_available_by_decision` is **0 on all 855 rows** (every ACIS
`label_available_at_utc` is well after the last decision of its event day); the
raw `label_available_at_utc` values are retained per row for downstream
training to enforce label-publication causality itself.

## 6. Hashes

| Artifact | SHA-256 |
|---|---|
| builder program | `0d83b651dbcf059c5c31b682eb54d4c4fb8ad39bad50b49122a17e171d7b3f9a` |
| validator program | `b9ad1a42e05bc84d3bae8d8a36723f5a2db8c5dee76c74c129a0837a024aa835` |
| validator config (raw) | `d27ca3d8f253de398e7b7f8a04fd43d070fe8dff8cdb7b52da494b79985b341d` |
| validator config (canonical) | `bbd5a8899eca22a3ce5ba9d8fdd06a7baef5615b8d6ecb6f14aef7802b927111` |
| focused test | `7dd8d1b2f6f2d03b23afa0bef012a8805bff07f2cfb091671999fdcb085ca897` |
| validator lock (gen 4) | `ad5e83b5cd3357d193f1601889ec23862509aefeb2a870e7aa174f6f1f6e4ba1` |
| panel CSV (canonical) | `4fc354b4b5d7914dd6ba257cc8804ec1fcc2e5ca88f5035f892bc0e0af7b74de` |
| coverage ledger CSV | `d6a4d7d9d9856ec080e8062246473adc177c6da5610a30d03f8ad958ed8e2077` |

Inputs (identical to accepted V5 determinism evidence):

| Input | SHA-256 |
|---|---|
| `forecast_records.csv.gz` | `44358013d595789640cc02cd5e5359182f77c139cf40c071478f3aee2b7ad951` |
| `observation_records.csv.gz` | `1fd69d17b831afa5edabd84ebb47a2e9f67771f83248dc7e4cdf3aecd34b1b9d` |
| `daily_labels.csv.gz` | `87b6140ad9e02e02edd0114255faa5c79e14dabaf48b1762f90f69558674111a` |
| `source_manifest.json` | `82873b8c34441036707fbb859f202e0faf8e3f556bde309396522015a8cab0eb` |
| V5 result | `8d65d55409632a5d236ada6903de57e6f10dfbe5b6a351fbc4d8a5825c07aa26` |
| V5 determinism evidence | `383eff0a68a7fcf61f49cdaca0431e876ee5698241a023fd6c84bcc2ea1fbc1d` |
| V5 validator lock | `6d88d2b05f860887a161a8cb1feaae33c97e1077201a98a4ec71a58bfebbb26b` |

## 7. Limitations (honest)

- Five dates / one station / 285 decisions / 855 rows is an integration smoke,
  **not** a training set and **not** a full-history claim.
- ACIS labels are a non-authoritative proxy; `label_authoritative_for_kalshi =
  false`. In this sample ACIS and ASOS daily maxima differ by ~1 °F.
- Historical observation availability is assumption-based (uncertified), never
  receipt-certified.
- Gradients apply to July dates, not June; kept explicitly unavailable.
- The manifest is not byte-deterministic across builds (wall-clock timestamp).
- Symmetric decision-time semantics are the conservative implemented rule
  (latest valid <= decision); no interpolation.

## 8. Verdict

**GO_FOR_BOUNDED_CAUSAL_PANEL_USE.** The builder now fail-closes on the
accepted V5 source-adapter bytes, the causal contract uses the conservative
late-valid<=decision rule with `label_available_by_decision` enforced and every
label/outcome field kept out of feature space, and the independent validator
binds the builder/config/panel/coverage hashes plus the V5 evidence and
detects source mutation. All 855 rows validated PASS (exit 0), lint clean.
The independent validation performed 2,475 model-feature checks, including
selected-cycle and current-value semantics.
