"""Leakage-protected C1+B online hierarchical uncertainty recalibration.

The only input is the frozen B out-of-fold prediction artifact already tracked
in the repository. All model fitting sees *earlier station-event dates* only.
"""
from __future__ import annotations

import csv
import gzip
import hashlib
import io
import json
import math
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
NAME = "researcher4_online_width_v1"
REGISTRY = ROOT / "experiments/registry" / f"{NAME}.json"
OUT = ROOT / "reports/research" / NAME / "scored"
PREDICTIONS = ROOT / "reports/research/full_history_feature_mechanisms_v1/scored/B/predictions.csv.gz"
STATIONS = ("KATL", "KAUS", "KBOS", "KDEN", "KLAX", "KMSY", "KPHX", "KSEA")


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def canonical(value) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")


def band(local_time: str) -> int:
    hh, mm = (int(x) for x in local_time.split(":"))
    minutes = 60 * hh + mm
    if not 300 <= minutes <= 1140 or minutes % 15:
        raise ValueError("outside original 05:00-19:00 civil-local 15-minute grid")
    return 0 if minutes < 600 else (1 if minutes < 900 else 2)


def read_parent(spec: dict) -> list[dict]:
    if sha(PREDICTIONS) != spec["parent_predictions_sha256"]:
        raise RuntimeError("accepted B prediction hash changed")
    with gzip.open(PREDICTIONS, "rt", newline="", encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    if len(rows) != 42657:
        raise RuntimeError("not the frozen 42657 B rows")
    unique = set()
    grouped = defaultdict(list)
    for i, row in enumerate(rows):
        key = (row["station"], int(row["fold_id"]), row["event_local_date"], row["decision_time_utc"])
        if key in unique or row["station"] not in STATIONS:
            raise RuntimeError("duplicate or unknown parent station/fold/date/time")
        unique.add(key)
        grouped[key[:2]].append(i)
        row["band"] = band(row["local_time"])
        row["label"] = float(row["label_max_temp_f"])
        row["loc"] = float(row["candidate_location_f"])
        row["bscale"] = float(row["candidate_scale_f"])
        row["bscore"] = float(row["candidate_crps_degf"])
        if not all(math.isfinite(row[k]) for k in ("label", "loc", "bscale", "bscore")) or row["bscale"] <= 0:
            raise RuntimeError("nonfinite/invalid parent forecast")
    if len(grouped) != 28 or set(k[0] for k in grouped) != set(STATIONS):
        raise RuntimeError("parent fold identity drift")
    return rows


def scored_matrix(rows: list[dict], multipliers: np.ndarray) -> np.ndarray:
    grid = np.arange(40, 111, dtype=np.float64)
    result = np.empty((len(rows), len(multipliers)), dtype=np.float64)
    for offset in range(0, len(rows), 1024):
        part = rows[offset:offset+1024]
        loc = np.asarray([r["loc"] for r in part])
        labels = np.asarray([r["label"] for r in part])
        scale = np.asarray([r["bscale"] for r in part])
        logits = np.clip((loc[:, None, None] - grid[None, None, :]) /
                         (scale[:, None, None] * multipliers[None, :, None]), -40, 40)
        survival = 1.0 / (1.0 + np.exp(-logits))
        target = labels[:, None, None] >= grid[None, None, :]
        result[offset:offset+len(part)] = np.sum((survival-target)**2, axis=2)
    return result


def aggregate_days(rows: list[dict], matrix: np.ndarray) -> list[dict]:
    sums = {}
    for i, row in enumerate(rows):
        key = (row["station"], row["event_local_date"], row["band"])
        if key not in sums:
            sums[key] = [np.zeros(matrix.shape[1], dtype=np.float64), 0]
        sums[key][0] += matrix[i]
        sums[key][1] += 1
    return [{"station": st, "date": dt, "band": b, "mean": value/count}
            for (st, dt, b), (value, count) in sorted(sums.items())]


def choose_multiplier(days: list[dict], station: str, regime: int, cutoff: str, cfg: dict) -> tuple[int, dict]:
    """Score using only station-days strictly preceding a dated embargo cutoff."""
    valid = [d for d in days if d["band"] == regime and d["date"] < cutoff]
    count = len(valid)
    default = cfg["scale_multipliers"].index(1.0)
    diag = {"prior_station_dates_all": count, "prior_station_dates_local": 0,
            "prior_stations": 0, "multiplier": 1.0}
    if count < cfg["min_global_station_dates"]:
        return default, diag
    grouped = defaultdict(list)
    for d in valid:
        grouped[d["station"]].append(d["mean"])
    eligible = {s: np.mean(v, axis=0) for s, v in grouped.items()
                if len(v) >= cfg["min_station_dates_in_global_pool"]}
    diag["prior_stations"] = len(eligible)
    if sum(len(grouped[s]) for s in eligible) < cfg["min_global_station_dates"]:
        return default, diag
    global_score = np.mean(list(eligible.values()), axis=0)
    local = grouped.get(station, [])
    nlocal = len(local)
    diag["prior_station_dates_local"] = nlocal
    weight = (nlocal/(nlocal+cfg["station_shrinkage_pseudo_dates"])
              if nlocal >= cfg["min_station_dates_for_local"] else 0.0)
    local_score = np.mean(local, axis=0) if weight else global_score
    mult = np.asarray(cfg["scale_multipliers"], dtype=float)
    score = weight * local_score + (1-weight)*global_score + cfg["log_multiplier_quadratic_penalty_f"]*np.log(mult)**2
    idx = min(range(len(mult)), key=lambda i: (float(score[i]), abs(math.log(mult[i])), abs(mult[i]-1)))
    diag["multiplier"] = float(mult[idx])
    diag["local_weight"] = float(weight)
    return idx, diag


def station_daily(rows: list[dict], field: str) -> dict[str, dict[str, float]]:
    groups = defaultdict(lambda: defaultdict(list))
    for row in rows:
        groups[row["station"]][row["event_local_date"]].append(float(row[field]))
    return {st: {day: float(np.mean(v)) for day, v in sorted(ds.items())}
            for st, ds in sorted(groups.items())}


def bootstrap(daily: dict, seed: int, n: int) -> tuple[list[float], dict]:
    rng = np.random.default_rng(seed)
    by_station = [np.asarray(list(daily[st].values())) for st in STATIONS]
    draws = np.zeros(n)
    station_cis = {}
    for st, a in zip(STATIONS, by_station):
        sampled = a[rng.integers(0, len(a), size=(n, len(a)))].mean(axis=1)
        draws += sampled / len(STATIONS)
        station_cis[st] = [float(v) for v in np.quantile(sampled, [.025, .975])]
    return [float(v) for v in np.quantile(draws, [.025, .975])], station_cis


def summarize(out: list[dict], cfg: dict) -> dict:
    daily = station_daily(out, "delta_crps_f")
    per_station = {}
    pooled_ci, station_cis = bootstrap(daily, cfg["bootstrap_seed"], cfg["bootstrap_resamples"])
    primary = float(np.mean([np.mean(list(daily[st].values())) for st in STATIONS]))
    for st in STATIONS:
        z = [r for r in out if r["station"] == st]
        a = np.asarray([float(r["bscale_f"]) for r in z]); b = np.asarray([float(r["candidate_scale_f"]) for r in z]);
        labels = np.asarray([float(r["label_f"]) for r in z]); loc = np.asarray([float(r["location_f"]) for r in z]);
        per_station[st] = {"decisions": len(z), "station_dates": len(daily[st]),
                           "delta_crps_f": float(np.mean(list(daily[st].values()))),
                           "date_bootstrap_95pct_ci": station_cis[st],
                           # Central 90% logistic interval uses 5th/95th
                           # percentiles: +/- log(0.95/0.05) = +/- log(19).
                           "b_90pct_coverage": float(np.mean(abs(labels-loc) <= math.log(19)*a)),
                           "candidate_90pct_coverage": float(np.mean(abs(labels-loc) <= math.log(19)*b))}
    deltas = np.asarray([r["delta_crps_f"] for r in out]); b = np.asarray([r["b_crps_f"] for r in out]); cand = b+deltas
    by_band = {str(band): {"decisions": len(z), "delta_crps_f": float(np.mean([r["delta_crps_f"] for r in z]))}
               for band in (0,1,2) if (z := [r for r in out if r["band"] == band])}
    by_month = {month: {"decisions": len(z), "delta_crps_f": float(np.mean([r["delta_crps_f"] for r in z]))}
                for month in sorted({r["event_local_date"][:7] for r in out})
                if (z := [r for r in out if r["event_local_date"].startswith(month)])}
    improved = sum(v["delta_crps_f"] < 0 for v in per_station.values())
    safe_station = all(v["date_bootstrap_95pct_ci"][0] <= 0 for v in per_station.values())
    safe_coverage = all(v["candidate_90pct_coverage"] - v["b_90pct_coverage"] >= -0.03 for v in per_station.values())
    tail = float(np.quantile(cand, .99)-np.quantile(b, .99))
    passes = primary <= -.01 and pooled_ci[1] < 0 and improved >= 6 and safe_station and safe_coverage and tail <= .25
    return {"experiment_id": NAME, "verdict": "ADVANCE_FRESH_CONFIRMATION_ONLY" if passes else "REJECT_NO_PROMOTION",
            "decisions": len(out), "stations_count": len(per_station),
            "b_equal_station_date_crps_f": float(np.mean([np.mean(list(station_daily(out,"b_crps_f")[s].values())) for s in STATIONS])),
            "candidate_minus_b_equal_station_date_crps_f": primary,
            "bootstrap_95pct_ci_f": pooled_ci,
            "stations_improved": improved, "station_safety_pass": safe_station,
            "station_coverage_safety_pass": safe_coverage, "delta_p99_crps_f": tail,
            "advance_gate_pass": passes, "stations": per_station,
            "by_band": by_band, "by_month": by_month,
            "no_market_inputs": True, "no_data_downloads": True,
            "limitations": "Previously exposed 2026 OOF scores on historical assumed-available data, ACIS proxy outcome; no settled Kalshi truth or execution evidence"}


def deterministic_gzip(path: Path, rows: list[dict]) -> None:
    with path.open("wb") as stream:
        with gzip.GzipFile(filename="", fileobj=stream, mode="wb", mtime=0) as compressed:
            with io.TextIOWrapper(compressed, encoding="utf-8", newline="") as text:
                writer = csv.DictWriter(text, fieldnames=list(rows[0]), lineterminator="\n")
                writer.writeheader()
                writer.writerows(rows)


def main() -> dict:
    spec = json.loads(REGISTRY.read_text(encoding="utf-8"))
    if spec["state"] != "frozen_before_development_scoring" or spec["experiment_id"] != NAME:
        raise RuntimeError("missing frozen registration")
    cfg = spec["model"]
    rows = read_parent(spec)
    mult = np.asarray(cfg["scale_multipliers"])
    matrix = scored_matrix(rows, mult)
    baseline_index = cfg["scale_multipliers"].index(1.0)
    reference = np.asarray([r["bscore"] for r in rows])
    if not np.allclose(matrix[:, baseline_index], reference, atol=1e-8, rtol=0):
        raise RuntimeError(f"parent CRPS reproduction failure, max difference={np.max(abs(matrix[:,baseline_index]-reference))}")
    days = aggregate_days(rows, matrix)
    groups = defaultdict(list)
    for i,r in enumerate(rows):
        groups[(r["station"], int(r["fold_id"]))].append(i)
    predictions = [None]*len(rows)
    folds = []
    for (station, fold_id), indices in sorted(groups.items()):
        start = min(rows[i]["event_local_date"] for i in indices)
        cutoff = (date.fromisoformat(start) - timedelta(days=7)).isoformat()
        selected = {}
        for b in (0,1,2):
            idx, diag = choose_multiplier(days, station, b, cutoff, cfg)
            selected[b] = (idx, diag)
        for i in indices:
            r = rows[i]; selected_index, _ = selected[r["band"]]
            multiplier = float(mult[selected_index])
            score = float(matrix[i, selected_index]); delta = score-r["bscore"]
            predictions[i] = {"station": station, "fold_id": fold_id,
                              "event_local_date": r["event_local_date"], "decision_time_utc": r["decision_time_utc"],
                              "local_time": r["local_time"], "band": r["band"],
                              "training_date_exclusive_upper_bound": cutoff,
                              "location_f": r["loc"], "label_f": r["label"],
                              "bscale_f": r["bscale"], "scale_multiplier": multiplier,
                              "candidate_scale_f": float(r["bscale"]*multiplier),
                              "b_crps_f": r["bscore"], "candidate_crps_f": score,
                              "delta_crps_f": delta}
        folds.append({"station": station, "fold_id": fold_id, "test_start": start,
                      "training_date_exclusive_upper_bound": cutoff,
                      "rows": len(indices), "band_decisions": {str(b): selected[b][1] for b in (0,1,2)}})
        print(f"{station} fold {fold_id}: {len(indices)} keys, causal width factors {[selected[b][1]['multiplier'] for b in (0,1,2)]}", flush=True)
    if any(x is None for x in predictions):
        raise RuntimeError("missing scored prediction row")
    metrics = summarize(predictions, cfg)
    OUT.mkdir(parents=True,exist_ok=True)
    pred = OUT/"predictions.csv.gz"
    deterministic_gzip(pred,predictions)
    fold_file = OUT/"folds.json"; fold_file.write_bytes(canonical(folds))
    met = OUT/"metrics.json"; met.write_bytes(canonical(metrics))
    manifest = {"experiment_id": NAME, "registry_sha256": sha(REGISTRY),
                "program_sha256": sha(Path(__file__)), "parent_predictions_sha256": sha(PREDICTIONS),
                "parent_scores_reproduced": len(rows), "folds": len(folds),
                "verdict": metrics["verdict"], "artifacts": {
                    p.name: {"sha256": sha(p), "bytes": p.stat().st_size}
                    for p in (pred, fold_file, met)},
                "outcome_leakage_detected": False, "downloaded_data": False, "market_used": False}
    (OUT/"manifest.json").write_bytes(canonical(manifest))
    return metrics


if __name__ == "__main__":
    result = main()
    print(json.dumps({x:result[x] for x in ("verdict","decisions","b_equal_station_date_crps_f","candidate_minus_b_equal_station_date_crps_f","bootstrap_95pct_ci_f","stations_improved","advance_gate_pass")},indent=2))
