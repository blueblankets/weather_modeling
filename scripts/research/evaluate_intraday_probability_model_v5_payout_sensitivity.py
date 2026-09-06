"""Evaluate frozen V5 probabilities against captured exact Kalshi payouts."""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import math
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = ROOT / "configs/intraday_probability_model_v5_payout_sensitivity.json"


class PayoutSensitivityError(RuntimeError):
    """Raised when identity, coverage, or frozen-evaluation rules fail."""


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


def verify_file(contract: dict[str, Any], stem: str) -> Path:
    path = resolve(contract[f"{stem}_path"])
    if not path.is_file():
        raise PayoutSensitivityError(f"missing {stem}: {path}")
    expected_bytes = contract.get(f"{stem}_bytes")
    if expected_bytes is not None and path.stat().st_size != int(expected_bytes):
        raise PayoutSensitivityError(f"{stem} byte identity mismatch")
    if digest(path) != contract[f"{stem}_sha256"]:
        raise PayoutSensitivityError(f"{stem} hash identity mismatch")
    return path


def decode(value: str, size: int, name: str) -> np.ndarray:
    try:
        result = np.asarray([float(item) for item in value.split("|")], dtype=float)
    except ValueError as exc:
        raise PayoutSensitivityError(f"invalid {name} vector") from exc
    if (
        len(result) != size
        or not np.all(np.isfinite(result))
        or np.any(result < 0.0)
        or np.any(result > 1.0)
        or np.any(np.diff(result) > 1e-12)
    ):
        raise PayoutSensitivityError(f"invalid {name} survival probabilities")
    return result


def score(probability: np.ndarray, target_f: float, grid: np.ndarray) -> float:
    target = (target_f >= grid).astype(float)
    return float(np.sum((probability - target) ** 2))


def stratified_bootstrap(
    station_daily: dict[str, list[float]], seed: int, resamples: int
) -> list[float]:
    rng = np.random.default_rng(seed)
    arrays = [np.asarray(station_daily[key], dtype=float) for key in sorted(station_daily)]
    if not arrays or any(len(array) == 0 for array in arrays):
        raise PayoutSensitivityError("bootstrap requires every represented station")
    draws = np.empty(resamples, dtype=float)
    for index in range(resamples):
        draws[index] = float(
            np.mean(
                [
                    np.mean(array[rng.integers(0, len(array), size=len(array))])
                    for array in arrays
                ]
            )
        )
    return [float(value) for value in np.quantile(draws, [0.025, 0.975])]


def load_labels(path: Path) -> dict[tuple[str, str], dict[str, str]]:
    labels: dict[tuple[str, str], dict[str, str]] = {}
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            key = (row["station"], row["event_local_date"])
            if key in labels:
                raise PayoutSensitivityError("duplicate dual-target key")
            labels[key] = row
    if not labels:
        raise PayoutSensitivityError("dual-target layer is empty")
    return labels


def run(config: dict[str, Any], config_path: Path) -> dict[str, Any]:
    if config.get("status") != "POST_FREEZE_EVALUATION_ONLY":
        raise PayoutSensitivityError("diagnostic is not post-freeze-only")
    prohibited = set(config["evaluation"]["prohibitions"])
    required = {"no_refit", "no_recalibration", "no_missing_payout_imputation", "no_market_price_use"}
    if not required.issubset(prohibited):
        raise PayoutSensitivityError("evaluation prohibitions were weakened")

    model = config["model"]
    model_config_path = verify_file(model, "config")
    manifest_path = verify_file(model, "manifest")
    prediction_path = verify_file(model, "predictions")
    model_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if model_manifest.get("market_payout_layer_used_for_fit_or_tuning") is not False:
        raise PayoutSensitivityError("model manifest does not prove payout isolation")
    if model_manifest["artifacts"]["predictions"]["sha256"] != model["predictions_sha256"]:
        raise PayoutSensitivityError("model manifest prediction binding mismatch")

    layer = config["dual_target_layer"]
    labels_path = verify_file(layer, "data")
    layer_manifest_path = verify_file(layer, "manifest")
    layer_validation_path = verify_file(layer, "validation")
    if json.loads(layer_manifest_path.read_text(encoding="utf-8")).get("verdict") != "PASS_TARGETS_SEPARATED":
        raise PayoutSensitivityError("dual-target manifest is not PASS")
    if json.loads(layer_validation_path.read_text(encoding="utf-8")).get("verdict") != "PASS":
        raise PayoutSensitivityError("dual-target validation is not PASS")
    labels = load_labels(labels_path)

    grid_rule = config["evaluation"]["threshold_grid"]
    grid = np.arange(grid_rule["start_f"], grid_rule["end_f"] + 1, grid_rule["step_f"], dtype=float)
    daily_rows: dict[tuple[str, str], list[tuple[float, float, float, float]]] = defaultdict(list)
    prediction_keys: set[tuple[str, str]] = set()
    eligible_rows = 0
    total_rows = 0
    exact_target_disagreement_rows = 0
    exact_target_disagreement_dates: set[tuple[str, str]] = set()

    with gzip.open(prediction_path, "rt", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            total_rows += 1
            decision_key = (row["station"], row["decision_time_utc"])
            if decision_key in prediction_keys:
                raise PayoutSensitivityError("duplicate frozen prediction key")
            prediction_keys.add(decision_key)
            label_key = (row["station"], row["event_local_date"])
            if label_key not in labels:
                raise PayoutSensitivityError("prediction lacks dual-target row")
            label = labels[label_key]
            proxy = float(label["weather_proxy_acis_f"])
            if not math.isclose(float(row["label_max_temp_f"]), proxy, abs_tol=1e-9):
                raise PayoutSensitivityError("frozen prediction proxy does not match dual-target layer")
            if label["market_payout_exact"] != "1":
                continue
            if not label["market_payout_f"]:
                raise PayoutSensitivityError("exact payout row has no payout")
            payout = float(label["market_payout_f"])
            operator = decode(row["operator_probabilistic_survival"], len(grid), "operator")
            v5 = decode(row["v5_probabilistic_survival"], len(grid), "v5")
            payout_operator = score(operator, payout, grid)
            payout_v5 = score(v5, payout, grid)
            proxy_operator = score(operator, proxy, grid)
            proxy_v5 = score(v5, proxy, grid)
            eligible_rows += 1
            if payout != proxy:
                exact_target_disagreement_rows += 1
                exact_target_disagreement_dates.add(label_key)
            daily_rows[label_key].append((payout_operator, payout_v5, proxy_operator, proxy_v5))

    if not total_rows or not eligible_rows:
        raise PayoutSensitivityError("no frozen or eligible prediction rows")

    station_daily_payout: dict[str, list[float]] = defaultdict(list)
    station_daily_proxy: dict[str, list[float]] = defaultdict(list)
    stations: dict[str, dict[str, Any]] = {}
    for (station, _date), values in sorted(daily_rows.items()):
        array = np.asarray(values, dtype=float)
        station_daily_payout[station].append(float(np.mean(array[:, 1] - array[:, 0])))
        station_daily_proxy[station].append(float(np.mean(array[:, 3] - array[:, 2])))
    for station in sorted(station_daily_payout):
        payout_values = station_daily_payout[station]
        proxy_values = station_daily_proxy[station]
        stations[station] = {
            "exact_payout_dates": len(payout_values),
            "exact_payout_v5_minus_operator_crps_degf": float(np.mean(payout_values)),
            "same_subset_proxy_v5_minus_operator_crps_degf": float(np.mean(proxy_values)),
            "label_choice_effect_degf": float(np.mean(payout_values) - np.mean(proxy_values)),
        }

    payout_pooled = float(np.mean([np.mean(v) for v in station_daily_payout.values()]))
    proxy_pooled = float(np.mean([np.mean(v) for v in station_daily_proxy.values()]))
    bootstrap_rule = config["evaluation"]["bootstrap"]
    payout_ci = stratified_bootstrap(
        station_daily_payout, int(bootstrap_rule["seed"]), int(bootstrap_rule["resamples"])
    )
    verdict = (
        "NO_OBSERVED_LABEL_SENSITIVITY_ON_CAPTURED_HELD_OUT_SUBSET"
        if exact_target_disagreement_rows == 0 and math.isclose(payout_pooled, proxy_pooled, abs_tol=1e-12)
        else "LABEL_SENSITIVE_REVIEW_REQUIRED"
    )
    result = {
        "schema_version": 1,
        "diagnostic_id": config["diagnostic_id"],
        "verdict": verdict,
        "claim_scope": config["claim_scope"],
        "config_sha256": digest(config_path),
        "program_sha256": digest(Path(__file__)),
        "input_identities": {
            "model_config_sha256": digest(model_config_path),
            "model_manifest_sha256": digest(manifest_path),
            "predictions_sha256": digest(prediction_path),
            "dual_target_data_sha256": digest(labels_path),
            "dual_target_manifest_sha256": digest(layer_manifest_path),
            "dual_target_validation_sha256": digest(layer_validation_path),
        },
        "coverage": {
            "frozen_prediction_rows": total_rows,
            "exact_payout_prediction_rows": eligible_rows,
            "exact_payout_prediction_row_fraction": eligible_rows / total_rows,
            "exact_payout_station_dates": len(daily_rows),
            "stations": len(station_daily_payout),
        },
        "label_comparison": {
            "exact_payout_disagreement_rows": exact_target_disagreement_rows,
            "exact_payout_disagreement_station_dates": [
                {"station": station, "event_local_date": date}
                for station, date in sorted(exact_target_disagreement_dates)
            ],
            "known_layer_mismatch_present_in_held_out_subset": bool(exact_target_disagreement_dates),
        },
        "exact_payout_subset_comparison": {
            "v5_minus_operator_equal_station_mean_date_crps_degf": payout_pooled,
            "station_stratified_date_bootstrap_95pct_ci": payout_ci,
            "same_rows_weather_proxy_difference_degf": proxy_pooled,
            "label_choice_effect_degf": payout_pooled - proxy_pooled,
        },
        "stations": stations,
        "fit_or_tuning_performed": False,
        "market_prices_used": False,
    }
    output_path = resolve(config["output_path"])
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(canonical(result))
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    args = parser.parse_args()
    try:
        config_path = args.config.resolve()
        config = json.loads(config_path.read_text(encoding="utf-8"))
        result = run(config, config_path)
    except (OSError, KeyError, ValueError, json.JSONDecodeError, PayoutSensitivityError) as exc:
        print(f"ERROR: {exc}")
        return 2
    print(f"{result['verdict']}: {result['coverage']['exact_payout_prediction_rows']} rows")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
