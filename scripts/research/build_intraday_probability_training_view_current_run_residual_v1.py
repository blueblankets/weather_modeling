"""Build the frozen current-run residual augmentation training-view package.

This builder intentionally creates a new namespace and never writes V5 outputs.
It collapses the already-QC'd Panel V2 threshold surface to one row per decision,
retaining the exact V5 feature surface plus the predeclared residual family and
the provenance columns needed for independent fail-closed reconstruction.
"""

from __future__ import annotations

import csv
import gzip
import hashlib
import io
import json
import math
import os
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

from scripts.research import build_intraday_probability_panel_v2 as panel_v2


ROOT = Path(__file__).resolve().parents[2]

KEY_COLUMNS = ["station", "event_local_date", "decision_time_utc"]
RESIDUAL_FEATURES = [
    "hrrr_obs_error_f",
    "gfs_obs_error_f",
    "is_missing_hrrr_obs_error",
    "is_missing_gfs_obs_error",
]
PROVENANCE_COLUMNS = [
    "current_observation_time_utc",
    "current_observation_assumed_available_at_utc",
    "current_observation_source_product",
    "current_observation_source_artifact_sha256",
    "observation_causal_availability_certified",
    "hrrr_selected_cycle_utc",
    "hrrr_selected_grid_identity_sha256",
    "gfs_selected_cycle_utc",
    "gfs_selected_grid_identity_sha256",
]
DERIVED_SELECTED_VALUE_COLUMNS = [
    "hrrr_selected_current_f",
    "hrrr_selected_current_valid_time_utc",
    "gfs_selected_current_f",
    "gfs_selected_current_valid_time_utc",
]
LABEL_COLUMNS = [
    "label_available_at_utc",
    "label_authoritative_for_kalshi",
    "label_proxy_reason",
    "label_settlement_source",
]


class ResidualTrainingViewError(RuntimeError):
    """Raised when a frozen identity or row-level invariant fails."""


def digest(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def canonical(value: Any) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")


def resolve(value: str) -> Path:
    path = Path(value)
    return path.resolve() if path.is_absolute() else (ROOT / path).resolve()


def verify_experiment_config(config: dict[str, Any]) -> dict[str, Any]:
    if config.get("experiment_id") != "intraday_probability_current_run_residual_augmentation_v1":
        raise ResidualTrainingViewError("unexpected experiment identity")
    for name in ("predeclaration", "panel_index"):
        path = resolve(config[name]["path"])
        if digest(path) != config[name]["sha256"]:
            raise ResidualTrainingViewError(f"{name} identity mismatch")
    index = json.loads(resolve(config["panel_index"]["path"]).read_text(encoding="utf-8"))
    if index.get("verdict") != "PASS":
        raise ResidualTrainingViewError("panel index is not PASS")
    if set(index.get("stations", {})) != set(config["stations"]):
        raise ResidualTrainingViewError("panel index station coverage mismatch")
    if config.get("residual_feature_family") != RESIDUAL_FEATURES:
        raise ResidualTrainingViewError("residual feature family changed")
    if config.get("evaluation_time_local") != "05:00:00":
        raise ResidualTrainingViewError("evaluation time changed")
    for station, contract in config["stations"].items():
        indexed = index["stations"][station]
        for key in (
            "panel_path", "panel_bytes", "panel_sha256", "manifest_path",
            "manifest_sha256", "validation_path", "validation_sha256",
        ):
            if contract.get(key) != indexed.get(key):
                raise ResidualTrainingViewError(f"{station} panel index binding mismatch: {key}")
    return index


def output_fields(config: dict[str, Any]) -> list[str]:
    return [
        *KEY_COLUMNS,
        *config["v5_training_view_raw_feature_columns"],
        *RESIDUAL_FEATURES,
        *DERIVED_SELECTED_VALUE_COLUMNS,
        *PROVENANCE_COLUMNS,
        "label_max_temp_f",
        *LABEL_COLUMNS,
    ]


def verify_panel(
    contract: dict[str, Any], station: str | None = None
) -> tuple[Path, dict[str, Any], dict[str, Any], dict[str, Any]]:
    panel = resolve(contract["panel_path"])
    manifest = resolve(contract["manifest_path"])
    validation = resolve(contract["validation_path"])
    derived_config_path = resolve(contract["derived_panel_config_path"])
    if panel.stat().st_size != int(contract["panel_bytes"]) or digest(panel) != contract["panel_sha256"]:
        raise ResidualTrainingViewError("panel identity mismatch")
    if digest(manifest) != contract["manifest_sha256"]:
        raise ResidualTrainingViewError("panel manifest identity mismatch")
    if digest(validation) != contract["validation_sha256"]:
        raise ResidualTrainingViewError("panel validation identity mismatch")
    if digest(derived_config_path) != contract["derived_panel_config_sha256"]:
        raise ResidualTrainingViewError("derived panel config identity mismatch")
    producer = json.loads(manifest.read_text(encoding="utf-8"))
    independent = json.loads(validation.read_text(encoding="utf-8"))
    derived_config = json.loads(derived_config_path.read_text(encoding="utf-8"))
    if producer.get("verdict") != "PASS" or independent.get("verdict") != "PASS":
        raise ResidualTrainingViewError("panel evidence is not PASS")
    if station is not None and derived_config.get("station") != station:
        raise ResidualTrainingViewError("derived panel station identity mismatch")
    if producer.get("output", {}).get("sha256") != contract["panel_sha256"]:
        raise ResidualTrainingViewError("panel producer output identity mismatch")
    if independent.get("panel_sha256") != contract["panel_sha256"]:
        raise ResidualTrainingViewError("panel validator output identity mismatch")
    thresholds = producer.get("thresholds_f")
    if (
        not isinstance(thresholds, list)
        or not thresholds
        or len({float(value) for value in thresholds}) != len(thresholds)
    ):
        raise ResidualTrainingViewError("panel producer threshold surface is invalid")
    if resolve(derived_config["output"]["panel_path"]) != panel:
        raise ResidualTrainingViewError("derived panel output path mismatch")
    return panel, producer, independent, derived_config


def verify_bound_input(contract: dict[str, Any], name: str) -> Path:
    path = resolve(contract["path"])
    if path.stat().st_size != int(contract["bytes"]) or digest(path) != contract["sha256"]:
        raise ResidualTrainingViewError(f"{name} source identity mismatch")
    manifest = resolve(contract["manifest_path"])
    if digest(manifest) != contract["manifest_sha256"]:
        raise ResidualTrainingViewError(f"{name} source manifest identity mismatch")
    return path


def load_forecast_context(derived_config: dict[str, Any]) -> dict[str, Any]:
    forecast_path = verify_bound_input(derived_config["inputs"]["forecast"], "forecast")
    try:
        index, cycle_times, cycle_names, _ = panel_v2.load_forecast_index(
            forecast_path, derived_config
        )
    except Exception as exc:  # upstream parser has its own fail-closed checks
        raise ResidualTrainingViewError(f"forecast source reconstruction failed: {exc}") from exc
    return {
        "path": forecast_path,
        "sha256": digest(forecast_path),
        "index": index,
        "cycle_times": cycle_times,
        "cycle_names": cycle_names,
        "derived_config": derived_config,
    }


def _missing_flag(text: str) -> str:
    if not text.strip():
        return "1"
    try:
        value = float(text)
    except ValueError as exc:
        raise ResidualTrainingViewError("invalid residual value") from exc
    if not math.isfinite(value):
        raise ResidualTrainingViewError("nonfinite residual value")
    return "0"


def _source_selected_current(
    forecast_context: dict[str, Any], model: str, recorded_cycle: str, decision: datetime
) -> tuple[str, str, str]:
    cfg = forecast_context["derived_config"]
    index = forecast_context["index"]
    expected_cycle = panel_v2.select_latest_cycle(
        index,
        forecast_context["cycle_times"],
        forecast_context["cycle_names"],
        model,
        decision,
        float(cfg["max_staleness_hours"][model]),
    )
    expected_text = expected_cycle or ""
    if recorded_cycle != expected_text:
        raise ResidualTrainingViewError(
            f"{model} selected cycle differs from source reconstruction"
        )
    if not expected_cycle:
        return "", "", ""
    entry = index[model][expected_cycle]
    if entry["available_at_utc"] > decision:
        raise ResidualTrainingViewError(f"{model} selected cycle was unavailable at decision")
    series = entry["vars"].get("temperature_2m", {}).get("", [])
    eligible = [(valid, value) for valid, value in series if valid <= decision]
    if not eligible:
        return expected_cycle, "", ""
    valid, value = eligible[-1]
    if valid > decision:
        raise ResidualTrainingViewError(f"{model} current forecast valid time is after decision")
    return expected_cycle, f"{float(value):.12g}", panel_v2.utc_text(valid)


def _assert_numeric_equal(actual_text: str, expected: float | None, name: str) -> None:
    text = actual_text.strip()
    if expected is None:
        if text:
            raise ResidualTrainingViewError(f"{name} should be missing")
        return
    if not text:
        raise ResidualTrainingViewError(f"{name} unexpectedly missing")
    try:
        actual = float(text)
    except ValueError as exc:
        raise ResidualTrainingViewError(f"invalid {name}") from exc
    if not math.isfinite(actual) or not math.isclose(actual, expected, rel_tol=0.0, abs_tol=1e-9):
        raise ResidualTrainingViewError(f"{name} differs from source reconstruction")


def reconstruct_rows(
    panel: Path, config: dict[str, Any], forecast_context: dict[str, Any]
) -> tuple[list[dict[str, str]], Counter[str]]:
    expected_thresholds = [float(value) for value in config["expected_thresholds_f"]]
    threshold_set = set(expected_thresholds)
    invariant = [
        *config["v5_training_view_raw_feature_columns"],
        "hrrr_obs_error_f",
        "gfs_obs_error_f",
        *PROVENANCE_COLUMNS,
        "label_max_temp_f",
        "label_available_at_utc",
        "label_available_by_decision",
        "label_authoritative_for_kalshi",
        "label_proxy_reason",
        "label_settlement_source",
        "is_missing_asos",
    ]
    required = {*KEY_COLUMNS, "threshold_f", *invariant}
    groups: dict[tuple[str, str, str], list[dict[str, str]]] = defaultdict(list)
    with gzip.open(panel, "rt", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        missing = sorted(required - set(reader.fieldnames or []))
        if missing:
            raise ResidualTrainingViewError(f"panel columns missing: {missing}")
        for line_number, row in enumerate(reader, start=2):
            if row["station"] != config["station"]:
                raise ResidualTrainingViewError(f"station substitution at line {line_number}")
            groups[tuple(row[column] for column in KEY_COLUMNS)].append(row)
    if not groups:
        raise ResidualTrainingViewError("panel has no decisions")

    output: list[dict[str, str]] = []
    exclusions: Counter[str] = Counter()
    for key in sorted(groups):
        rows = groups[key]
        thresholds = [float(row["threshold_f"]) for row in rows]
        if len(rows) != len(expected_thresholds) or len(set(thresholds)) != len(thresholds) or set(thresholds) != threshold_set:
            raise ResidualTrainingViewError(f"invalid threshold surface for {key}")
        first = rows[0]
        for column in invariant:
            if any(row[column] != first[column] for row in rows[1:]):
                raise ResidualTrainingViewError(f"threshold-dependent {column} for {key}")
        if first["label_available_by_decision"] != "0":
            raise ResidualTrainingViewError(f"label available at decision {key}")
        if first["is_missing_asos"] != "0":
            exclusions["missing_asos"] += 1
            continue

        decision = panel_v2.parse_utc(first["decision_time_utc"])
        observation_time = panel_v2.parse_utc(first["current_observation_time_utc"])
        observation_available = panel_v2.parse_utc(
            first["current_observation_assumed_available_at_utc"]
        )
        if observation_time > decision or observation_available > decision:
            raise ResidualTrainingViewError(f"observation is not causal for {key}")
        if panel_v2.parse_utc(first["label_available_at_utc"]) <= decision:
            raise ResidualTrainingViewError(f"label timestamp leaks into decision {key}")

        try:
            current = float(first["current_temp_f"])
        except ValueError as exc:
            raise ResidualTrainingViewError(f"invalid current temperature for {key}") from exc
        if not math.isfinite(current):
            raise ResidualTrainingViewError(f"nonfinite current temperature for {key}")

        selected_values: dict[str, tuple[str, str]] = {}
        for model in ("hrrr", "gfs"):
            _, source_current, source_valid = _source_selected_current(
                forecast_context,
                model,
                first[f"{model}_selected_cycle_utc"],
                decision,
            )
            recorded_grid = first[f"{model}_selected_grid_identity_sha256"]
            selected_cycle = first[f"{model}_selected_cycle_utc"]
            expected_grid = (
                forecast_context["index"][model][selected_cycle]["grid_identity"]
                if selected_cycle
                else ""
            )
            if recorded_grid != expected_grid:
                raise ResidualTrainingViewError(f"{model} selected grid identity mismatch")
            expected_residual = (
                current - float(source_current) if source_current else None
            )
            _assert_numeric_equal(
                first[f"{model}_obs_error_f"], expected_residual, f"{model} obs-minus-model residual"
            )
            selected_values[model] = (source_current, source_valid)

        collapsed = {
            column: first[column]
            for column in KEY_COLUMNS + list(config["v5_training_view_raw_feature_columns"])
        }
        for model in ("hrrr", "gfs"):
            source_current, source_valid = selected_values[model]
            residual_text = (
                f"{current - float(source_current):.12g}" if source_current else ""
            )
            collapsed[f"{model}_obs_error_f"] = residual_text
            collapsed[f"is_missing_{model}_obs_error"] = _missing_flag(residual_text)
            collapsed[f"{model}_selected_current_f"] = source_current
            collapsed[f"{model}_selected_current_valid_time_utc"] = source_valid
        for column in PROVENANCE_COLUMNS:
            collapsed[column] = first[column]
        collapsed["label_max_temp_f"] = first["label_max_temp_f"]
        for column in LABEL_COLUMNS:
            collapsed[column] = first[column]
        output.append(collapsed)
    return output, exclusions


def write_output(path: Path, fields: list[str], rows: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("wb") as raw:
        with gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as compressed:
            with io.TextIOWrapper(compressed, encoding="utf-8", newline="") as text:
                writer = csv.DictWriter(text, fieldnames=fields, lineterminator="\n")
                writer.writeheader()
                writer.writerows(rows)
    os.replace(temporary, path)


def build_station(config: dict[str, Any], station: str, output: Path) -> dict[str, Any]:
    verify_experiment_config(config)
    station_config = dict(config["stations"][station])
    station_config["station"] = station
    station_config["v5_training_view_raw_feature_columns"] = config[
        "v5_training_view_raw_feature_columns"
    ]
    panel, producer, _, derived_config = verify_panel(station_config, station)
    forecast_context = load_forecast_context(derived_config)
    # The panel's materialized threshold surface is an input-integrity contract,
    # not the model's separate 40--110 F bounded CRPS evaluation grid.
    station_config["expected_thresholds_f"] = producer["thresholds_f"]
    rows, exclusions = reconstruct_rows(panel, station_config, forecast_context)
    if not rows:
        raise ResidualTrainingViewError("no retained decisions")
    write_output(output, output_fields(config), rows)
    dates = sorted({row["event_local_date"] for row in rows})
    return {
        "schema_version": 1,
        "training_view_id": f"{config['experiment_id']}_{station}",
        "verdict": "PASS",
        "station": station,
        "panel_sha256": digest(panel),
        "derived_panel_config_sha256": digest(resolve(station_config["derived_panel_config_path"])),
        "forecast_source_sha256": forecast_context["sha256"],
        "builder_program_sha256": digest(Path(__file__)),
        "residual_definition": "observation_minus_model",
        "residual_source_reconstruction": "latest temperature_2m value from the independently reselected bound forecast cycle with valid_time_utc <= decision_time_utc",
        "residual_feature_family": RESIDUAL_FEATURES,
        "decision_groups": {
            "retained": len(rows),
            "excluded": sum(exclusions.values()),
            "exclusion_reasons": dict(sorted(exclusions.items())),
            "event_date_start": dates[0],
            "event_date_end": dates[-1],
        },
        "output": {
            "path": output.relative_to(ROOT).as_posix() if output.is_relative_to(ROOT) else str(output),
            "rows": len(rows),
            "bytes": output.stat().st_size,
            "sha256": digest(output),
            "deterministic_gzip_mtime": 0,
        },
    }
