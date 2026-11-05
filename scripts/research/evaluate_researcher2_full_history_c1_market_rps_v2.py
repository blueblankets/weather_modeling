#!/usr/bin/env python3
"""Fixed-output D011 RPS comparison for paired full/short history C1 arms."""
from __future__ import annotations
import argparse, hashlib, io, json, math, subprocess
from pathlib import Path
from typing import Any
import numpy as np
import pandas as pd

EXPERIMENT_ID = "researcher2_full_history_c1_market_rps_v2"
CANDIDATE_COMMIT = "a18556cc2bab79acc030aa40151d443157a21577"
CANDIDATE_PATH = "reports/research/full_history_c1_baseline_v1/scored/predictions.csv.gz"
CANDIDATE_SHA256 = "3d067a6cea0da81163cf436423f52835c953de3b406254fd9c824c31fd91d489"
CANDIDATE_BYTES = 3_187_562
CANDIDATE_ROWS = 42_657
BENCHMARK_COMMIT = "79768185f2a97ed9381e2f9e6b3c033eff791c9a"
BENCHMARK_PATH = "reports/research/weather_vs_kalshi_root_cause_audit_v1/decomposition_rows.csv.gz"
BENCHMARK_SHA256 = "0f6cf97fc4f069cf2d598253f0abe1a6fab0c1ae8e67950d9a828e8de1331f77"
BENCHMARK_BYTES = 16_518_194
BENCHMARK_ROWS = 31_412
EXPECTED_OVERLAP, EXPECTED_FALLBACK = 29_979, 1_433
STATIONS = ("KATL", "KAUS", "KBOS", "KDEN", "KLAX", "KMSY", "KPHX", "KSEA")
KEYS = ["station", "event_local_date", "decision_time_utc"]
SEED, REPLICATES = 20261104, 20_000
REGISTRY_PATH = Path("experiments/registry/researcher2_full_history_c1_market_rps_v2.json")
SCRIPT_PATH = Path("scripts/research/evaluate_researcher2_full_history_c1_market_rps_v2.py")
OUT = Path("reports/research/researcher2_full_history_c1_market_rps_v2")


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def blob(root: Path, commit: str, path: str) -> bytes:
    return subprocess.run(["git", "show", f"{commit}:{path}"], cwd=root, check=True,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE).stdout


def verified_blob(root: Path, commit: str, path: str, digest: str, size: int, label: str) -> bytes:
    data = blob(root, commit, path)
    if len(data) != size or sha(data) != digest:
        raise ValueError(f"{label} identity mismatch")
    return data


def write_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temp.replace(path)


def frozen_protocol(root: Path) -> dict[str, Any]:
    state = subprocess.run(["git", "status", "--porcelain"], cwd=root, check=True,
                           capture_output=True, text=True).stdout
    if state.strip():
        raise ValueError("frozen score requires a clean committed worktree")
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, check=True,
                          capture_output=True, text=True).stdout.strip()
    reg = blob(root, head, REGISTRY_PATH.as_posix())
    code = blob(root, head, SCRIPT_PATH.as_posix())
    parsed = json.loads(reg)
    if parsed.get("experiment_id") != EXPERIMENT_ID or parsed.get("status") != "PREDECLARED":
        raise ValueError("registry is not the frozen pre-score declaration")
    if parsed.get("scorer", {}).get("sha256") != sha(code):
        raise ValueError("scorer differs from its frozen registry")
    return {"head": head, "registry_sha256": sha(reg), "scorer_sha256": sha(code)}


def keys(frame: pd.DataFrame) -> pd.DataFrame:
    out = frame.copy()
    out["station"] = out["station"].astype(str)
    out["event_local_date"] = out["event_local_date"].astype(str)
    out["decision_time_utc"] = pd.to_datetime(out["decision_time_utc"], utc=True, errors="raise")
    return out


def vector(token: Any, label: str) -> list[float]:
    try:
        result = [float(part) for part in str(token).split("|")]
    except (ValueError, TypeError) as exc:
        raise ValueError(f"{label} is not pipe-delimited numeric data") from exc
    check_vector(result, label)
    return result


def check_vector(values: list[float] | np.ndarray, label: str) -> None:
    if len(values) != 6 or not all(math.isfinite(float(x)) for x in values):
        raise ValueError(f"{label} must contain six finite probabilities")
    if min(values) < -1e-12 or max(values) > 1 + 1e-12:
        raise ValueError(f"{label} lies outside [0,1]")
    if not math.isclose(float(sum(values)), 1.0, rel_tol=0, abs_tol=2e-9):
        raise ValueError(f"{label} does not sum to one")


def survival(location: float, scale: float, k: int) -> float:
    if not math.isfinite(location) or not math.isfinite(scale) or scale <= 0:
        raise ValueError("location and positive scale must be finite")
    z = (location - k) / scale
    if z >= 0:
        return 1.0 / (1.0 + math.exp(-z))
    ez = math.exp(z)
    return ez / (1.0 + ez)


def bracket_probs(location: float, scale: float, row: Any) -> list[float]:
    kinds = str(row["contract_strike_types"]).split("|")
    floors = str(row["contract_floor_strikes"]).split("|")
    caps = str(row["contract_cap_strikes"]).split("|")
    if not (len(kinds) == len(floors) == len(caps) == 6):
        raise ValueError("each benchmark key must have six ordered contracts")
    def as_int(token: str) -> int | None:
        if token.strip().lower() in {"", "none", "nan", "null"}:
            return None
        return int(round(float(token)))
    probs = []
    for kind, flo, cap in zip(kinds, floors, caps, strict=True):
        flo, cap, kind = as_int(flo), as_int(cap), kind.lower()
        if kind == "less" and cap is not None:
            p = 1.0 - survival(location, scale, cap)
        elif kind == "between" and flo is not None and cap is not None:
            p = survival(location, scale, flo) - survival(location, scale, cap + 1)
        elif kind == "greater" and flo is not None:
            p = survival(location, scale, flo + 1)
        else:
            raise ValueError(f"invalid D011 bracket {kind}")
        probs.append(float(p))
    if min(probs) < -1e-12:
        raise ValueError("D011 mapping produced negative mass")
    probs = [max(0.0, x) for x in probs]
    check_vector(probs, "D011 distribution")
    return probs


def arm_probs(row: Any, arm: str, fallback: list[float]) -> list[float]:
    loc, scale = row.get(f"{arm}_location_f"), row.get(f"{arm}_scale_f")
    if pd.isna(loc) or pd.isna(scale):
        check_vector(fallback, f"{arm} fallback")
        return list(fallback)
    return bracket_probs(float(loc), float(scale), row)


def rps(probs: list[float], winner: int) -> float:
    check_vector(probs, "RPS input")
    if not 0 <= int(winner) < 6:
        raise ValueError("winner index must be in [0,5]")
    c, score = 0.0, 0.0
    for i in range(5):
        c += probs[i]
        score += (c - float(int(winner) <= i)) ** 2
    return score / 5.0


def read_frames(root: Path, with_outcomes: bool) -> tuple[pd.DataFrame, pd.DataFrame]:
    cblob = verified_blob(root, CANDIDATE_COMMIT, CANDIDATE_PATH,
                          CANDIDATE_SHA256, CANDIDATE_BYTES, "candidate")
    candidate = pd.read_csv(io.BytesIO(cblob), compression="gzip", low_memory=False,
        usecols=KEYS + ["short_location_f", "short_scale_f", "full_location_f", "full_scale_f"])
    bblob = verified_blob(root, BENCHMARK_COMMIT, BENCHMARK_PATH,
                          BENCHMARK_SHA256, BENCHMARK_BYTES, "benchmark")
    cols = KEYS + ["contract_strike_types", "contract_floor_strikes",
                   "contract_cap_strikes", "c1_fixed_probabilities"]
    if with_outcomes:
        cols += ["winner_index", "market_probabilities", "c1_fixed_rps",
                 "market_rps", "local_time_band"]
    benchmark = pd.read_csv(io.BytesIO(bblob), compression="gzip", low_memory=False, usecols=cols)
    return keys(candidate), keys(benchmark)


def validate_join(candidate: pd.DataFrame, benchmark: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, Any]]:
    if len(candidate) != CANDIDATE_ROWS or len(benchmark) != BENCHMARK_ROWS:
        raise ValueError("frozen input row count changed")
    if candidate[KEYS].duplicated().any() or benchmark[KEYS].duplicated().any():
        raise ValueError("duplicate frozen decision key")
    if sorted(candidate.station.unique()) != list(STATIONS) or sorted(benchmark.station.unique()) != list(STATIONS):
        raise ValueError("frozen eight-station scope changed")
    joined = benchmark.merge(candidate, on=KEYS, how="left", validate="one_to_one", indicator=True)
    overlap = int(joined["_merge"].eq("both").sum())
    fallback = int(joined["_merge"].eq("left_only").sum())
    if (overlap, fallback) != (EXPECTED_OVERLAP, EXPECTED_FALLBACK):
        raise ValueError("key overlap/fallback changed from frozen preflight")
    matched = joined.loc[joined["_merge"].eq("both")]
    numeric = ["short_location_f", "short_scale_f", "full_location_f", "full_scale_f"]
    if not np.isfinite(matched[numeric].to_numpy(dtype=float)).all():
        raise ValueError("matched candidate parameters are not finite")
    if (matched[["short_scale_f", "full_scale_f"]].to_numpy(dtype=float) <= 0).any():
        raise ValueError("matched model scale is not positive")
    for val in joined["c1_fixed_probabilities"]:
        vector(val, "benchmark C1 fallback")
    for _, row in joined.iterrows():
        fallback_vector = vector(row["c1_fixed_probabilities"], "benchmark C1 fallback")
        arm_probs(row, "short", fallback_vector)
        arm_probs(row, "full", fallback_vector)
    support = {s: int((matched.station == s).sum()) for s in STATIONS}
    if any(n == 0 for n in support.values()):
        raise ValueError("overlap must include all stations")
    coverage = {
        "candidate_rows": len(candidate), "candidate_unique_keys": len(candidate),
        "benchmark_rows": len(benchmark), "benchmark_unique_keys": len(benchmark),
        "exact_overlap_rows": overlap,
        "benchmark_rows_using_identical_c1_fallback_for_both_arms": fallback,
        "candidate_only_rows_outside_market_benchmark": len(candidate) - overlap,
        "overlap_by_station": support,
    }
    return joined.drop(columns=["_merge"]), coverage


def run_preflight(root: Path) -> dict[str, Any]:
    protocol = frozen_protocol(root)
    candidate, benchmark = read_frames(root, with_outcomes=False)
    _, coverage = validate_join(candidate, benchmark)
    result = {
        "schema_version": 1, "experiment_id": EXPERIMENT_ID,
        "status": "PRE_SCORE_VALIDATION_PASS",
        "protocol_commit": protocol["head"],
        "registry_sha256": protocol["registry_sha256"],
        "scorer_sha256": protocol["scorer_sha256"],
        "candidate_sha256": CANDIDATE_SHA256, "benchmark_sha256": BENCHMARK_SHA256,
        "coverage": coverage,
        "outcome_columns_loaded": False, "score_attempt_started": False,
        "decision": "Frozen inputs, exact key counts, support and saved distributions pass; ready for one score.",
    }
    write_json(OUT / "PRE_SCORE_VALIDATION.json", result)
    return result


def equal_date_summary(frame: pd.DataFrame, cols: list[str]) -> dict[str, Any]:
    daily = frame.groupby(["station", "event_local_date"], sort=True)[cols].mean().reset_index()
    stations = daily.groupby("station", sort=True)[cols].mean()
    if tuple(stations.index) != tuple(sorted(STATIONS)):
        raise ValueError("all eight stations must remain in each aggregate")
    mean = stations.mean()
    return {
        "station_date_count": int(len(daily)),
        "means": {c: float(mean[c]) for c in cols},
        "by_station": {str(st): {c: float(row[c]) for c in cols} for st, row in stations.iterrows()},
    }


def bootstrap(frame: pd.DataFrame, cols: list[str]) -> dict[str, list[float]]:
    daily = frame.groupby(["station", "event_local_date"], sort=True)[cols].mean().reset_index()
    rng = np.random.default_rng(SEED)
    draws = np.zeros((REPLICATES, len(cols)), dtype=float)
    for st in sorted(STATIONS):
        values = daily.loc[daily.station.eq(st), cols].to_numpy(dtype=float)
        if not len(values):
            raise ValueError(f"no station-date rows for {st}")
        idx = rng.integers(0, len(values), size=(REPLICATES, len(values)))
        draws += values[idx].mean(axis=1)[:, None] / len(STATIONS)
    return {c: [float(q) for q in np.quantile(draws[:, j], [0.025, 0.975])]
            for j, c in enumerate(cols)}


def grouped(frame: pd.DataFrame, cols: list[str], by: str) -> dict[str, Any]:
    return {str(name): {"rows": int(len(part)), **equal_date_summary(part, cols)}
            for name, part in frame.groupby(by, sort=True, dropna=False)}


def run_score(root: Path) -> dict[str, Any]:
    if (OUT / "score_attempt.json").exists():
        raise ValueError("score attempt already exists; only one score is allowed")
    protocol = frozen_protocol(root)
    pre = json.loads((OUT / "PRE_SCORE_VALIDATION.json").read_text(encoding="utf-8"))
    if pre.get("status") != "PRE_SCORE_VALIDATION_PASS":
        raise ValueError("committed pre-score validation is missing or failed")
    if pre.get("protocol_commit") not in subprocess.run(
        ["git", "rev-list", "--all"], cwd=root, check=True, capture_output=True, text=True
    ).stdout.splitlines():
        raise ValueError("pre-score validation is not committed")
    write_json(OUT / "score_attempt.json", {
        "schema_version": 1, "experiment_id": EXPERIMENT_ID,
        "status": "SCORE_STARTED", "protocol_commit": protocol["head"],
        "candidate_sha256": CANDIDATE_SHA256, "benchmark_sha256": BENCHMARK_SHA256,
        "candidate_label_columns_loaded": False,
    })
    candidate, benchmark = read_frames(root, with_outcomes=True)
    frame, coverage = validate_join(candidate, benchmark)
    score_cols = ["full_rps", "short_rps", "c1_rps", "midpoint_rps"]
    vals = {c: [] for c in score_cols}
    c1_err, mid_err = [], []
    for _, row in frame.iterrows():
        winner = float(row["winner_index"])
        if not winner.is_integer():
            raise ValueError("winner index is not an integer")
        winner = int(winner)
        c1 = vector(row["c1_fixed_probabilities"], "benchmark C1")
        mid = vector(row["market_probabilities"], "normalized midpoint")
        full = arm_probs(row, "full", c1)
        short = arm_probs(row, "short", c1)
        vals["full_rps"].append(rps(full, winner))
        vals["short_rps"].append(rps(short, winner))
        vals["c1_rps"].append(rps(c1, winner))
        vals["midpoint_rps"].append(rps(mid, winner))
        c1_err.append(abs(rps(c1, winner) - float(row["c1_fixed_rps"])))
        mid_err.append(abs(rps(mid, winner) - float(row["market_rps"])))
    if max(c1_err) > 2e-12 or max(mid_err) > 2e-12:
        raise ValueError("reconstructed benchmark C1 or midpoint RPS exceeds 2e-12 tolerance")
    for col, data in vals.items():
        frame[col] = data
    frame["full_minus_short_rps"] = frame.full_rps - frame.short_rps
    frame["full_minus_c1_rps"] = frame.full_rps - frame.c1_rps
    frame["short_minus_c1_rps"] = frame.short_rps - frame.c1_rps
    frame["full_minus_midpoint_rps"] = frame.full_rps - frame.midpoint_rps
    frame["short_minus_midpoint_rps"] = frame.short_rps - frame.midpoint_rps
    frame["winner_group"] = np.where(frame.winner_index.astype(int).isin([0, 5]), "open_tail", "interior")
    deltas = ["full_minus_short_rps", "full_minus_c1_rps", "short_minus_c1_rps",
              "full_minus_midpoint_rps", "short_minus_midpoint_rps"]
    all_cols = score_cols + deltas
    summary = equal_date_summary(frame, all_cols)
    intervals = bootstrap(frame, deltas)
    result = {
        "schema_version": 1, "experiment_id": EXPERIMENT_ID,
        "status": "SCORED_EXPOSED_DEVELOPMENT",
        "protocol_commit": protocol["head"],
        "registry_sha256": protocol["registry_sha256"],
        "scorer_sha256": protocol["scorer_sha256"],
        "candidate": {"commit": CANDIDATE_COMMIT, "path": CANDIDATE_PATH,
                      "bytes": CANDIDATE_BYTES, "sha256": CANDIDATE_SHA256,
                      "rows": CANDIDATE_ROWS, "candidate_label_columns_loaded": False},
        "benchmark": {"commit": BENCHMARK_COMMIT, "path": BENCHMARK_PATH,
                      "bytes": BENCHMARK_BYTES, "sha256": BENCHMARK_SHA256,
                      "rows": BENCHMARK_ROWS},
        "population": coverage,
        "estimand": "decision scores averaged within station-date; station-dates equal within station; eight station means equal",
        "equal_station_date_means": summary["means"],
        "station_means": summary["by_station"],
        "paired_station_date_bootstrap_95pct_ci": intervals,
        "by_winning_contract_group": grouped(frame, all_cols, "winner_group"),
        "by_local_time_band": grouped(frame, all_cols, "local_time_band"),
        "baseline_reproduction": {
            "max_row_abs_error_c1": float(max(c1_err)),
            "max_row_abs_error_midpoint": float(max(mid_err)),
            "reconstructed_c1": summary["means"]["c1_rps"],
            "reconstructed_midpoint": summary["means"]["midpoint_rps"],
            "stored_c1": float(frame.groupby(["station", "event_local_date"])["c1_fixed_rps"].mean().groupby("station").mean().mean()),
            "stored_midpoint": float(frame.groupby(["station", "event_local_date"])["market_rps"].mean().groupby("station").mean().mean()),
            "aggregate_tolerance": 2e-12,
        },
        "interpretation": {
            "full_vs_short": "Full-minus-short is a direct paired test of the saved training-history contrast; exposed development evidence only.",
            "market_reference": "Normalized midpoint is informational, not an executable quote or fill model.",
            "execution_claim": False, "prospective_confirmation": False, "promotion_candidate": False,
        },
        "limitations": [
            "Historical ACIS-proxy outcomes and midpoint observations are exposed.",
            "Existing full-history C1 used an assumed +30-minute LAV delay; this screen does not certify source receipt time.",
            "ACIS does not establish event-specific settlement equivalence.",
            "No bid/ask, fees, latency, liquidity, fills, or P&L are tested.",
        ],
    }
    write_json(OUT / "metrics.json", result)
    attempt = json.loads((OUT / "score_attempt.json").read_text(encoding="utf-8"))
    attempt["status"] = "SCORE_COMPLETE"
    attempt["metrics_sha256"] = sha((OUT / "metrics.json").read_bytes())
    write_json(OUT / "score_attempt.json", attempt)
    manifest = {
        "schema_version": 1, "experiment_id": EXPERIMENT_ID,
        "status": "SCORED_EXPOSED_DEVELOPMENT",
        "protocol_commit": protocol["head"],
        "registry_sha256": protocol["registry_sha256"],
        "scorer_sha256": protocol["scorer_sha256"],
        "candidate_sha256": CANDIDATE_SHA256, "benchmark_sha256": BENCHMARK_SHA256,
        "artifacts": {
            name: {"bytes": (OUT / name).stat().st_size, "sha256": sha((OUT / name).read_bytes())}
            for name in ["PRE_SCORE_VALIDATION.json", "score_attempt.json", "metrics.json"]
        },
    }
    write_json(OUT / "manifest.json", manifest)
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=("preflight", "score"), required=True)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    args = parser.parse_args()
    result = run_preflight(args.root) if args.mode == "preflight" else run_score(args.root)
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
