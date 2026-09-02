"""Audit KLAX V2 held-out skill by threshold, month, fold, and local time."""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import os
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np


ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_CONFIG = ROOT / "configs/intraday_probability_model_v2_stability_audit.json"


class StabilityAuditError(RuntimeError):
    """Raised when an audit input identity or grouping invariant fails."""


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


def verify_file(contract: dict[str, Any], label: str) -> Path:
    path = resolve_path(str(contract["path"]))
    if not path.is_file():
        raise StabilityAuditError(f"{label} is missing")
    if path.stat().st_size != int(contract["bytes"]):
        raise StabilityAuditError(f"{label} size mismatch")
    if file_sha256(path) != contract["sha256"]:
        raise StabilityAuditError(f"{label} SHA-256 mismatch")
    return path


def verify_inputs(config: dict[str, Any]) -> tuple[Path, dict[str, Any]]:
    manifest_path = verify_file(config["model_manifest"], "model manifest")
    validation_path = verify_file(config["model_validation"], "model validation")
    predictions_path = verify_file(config["predictions"], "predictions")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    validation = json.loads(validation_path.read_text(encoding="utf-8"))
    if validation.get("verdict") != "PASS":
        raise StabilityAuditError("independent model validation is not PASS")
    if manifest.get("verdict") != "GO_FOR_BOUNDED_KLAX_MODEL_RESEARCH":
        raise StabilityAuditError("model verdict is not accepted for bounded research")
    prediction_binding = manifest.get("artifacts", {}).get("predictions", {})
    if prediction_binding.get("sha256") != config["predictions"]["sha256"]:
        raise StabilityAuditError("manifest prediction identity mismatch")
    if validation.get("predictions_sha256") != config["predictions"]["sha256"]:
        raise StabilityAuditError("validation prediction identity mismatch")
    return predictions_path, manifest


def parse_utc(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise StabilityAuditError(f"timestamp lacks timezone: {value}")
    return parsed


def time_band(local_hm: str, bands: list[dict[str, str]]) -> str:
    matches = [
        band["name"]
        for band in bands
        if band["start"] <= local_hm <= band["end"]
    ]
    if len(matches) != 1:
        raise StabilityAuditError(f"local time maps to {len(matches)} bands: {local_hm}")
    return matches[0]


def load_predictions(path: Path, config: dict[str, Any]) -> list[dict[str, Any]]:
    thresholds = [int(value) for value in config["thresholds_f"]]
    station_tz = ZoneInfo(config["timezone"])
    rows: list[dict[str, Any]] = []
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        for raw in reader:
            local = parse_utc(raw["decision_time_utc"]).astimezone(station_tz)
            if local.date().isoformat() != raw["event_local_date"]:
                raise StabilityAuditError("decision UTC/local date mismatch")
            row: dict[str, Any] = {
                "fold_id": int(raw["fold_id"]),
                "event_local_date": raw["event_local_date"],
                "month": raw["event_local_date"][:7],
                "local_time": local.strftime("%H:%M"),
                "time_band": time_band(
                    local.strftime("%H:%M"), config["local_time_bands"]
                ),
                "thresholds": {},
            }
            for threshold in thresholds:
                row["thresholds"][threshold] = {
                    "y": int(raw[f"y_ge_{threshold}"]),
                    "model": float(raw[f"calibrated_p_ge_{threshold}"]),
                    "raw_model": float(raw[f"raw_p_ge_{threshold}"]),
                    "climatology": float(raw[f"climatology_p_ge_{threshold}"]),
                    "consensus": float(raw[f"consensus_p_ge_{threshold}"]),
                }
            rows.append(row)
    if not rows:
        raise StabilityAuditError("predictions are empty")
    return rows


def date_block_interval(
    rows: list[dict[str, Any]],
    thresholds: list[int],
    resamples: int,
    seed: int,
    minimum_dates: int,
) -> list[float] | None:
    by_date: dict[str, list[float]] = defaultdict(list)
    for row in rows:
        for threshold in thresholds:
            values = row["thresholds"][threshold]
            by_date[row["event_local_date"]].append(
                (values["model"] - values["y"]) ** 2
                - (values["climatology"] - values["y"]) ** 2
            )
    if len(by_date) < minimum_dates:
        return None
    date_values = np.asarray(
        [np.mean(by_date[event_date]) for event_date in sorted(by_date)], dtype=float
    )
    rng = np.random.default_rng(seed)
    indices = rng.integers(
        0, len(date_values), size=(resamples, len(date_values))
    )
    return np.quantile(np.mean(date_values[indices], axis=1), [0.025, 0.975]).tolist()


def summarize(
    rows: list[dict[str, Any]], thresholds: list[int], bootstrap: dict[str, Any]
) -> dict[str, Any]:
    metrics: dict[str, list[float]] = {
        name: []
        for name in ("model", "raw_model", "climatology", "consensus")
    }
    positive = 0
    total = 0
    for row in rows:
        for threshold in thresholds:
            values = row["thresholds"][threshold]
            positive += values["y"]
            total += 1
            for name in metrics:
                metrics[name].append((values[name] - values["y"]) ** 2)
    result = {
        "row_count": len(rows),
        "date_count": len({row["event_local_date"] for row in rows}),
        "positive_rate": positive / total,
        "model_brier": float(np.mean(metrics["model"])),
        "raw_model_brier": float(np.mean(metrics["raw_model"])),
        "climatology_brier": float(np.mean(metrics["climatology"])),
        "consensus_brier": float(np.mean(metrics["consensus"])),
    }
    result["model_minus_climatology_brier"] = (
        result["model_brier"] - result["climatology_brier"]
    )
    result["date_block_95pct_ci"] = date_block_interval(
        rows,
        thresholds,
        int(bootstrap["resamples"]),
        int(bootstrap["seed"]),
        int(bootstrap["minimum_dates_for_interval"]),
    )
    return result


def grouped_summary(
    rows: list[dict[str, Any]],
    group_key: str,
    thresholds: list[int],
    bootstrap: dict[str, Any],
) -> dict[str, Any]:
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        groups[str(row[group_key])].append(row)
    return {
        key: summarize(groups[key], thresholds, bootstrap) for key in sorted(groups)
    }


def audit(config: dict[str, Any]) -> dict[str, Any]:
    predictions_path, manifest = verify_inputs(config)
    rows = load_predictions(predictions_path, config)
    thresholds = [int(value) for value in config["thresholds_f"]]
    bootstrap = config["date_block_bootstrap"]
    by_threshold = {
        str(threshold): summarize(rows, [threshold], bootstrap)
        for threshold in thresholds
    }
    by_month = grouped_summary(rows, "month", thresholds, bootstrap)
    by_fold = grouped_summary(rows, "fold_id", thresholds, bootstrap)
    by_time_band = grouped_summary(rows, "time_band", thresholds, bootstrap)
    overall = summarize(rows, thresholds, bootstrap)
    slices = [*by_threshold.values(), *by_month.values(), *by_fold.values(), *by_time_band.values()]
    underperforming = sum(
        value["model_minus_climatology_brier"] >= 0 for value in slices
    )
    interval_supported = [
        value for value in slices if value["date_block_95pct_ci"] is not None
    ]
    interval_failures = sum(
        value["date_block_95pct_ci"][1] >= 0 for value in interval_supported
    )
    return {
        "schema_version": 1,
        "audit_id": config["audit_id"],
        "verdict": "PASS",
        "claim_scope": config["claim_scope"],
        "model_verdict": manifest["verdict"],
        "predictions": {
            "bytes": predictions_path.stat().st_size,
            "sha256": file_sha256(predictions_path),
        },
        "overall": overall,
        "by_threshold": by_threshold,
        "by_month": by_month,
        "by_fold": by_fold,
        "by_local_time_band": by_time_band,
        "stability_counts": {
            "diagnostic_slice_count": len(slices),
            "point_estimate_underperforming_climatology": underperforming,
            "slices_with_date_block_interval": len(interval_supported),
            "intervals_not_strictly_below_zero": interval_failures,
        },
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
    except (OSError, KeyError, ValueError, json.JSONDecodeError, StabilityAuditError) as exc:
        print(f"ERROR: {exc}")
        return 2
    counts = report["stability_counts"]
    print(
        f"PASS: {counts['diagnostic_slice_count']} slices; "
        f"{counts['point_estimate_underperforming_climatology']} point-estimate "
        f"underperformers; {counts['intervals_not_strictly_below_zero']} "
        "intervals not strictly below zero"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
