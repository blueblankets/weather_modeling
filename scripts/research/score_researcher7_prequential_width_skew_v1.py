"""Preregistered #59 no-fit composition: prequential center + online width + skew.

Read only existing SHA-bound committed scored weather predictions. Never fit
any model, recompute other agents' scored candidates, or download new data.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import score_researcher7_prequential_width_v1 as parent  # noqa: E402

NAME = "researcher7_prequential_width_skew_v1"
SPEC = ROOT / "experiments/registry" / f"{NAME}.json"
SOURCE_53 = ROOT / "reports/research/researcher7_prequential_width_v1/scored/predictions.csv.gz"
OUT = ROOT / "reports/research" / NAME / "scored"
SHA_53 = "41dc2784d466a56ed46a03e4b52a604c6ebca05dcde7d69ff96f83de7e2a5264"
SHA_55 = "88450c3bb59007c3967d83483cd8d678f809133a5cbaa3c817446e7cf532bb46"
STATIONS = parent.STATIONS
KEY = parent.KEY
GRID = parent.GRID
ALLOWED_SKEW = np.array([-.45, -.30, -.15, 0., .15, .30, .45])
SCORING_COLS = (
    "b_crps_f", "prequential_crps_f", "width_crps_f",
    "center_width_crps_f", "asymmetric_B_crps_f",
    "skew_48_bwidth_crps_f", "center_width_skew_crps_f",
    "delta_vs_B_f", "delta_vs_center_width_f",
    "delta_vs_skew_48_bwidth_f",
)


def sha(path: Path) -> str:
    result = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            result.update(block)
    return result.hexdigest()


def verify_source(path: Path, expected: str, label: str) -> dict:
    if not path.is_file() or sha(path) != expected:
        raise RuntimeError(f"{label} local source SHA mismatch: {path}")
    root = Path(subprocess.check_output(
        ["git", "-C", str(path.parent), "rev-parse", "--show-toplevel"],
        text=True,
    ).strip())
    relative = path.resolve().relative_to(root.resolve()).as_posix()
    committed = subprocess.check_output([
        "git", "-C", str(root), "show", f"HEAD:{relative}"
    ])
    if hashlib.sha256(committed).hexdigest() != expected:
        raise RuntimeError(f"{label} committed HEAD source SHA mismatch")
    return {
        "relative_path": relative, "sha256": expected,
        "source_commit": subprocess.check_output([
            "git", "-C", str(root), "rev-parse", "HEAD"
        ], text=True).strip(),
    }


def asymmetric_survival(center: np.ndarray, scale: np.ndarray,
                        skew: np.ndarray) -> np.ndarray:
    center = np.asarray(center, dtype=np.float64)
    scale = np.asarray(scale, dtype=np.float64)
    skew = np.asarray(skew, dtype=np.float64)
    if (center.ndim != 1 or center.shape != scale.shape or center.shape != skew.shape
            or not np.isfinite(center).all() or not np.isfinite(scale).all()
            or not np.isfinite(skew).all() or (scale <= 0).any()
            or (np.abs(skew) >= 1).any()):
        raise ValueError("nonfinite or invalid center/scale/skew")
    low = GRID[None, :] < center[:, None]
    denominator = scale[:, None] * np.where(low, 1. + skew[:, None], 1. - skew[:, None])
    logits = np.clip((center[:, None] - GRID[None, :]) / denominator, -40., 40.)
    return 1. / (1. + np.exp(-logits))


def central_interval_90(center: np.ndarray, scale: np.ndarray,
                        skew: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    radius = np.log(19.) * scale
    return center - radius * (1. + skew), center + radius * (1. - skew)


def load_matched(skew_path: Path) -> tuple[pd.DataFrame, dict]:
    source53 = verify_source(SOURCE_53, SHA_53, "#53 centered and scaled predictions")
    source55 = verify_source(skew_path, SHA_55, "#55 original skew predictions")
    c53 = pd.read_csv(SOURCE_53, usecols=[
        *KEY, "local_time", "label_f", "location_f", "bscale_f",
        "candidate_scale_f", "prequential_location_f", "b_crps_f",
        "width_crps_f", "prequential_crps_f", "composite_crps_f",
    ])
    s55 = pd.read_csv(skew_path, usecols=[
        *KEY, "local_time", "selected_skew", "label_max_temp_f",
        "b_location_f", "b_scale_f", "b_crps_f", "candidate_crps_f",
        "ref48_crps_f", "secondary_ref48_skew_crps_f",
    ])
    for name, frame in (("#53", c53), ("#55", s55)):
        if len(frame) != 42657 or frame.duplicated(KEY).any():
            raise RuntimeError(f"{name} not exactly 42657 unique original keys")
        if set(frame["station"]) != set(STATIONS):
            raise RuntimeError(f"{name} frozen station population drifted")
        if frame.groupby(["station", "fold_id"]).ngroups != 28:
            raise RuntimeError(f"{name} 28 original station-fold identities drifted")
        if frame.groupby(["station", "event_local_date"]).ngroups != 814:
            raise RuntimeError(f"{name} original 814 station-dates drifted")
    i53 = c53.set_index(KEY)
    i55 = s55.set_index(KEY)
    if not i53.index.difference(i55.index).empty or not i55.index.difference(i53.index).empty:
        raise RuntimeError("different original station/fold/date/decision-time keys")
    i55 = i55.reindex(i53.index)
    for one, two, tolerance in (
        ("label_f", "label_max_temp_f", 1e-8),
        ("location_f", "b_location_f", 1e-7),
        ("bscale_f", "b_scale_f", 1e-8),
        ("b_crps_f", "b_crps_f", 1e-6),
        ("prequential_crps_f", "ref48_crps_f", 1e-6),
    ):
        diff = float(np.max(np.abs(i53[one].to_numpy(dtype=float)
                                   - i55[two].to_numpy(dtype=float))))
        if not math.isfinite(diff) or diff > tolerance:
            raise RuntimeError(f"comparator parent {one}/{two} drift {diff}")
    if not (i53["local_time"].to_numpy() == i55["local_time"].to_numpy()).all():
        raise RuntimeError("civil-local band clock mismatched")
    skew = i55["selected_skew"].to_numpy(dtype=float)
    if not np.isfinite(skew).all() or not np.isclose(
        skew[:, None], ALLOWED_SKEW[None, :], atol=1e-8, rtol=0
    ).any(axis=1).all():
        raise RuntimeError("skew coefficient not in originally frozen grid")
    out = i53.reset_index().copy()
    out["selected_skew"] = skew
    out["asymmetric_B_crps_f"] = i55["candidate_crps_f"].to_numpy(dtype=float)
    out["skew_48_bwidth_crps_f"] = i55["secondary_ref48_skew_crps_f"].to_numpy(dtype=float)
    for field in ("label_f", "prequential_location_f", "candidate_scale_f",
                  "asymmetric_B_crps_f", "skew_48_bwidth_crps_f"):
        if not np.isfinite(out[field].to_numpy(dtype=float)).all():
            raise RuntimeError(f"nonfinite source {field}")
    if (out["candidate_scale_f"] <= 0).any():
        raise RuntimeError("nonpositive calibrated width")
    return out, {"center_width": source53, "skew": source55}


def paired(daily: pd.DataFrame, column: str, n: int = 4000,
           seed: int = 20261103) -> dict:
    ci, by_station = parent.prior.station_stratified_bootstrap(daily, column, seed, n)
    return {
        "delta_f": parent.prior.mean_equal_station_date(daily, column),
        "station_date_bootstrap_ci95_f": ci,
        "joint_7day_calendar_block_ci95_f": parent.joint_calendar_week_ci(
            daily, column, n, seed=20261104
        ),
        "by_station_ci95_f": by_station,
    }


def score(rows: pd.DataFrame, spec: dict) -> tuple[pd.DataFrame, dict]:
    labels = rows["label_f"].to_numpy(dtype=float)
    center = rows["prequential_location_f"].to_numpy(dtype=float)
    width = rows["candidate_scale_f"].to_numpy(dtype=float)
    e = rows["selected_skew"].to_numpy(dtype=float)
    candidate_score = np.empty(len(rows), dtype=float)
    survival_lines = []
    for start in range(0, len(rows), 1024):
        end = min(len(rows), start + 1024)
        survival = asymmetric_survival(center[start:end], width[start:end], e[start:end])
        parent.prior.probability_masses(survival)
        candidate_score[start:end] = parent.prior.crps_grid(survival, labels[start:end])
        survival_lines.extend(
            "|".join(f"{float(value):.9f}" for value in grid_row)
            for grid_row in survival
        )
    zero_skew = e == 0
    if np.any(zero_skew):
        original = rows.loc[zero_skew, "composite_crps_f"].to_numpy(dtype=float)
        if np.max(np.abs(candidate_score[zero_skew] - original)) > 1e-8:
            raise RuntimeError("zero-skew does not exactly reproduce #53")
    result = rows.rename(columns={"composite_crps_f": "center_width_crps_f"})
    result["center_width_skew_crps_f"] = candidate_score
    result["delta_vs_center_width_f"] = (
        result["center_width_skew_crps_f"] - result["center_width_crps_f"]
    )
    result["delta_vs_skew_48_bwidth_f"] = (
        result["center_width_skew_crps_f"] - result["skew_48_bwidth_crps_f"]
    )
    result["delta_vs_B_f"] = (
        result["center_width_skew_crps_f"] - result["b_crps_f"]
    )
    result["composite_survival_40_to_110_f"] = survival_lines
    daily = result.groupby(["station", "event_local_date"],
                           as_index=False)[list(SCORING_COLS)].mean()
    paired_comparisons = {
        comparator: paired(daily, column)
        for comparator, column in (
            ("#53_center_width", "delta_vs_center_width_f"),
            ("#55_prequential_skew_Bwidth", "delta_vs_skew_48_bwidth_f"),
            ("B", "delta_vs_B_f"),
        )
    }
    group_station = {}
    for st, sub in daily.groupby("station", sort=True):
        group_station[st] = {
            "station_dates": len(sub),
            "decisions": int((result["station"] == st).sum()),
            **{c: float(sub[c].mean()) for c in SCORING_COLS},
        }
    locations = result["prequential_location_f"].to_numpy(dtype=float)
    low, high = central_interval_90(center, width, e)
    base_low, base_high = central_interval_90(center, width, np.zeros_like(e))
    central_coverage = float(np.mean((labels >= low) & (labels <= high)))
    symmetric_coverage = float(np.mean((labels >= base_low) & (labels <= base_high)))
    per_station_tail = {}
    for st in STATIONS:
        ix = (result["station"] == st).to_numpy()
        per_station_tail[st] = {
            "lower_miss_fraction": float(np.mean(labels[ix] < low[ix])),
            "upper_miss_fraction": float(np.mean(labels[ix] > high[ix])),
            "central90_coverage": float(np.mean(
                (labels[ix] >= low[ix]) & (labels[ix] <= high[ix])
            )),
        }
    p99 = {
        arm: float(np.quantile(result[column].to_numpy(dtype=float), .99))
        for arm, column in (
            ("#53", "center_width_crps_f"),
            ("#55_skew_48_Bwidth", "skew_48_bwidth_crps_f"),
            ("#59", "center_width_skew_crps_f"),
        )
    }
    delta_station = [group_station[st]["delta_vs_center_width_f"] for st in STATIONS]
    station_safety = (
        all(x <= .02 for x in delta_station)
        and all(paired_comparisons["#53_center_width"]["by_station_ci95_f"][st][0] <= 0
                for st in STATIONS)
    )
    n_station_improve = sum(x < 0 for x in delta_station)
    central_safety = (
        abs(central_coverage - .9) <= abs(symmetric_coverage - .9) + .01
    )
    tail_safety = p99["#59"] <= min(p99["#53"], p99["#55_skew_48_Bwidth"]) + .25
    core_checks = {
        "exact_committed_source_and_original_all_42657_keys": True,
        "zero_skew_matches_53_center_width": True,
        "all_probability_masses_normalized": True,
        "station_mean_and_station_CI_safety": station_safety,
        "p99_CRPS_tail_safety": tail_safety,
        "empirical_central90_error_worsens_no_more_than_1pp": central_safety,
    }
    effect_gate = all(
        paired_comparisons[compare]["delta_f"] <= -.003
        and paired_comparisons[compare]["station_date_bootstrap_ci95_f"][1] < 0
        for compare in ("#53_center_width", "#55_prequential_skew_Bwidth")
    )
    if effect_gate and n_station_improve >= 6 and all(core_checks.values()):
        verdict = "ADVANCE_FRESH_CONFIRMATION_ONLY"
    elif not effect_gate or n_station_improve < 6 or not all(core_checks.values()):
        verdict = "REJECT"
    else:
        verdict = "INCONCLUSIVE"
    by_fold = [
        {"station": st, "fold_id": int(f), "decisions": len(sub),
         **{col: float(sub[col].mean()) for col in SCORING_COLS}}
        for (st, f), sub in result.groupby(["station", "fold_id"], sort=True)
    ]
    by_time_band = [
        {"local_band": str(band), "decisions": len(sub),
         **{col: float(sub[col].mean()) for col in SCORING_COLS}}
        for band, sub in result.assign(
            local_band=result["local_time"].map(
                lambda t: "morning" if t < "09:00"
                else ("midday" if t < "14:00" else "late")
            )
        ).groupby("local_band")
    ]
    by_month = [
        {"month": str(m), "decisions": len(sub),
         **{col: float(sub[col].mean()) for col in SCORING_COLS}}
        for m, sub in result.assign(
            month=result["event_local_date"].str[:7]
        ).groupby("month")
    ]
    metrics = {
        "experiment_id": NAME,
        "board_task": 59,
        "decision_count": len(result),
        "station_dates": len(daily),
        "original_station_folds": int(result.groupby(["station", "fold_id"]).ngroups),
        "exposure": "2026 already exposed original B out-of-fold ACIS-proxy dates",
        "equal_station_date_crps_f": {
            key: parent.prior.mean_equal_station_date(daily, column)
            for key, column in (
                ("B", "b_crps_f"),
                ("prequential_48", "prequential_crps_f"),
                ("width_45", "width_crps_f"),
                ("center_width_53", "center_width_crps_f"),
                ("asymmetric_B_55", "asymmetric_B_crps_f"),
                ("asymmetric_prequential_55", "skew_48_bwidth_crps_f"),
                ("candidate_59", "center_width_skew_crps_f"),
            )
        },
        "paired_comparisons": paired_comparisons,
        "by_station": group_station,
        "by_fold": by_fold,
        "by_local_time_band": by_time_band,
        "by_month": by_month,
        "p99_row_crps_f": p99,
        "empirical_central90_coverage": {
            "#53_center_width": symmetric_coverage,
            "#59_candidate": central_coverage,
        },
        "per_station_asymmetric_lower_and_upper_misses": per_station_tail,
        "center_abs_error_p95_f": float(np.quantile(np.abs(labels-center), .95)),
        "center_error_ge5_fraction": float(np.mean(np.abs(labels-center) >= 5)),
        "safety_checks": core_checks,
        "stations_improved_against_53": n_station_improve,
        "incremental_effect_gate_pass": effect_gate,
        "verdict": verdict,
        "interpretation": "Single no-fit transfer of #55 original B-calibrated asymmetry to #53 prequential center and online width. All rows already exposed development. Exact historical source readiness and Kalshi settlement source version unverified. Even PASS is not independently confirmed or production approved.",
    }
    return result, metrics


def save(rows: pd.DataFrame, metrics: dict, source: dict) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    predictions = OUT / "predictions.csv.gz"
    with predictions.open("wb") as raw:
        with gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as output:
            rows.to_csv(output, index=False, float_format="%.12g")
    metrics_path = OUT / "metrics.json"
    metrics_path.write_bytes((json.dumps(metrics, indent=2, sort_keys=True) + "\n").encode())
    manifest = {
        "experiment": NAME,
        "registrar_sha256": sha(SPEC),
        "scorer_sha256": sha(Path(__file__)),
        "input_sources": source,
        "prediction_sha256": sha(predictions),
        "metrics_sha256": sha(metrics_path),
        "rows": len(rows),
        "verdict": metrics["verdict"],
        "weather_data_downloaded": False,
        "production_eligible": False,
    }
    (OUT / "manifest.json").write_bytes((json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode())
    print(json.dumps({
        "verdict": metrics["verdict"],
        "crps_f": metrics["equal_station_date_crps_f"],
        "delta_vs_53_f": metrics["paired_comparisons"]["#53_center_width"]["delta_f"],
        "delta_vs_55_secondary_f": metrics["paired_comparisons"]["#55_prequential_skew_Bwidth"]["delta_f"],
        "paired_ci_vs_53_f": metrics["paired_comparisons"]["#53_center_width"]["station_date_bootstrap_ci95_f"],
        "paired_ci_vs_55_secondary_f": metrics["paired_comparisons"]["#55_prequential_skew_Bwidth"]["station_date_bootstrap_ci95_f"],
        "central90_coverage": metrics["empirical_central90_coverage"],
        "safety": metrics["safety_checks"],
    }, indent=2))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skew-predictions", type=Path, required=True)
    parser.add_argument("--preflight-only", action="store_true")
    args = parser.parse_args()
    spec = json.loads(SPEC.read_text(encoding="utf-8"))
    if spec["experiment_id"] != NAME or spec["search_limit"] != 1:
        raise RuntimeError("preregistration identity changed")
    rows, source = load_matched(args.skew_predictions)
    if args.preflight_only:
        print(json.dumps({
            "status": "PASS_SOURCE_ONLY_NO_MODEL_FIT",
            "rows": len(rows),
            "station_dates": 814,
            "zero_skew_rows": int((rows["selected_skew"] == 0).sum()),
            "input_sources": source,
        }, indent=2))
        return
    if (OUT / "metrics.json").exists():
        raise RuntimeError("one-score budget already spent; refusing overwrite")
    scored, metrics = score(rows, spec)
    save(scored, metrics, source)


if __name__ == "__main__":
    main()
