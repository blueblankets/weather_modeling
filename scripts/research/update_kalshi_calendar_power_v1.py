"""Update the frozen no-fit Kalshi-prior planning MDE for a larger calendar.

This intentionally does not fit or score a predictive model.  It preserves the
pre-existing calendar-date inference unit, reference market RPS, paired-loss
standard-deviation planning estimate, alpha, and target power; only the number
of settlement-evaluable calendar dates changes.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
from typing import Any


SCHEMA_VERSION = 1
REFERENCE_MARKET_RPS = 0.062367735396091056
FROZEN_DAILY_PAIRED_LOSS_SD = 0.036707600652670966
Z_ALPHA_PLUS_POWER = 2.801585218112968
ALPHA_TWO_SIDED = 0.05
TARGET_POWER = 0.80
BASELINE_DATES = 182
BASELINE_STATION_DATES = 3126
BASELINE_DESCRIPTIVE_ICC = 0.005606609633
BASELINE_DESIGN_EFFECT = 1.09016783734
BASELINE_DESCRIPTIVE_EFFECTIVE_STATION_DATES = 2851.85445169


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def planning_mde(n_dates: int, sd_multiplier: float = 1.0) -> dict[str, float]:
    if n_dates <= 0:
        raise ValueError("n_dates must be positive")
    absolute = Z_ALPHA_PLUS_POWER * FROZEN_DAILY_PAIRED_LOSS_SD * sd_multiplier / math.sqrt(n_dates)
    return {
        "sd_multiplier": sd_multiplier,
        "absolute_rps_mde": absolute,
        "relative_rps_mde": absolute / REFERENCE_MARKET_RPS,
        "relative_rps_mde_percent": 100.0 * absolute / REFERENCE_MARKET_RPS,
    }


def stable_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temporary.replace(path)


def run(missingness_path: Path, validation_path: Path, output_path: Path) -> dict[str, Any]:
    missingness_path = missingness_path.resolve()
    validation_path = validation_path.resolve()
    missingness = json.loads(missingness_path.read_text(encoding="utf-8"))
    validation = json.loads(validation_path.read_text(encoding="utf-8"))
    if validation.get("verdict") != "PASS" or validation.get("errors"):
        raise ValueError("expanded archive validation must PASS with zero errors before power update")
    evaluable = missingness.get("settlement_evaluable", {})
    n_dates = int(evaluable["calendar_dates"])
    n_station_dates = int(evaluable["station_dates"])
    validated_coverage = validation.get("expanded_coverage", {})
    validated_dates = int(validated_coverage.get("evaluable_calendar_dates", -1))
    validated_station_dates = int(validated_coverage.get("evaluable_station_dates", -1))
    if (n_dates, n_station_dates) != (validated_dates, validated_station_dates):
        raise ValueError(
            "missingness/validator evaluable-count mismatch: "
            f"missingness={(n_dates, n_station_dates)} validator={(validated_dates, validated_station_dates)}"
        )
    sensitivities = [planning_mde(n_dates, multiplier) for multiplier in (0.5, 1.0, 1.5)]
    baseline = planning_mde(BASELINE_DATES, 1.0)
    payload = {
        "schema_version": SCHEMA_VERSION,
        "inference_unit": "calendar_date",
        "effective_calendar_date_sample_size": n_dates,
        "settlement_evaluable_station_dates": n_station_dates,
        "calendar_date_delta_vs_frozen_baseline": n_dates - BASELINE_DATES,
        "station_date_delta_vs_frozen_baseline": n_station_dates - BASELINE_STATION_DATES,
        "planning_parameters": {
            "alpha_two_sided": ALPHA_TWO_SIDED,
            "target_power": TARGET_POWER,
            "z_alpha_plus_power": Z_ALPHA_PLUS_POWER,
            "frozen_daily_paired_loss_sd": FROZEN_DAILY_PAIRED_LOSS_SD,
            "reference_market_rps": REFERENCE_MARKET_RPS,
            "formula": "MDE = z * frozen_daily_paired_loss_sd * sd_multiplier / sqrt(calendar_dates)",
            "candidate_model_refit": False,
        },
        "central": planning_mde(n_dates, 1.0),
        "sensitivity": sensitivities,
        "frozen_baseline_182_dates": baseline,
        "baseline_descriptive_clustering_only": {
            "icc": BASELINE_DESCRIPTIVE_ICC,
            "design_effect": BASELINE_DESIGN_EFFECT,
            "effective_station_dates": BASELINE_DESCRIPTIVE_EFFECTIVE_STATION_DATES,
            "used_for_inferential_mde": False,
        },
        "input": {
            "missingness_path": str(missingness_path),
            "missingness_sha256": sha256_file(missingness_path),
            "validation_path": str(validation_path),
            "validation_sha256": sha256_file(validation_path),
            "validation_verdict": validation.get("verdict"),
            "validated_expanded_source_manifest_sha256": validation.get("inputs", {}).get(
                "expanded_source_manifest_sha256"
            ),
            "validated_coverage_csv_sha256": validation.get("inputs", {}).get("coverage_csv_sha256"),
            "validated_normalized_dataset_manifest_sha256": validation.get("inputs", {})
            .get("source_chain", {})
            .get("normalized_dataset_manifest_sha256"),
        },
        "interpretation": (
            "Planning-only paired calendar-date sensitivity. The paired-loss SD is frozen from the prior no-fit "
            "feasibility audit; the expanded market calendar changes only inferential N."
        ),
    }
    stable_json(output_path.resolve(), payload)
    return payload


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--missingness", type=Path, required=True)
    parser.add_argument("--validation", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    print(json.dumps(run(args.missingness, args.validation, args.output), indent=2, sort_keys=True))
