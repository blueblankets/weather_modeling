from __future__ import annotations

import csv
import gzip
import hashlib
import importlib.util
import io
import json
from pathlib import Path
from typing import Any

import pytest


ROOT = Path(__file__).resolve().parent.parent
PROGRAM = ROOT / "scripts/research/build_intraday_probability_training_view_v2.py"
SPEC = importlib.util.spec_from_file_location("training_view_v2", PROGRAM)
assert SPEC and SPEC.loader
VIEW = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(VIEW)

VALIDATOR_PROGRAM = (
    ROOT / "scripts/research/validate_intraday_probability_training_view_v2.py"
)
VALIDATOR_SPEC = importlib.util.spec_from_file_location(
    "training_view_v2_validator", VALIDATOR_PROGRAM
)
assert VALIDATOR_SPEC and VALIDATOR_SPEC.loader
VALIDATOR = importlib.util.module_from_spec(VALIDATOR_SPEC)
VALIDATOR_SPEC.loader.exec_module(VALIDATOR)


FIELDS = [
    "station",
    "event_local_date",
    "decision_time_utc",
    "threshold_f",
    "current_temp_f",
    "is_missing_gfs",
    "is_missing_asos",
    "y_ge_threshold",
    "label_max_temp_f",
    "label_available_at_utc",
    "label_available_by_decision",
    "label_authoritative_for_kalshi",
    "label_proxy_reason",
    "label_settlement_source",
]


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def panel_rows() -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for decision, missing_asos in (
        ("2026-01-01T13:00:00Z", "0"),
        ("2026-01-01T13:15:00Z", "1"),
    ):
        for threshold in (65.0, 70.0, 75.0):
            rows.append(
                {
                    "station": "KLAX",
                    "event_local_date": "2026-01-01",
                    "decision_time_utc": decision,
                    "threshold_f": str(threshold),
                    "current_temp_f": "68.0" if missing_asos == "0" else "",
                    "is_missing_gfs": "0",
                    "is_missing_asos": missing_asos,
                    "y_ge_threshold": str(int(72.0 >= threshold)),
                    "label_max_temp_f": "72.0",
                    "label_available_at_utc": "2026-01-03T08:00:00Z",
                    "label_available_by_decision": "0",
                    "label_authoritative_for_kalshi": "false",
                    "label_proxy_reason": "research_proxy",
                    "label_settlement_source": "fixture",
                }
            )
    return rows


def write_panel(path: Path, rows: list[dict[str, str]]) -> None:
    with path.open("wb") as raw:
        with gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as compressed:
            with io.TextIOWrapper(compressed, encoding="utf-8", newline="") as text:
                writer = csv.DictWriter(text, fieldnames=FIELDS, lineterminator="\n")
                writer.writeheader()
                writer.writerows(rows)


def fixture_config(tmp_path: Path) -> tuple[dict[str, Any], Path]:
    panel = tmp_path / "panel.csv.gz"
    write_panel(panel, panel_rows())
    manifest = tmp_path / "panel_manifest.json"
    manifest.write_text(
        json.dumps(
            {"verdict": "PASS", "output": {"sha256": sha256(panel)}},
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    validation = tmp_path / "panel_validation.json"
    validation.write_text(
        json.dumps(
            {"verdict": "PASS", "panel_sha256": sha256(panel)},
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    config: dict[str, Any] = {
        "training_view_id": "fixture_training_view",
        "station": "KLAX",
        "panel_input": {
            "path": str(panel),
            "bytes": panel.stat().st_size,
            "sha256": sha256(panel),
            "manifest_path": str(manifest),
            "manifest_sha256": sha256(manifest),
            "validation_path": str(validation),
            "validation_sha256": sha256(validation),
        },
        "decision_group": {
            "key_columns": ["station", "event_local_date", "decision_time_utc"],
            "expected_thresholds_f": [65.0, 70.0, 75.0],
            "require_exact_threshold_surface": True,
        },
        "complete_group_policy": {
            "require_is_missing_asos_zero": True,
            "forecast_missingness_allowed_with_indicators": True,
            "drop_individual_threshold_rows": False,
            "interpolation_allowed": False,
        },
        "feature_allowlist": ["current_temp_f", "is_missing_gfs"],
        "target_contract": {
            "threshold_label_prefix": "y_ge_",
            "require_label_unavailable_at_decision": True,
        },
        "claim_scope": "fixture_only",
    }
    return config, panel


def read_rows(path: Path) -> list[dict[str, str]]:
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def test_training_view_is_deterministic_and_drops_whole_incomplete_group(
    tmp_path: Path,
) -> None:
    config, _ = fixture_config(tmp_path)
    output_a = tmp_path / "training_a.csv.gz"
    output_b = tmp_path / "training_b.csv.gz"

    manifest_a = VIEW.build(config, output_a)
    manifest_b = VIEW.build(config, output_b)

    assert output_a.read_bytes() == output_b.read_bytes()
    assert manifest_a["output"]["sha256"] == manifest_b["output"]["sha256"]
    assert manifest_a["decision_groups"] == {
        "input": 2,
        "retained": 1,
        "excluded": 1,
        "exclusion_reasons": {"missing_asos": 1},
        "date_count": 1,
        "event_date_start": "2026-01-01",
        "event_date_end": "2026-01-01",
    }
    rows = read_rows(output_a)
    assert len(rows) == 1
    assert rows[0]["decision_time_utc"] == "2026-01-01T13:00:00Z"
    assert [rows[0]["y_ge_65"], rows[0]["y_ge_70"], rows[0]["y_ge_75"]] == [
        "1",
        "1",
        "0",
    ]


def test_changed_panel_bytes_fail_closed(tmp_path: Path) -> None:
    config, panel = fixture_config(tmp_path)
    panel.write_bytes(panel.read_bytes() + b"substitution")

    with pytest.raises(VIEW.TrainingViewError, match="panel size mismatch"):
        VIEW.build(config, tmp_path / "training.csv.gz")


def test_threshold_dependent_feature_fails_closed(tmp_path: Path) -> None:
    config, panel = fixture_config(tmp_path)
    rows = panel_rows()
    rows[1]["current_temp_f"] = "99.0"
    write_panel(panel, rows)
    manifest_path = Path(config["panel_input"]["manifest_path"])
    validation_path = Path(config["panel_input"]["validation_path"])
    manifest_path.write_text(
        json.dumps(
            {"verdict": "PASS", "output": {"sha256": sha256(panel)}},
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    validation_path.write_text(
        json.dumps(
            {"verdict": "PASS", "panel_sha256": sha256(panel)},
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    config["panel_input"].update(
        {
            "bytes": panel.stat().st_size,
            "sha256": sha256(panel),
            "manifest_sha256": sha256(manifest_path),
            "validation_sha256": sha256(validation_path),
        }
    )

    with pytest.raises(VIEW.TrainingViewError, match="threshold-dependent value"):
        VIEW.build(config, tmp_path / "training.csv.gz")


def test_independent_validator_rejects_semantic_mutation_with_refreshed_hash(
    tmp_path: Path,
) -> None:
    config, _ = fixture_config(tmp_path)
    output = tmp_path / "training.csv.gz"
    manifest_path = tmp_path / "training_manifest.json"
    manifest = VIEW.build(config, output)
    manifest_path.write_bytes(VIEW.canonical_json_bytes(manifest))

    result = VALIDATOR.validate(config, output, manifest_path)
    assert result["verdict"] == "PASS"
    assert result["retained_decision_groups"] == 1

    rows = read_rows(output)
    rows[0]["current_temp_f"] = "99.0"
    VIEW.write_output(output, VIEW.output_fields(config), rows)
    manifest["output"]["bytes"] = output.stat().st_size
    manifest["output"]["sha256"] = sha256(output)
    manifest_path.write_bytes(VIEW.canonical_json_bytes(manifest))

    with pytest.raises(
        VALIDATOR.TrainingViewValidationError,
        match="independent reconstruction",
    ):
        VALIDATOR.validate(config, output, manifest_path)
