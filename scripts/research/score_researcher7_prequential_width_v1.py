"""Frozen #53 experiment: combine committed #48 prequential center with #45 width.

The scorer trains nothing. It only reads three SHA-pinned existing local
development prediction artifacts and scores the single preregistered joint
logistic distribution on their exact overlapping decision keys.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
import subprocess
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import score_researcher7_composite_center_width_v1 as prior  # noqa: E402

EXPERIMENT = "researcher7_prequential_width_v1"
SPEC = ROOT / "experiments/registry" / f"{EXPERIMENT}.json"
WIDTH = ROOT / "reports/research/researcher4_online_width_v1/scored/predictions.csv.gz"
B = ROOT / "reports/research/full_history_feature_mechanisms_v1/scored/B/predictions.csv.gz"
OUT = ROOT / "reports/research" / EXPERIMENT / "scored"
KEY = prior.KEY
STATIONS = prior.STATIONS
GRID = prior.GRID
COMPONENT_COLUMNS = KEY + [
    "local_time", "label_max_temp_f", "b_location_f", "candidate_location_f",
    "b_scale_f", "b_crps_f", "candidate_crps_f",
]
SCORE_COLUMNS = ["b_crps_f", "width_crps_f", "prequential_crps_f",
                 "composite_crps_f", "delta_vs_b_f", "delta_vs_width_f",
                 "delta_vs_prequential_f"]


def check_committed_blob(source: Path, expected: str) -> dict:
    """Refuse mutable-only source artifacts and require Git HEAD blob parity."""
    source = source.resolve()
    git_root = Path(subprocess.check_output(
        ["git", "-C", str(source.parent), "rev-parse", "--show-toplevel"], text=True
    ).strip())
    relative = source.relative_to(git_root).as_posix()
    blob = subprocess.check_output(["git", "-C", str(git_root),
                                    "show", f"HEAD:{relative}"])
    blob_sha = hashlib.sha256(blob).hexdigest()
    if blob_sha != expected:
        raise RuntimeError("prequential source lacks a committed SHA-matching Git artifact")
    prior.check_hash(source, expected, "#48 committed OOF center")
    head = subprocess.check_output(["git", "-C", str(git_root), "rev-parse", "HEAD"],
                                   text=True).strip()
    return {"relative_path": relative, "source_commit": head, "sha256": blob_sha}


def load(spec: dict, prequential_path: Path) -> tuple[pd.DataFrame, dict]:
    hashes = spec["input_hashes"]
    prior.check_hash(B, hashes["original_b"], "frozen original B")
    prior.check_hash(WIDTH, hashes["width_45"], "frozen #45 width")
    source_info = check_committed_blob(prequential_path, hashes["prequential_48"])
    width = pd.read_csv(WIDTH)
    preq = pd.read_csv(prequential_path, usecols=COMPONENT_COLUMNS)
    for label, frame in (("width", width), ("prequential", preq)):
        if len(frame) != 42657 or frame.duplicated(KEY).any():
            raise RuntimeError(f"{label} original key population incorrect or duplicate")
        if set(frame["station"]) != set(STATIONS):
            raise RuntimeError(f"{label} station population changed")
        if frame.groupby(["station", "fold_id"]).ngroups != 28:
            raise RuntimeError(f"{label} original 28 station folds changed")
        if frame.groupby(["station", "event_local_date"]).ngroups != 814:
            raise RuntimeError(f"{label} original 814 station dates changed")
    wi = width.set_index(KEY)
    pi = preq.set_index(KEY)
    if not wi.index.difference(pi.index).empty or not pi.index.difference(wi.index).empty:
        raise RuntimeError("frozen #45/#48 station/fold/date/time keys differ")
    pi = pi.reindex(wi.index)
    for w, p, tolerance in (
        ("location_f", "b_location_f", 1e-7),
        ("bscale_f", "b_scale_f", 1e-7),
        ("label_f", "label_max_temp_f", 1e-8),
        ("b_crps_f", "b_crps_f", 1e-7),
    ):
        error = float(np.max(np.abs(wi[w].to_numpy(dtype=float) -
                                    pi[p].to_numpy(dtype=float))))
        if not math.isfinite(error) or error > tolerance:
            raise RuntimeError(f"#45/#48 original B disagreement {w}/{p}: {error}")
    if not (wi["local_time"].to_numpy() == pi["local_time"].to_numpy()).all():
        raise RuntimeError("local decision clock disagreement")
    result = wi.reset_index()
    result["prequential_location_f"] = pi["candidate_location_f"].to_numpy(dtype=float)
    result["prequential_crps_stored_f"] = pi["candidate_crps_f"].to_numpy(dtype=float)
    locscale = result[["location_f", "bscale_f", "candidate_scale_f", "prequential_location_f"]]
    if not np.isfinite(locscale.to_numpy(dtype=float)).all():
        raise RuntimeError("nonfinite center/scale")
    if (result[["bscale_f", "candidate_scale_f"]] <= 0).to_numpy().any():
        raise RuntimeError("nonpositive probability width")
    return result, source_info


def joint_calendar_week_ci(daily: pd.DataFrame, column: str,
                           draws: int = 4000, seed: int = 20261104) -> list[float]:
    """Resample all stations together by 7-day calendar blocks; secondary only."""
    start = date.fromisoformat(daily["event_local_date"].min())
    elapsed = [((date.fromisoformat(value) - start).days // 7)
               for value in daily["event_local_date"]]
    frame = daily.assign(block=elapsed)
    n_blocks = max(elapsed) + 1
    sums = np.zeros((n_blocks, len(STATIONS)), dtype=float)
    counts = np.zeros((n_blocks, len(STATIONS)), dtype=float)
    for (block, station), subset in frame.groupby(["block", "station"]):
        ix = STATIONS.index(station)
        sums[block, ix] = float(subset[column].sum())
        counts[block, ix] = len(subset)
    rng = np.random.default_rng(seed)
    results = []
    for indices in rng.integers(0, n_blocks, size=(draws, n_blocks)):
        total = sums[indices].sum(axis=0)
        count = counts[indices].sum(axis=0)
        if np.any(count == 0):
            continue
        results.append(float(np.mean(total / count)))
    if len(results) < 0.95 * draws:
        raise RuntimeError("not enough week-bootstrap draws cover all stations")
    return [float(x) for x in np.quantile(results, [0.025, 0.975])]


def score(frame: pd.DataFrame, spec: dict) -> tuple[pd.DataFrame, dict]:
    n = len(frame)
    labels = frame["label_f"].to_numpy(dtype=float)
    locations = {
        "b": frame["location_f"].to_numpy(dtype=float),
        "width": frame["location_f"].to_numpy(dtype=float),
        "prequential": frame["prequential_location_f"].to_numpy(dtype=float),
        "composite": frame["prequential_location_f"].to_numpy(dtype=float),
    }
    scales = {
        "b": frame["bscale_f"].to_numpy(dtype=float),
        "width": frame["candidate_scale_f"].to_numpy(dtype=float),
        "prequential": frame["bscale_f"].to_numpy(dtype=float),
        "composite": frame["candidate_scale_f"].to_numpy(dtype=float),
    }
    scores = {name: np.empty(n, dtype=float) for name in locations}
    survival = []
    for start in range(0, n, 1024):
        end = min(n, start + 1024)
        for name in locations:
            prob = prior.logistic_survival(locations[name][start:end],
                                           scales[name][start:end])
            if name == "composite":
                prior.probability_masses(prob)
                survival.extend("|".join(f"{p:.9f}" for p in row) for row in prob)
            scores[name][start:end] = prior.crps_grid(prob, labels[start:end])
    # These are source-identity checks, not an independent audit of their models.
    for name, saved in (("b", "b_crps_f"), ("width", "candidate_crps_f"),
                        ("prequential", "prequential_crps_stored_f")):
        max_error = float(np.max(np.abs(scores[name] - frame[saved].to_numpy(dtype=float))))
        if max_error > 1e-6 or not math.isfinite(max_error):
            raise RuntimeError(f"saved {name} CRPS cannot be reproduced: {max_error}")

    rows = frame[KEY + ["local_time", "band", "label_f", "location_f", "bscale_f",
                        "candidate_scale_f", "prequential_location_f"]].copy()
    for name, score_values in scores.items():
        rows[f"{name}_crps_f"] = score_values
    for name in ("b", "width", "prequential"):
        rows[f"delta_vs_{name}_f"] = scores["composite"] - scores[name]
    rows["composite_survival_40_to_110_f"] = survival
    daily = rows.groupby(["station", "event_local_date"], as_index=False)[SCORE_COLUMNS].mean()

    priors = {}
    seed = spec["bootstrap"]["seed"]
    draws = spec["bootstrap"]["station_date_within_station_draws"]
    for component in ("b", "width", "prequential"):
        delta = f"delta_vs_{component}_f"
        ci, individual = prior.station_stratified_bootstrap(daily, delta, seed, draws)
        priors[component] = {
            "delta_f": prior.mean_equal_station_date(daily, delta),
            "station_date_ci95_f": ci,
            "joint_7day_calendar_block_ci95_f": joint_calendar_week_ci(daily, delta),
            "by_station_ci95_f": individual,
        }

    station = {}
    for st, chunk in daily.groupby("station", sort=True):
        station[st] = {"station_dates": int(len(chunk)),
                       "decisions": int((rows.station == st).sum()),
                       **{x: float(chunk[x].mean()) for x in SCORE_COLUMNS}}
    p99 = {name: float(np.quantile(s, .99)) for name, s in scores.items()}
    p95_abs = {name: float(np.quantile(np.abs(labels-locations[name]), .95))
               for name in locations}
    gross_error = {name: float(np.mean(np.abs(labels-locations[name]) >= 5))
                   for name in locations}
    mean_absolute_error = {name: float(np.mean(np.abs(labels-locations[name])))
                           for name in locations}
    coverage = {name: float(np.mean(
        np.abs(labels-locations[name]) <= np.log(19)*scales[name]
    )) for name in locations}
    best_calibration_error = min(abs(coverage[name] - .9)
                                 for name in ("width", "prequential"))
    safety = {
        "station_delta_le_0p02_against_every_component": all(
            station[st][f"delta_vs_{comparator}_f"] <= .02
            for st in STATIONS for comparator in ("b", "width", "prequential")
        ),
        "p99_no_worse_than_best_component_plus_0p25": (
            p99["composite"] <= min(p99["width"], p99["prequential"]) + .25
        ),
        "central90_calibration_error_within_3pp_best_component": (
            abs(coverage["composite"] - .9) <= best_calibration_error + .03
        ),
        "exact_keys_hashes_source_score_and_integer_masses": True,
    }
    if (all(priors[x]["delta_f"] <= -.005 and priors[x]["station_date_ci95_f"][1] < 0
            for x in ("width", "prequential"))
        and sum(station[s]["delta_vs_b_f"] < 0 for s in STATIONS) >= 6
        and all(safety.values())):
        verdict = "ADVANCE_FRESH_CONFIRMATION_ONLY"
    elif (any(priors[x]["delta_f"] > -.005 for x in ("width", "prequential"))
          or not all(safety.values())
          or sum(station[s]["delta_vs_b_f"] < 0 for s in STATIONS) < 6):
        verdict = "REJECT"
    else:
        verdict = "INCONCLUSIVE"

    metrics = {
        "experiment_id": EXPERIMENT,
        "board_task": 53,
        "status": "EXPOSED_ACIS_PROXY_DEVELOPMENT_ONLY",
        "original_42k_decisions": n,
        "station_dates": len(daily),
        "station_folds": int(rows.groupby(["station", "fold_id"]).ngroups),
        "station_date_crps_f": {
            x: prior.mean_equal_station_date(daily, f"{x}_crps_f")
            for x in locations
        },
        "primary_paired": priors,
        "station": station,
        "safety": safety,
        "center_mean_absolute_error_f": mean_absolute_error,
        "center_p95_abs_error_f": p95_abs,
        "center_error_ge_5f_fraction": gross_error,
        "p99_row_crps_f": p99,
        "central_90pct_empirical_coverage": coverage,
        "by_fold": [
            {"station": st, "fold_id": int(f), "decisions": len(group),
             **{column: float(group[column].mean()) for column in SCORE_COLUMNS}}
            for (st, f), group in rows.groupby(["station", "fold_id"], sort=True)
        ],
        "by_month": [
            {"month": str(month), "decisions": len(block),
             **{column: float(block[column].mean()) for column in SCORE_COLUMNS}}
            for month, block in rows.assign(month=rows["event_local_date"].str[:7])
                                   .groupby("month", sort=True)
        ],
        "by_civil_local_time_band": [
            {"band": int(band), "decisions": len(group),
             **{column: float(group[column].mean()) for column in SCORE_COLUMNS}}
            for band, group in rows.groupby("band", sort=True)
        ],
        "verdict": verdict,
        "limitations": [
            "Task #48 has not received external model approval; this is Researcher 7 owner experiment, not a source-model audit.",
            "All dates are exposed previous-development 2026 ACIS proxy labels, with unverified historical source receipt; bootstrap CI is not an independent holdout.",
            "No event-specific Kalshi settlement source/quote/fee/fill evidence, no live execution or model promotion.",
            "Previous task #50 used noncompliant #42 in-sample residual target; prior 0.883200F is contextual only and does not qualify as accepted deployment baseline."
        ],
    }
    return rows, metrics


def save(rows: pd.DataFrame, metrics: dict, source: Path, source_info: dict) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    predictions = OUT / "predictions.csv.gz"
    with predictions.open("wb") as raw:
        with gzip.GzipFile(fileobj=raw, mode="wb", mtime=0, filename="") as file:
            rows.to_csv(file, index=False, float_format="%.12g")
    metrics_path = OUT / "metrics.json"
    # Stable platform-independent LF for Git byte identity and auditability.
    metrics_path.write_bytes((json.dumps(metrics, indent=2, sort_keys=True) + "\n").encode())
    manifest = {
        "experiment": EXPERIMENT,
        "registry_sha256": prior.sha256(SPEC),
        "scorer_sha256": prior.sha256(Path(__file__)),
        "source_commit": source_info["source_commit"],
        "source_relpath": source_info["relative_path"],
        "source_sha256": source_info["sha256"],
        "width_sha256": prior.sha256(WIDTH),
        "b_sha256": prior.sha256(B),
        "predictions_sha256": prior.sha256(predictions),
        "metrics_sha256": prior.sha256(metrics_path),
        "rows": len(rows),
        "score_status": metrics["verdict"],
        "new_data_downloaded": False,
        "production_qualified": False,
    }
    (OUT / "manifest.json").write_bytes((json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode())
    print(json.dumps({
        "result": metrics["verdict"],
        "station_date_crps": metrics["station_date_crps_f"],
        "paired_delta": {k: v["delta_f"] for k, v in metrics["primary_paired"].items()},
        "paired_date_ci": {k: v["station_date_ci95_f"] for k, v in metrics["primary_paired"].items()},
        "safety": metrics["safety"],
        "output": str(OUT),
    }, indent=2))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prequential-predictions", required=True, type=Path)
    parser.add_argument("--preflight-only", action="store_true")
    args = parser.parse_args()
    spec = json.loads(SPEC.read_text(encoding="utf-8"))
    if spec["experiment_id"] != EXPERIMENT or spec["search_limit"] != 1:
        raise RuntimeError("registration identity or search budget mismatch")
    rows, committed = load(spec, args.prequential_predictions)
    if args.preflight_only:
        print(json.dumps({"status": "PASS", "rows": len(rows), "station_dates": 814,
                          "source_commit": committed["source_commit"],
                          "hashes": spec["input_hashes"]}))
        return
    if (OUT / "metrics.json").exists():
        raise RuntimeError("one-score budget already spent; refusing a second score")
    scored, metrics = score(rows, spec)
    save(scored, metrics, args.prequential_predictions, committed)


if __name__ == "__main__":
    main()
