"""Post-freeze scoring for the GOES-18 skin-air gradient experiment."""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import math
import subprocess
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
EXP = "goes_lst_skin_air_gradient_v1"
OUT = ROOT / "reports/research" / EXP
REF = ROOT / "reports/research/full_history_feature_mechanisms_v1/scored/B/predictions.csv.gz"
REF_SHA = "1f1cb3b930ff6312bb1ac38926b5b65fd0b7c9def9a52e6d0e9b3c1c7cc7660c"
MARKET_SHA = "0f6cf97fc4f069cf2d598253f0abe1a6fab0c1ae8e67950d9a828e8de1331f77"
MARKET = ROOT.parent.parent / ".weather-vs-kalshi-root-cause-audit-v1" / (
    "reports/research/weather_vs_kalshi_root_cause_audit_v1/decomposition_rows.csv.gz"
)
PRED = OUT / "scored/candidate_predictions.csv.gz"
FIT = OUT / "scored/fit_manifest.json"
PREFLIGHT = OUT / "PREFLIGHT.json"
REGISTRATION = ROOT / "experiments/registry/goes_lst_skin_air_gradient_v1.json"
PROTOCOL = OUT / "PREDECLARATION.md"
LOCK = OUT / "LOCK.json"
SOURCE_REGISTER = OUT / "SOURCE_REGISTER.md"
BUILDER_CODE = ROOT / "scripts/research/goes_lst_skin_air_gradient_v1.py"
EVALUATOR_CODE = ROOT / "scripts/research/evaluate_goes_lst_skin_air_gradient_v1.py"
SEED = 20261028
DRAWS = 10000
TRAIN_BEFORE = "2026-05-01"


class EvaluationError(RuntimeError):
    pass


def sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def key(row: dict[str, str]) -> tuple[str, str, str]:
    return row["station"], row["event_local_date"], row["decision_time_utc"]


def require_committed(path: Path) -> None:
    try:
        rel = path.resolve().relative_to(ROOT.resolve()).as_posix()
    except ValueError as exc:
        raise EvaluationError(f"required committed artifact escapes worktree: {path}") from exc
    status = subprocess.run(["git", "status", "--porcelain"], cwd=ROOT, capture_output=True)
    if status.stdout.strip():
        raise EvaluationError("evaluation requires a clean worktree")
    committed = subprocess.run(["git", "show", f"HEAD:{rel}"], cwd=ROOT, capture_output=True)
    if committed.returncode or committed.stdout != path.read_bytes():
        raise EvaluationError(f"evaluation artifact is not byte-identical to committed HEAD: {rel}")


def load_candidate() -> list[dict[str, str]]:
    for path in (PRED, FIT, PREFLIGHT, REGISTRATION, PROTOCOL, LOCK, SOURCE_REGISTER, BUILDER_CODE, EVALUATOR_CODE):
        require_committed(path)
    fit = json.loads(FIT.read_text(encoding="utf-8"))
    lock = json.loads(LOCK.read_text(encoding="utf-8"))
    if lock.get("candidate_code_sha256") != sha(BUILDER_CODE) or lock.get("evaluation_code_sha256") != sha(EVALUATOR_CODE):
        raise EvaluationError("code files do not match frozen predeclaration lock")
    preflight = json.loads(PREFLIGHT.read_text(encoding="utf-8"))
    if fit.get("status") != "CANDIDATE_PREDICTIONS_NO_HELDOUT_SCORE":
        raise EvaluationError("candidate fit manifest has wrong status")
    if fit.get("candidate_code_sha256") != sha(BUILDER_CODE):
        raise EvaluationError("candidate-builder code differs from frozen fit manifest")
    if fit.get("evaluation_code_sha256") != sha(EVALUATOR_CODE):
        raise EvaluationError("evaluation code differs from frozen fit manifest")
    for field, path in (("registration_sha256", REGISTRATION), ("protocol_sha256", PROTOCOL),
                        ("lock_sha256", LOCK), ("source_register_sha256", SOURCE_REGISTER)):
        if fit.get(field) != sha(path):
            raise EvaluationError(f"frozen declaration identity mismatch: {field}")
    if fit.get("candidate_predictions_sha256") != sha(PRED):
        raise EvaluationError("candidate prediction file hash differs from fit manifest")
    if fit.get("preflight_sha256") != sha(PREFLIGHT) or preflight.get("status") != "PASS":
        raise EvaluationError("candidate fit is not bound to committed PASS preflight")
    if fit.get("reference_predictions_sha256") != REF_SHA or sha(REF) != REF_SHA:
        raise EvaluationError("reference prediction identity mismatch")
    with gzip.open(PRED, "rt", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    forbidden = ("label", "market", "settlement", "outcome")
    if any(any(token in name.lower() for token in forbidden) for name in (rows[0] if rows else [])):
        raise EvaluationError("candidate output contains an outcome field")
    keys = [key(row) for row in rows]
    if len(rows) != 18573 or len(set(keys)) != len(rows):
        raise EvaluationError("candidate rows do not match fixed held-out population")
    if any(row["event_local_date"] < TRAIN_BEFORE for row in rows):
        raise EvaluationError("candidate output contains a training row")
    return rows


def logistic_survival(location: float, scale: float, threshold: int) -> float:
    if scale <= 0 or not math.isfinite(location) or not math.isfinite(scale):
        raise EvaluationError("invalid logistic distribution parameters")
    value = max(-40.0, min(40.0, (location - threshold) / scale))
    return 1.0 / (1.0 + math.exp(-value))


def bracket_probabilities(location: float, scale: float, row: dict[str, str]) -> list[float]:
    kinds = row["contract_strike_types"].split("|")
    floors = row["contract_floor_strikes"].split("|")
    caps = row["contract_cap_strikes"].split("|")
    if len(kinds) != 6 or len(floors) != 6 or len(caps) != 6:
        raise EvaluationError("market contract definition must contain six ordered buckets")
    values = []
    for kind, floor, cap in zip(kinds, floors, caps, strict=True):
        if kind == "less":
            values.append(1.0 - logistic_survival(location, scale, int(cap)))
        elif kind == "between":
            values.append(
                logistic_survival(location, scale, int(floor))
                - logistic_survival(location, scale, int(cap) + 1)
            )
        elif kind == "greater":
            values.append(logistic_survival(location, scale, int(floor) + 1))
        else:
            raise EvaluationError(f"unsupported D011 strike type: {kind}")
    if min(values) < -1e-12 or not math.isclose(sum(values), 1.0, rel_tol=1e-10, abs_tol=1e-10):
        raise EvaluationError("D011 buckets do not form a valid probability partition")
    return values


def rps(probabilities: list[float], winner: int) -> float:
    if len(probabilities) != 6 or not 0 <= winner < 6:
        raise EvaluationError("invalid six-bucket RPS input")
    cumulative = 0.0
    score = 0.0
    for index in range(5):
        cumulative += probabilities[index]
        score += (cumulative - float(winner <= index)) ** 2
    return score / 5.0


def equal_station_date(rows: list[dict[str, Any]], field: str) -> float:
    grouped: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    for row in rows:
        grouped[row["station"]][row["event_local_date"]].append(float(row[field]))
    station_means = [
        float(np.mean([np.mean(values) for values in days.values()]))
        for days in grouped.values()
    ]
    return float(np.mean(station_means))


def bootstrap(rows: list[dict[str, Any]], field: str, seed: int) -> tuple[float, float]:
    grouped: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    for row in rows:
        grouped[row["station"]][row["event_local_date"]].append(float(row[field]))
    station_dates = {
        station: np.asarray([np.mean(values) for _, values in sorted(days.items())], dtype=float)
        for station, days in grouped.items()
    }
    rng = np.random.default_rng(seed)
    draws = np.empty(DRAWS, dtype=float)
    for i in range(DRAWS):
        values = []
        for date_values in station_dates.values():
            indices = rng.integers(0, len(date_values), len(date_values))
            values.append(float(np.mean(date_values[indices])))
        draws[i] = float(np.mean(values))
    return float(np.quantile(draws, .025)), float(np.quantile(draws, .975))


def station_intervals(rows: list[dict[str, Any]], field: str) -> dict[str, dict[str, float]]:
    grouped: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    for row in rows:
        grouped[row["station"]][row["event_local_date"]].append(float(row[field]))
    result = {}
    for offset, (station, days) in enumerate(sorted(grouped.items())):
        date_values = np.asarray([np.mean(values) for _, values in sorted(days.items())], dtype=float)
        rng = np.random.default_rng(SEED + offset + 1)
        draws = np.empty(DRAWS, dtype=float)
        for i in range(DRAWS):
            draws[i] = float(np.mean(date_values[rng.integers(0, len(date_values), len(date_values))]))
        result[station] = {
            "point": float(np.mean(date_values)),
            "ci95_low": float(np.quantile(draws, .025)),
            "ci95_high": float(np.quantile(draws, .975)),
            "station_dates": len(date_values),
        }
    return result


def score_proxy(candidate: list[dict[str, str]]) -> dict[str, Any]:
    with gzip.open(REF, "rt", encoding="utf-8", newline="") as handle:
        ref = list(csv.DictReader(handle))
    cand = {key(row): row for row in candidate}
    grid = range(40, 111)
    rows = []
    for raw in ref:
        if raw["event_local_date"] < TRAIN_BEFORE:
            continue
        item = cand.get(key(raw))
        if item is None:
            raise EvaluationError("candidate missing a reference test key")
        label = float(raw["label_max_temp_f"])
        target = [float(label >= threshold) for threshold in grid]
        cand_loc, cand_scale = float(item["candidate_location_f"]), float(item["candidate_scale_f"])
        ref_loc, ref_scale = float(item["reference_location_f"]), float(item["reference_scale_f"])
        cand_crps = sum((logistic_survival(cand_loc, cand_scale, k) - y) ** 2
                        for k, y in zip(grid, target, strict=True))
        ref_crps = sum((logistic_survival(ref_loc, ref_scale, k) - y) ** 2
                       for k, y in zip(grid, target, strict=True))
        if not math.isclose(ref_crps, float(raw["candidate_crps_degf"]), rel_tol=1e-9, abs_tol=1e-8):
            raise EvaluationError("recomputed C1+B CRPS does not match frozen reference")
        rows.append({
            "station": raw["station"], "event_local_date": raw["event_local_date"],
            "candidate_crps": cand_crps, "reference_crps": ref_crps,
            "delta_crps": cand_crps - ref_crps,
        })
    result = {
        "schema_version": 1, "experiment_id": EXP, "status": "SCORED_PROXY_ONLY",
        "metric": "discrete 40-110F survival-grid CRPS; mean within station-date then equal station",
        "rows": len(rows), "candidate_crps": equal_station_date(rows, "candidate_crps"),
        "reference_crps": equal_station_date(rows, "reference_crps"),
        "candidate_minus_reference_crps": equal_station_date(rows, "delta_crps"),
        "delta_ci95_station_stratified_event_date": bootstrap(rows, "delta_crps", SEED),
        "station_diagnostics": station_intervals(rows, "delta_crps"),
        "market_columns_read": False,
    }
    return result


def read_market_rows() -> list[dict[str, str]]:
    if sha(MARKET) != MARKET_SHA:
        raise EvaluationError("frozen market artifact hash mismatch")
    with gzip.open(MARKET, "rt", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def score_market(candidate: list[dict[str, str]]) -> dict[str, Any]:
    with gzip.open(REF, "rt", encoding="utf-8", newline="") as handle:
        reference_rows = list(csv.DictReader(handle))
    reference = {key(row): row for row in reference_rows
                 if row["event_local_date"] >= TRAIN_BEFORE}
    cand = {key(row): row for row in candidate}
    test_dates = {row["event_local_date"] for row in candidate}
    market_all = read_market_rows()
    market = [row for row in market_all if row["event_local_date"] in test_dates]
    if len(market) != 12540:
        raise EvaluationError(f"held-out market row count changed: {len(market)}")
    matched = [row for row in market if key(row) in cand and key(row) in reference]
    if len(matched) != 12276:
        raise EvaluationError(f"held-out exact market-key count changed: {len(matched)}")
    rows = []
    for row in matched:
        winner = int(row["winner_index"])
        market_p = [float(v) for v in row["market_probabilities"].split("|")]
        candidate_row = cand[key(row)]
        reference_row = reference[key(row)]
        candidate_p = bracket_probabilities(
            float(candidate_row["candidate_location_f"]),
            float(candidate_row["candidate_scale_f"]), row)
        reference_p = bracket_probabilities(
            float(reference_row["candidate_location_f"]),
            float(reference_row["candidate_scale_f"]), row)
        market_score = rps(market_p, winner)
        if not math.isclose(market_score, float(row["market_rps"]), rel_tol=1e-9, abs_tol=1e-10):
            raise EvaluationError("normalized midpoint RPS differs from frozen audit row")
        cand_score, ref_score = rps(candidate_p, winner), rps(reference_p, winner)
        rows.append({
            "station": row["station"], "event_local_date": row["event_local_date"],
            "candidate_minus_reference_rps": cand_score - ref_score,
            "candidate_minus_market_rps": cand_score - market_score,
            "candidate_rps": cand_score, "reference_rps": ref_score,
            "market_rps": market_score,
        })
    delta = equal_station_date(rows, "candidate_minus_reference_rps")
    market_delta = equal_station_date(rows, "candidate_minus_market_rps")
    ci = bootstrap(rows, "candidate_minus_reference_rps", SEED)
    market_ci = bootstrap(rows, "candidate_minus_market_rps", SEED + 30000)
    station = station_intervals(rows, "candidate_minus_reference_rps")
    model_gate = (
        delta <= -0.001 and ci[1] < 0
        and sum(item["point"] < 0 for item in station.values()) >= 6
        and not any(item["ci95_low"] > 0 for item in station.values())
    )
    midpoint_gate = bootstrap(rows, "candidate_minus_market_rps", SEED + 30000)[1] < 0
    return {
        "schema_version": 1, "experiment_id": EXP, "status": "SCORED_MARKET",
        "rows": len(rows), "event_dates": len({row["event_local_date"] for row in rows}),
        "stations": sorted({row["station"] for row in rows}),
        "candidate_rps": equal_station_date(rows, "candidate_rps"),
        "reference_rps": equal_station_date(rows, "reference_rps"),
        "normalized_market_midpoint_rps": equal_station_date(rows, "market_rps"),
        "candidate_minus_reference_rps": delta,
        "candidate_minus_reference_ci95": ci,
        "candidate_minus_midpoint_rps": market_delta,
        "candidate_minus_midpoint_ci95": market_ci,
        "station_candidate_minus_reference": station,
        "model_improvement_gate": model_gate,
        "market_beating_gate": midpoint_gate,
        "verdict": "DEVELOPMENT_ADVANCE_TO_FRESH_CONFIRMATION_ONLY"
            if model_gate and midpoint_gate else "NO_ADVANCE",
        "execution_or_pnl_claim": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("proxy", "market"))
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        candidate = load_candidate()
        if args.mode == "proxy":
            result = score_proxy(candidate)
            output = args.output or OUT / "PROXY_EVALUATION.json"
        else:
            result = score_market(candidate)
            output = args.output or OUT / "MARKET_EVALUATION.json"
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(result, sort_keys=True, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(result, sort_keys=True, indent=2))
        return 0
    except (EvaluationError, OSError, ValueError, KeyError) as exc:
        parser.exit(2, f"Evaluation stopped: {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
