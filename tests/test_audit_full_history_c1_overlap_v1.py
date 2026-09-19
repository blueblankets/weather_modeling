import csv
import gzip
import json
from pathlib import Path

from scripts.research import audit_full_history_c1_overlap_v1 as A


def _write_csv(path: Path, rows: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(path, "wt", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def _write_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, sort_keys=True), encoding="utf-8")


def _base_rows() -> tuple[dict[str, str], dict[str, str]]:
    key = {
        "station": "KATL",
        "event_local_date": "2025-09-01",
        "decision_time_utc": "2025-09-01T09:00:00Z",
    }
    c0 = {
        **key,
        **{field: "1" for field in A.C0_FIELDS},
        **{field: "x" for field in A.LABEL_FIELDS},
    }
    c0["label_max_temp_f"] = "81"
    rebuilt = {**c0, **{field: "1" for field in A.LAV_FIELDS}}
    return c0, rebuilt


def _fixture(tmp_path: Path, monkeypatch, *, missing_asos_keys=()) -> dict[str, Path]:
    monkeypatch.setattr(A, "C1_STATIONS", ("KATL",))
    c0, rebuilt = _base_rows()

    accepted_view = tmp_path / "accepted" / "KATL" / "training_view.csv.gz"
    _write_csv(accepted_view, [c0])

    accepted_panel = tmp_path / "accepted_panels" / "KATL" / "panel.csv.gz"
    panel_rows = [{**c0, "is_missing_asos": "0", "threshold_f": "65"}]
    for extra_key in missing_asos_keys:
        panel_rows.append({
            **c0,
            "event_local_date": extra_key[1],
            "decision_time_utc": extra_key[2],
            "is_missing_asos": "1",
            "threshold_f": "65",
        })
    _write_csv(accepted_panel, panel_rows)

    lav = tmp_path / "lav.csv.gz"
    lav_row = {
        **{field: c0[field] for field in A.KEY_FIELDS},
        "availability_lag_minutes": "30",
        "lav_remaining_max_minus_operator_base_f": "1",
        "lav_first_remaining_minus_current_temp_f": "1",
        "forecast_age_minutes": "1",
        "is_missing_lav": "1",
    }
    _write_csv(lav, [lav_row])
    monkeypatch.setattr(A, "ACCEPTED_C1_LAV_FEATURE_SHA256", A.sha256_file(lav))

    report_root = tmp_path / "corrected_reports"
    source_root = tmp_path / "source_manifests"
    forecast_root = tmp_path / "forecast_dataset"
    rebuilt_prepared_root = tmp_path / "rebuilt_prepared"
    panel_config = report_root / "KATL" / "PANEL_CONFIG.json"
    # A placeholder config is enough for tests that never invoke left-edge proof.
    _write_json(panel_config, {"station": "KATL", "inputs": {"forecast": {}}})

    index = {
        "verdict": "PASS",
        "stations": {
            "KATL": {
                "artifacts": {
                    "view": {"bytes": accepted_view.stat().st_size, "sha256": A.sha256_file(accepted_view)},
                    "panel": {"bytes": accepted_panel.stat().st_size, "sha256": A.sha256_file(accepted_panel)},
                    "panel_config": {"bytes": panel_config.stat().st_size, "sha256": A.sha256_file(panel_config)},
                }
            }
        },
    }
    index_path = tmp_path / "INDEX.json"
    _write_json(index_path, index)
    monkeypatch.setattr(A, "ACCEPTED_C0_INDEX_SHA256", A.sha256_file(index_path))

    panel_root = tmp_path / "rebuilt"
    _write_csv(panel_root / "station=KATL" / "month=2025-09" / "training_view.csv.gz", [rebuilt])
    return {
        "accepted": tmp_path / "accepted",
        "accepted_panels": tmp_path / "accepted_panels",
        "index": index_path,
        "lav": lav,
        "reports": report_root,
        "sources": source_root,
        "forecast": forecast_root,
        "prepared": rebuilt_prepared_root,
        "rebuilt": panel_root,
    }


def _audit(paths: dict[str, Path]):
    return A.audit(
        paths["rebuilt"],
        paths["accepted"],
        paths["index"],
        paths["lav"],
        paths["accepted_panels"],
        paths["reports"],
        paths["sources"],
        paths["forecast"],
        paths["prepared"],
    )


def test_generic_extra_fails(tmp_path, monkeypatch):
    paths = _fixture(tmp_path, monkeypatch)
    _, extra = _base_rows()
    extra["decision_time_utc"] = "2025-09-01T09:15:00Z"
    _write_csv(paths["rebuilt"] / "station=KATL" / "month=2025-09" / "training_view.csv.gz", [_base_rows()[1], extra])

    result = _audit(paths)
    assert result["verdict"] == "FAIL"
    assert result["unexpected_extra_overlap_keys"] == 1
    assert result["proven_frozen_missing_asos_extra_keys"] == 0


def test_proven_asos_extra_passes(tmp_path, monkeypatch):
    extra_key = ("KATL", "2025-09-01", "2025-09-01T09:15:00Z")
    paths = _fixture(tmp_path, monkeypatch, missing_asos_keys=(extra_key,))
    _, extra = _base_rows()
    extra["decision_time_utc"] = extra_key[2]
    _write_csv(paths["rebuilt"] / "station=KATL" / "month=2025-09" / "training_view.csv.gz", [_base_rows()[1], extra])

    result = _audit(paths)
    assert result["verdict"] == "PASS"
    assert result["proven_frozen_missing_asos_extra_keys"] == 1
    assert result["unexpected_extra_overlap_keys"] == 0


def test_unexplained_field_diff_fails(tmp_path, monkeypatch):
    paths = _fixture(tmp_path, monkeypatch)
    _, rebuilt = _base_rows()
    rebuilt["current_temp_f"] = "2"
    _write_csv(paths["rebuilt"] / "station=KATL" / "month=2025-09" / "training_view.csv.gz", [rebuilt])

    result = _audit(paths)
    assert result["verdict"] == "FAIL"
    assert result["field_difference_counts"] == {"current_temp_f": 1}
    assert result["unproven_field_difference_count"] == 1


def test_narrowly_proven_left_edge_expansion_passes(tmp_path, monkeypatch):
    paths = _fixture(tmp_path, monkeypatch)
    _, rebuilt = _base_rows()
    rebuilt["hrrr_remaining_max_f"] = "2"
    rebuilt["consensus_remaining_max_f"] = "2"
    rebuilt["lav_remaining_max_minus_operator_base_f"] = "2"
    _write_csv(paths["rebuilt"] / "station=KATL" / "month=2025-09" / "training_view.csv.gz", [rebuilt])

    predecessor_shard = (
        paths["forecast"] / "months" / "2025-08" / "shards" /
        "model=hrrr" / "station=KATL" / "2025-09" / "forecast_2025-09.csv.gz"
    )
    spillover_row = {
        "model": "hrrr",
        "station": "KATL",
        "cycle_utc": "2025-09-01T00:00:00Z",
        "valid_time_utc": "2025-09-01T12:00:00Z",
        "assumed_available_at_utc": "2025-09-01T03:00:00Z",
    }
    _write_csv(predecessor_shard, [spillover_row])

    checkpoint = {
        "months": {
            "2025-08": {
                "objects": {
                    "shards/model=hrrr/station=KATL/2025-09/forecast_2025-09.csv.gz": {
                        "sha256": A.sha256_file(predecessor_shard),
                        "size_bytes": predecessor_shard.stat().st_size,
                    }
                }
            }
        }
    }
    checkpoint_bytes = json.dumps(checkpoint, sort_keys=True).encode("utf-8")
    checkpoint_sha = __import__("hashlib").sha256(checkpoint_bytes).hexdigest()
    checkpoint_path = paths["forecast"] / "checkpoint" / "versions" / f"{checkpoint_sha}.json"
    checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
    checkpoint_path.write_bytes(checkpoint_bytes)

    source_manifest = {
        "partition_start_month": "2025-09",
        "checkpoint_sha256": checkpoint_sha,
        "sources": [{"partition": "2025-09", "model": "hrrr"}],
    }
    source_manifest_path = paths["sources"] / "KATL" / "FORECAST_SOURCE_ASSEMBLY_V1.json"
    _write_json(source_manifest_path, source_manifest)
    panel_config_path = paths["reports"] / "KATL" / "PANEL_CONFIG.json"
    _write_json(panel_config_path, {
        "station": "KATL",
        "inputs": {"forecast": {
            "manifest_path": "ignored/FORECAST_SOURCE_ASSEMBLY_V1.json",
            "manifest_sha256": A.sha256_file(source_manifest_path),
        }},
    })

    index = json.loads(paths["index"].read_text(encoding="utf-8"))
    index["stations"]["KATL"]["artifacts"]["panel_config"] = {
        "bytes": panel_config_path.stat().st_size,
        "sha256": A.sha256_file(panel_config_path),
    }
    _write_json(paths["index"], index)
    monkeypatch.setattr(A, "ACCEPTED_C0_INDEX_SHA256", A.sha256_file(paths["index"]))

    result = _audit(paths)
    assert result["verdict"] == "PASS"
    assert result["field_difference_counts"] == {
        "consensus_remaining_max_f": 1,
        "hrrr_remaining_max_f": 1,
        "lav_remaining_max_minus_operator_base_f": 1,
    }
    assert result["unproven_field_difference_count"] == 0
    proof = result["proven_left_edge_expansions"]["KATL"]
    assert proof["predecessor_partition_month"] == "2025-08"
    assert proof["spillover_objects"]["hrrr"]["sha256"] == A.sha256_file(predecessor_shard)


def _install_proven_klax_observation_divergence(paths: dict[str, Path], monkeypatch) -> None:
    accepted_output_sha = "accepted-lcd-output-sha"
    accepted_manifest = {
        "verdict": "PASS",
        "station": "KLAX",
        "output": {"sha256": accepted_output_sha},
        "selection_policy": {
            "priority": ["page2", "five_minute", "lcd_hourly"],
            "cross_source_averaging_allowed": False,
            "interpolation_allowed": False,
            "station_substitution_allowed": False,
        },
        "lcd_fallback": {"fallback_rows_added": 3329},
        "decision_coverage": {"recovered": 5076},
    }
    accepted_manifest_path = paths["sources"] / "OBSERVATION_LCD_FALLBACK_PILOT_V1.json"
    _write_json(accepted_manifest_path, accepted_manifest)
    monkeypatch.setattr(A, "ACCEPTED_KLAX_LCD_FALLBACK_MANIFEST_SHA256", A.sha256_file(accepted_manifest_path))
    monkeypatch.setattr(A, "ACCEPTED_KLAX_LCD_FALLBACK_OUTPUT_SHA256", accepted_output_sha)

    panel_config_path = paths["reports"] / "KLAX" / "PANEL_CONFIG.json"
    _write_json(panel_config_path, {
        "station": "KLAX",
        "inputs": {"observations": {
            "manifest_path": "ignored/OBSERVATION_LCD_FALLBACK_PILOT_V1.json",
            "manifest_sha256": A.sha256_file(accepted_manifest_path),
            "sha256": accepted_output_sha,
        }, "forecast": {}},
    })

    index = json.loads(paths["index"].read_text(encoding="utf-8"))
    index["stations"]["KLAX"]["artifacts"]["panel_config"] = {
        "bytes": panel_config_path.stat().st_size,
        "sha256": A.sha256_file(panel_config_path),
    }
    _write_json(paths["index"], index)
    monkeypatch.setattr(A, "ACCEPTED_C0_INDEX_SHA256", A.sha256_file(paths["index"]))

    monkeypatch.setattr(A, "ACCEPTED_NCEI_LEDGER_SHA256", "frozen-ledger")
    prepared_station = paths["prepared"] / "KLAX"
    observation_output = prepared_station / "observation_records.csv.gz"
    _write_csv(observation_output, [{"station": "KLAX", "value": "70"}])
    rebuilt_manifest = {
        "verdict": "PASS",
        "station": "KLAX",
        "terminal_ledger_sha256": "frozen-ledger",
        "selection_policy": A.NCEI_ONLY_SELECTION_POLICY,
        "source_gaps": [],
        "counts": {"page2_authoritative_months": 96},
        "output": {
            "bytes": observation_output.stat().st_size,
            "sha256": A.sha256_file(observation_output),
        },
    }
    _write_json(prepared_station / "OBSERVATION_SOURCE_MANIFEST.json", rebuilt_manifest)


def test_proven_klax_observation_source_divergence_and_downstream_lav_pass(tmp_path, monkeypatch):
    paths = _fixture(tmp_path, monkeypatch)
    monkeypatch.setattr(A, "C1_STATIONS", ("KLAX",))
    # _fixture builds KATL rows; rewrite all frozen artifacts as KLAX while preserving identities.
    c0, rebuilt = _base_rows()
    c0["station"] = rebuilt["station"] = "KLAX"
    accepted_view = paths["accepted"] / "KLAX" / "training_view.csv.gz"
    _write_csv(accepted_view, [c0])
    accepted_panel = paths["accepted_panels"] / "KLAX" / "panel.csv.gz"
    _write_csv(accepted_panel, [{**c0, "is_missing_asos": "0", "threshold_f": "65"}])
    lav_row = {
        **{field: c0[field] for field in A.KEY_FIELDS},
        "availability_lag_minutes": "30",
        "lav_remaining_max_minus_operator_base_f": "1",
        "lav_first_remaining_minus_current_temp_f": "1",
        "forecast_age_minutes": "1",
        "is_missing_lav": "1",
    }
    _write_csv(paths["lav"], [lav_row])
    monkeypatch.setattr(A, "ACCEPTED_C1_LAV_FEATURE_SHA256", A.sha256_file(paths["lav"]))
    rebuilt["current_temp_f"] = "2"
    rebuilt["lav_first_remaining_minus_current_temp_f"] = "2"
    _write_csv(paths["rebuilt"] / "station=KATL" / "month=2025-09" / "training_view.csv.gz", [rebuilt])

    # Rebuild the corrected INDEX for the KLAX-only fixture before installing the source proof.
    panel_config = paths["reports"] / "KLAX" / "PANEL_CONFIG.json"
    _write_json(panel_config, {"station": "KLAX", "inputs": {"forecast": {}, "observations": {}}})
    index = {
        "verdict": "PASS",
        "stations": {"KLAX": {"artifacts": {
            "view": {"bytes": accepted_view.stat().st_size, "sha256": A.sha256_file(accepted_view)},
            "panel": {"bytes": accepted_panel.stat().st_size, "sha256": A.sha256_file(accepted_panel)},
            "panel_config": {"bytes": panel_config.stat().st_size, "sha256": A.sha256_file(panel_config)},
        }}},
    }
    _write_json(paths["index"], index)
    monkeypatch.setattr(A, "ACCEPTED_C0_INDEX_SHA256", A.sha256_file(paths["index"]))
    _install_proven_klax_observation_divergence(paths, monkeypatch)

    result = _audit(paths)
    assert result["verdict"] == "PASS"
    assert result["unproven_field_difference_count"] == 0
    assert result["proven_observation_source_divergence_station_count"] == 1
    assert result["proven_observation_source_divergences"]["KLAX"]["rebuilt_page2_authoritative_months"] == 96


def test_lav_difference_without_same_key_direct_cause_fails(tmp_path, monkeypatch):
    paths = _fixture(tmp_path, monkeypatch)
    _, rebuilt = _base_rows()
    rebuilt["lav_first_remaining_minus_current_temp_f"] = "2"
    _write_csv(paths["rebuilt"] / "station=KATL" / "month=2025-09" / "training_view.csv.gz", [rebuilt])

    result = _audit(paths)
    assert result["verdict"] == "FAIL"
    assert result["unproven_field_difference_count"] == 1
