"""Independent arithmetic/gate validation of the single fresh V2 score."""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import os
import sys
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
RESEARCH = ROOT / "scripts/research"
if str(RESEARCH) not in sys.path:
    sys.path.insert(0, str(RESEARCH))

import train_intraday_probability_model_v5_operator_residual as v5  # noqa: E402
import train_intraday_probability_current_run_residual_augmentation_v1 as prior  # noqa: E402


DEFAULT_CONFIG = ROOT / "configs/intraday_probability_residual_innovation_v2.json"
PREDECL = ROOT / "reports/research/intraday_probability_residual_innovation_v2/PREDECLARATION.md"
LABEL_CONFIG = ROOT / "configs/intraday_probability_residual_innovation_v2_labels.json"
SCORER = ROOT / "scripts/research/score_intraday_probability_residual_innovation_v2.py"


class ScoredValidationError(RuntimeError):
    pass


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def canonical(value: Any) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")


def load_labels(config: dict[str, Any]) -> tuple[dict[tuple[str, str], float], Path]:
    root = ROOT / "data/raw/intraday_probability_residual_innovation_v2/acis_labels"
    manifest_path = root / "manifest.json"
    if not manifest_path.is_file():
        raise ScoredValidationError("fresh ACIS label manifest is absent")
    manifest = json.loads(manifest_path.read_text(encoding="ascii"))
    label_config = json.loads(LABEL_CONFIG.read_text(encoding="utf-8"))
    if (
        manifest.get("verdict") != "PASS"
        or manifest.get("market_authoritative") is not False
        or manifest.get("config_sha256") != sha256(LABEL_CONFIG)
        or manifest.get("collection_id") != label_config["collection_id"]
    ):
        raise ScoredValidationError("fresh label source/config identity mismatch")
    labels: dict[tuple[str, str], float] = {}
    for station in config["stations"]:
        path = root / "stations" / f"daily_max_{station}.csv"
        artifact = manifest["station_artifacts"][station]
        if sha256(path) != artifact["sha256"]:
            raise ScoredValidationError(f"{station} fresh label artifact hash mismatch")
        with path.open("r", encoding="ascii", newline="") as handle:
            for row in csv.DictReader(handle):
                if row["station"] != station:
                    raise ScoredValidationError("fresh label station substitution")
                if row["status"] == "valid":
                    labels[(station, row["date"])] = float(row["maxt"])
    return labels, manifest_path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    args = parser.parse_args()
    config = json.loads(args.config.read_text(encoding="utf-8"))
    report_root = ROOT / config["report_root"]
    pre_score_path = report_root / "PRE_SCORING_VALIDATION.json"
    if not pre_score_path.is_file():
        raise ScoredValidationError("pre-scoring validation artifact is absent")
    pre_score = json.loads(pre_score_path.read_text(encoding="ascii"))
    if pre_score.get("verdict") != "PASS":
        raise ScoredValidationError("pre-scoring validation is not PASS")
    live_hashes = {
        "config_sha256": sha256(args.config),
        "predeclaration_sha256": sha256(PREDECL),
        "label_config_sha256": sha256(LABEL_CONFIG),
        "scorer_program_sha256": sha256(SCORER),
        "scored_validator_program_sha256": sha256(Path(__file__).resolve()),
        "source_collection_sha256": sha256(report_root / "FRESH_SOURCE_COLLECTION.json"),
        "second_stage_model_sha256": sha256(report_root / "SECOND_STAGE_MODEL.json"),
        "historical_c0_reproduction_sha256": sha256(report_root / "HISTORICAL_C0_REPRODUCTION.json"),
        "fresh_label_blind_surface_manifest_sha256": sha256(report_root / "FRESH_LABEL_BLIND_SURFACE.json"),
    }
    for field, observed in live_hashes.items():
        if pre_score.get(field) != observed:
            raise ScoredValidationError(f"live pre-score-bound artifact changed: {field}")

    surface_manifest_path = report_root / "FRESH_LABEL_BLIND_SURFACE.json"
    surface_manifest = json.loads(surface_manifest_path.read_text(encoding="ascii"))
    surface_path = ROOT / surface_manifest["output"]["path"]
    if pre_score.get("fresh_label_blind_surface_sha256") != sha256(surface_path):
        raise ScoredValidationError("label-blind surface changed after pre-score")
    surface: dict[tuple[str, str], dict[str, str]] = {}
    with gzip.open(surface_path, "rt", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            key = (row["station"], row["event_local_date"])
            if key in surface:
                raise ScoredValidationError("duplicate label-blind station/date")
            surface[key] = row
    labels, label_manifest_path = load_labels(config)

    root = report_root / "fresh_scored_outputs"
    predictions = root / "fresh_scored_predictions.csv.gz"
    metrics_path = root / "metrics.json"
    manifest_path = root / "manifest.json"
    opened_path = root / "OPENED.json"
    for path in (opened_path, predictions, metrics_path, manifest_path):
        if not path.is_file():
            raise ScoredValidationError(f"missing fresh scored artifact {path.name}")
    metrics = json.loads(metrics_path.read_text(encoding="ascii"))
    manifest = json.loads(manifest_path.read_text(encoding="ascii"))
    if manifest.get("predictions_sha256") != sha256(predictions) or manifest.get("metrics_sha256") != sha256(metrics_path):
        raise ScoredValidationError("fresh scored manifest artifact hash mismatch")
    if manifest.get("pre_scoring_validation_sha256") != sha256(pre_score_path):
        raise ScoredValidationError("scored manifest pre-score identity mismatch")
    if manifest.get("single_open_marker_sha256") != sha256(opened_path):
        raise ScoredValidationError("single-open marker identity mismatch")
    if manifest.get("label_blind_surface_sha256") != sha256(surface_path):
        raise ScoredValidationError("scored manifest surface identity mismatch")
    if manifest.get("fresh_label_manifest_sha256") != sha256(label_manifest_path):
        raise ScoredValidationError("scored manifest label identity mismatch")
    if manifest.get("label_config_sha256") != sha256(LABEL_CONFIG):
        raise ScoredValidationError("scored manifest label config identity mismatch")
    if manifest.get("scorer_program_sha256") != sha256(SCORER):
        raise ScoredValidationError("scored manifest scorer identity mismatch")
    if manifest.get("scored_validator_program_sha256") != sha256(Path(__file__).resolve()):
        raise ScoredValidationError("scored manifest validator identity mismatch")
    if manifest.get("market_inputs_used") is not False or manifest.get("secondary_arms_promotion_eligible") is not False:
        raise ScoredValidationError("fresh scored scope guard changed")

    differences: dict[str, list[float]] = {station: [] for station in config["stations"]}
    arm_scores: dict[str, dict[str, list[float]]] = {
        station: {arm: [] for arm in ("c0", "h", "g", "hg")} for station in config["stations"]
    }
    seen = set()
    grid = np.arange(
        float(config["evaluation"]["grid_start_f"]),
        float(config["evaluation"]["grid_end_f"]) + 0.5 * float(config["evaluation"]["grid_step_f"]),
        float(config["evaluation"]["grid_step_f"]),
    )
    with gzip.open(predictions, "rt", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            key = (row["station"], row["event_local_date"])
            if key in seen:
                raise ScoredValidationError("duplicate scored station/date")
            seen.add(key)
            station = row["station"]
            if key not in surface or key not in labels:
                raise ScoredValidationError("scored key absent from frozen surface or fresh labels")
            frozen = surface[key]
            label = labels[key]
            if abs(float(row["label_max_temp_f"]) - label) > 1e-9:
                raise ScoredValidationError("stored fresh label differs from bound label source")
            scale = float(frozen["c0_scale_f"])
            target = v5.target_survival(np.asarray([label]), grid)[0]
            recomputed = {}
            for arm, field in (("c0", "c0_location_f"), ("h", "h_location_f"), ("g", "g_location_f"), ("hg", "hg_location_f")):
                if abs(float(row[field]) - float(frozen[field])) > 1e-9:
                    raise ScoredValidationError(f"scored {arm} location differs from label-blind surface")
                probability = v5.logistic(np.asarray([float(frozen[field])]), grid, scale)[0]
                recomputed[arm] = float(v5.crps_rows(target[None, :], probability[None, :])[0])
                if abs(recomputed[arm] - float(row[f"{arm}_crps"])) > 2e-9:
                    raise ScoredValidationError(f"stored {arm} CRPS does not independently reproduce")
            c0, h, g, hg = (recomputed[arm] for arm in ("c0", "h", "g", "hg"))
            delta = float(row["h_minus_c0_crps"])
            if abs((h - c0) - delta) > 2e-9:
                raise ScoredValidationError("stored H-C0 row contrast does not reproduce")
            differences[station].append(delta)
            for arm, value in (("c0", c0), ("h", h), ("g", g), ("hg", hg)):
                arm_scores[station][arm].append(value)

    if seen != set(surface):
        raise ScoredValidationError("scored station/date set differs from frozen label-blind surface")
    if int(metrics.get("scored_rows", -1)) != len(surface):
        raise ScoredValidationError("stored scored row count differs from frozen surface")

    seed = int(config["evaluation"]["bootstrap_seed"])
    count = int(config["evaluation"]["bootstrap_resamples"])
    station_metrics = {}
    for station in sorted(config["stations"]):
        values = differences[station]
        if not values:
            raise ScoredValidationError(f"no scored rows for {station}")
        station_seed = seed + int(hashlib.sha256(station.encode("ascii")).hexdigest()[:8], 16)
        ci = v5.bootstrap(values, station_seed, count)
        means = {arm: float(np.mean(rows)) for arm, rows in arm_scores[station].items()}
        station_metrics[station] = {
            "rows": len(values),
            "c0_crps": means["c0"],
            "h_crps": means["h"],
            "h_minus_c0_crps": float(np.mean(values)),
            "h_minus_c0_bootstrap_95pct_ci": ci,
            "secondary_g_minus_c0_crps": means["g"] - means["c0"],
            "secondary_hg_minus_c0_crps": means["hg"] - means["c0"],
        }
        stored = metrics["stations"][station]
        for field in ("c0_crps", "h_crps", "h_minus_c0_crps", "secondary_g_minus_c0_crps", "secondary_hg_minus_c0_crps"):
            if abs(float(stored[field]) - float(station_metrics[station][field])) > 2e-9:
                raise ScoredValidationError(f"stored station metric does not reproduce: {station}/{field}")
        if any(abs(float(a) - float(b)) > 2e-9 for a, b in zip(stored["h_minus_c0_bootstrap_95pct_ci"], ci)):
            raise ScoredValidationError(f"stored station CI does not reproduce: {station}")

    pooled = float(np.mean([station_metrics[s]["h_minus_c0_crps"] for s in sorted(station_metrics)]))
    pooled_ci = prior._bootstrap_pooled(differences, seed, count)
    improvements = sum(station_metrics[s]["h_minus_c0_crps"] < 0 for s in station_metrics)
    degradations = sum(station_metrics[s]["h_minus_c0_crps"] > 0 for s in station_metrics)
    no_bad = all(station_metrics[s]["h_minus_c0_bootstrap_95pct_ci"][0] <= 0 for s in station_metrics)
    advance = pooled_ci[1] < 0 and improvements >= int(config["evaluation"]["advance_minimum_station_improvements"]) and no_bad
    reject = pooled_ci[0] >= 0 or degradations >= int(config["evaluation"]["reject_minimum_station_degradations"])
    verdict = "ADVANCE_PRIMARY_H" if advance else ("REJECT_PRIMARY_H" if reject else "INCONCLUSIVE_PRIMARY_H")
    stored_primary = metrics["primary"]
    if abs(float(stored_primary["c1_minus_c0_equal_station_mean_crps"]) - pooled) > 2e-9:
        raise ScoredValidationError("stored pooled point estimate does not reproduce")
    if any(abs(float(a) - float(b)) > 2e-9 for a, b in zip(stored_primary["station_stratified_event_date_bootstrap_95pct_ci"], pooled_ci)):
        raise ScoredValidationError("stored pooled CI does not reproduce")
    if metrics["verdict"] != verdict or manifest["verdict"] != verdict:
        raise ScoredValidationError("stored frozen gate verdict does not reproduce")

    report = {
        "schema_version": 1,
        "experiment_id": config["experiment_id"],
        "verdict": "PASS",
        "gate_verdict": verdict,
        "prediction_rows": len(seen),
        "predictions_sha256": sha256(predictions),
        "metrics_sha256": sha256(metrics_path),
        "manifest_sha256": sha256(manifest_path),
        "recomputed_primary_pooled_delta_crps": pooled,
        "recomputed_primary_pooled_bootstrap_95pct_ci": pooled_ci,
        "recomputed_station_point_improvements": improvements,
        "recomputed_station_point_degradations": degradations,
        "checks": [
            "unique scored station/date rows",
            "exact scored key set equals frozen label-blind surface",
            "fresh labels independently reloaded from hash-bound ACIS artifacts",
            "C0/H/G/HG CRPS independently recomputed from labels, frozen locations, and frozen scale",
            "stored row CRPS contrasts",
            "station means and bootstrap intervals",
            "equal-station pooled contrast and station-stratified bootstrap",
            "frozen advance/reject/inconclusive gate",
            "secondary arms remain non-promotable",
        ],
    }
    output = root / "validation.json"
    temporary = output.with_suffix(".json.tmp")
    temporary.write_bytes(canonical(report))
    os.replace(temporary, output)
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
