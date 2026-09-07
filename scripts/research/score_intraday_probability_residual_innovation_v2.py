"""Single-open scorer for the fresh July-August residual-innovation V2 block."""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
import json
import math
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
LABEL_CONFIG = ROOT / "configs/intraday_probability_residual_innovation_v2_labels.json"
PREDECL = ROOT / "reports/research/intraday_probability_residual_innovation_v2/PREDECLARATION.md"
SCORED_VALIDATOR = ROOT / "scripts/research/validate_intraday_probability_residual_innovation_v2_scored.py"


class FreshScoreError(RuntimeError):
    pass


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def canonical(value: Any) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")


def write_csv_gz(path: Path, rows: list[dict[str, Any]], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("wb") as raw:
        with gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as compressed:
            with io.TextIOWrapper(compressed, encoding="utf-8", newline="") as text:
                writer = csv.DictWriter(text, fieldnames=fields, lineterminator="\n")
                writer.writeheader()
                writer.writerows(rows)
    os.replace(temporary, path)


def load_labels(config: dict[str, Any]) -> tuple[dict[tuple[str, str], float], dict[str, Any]]:
    root = ROOT / "data/raw/intraday_probability_residual_innovation_v2/acis_labels"
    manifest_path = root / "manifest.json"
    if not manifest_path.is_file():
        raise FreshScoreError("fresh ACIS label manifest is absent")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    label_config = json.loads(LABEL_CONFIG.read_text(encoding="utf-8"))
    if manifest.get("verdict") != "PASS" or manifest.get("market_authoritative") is not False:
        raise FreshScoreError("fresh ACIS label collection is not PASS/non-authoritative")
    if manifest.get("config_sha256") != sha256(LABEL_CONFIG):
        raise FreshScoreError("fresh ACIS label manifest is not bound to the frozen label config")
    if manifest.get("collection_id") != label_config["collection_id"]:
        raise FreshScoreError("fresh ACIS label collection identity changed")
    if int(manifest.get("expected_station_dates", -1)) != int(label_config["expected_station_dates"]):
        raise FreshScoreError("fresh ACIS label universe size changed")
    if manifest.get("date_start") != config["confirmation"]["local_date_start"] or manifest.get("date_end") != config["confirmation"]["local_date_end"]:
        raise FreshScoreError("fresh label date bounds differ from frozen confirmation")
    labels = {}
    for station in config["stations"]:
        path = root / "stations" / f"daily_max_{station}.csv"
        artifact = manifest["station_artifacts"][station]
        if sha256(path) != artifact["sha256"]:
            raise FreshScoreError(f"{station} label artifact identity mismatch")
        with path.open("r", encoding="ascii", newline="") as handle:
            for row in csv.DictReader(handle):
                if row["station"] != station:
                    raise FreshScoreError("label station substitution")
                if row["status"] != "valid":
                    continue
                value = float(row["maxt"])
                if not math.isfinite(value):
                    raise FreshScoreError("nonfinite valid ACIS label")
                labels[(station, row["date"])] = value
    return labels, {
        "manifest_path": manifest_path.relative_to(ROOT).as_posix(),
        "manifest_sha256": sha256(manifest_path),
        "valid_station_dates": manifest["valid_station_dates"],
        "missing_station_dates": manifest["missing_station_dates"],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--open-fresh-confirmation", action="store_true")
    args = parser.parse_args()
    if not args.open_fresh_confirmation:
        raise FreshScoreError("fresh confirmation open flag was not supplied")
    config = json.loads(args.config.read_text(encoding="utf-8"))
    report_root = ROOT / config["report_root"]
    validation_path = report_root / "PRE_SCORING_VALIDATION.json"
    if not validation_path.is_file():
        raise FreshScoreError("pre-scoring validation artifact is absent")
    validation = json.loads(validation_path.read_text(encoding="ascii"))
    if validation.get("verdict") != "PASS" or validation.get("fresh_labels_read") is not False:
        raise FreshScoreError("pre-scoring validation is not a label-blind PASS")
    if validation.get("config_sha256") != sha256(args.config):
        raise FreshScoreError("experiment config changed after pre-score validation")
    if validation.get("predeclaration_sha256") != sha256(PREDECL):
        raise FreshScoreError("predeclaration changed after pre-score validation")
    if validation.get("label_config_sha256") != sha256(LABEL_CONFIG):
        raise FreshScoreError("fresh label config changed after pre-score validation")
    if validation.get("scorer_program_sha256") != sha256(Path(__file__).resolve()):
        raise FreshScoreError("scorer program changed after pre-score validation")
    if validation.get("scored_validator_program_sha256") != sha256(SCORED_VALIDATOR):
        raise FreshScoreError("scored-result validator changed after pre-score validation")

    source_path = report_root / "FRESH_SOURCE_COLLECTION.json"
    second_path = report_root / "SECOND_STAGE_MODEL.json"
    historical_c0_path = report_root / "HISTORICAL_C0_REPRODUCTION.json"
    if validation.get("source_collection_sha256") != sha256(source_path):
        raise FreshScoreError("fresh source collection changed after pre-score validation")
    if validation.get("second_stage_model_sha256") != sha256(second_path):
        raise FreshScoreError("second-stage model changed after pre-score validation")
    if validation.get("historical_c0_reproduction_sha256") != sha256(historical_c0_path):
        raise FreshScoreError("historical C0 reproduction changed after pre-score validation")

    surface_manifest_path = report_root / "FRESH_LABEL_BLIND_SURFACE.json"
    if validation.get("fresh_label_blind_surface_manifest_sha256") != sha256(surface_manifest_path):
        raise FreshScoreError("label-blind surface manifest changed after pre-score validation")
    surface_manifest = json.loads(surface_manifest_path.read_text(encoding="ascii"))
    surface_path = ROOT / surface_manifest["output"]["path"]
    if sha256(surface_path) != surface_manifest["output"]["sha256"]:
        raise FreshScoreError("label-blind prediction surface identity mismatch")
    if validation.get("fresh_label_blind_surface_sha256") != sha256(surface_path):
        raise FreshScoreError("label-blind prediction surface changed after pre-score validation")
    output_root = report_root / "fresh_scored_outputs"
    if output_root.exists() and any(output_root.iterdir()):
        raise FreshScoreError("fresh scored output directory is non-empty; scorer is single-open")
    output_root.mkdir(parents=True, exist_ok=True)
    opened_path = output_root / "OPENED.json"
    opened_path.write_bytes(canonical({
        "schema_version": 1,
        "experiment_id": config["experiment_id"],
        "single_open_started": True,
        "pre_scoring_validation_sha256": sha256(validation_path),
        "label_blind_surface_sha256": sha256(surface_path),
        "label_config_sha256": sha256(LABEL_CONFIG),
        "scorer_program_sha256": sha256(Path(__file__).resolve()),
    }))
    # From this line onward the single-open is consumed even if label validation
    # or scoring fails.  The marker deliberately prevents a post-outcome rerun.
    labels, label_evidence = load_labels(config)
    grid = np.arange(
        float(config["evaluation"]["grid_start_f"]),
        float(config["evaluation"]["grid_end_f"]) + 0.5 * float(config["evaluation"]["grid_step_f"]),
        float(config["evaluation"]["grid_step_f"]),
    )
    score_rows = []
    station_differences: dict[str, list[float]] = {station: [] for station in config["stations"]}
    station_arm_scores: dict[str, dict[str, list[float]]] = {
        station: {arm: [] for arm in ("c0", "h", "g", "hg")} for station in config["stations"]
    }
    missing_label_surface_rows = 0
    with gzip.open(surface_path, "rt", encoding="utf-8", newline="") as handle:
        for raw in csv.DictReader(handle):
            key = (raw["station"], raw["event_local_date"])
            if key not in labels:
                missing_label_surface_rows += 1
                continue
            label = labels[key]
            scale = float(raw["c0_scale_f"])
            target = v5.target_survival(np.asarray([label]), grid)[0]
            arm_scores = {}
            for arm, location_field in (
                ("c0", "c0_location_f"),
                ("h", "h_location_f"),
                ("g", "g_location_f"),
                ("hg", "hg_location_f"),
            ):
                location = float(raw[location_field])
                probability = v5.logistic(np.asarray([location]), grid, scale)[0]
                crps = float(v5.crps_rows(target[None, :], probability[None, :])[0])
                arm_scores[arm] = crps
                station_arm_scores[raw["station"]][arm].append(crps)
            difference = arm_scores["h"] - arm_scores["c0"]
            station_differences[raw["station"]].append(difference)
            score_rows.append({
                "station": raw["station"],
                "event_local_date": raw["event_local_date"],
                "decision_time_utc": raw["decision_time_utc"],
                "label_max_temp_f": f"{label:.6f}",
                "c0_location_f": raw["c0_location_f"],
                "h_location_f": raw["h_location_f"],
                "g_location_f": raw["g_location_f"],
                "hg_location_f": raw["hg_location_f"],
                "hrrr_innovation_f": raw["hrrr_innovation_f"],
                "gfs_innovation_f": raw["gfs_innovation_f"],
                "c0_crps": f"{arm_scores['c0']:.10f}",
                "h_crps": f"{arm_scores['h']:.10f}",
                "g_crps": f"{arm_scores['g']:.10f}",
                "hg_crps": f"{arm_scores['hg']:.10f}",
                "h_minus_c0_crps": f"{difference:.10f}",
            })

    if missing_label_surface_rows:
        raise FreshScoreError(
            f"fresh confirmation incomplete: {missing_label_surface_rows} pre-frozen surface rows lack valid ACIS labels"
        )
    bootstrap_n = int(config["evaluation"]["bootstrap_resamples"])
    seed = int(config["evaluation"]["bootstrap_seed"])
    station_metrics = {}
    for station in sorted(config["stations"]):
        differences = station_differences[station]
        if not differences:
            raise FreshScoreError(f"no scored fresh rows for {station}")
        station_seed = seed + int(hashlib.sha256(station.encode("ascii")).hexdigest()[:8], 16)
        ci = v5.bootstrap(differences, station_seed, bootstrap_n)
        means = {arm: float(np.mean(values)) for arm, values in station_arm_scores[station].items()}
        station_metrics[station] = {
            "rows": len(differences),
            "c0_crps": means["c0"],
            "h_crps": means["h"],
            "h_minus_c0_crps": float(np.mean(differences)),
            "h_minus_c0_bootstrap_95pct_ci": ci,
            "h_point_improves": float(np.mean(differences)) < 0,
            "secondary_g_minus_c0_crps": means["g"] - means["c0"],
            "secondary_hg_minus_c0_crps": means["hg"] - means["c0"],
        }

    pooled = float(np.mean([station_metrics[s]["h_minus_c0_crps"] for s in sorted(station_metrics)]))
    pooled_ci = prior._bootstrap_pooled(station_differences, seed, bootstrap_n)
    improvements = sum(station_metrics[s]["h_minus_c0_crps"] < 0 for s in station_metrics)
    degradations = sum(station_metrics[s]["h_minus_c0_crps"] > 0 for s in station_metrics)
    no_bad_station = all(station_metrics[s]["h_minus_c0_bootstrap_95pct_ci"][0] <= 0 for s in station_metrics)
    advance = (
        pooled_ci[1] < 0
        and improvements >= int(config["evaluation"]["advance_minimum_station_improvements"])
        and no_bad_station
    )
    reject = (
        pooled_ci[0] >= 0
        or degradations >= int(config["evaluation"]["reject_minimum_station_degradations"])
    )
    verdict = "ADVANCE_PRIMARY_H" if advance else ("REJECT_PRIMARY_H" if reject else "INCONCLUSIVE_PRIMARY_H")
    secondary_g = float(np.mean([
        station_metrics[s]["secondary_g_minus_c0_crps"] for s in station_metrics
    ]))
    secondary_hg = float(np.mean([
        station_metrics[s]["secondary_hg_minus_c0_crps"] for s in station_metrics
    ]))
    metrics = {
        "schema_version": 1,
        "experiment_id": config["experiment_id"],
        "verdict": verdict,
        "primary": {
            "arm": "H_HRRR_innovation_only",
            "c1_minus_c0_equal_station_mean_crps": pooled,
            "station_stratified_event_date_bootstrap_95pct_ci": pooled_ci,
            "station_point_improvements": improvements,
            "station_point_degradations": degradations,
            "no_station_ci_entirely_above_zero": no_bad_station,
        },
        "secondary_non_promotable": {
            "gfs_only_equal_station_mean_delta_crps": secondary_g,
            "hrrr_plus_gfs_equal_station_mean_delta_crps": secondary_hg,
        },
        "stations": station_metrics,
        "scored_rows": len(score_rows),
        "surface_rows_missing_valid_label": missing_label_surface_rows,
        "label_evidence": label_evidence,
    }
    predictions_path = output_root / "fresh_scored_predictions.csv.gz"
    fields = list(score_rows[0].keys())
    write_csv_gz(predictions_path, score_rows, fields)
    metrics_path = output_root / "metrics.json"
    metrics_path.write_bytes(canonical(metrics))
    manifest = {
        "schema_version": 1,
        "experiment_id": config["experiment_id"],
        "single_open_supplied": True,
        "pre_scoring_validation_sha256": sha256(validation_path),
        "single_open_marker_sha256": sha256(opened_path),
        "scorer_program_sha256": sha256(Path(__file__).resolve()),
        "scored_validator_program_sha256": sha256(SCORED_VALIDATOR),
        "label_config_sha256": sha256(LABEL_CONFIG),
        "label_blind_surface_sha256": sha256(surface_path),
        "fresh_label_manifest_sha256": label_evidence["manifest_sha256"],
        "predictions_sha256": sha256(predictions_path),
        "metrics_sha256": sha256(metrics_path),
        "verdict": verdict,
        "market_inputs_used": False,
        "secondary_arms_promotion_eligible": False,
    }
    (output_root / "manifest.json").write_bytes(canonical(manifest))
    print(json.dumps(metrics, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
