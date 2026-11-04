"""One frozen market-RPS screen of saved #45 online-width predictions."""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import importlib.util
import io
import json
import math
import subprocess
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np


ROOT = Path(__file__).resolve().parents[2]
EXP = "r1_online_width_c1_fallback_market_rps_v1"
EXP_ROOT = ROOT / "reports/research" / EXP
PREDECL = EXP_ROOT / "PREDECLARATION.json"
SCRIPT = Path(__file__).resolve()
BASE_EVALUATOR = ROOT / "scripts/research/evaluate_full_history_c1_baseline_v1.py"
BASE_CONFIG = ROOT / "reports/research/full_history_c1_baseline_v1/config.json"
BENCHMARK_JSON = ROOT / "reports/research/weather_vs_kalshi_authoritative_benchmark_v1/BENCHMARK.json"
OUTPUT = EXP_ROOT / "scored"
STATIONS = ("KATL", "KAUS", "KBOS", "KDEN", "KLAX", "KMSY", "KPHX", "KSEA")
KEY_FIELDS = ("station", "event_local_date", "decision_time_utc")
PRED_FIELDS = (
    "station", "event_local_date", "decision_time_utc", "location_f",
    "bscale_f", "candidate_scale_f", "local_time", "band",
)
BENCH_FIELDS = (
    *KEY_FIELDS, "contract_strike_types", "contract_floor_strikes",
    "contract_cap_strikes", "winner_index", "c1_fixed_probabilities",
    "c1_fixed_rps", "market_probabilities", "market_rps", "local_time_band",
)


class MarketScreenError(RuntimeError):
    pass


def sha(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def key_set_sha(keys: set[tuple[str, str, str]]) -> str:
    payload = "".join("\t".join(key) + "\n" for key in sorted(keys)).encode("utf-8")
    return sha(payload)


def file_sha(path: Path) -> str:
    return sha(path.read_bytes())


def verify_local(path: Path, spec: dict[str, Any]) -> None:
    if not path.is_file() or path.stat().st_size != int(spec["bytes"]) or file_sha(path) != spec["sha256"]:
        raise MarketScreenError(f"frozen local source identity mismatch: {path}")


def git_blob(commit: str, path: str, expected_bytes: int, expected_sha: str) -> bytes:
    payload = subprocess.run(
        ["git", "show", f"{commit}:{path}"], cwd=ROOT,
        check=True, capture_output=True,
    ).stdout
    if len(payload) != int(expected_bytes) or sha(payload) != expected_sha:
        raise MarketScreenError(f"frozen Git source identity mismatch: {path}")
    return payload


def current_head() -> str:
    return subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, check=True,
                          capture_output=True, text=True).stdout.strip()


def load_json_blob(blob: bytes) -> dict:
    return json.loads(blob.decode("utf-8"))


def inputs() -> tuple[dict, dict, dict, dict, bytes, list[dict], list[dict]]:
    protocol = json.loads(PREDECL.read_text(encoding="utf-8"))
    if protocol.get("status") != "FROZEN_BEFORE_MARKET_ROW_SCORING":
        raise MarketScreenError("market screen protocol is not frozen")
    verify_local(SCRIPT, protocol["scorer"])
    verify_local(BASE_EVALUATOR, protocol["baseline_evaluator"])
    verify_local(BASE_CONFIG, protocol["baseline_config"])
    verify_local(BENCHMARK_JSON, protocol["benchmark_summary"])

    cand = protocol["candidate"]
    candidate_blob = git_blob(cand["commit"], cand["predictions"]["path"],
                              cand["predictions"]["bytes"], cand["predictions"]["sha256"])
    candidate_manifest_blob = git_blob(cand["commit"], cand["manifest"]["path"],
                                       cand["manifest"]["bytes"], cand["manifest"]["sha256"])
    candidate_metrics_blob = git_blob(cand["commit"], cand["metrics"]["path"],
                                      cand["metrics"]["bytes"], cand["metrics"]["sha256"])
    candidate_audit_blob = git_blob(cand["commit"], cand["independent_audit"]["path"],
                                    cand["independent_audit"]["bytes"], cand["independent_audit"]["sha256"])
    b = protocol["family_b_predictions"]
    b_blob = git_blob(b["commit"], b["path"], b["bytes"], b["sha256"])
    bench = protocol["market_rows"]
    market_blob = git_blob(bench["commit"], bench["path"], bench["bytes"], bench["sha256"])
    candidate_manifest = load_json_blob(candidate_manifest_blob)
    candidate_metrics = load_json_blob(candidate_metrics_blob)
    candidate_audit = load_json_blob(candidate_audit_blob)
    benchmark = json.loads(BENCHMARK_JSON.read_text(encoding="utf-8"))
    candidate_spec = candidate_manifest.get("artifacts", {}).get("predictions.csv.gz", {})
    if (candidate_manifest.get("verdict") != "ADVANCE_FRESH_CONFIRMATION_ONLY"
            or candidate_spec.get("sha256") != cand["predictions"]["sha256"]
            or int(candidate_spec.get("bytes", -1)) != int(cand["predictions"]["bytes"])):
        raise MarketScreenError("#45 manifest does not bind its frozen weather-gated predictions")
    if candidate_audit.get("verdict") != "PASS":
        raise MarketScreenError("#45 saved-output audit is not PASS")
    if (int(candidate_metrics.get("decisions", -1)) != int(cand["predictions"]["rows"])
            or candidate_metrics.get("advance_gate_pass") is not True):
        raise MarketScreenError("#45 frozen weather gate or prediction count changed")
    if candidate_manifest.get("parent_predictions_sha256") != b["sha256"]:
        raise MarketScreenError("#45 source parent predictions differ from this frozen B artifact")
    if (benchmark.get("status") != "AUTHORITATIVE_C1_INFORMATIONAL_BENCHMARK"
            or benchmark.get("source_row_artifact_sha256") != bench["sha256"]
            or int(benchmark.get("population", {}).get("decisions", -1)) != int(bench["rows"])
            or int(benchmark.get("population", {}).get("station_dates", -1)) != int(protocol["market_population"]["station_dates"])):
        raise MarketScreenError("authoritative market benchmark summary does not bind the row artifact")
    mapping = benchmark.get("mapping", {})
    if (mapping.get("survival_semantics") != "S(k)=P(integer settlement temperature >= k)"
            or mapping.get("lower_tail_T_lt_c") != "1-S(c)"
            or mapping.get("inclusive_interior_f_le_T_le_c") != "S(f)-S(c+1)"
            or mapping.get("upper_tail_T_gt_f") != "S(f+1)"):
        raise MarketScreenError("authoritative D011 bracket mapping contract changed")

    candidate_rows = read_forecast_rows(candidate_blob, PRED_FIELDS, cand["predictions"]["rows"])
    b_rows = read_forecast_rows(b_blob, ("station", "event_local_date", "decision_time_utc", "candidate_location_f", "candidate_scale_f"), b["rows"])
    market_keys = read_market_keys(market_blob, bench["rows"])
    if set(candidate_rows) != set(b_rows):
        raise MarketScreenError("#45 rows do not exactly match frozen family-B keys")
    if len(market_keys) != int(bench["rows"]):
        raise MarketScreenError("market source row count mismatch")
    missing_keys = set(market_keys).difference(candidate_rows)
    fallback = protocol["market_population"]["c1_fallback"]
    fallback_station_counts = {
        station: sum(key[0] == station for key in missing_keys)
        for station in sorted({key[0] for key in missing_keys})
    }
    fallback_station_dates = len({(key[0], key[1]) for key in missing_keys})
    if (
        len(missing_keys) != int(fallback["rows"])
        or fallback_station_counts != fallback["station_counts"]
        or fallback_station_dates != int(fallback["station_dates"])
        or key_set_sha(missing_keys) != fallback["keys_sha256"]
        or len(set(market_keys)) - len(missing_keys) != int(fallback["candidate_matched_rows"])
    ):
        raise MarketScreenError("C1 fallback keys differ from the frozen exact preflight")
    max_location_diff = 0.0
    max_scale_diff = 0.0
    for key, row in candidate_rows.items():
        base = b_rows[key]
        max_location_diff = max(max_location_diff, abs(float(row["location_f"]) - float(base["candidate_location_f"])))
        max_scale_diff = max(max_scale_diff, abs(float(row["bscale_f"]) - float(base["candidate_scale_f"])))
    if max_location_diff > 1e-10 or max_scale_diff > 1e-10:
        raise MarketScreenError("#45 saved center/B scale do not match frozen family B rows")
    if set(key[0] for key in market_keys) != set(STATIONS):
        raise MarketScreenError("market row source does not contain all eight stations")
    return protocol, candidate_manifest, candidate_metrics, candidate_audit, market_blob, candidate_rows, b_rows


def canonical_key(row: dict[str, str]) -> tuple[str, str, str]:
    station = row["station"].strip()
    event_date = row["event_local_date"].strip()
    parsed = datetime.fromisoformat(row["decision_time_utc"].strip().replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise MarketScreenError("decision time is missing a timezone")
    utc = parsed.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return station, event_date, utc


def read_forecast_rows(blob: bytes, required: tuple[str, ...], expected_rows: int) -> dict[tuple[str, str, str], dict[str, str]]:
    output = {}
    with gzip.GzipFile(fileobj=io.BytesIO(blob), mode="rb") as zipped:
        with io.TextIOWrapper(zipped, encoding="utf-8", newline="") as stream:
            reader = csv.DictReader(stream)
            if not set(required).issubset(reader.fieldnames or []):
                raise MarketScreenError("frozen forecast prediction schema mismatch")
            for row in reader:
                key = canonical_key(row)
                if key in output:
                    raise MarketScreenError(f"duplicate forecast prediction key: {key}")
                output[key] = {field: row[field] for field in required if field not in KEY_FIELDS}
    if len(output) != int(expected_rows):
        raise MarketScreenError("frozen forecast prediction count mismatch")
    return output


def read_market_keys(blob: bytes, expected_rows: int) -> list[tuple[str, str, str]]:
    keys = []
    seen = set()
    with gzip.GzipFile(fileobj=io.BytesIO(blob), mode="rb") as zipped:
        with io.TextIOWrapper(zipped, encoding="utf-8", newline="") as stream:
            reader = csv.DictReader(stream)
            if not set(BENCH_FIELDS).issubset(reader.fieldnames or []):
                raise MarketScreenError("frozen benchmark row schema mismatch")
            for row in reader:
                key = canonical_key(row)
                if key in seen:
                    raise MarketScreenError(f"duplicate benchmark key: {key}")
                seen.add(key)
                keys.append(key)
    if len(keys) != int(expected_rows):
        raise MarketScreenError("frozen benchmark row count mismatch")
    return keys


def preflight() -> dict:
    protocol, _, _, _, market_blob, candidate, b_rows = inputs()
    market_keys = read_market_keys(market_blob, protocol["market_rows"]["rows"])
    by_station_dates = {(k[0], k[1]) for k in market_keys}
    fallback_keys = set(market_keys) - set(candidate)
    fallback_station_counts = {
        station: sum(key[0] == station for key in fallback_keys)
        for station in sorted({key[0] for key in fallback_keys})
    }
    result = {
        "status": "PREFLIGHT_PASS_NO_MARKET_OUTCOME_SCORING",
        "experiment_id": EXP,
        "scoring_performed": False,
        "market_prices_or_outcomes_used": False,
        "candidate_rows": len(candidate),
        "family_b_rows": len(b_rows),
        "market_rows": len(market_keys),
        "candidate_market_matched_rows": len(set(market_keys) & set(candidate)),
        "candidate_c1_fallback_rows": len(fallback_keys),
        "candidate_c1_fallback_station_counts": fallback_station_counts,
        "candidate_c1_fallback_station_dates": len({(k[0], k[1]) for k in fallback_keys}),
        "station_count": len({k[0] for k in market_keys}),
        "station_date_count": len(by_station_dates),
        "market_rows_sha256": protocol["market_rows"]["sha256"],
        "candidate_predictions_sha256": protocol["candidate"]["predictions"]["sha256"],
        "fallback_policy": "corrected stored C1 probabilities on the exact frozen missing-key set",
        "fallback_keys_sha256": protocol["market_population"]["c1_fallback"]["keys_sha256"],
    }
    expected = protocol["market_population"]
    if result["market_rows"] != int(expected["decisions"]) or result["station_date_count"] != int(expected["station_dates"]):
        raise MarketScreenError("frozen 31,412-row benchmark population drift")
    if result["station_count"] != 8 or result["candidate_market_matched_rows"] + result["candidate_c1_fallback_rows"] != result["market_rows"]:
        raise MarketScreenError("candidate plus frozen C1 fallback must cover every benchmark decision")
    fallback = protocol["market_population"]["c1_fallback"]
    if (len(fallback_keys) != int(fallback["rows"])
            or fallback_station_counts != fallback["station_counts"]
            or result["candidate_c1_fallback_station_dates"] != int(fallback["station_dates"])
            or key_set_sha(fallback_keys) != fallback["keys_sha256"]):
        raise MarketScreenError("preflight fallback keys differ from the frozen identity")
    return result


def parse_vector(token: str, label: str) -> list[float]:
    try:
        values = [float(part) for part in str(token).split("|")]
    except (TypeError, ValueError) as exc:
        raise MarketScreenError(f"{label} is not a pipe-delimited probability vector") from exc
    if len(values) != 6 or not all(math.isfinite(v) for v in values):
        raise MarketScreenError(f"{label} must contain six finite probabilities")
    if min(values) < -1e-10 or max(values) > 1.0 + 1e-10:
        raise MarketScreenError(f"{label} is outside [0,1]")
    if not math.isclose(sum(values), 1.0, rel_tol=0.0, abs_tol=2e-8):
        raise MarketScreenError(f"{label} does not sum to one")
    return values


def survival_at(values: np.ndarray, threshold: int) -> float:
    if threshold < 40:
        return 1.0
    if threshold > 110:
        return 0.0
    return float(values[threshold - 40])


def bracket_probabilities(survival: np.ndarray, row: dict[str, str]) -> list[float]:
    kinds = str(row["contract_strike_types"]).split("|")
    floors = str(row["contract_floor_strikes"]).split("|")
    caps = str(row["contract_cap_strikes"]).split("|")
    if not (len(kinds) == len(floors) == len(caps) == 6):
        raise MarketScreenError("benchmark does not define six ordered contracts")
    probabilities = []
    for kind, floor_token, cap_token in zip(kinds, floors, caps, strict=True):
        kind = kind.lower()
        floor = None if floor_token.strip().lower() in {"none", "nan", "null", ""} else int(round(float(floor_token)))
        cap = None if cap_token.strip().lower() in {"none", "nan", "null", ""} else int(round(float(cap_token)))
        if kind == "less" and cap is not None:
            p = 1.0 - survival_at(survival, cap)
        elif kind == "between" and floor is not None and cap is not None:
            p = survival_at(survival, floor) - survival_at(survival, cap + 1)
        elif kind == "greater" and floor is not None:
            p = survival_at(survival, floor + 1)
        else:
            raise MarketScreenError(f"invalid contract bracket: {kind}")
        probabilities.append(p)
    if min(probabilities) < -2e-8:
        raise MarketScreenError("weather bracket probabilities contain negative mass")
    probabilities = [max(0.0, p) for p in probabilities]
    parse_vector("|".join(map(str, probabilities)), "weather bracket probabilities")
    return probabilities


def rps(probabilities: list[float], winner: int) -> float:
    if not 0 <= int(winner) < 6:
        raise MarketScreenError("winner index must be between zero and five")
    cumulative = 0.0
    score = 0.0
    for index in range(5):
        cumulative += probabilities[index]
        score += (cumulative - float(int(winner) <= index)) ** 2
    return score / 5.0


def equal_station_date(rows: list[dict], field: str) -> float:
    groups: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    for row in rows:
        groups[row["station"]][row["event_local_date"]].append(float(row[field]))
    return float(np.mean([np.mean([np.mean(v) for v in groups[s].values()]) for s in sorted(groups)]))


def bootstrap(rows: list[dict], fields: tuple[str, ...], seed: int, draws: int) -> tuple[dict[str, list[float]], dict[str, dict[str, list[float]]]]:
    groups: dict[str, dict[str, list[list[float]]]] = defaultdict(lambda: defaultdict(list))
    for row in rows:
        groups[row["station"]][row["event_local_date"]].append([float(row[field]) for field in fields])
    station_draws = []
    station_ci = {}
    rng = np.random.default_rng(seed)
    for station in STATIONS:
        daily = np.asarray([np.mean(values, axis=0) for _, values in sorted(groups[station].items())], dtype=float)
        if daily.size == 0:
            raise MarketScreenError(f"missing station-date rows for {station}")
        indices = rng.integers(0, len(daily), size=(draws, len(daily)))
        samples = daily[indices].mean(axis=1)
        station_draws.append(samples)
        station_ci[station] = {field: np.quantile(samples[:, i], [.025, .975]).astype(float).tolist()
                               for i, field in enumerate(fields)}
    pooled = np.stack(station_draws, axis=1).mean(axis=1)
    pooled_ci = {field: np.quantile(pooled[:, i], [.025, .975]).astype(float).tolist()
                 for i, field in enumerate(fields)}
    return pooled_ci, station_ci


def grouped_means(rows: list[dict], group_field: str, fields: tuple[str, ...]) -> dict:
    grouped: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        grouped[str(row[group_field])].append(row)
    return {key: {"decisions": len(values), "means": {field: equal_station_date(values, field) for field in fields}}
            for key, values in sorted(grouped.items())}


def score() -> dict:
    protocol, candidate_manifest, candidate_metrics, candidate_audit, market_blob, candidates, b_rows = inputs()
    if OUTPUT.exists():
        raise MarketScreenError("one-score budget already used; refusing overwrite")
    head = current_head()
    predecl_blob = subprocess.run(["git", "show", f"{head}:{PREDECL.relative_to(ROOT).as_posix()}"],
                                  cwd=ROOT, check=True, capture_output=True).stdout
    scorer_blob = subprocess.run(["git", "show", f"{head}:{SCRIPT.relative_to(ROOT).as_posix()}"],
                                 cwd=ROOT, check=True, capture_output=True).stdout
    if sha(predecl_blob) != sha(PREDECL.read_bytes()) or sha(scorer_blob) != sha(SCRIPT.read_bytes()):
        raise MarketScreenError("frozen protocol and scorer must be committed before market-row scoring")
    dirty = subprocess.run(["git", "status", "--porcelain"], cwd=ROOT, check=True,
                           capture_output=True, text=True).stdout
    if dirty.strip():
        raise MarketScreenError("scoring requires a clean committed worktree")

    baseline = load_module(BASE_EVALUATOR, "r1_market_v5_parent")
    baseline.load_config(BASE_CONFIG)
    v5 = baseline.V5
    grid = np.arange(40.0, 111.0, 1.0)
    candidate_by_key = candidates
    joined = []
    market_rows_seen = set()
    fallback_rows = 0
    fallback_by_station: dict[str, int] = defaultdict(int)
    with gzip.GzipFile(fileobj=io.BytesIO(market_blob), mode="rb") as zipped:
        with io.TextIOWrapper(zipped, encoding="utf-8", newline="") as stream:
            reader = csv.DictReader(stream)
            if not set(BENCH_FIELDS).issubset(reader.fieldnames or []):
                raise MarketScreenError("frozen benchmark row schema mismatch")
            for market in reader:
                key = canonical_key(market)
                if key in market_rows_seen:
                    raise MarketScreenError(f"duplicate benchmark key: {key}")
                market_rows_seen.add(key)
                forecast = candidate_by_key.get(key)
                c1_probs = parse_vector(market["c1_fixed_probabilities"], "C1 probabilities")
                midpoint_probs = parse_vector(market["market_probabilities"], "market probabilities")
                if forecast is None:
                    fallback_rows += 1
                    fallback_by_station[key[0]] += 1
                    candidate_probs = c1_probs
                    b_probs = c1_probs
                else:
                    location = float(forecast["location_f"])
                    bscale = float(forecast["bscale_f"])
                    candidate_scale = float(forecast["candidate_scale_f"])
                    if not all(math.isfinite(v) and v > 0 for v in (bscale, candidate_scale)) or not math.isfinite(location):
                        raise MarketScreenError(f"invalid frozen weather distribution for {key}")
                    candidate_survival = v5.logistic(np.asarray([location]), grid, candidate_scale)[0]
                    b_survival = v5.logistic(np.asarray([location]), grid, bscale)[0]
                    candidate_probs = bracket_probabilities(candidate_survival, market)
                    b_probs = bracket_probabilities(b_survival, market)
                winner = int(market["winner_index"])
                c1_rps = rps(c1_probs, winner)
                midpoint_rps = rps(midpoint_probs, winner)
                if not math.isclose(c1_rps, float(market["c1_fixed_rps"]), rel_tol=0.0, abs_tol=2e-12):
                    raise MarketScreenError("corrected C1 benchmark did not reconstruct")
                if not math.isclose(midpoint_rps, float(market["market_rps"]), rel_tol=0.0, abs_tol=2e-12):
                    raise MarketScreenError("market midpoint benchmark did not reconstruct")
                joined.append({
                    "station": key[0], "event_local_date": key[1], "decision_time_utc": key[2],
                    "local_time_band": market["local_time_band"], "tail_class": "open_tail" if winner in (0, 5) else "interior",
                    "candidate_rps": rps(candidate_probs, winner), "family_b_rps": rps(b_probs, winner),
                    "c1_rps": c1_rps, "market_rps": midpoint_rps,
                    "candidate_minus_market_rps": rps(candidate_probs, winner) - midpoint_rps,
                    "family_b_minus_market_rps": rps(b_probs, winner) - midpoint_rps,
                    "candidate_minus_b_rps": rps(candidate_probs, winner) - rps(b_probs, winner),
                    "candidate_bracket_probs": candidate_probs,
                    "family_b_bracket_probs": b_probs,
                    "winner_index": winner,
                })
    expected = protocol["market_population"]
    if len(joined) != int(expected["decisions"]) or len(market_rows_seen) != len(joined):
        raise MarketScreenError("scored population does not equal frozen benchmark rows")
    if len({(r["station"], r["event_local_date"]) for r in joined}) != int(expected["station_dates"]):
        raise MarketScreenError("station-date count drifted from frozen benchmark")
    fallback_spec = expected["c1_fallback"]
    if fallback_rows != int(fallback_spec["rows"]) or dict(sorted(fallback_by_station.items())) != fallback_spec["station_counts"]:
        raise MarketScreenError("scored C1 fallback population differs from the frozen key-only preflight")

    metrics_fields = ("candidate_rps", "family_b_rps", "c1_rps", "market_rps",
                      "candidate_minus_market_rps", "family_b_minus_market_rps", "candidate_minus_b_rps")
    means = {field: equal_station_date(joined, field) for field in metrics_fields}
    pooled_ci, station_ci = bootstrap(joined,
        ("candidate_minus_market_rps", "candidate_minus_b_rps", "family_b_minus_market_rps"),
        int(protocol["evaluation"]["bootstrap_seed"]), int(protocol["evaluation"]["bootstrap_resamples"]))
    station_means = {}
    for station in STATIONS:
        rows = [r for r in joined if r["station"] == station]
        station_means[station] = {field: equal_station_date(rows, field) for field in metrics_fields}
    wins_market = sum(station_means[s]["candidate_minus_market_rps"] < 0 for s in STATIONS)
    wins_b = sum(station_means[s]["candidate_minus_b_rps"] < 0 for s in STATIONS)
    no_adverse_market_station = all(station_ci[s]["candidate_minus_market_rps"][0] <= 0 for s in STATIONS)
    no_adverse_b_station = all(station_ci[s]["candidate_minus_b_rps"][0] <= 0 for s in STATIONS)
    tail = [r for r in joined if r["tail_class"] == "open_tail"]
    tail_means = {field: equal_station_date(tail, field) for field in
                  ("candidate_rps", "family_b_rps", "market_rps", "candidate_minus_market_rps", "candidate_minus_b_rps")}
    gate = protocol["evaluation"]["advance_gate"]
    market_gate = (
        means["candidate_minus_market_rps"] <= float(gate["candidate_minus_market_rps_at_or_below"])
        and pooled_ci["candidate_minus_market_rps"][1] < 0
        and wins_market >= int(gate["minimum_station_point_improvements"])
        and no_adverse_market_station
        and tail_means["candidate_minus_market_rps"] <= float(gate["open_tail_max_regression_vs_market"])
    )
    b_gate = (
        means["candidate_minus_b_rps"] <= float(gate["candidate_minus_b_rps_at_or_below"])
        and pooled_ci["candidate_minus_b_rps"][1] < 0
        and wins_b >= int(gate["minimum_station_point_improvements"])
        and no_adverse_b_station
        and tail_means["candidate_minus_b_rps"] <= float(gate["open_tail_max_regression_vs_b"])
    )
    all_pass = market_gate and b_gate
    result = {
        "schema_version": 1,
        "experiment_id": EXP,
        "status": "SCORED_FROZEN_MARKET_RPS_SCREEN",
        "verdict": "MIDPOINT_RPS_INFORMATIONAL_PASS_REQUIRES_FRESH_SETTLEMENT_AND_EXECUTION_CONFIRMATION" if all_pass else "NO_ADVANCE",
        "decisions": len(joined),
        "candidate_market_matched_rows": len(joined) - fallback_rows,
        "candidate_c1_fallback_rows": fallback_rows,
        "candidate_c1_fallback_station_counts": dict(sorted(fallback_by_station.items())),
        "candidate_c1_fallback_station_dates": fallback_spec["station_dates"],
        "station_dates": len({(r["station"], r["event_local_date"]) for r in joined}),
        "stations": list(STATIONS),
        "equal_station_date_means": means,
        "paired_station_stratified_date_bootstrap_95pct_ci": pooled_ci,
        "station_effects": station_means,
        "station_bootstrap_95pct_ci": station_ci,
        "station_point_improvements_vs_market": wins_market,
        "station_point_improvements_vs_family_b": wins_b,
        "no_station_ci_entirely_adverse_vs_market": no_adverse_market_station,
        "no_station_ci_entirely_adverse_vs_family_b": no_adverse_b_station,
        "open_tail_diagnostics": {"decisions": len(tail), "equal_station_date_means": tail_means},
        "by_local_time_band": grouped_means(joined, "local_time_band", metrics_fields),
        "advance_gate": {
            "candidate_beats_market": market_gate,
            "candidate_improves_family_b": b_gate,
            "all_pass": all_pass,
            "market_rps_practical_difference_pass": means["candidate_minus_market_rps"] <= float(gate["candidate_minus_market_rps_at_or_below"]),
            "market_rps_ci_pass": pooled_ci["candidate_minus_market_rps"][1] < 0,
            "family_b_rps_practical_difference_pass": means["candidate_minus_b_rps"] <= float(gate["candidate_minus_b_rps_at_or_below"]),
            "family_b_rps_ci_pass": pooled_ci["candidate_minus_b_rps"][1] < 0,
            "minimum_station_gains_pass": wins_market >= int(gate["minimum_station_point_improvements"]) and wins_b >= int(gate["minimum_station_point_improvements"]),
            "station_safeguards_pass": no_adverse_market_station and no_adverse_b_station,
            "open_tail_safeguard_pass": tail_means["candidate_minus_market_rps"] <= float(gate["open_tail_max_regression_vs_market"]) and tail_means["candidate_minus_b_rps"] <= float(gate["open_tail_max_regression_vs_b"]),
        },
        "market_and_source_scope": {
            "market_quote_cutoff_minutes": protocol["market_population"]["availability_lag_minutes"],
            "maximum_forward_quote_delay_minutes": protocol["market_population"]["maximum_forward_quote_delay_minutes"],
            "mapping": "D011: P(T<c)=1-S(c), P(f<=T<=c)=S(f)-S(c+1), P(T>f)=S(f+1)",
            "no_model_fit_or_tuning": True,
            "new_data_collected": False,
            "market_prices_used_for_fitting": False,
            "execution_claim": False,
        },
        "limitations": [
            "This is an exposed retrospective market benchmark; the candidate and market decisions are not an untouched future sample.",
            "Market midpoint RPS does not include executable bid/ask, fees, spread, liquidity, latency, fills, or risk limits.",
            "Historical model availability is assumption-based, and event settlement-source parity is not certified by this RPS screen.",
        ],
    }
    OUTPUT.mkdir(parents=True, exist_ok=False)
    metrics_path = OUTPUT / "metrics.json"
    write_json_lf(metrics_path, result)
    manifest = {
        "schema_version": 1,
        "experiment_id": EXP,
        "status": "SCORED_FROZEN_MARKET_RPS_SCREEN",
        "verdict": result["verdict"],
        "scoring_commit": head,
        "predeclaration_sha256": sha(PREDECL.read_bytes()),
        "scorer_sha256": sha(SCRIPT.read_bytes()),
        "candidate_commit": protocol["candidate"]["commit"],
        "candidate_predictions_sha256": protocol["candidate"]["predictions"]["sha256"],
        "family_b_predictions_sha256": protocol["family_b_predictions"]["sha256"],
        "market_rows_commit": protocol["market_rows"]["commit"],
        "market_rows_sha256": protocol["market_rows"]["sha256"],
        "candidate_c1_fallback_keys_sha256": fallback_spec["keys_sha256"],
        "candidate_c1_fallback_policy": "stored corrected C1 probabilities; same fallback for the family-B comparator",
        "row_level_join_persisted": False,
        "market_prices_or_payouts_used_for_fit": False,
        "new_data_collected": False,
        "candidate_c1_fallback_rows": fallback_rows,
        "metrics": {"path": metrics_path.as_posix(), "bytes": metrics_path.stat().st_size, "sha256": file_sha(metrics_path)},
    }
    write_json_lf(OUTPUT / "manifest.json", manifest)
    return result


def write_json_lf(path: Path, value: dict) -> None:
    with path.open("w", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, sort_keys=True, separators=(",", ":"))
        stream.write("\n")


def load_module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return module


def main() -> int:
    parser = argparse.ArgumentParser()
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--preflight-only", action="store_true")
    modes.add_argument("--score", action="store_true")
    args = parser.parse_args()
    if args.preflight_only:
        result = preflight()
        print(json.dumps(result, sort_keys=True, indent=2))
        return 0
    result = score()
    print(json.dumps({"status": result["status"], "verdict": result["verdict"],
                      "decisions": result["decisions"], "rps": result["equal_station_date_means"]},
                     sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
