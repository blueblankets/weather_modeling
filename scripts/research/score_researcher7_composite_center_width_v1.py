"""Score one preregistered composition of frozen #42 centers and #45 widths.

This experiment trains nothing and downloads nothing. It reads committed,
SHA-pinned, *already exposed* out-of-fold prediction files for a single
development comparison. Neither source model is audited or refit here.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
NAME = "researcher7_composite_center_width_v1"
REGISTRY = ROOT / "experiments" / "registry" / f"{NAME}.json"
WIDTH = ROOT / "reports/research/researcher4_online_width_v1/scored/predictions.csv.gz"
BASELINE = ROOT / "reports/research/full_history_feature_mechanisms_v1/scored/B/predictions.csv.gz"
OUT = ROOT / "reports" / "research" / NAME / "scored"
KEY = ["station", "fold_id", "event_local_date", "decision_time_utc"]
STATIONS = ("KATL", "KAUS", "KBOS", "KDEN", "KLAX", "KMSY", "KPHX", "KSEA")
GRID = np.arange(40, 111, dtype=float)
NL_COLUMNS = KEY + [
    "label_max_temp_f", "b_location_f", "candidate_location_f",
    "b_scale_f", "b_crps_f", "candidate_crps_f",
]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def check_hash(path: Path, expected: str, name: str) -> None:
    if not path.is_file():
        raise RuntimeError(f"{name}: required input unavailable at {path}")
    actual = sha256(path)
    if actual != expected:
        raise RuntimeError(f"{name}: SHA256 mismatch {actual}; expected {expected}")


def logistic_survival(loc: np.ndarray, scale: np.ndarray) -> np.ndarray:
    """Return 40..110F threshold survival probabilities; no label access."""
    loc = np.asarray(loc, dtype=float)
    scale = np.asarray(scale, dtype=float)
    if loc.shape != scale.shape or loc.ndim != 1:
        raise ValueError("location and scale must be equal-length 1D arrays")
    if not (np.all(np.isfinite(loc)) and np.all(np.isfinite(scale)) and np.all(scale > 0)):
        raise ValueError("invalid location or nonpositive/nonfinite scale")
    logits = np.clip((loc[:, None] - GRID[None, :]) / scale[:, None], -40, 40)
    return 1 / (1 + np.exp(-logits))


def probability_masses(survival: np.ndarray) -> np.ndarray:
    """Mass below 40F, at integer 40..109F, and at/above 110F."""
    if survival.ndim != 2 or survival.shape[1] != len(GRID):
        raise ValueError("survival grid differs from frozen 40..110F grid")
    mass = np.column_stack((1 - survival[:, 0], -np.diff(survival, axis=1), survival[:, -1]))
    if np.min(mass) < -1e-12 or np.max(np.abs(mass.sum(axis=1) - 1)) > 1e-12:
        raise RuntimeError("invalid or non-normalized discrete-contract masses")
    return mass


def crps_grid(survival: np.ndarray, labels: np.ndarray) -> np.ndarray:
    truth = np.asarray(labels, dtype=float)[:, None] >= GRID[None, :]
    return np.sum((survival - truth) ** 2, axis=1)


def mean_equal_station_date(daily: pd.DataFrame, name: str) -> float:
    return float(daily.groupby("station")[name].mean().reindex(STATIONS).mean())


def station_stratified_bootstrap(
    daily: pd.DataFrame, column: str, seed: int, draws: int
) -> tuple[list[float], dict[str, list[float]]]:
    rng = np.random.default_rng(seed)
    values = np.zeros(draws, dtype=float)
    by_station: dict[str, list[float]] = {}
    for station in STATIONS:
        series = daily.loc[daily["station"] == station, column].to_numpy(dtype=float)
        if not len(series):
            raise RuntimeError(f"no station-date evidence for {station}")
        replicates = series[rng.integers(0, len(series), size=(draws, len(series)))].mean(axis=1)
        values += replicates / len(STATIONS)
        by_station[station] = [float(q) for q in np.quantile(replicates, (0.025, 0.975))]
    return [float(q) for q in np.quantile(values, (0.025, 0.975))], by_station


def load_matched(width_path: Path, nonlinear_path: Path, spec: dict) -> pd.DataFrame:
    source = spec["input_hashes"]
    check_hash(width_path, source["width"], "#45 width predictions")
    check_hash(nonlinear_path, source["nonlinear"], "#42 nonlinear predictions")
    check_hash(BASELINE, source["c1b"], "original frozen C1+B predictions")
    width = pd.read_csv(width_path)
    nonlinear = pd.read_csv(nonlinear_path, usecols=NL_COLUMNS)
    if len(width) != 42657 or len(nonlinear) != 42657:
        raise RuntimeError("frozen 42657-key population mismatch")
    for name, frame in (("width", width), ("nonlinear", nonlinear)):
        if frame.duplicated(KEY).any():
            raise RuntimeError(f"{name} source has duplicate station/fold/date/time key")
        if set(frame["station"]) != set(STATIONS):
            raise RuntimeError(f"{name} source has unexpected station")
        if frame.groupby(["station", "fold_id"]).ngroups != 28:
            raise RuntimeError(f"{name} source has unexpected fold count")
        if frame.groupby(["station", "event_local_date"]).ngroups != 814:
            raise RuntimeError(f"{name} source has unexpected station-date count")
    width_idx = width.set_index(KEY)
    nonlinear_idx = nonlinear.set_index(KEY)
    if not width_idx.index.difference(nonlinear_idx.index).empty or not nonlinear_idx.index.difference(width_idx.index).empty:
        raise RuntimeError("the #42 and #45 inputs have different exact decision keys")
    aligned = nonlinear_idx.reindex(width_idx.index)
    if aligned.isna().any().any():
        raise RuntimeError("nonlinear prediction missing matched data")
    check = (
        ("location_f", "b_location_f", 1e-7),
        ("label_f", "label_max_temp_f", 1e-8),
        ("bscale_f", "b_scale_f", 1e-8),
        ("b_crps_f", "b_crps_f", 1e-6),
    )
    for width_col, nl_col, tol in check:
        error = float(np.max(np.abs(width_idx[width_col].to_numpy() - aligned[nl_col].to_numpy())))
        if not math.isfinite(error) or error > tol:
            raise RuntimeError(f"frozen C1+B parent mismatch: {width_col}/{nl_col} maximum {error}")
    frame = width_idx.reset_index()
    frame["nonlinear_location_f"] = aligned["candidate_location_f"].to_numpy(dtype=float)
    frame["nonlinear_crps_stored_f"] = aligned["candidate_crps_f"].to_numpy(dtype=float)
    if not np.isfinite(frame[["location_f", "label_f", "bscale_f", "candidate_scale_f", "nonlinear_location_f"]].to_numpy()).all():
        raise RuntimeError("input contains nonfinite prediction or label")
    if (frame["candidate_scale_f"] <= 0).any():
        raise RuntimeError("width source has nonpositive candidate scale")
    return frame


def score(frame: pd.DataFrame, spec: dict) -> tuple[pd.DataFrame, dict]:
    labels = frame["label_f"].to_numpy(dtype=float)
    locations = {
        "b": frame["location_f"].to_numpy(dtype=float),
        "width": frame["location_f"].to_numpy(dtype=float),
        "nonlinear": frame["nonlinear_location_f"].to_numpy(dtype=float),
        "composite": frame["nonlinear_location_f"].to_numpy(dtype=float),
    }
    scales = {
        "b": frame["bscale_f"].to_numpy(dtype=float),
        "width": frame["candidate_scale_f"].to_numpy(dtype=float),
        "nonlinear": frame["bscale_f"].to_numpy(dtype=float),
        "composite": frame["candidate_scale_f"].to_numpy(dtype=float),
    }
    full_survival = []
    row_scores = {name: np.empty(len(frame), dtype=float) for name in locations}
    for start in range(0, len(frame), 1024):
        end = min(len(frame), start + 1024)
        for name in locations:
            probabilities = logistic_survival(locations[name][start:end], scales[name][start:end])
            if name == "composite":
                probability_masses(probabilities)
                full_survival.extend(
                    "|".join(f"{float(x):.9f}" for x in row) for row in probabilities
                )
            row_scores[name][start:end] = crps_grid(probabilities, labels[start:end])
    for name, col in (("b", "b_crps_f"), ("width", "candidate_crps_f"), ("nonlinear", "nonlinear_crps_stored_f")):
        err = float(np.max(np.abs(row_scores[name] - frame[col].to_numpy(dtype=float))))
        if not math.isfinite(err) or err > 1e-6:
            raise RuntimeError(f"{name} stored baseline score reconstruction failed: {err}")

    result = frame[KEY + ["local_time", "band", "label_f", "location_f", "bscale_f", "candidate_scale_f", "nonlinear_location_f"]].copy()
    for name, values in row_scores.items():
        result[f"{name}_crps_f"] = values
    result["composite_survival_40_to_110_f"] = full_survival
    for name in ("b", "width", "nonlinear"):
        result[f"delta_vs_{name}_f"] = row_scores["composite"] - row_scores[name]

    cols = ["b_crps_f", "width_crps_f", "nonlinear_crps_f", "composite_crps_f",
            "delta_vs_b_f", "delta_vs_width_f", "delta_vs_nonlinear_f"]
    daily = result.groupby(["station", "event_local_date"], sort=True, as_index=False)[cols].mean()
    primary = {}
    for name in ("b", "width", "nonlinear"):
        delta = f"delta_vs_{name}_f"
        ci, st_ci = station_stratified_bootstrap(
            daily, delta, 20261103, 4000
        )
        primary[name] = {
            "equal_station_date_delta_f": mean_equal_station_date(daily, delta),
            "station_date_bootstrap_ci95_f": ci,
            "station_bootstrap_ci95_f": st_ci,
        }
    station = {
        st: {
            "station_dates": len(group),
            "decisions": int((result["station"] == st).sum()),
            **{c: float(group[c].mean()) for c in cols},
        }
        for st, group in daily.groupby("station")
    }
    coverage = {}
    for name in locations:
        cover = np.abs(labels - locations[name]) <= np.log(19) * scales[name]
        coverage[name] = float(np.mean(cover))
    best_coverage_error = min(abs(coverage[x] - .9) for x in ("nonlinear", "width"))
    p99 = {name: float(np.quantile(scores, .99)) for name, scores in row_scores.items()}
    station_safe = all(
        station[st]["delta_vs_b_f"] <= .02
        and station[st]["delta_vs_width_f"] <= .02
        and station[st]["delta_vs_nonlinear_f"] <= .02
        for st in STATIONS
    )
    safety = {
        "station_means_within_0p02_f_of_each_component_and_b": station_safe,
        "p99_vs_better_component_under_0p25_f": p99["composite"] <= min(p99["width"], p99["nonlinear"]) + .25,
        "nominal_90pct_interval_calibration_not_over_3pp_worse_than_better_component":
            abs(coverage["composite"] - .9) <= best_coverage_error + .03,
        "strict_exact_key_hash_parent_score_and_discrete_probability_check": True,
    }
    if (all(primary[name]["equal_station_date_delta_f"] <= -.005
            and primary[name]["station_date_bootstrap_ci95_f"][1] < 0
            for name in ("width", "nonlinear")) and all(safety.values())):
        verdict = "ADVANCE_FRESH_CONFIRMATION_ONLY"
    elif not all(safety.values()) or any(
        primary[name]["equal_station_date_delta_f"] > -.005 for name in ("width", "nonlinear")
    ):
        verdict = "REJECT"
    else:
        verdict = "INCONCLUSIVE"

    breakdown = {
        "folds": result.groupby(["station", "fold_id"], sort=True)[cols].mean().reset_index().to_dict("records"),
        "months": result.assign(month=result["event_local_date"].str[:7]).groupby("month", sort=True)[cols].mean().reset_index().to_dict("records"),
    }
    # pandas tuple-key dicts cannot be encoded as JSON; flatten time band explicitly.
    breakdown["time_bands"] = [
        {"band": int(band), "decisions": len(chunk),
         **{col: float(chunk[col].mean()) for col in cols}}
        for band, chunk in result.groupby("band", sort=True)
    ]
    metrics = {
        "experiment_id": NAME,
        "board_task": 50,
        "exposure": "previously exposed ACIS-proxy development folds; not independent confirmation",
        "source_warning": "#42 trained its nonlinear residual booster against in-sample B ridge residuals despite OOF prereg wording; historical receipt and exchange settlement mapping remain unverified",
        "station_date_count": len(daily),
        "decision_count": len(result),
        "fold_count": int(result.groupby(["station", "fold_id"]).ngroups),
        "equal_station_date_mean_crps_f": {n: mean_equal_station_date(daily, f"{n}_crps_f") for n in locations},
        "primary_paired_contrasts": primary,
        "by_station": station,
        "p99_decision_crps_f": p99,
        "central_90pct_coverage": coverage,
        "safety": safety,
        "breakdown": breakdown,
        "verdict": verdict,
        "interpretation": "One exploratory no-fit composition. Even ADVANCE permits only separately obtained fresh source-certified and settlement-aligned confirmation, not model promotion or a Kalshi trading claim.",
    }
    return result, metrics


def save_results(rows: pd.DataFrame, metrics: dict, spec: dict, nonlinear_path: Path) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    dest = OUT / "predictions.csv.gz"
    # No timestamp in gzip header: identical source/code creates identical bytes.
    with dest.open("wb") as raw:
        with gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as zipped:
            rows.to_csv(zipped, index=False, float_format="%.12g")
    metrics_path = OUT / "metrics.json"
    metrics_path.write_text(json.dumps(metrics, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    manifest = {
        "experiment_id": NAME,
        "registry_sha256": sha256(REGISTRY),
        "scorer_sha256": sha256(Path(__file__)),
        "original_c1b_sha256": sha256(BASELINE),
        "width_sha256": sha256(WIDTH),
        "nonlinear_sha256": sha256(nonlinear_path),
        "nonlinear_reacquisition": "git show codex/researcher5-nonlinear-c1b-v1:reports/research/researcher5_nonlinear_c1b_v1/scored/scored_rows.csv.gz (verify original SHA, do not read dirty source code)",
        "prediction_sha256": sha256(dest),
        "metrics_sha256": sha256(metrics_path),
        "registration_verdict": metrics["verdict"],
        "output_units": "F; grid 40..110F integer survival",
        "new_weather_data_collected": False,
        "source_rows": len(rows),
    }
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"verdict": metrics["verdict"],
                      "crps": metrics["equal_station_date_mean_crps_f"],
                      "paired": metrics["primary_paired_contrasts"],
                      "files": {p.name: str(p) for p in (dest, metrics_path, OUT / "manifest.json")}},
                     indent=2))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--nonlinear-predictions", type=Path, required=True,
                        help="Existing committed #42 scored_rows.csv.gz, pinned by exact SHA")
    parser.add_argument("--preflight-only", action="store_true",
                        help="Check hashes, keys and parent identity without computing any new candidate scores")
    args = parser.parse_args()
    spec = json.loads(REGISTRY.read_text(encoding="utf-8"))
    if spec["experiment_id"] != NAME or spec["search_limit"] != 1:
        raise RuntimeError("unexpected frozen experiment registration")
    frame = load_matched(WIDTH, args.nonlinear_predictions, spec)
    if args.preflight_only:
        print(json.dumps({"preflight": "PASS", "matched_rows": len(frame),
                          "station_dates": frame.groupby(["station", "event_local_date"]).ngroups,
                          "source_sha256": spec["input_hashes"]}))
        return
    if (OUT / "metrics.json").exists():
        raise RuntimeError("the registered one-score result already exists; refusing a second development score")
    result, metrics = score(frame, spec)
    save_results(result, metrics, spec, args.nonlinear_predictions)


if __name__ == "__main__":
    main()
