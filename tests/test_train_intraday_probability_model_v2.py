from __future__ import annotations

import csv
import gzip
import hashlib
import importlib.util
import io
import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pytest


ROOT = Path(__file__).resolve().parent.parent
PROGRAM = ROOT / "scripts/research/train_intraday_probability_model_v2.py"
SPEC = importlib.util.spec_from_file_location("model_v2", PROGRAM)
assert SPEC and SPEC.loader
MODEL = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODEL)

VALIDATOR_PROGRAM = ROOT / "scripts/research/validate_intraday_probability_model_v2.py"
VALIDATOR_SPEC = importlib.util.spec_from_file_location(
    "model_v2_validator", VALIDATOR_PROGRAM
)
assert VALIDATOR_SPEC and VALIDATOR_SPEC.loader
VALIDATOR = importlib.util.module_from_spec(VALIDATOR_SPEC)
VALIDATOR_SPEC.loader.exec_module(VALIDATOR)


def dates(count: int = 302) -> list[str]:
    start = date(2025, 9, 1)
    return [(start + timedelta(days=index)).isoformat() for index in range(count)]


def fold_config() -> dict:
    return {
        "walk_forward": {
            "initial_train_dates": 120,
            "calibration_dates": 30,
            "label_embargo_dates": 2,
            "test_dates_per_fold": 30,
            "fold_count": 5,
        }
    }


def test_walk_forward_folds_are_expanding_disjoint_and_test_once() -> None:
    all_dates = dates()
    folds = MODEL.build_folds(all_dates, fold_config())

    assert len(folds) == 5
    assert [len(fold["train_dates"]) for fold in folds] == [120, 150, 180, 210, 240]
    assert all(len(fold["calibration_dates"]) == 30 for fold in folds)
    assert all(len(fold["embargo_dates"]) == 2 for fold in folds)
    assert all(len(fold["test_dates"]) == 30 for fold in folds)
    test_dates = [value for fold in folds for value in fold["test_dates"]]
    assert len(test_dates) == len(set(test_dates)) == 150
    for fold in folds:
        parts = [
            set(fold["train_dates"]),
            set(fold["calibration_dates"]),
            set(fold["embargo_dates"]),
            set(fold["test_dates"]),
        ]
        assert not any(
            parts[left] & parts[right]
            for left in range(4)
            for right in range(left + 1, 4)
        )


def test_label_availability_gate_uses_test_start_not_file_order() -> None:
    all_dates = dates()
    folds = MODEL.build_folds(all_dates, fold_config())
    rows = []
    for value in reversed(all_dates):
        event = date.fromisoformat(value)
        rows.append(
            {
                "event_local_date": value,
                "decision_time_utc": f"{value}T13:00:00Z",
                "label_available_at_utc": (
                    datetime.combine(event + timedelta(days=2), datetime.min.time())
                    .replace(tzinfo=timezone.utc)
                    .replace(hour=7)
                    .strftime("%Y-%m-%dT%H:%M:%SZ")
                ),
            }
        )
    MODEL.enforce_label_availability(rows, folds)

    last_calibration = folds[0]["calibration_dates"][-1]
    row = next(item for item in rows if item["event_local_date"] == last_calibration)
    row["label_available_at_utc"] = "2099-01-01T00:00:00Z"
    with pytest.raises(MODEL.ModelV2Error, match="unavailable label"):
        MODEL.enforce_label_availability(rows, folds)


def test_preprocessor_is_fit_only_on_training_rows_and_marks_missing() -> None:
    train = [{"x": 1.0}, {"x": 3.0}, {"x": None}]
    preprocessor = MODEL.Preprocessor.fit(train, ["x"])
    original = preprocessor.state()

    test = [{"x": 1_000_000.0}, {"x": None}]
    matrix = preprocessor.transform(test)

    assert preprocessor.state() == original
    assert original["median"]["x"] == 2.0
    assert original["mean"]["x"] == 2.0
    assert original["std"]["x"] == 1.0
    assert matrix.shape == (2, 2)
    assert matrix[0, 0] == 999_998.0
    assert matrix[0, 1] == 0.0
    assert matrix[1, 0] == 0.0
    assert matrix[1, 1] == 1.0


def test_weather_only_leakage_gate_rejects_label_feature() -> None:
    config = {
        "feature_allowlist": ["current_temp_f", "label_max_temp_f"],
        "forbidden_feature_patterns": ["label_", "market", "price", "pnl"],
        "scope_guardrails": {
            "weather_only": True,
            "no_market_data": True,
            "no_pnl_or_strategy": True,
        },
    }
    with pytest.raises(MODEL.ModelV2Error, match="forbidden feature pattern"):
        MODEL.check_leakage(config)


def test_bootstrap_date_ci_is_deterministic() -> None:
    values = [-0.1, -0.05, 0.0, 0.05]
    first = MODEL.bootstrap_mean_ci(values, 1000, 2026)
    second = MODEL.bootstrap_mean_ci(values, 1000, 2026)
    assert np.array_equal(np.asarray(first), np.asarray(second))


def test_shared_location_fit_improves_simple_ordered_temperature_signal() -> None:
    x = np.asarray([[-1.0], [-1.0], [1.0], [1.0]])
    daily_max = [65.0, 66.0, 76.0, 77.0]
    thresholds = [65.0, 70.0, 75.0]
    y = np.asarray(
        [[float(value >= threshold) for threshold in thresholds] for value in daily_max]
    )
    before = MODEL.predict_survival(x, np.zeros(1), 70.0, thresholds, 4.0)

    beta, bias = MODEL.fit_monotone_logistic_v2(
        x,
        y,
        thresholds,
        scale=4.0,
        l2=0.01,
        steps=1000,
        learning_rate=0.1,
        initial_bias=70.0,
    )
    after = MODEL.predict_survival(x, beta, bias, thresholds, 4.0)

    assert MODEL.binary_brier(y, after) < MODEL.binary_brier(y, before)
    assert beta[0] > 0


def test_independent_validator_rejects_refreshed_hash_probability_mutation(
    tmp_path: Path,
) -> None:
    view = tmp_path / "view.csv.gz"
    fields = [
        "station",
        "event_local_date",
        "decision_time_utc",
        "consensus_remaining_max_f",
        "label_max_temp_f",
        "y_ge_65",
        "y_ge_70",
        "y_ge_75",
        "label_available_at_utc",
        "label_authoritative_for_kalshi",
    ]
    view_rows = []
    for index, event_date in enumerate(dates()):
        maximum = float(64 + index % 13)
        available = date.fromisoformat(event_date) + timedelta(days=2)
        view_rows.append(
            {
                "station": "KLAX",
                "event_local_date": event_date,
                "decision_time_utc": f"{event_date}T13:00:00Z",
                "consensus_remaining_max_f": str(maximum + (index % 3) - 1),
                "label_max_temp_f": str(maximum),
                "y_ge_65": str(int(maximum >= 65)),
                "y_ge_70": str(int(maximum >= 70)),
                "y_ge_75": str(int(maximum >= 75)),
                "label_available_at_utc": f"{available.isoformat()}T07:00:00Z",
                "label_authoritative_for_kalshi": "false",
            }
        )
    with view.open("wb") as raw:
        with gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as compressed:
            with io.TextIOWrapper(compressed, encoding="utf-8", newline="") as text:
                writer = csv.DictWriter(text, fieldnames=fields, lineterminator="\n")
                writer.writeheader()
                writer.writerows(view_rows)

    view_hash = hashlib.sha256(view.read_bytes()).hexdigest()
    view_manifest = tmp_path / "view_manifest.json"
    view_manifest.write_text(
        json.dumps(
            {
                "verdict": "PASS",
                "feature_allowlist": ["consensus_remaining_max_f"],
                "output": {"sha256": view_hash, "rows": 302},
            },
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    view_validation = tmp_path / "view_validation.json"
    view_validation.write_text(
        json.dumps(
            {"verdict": "PASS", "training_view_sha256": view_hash},
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    shared = ROOT / "scripts/research/train_intraday_probability_model_v1.py"
    config = {
        "model_id": "fixture_model_v2",
        "station": "KLAX",
        "training_view": {
            "path": str(view),
            "bytes": view.stat().st_size,
            "sha256": view_hash,
            "manifest_path": str(view_manifest),
            "manifest_sha256": hashlib.sha256(view_manifest.read_bytes()).hexdigest(),
            "validation_path": str(view_validation),
            "validation_sha256": hashlib.sha256(
                view_validation.read_bytes()
            ).hexdigest(),
        },
        "shared_model_implementation": {
            "path": str(shared),
            "sha256": hashlib.sha256(shared.read_bytes()).hexdigest(),
        },
        "thresholds_f": [65.0, 70.0, 75.0],
        "feature_allowlist": ["consensus_remaining_max_f"],
        "forbidden_feature_patterns": ["label_", "y_ge_", "market", "price", "pnl"],
        "walk_forward": fold_config()["walk_forward"]
        | {
            "bootstrap_unused": True,
        },
        "model": {
            "scale_degf": 4.0,
            "regularization_l2": 0.1,
            "grad_steps": 50,
            "learning_rate": 0.05,
            "initial_bias_degf": 70.0,
        },
        "evaluation": {
            "bootstrap_resamples": 100,
            "bootstrap_seed": 2026,
        },
        "outputs": {
            "predictions": "predictions.csv.gz",
            "folds": "folds.json",
            "metrics": "metrics.json",
            "manifest": "model_manifest.json",
        },
        "scope_guardrails": {
            "weather_only": True,
            "no_market_data": True,
            "no_pnl_or_strategy": True,
        },
    }
    output_directory = tmp_path / "model"
    MODEL.run(config, output_directory)
    result = VALIDATOR.validate(config, output_directory)
    assert result["verdict"] == "PASS"

    prediction_path = output_directory / "predictions.csv.gz"
    with gzip.open(prediction_path, "rt", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        prediction_fields = list(reader.fieldnames or [])
        predictions = list(reader)
    predictions[0]["calibrated_p_ge_65"] = "0.1234567890"
    with prediction_path.open("wb") as raw:
        with gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as compressed:
            with io.TextIOWrapper(compressed, encoding="utf-8", newline="") as text:
                writer = csv.DictWriter(
                    text, fieldnames=prediction_fields, lineterminator="\n"
                )
                writer.writeheader()
                writer.writerows(predictions)
    manifest_path = output_directory / "model_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["artifacts"]["predictions"].update(
        {
            "bytes": prediction_path.stat().st_size,
            "sha256": hashlib.sha256(prediction_path.read_bytes()).hexdigest(),
        }
    )
    manifest_path.write_bytes(MODEL.canonical_json_bytes(manifest))

    with pytest.raises(
        VALIDATOR.ModelV2ValidationError,
        match="calibrated probability mismatch",
    ):
        VALIDATOR.validate(config, output_directory)
