"""Focused adversarial tests for intraday_probability_panel_v1.

Tests the real failure modes the independent validator and builder must
fail closed on, per the repair spec:

  * non-PASS V5 validation result
  * one-byte source-table mutation (determinism-evidence hash mismatch)
  * resolved --source-dir not equal to the configured accepted_source_dir
  * wrong builder hash recorded in the panel manifest
  * wrong output (panel CSV) hash recorded in the panel manifest
  * valid-time != cycle + lead violation
  * label_available_by_decision mismatch
  * duplicate panel key

Synthetic fixtures are used ONLY for adversarial mutation. The final
integration test builds from the captured five-day source tables and the
independent validator must PASS against that build.

No network access and no redundant helper-path tests.
"""

from __future__ import annotations

import csv
import gzip
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = str(ROOT / "scripts/research")
sys.path.insert(0, SCRIPTS)

import build_intraday_probability_panel_causal_v1 as builder  # noqa: E402
import validate_intraday_probability_panel_v1 as validator  # noqa: E402

DFLT = ROOT / "configs/intraday_probability_panel_v1.json"
ACCEPTED_SOURCE = (
    ROOT / "data/processed/intraday_probability_source_adapter_v4/integration_smoke"
)


def _write_gz(path: Path, rows: list[dict], fieldnames: list[str]) -> None:
    with gzip.open(path, "wt", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def _fake_source_dir(tmp_path: Path) -> Path:
    """Minimal but well-formed V5-accepted source dir under tmp_path."""
    src = tmp_path / "source"
    src.mkdir(parents=True, exist_ok=True)
    _write_gz(
        src / "daily_labels.csv.gz",
        [
            {
                "station": "KLAX",
                "event_local_date": "2026-06-15",
                "settlement_max_temp_f": "71.0",
                "label_available_at_utc": "2026-06-17T07:00:00Z",
                "authoritative_for_kalshi": "false",
                "proxy_reason": "acis_rcc_proxy_unverified_against_nws_cli",
                "settlement_source": "acis_rcc_noaa",
            }
        ],
        [
            "station",
            "event_local_date",
            "settlement_max_temp_f",
            "label_available_at_utc",
            "authoritative_for_kalshi",
            "proxy_reason",
            "settlement_source",
        ],
    )
    # daily_labels is the only table the acceptance gate hashes; the others are
    # present but their hashes must MATCH the embedded determinism evidence.
    (src / "forecast_records.csv.gz").write_bytes(b"f")
    (src / "observation_records.csv.gz").write_bytes(b"o")
    (src / "source_manifest.json").write_text(
        json.dumps({"schema_version": 4}), encoding="utf-8"
    )
    return src


def _fake_cfg(tmp_path: Path, src: Path) -> Path:
    """Config pointing accepted_source_dir at src and naming fake V5 evidence."""
    evidence = {
        "schema_version": 1,
        "consecutive_builds": 2,
        "byte_identical": True,
        "output_sha256": {
            "forecast_records.csv.gz": builder.raw_file_sha256(src / "forecast_records.csv.gz"),
            "observation_records.csv.gz": builder.raw_file_sha256(src / "observation_records.csv.gz"),
            "daily_labels.csv.gz": builder.raw_file_sha256(src / "daily_labels.csv.gz"),
        },
    }
    ev_path = tmp_path / "determinism_evidence_v5.json"
    ev_path.write_text(json.dumps(evidence), encoding="utf-8")

    source_inventory = {
        "hrrr_v1": {"expected_cycles": 1, "available_cycles": 1, "source_gaps": []},
        "hrrr_supp_v1": {
            "expected_cycles": 1,
            "available_cycles": 1,
            "source_gaps": [],
        },
        "gfs_v1": {"expected_cycles": 1, "available_cycles": 1, "source_gaps": []},
        "gefs_v1": {"expected_cycles": 1, "available_cycles": 1, "source_gaps": []},
    }
    result = {
        "schema_version": 5,
        "status": "PASS",
        "acceptance_scope": "bounded_gap_aware_source_adapter_only",
        "forecast_rows_expected": 1,
        "forecast_rows_actual": 1,
        "observation_rows": 1,
        "label_rows": 1,
        "source_inventory": source_inventory,
        "error_count": 0,
        "errors": [],
    }
    res_path = tmp_path / "validation_result_v5.json"
    res_path.write_text(json.dumps(result), encoding="utf-8")
    lock_targets = {}
    for key in ("validator_program", "validator_config", "validator_test"):
        target = tmp_path / f"{key}.txt"
        target.write_text(key, encoding="utf-8")
        lock_targets[key] = str(target)
        lock_targets[f"{key}_sha256"] = builder.raw_file_sha256(target)
    (tmp_path / "validator_lock_v5.json").write_text(
        json.dumps({"schema_version": 5, **lock_targets}), encoding="utf-8"
    )

    cfg = json.loads(DFLT.read_text(encoding="utf-8"))
    cfg["inputs"] = {
        "accepted_source_dir": str(src),
        "accepted_validation_result": str(res_path),
        "accepted_determinism_evidence": str(ev_path),
        "accepted_validator_lock": str(tmp_path / "validator_lock_v5.json"),
        "accepted_v5_contract": {
            key: result[key]
            for key in (
                "acceptance_scope",
                "forecast_rows_expected",
                "forecast_rows_actual",
                "observation_rows",
                "label_rows",
                "source_inventory",
            )
        },
    }
    cfg_path = tmp_path / "panel_v1.json"
    cfg_path.write_text(json.dumps(cfg), encoding="utf-8")
    return cfg_path


# --------------------------------------------------------------------------
# Adversarial: source-acceptance gate
# --------------------------------------------------------------------------
def test_builder_rejects_non_pass_v5(tmp_path):
    src = _fake_source_dir(tmp_path)
    cfg_path = _fake_cfg(tmp_path, src)
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    # corrupt the fake V5 result to FAIL after the gate config was written
    res = json.loads((tmp_path / "validation_result_v5.json").read_text(encoding="utf-8"))
    res["status"] = "FAIL"
    (tmp_path / "validation_result_v5.json").write_text(json.dumps(res), encoding="utf-8")
    errors: list[str] = []
    builder.verify_v5_acceptance(cfg, src.resolve(), errors)
    assert any("status" in e and "PASS" in e for e in errors), errors


def test_builder_rejects_source_byte_mutation(tmp_path):
    src = _fake_source_dir(tmp_path)
    cfg_path = _fake_cfg(tmp_path, src)
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    # flip the first byte of daily_labels table -> hash no longer matches evidence
    orig = (src / "daily_labels.csv.gz").read_bytes()
    mut = b"\xff" + orig[1:]
    if mut == orig:  # extremely unlikely, but guard
        mut = b"\x00" + orig[1:]
    (src / "daily_labels.csv.gz").write_bytes(mut)
    errors: list[str] = []
    builder.verify_v5_acceptance(cfg, src.resolve(), errors)
    assert any("byte mismatch" in e and "daily_labels" in e for e in errors), errors


def test_builder_rejects_source_dir_mismatch(tmp_path):
    src = _fake_source_dir(tmp_path)
    cfg_path = _fake_cfg(tmp_path, src)
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    other = tmp_path / "other_source"
    other.mkdir(parents=True, exist_ok=True)
    errors: list[str] = []
    builder.verify_v5_acceptance(cfg, other, errors)
    assert any("does not equal configured accepted_source_dir" in e for e in errors), errors


def test_builder_accepts_matching_v5_evidence(tmp_path):
    src = _fake_source_dir(tmp_path)
    cfg_path = _fake_cfg(tmp_path, src)
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    errors: list[str] = []
    builder.verify_v5_acceptance(cfg, src.resolve(), errors)
    assert not errors, errors


def test_builder_rejects_wrong_exact_v5_inventory(tmp_path):
    src = _fake_source_dir(tmp_path)
    cfg_path = _fake_cfg(tmp_path, src)
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    result_path = tmp_path / "validation_result_v5.json"
    result = json.loads(result_path.read_text(encoding="utf-8"))
    result["observation_rows"] = 2
    result_path.write_text(json.dumps(result), encoding="utf-8")
    errors: list[str] = []
    builder.verify_v5_acceptance(cfg, src.resolve(), errors)
    assert any("observation_rows" in error for error in errors), errors


# --------------------------------------------------------------------------
# Adversarial: causality contract
# --------------------------------------------------------------------------
def test_valid_time_not_cycle_plus_lead_rejected():
    forecast_rows = {
        "model": "hrrr",
        "station": "KLAX",
        "cycle_utc": "2026-06-15T07:00:00Z",
        "forecast_hour": "3",
        # valid time 09:00Z instead of 10:00Z -> violates valid == cycle + lead
        "valid_time_utc": "2026-06-15T09:00:00Z",
        "variable": "temperature_2m",
        "member": "",
        "value": "60.0",
        "source_grid_identity_sha256": "g0",
        "grid_identity_basis": "hrrr_grid_map",
        "assumed_available_at_utc": "2026-06-15T07:45:00Z",
    }
    errors: list[str] = []
    builder.build_forecast_index([forecast_rows], errors)
    assert any("valid-time identity mismatch" in e for e in errors), errors


def test_label_available_by_decision_computed_strictly():
    # label available AFTER the (last) decision of the day -> must be 0
    label = {
        "label_available_at_utc": "2026-06-16T07:00:00Z",
        "settlement_max_temp_f": "71.0",
    }
    dec = datetime(2026, 6, 15, 12, 0, tzinfo=timezone.utc)
    assert builder._label_available_by_decision(label, dec) == 0
    # label available BEFORE the decision -> must be 1
    label2 = {"label_available_at_utc": "2026-06-15T11:00:00Z"}
    assert builder._label_available_by_decision(label2, dec) == 1


# --------------------------------------------------------------------------
# Adversarial: validator hash / manifest integrity
# --------------------------------------------------------------------------
def _write_real_manifest(output: Path, cfg: dict) -> dict:
    builder_path = ROOT / "scripts/research/build_intraday_probability_panel_causal_v1.py"
    station = cfg["stations"][0]
    dates = cfg["event_dates_local"]
    panel = output / f"panel_{station}_{dates[0]}_{dates[-1]}.csv"
    coverage = output / f"coverage_ledger_{station}_{dates[0]}_{dates[-1]}.csv"
    manifest = {
        "schema_version": 1,
        "panel_id": cfg["panel_id"],
        "status": "SUCCESS",
        "config_canonical_sha256": validator.object_canonical_sha256(cfg),
        "program_raw_sha256": validator.file_sha256(builder_path),
        "panel_csv_sha256": validator.file_sha256(panel),
        "coverage_ledger_csv_sha256": validator.file_sha256(coverage),
        "resolved_input_source_dir": str(ACCEPTED_SOURCE.resolve().as_posix()),
        "accepted_input_hashes": {
            "forecast_records.csv.gz": validator.file_sha256(ACCEPTED_SOURCE / "forecast_records.csv.gz"),
            "observation_records.csv.gz": validator.file_sha256(ACCEPTED_SOURCE / "observation_records.csv.gz"),
            "daily_labels.csv.gz": validator.file_sha256(ACCEPTED_SOURCE / "daily_labels.csv.gz"),
            "source_manifest.json": validator.file_sha256(ACCEPTED_SOURCE / "source_manifest.json"),
        },
        "accepted_v5_evidence": {
            "validation_result": "reports/research/intraday_probability_source_adapter_v5/validation_result_v5.json",
            "validation_result_sha256": validator.file_sha256(
                ROOT / "reports/research/intraday_probability_source_adapter_v5/validation_result_v5.json"
            ),
            "determinism_evidence": "reports/research/intraday_probability_source_adapter_v5/determinism_evidence_v5.json",
            "determinism_evidence_sha256": validator.file_sha256(
                ROOT / "reports/research/intraday_probability_source_adapter_v5/determinism_evidence_v5.json"
            ),
            "validator_lock": "reports/research/intraday_probability_source_adapter_v5/validator_lock_v5.json",
            "validator_lock_sha256": validator.file_sha256(
                ROOT / "reports/research/intraday_probability_source_adapter_v5/validator_lock_v5.json"
            ),
            "status": "PASS",
            "error_count": 0,
        },
    }
    (output / "panel_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def test_validator_detects_wrong_output_hash(tmp_path):
    cfg = json.loads(DFLT.read_text(encoding="utf-8"))
    out = tmp_path / "out"
    out.mkdir(parents=True, exist_ok=True)
    station = cfg["stations"][0]
    dates = cfg["event_dates_local"]
    panel = out / f"panel_{station}_{dates[0]}_{dates[-1]}.csv"
    coverage = out / f"coverage_ledger_{station}_{dates[0]}_{dates[-1]}.csv"
    panel.write_text("station\nKLAX\n", encoding="utf-8")
    coverage.write_text("accepted_source_gaps_utc\nx\n", encoding="utf-8")
    _write_real_manifest(out, cfg)
    (out / "panel_manifest.json")  # written
    # now tamper the panel CSV so its hash no longer matches the manifest
    panel.write_text("station\nKLAX\nKLAX\n", encoding="utf-8")
    errors: list[str] = []
    validator.validate_manifest_and_coverage(out, ACCEPTED_SOURCE, cfg, errors)
    assert any("panel CSV hash" in e for e in errors), errors


def test_validator_detects_wrong_builder_hash(tmp_path):
    cfg = json.loads(DFLT.read_text(encoding="utf-8"))
    out = tmp_path / "out"
    out.mkdir(parents=True, exist_ok=True)
    station = cfg["stations"][0]
    dates = cfg["event_dates_local"]
    (out / f"panel_{station}_{dates[0]}_{dates[-1]}.csv").write_text(
        "station\nKLAX\n", encoding="utf-8"
    )
    (out / f"coverage_ledger_{station}_{dates[0]}_{dates[-1]}.csv").write_text(
        "accepted_source_gaps_utc\n2026-06-17T23:00:00Z 2026-06-19T23:00:00Z\n",
        encoding="utf-8",
    )
    manifest = _write_real_manifest(out, cfg)
    manifest["program_raw_sha256"] = "0" * 64  # wrong builder hash
    (out / "panel_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    errors: list[str] = []
    validator.validate_manifest_and_coverage(out, ACCEPTED_SOURCE, cfg, errors)
    assert any("builder program hash" in e for e in errors), errors


def test_validator_detects_source_mutation(tmp_path):
    cfg = json.loads(DFLT.read_text(encoding="utf-8"))
    out = tmp_path / "out"
    out.mkdir(parents=True, exist_ok=True)
    station = cfg["stations"][0]
    dates = cfg["event_dates_local"]
    (out / f"panel_{station}_{dates[0]}_{dates[-1]}.csv").write_text(
        "station\nKLAX\n", encoding="utf-8"
    )
    (out / f"coverage_ledger_{station}_{dates[0]}_{dates[-1]}.csv").write_text(
        "accepted_source_gaps_utc\n2026-06-17T23:00:00Z 2026-06-19T23:00:00Z\n",
        encoding="utf-8",
    )
    manifest = _write_real_manifest(out, cfg)
    manifest["accepted_input_hashes"]["daily_labels.csv.gz"] = "a" * 64
    (out / "panel_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    errors: list[str] = []
    validator.validate_manifest_and_coverage(out, ACCEPTED_SOURCE, cfg, errors)
    assert any("source mutation" in e for e in errors), errors


# --------------------------------------------------------------------------
# End-to-end: captured five-day data + independent validator PASS
# --------------------------------------------------------------------------
def _run(args):
    env = dict(os.environ)
    proc = subprocess.run(
        [sys.executable, "-B"] + args,
        capture_output=True,
        text=True,
        env=env,
        cwd=str(ROOT),
    )
    return proc.returncode, proc.stdout, proc.stderr


def _mutate_real_panel(source: Path, target: Path, mutate) -> None:
    shutil.copytree(source, target)
    cfg = json.loads(DFLT.read_text(encoding="utf-8"))
    station = cfg["stations"][0]
    dates = cfg["event_dates_local"]
    panel = target / f"panel_{station}_{dates[0]}_{dates[-1]}.csv"
    with open(panel, encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
        fieldnames = list(rows[0])
    mutate(rows)
    with open(panel, "w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    manifest_path = target / "panel_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["panel_csv_sha256"] = validator.file_sha256(panel)
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")


def test_real_build_deterministic_and_validator_pass(tmp_path):
    build_script = str(ROOT / "scripts/research/build_intraday_probability_panel_causal_v1.py")
    validate_script = str(ROOT / "scripts/research/validate_intraday_probability_panel_v1.py")
    out = tmp_path / "out"
    rc, so, se = _run(
        [
            build_script,
            "--config", str(DFLT),
            "--source-dir", str(ACCEPTED_SOURCE),
            "--output-dir", str(out),
        ]
    )
    assert rc == 0, f"build failed: {rc}\n{so}\n{se}"
    cfg = json.loads(DFLT.read_text(encoding="utf-8"))
    station = cfg["stations"][0]
    dates = cfg["event_dates_local"]
    panel = out / f"panel_{station}_{dates[0]}_{dates[-1]}.csv"
    with open(panel, newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == 855, f"expected 855 rows, got {len(rows)}"
    # real duplicate-key uniqueness invariant
    keys = {(r["station"], r["event_local_date"], r["decision_time_utc"], r["threshold_f"]) for r in rows}
    assert len(keys) == len(rows) == 855, "duplicate panel keys in real build"
    assert all(r["gradient_materialized"] == "0" for r in rows)
    assert all(
        r["gradient_unavailable_reason"] == "gradient_timing_window_mismatch" for r in rows
    )
    assert all(r["label_available_by_decision"] == "0" for r in rows)
    assert all(r["label_max_temp_f"] != "" for r in rows)

    # two builds into fresh dirs must produce byte-identical panel CSVs
    out2 = tmp_path / "out2"
    rc2, so2, se2 = _run(
        [
            build_script,
            "--config", str(DFLT),
            "--source-dir", str(ACCEPTED_SOURCE),
            "--output-dir", str(out2),
        ]
    )
    assert rc2 == 0, f"second build failed: {rc2}\n{so2}\n{se2}"
    b1 = panel.read_bytes()
    b2 = (out2 / f"panel_{station}_{dates[0]}_{dates[-1]}.csv").read_bytes()
    assert b1 == b2, "panel build is not byte-deterministic"

    # independent validator must PASS against the real locked evidence
    rc3, so3, se3 = _run(
        [
            validate_script,
            "--config", str(DFLT),
            "--accepted-dir", str(ACCEPTED_SOURCE),
            "--output-dir", str(out),
        ]
    )
    assert rc3 == 0, f"validator failed: {rc3}\n{so3}\n{se3}"
    assert '"status": "PASS"' in so3, so3
    assert '"row_count": 855' in so3, so3
    assert '"error_count": 0' in so3, so3

    # A real duplicate with the manifest hash updated must fail on semantics,
    # not merely because bytes changed.
    duplicate_out = tmp_path / "duplicate"
    _mutate_real_panel(out, duplicate_out, lambda mutated: mutated.append(dict(mutated[0])))
    rc4, so4, se4 = _run(
        [
            validate_script,
            "--config", str(DFLT),
            "--accepted-dir", str(ACCEPTED_SOURCE),
            "--output-dir", str(duplicate_out),
        ]
    )
    assert rc4 != 0, f"duplicate panel unexpectedly passed\n{so4}\n{se4}"
    assert "duplicate panel key" in so4, so4

    # Label availability is metadata, but a wrong value would enable leakage
    # in a downstream trainer. Prove the independent validator rejects it.
    label_out = tmp_path / "label_availability"
    _mutate_real_panel(
        out, label_out, lambda mutated: mutated[0].__setitem__("label_available_by_decision", "1")
    )
    rc5, so5, se5 = _run(
        [
            validate_script,
            "--config", str(DFLT),
            "--accepted-dir", str(ACCEPTED_SOURCE),
            "--output-dir", str(label_out),
        ]
    )
    assert rc5 != 0, f"leaky label availability unexpectedly passed\n{so5}\n{se5}"
    assert "label_available_by_decision mismatch" in so5, so5

    # Change a current-forecast feature while preserving manifest integrity.
    # This specifically proves the validator reconstructs the value itself.
    forecast_out = tmp_path / "forecast_current"
    def corrupt_current(mutated):
        target = next(row for row in mutated if row["hrrr_obs_error_f"] not in ("", "NaN"))
        target["hrrr_obs_error_f"] = str(float(target["hrrr_obs_error_f"]) + 10.0)

    _mutate_real_panel(out, forecast_out, corrupt_current)
    rc6, so6, se6 = _run(
        [
            validate_script,
            "--config", str(DFLT),
            "--accepted-dir", str(ACCEPTED_SOURCE),
            "--output-dir", str(forecast_out),
        ]
    )
    assert rc6 != 0, f"wrong current forecast unexpectedly passed\n{so6}\n{se6}"
    assert "hrrr_obs_error_f mismatch" in so6, so6
