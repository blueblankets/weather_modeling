"""Frozen OOS calibration screen for an HRRR cycle-revision center adjustment."""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import importlib.util
import json
import math
import subprocess
import tempfile
from collections import defaultdict
from pathlib import Path

import numpy as np


ROOT = Path(__file__).resolve().parents[2]
EXP = "r1_hrrr_cycle_revision_center_v1"
EXP_ROOT = ROOT / "reports/research" / EXP
PREDECL = EXP_ROOT / "PREDECLARATION.json"
CFG = ROOT / "reports/research/full_history_feature_mechanisms_v1/config.json"
BASE_EVALUATOR = ROOT / "scripts/research/evaluate_full_history_c1_baseline_v1.py"
BASE_CONFIG = ROOT / "reports/research/full_history_c1_baseline_v1/config.json"
STAGE1_ROOT = Path(r"C:\Users\foodg\OneDrive\Documents\Kalshi_projects\prediction_markets\weather_markets\data\processed\full_history_causal_training_panel_v1")
LAV_SOURCE_COMMIT = "b9ccf78fa2fded18f93a5b52b5745b8fbee17ed8"
LAV_FEATURE_PATH = "reports/research/lav_native_feature_integration_v1/features.csv.gz"
LAV_FOLDS_PATH = "reports/research/lav_native_feature_integration_v1/folds.json"
FEATURE = "hrrr_remaining_max_cycle_revision_f"
FEATURE_FILE = EXP_ROOT / "inputs/HRRR_CYCLE_REVISION.csv.gz"
FEATURE_MANIFEST = EXP_ROOT / "inputs/HRRR_CYCLE_REVISION.MANIFEST.json"
FEATURE_MATERIALIZER = ROOT / "scripts/research/materialize_r1_hrrr_cycle_revision_center_v1.py"
B_PREDICTIONS = ROOT / "reports/research/full_history_feature_mechanisms_v1/scored/B/predictions.csv.gz"
B_FOLDS = ROOT / "reports/research/full_history_feature_mechanisms_v1/scored/B/folds.json"
B_METRICS = ROOT / "reports/research/full_history_feature_mechanisms_v1/scored/B/metrics.json"
B_MANIFEST = ROOT / "reports/research/full_history_feature_mechanisms_v1/scored/B/manifest.json"
BASELINE_FOLDS = ROOT / "reports/research/full_history_c1_baseline_v1/scored/folds.json"


class ScoreError(RuntimeError):
    pass


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def load_module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return module


def committed_blob(commit: str, relpath: str, expected_bytes: int, expected_sha256: str) -> bytes:
    payload = subprocess.run(
        ["git", "show", f"{commit}:{relpath}"], cwd=ROOT,
        check=True, capture_output=True,
    ).stdout
    if len(payload) != int(expected_bytes) or hashlib.sha256(payload).hexdigest() != expected_sha256:
        raise ScoreError(f"pinned Git source identity mismatch: {relpath}")
    return payload


def verify(path: Path, byte_count: int, digest: str) -> None:
    if not path.is_file() or path.stat().st_size != int(byte_count) or sha(path) != digest:
        raise ScoreError(f"frozen artifact identity mismatch: {path}")


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json_lf(path: Path, value: dict) -> None:
    with path.open("w", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, sort_keys=True, separators=(",", ":"))
        stream.write("\n")


def frozen_inputs() -> tuple[dict, list[dict], dict, dict, dict]:
    protocol = read_json(PREDECL)
    if protocol.get("status") != "FROZEN_BEFORE_SCORING":
        raise ScoreError("the predeclaration is not frozen")
    accepted_source = protocol.get("accepted_key_source", {})
    if accepted_source.get("commit") != LAV_SOURCE_COMMIT:
        raise ScoreError("accepted-key source commit differs from the frozen protocol")
    for item in accepted_source.get("artifacts", []):
        committed_blob(LAV_SOURCE_COMMIT, item["path"], item["bytes"], item["sha256"])
    verify(Path(__file__), protocol["scorer"]["bytes"], protocol["scorer"]["sha256"])
    verify(FEATURE_FILE, protocol["feature_sidecar"]["bytes"], protocol["feature_sidecar"]["sha256"])
    verify(FEATURE_MANIFEST, protocol["feature_manifest"]["bytes"], protocol["feature_manifest"]["sha256"])
    verify(FEATURE_MATERIALIZER, protocol["feature_materializer"]["bytes"], protocol["feature_materializer"]["sha256"])
    verify(B_PREDICTIONS, protocol["parent_b_predictions"]["bytes"], protocol["parent_b_predictions"]["sha256"])
    verify(B_FOLDS, protocol["parent_b_folds"]["bytes"], protocol["parent_b_folds"]["sha256"])
    verify(B_METRICS, protocol["parent_b_metrics"]["bytes"], protocol["parent_b_metrics"]["sha256"])
    verify(B_MANIFEST, protocol["parent_b_manifest"]["bytes"], protocol["parent_b_manifest"]["sha256"])
    verify(BASELINE_FOLDS, protocol["fold_partition"]["bytes"], protocol["fold_partition"]["sha256"])
    verify(CFG, protocol["family_config"]["bytes"], protocol["family_config"]["sha256"])
    verify(BASE_EVALUATOR, protocol["baseline_evaluator"]["bytes"], protocol["baseline_evaluator"]["sha256"])
    verify(BASE_CONFIG, protocol["baseline_config"]["bytes"], protocol["baseline_config"]["sha256"])
    panel_manifest = STAGE1_ROOT / "PANEL_MANIFEST.json"
    verify(panel_manifest, protocol["stage1_panel"]["manifest_bytes"], protocol["stage1_panel"]["manifest_sha256"])
    if str(STAGE1_ROOT) != protocol["stage1_panel"]["root"]:
        raise ScoreError("Stage-1 panel root differs from the frozen protocol")
    feature_manifest = read_json(FEATURE_MANIFEST)
    feature_output = feature_manifest.get("output", {})
    if (feature_output.get("sha256") != protocol["feature_sidecar"]["sha256"]
            or int(feature_output.get("bytes", -1)) != int(protocol["feature_sidecar"]["bytes"])
            or int(feature_output.get("rows", -1)) != int(protocol["feature_sidecar"]["rows"])):
        raise ScoreError("feature manifest does not bind the declared sidecar")
    if feature_manifest.get("labels_or_outcomes_read") is not False or feature_manifest.get("market_or_payout_data_read") is not False:
        raise ScoreError("feature materialization violated its outcome-free contract")
    with gzip.open(FEATURE_FILE, "rt", encoding="utf-8", newline="") as stream:
        features: dict[tuple[str, str, str], float | None] = {}
        for row in csv.DictReader(stream):
            key = (row["station"], row["event_local_date"], row["decision_time_utc"])
            if key in features:
                raise ScoreError(f"duplicate feature key: {key}")
            value = row.get(FEATURE, "").strip()
            features[key] = float(value) if value else None
    if len(features) != int(protocol["feature_sidecar"]["rows"]):
        raise ScoreError("feature sidecar row count mismatch")
    with gzip.open(B_PREDICTIONS, "rt", encoding="utf-8", newline="") as stream:
        predictions = list(csv.DictReader(stream))
    if len(predictions) != int(protocol["parent_b_predictions"]["rows"]):
        raise ScoreError("frozen B prediction row count mismatch")
    fold_list = read_json(BASELINE_FOLDS)
    b_fold_list = read_json(B_FOLDS)
    if len(fold_list) != 28 or len(b_fold_list) != len(fold_list):
        raise ScoreError("expected the frozen 28-fold B test partition")
    b_manifest = read_json(B_MANIFEST)
    pred_binding = b_manifest.get("artifacts", {}).get("predictions", {})
    if (pred_binding.get("sha256") != protocol["parent_b_predictions"]["sha256"]
            or int(pred_binding.get("rows", -1)) != int(protocol["parent_b_predictions"]["rows"])):
        raise ScoreError("family-B manifest does not bind its frozen predictions")
    b_metrics = read_json(B_METRICS)
    if int(b_metrics.get("decisions", -1)) != int(protocol["parent_test_rows"]):
        raise ScoreError("family-B metrics test row count mismatch")
    prediction_map = {}
    for row in predictions:
        key = (row["station"], row["event_local_date"], row["decision_time_utc"])
        if key in prediction_map:
            raise ScoreError(f"duplicate frozen B prediction key: {key}")
        prediction_map[key] = row
    if len(prediction_map) != 42657:
        raise ScoreError("frozen B prediction key count drift")
    if not set(prediction_map).issubset(features):
        raise ScoreError("a frozen B prediction key is absent from the feature sidecar")
    return protocol, fold_list, prediction_map, features, feature_manifest


def fold_coverage(folds: list[dict], predictions: dict, features: dict) -> list[dict]:
    by_station_date: dict[tuple[str, str], list[tuple[tuple[str, str, str], dict]]] = defaultdict(list)
    for key, row in predictions.items():
        by_station_date[(key[0], key[1])].append((key, row))
    ordered: dict[tuple[str, int], dict] = {}
    fold_position = {}
    for station in sorted({f["station"] for f in folds}):
        station_folds = sorted((f for f in folds if f["station"] == station), key=lambda f: min(f["test_dates"]))
        for idx, f in enumerate(station_folds):
            ordered[(station, int(f["fold_id"]))] = f
            fold_position[(station, int(f["fold_id"]))] = idx
    reports = []
    total_test = 0
    for f in folds:
        station, fold_id = f["station"], int(f["fold_id"])
        test_dates = set(f["test_dates"])
        cal_dates = set(f["calibration_dates"])
        test = [r for (s, d, _), r in predictions.items() if s == station and d in test_dates and int(r["fold_id"]) == fold_id]
        if len(test) != int(f["test_rows"]):
            raise ScoreError(f"test rows do not match frozen fold for {station} fold {fold_id}")
        all_test_for_fold = [r for r in predictions.values() if r["station"] == station and int(r["fold_id"]) == fold_id]
        if len(all_test_for_fold) != int(f["test_rows"]):
            raise ScoreError(f"unexpected B predictions outside test date list for {station} fold {fold_id}")
        calibration_rows = []
        for date in sorted(cal_dates):
            for key, row in by_station_date.get((station, date), []):
                if features[key] is None:
                    continue
                owner = ordered.get((station, int(row["fold_id"])))
                if owner is None or fold_position[(station, int(row["fold_id"]))] >= fold_position[(station, fold_id)]:
                    continue
                if max(owner["test_dates"]) >= min(f["test_dates"]):
                    continue
                calibration_rows.append((key, row))
        calibration_dates = {key[1] for key, _ in calibration_rows}
        eligible_test = sum(features[(station, r["event_local_date"], r["decision_time_utc"])] is not None for r in test)
        total_test += len(test)
        reports.append({
            "station": station,
            "fold_id": fold_id,
            "test_rows": len(test),
            "test_feature_rows": eligible_test,
            "test_fallback_rows": len(test) - eligible_test,
            "calibration_candidate_rows": len(calibration_rows),
            "calibration_candidate_dates": len(calibration_dates),
            "correction_fit_available": len(calibration_dates) >= 15,
            "calibration_dates": sorted(calibration_dates),
        })
    if total_test != 42657:
        raise ScoreError("total frozen B test rows drifted")
    return reports


def preflight() -> dict:
    protocol, folds, predictions, features, manifest = frozen_inputs()
    coverage = fold_coverage(folds, predictions, features)
    result = {
        "status": "PREFLIGHT_PASS_NO_OUTCOME_SCORING",
        "experiment_id": EXP,
        "scoring_performed": False,
        "labels_or_outcomes_used": False,
        "market_or_payout_data_used": False,
        "feature_manifest_sha256": sha(FEATURE_MANIFEST),
        "parent_b_predictions_sha256": sha(B_PREDICTIONS),
        "fold_count": len(folds),
        "test_rows": sum(row["test_rows"] for row in coverage),
        "test_feature_rows": sum(row["test_feature_rows"] for row in coverage),
        "test_fallback_rows": sum(row["test_fallback_rows"] for row in coverage),
        "folds": coverage,
        "feature_coverage": manifest["feature_coverage"]["overall"],
    }
    return result


def station_date_means(rows: list[dict], field: str) -> dict[str, dict[str, float]]:
    grouped: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    for row in rows:
        grouped[row["station"]][row["event_local_date"]].append(float(row[field]))
    return {s: {d: float(np.mean(v)) for d, v in ds.items()} for s, ds in grouped.items()}


def equal_station_date(rows: list[dict], field: str) -> float:
    grouped = station_date_means(rows, field)
    return float(np.mean([np.mean(list(ds.values())) for ds in grouped.values()]))


def bootstrap(rows: list[dict], field: str, seed: int, count: int, level: float = .95) -> list[float]:
    grouped = station_date_means(rows, field)
    arrays = [np.asarray(list(grouped[s].values()), dtype=float) for s in sorted(grouped)]
    rng = np.random.default_rng(seed)
    samples = np.empty(count, dtype=float)
    for i in range(count):
        samples[i] = np.mean([np.mean(a[rng.integers(0, len(a), len(a))]) for a in arrays])
    alpha = 1.0 - level
    return [float(v) for v in np.quantile(samples, [alpha / 2, 1 - alpha / 2])]


def station_bootstrap(rows: list[dict], station: str, seed: int, count: int) -> list[float]:
    daily = station_date_means([r for r in rows if r["station"] == station], "candidate_minus_parent_crps_degf")[station]
    values = np.asarray(list(daily.values()), dtype=float)
    station_seed = seed + int(hashlib.sha256(station.encode()).hexdigest()[:8], 16)
    rng = np.random.default_rng(station_seed)
    sampled = values[rng.integers(0, len(values), size=(count, len(values)))].mean(axis=1)
    return [float(v) for v in np.quantile(sampled, [.025, .975])]


def score() -> dict:
    protocol, folds, prediction_map, features, _ = frozen_inputs()
    base = load_module(BASE_EVALUATOR, "r1_frozen_c1_parent")
    base_config = base.load_config(BASE_CONFIG)
    accepted = base_config["accepted_primary_lag"]
    feature_blob = committed_blob(LAV_SOURCE_COMMIT, LAV_FEATURE_PATH, accepted["features_bytes"], accepted["features_sha256"])
    folds_blob = committed_blob(LAV_SOURCE_COMMIT, LAV_FOLDS_PATH, accepted["folds_bytes"], accepted["folds_sha256"])
    with tempfile.TemporaryDirectory(prefix="r1_lav_contract_", dir=EXP_ROOT) as temp_dir:
        temp_root = Path(temp_dir)
        feature_file = temp_root / "features.csv.gz"
        folds_file = temp_root / "folds.json"
        feature_file.write_bytes(feature_blob)
        folds_file.write_bytes(folds_blob)
        accepted["features_path"] = str(feature_file)
        accepted["folds_path"] = str(folds_file)
        accepted_keys, _ = base.accepted_contract(base_config)
    base_config["stage1"]["root"] = str(STAGE1_ROOT)
    by_station, _ = base.load_stage1(base_config, accepted_keys)
    v5 = base.V5
    row_map = {}
    for station, station_rows in by_station.items():
        for row in station_rows:
            key = (station, row["date"], row["time"])
            if key in row_map:
                raise ScoreError(f"duplicate canonical Stage-1 key: {key}")
            row_map[key] = row
    fold_reports = fold_coverage(folds, prediction_map, features)
    bootstrap_seed = int(protocol["evaluation"]["bootstrap_seed"])
    bootstrap_count = int(protocol["evaluation"]["bootstrap_resamples"])
    alpha = float(protocol["correction"]["ridge_alpha_date_units"])
    min_dates = int(protocol["correction"]["minimum_calibration_dates"])
    output = []
    model_rows = []
    for f in folds:
        station, fold_id = f["station"], int(f["fold_id"])
        dates = set(f["test_dates"])
        station_rows = by_station[station]
        test_rows = [r for r in station_rows if r["date"] in dates]
        if len(test_rows) != int(f["test_rows"]):
            raise ScoreError(f"canonical test row count drift: {station} fold {fold_id}")
        cal_dates = set(f["calibration_dates"])
        x_by_date: dict[str, list[float]] = defaultdict(list)
        y_by_date: dict[str, list[float]] = defaultdict(list)
        for date in sorted(cal_dates):
            for key, pred in ((k, p) for k, p in prediction_map.items() if k[0] == station and k[1] == date):
                owner_fold = int(pred["fold_id"])
                origin = next((z for z in folds if z["station"] == station and int(z["fold_id"]) == owner_fold), None)
                if origin is None or max(origin["test_dates"]) >= min(f["test_dates"]):
                    continue
                x = features[key]
                if x is None:
                    continue
                y = float(pred["label_max_temp_f"]) - float(pred["candidate_location_f"])
                x_by_date[date].append(float(x))
                y_by_date[date].append(y)
        eligible_dates = sorted(set(x_by_date) & set(y_by_date))
        slope = 0.0
        fit = len(eligible_dates) >= min_dates
        if fit:
            numerator = sum(float(np.mean(np.asarray(x_by_date[d]) * np.asarray(y_by_date[d]))) for d in eligible_dates)
            denominator = sum(float(np.mean(np.asarray(x_by_date[d]) ** 2)) for d in eligible_dates) + alpha
            slope = numerator / denominator if denominator > 0 else 0.0
        n_test_feature = 0
        for row in test_rows:
            key = (station, row["date"], row["time"])
            if key not in prediction_map or key not in features:
                raise ScoreError(f"test prediction/feature missing for canonical key {key}")
            pred = prediction_map[key]
            x = features[key]
            delta = 0.0 if (x is None or not fit) else .5 * float(np.clip(slope * float(x), -2.0, 2.0))
            if x is not None and fit:
                n_test_feature += 1
            loc = max(float(row["maximum"]), float(pred["candidate_location_f"]) + delta)
            label = float(row["label"])
            if abs(label - float(pred["label_max_temp_f"])) > 1e-8:
                raise ScoreError(f"frozen B label mismatch for {key}")
            scale = float(pred["candidate_scale_f"])
            grid = np.arange(40.0, 110.0 + .5, 1.0)
            prob = v5.logistic(np.asarray([loc]), grid, scale)
            target = v5.target_survival(np.asarray([label]), grid)
            candidate_crps = float(v5.crps_rows(target, prob)[0])
            parent_crps = float(pred["candidate_crps_degf"])
            output.append({
                "station": station,
                "fold_id": fold_id,
                "event_local_date": row["date"],
                "decision_time_utc": row["time"],
                "local_time": pred["local_time"],
                "label_max_temp_f": label,
                "baseline_location_f": float(pred["candidate_location_f"]),
                "candidate_location_f": loc,
                "baseline_scale_f": scale,
                "candidate_scale_f": scale,
                "baseline_crps_degf": parent_crps,
                "candidate_crps_degf": candidate_crps,
                "candidate_minus_parent_crps_degf": candidate_crps - parent_crps,
                "baseline_abs_error_degf": abs(float(pred["candidate_location_f"]) - label),
                "candidate_abs_error_degf": abs(loc - label),
                "feature_revision_f": "" if x is None else float(x),
                "correction_f": delta,
                "calibration_slope": slope if fit else "",
                "calibration_date_count": len(eligible_dates),
                "baseline_survival_bias": float(pred["candidate_survival_bias"]),
                "candidate_survival_bias": float(np.mean(prob - target)),
            })
        model_rows.append({
            "station": station,
            "fold_id": fold_id,
            "calibration_feature_rows": sum(len(v) for v in x_by_date.values()),
            "calibration_feature_dates": len(eligible_dates),
            "correction_fit_available": fit,
            "slope": slope if fit else None,
            "test_rows": len(test_rows),
            "test_rows_corrected": n_test_feature,
            "test_rows_exact_fallback": len(test_rows) - n_test_feature,
        })
    if len(output) != 42657:
        raise ScoreError("candidate output does not preserve the exact frozen B test population")
    diff = "candidate_minus_parent_crps_degf"
    primary = equal_station_date(output, diff)
    ci = bootstrap(output, diff, bootstrap_seed, bootstrap_count)
    metrics = {
        "schema_version": 1,
        "experiment_id": EXP,
        "status": "SCORED_FROZEN_WEATHER_ONLY_COMPARISON",
        "verdict": "NO_ADVANCE",
        "decisions": len(output),
        "baseline_b_equal_station_mean_date_crps_degf": equal_station_date(output, "baseline_crps_degf"),
        "candidate_equal_station_mean_date_crps_degf": equal_station_date(output, "candidate_crps_degf"),
        "candidate_minus_baseline_b_equal_station_mean_date_crps_degf": primary,
        "station_stratified_date_bootstrap_95pct_ci": ci,
        "advance_gate": {},
        "fold_corrections": model_rows,
        "test_feature_rows_corrected": sum(r["test_rows_corrected"] for r in model_rows),
        "test_rows_exact_fallback": sum(r["test_rows_exact_fallback"] for r in model_rows),
        "stations": {},
        "by_local_time": {},
        "limitations": [
            "V6 HRRR historical availability is based on an uncertified configured 45-minute delay.",
            "Weather target is the existing ACIS proxy label; this is not a settlement-certified or market-edge result.",
        ],
    }
    for station in sorted({r["station"] for r in output}):
        rows = [r for r in output if r["station"] == station]
        metrics["stations"][station] = {
            "decisions": len(rows),
            "station_date_mean_crps_difference_degf": equal_station_date(rows, diff),
            "date_bootstrap_95pct_ci": station_bootstrap(output, station, bootstrap_seed, bootstrap_count),
            "mae_baseline_b_degf": float(np.mean([r["baseline_abs_error_degf"] for r in rows])),
            "mae_candidate_degf": float(np.mean([r["candidate_abs_error_degf"] for r in rows])),
        }
    for local_time in sorted({r["local_time"] for r in output}):
        rows = [r for r in output if r["local_time"] == local_time]
        metrics["by_local_time"][local_time] = {
            "decisions": len(rows),
            "mean_candidate_minus_baseline_b_crps_degf": float(np.mean([r[diff] for r in rows])),
        }
    station_improvements = sum(v["station_date_mean_crps_difference_degf"] < 0 for v in metrics["stations"].values())
    no_clear_degrade = all(v["date_bootstrap_95pct_ci"][0] <= 0 for v in metrics["stations"].values())
    gate = protocol["evaluation"]["advance_gate"]
    passes = (
        primary <= float(gate["practical_difference_at_or_below_degf"])
        and ci[1] < 0
        and station_improvements >= int(gate["minimum_station_point_improvements"])
        and no_clear_degrade
    )
    metrics["advance_gate"] = {
        "station_point_improvements": station_improvements,
        "no_station_95pct_ci_entirely_above_zero": no_clear_degrade,
        "practical_difference_pass": primary <= float(gate["practical_difference_at_or_below_degf"]),
        "pooled_95pct_ci_pass": ci[1] < 0,
        "all_pass": passes,
    }
    metrics["verdict"] = "ADVANCE_TO_SEPARATE_MARKET_SCREEN" if passes else "NO_ADVANCE"
    out_dir = EXP_ROOT / "scored"
    out_dir.mkdir(parents=True, exist_ok=True)
    pred_path = out_dir / "predictions.csv.gz"
    temp_path = pred_path.with_name(pred_path.name + ".tmp")
    with temp_path.open("wb") as raw:
        with gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0, compresslevel=6) as zipped:
            import io
            with io.TextIOWrapper(zipped, encoding="utf-8", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=list(output[0]), lineterminator="\n")
                writer.writeheader()
                writer.writerows(output)
    temp_path.replace(pred_path)
    write_json_lf(out_dir / "fold_corrections.json", model_rows)
    write_json_lf(out_dir / "metrics.json", metrics)
    manifest = {
        "schema_version": 1,
        "experiment_id": EXP,
        "status": "SCORED_FROZEN_WEATHER_ONLY_COMPARISON",
        "verdict": metrics["verdict"],
        "predeclaration_sha256": sha(PREDECL),
        "scorer_sha256": sha(Path(__file__)),
        "feature_manifest_sha256": sha(FEATURE_MANIFEST),
        "feature_sidecar_sha256": sha(FEATURE_FILE),
        "parent_b_predictions_sha256": sha(B_PREDICTIONS),
        "weather_labels_only": True,
        "market_prices_or_payouts_used": False,
        "new_data_collected": False,
        "artifacts": {},
    }
    for name, path in (("predictions", pred_path), ("fold_corrections", out_dir / "fold_corrections.json"), ("metrics", out_dir / "metrics.json")):
        manifest["artifacts"][name] = {"path": path.as_posix(), "bytes": path.stat().st_size, "sha256": sha(path)}
    write_json_lf(out_dir / "manifest.json", manifest)
    return metrics


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--preflight-only", action="store_true")
    args = parser.parse_args()
    result = preflight() if args.preflight_only else score()
    print(json.dumps(result, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
