from __future__ import annotations

import csv
import gzip
import hashlib
import io
import json
import subprocess
from collections import defaultdict
from datetime import date
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
R7_COMMIT = "ac17457c97db5069acb16c74c2d8aba00fff6a4a"
B_COMMIT = "392209f8e69b4a2e01093180af1d79dc76b13c3c"
WIDTH_COMMIT = "84a780584ff1d11c6ac65779a86c3a8f5cef8f5c"
PREQ_COMMIT = "3831ebbe930b09eff41782b0124396f9751513d6"
KEY = ("station", "fold_id", "event_local_date", "decision_time_utc")
STATIONS = ("KATL", "KAUS", "KBOS", "KDEN", "KLAX", "KMSY", "KPHX", "KSEA")
GRID = np.arange(40.0, 111.0, dtype=float)
EXPECTED = {
    "r7_predictions": "41dc2784d466a56ed46a03e4b52a604c6ebca05dcde7d69ff96f83de7e2a5264",
    "r7_metrics": "3752b128ae724983593ad7cfac8d81b480bfe54aabea18e27f65ab77606cb093",
    "r7_registry": "bcbbf8cf9332606abff0de5c813539539ef45c5ed2fb2c27d926022d113a4282",
    "r7_scorer": "ddbaef04ac754a6290d4b215b7c6bc3c00811b974c984f1337273bfc5184791d",
    "b": "1f1cb3b930ff6312bb1ac38926b5b65fd0b7c9def9a52e6d0e9b3c1c7cc7660c",
    "width": "70b12a3d69d89b48e9a18cbc27b1aa872ab2a266dafd6567053ecd93984938bc",
    "preq": "2fa334b0cf33e144cf4cc07f088850c1677751efb8eec8ca24f3074f6258feb0",
}
OUT = ROOT / "reports/research/researcher2_r7_composition_audit_v1/AUDIT.json"


def git_blob(commit: str, relative_path: str) -> bytes:
    return subprocess.check_output(
        ["git", "-C", str(ROOT), "show", f"{commit}:{relative_path}"]
    )


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def verified_blob(commit: str, path: str, expected: str, label: str) -> bytes:
    data = git_blob(commit, path)
    actual = digest(data)
    if actual != expected:
        raise RuntimeError(f"{label} SHA mismatch: {actual} != {expected}")
    return data


def gzip_csv(commit: str, path: str, expected: str, label: str, fields: tuple[str, ...]):
    raw = verified_blob(commit, path, expected, label)
    with gzip.GzipFile(fileobj=io.BytesIO(raw), mode="rb") as compressed:
        text = io.TextIOWrapper(compressed, encoding="utf-8", newline="")
        reader = csv.DictReader(text)
        if not set(KEY).issubset(reader.fieldnames or []):
            raise RuntimeError(f"{label} lacks exact decision key columns")
        if not set(fields).issubset(reader.fieldnames or []):
            raise RuntimeError(f"{label} lacks required fields")
        result = {}
        for source_row in reader:
            key = tuple(source_row[k] for k in KEY)
            if key in result:
                raise RuntimeError(f"{label} duplicate key {key}")
            result[key] = {field: source_row[field] for field in fields}
    return result


def json_blob(commit: str, path: str, expected: str, label: str):
    return json.loads(verified_blob(commit, path, expected, label))


def f(row: dict[str, str], column: str) -> float:
    value = float(row[column])
    if not np.isfinite(value):
        raise RuntimeError(f"nonfinite value in {column}")
    return value


def max_abs(values) -> float:
    return float(max((abs(x) for x in values), default=0.0))


def grouped_mean(records, key_fields, value_fields):
    sums = defaultdict(lambda: defaultdict(float))
    counts = defaultdict(int)
    for row in records:
        key = tuple(row[x] for x in key_fields)
        counts[key] += 1
        for value in value_fields:
            sums[key][value] += row[value]
    result = {}
    for key, n in counts.items():
        result[key] = {value: sums[key][value] / n for value in value_fields}
    return result


def equal_station_mean(daily, column):
    means = []
    for station in STATIONS:
        rows = [values[column] for (st, _), values in daily.items() if st == station]
        if not rows:
            raise RuntimeError(f"missing station-date scores for {station}")
        means.append(float(np.mean(rows)))
    return float(np.mean(means))


def stratified_bootstrap(daily, column, seed, draws):
    rng = np.random.default_rng(seed)
    combined = np.zeros(draws, dtype=float)
    by_station = {}
    for station in STATIONS:
        values = np.asarray(
            [v[column] for (st, _), v in sorted(daily.items()) if st == station],
            dtype=float,
        )
        sample = values[rng.integers(0, len(values), size=(draws, len(values)))].mean(axis=1)
        combined += sample / len(STATIONS)
        by_station[station] = [float(x) for x in np.quantile(sample, [0.025, 0.975])]
    return [float(x) for x in np.quantile(combined, [0.025, 0.975])], by_station


def joint_week_bootstrap(daily, column, seed, draws):
    dates = [key[1] for key in daily]
    first = date.fromisoformat(min(dates))
    blocks = {
        key: (date.fromisoformat(key[1]) - first).days // 7
        for key in daily
    }
    n_blocks = max(blocks.values()) + 1
    sums = np.zeros((n_blocks, len(STATIONS)), dtype=float)
    counts = np.zeros((n_blocks, len(STATIONS)), dtype=float)
    for (station, event_date), values in daily.items():
        block = blocks[(station, event_date)]
        si = STATIONS.index(station)
        sums[block, si] += values[column]
        counts[block, si] += 1
    rng = np.random.default_rng(seed)
    results = []
    for indices in rng.integers(0, n_blocks, size=(draws, n_blocks)):
        total = sums[indices].sum(axis=0)
        count = counts[indices].sum(axis=0)
        if np.any(count == 0):
            continue
        results.append(float(np.mean(total / count)))
    if len(results) < 0.95 * draws:
        raise RuntimeError("too many empty-station joint week bootstrap draws")
    return [float(x) for x in np.quantile(results, [0.025, 0.975])]


def main():
    base_path = "reports/research/full_history_feature_mechanisms_v1/scored/B/predictions.csv.gz"
    width_path = "reports/research/researcher4_online_width_v1/scored/predictions.csv.gz"
    preq_path = "reports/research/researcher6_prequential_residual_v1/scored/predictions.csv.gz"
    out_path = "reports/research/researcher7_prequential_width_v1/scored/predictions.csv.gz"
    metrics_path = "reports/research/researcher7_prequential_width_v1/scored/metrics.json"
    manifest_path = "reports/research/researcher7_prequential_width_v1/scored/manifest.json"
    registry_path = "experiments/registry/researcher7_prequential_width_v1.json"
    scorer_path = "scripts/research/score_researcher7_prequential_width_v1.py"

    manifest = json.loads(git_blob(R7_COMMIT, manifest_path))
    registry_bytes = verified_blob(R7_COMMIT, registry_path, EXPECTED["r7_registry"], "registry")
    metrics_bytes = verified_blob(R7_COMMIT, metrics_path, EXPECTED["r7_metrics"], "metrics")
    scorer_bytes = verified_blob(R7_COMMIT, scorer_path, EXPECTED["r7_scorer"], "scorer")
    output_bytes = verified_blob(R7_COMMIT, out_path, EXPECTED["r7_predictions"], "#53 predictions")
    metrics = json.loads(metrics_bytes)
    registry = json.loads(registry_bytes)
    if manifest["predictions_sha256"] != digest(output_bytes):
        raise RuntimeError("#53 manifest does not bind the committed predictions")
    if manifest["metrics_sha256"] != digest(metrics_bytes):
        raise RuntimeError("#53 manifest does not bind the committed metrics")
    if manifest["registry_sha256"] != digest(registry_bytes):
        raise RuntimeError("#53 manifest does not bind the frozen registry")
    if manifest["scorer_sha256"] != digest(scorer_bytes):
        raise RuntimeError("#53 manifest does not bind the committed scorer")
    if manifest["b_sha256"] != EXPECTED["b"] or registry["input_hashes"]["original_b"] != EXPECTED["b"]:
        raise RuntimeError("#53 baseline identity mismatch")
    if manifest["width_sha256"] != EXPECTED["width"] or registry["input_hashes"]["width_45"] != EXPECTED["width"]:
        raise RuntimeError("#45 width identity mismatch")
    if manifest["source_sha256"] != EXPECTED["preq"] or registry["input_hashes"]["prequential_48"] != EXPECTED["preq"]:
        raise RuntimeError("#48 center identity mismatch")
    if manifest["source_commit"] != PREQ_COMMIT or not manifest["production_qualified"] is False:
        raise RuntimeError("#53 source commit or qualification state mismatch")
    if manifest["new_data_downloaded"] is not False or registry["state"] != "frozen_before_development_scoring":
        raise RuntimeError("unexpected data/protocol state")
    if registry["uses_market_prices"] or registry["produces_trade_decisions"]:
        raise RuntimeError("market or trade claims are outside this audit")

    out_fields = (
        "local_time", "band", "label_f", "location_f", "bscale_f", "candidate_scale_f",
        "prequential_location_f", "b_crps_f", "width_crps_f", "prequential_crps_f",
        "composite_crps_f", "composite_survival_40_to_110_f",
    )
    b_fields = ("local_time", "label_max_temp_f", "candidate_location_f", "candidate_scale_f", "candidate_crps_degf")
    w_fields = ("local_time", "label_f", "location_f", "bscale_f", "candidate_scale_f", "candidate_crps_f")
    p_fields = ("local_time", "label_max_temp_f", "b_location_f", "candidate_location_f", "b_scale_f", "b_crps_f", "candidate_crps_f")
    r7 = gzip_csv(R7_COMMIT, out_path, EXPECTED["r7_predictions"], "#53 output", out_fields)
    b = gzip_csv(B_COMMIT, base_path, EXPECTED["b"], "frozen B", b_fields)
    width = gzip_csv(WIDTH_COMMIT, width_path, EXPECTED["width"], "#45 widths", w_fields)
    preq = gzip_csv(PREQ_COMMIT, preq_path, EXPECTED["preq"], "#48 centers", p_fields)

    keys = set(r7)
    if len(keys) != 42657 or any(set(source) != keys for source in (b, width, preq)):
        raise RuntimeError("exact frozen key parity failed")
    stations = {key[0] for key in keys}
    folds = {(key[0], key[1]) for key in keys}
    station_dates = {(key[0], key[2]) for key in keys}
    if stations != set(STATIONS) or len(folds) != 28 or len(station_dates) != 814:
        raise RuntimeError("station/fold/date population differs from the frozen scope")

    field_diffs = defaultdict(list)
    rows = []
    row_score = {name: [] for name in ("b", "width", "prequential", "composite")}
    max_survival_rounding_error = 0.0
    min_mass = 1.0
    max_mass_sum_error = 0.0
    for key, o in r7.items():
        br, wr, pr = b[key], width[key], preq[key]
        for label, observed, expected in (
            ("B center vs #45", f(br, "candidate_location_f"), f(wr, "location_f")),
            ("B center vs #48", f(br, "candidate_location_f"), f(pr, "b_location_f")),
            ("B scale vs #45", f(br, "candidate_scale_f"), f(wr, "bscale_f")),
            ("B scale vs #48", f(br, "candidate_scale_f"), f(pr, "b_scale_f")),
            ("#48 center vs #53", f(pr, "candidate_location_f"), f(o, "prequential_location_f")),
            ("#45 width vs #53", f(wr, "candidate_scale_f"), f(o, "candidate_scale_f")),
            ("label B/#45", f(br, "label_max_temp_f"), f(wr, "label_f")),
            ("label #48/#45", f(pr, "label_max_temp_f"), f(wr, "label_f")),
            ("#53 B center", f(wr, "location_f"), f(o, "location_f")),
            ("#53 B scale", f(wr, "bscale_f"), f(o, "bscale_f")),
        ):
            field_diffs[label].append(observed - expected)
        if wr["local_time"] != o["local_time"] or pr["local_time"] != o["local_time"] or br["local_time"] != o["local_time"]:
            raise RuntimeError(f"local decision clock mismatch at {key}")

        label = f(wr, "label_f")
        centers = {
            "b": f(wr, "location_f"),
            "width": f(wr, "location_f"),
            "prequential": f(pr, "candidate_location_f"),
            "composite": f(pr, "candidate_location_f"),
        }
        scales = {
            "b": f(wr, "bscale_f"),
            "width": f(wr, "candidate_scale_f"),
            "prequential": f(wr, "bscale_f"),
            "composite": f(wr, "candidate_scale_f"),
        }
        survival = {}
        for arm in centers:
            if scales[arm] <= 0:
                raise RuntimeError(f"nonpositive scale in {arm}")
            logits = np.clip((centers[arm] - GRID) / scales[arm], -40.0, 40.0)
            survival[arm] = 1.0 / (1.0 + np.exp(-logits))
            score = float(np.sum((survival[arm] - (label >= GRID)) ** 2))
            row_score[arm].append(score)

        saved = [float(x) for x in o["composite_survival_40_to_110_f"].split("|")]
        if len(saved) != len(GRID):
            raise RuntimeError(f"survival grid length mismatch at {key}")
        max_survival_rounding_error = max(
            max_survival_rounding_error,
            max_abs(saved[i] - survival["composite"][i] for i in range(len(GRID))),
        )
        if any(saved[i] + 1e-12 < saved[i + 1] for i in range(len(saved) - 1)):
            raise RuntimeError(f"nonmonotone saved survival at {key}")
        mass = np.concatenate((
            [1.0 - survival["composite"][0]],
            -np.diff(survival["composite"]),
            [survival["composite"][-1]],
        ))
        min_mass = min(min_mass, float(np.min(mass)))
        max_mass_sum_error = max(max_mass_sum_error, abs(float(mass.sum()) - 1.0))

        source_scores = {
            "b": f(br, "candidate_crps_degf"),
            "width": f(wr, "candidate_crps_f"),
            "prequential": f(pr, "candidate_crps_f"),
        }
        for arm, value in source_scores.items():
            if abs(row_score[arm][-1] - value) > 1e-6:
                raise RuntimeError(f"saved {arm} component CRPS does not reproduce at {key}")
        for arm in row_score:
            if abs(row_score[arm][-1] - f(o, f"{arm}_crps_f")) > 2e-9:
                raise RuntimeError(f"#53 row score does not independently reproduce for {arm} at {key}")
        rows.append({
            "station": key[0], "fold_id": key[1], "event_local_date": key[2],
            "decision_time_utc": key[3], "local_time": wr["local_time"],
            "band": int(o["band"]), "label": label,
            **{f"{arm}_crps": row_score[arm][-1] for arm in row_score},
            "center": centers["composite"], "scale": scales["composite"],
        })

    if max((max_abs(v) for v in field_diffs.values()), default=0.0) > 1e-8:
        raise RuntimeError("committed source arrays do not match the #53 composite fields")
    if max_survival_rounding_error > 5.1e-10 or min_mass < -1e-12 or max_mass_sum_error > 1e-12:
        raise RuntimeError("saved survival rounding or integer mass checks failed")

    daily_rows = defaultdict(list)
    folds_rows = defaultdict(list)
    bands_rows = defaultdict(list)
    months_rows = defaultdict(list)
    for row in rows:
        daily_rows[(row["station"], row["event_local_date"])].append(row)
        folds_rows[(row["station"], row["fold_id"])].append(row)
        bands_rows[row["band"]].append(row)
        months_rows[row["event_local_date"][:7]].append(row)
    daily = {}
    for key, group in daily_rows.items():
        daily[key] = {
            arm: float(np.mean([x[f"{arm}_crps"] for x in group]))
            for arm in row_score
        }
        for comp in ("b", "width", "prequential"):
            daily[key][f"delta_{comp}"] = daily[key]["composite"] - daily[key][comp]

    primary = {}
    for comparator in ("b", "width", "prequential"):
        delta_column = f"delta_{comparator}"
        ci, station_ci = stratified_bootstrap(daily, delta_column, 20261103, 4000)
        week_ci = joint_week_bootstrap(daily, delta_column, 20261104, 4000)
        primary[comparator] = {
            "delta_f": equal_station_mean(daily, delta_column),
            "station_date_ci95_f": ci,
            "station_date_ci95_max_abs_difference_from_registered": max_abs(
                ci[i] - metrics["primary_paired"][comparator]["station_date_ci95_f"][i]
                for i in range(2)
            ),
            "joint_7day_calendar_block_ci95_f": week_ci,
            "joint_week_ci_max_abs_difference_from_registered": max_abs(
                week_ci[i] - metrics["primary_paired"][comparator]["joint_7day_calendar_block_ci95_f"][i]
                for i in range(2)
            ),
            "by_station_ci95_f": station_ci,
        }

    for comparator in ("b", "width", "prequential"):
        registered = metrics["primary_paired"][comparator]
        if abs(primary[comparator]["delta_f"] - registered["delta_f"]) > 1e-10:
            raise RuntimeError(f"{comparator} primary effect does not match registered output")
        if primary[comparator]["station_date_ci95_max_abs_difference_from_registered"] > 1e-10:
            raise RuntimeError(f"{comparator} station-date CI does not match registered output")
        if primary[comparator]["joint_week_ci_max_abs_difference_from_registered"] > 1e-10:
            raise RuntimeError(f"{comparator} joint-week CI does not match registered output")

    station_metrics = {}
    for station in STATIONS:
        station_daily = [(key, val) for key, val in daily.items() if key[0] == station]
        station_metrics[station] = {
            "station_dates": len(station_daily),
            **{
                arm: float(np.mean([v[arm] for _, v in station_daily]))
                for arm in row_score
            },
            **{
                f"delta_{comp}": float(np.mean([v[f"delta_{comp}"] for _, v in station_daily]))
                for comp in ("b", "width", "prequential")
            },
        }
    pooled_row = {arm: float(np.mean(row_score[arm])) for arm in row_score}
    p99 = {arm: float(np.quantile(row_score[arm], 0.99)) for arm in row_score}
    coverage = {}
    mae = {}
    p95_abs = {}
    error_ge5 = {}
    for arm in row_score:
        center = [
            f(width[key], "location_f") if arm in ("b", "width")
            else f(preq[key], "candidate_location_f")
            for key in r7
        ]
        scale = [
            f(width[key], "bscale_f") if arm in ("b", "prequential")
            else f(width[key], "candidate_scale_f")
            for key in r7
        ]
        labels = [f(width[key], "label_f") for key in r7]
        abs_error = np.abs(np.asarray(labels) - np.asarray(center))
        mae[arm] = float(np.mean(abs_error))
        p95_abs[arm] = float(np.quantile(abs_error, .95))
        error_ge5[arm] = float(np.mean(abs_error >= 5.0))
        coverage[arm] = float(np.mean(abs_error <= np.log(19.0) * np.asarray(scale)))

    fold_metrics = {}
    for (station, fold), group in folds_rows.items():
        fold_metrics[(station, fold)] = {
            arm: float(np.mean([row[f"{arm}_crps"] for row in group]))
            for arm in row_score
        }
    band_metrics = {}
    for band, group in bands_rows.items():
        band_metrics[band] = {
            arm: float(np.mean([row[f"{arm}_crps"] for row in group]))
            for arm in row_score
        }

    equal_station_date_crps = {
        arm: equal_station_mean(daily, arm) for arm in row_score
    }
    for arm, value in equal_station_date_crps.items():
        if abs(value - metrics["station_date_crps_f"][arm]) > 1e-10:
            raise RuntimeError(f"{arm} equal-station-date CRPS does not reproduce")
    for station in STATIONS:
        registered = metrics["station"][station]
        for arm in row_score:
            if abs(station_metrics[station][arm] - registered[f"{arm}_crps_f"]) > 1e-10:
                raise RuntimeError(f"{station} {arm} station mean does not reproduce")
    registered_folds = {
        (item["station"], str(item["fold_id"])): item
        for item in metrics["by_fold"]
    }
    for (station, fold), values in fold_metrics.items():
        registered = registered_folds[(station, fold)]
        for arm in row_score:
            if abs(values[arm] - registered[f"{arm}_crps_f"]) > 1e-9:
                raise RuntimeError(f"{station} fold {fold} {arm} score does not reproduce")
    for arm in row_score:
        if abs(p99[arm] - metrics["p99_row_crps_f"][arm]) > 1e-10:
            raise RuntimeError(f"{arm} p99 CRPS does not reproduce")
        if abs(coverage[arm] - metrics["central_90pct_empirical_coverage"][arm]) > 1e-10:
            raise RuntimeError(f"{arm} central-90 coverage does not reproduce")
    registered_bands = {
        int(item["band"]): item for item in metrics["by_civil_local_time_band"]
    }
    for band, values in band_metrics.items():
        for arm in row_score:
            if abs(values[arm] - registered_bands[band][f"{arm}_crps_f"]) > 1e-10:
                raise RuntimeError(f"time band {band} {arm} score does not reproduce")

    safety = {
        "all_station_delta_vs_b_improves": all(station_metrics[s]["delta_b"] < 0 for s in STATIONS),
        "station_delta_within_plus_0p02_vs_all_arms": all(
            station_metrics[s][f"delta_{comp}"] <= 0.02
            for s in STATIONS for comp in ("b", "width", "prequential")
        ),
        "p99_no_worse_than_best_component_plus_0p25": (
            p99["composite"] <= min(p99["width"], p99["prequential"]) + 0.25
        ),
        "central90_within_3pp_of_best_component": (
            abs(coverage["composite"] - 0.9)
            <= min(abs(coverage["width"] - 0.9), abs(coverage["prequential"] - 0.9)) + 0.03
        ),
        "integer_mass_valid": min_mass >= -1e-12 and max_mass_sum_error <= 1e-12,
    }
    numerical_gate = all(
        primary[arm]["delta_f"] <= -0.005 and primary[arm]["station_date_ci95_f"][1] < 0
        for arm in ("width", "prequential")
    ) and safety["all_station_delta_vs_b_improves"] and all(safety.values())

    result = {
        "audit_status": "PASS_BOUNDED_NUMERICAL_RECONSTRUCTION",
        "board_task": 62,
        "scope": "Task #53 composition and saved metric reconstruction only; does not audit underlying #48 training chronology or prove source availability, settlement truth, market edge, or production qualification.",
        "source_commits": {
            "r7_result": R7_COMMIT, "frozen_b": B_COMMIT,
            "r4_width": WIDTH_COMMIT, "r6_preq": PREQ_COMMIT,
        },
        "artifact_sha256": {
            "r7_predictions": digest(output_bytes), "r7_metrics": digest(metrics_bytes),
            "r7_registry": digest(registry_bytes), "r7_scorer": digest(scorer_bytes),
            "b": EXPECTED["b"], "width": EXPECTED["width"], "preq": EXPECTED["preq"],
        },
        "population": {
            "rows": len(keys), "station_dates": len(station_dates), "station_folds": len(folds),
            "stations": list(STATIONS),
            "first_event_date": min(k[2] for k in keys), "last_event_date": max(k[2] for k in keys),
            "decision_times": "05:00-19:00 civil-local at 15-minute intervals",
        },
        "source_field_max_abs_differences": {
            name: max_abs(values) for name, values in field_diffs.items()
        },
        "row_reconstruction": {
            "max_abs_crps_difference_from_committed_output": {
                arm: max_abs(
                    row_score[arm][i] - f(r7[key], f"{arm}_crps_f")
                    for i, key in enumerate(r7)
                )
                for arm in row_score
            },
            "max_survival_rounding_difference": max_survival_rounding_error,
            "minimum_integer_mass": min_mass,
            "maximum_mass_sum_error": max_mass_sum_error,
        },
        "equal_station_date_crps_f": equal_station_date_crps,
        "mean_per_decision_crps_f": pooled_row,
        "primary_paired": primary,
        "station_means": station_metrics,
        "by_fold_row_crps_f": [
            {"station": s, "fold": fold, **vals}
            for (s, fold), vals in sorted(fold_metrics.items())
        ],
        "by_time_band_row_crps_f": [
            {"band": band, **vals} for band, vals in sorted(band_metrics.items())
        ],
        "p99_decision_crps_f": p99,
        "central90_coverage": coverage,
        "center_mae_f": mae,
        "center_p95_abs_error_f": p95_abs,
        "center_error_ge5_fraction": error_ge5,
        "frozen_safeguards": safety,
        "registered_numerical_gate_pass": bool(numerical_gate),
        "verdict": "NUMERICALLY_REPRODUCED; RETAIN AS EXPOSED DEVELOPMENT CANDIDATE ONLY",
        "limitations": [
            "All 42,657 decisions reuse exposed 2026 ACIS proxy labels.",
            "The audit verifies committed #53 composition artifacts, not #48's training chronology or #45 calibration implementation.",
            "Historical first-public source availability is not certified by these files.",
            "No exact contract settlement labels, Kalshi quotes, executable fills, or market RPS were evaluated.",
            "No data were collected, downloaded, or refit for this audit.",
        ],
    }
    if not numerical_gate:
        raise RuntimeError("the independently reconstructed frozen numerical gate did not pass")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({
        "audit_status": result["audit_status"],
        "rows": len(keys),
        "station_dates": len(station_dates),
        "crps_f": equal_station_date_crps,
        "primary_paired": {
            k: {"delta_f": v["delta_f"], "station_date_ci95_f": v["station_date_ci95_f"]}
            for k, v in primary.items()
        },
        "safeguards": safety,
        "output": str(OUT),
    }, indent=2))


if __name__ == "__main__":
    main()

