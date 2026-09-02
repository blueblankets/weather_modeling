"""Evaluate predeclared V2 feature-family ablations on the same folds."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import sys
from pathlib import Path
from typing import Any

import numpy as np


ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_CONFIG = ROOT / "configs/intraday_probability_model_v2_ablation_audit.json"


class AblationAuditError(RuntimeError):
    """Raised when an ablation identity, feature, or control invariant fails."""


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def canonical_json_bytes(value: Any) -> bytes:
    return (
        json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
        + "\n"
    ).encode("ascii")


def resolve_path(value: str) -> Path:
    path = Path(value)
    return path if path.is_absolute() else ROOT / path


def verify_contract(contract: dict[str, Any], label: str) -> Path:
    path = resolve_path(contract["path"])
    if not path.is_file():
        raise AblationAuditError(f"{label} is missing")
    if "bytes" in contract and path.stat().st_size != int(contract["bytes"]):
        raise AblationAuditError(f"{label} size mismatch")
    if file_sha256(path) != contract["sha256"]:
        raise AblationAuditError(f"{label} SHA-256 mismatch")
    return path


def load_trainer(path: Path) -> Any:
    spec = importlib.util.spec_from_file_location("accepted_model_v2_trainer", path)
    if not spec or not spec.loader:
        raise AblationAuditError("cannot load accepted V2 trainer")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def verify_baseline(config: dict[str, Any]) -> tuple[Any, dict[str, Any]]:
    baseline_config_path = verify_contract(config["baseline_config"], "baseline config")
    trainer_path = verify_contract(config["baseline_trainer"], "baseline trainer")
    accepted = config["accepted_baseline"]
    manifest_path = resolve_path(accepted["manifest_path"])
    validation_path = resolve_path(accepted["validation_path"])
    if file_sha256(manifest_path) != accepted["manifest_sha256"]:
        raise AblationAuditError("accepted model manifest SHA-256 mismatch")
    if file_sha256(validation_path) != accepted["validation_sha256"]:
        raise AblationAuditError("accepted model validation SHA-256 mismatch")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    validation = json.loads(validation_path.read_text(encoding="utf-8"))
    if manifest.get("verdict") != "GO_FOR_BOUNDED_KLAX_MODEL_RESEARCH":
        raise AblationAuditError("accepted model verdict mismatch")
    if validation.get("verdict") != "PASS":
        raise AblationAuditError("accepted model validation is not PASS")
    base_config = json.loads(baseline_config_path.read_text(encoding="utf-8"))
    return load_trainer(trainer_path), base_config


def evaluate_variant(
    trainer: Any,
    rows: list[dict[str, Any]],
    folds: list[dict[str, Any]],
    base_config: dict[str, Any],
    variant: dict[str, Any],
    bootstrap: dict[str, Any],
) -> dict[str, Any]:
    features = list(variant["features"])
    full_features = set(base_config["feature_allowlist"])
    if len(features) != len(set(features)) or not set(features).issubset(full_features):
        raise AblationAuditError(f"invalid feature list for {variant['name']}")
    thresholds = [float(value) for value in base_config["thresholds_f"]]
    model_config = base_config["model"]
    daily_differences: list[float] = []
    fold_results: list[dict[str, Any]] = []
    weighted_model: list[tuple[float, int]] = []
    weighted_raw: list[tuple[float, int]] = []
    weighted_climatology: list[tuple[float, int]] = []
    for fold in folds:
        train = trainer.rows_for_dates(rows, fold["train_dates"])
        calibration = trainer.rows_for_dates(rows, fold["calibration_dates"])
        test = trainer.rows_for_dates(rows, fold["test_dates"])
        preprocessor = trainer.Preprocessor.fit(train, features)
        x_train = preprocessor.transform(train)
        x_calibration = preprocessor.transform(calibration)
        x_test = preprocessor.transform(test)
        y_train = np.asarray([row["targets"] for row in train], dtype=float)
        y_calibration = np.asarray([row["targets"] for row in calibration], dtype=float)
        y_test = np.asarray([row["targets"] for row in test], dtype=float)
        beta, bias = trainer.fit_monotone_logistic_v2(
            x_train,
            y_train,
            thresholds,
            float(model_config["scale_degf"]),
            float(model_config["regularization_l2"]),
            int(model_config["grad_steps"]),
            float(model_config["learning_rate"]),
            float(model_config["initial_bias_degf"]),
        )
        stored_beta = np.asarray([round(float(value), 10) for value in beta])
        stored_bias = round(float(bias), 10)
        raw_calibration = trainer.predict_survival(
            x_calibration,
            stored_beta,
            stored_bias,
            thresholds,
            float(model_config["scale_degf"]),
        )
        calibrator = trainer.IsotonicSurvivalCalibrator(fallback_is_identity=True)
        calibrator.fit(raw_calibration, y_calibration, thresholds)
        raw_test = trainer.predict_survival(
            x_test,
            stored_beta,
            stored_bias,
            thresholds,
            float(model_config["scale_degf"]),
        )
        calibrated = calibrator.transform(raw_test)
        climatology = np.tile(np.mean(y_train, axis=0), (len(test), 1))
        model_brier = trainer.binary_brier(y_test, calibrated)
        raw_brier = trainer.binary_brier(y_test, raw_test)
        climatology_brier = trainer.binary_brier(y_test, climatology)
        weighted_model.append((model_brier, len(test)))
        weighted_raw.append((raw_brier, len(test)))
        weighted_climatology.append((climatology_brier, len(test)))
        fold_results.append(
            {
                "fold_id": fold["fold_id"],
                "test_date_count": len(fold["test_dates"]),
                "test_row_count": len(test),
                "model_brier": model_brier,
                "raw_model_brier": raw_brier,
                "climatology_brier": climatology_brier,
                "model_minus_climatology_brier": model_brier - climatology_brier,
            }
        )
        for event_date in fold["test_dates"]:
            indices = [
                index
                for index, row in enumerate(test)
                if row["event_local_date"] == event_date
            ]
            daily_differences.append(
                trainer.binary_brier(y_test[indices], calibrated[indices])
                - trainer.binary_brier(y_test[indices], climatology[indices])
            )
    confidence_interval = trainer.bootstrap_mean_ci(
        daily_differences,
        int(bootstrap["resamples"]),
        int(bootstrap["seed"]),
    )

    def weighted(values: list[tuple[float, int]]) -> float:
        return sum(value * count for value, count in values) / sum(
            count for _, count in values
        )

    result = {
        "name": variant["name"],
        "feature_count": len(features),
        "features": features,
        "model_brier": weighted(weighted_model),
        "raw_model_brier": weighted(weighted_raw),
        "climatology_brier": weighted(weighted_climatology),
        "mean_date_model_minus_climatology_brier": float(
            np.mean(daily_differences)
        ),
        "date_block_bootstrap_95pct_ci": list(confidence_interval),
        "folds": fold_results,
    }
    result["clears_climatology_gate"] = confidence_interval[1] < 0
    return result


def audit(config: dict[str, Any]) -> dict[str, Any]:
    trainer, base_config = verify_baseline(config)
    view_path, _ = trainer.verify_inputs(base_config)
    rows = trainer.load_rows(view_path, base_config)
    dates = sorted({row["event_local_date"] for row in rows})
    folds = trainer.build_folds(dates, base_config)
    trainer.enforce_label_availability(rows, folds)
    results = [
        evaluate_variant(
            trainer,
            rows,
            folds,
            base_config,
            variant,
            config["bootstrap"],
        )
        for variant in config["variants"]
    ]
    control = next(
        (result for result in results if result["name"] == "full_23_control"),
        None,
    )
    if control is None:
        raise AblationAuditError("full_23_control variant is required")
    accepted_brier = float(config["accepted_baseline"]["model_brier"])
    if not np.isclose(control["model_brier"], accepted_brier, rtol=0.0, atol=1e-12):
        raise AblationAuditError("full-feature control does not reproduce accepted model")
    return {
        "schema_version": 1,
        "audit_id": config["audit_id"],
        "verdict": "PASS",
        "claim_scope": config["claim_scope"],
        "training_view_sha256": base_config["training_view"]["sha256"],
        "accepted_model_manifest_sha256": config["accepted_baseline"][
            "manifest_sha256"
        ],
        "control_reproduced": True,
        "variant_count": len(results),
        "results": results,
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--output", type=Path)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        config = json.loads(args.config.read_text(encoding="utf-8"))
        report = audit(config)
        output = args.output or resolve_path(config["output"])
        output.parent.mkdir(parents=True, exist_ok=True)
        temporary = output.with_name(output.name + ".tmp")
        temporary.write_bytes(canonical_json_bytes(report))
        os.replace(temporary, output)
    except (OSError, KeyError, ValueError, json.JSONDecodeError, AblationAuditError) as exc:
        print(f"ERROR: {exc}")
        return 2
    print(
        "PASS: "
        + ", ".join(
            f"{result['name']}={result['model_brier']:.6f}"
            for result in report["results"]
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
