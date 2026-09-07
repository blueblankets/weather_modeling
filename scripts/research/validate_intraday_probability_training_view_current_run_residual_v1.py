"""Independently validate current-run residual augmentation training views."""

from __future__ import annotations

import csv
import gzip
import json
from pathlib import Path
from typing import Any

from scripts.research import build_intraday_probability_training_view_current_run_residual_v1 as builder


class ResidualTrainingViewValidationError(RuntimeError):
    """Raised when a residual view differs from its bound panel reconstruction."""


def load_view(path: Path, fields: list[str]) -> list[dict[str, str]]:
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if list(reader.fieldnames or []) != fields:
            raise ResidualTrainingViewValidationError("training-view columns or order mismatch")
        rows = list(reader)
    keys = [(row["station"], row["event_local_date"], row["decision_time_utc"]) for row in rows]
    if keys != sorted(keys) or len(keys) != len(set(keys)):
        raise ResidualTrainingViewValidationError("training-view keys are duplicate or unsorted")
    return rows


def validate_station(
    config: dict[str, Any],
    station: str,
    view_path: Path,
    manifest_path: Path,
    forecast_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("verdict") != "PASS" or manifest.get("station") != station:
        raise ResidualTrainingViewValidationError("producer manifest identity mismatch")
    if builder.digest(view_path) != manifest.get("output", {}).get("sha256"):
        raise ResidualTrainingViewValidationError("training-view identity mismatch")
    station_config = dict(config["stations"][station])
    station_config["station"] = station
    station_config["v5_training_view_raw_feature_columns"] = config[
        "v5_training_view_raw_feature_columns"
    ]
    panel, producer, _, derived_config = builder.verify_panel(station_config, station)
    station_config["expected_thresholds_f"] = producer["thresholds_f"]
    context = forecast_context or builder.load_forecast_context(derived_config)
    expected, exclusions = builder.reconstruct_rows(panel, station_config, context)
    actual = load_view(view_path, builder.output_fields(config))
    if actual != expected:
        mismatch = next((i for i, pair in enumerate(zip(actual, expected, strict=False)) if pair[0] != pair[1]), min(len(actual), len(expected)))
        raise ResidualTrainingViewValidationError(f"independent reconstruction mismatch at row {mismatch}")
    return {
        "schema_version": 1,
        "validation_id": f"{config['experiment_id']}_{station}_training_view_validation_v1",
        "verdict": "PASS",
        "station": station,
        "panel_sha256": builder.digest(panel),
        "training_view_sha256": builder.digest(view_path),
        "retained_decisions": len(actual),
        "excluded_decisions": sum(exclusions.values()),
        "checks": [
            "bound panel producer and validator identities",
            "one row per station/date/decision",
            "residuals and pre-imputation missingness flags reconstructed from panel",
            "selected forecast cycle/grid identities independently reselected from bound source",
            "selected forecast current value and valid timestamp reconstructed from bound source",
            "current observation identity preserved",
            "label timestamp and metadata preserved",
        ],
    }
