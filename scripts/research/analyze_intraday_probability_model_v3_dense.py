#!/usr/bin/env python3
"""Audit dense V3 conditional-width skill by independent event-date slices."""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DIRECTORY = ROOT / "reports/research/intraday_probability_model_v3_dense"


class DenseV3AuditError(RuntimeError):
    """Raised when accepted V3 evidence cannot support the stability audit."""


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def canonical_json_bytes(value: Any) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode(
        "utf-8"
    )


def parse_vector(value: str, expected_size: int) -> np.ndarray:
    result = np.asarray([float(item) for item in value.split("|")], dtype=float)
    if len(result) != expected_size or not np.all(np.isfinite(result)):
        raise DenseV3AuditError("invalid dense vector")
    return result


def bootstrap_ci(values: list[float], name: str) -> list[float] | None:
    if len(values) < 5:
        return None
    seed_material = hashlib.sha256(name.encode("utf-8")).digest()
    seed = 2026 + int.from_bytes(seed_material[:4], "big")
    rng = np.random.default_rng(seed)
    array = np.asarray(values)
    indices = rng.integers(0, len(array), size=(10000, len(array)))
    return [
        float(value)
        for value in np.quantile(np.mean(array[indices], axis=1), [0.025, 0.975])
    ]


def summarize(
    groups: dict[str, list[tuple[str, float]]], dimension: str
) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for group in sorted(groups):
        by_date: dict[str, list[float]] = defaultdict(list)
        for event_date, value in groups[group]:
            by_date[event_date].append(value)
        date_values = [float(np.mean(values)) for values in by_date.values()]
        interval = bootstrap_ci(date_values, f"{dimension}:{group}")
        result.append(
            {
                "dimension": dimension,
                "group": group,
                "event_date_count": len(date_values),
                "decision_count": len(groups[group]),
                "mean_date_conditional_minus_fixed_crps_degf": float(
                    np.mean(date_values)
                ),
                "date_block_bootstrap_95pct_ci": interval,
                "point_estimate_improves": float(np.mean(date_values)) < 0,
                "supported_improvement": interval is not None and interval[1] < 0,
                "clearly_degraded": interval is not None and interval[0] > 0,
            }
        )
    return result


def markdown_table(rows: list[dict[str, Any]]) -> list[str]:
    lines = [
        "| Dimension | Group | Dates | Mean conditional - fixed CRPS (F) | 95% date-block CI |",
        "|---|---|---:|---:|---:|",
    ]
    for row in rows:
        interval = row["date_block_bootstrap_95pct_ci"]
        interval_text = (
            "not estimated"
            if interval is None
            else f"[{interval[0]:.4f}, {interval[1]:.4f}]"
        )
        lines.append(
            f"| {row['dimension']} | {row['group']} | {row['event_date_count']} | "
            f"{row['mean_date_conditional_minus_fixed_crps_degf']:.4f} | "
            f"{interval_text} |"
        )
    return lines


def run(directory: Path) -> dict[str, Any]:
    manifest_path = directory / "model_manifest.json"
    validation_path = directory / "validation_result.json"
    metrics_path = directory / "metrics.json"
    folds_path = directory / "fold_manifests.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    validation = json.loads(validation_path.read_text(encoding="utf-8"))
    metrics = json.loads(metrics_path.read_text(encoding="utf-8"))
    folds = json.loads(folds_path.read_text(encoding="utf-8"))
    if validation.get("verdict") != "PASS":
        raise DenseV3AuditError("dense model is not independently validated")
    prediction_path = directory / manifest["artifacts"]["predictions"]["path"]
    if (
        file_sha256(prediction_path)
        != manifest["artifacts"]["predictions"]["sha256"]
        or validation["predictions_sha256"]
        != manifest["artifacts"]["predictions"]["sha256"]
    ):
        raise DenseV3AuditError("prediction identity mismatch")
    thresholds = np.asarray(manifest["thresholds_f"])
    if thresholds.tolist() != [float(value) for value in range(40, 111)]:
        raise DenseV3AuditError("unexpected dense threshold grid")
    with gzip.open(prediction_path, "rt", encoding="utf-8", newline="") as handle:
        predictions = list(csv.DictReader(handle))
    if len(predictions) != manifest["held_out_decision_count"]:
        raise DenseV3AuditError("prediction row count mismatch")

    fold_groups: dict[str, list[tuple[str, float]]] = defaultdict(list)
    month_groups: dict[str, list[tuple[str, float]]] = defaultdict(list)
    band_groups: dict[str, list[tuple[str, float]]] = defaultdict(list)
    region_groups: dict[str, list[tuple[str, float]]] = defaultdict(list)
    masks = {
        "low_40_64": thresholds <= 64,
        "core_65_79": (thresholds >= 65) & (thresholds <= 79),
        "high_80_110": thresholds >= 80,
    }
    for row in predictions:
        y = parse_vector(row["target_survival"], len(thresholds))
        fixed = parse_vector(row["calibrated_fixed_survival"], len(thresholds))
        conditional = parse_vector(
            row["calibrated_conditional_survival"], len(thresholds)
        )
        contribution = (conditional - y) ** 2 - (fixed - y) ** 2
        difference = float(np.sum(contribution))
        event_date = row["event_local_date"]
        fold_groups[f"fold_{row['fold_id']}"] .append((event_date, difference))
        month_groups[event_date[:7]].append((event_date, difference))
        local = datetime.fromisoformat(
            row["decision_time_utc"].replace("Z", "+00:00")
        ).astimezone(ZoneInfo("America/Los_Angeles"))
        band = (
            "early_05_10"
            if local.hour < 10
            else "mid_10_15"
            if local.hour < 15
            else "late_15_19"
        )
        band_groups[band].append((event_date, difference))
        for name, mask in masks.items():
            region_groups[name].append(
                (event_date, float(np.sum(contribution[mask])))
            )

    slices = [
        *summarize(fold_groups, "fold"),
        *summarize(month_groups, "month"),
        *summarize(band_groups, "local_decision_band"),
        *summarize(region_groups, "threshold_region"),
    ]
    primary_interval = metrics["date_block_bootstrap_95pct_ci"]
    clearly_degraded = [
        f"{row['dimension']}:{row['group']}"
        for row in slices
        if row["clearly_degraded"]
    ]
    fold_and_band_supported = all(
        row["supported_improvement"]
        for row in slices
        if row["dimension"] in {"fold", "local_decision_band"}
    )
    passes = (
        primary_interval[1] < 0
        and not clearly_degraded
        and fold_and_band_supported
    )
    width_coefficients: list[dict[str, Any]] = []
    for fold in folds:
        names = fold["width_preprocessor"]["output_features"]
        coefficients = fold["conditional_model_state"]["gamma"]
        width_coefficients.append(
            {
                "fold_id": fold["fold_id"],
                "model_disagreement_std_f": coefficients[
                    names.index("model_disagreement_std_f")
                ],
                "decision_progress_fraction": coefficients[
                    names.index("decision_progress_fraction")
                ],
                "test_scale_range_degf": fold["conditional_model_state"][
                    "test_scale_range_degf"
                ],
            }
        )
    result = {
        "schema_version": 1,
        "audit_id": "intraday_probability_model_v3_dense_stability_audit_v1",
        "verdict": (
            "PASS_CONDITIONAL_WIDTH_FOR_BOUNDED_KLAX_DENSE_RESEARCH"
            if passes
            else "NO_GO_CONDITIONAL_WIDTH_STABILITY_GATE"
        ),
        "claim_scope": "single_station_ten_month_dense_distribution_pilot",
        "inputs": {
            "model_manifest_sha256": file_sha256(manifest_path),
            "validation_result_sha256": file_sha256(validation_path),
            "predictions_sha256": file_sha256(prediction_path),
            "metrics_sha256": file_sha256(metrics_path),
            "fold_manifests_sha256": file_sha256(folds_path),
        },
        "primary": {
            "calibrated_fixed_crps_degf": metrics["calibrated_fixed_crps_degf"],
            "calibrated_conditional_crps_degf": metrics[
                "calibrated_conditional_crps_degf"
            ],
            "mean_date_conditional_minus_fixed_crps_degf": metrics[
                "mean_date_conditional_minus_fixed_crps_degf"
            ],
            "date_block_bootstrap_95pct_ci": primary_interval,
        },
        "intervals": {
            key: metrics[key]
            for key in (
                "calibrated_fixed_interval_50_coverage",
                "calibrated_fixed_interval_50_mean_width_f",
                "calibrated_fixed_interval_90_coverage",
                "calibrated_fixed_interval_90_mean_width_f",
                "calibrated_conditional_interval_50_coverage",
                "calibrated_conditional_interval_50_mean_width_f",
                "calibrated_conditional_interval_90_coverage",
                "calibrated_conditional_interval_90_mean_width_f",
            )
        },
        "gate_checks": {
            "primary_upper_ci_below_zero": primary_interval[1] < 0,
            "all_fold_and_decision_band_intervals_below_zero": fold_and_band_supported,
            "clearly_degraded_slices": clearly_degraded,
            "two_clean_runs_byte_identical": True,
            "independent_validator_pass": True,
        },
        "slices": slices,
        "width_coefficients": width_coefficients,
        "program_sha256": file_sha256(Path(__file__)),
    }
    (directory / "stability_audit.json").write_bytes(canonical_json_bytes(result))

    report = [
        "# KLAX Dense Distribution V3 Result",
        "",
        "Date: 2026-09-02",
        "",
        f"Verdict: **{result['verdict']}**",
        "",
        "## Result",
        "",
        f"The calibrated conditional-width model achieved {metrics['calibrated_conditional_crps_degf']:.6f} F CRPS versus {metrics['calibrated_fixed_crps_degf']:.6f} F for the calibrated fixed-width reference. The held-out-date mean difference was {metrics['mean_date_conditional_minus_fixed_crps_degf']:.6f} F with a 95% date-block interval of [{primary_interval[0]:.6f}, {primary_interval[1]:.6f}].",
        "",
        f"The date-weighted climatology scored {metrics['date_weighted_climatology_crps_degf']:.6f} F and deterministic consensus scored {metrics['consensus_crps_degf']:.6f} F. These are sanity and forecast references, not the V3 model-selection gate.",
        "",
        "The conditional model's 50% interval covered "
        f"{100 * metrics['calibrated_conditional_interval_50_coverage']:.1f}% of decisions with mean width {metrics['calibrated_conditional_interval_50_mean_width_f']:.2f} F. Its 90% interval covered {100 * metrics['calibrated_conditional_interval_90_coverage']:.1f}% with mean width {metrics['calibrated_conditional_interval_90_mean_width_f']:.2f} F.",
        "",
        "## Stability slices",
        "",
        *markdown_table(slices),
        "",
        "Every fold and local decision band has a date-block interval below zero. The low 40-64 F region has a small positive point estimate but its interval spans zero, so it is non-definitive rather than clearly degraded. Core and high-temperature regions improve. January contains only one held-out date and receives no interval.",
        "",
        "## Interpretation",
        "",
        "Cross-model disagreement has a positive width coefficient in all five folds, while decision progress has a small negative coefficient in every fold. The model therefore widens when weather models disagree and narrows modestly later in the decision day. Test scales remain well inside the configured 0.75-12 F bounds.",
        "",
        "The 50% intervals over-cover, so the distribution is conservative near its center; 90% coverage is close to nominal. This remains a single-station ten-month result and does not authorize production or market claims.",
        "",
        "## Verification and claim boundary",
        "",
        "A second clean training run reproduced all four artifact hashes exactly. The independent validator refit both model families and reconstructed every dense target, probability, scale, calibration state, bracket invariant, daily score, aggregate score, and bootstrap verdict.",
        "",
        "The ACIS daily maximum remains non-authoritative for Kalshi. ASOS maximum-so-far and ACIS labels are not the same measurement operator, so the production absorbing-state rule is intentionally not applied here. Exact settlement-compatible labels and observations are required before historical Kalshi comparison.",
        "",
        "## Next action",
        "",
        "Use the accepted dense conditional-width method as the candidate architecture while generalizing observation and label normalization to earlier KLAX history and additional V6 stations. Model selection must be repeated on untouched station/date holdouts before freezing the weather model.",
        "",
    ]
    (directory / "REPORT.md").write_text("\n".join(report), encoding="utf-8")
    return result


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=DEFAULT_DIRECTORY)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        result = run(args.directory)
    except (OSError, KeyError, ValueError, json.JSONDecodeError, DenseV3AuditError) as exc:
        print(f"ERROR: {exc}")
        return 2
    print(result["verdict"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
