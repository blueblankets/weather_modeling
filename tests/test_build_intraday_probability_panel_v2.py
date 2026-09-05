from __future__ import annotations

import csv
import gzip
import hashlib
import importlib.util
import io
import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest


ROOT = Path(__file__).resolve().parent.parent
PROGRAM = ROOT / "scripts/research/build_intraday_probability_panel_v2.py"
SPEC = importlib.util.spec_from_file_location("panel_v2", PROGRAM)
assert SPEC and SPEC.loader
PANEL = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(PANEL)
VALIDATOR_PROGRAM = (
    ROOT / "scripts/research/validate_intraday_probability_panel_v2.py"
)
VALIDATOR_SPEC = importlib.util.spec_from_file_location(
    "panel_v2_validator", VALIDATOR_PROGRAM
)
assert VALIDATOR_SPEC and VALIDATOR_SPEC.loader
VALIDATOR = importlib.util.module_from_spec(VALIDATOR_SPEC)
VALIDATOR_SPEC.loader.exec_module(VALIDATOR)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_gzip_csv(path: Path, fields: list[str], rows: list[dict[str, str]]) -> None:
    with path.open("wb") as raw:
        with gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as gz:
            with io.TextIOWrapper(gz, encoding="utf-8", newline="") as text:
                writer = csv.DictWriter(text, fieldnames=fields, lineterminator="\n")
                writer.writeheader()
                writer.writerows(rows)


def write_producer_manifest(path: Path, station: str, output: Path) -> None:
    value = {
        "verdict": "PASS",
        "station": station,
        "output": {
            "relative_path": str(output.resolve()),
            "bytes": output.stat().st_size,
            "sha256": sha256(output),
        },
    }
    path.write_text(json.dumps(value, sort_keys=True) + "\n", encoding="utf-8")


def forecast_row(
    model: str,
    variable: str,
    member: str,
    cycle: str,
    hour: int,
    valid: str,
    value: float,
    available: str,
    grid: dict[str, str],
) -> dict[str, str]:
    return {
        "model": model,
        "station": "KLAX",
        "cycle_utc": cycle,
        "forecast_hour": str(hour),
        "valid_time_utc": valid,
        "variable": variable,
        "member": member,
        "value": str(value),
        "unit": "degF",
        "source_grid_identity_sha256": grid["sha256"],
        "grid_identity_basis": grid["basis"],
        "assumed_available_at_utc": available,
    }


def fixture_config(tmp_path: Path) -> dict[str, Any]:
    grids = {
        model: {"sha256": f"{number:064x}", "basis": f"{model}_basis"}
        for number, model in enumerate(("gefs", "gfs", "hrrr", "hrrr_supp"), 1)
    }
    forecast = tmp_path / "forecast.csv.gz"
    observations = tmp_path / "observations.csv.gz"
    labels = tmp_path / "labels.csv.gz"
    forecast_fields = [
        "model",
        "station",
        "cycle_utc",
        "forecast_hour",
        "valid_time_utc",
        "variable",
        "member",
        "value",
        "unit",
        "source_grid_identity_sha256",
        "grid_identity_basis",
        "assumed_available_at_utc",
    ]
    rows: list[dict[str, str]] = []
    for model in ("hrrr", "gfs"):
        rows.extend(
            [
                forecast_row(
                    model,
                    "temperature_2m",
                    "",
                    "2026-01-01T12:00:00Z",
                    1,
                    "2026-01-01T13:00:00Z",
                    61,
                    "2026-01-01T12:30:00Z",
                    grids[model],
                ),
                forecast_row(
                    model,
                    "temperature_2m",
                    "",
                    "2026-01-01T12:00:00Z",
                    6,
                    "2026-01-01T18:00:00Z",
                    75,
                    "2026-01-01T12:30:00Z",
                    grids[model],
                ),
                forecast_row(
                    model,
                    "temperature_2m",
                    "",
                    "2026-01-01T13:00:00Z",
                    0,
                    "2026-01-01T13:00:00Z",
                    99,
                    "2026-01-01T13:30:00Z",
                    grids[model],
                ),
            ]
        )
    for member, maximum in (("c00", 74), ("p01", 78)):
        rows.extend(
            [
                forecast_row(
                    "gefs",
                    "temperature_2m",
                    member,
                    "2026-01-01T12:00:00Z",
                    1,
                    "2026-01-01T13:00:00Z",
                    62,
                    "2026-01-01T12:30:00Z",
                    grids["gefs"],
                ),
                forecast_row(
                    "gefs",
                    "temperature_2m",
                    member,
                    "2026-01-01T12:00:00Z",
                    6,
                    "2026-01-01T18:00:00Z",
                    maximum,
                    "2026-01-01T12:30:00Z",
                    grids["gefs"],
                ),
            ]
        )
    for variable, value in (
        ("dewpoint_2m", 50),
        ("u_wind_10m", 2),
        ("v_wind_10m", 3),
        ("total_cloud_cover", 20),
    ):
        rows.append(
            forecast_row(
                "hrrr_supp",
                variable,
                "",
                "2026-01-01T12:00:00Z",
                1,
                "2026-01-01T13:00:00Z",
                value,
                "2026-01-01T12:30:00Z",
                grids["hrrr_supp"],
            )
        )
    write_gzip_csv(forecast, forecast_fields, rows)

    observation_fields = [
        "station",
        "observation_time_utc",
        "assumed_available_at_utc",
        "variable",
        "value",
        "unit",
        "source_product",
        "source_artifact_sha256",
        "causal_availability_certified",
    ]
    write_gzip_csv(
        observations,
        observation_fields,
        [
            {
                "station": "KLAX",
                "observation_time_utc": "2026-01-01T12:40:00Z",
                "assumed_available_at_utc": "2026-01-01T12:55:00Z",
                "variable": "temperature_2m",
                "value": "60",
                "unit": "degF",
                "source_product": "page2",
                "source_artifact_sha256": "a" * 64,
                "causal_availability_certified": "false",
            },
            {
                "station": "KLAX",
                "observation_time_utc": "2026-01-01T12:59:00Z",
                "assumed_available_at_utc": "2026-01-01T13:14:00Z",
                "variable": "temperature_2m",
                "value": "99",
                "unit": "degF",
                "source_product": "page2",
                "source_artifact_sha256": "b" * 64,
                "causal_availability_certified": "false",
            },
        ],
    )
    label_fields = [
        "station",
        "event_local_date",
        "settlement_max_temp_f",
        "label_available_at_utc",
        "authoritative_for_kalshi",
        "proxy_reason",
        "settlement_source",
    ]
    write_gzip_csv(
        labels,
        label_fields,
        [
            {
                "station": "KLAX",
                "event_local_date": "2026-01-01",
                "settlement_max_temp_f": "80",
                "label_available_at_utc": "2026-01-03T08:00:00Z",
                "authoritative_for_kalshi": "false",
                "proxy_reason": "test_proxy",
                "settlement_source": "test_source",
            }
        ],
    )

    inputs: dict[str, dict[str, Any]] = {}
    for name, data in (
        ("forecast", forecast),
        ("observations", observations),
        ("labels", labels),
    ):
        producer = tmp_path / f"{name}_manifest.json"
        write_producer_manifest(producer, "KLAX", data)
        inputs[name] = {
            "path": str(data.resolve()),
            "bytes": data.stat().st_size,
            "sha256": sha256(data),
            "manifest_path": str(producer.resolve()),
            "manifest_sha256": sha256(producer),
        }

    return {
        "schema_version": 1,
        "panel_id": "test_panel",
        "station": "KLAX",
        "timezone": "America/Los_Angeles",
        "station_latitude": 33.9425,
        "station_longitude": -118.4081,
        "event_date_start": "2026-01-01",
        "event_date_end": "2026-01-01",
        "expected_date_count": 1,
        "decision_times_local": ["05:00"],
        "materialized_thresholds_f": [70.0],
        "max_staleness_hours": {
            "asos": 3,
            "hrrr": 6,
            "hrrr_supp": 6,
            "gfs": 12,
            "gefs": 12,
        },
        "grid_identity": grids,
        "inputs": inputs,
        "claim_scope": "test_only",
    }


def read_one_row(path: Path) -> dict[str, str]:
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        return next(csv.DictReader(handle))


def test_direct_entrypoint_loads_repository_helpers() -> None:
    result = subprocess.run(
        [sys.executable, str(PROGRAM), "--help"],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    assert "Build the hash-bound" in result.stdout


def test_build_is_deterministic_and_excludes_future_information(tmp_path: Path) -> None:
    config = fixture_config(tmp_path)
    output_a = tmp_path / "panel_a.csv.gz"
    output_b = tmp_path / "panel_b.csv.gz"
    manifest_a = tmp_path / "panel_a.json"
    manifest_b = tmp_path / "panel_b.json"

    result_a = PANEL.build_panel(config, output_a, manifest_a)
    result_b = PANEL.build_panel(config, output_b, manifest_b)
    validation = VALIDATOR.validate_panel(config, output_a, manifest_a)

    assert output_a.read_bytes() == output_b.read_bytes()
    assert result_a["output"]["sha256"] == result_b["output"]["sha256"]
    assert result_a["row_count"] == 1
    assert validation["verdict"] == "PASS"
    assert validation["row_count"] == 1
    row = read_one_row(output_a)
    assert row["current_temp_f"] == "60.0"
    assert row["observation_qc_excluded_count"] == "0"
    assert row["current_observation_time_utc"] == "2026-01-01T12:40:00Z"
    assert row["hrrr_selected_cycle_utc"] == "2026-01-01T12:00:00Z"
    assert row["gfs_selected_cycle_utc"] == "2026-01-01T12:00:00Z"
    assert row["label_available_by_decision"] == "0"
    assert row["y_ge_threshold"] == "1"


def test_causal_quality_rule_rejects_isolated_spike_and_accepts_confirmation() -> None:
    base = datetime(2026, 1, 1, 12, tzinfo=timezone.utc)
    policy = {
        "policy_id": "causal_isolated_spike_confirmation_v1",
        "lookback_minutes": 10,
        "minimum_prior_observations": 3,
        "deviation_from_prior_median_f": 5.0,
        "confirmation_window_minutes": 5,
        "confirmation_tolerance_f": 2.0,
    }

    def row(minute: int, value: float) -> dict[str, object]:
        return {"_observed": base + timedelta(minutes=minute), "_value": value}

    isolated = [row(0, 60), row(1, 60), row(2, 60), row(3, 80), row(4, 60)]
    accepted, rejected = PANEL.apply_observation_quality_policy(isolated, policy)
    assert [item["_value"] for item in accepted] == [60, 60, 60, 60]
    assert [item["_value"] for item in rejected] == [80]

    confirmed = [row(0, 60), row(1, 60), row(2, 60), row(3, 80), row(4, 80)]
    accepted, rejected = PANEL.apply_observation_quality_policy(confirmed, policy)
    assert max(item["_value"] for item in accepted) == 80
    assert accepted[-1]["_observed"] == base + timedelta(minutes=3)
    assert [item["_observed"] for item in rejected] == [base + timedelta(minutes=4)]


def test_changed_input_bytes_fail_closed(tmp_path: Path) -> None:
    config = fixture_config(tmp_path)
    forecast = Path(config["inputs"]["forecast"]["path"])
    forecast.write_bytes(forecast.read_bytes() + b"substitution")

    with pytest.raises(PANEL.PanelBuildError, match="forecast input size mismatch"):
        PANEL.build_panel(config, tmp_path / "panel.csv.gz", tmp_path / "panel.json")


def test_label_available_at_decision_fails_closed(tmp_path: Path) -> None:
    config = fixture_config(tmp_path)
    labels = Path(config["inputs"]["labels"]["path"])
    fields = [
        "station",
        "event_local_date",
        "settlement_max_temp_f",
        "label_available_at_utc",
        "authoritative_for_kalshi",
        "proxy_reason",
        "settlement_source",
    ]
    write_gzip_csv(
        labels,
        fields,
        [
            {
                "station": "KLAX",
                "event_local_date": "2026-01-01",
                "settlement_max_temp_f": "80",
                "label_available_at_utc": "2026-01-01T12:59:00Z",
                "authoritative_for_kalshi": "false",
                "proxy_reason": "test_proxy",
                "settlement_source": "test_source",
            }
        ],
    )
    producer = Path(config["inputs"]["labels"]["manifest_path"])
    write_producer_manifest(producer, "KLAX", labels)
    config["inputs"]["labels"].update(
        {
            "bytes": labels.stat().st_size,
            "sha256": sha256(labels),
            "manifest_sha256": sha256(producer),
        }
    )

    with pytest.raises(PANEL.PanelBuildError, match="outcome was unexpectedly available"):
        PANEL.build_panel(config, tmp_path / "panel.csv.gz", tmp_path / "panel.json")
