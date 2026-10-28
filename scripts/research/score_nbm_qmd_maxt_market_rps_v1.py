"""Second-stage bracket RPS; called only after committed weather-only scoring."""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import math
import os
import random
import subprocess
import tempfile
from collections import defaultdict
from pathlib import Path
from typing import Any

from nbm_qmd_maxt_distribution import bracket_probabilities, ranked_probability_score


ROOT = Path(__file__).resolve().parents[2]
MARKET_FIELDS = (
    "station", "event_local_date", "decision_epoch", "winner_index",
    "contract_strike_types", "contract_floor_strikes", "contract_cap_strikes",
    "c1_fixed_probabilities", "c1_fixed_rps", "market_probabilities", "market_rps",
)


class MarketScoreError(RuntimeError):
    pass


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=path.name + ".", suffix=".partial", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def git_state() -> tuple[str, bool, str | None]:
    commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, check=True, capture_output=True, text=True).stdout.strip()
    dirty = bool(subprocess.run(["git", "status", "--porcelain"], cwd=ROOT, check=True, capture_output=True, text=True).stdout.strip())
    score_commit = subprocess.run(
        ["git", "log", "-1", "--format=%H", "--", "reports/research/nbm_qmd_maxt_distribution_v1/weather_metrics.json"],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip() or None
    return commit, dirty, score_commit


def decode_vector(raw: str, *, field: str) -> list[float]:
    try:
        value = json.loads(raw)
        vector = [float(item) for item in value]
    except (TypeError, ValueError, json.JSONDecodeError) as exc:
        raise MarketScoreError(f"cannot decode {field}") from exc
    if any(not math.isfinite(item) for item in vector):
        raise MarketScoreError(f"non-finite values in {field}")
    return vector


def decode_strikes(raw: str, *, field: str) -> list[Any]:
    try:
        value = json.loads(raw)
    except (TypeError, ValueError, json.JSONDecodeError) as exc:
        raise MarketScoreError(f"cannot decode {field}") from exc
    if not isinstance(value, list) or len(value) != 6:
        raise MarketScoreError(f"{field} must contain six ordered strikes")
    return value


def normalized_kind(raw: str) -> str:
    key = str(raw).strip().lower().replace("-", "_").replace(" ", "_")
    aliases = {
        "less": "less", "below": "less", "lower": "less", "lower_tail": "less", "less_than": "less",
        "between": "between", "interior": "between", "inside": "between", "range": "between",
        "greater": "greater", "above": "greater", "upper": "greater", "upper_tail": "greater", "greater_than": "greater",
    }
    try:
        return aliases[key]
    except KeyError as exc:
        raise MarketScoreError(f"unsupported frozen contract strike kind: {raw!r}") from exc


def contract_rows(raw: dict[str, str]) -> list[dict[str, Any]]:
    types = decode_strikes(raw["contract_strike_types"], field="contract_strike_types")
    floors = decode_strikes(raw["contract_floor_strikes"], field="contract_floor_strikes")
    caps = decode_strikes(raw["contract_cap_strikes"], field="contract_cap_strikes")
    result = []
    for kind, floor, cap in zip(types, floors, caps, strict=True):
        result.append({
            "kind": normalized_kind(kind),
            "floor": int(floor) if floor not in (None, "") else None,
            "cap": int(cap) if cap not in (None, "") else None,
        })
    if result[0]["kind"] != "less" or result[-1]["kind"] != "greater":
        raise MarketScoreError("contract ladder lacks canonical lower and upper tails")
    if sum(row["kind"] == "less" for row in result) != 1 or sum(row["kind"] == "greater" for row in result) != 1:
        raise MarketScoreError("contract ladder must have exactly one lower and upper tail")
    return result


def _read_market_rows(path: Path, expected_sha: str, keys: set[tuple[str, str, int]]) -> dict[tuple[str, str, int], dict[str, str]]:
    if sha256_file(path) != expected_sha:
        raise MarketScoreError("benchmark market source SHA-256 mismatch")
    selected: dict[tuple[str, str, int], dict[str, str]] = {}
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if not set(MARKET_FIELDS).issubset(reader.fieldnames or []):
            raise MarketScoreError("benchmark source lacks market/RPS fields")
        for raw in reader:
            key = (raw["station"], raw["event_local_date"], int(raw["decision_epoch"]))
            if key not in keys:
                continue
            if key in selected:
                raise MarketScoreError(f"duplicate benchmark market row: {key}")
            selected[key] = {field: raw[field] for field in MARKET_FIELDS}
    return selected


def _date_bootstrap(rows: list[dict[str, Any]], seed: int, draws: int) -> list[float]:
    by_date: dict[str, list[float]] = defaultdict(list)
    for row in rows:
        by_date[row["event_local_date"]].append(row["candidate_minus_market_rps"])
    date_values = {day: sum(values) / len(values) for day, values in by_date.items()}
    strata: dict[str, list[float]] = defaultdict(list)
    for day, value in date_values.items():
        strata[day[:7]].append(value)
    rng = random.Random(seed)
    samples = []
    for _ in range(draws):
        selected = []
        for month in sorted(strata):
            values = strata[month]
            selected.extend(rng.choice(values) for _ in range(len(values)))
        samples.append(sum(selected) / len(selected))
    samples.sort()
    return [samples[int(0.025 * (len(samples) - 1))], samples[int(0.975 * (len(samples) - 1))]]


def score_market(*, config_path: Path, keys_path: Path, benchmark_path: Path, report_dir: Path) -> dict[str, Any]:
    config_bytes = config_path.read_bytes()
    config = json.loads(config_bytes)
    weather_metrics_path = report_dir / "weather_metrics.json"
    forecast_lock_path = report_dir / "forecast_lock.json"
    forecast_path = report_dir / "candidate_forecasts.csv"
    if not weather_metrics_path.is_file() or not forecast_lock_path.is_file() or not forecast_path.is_file():
        raise MarketScoreError("weather-only score and committed forecast lock are required")
    weather_metrics = json.loads(weather_metrics_path.read_text(encoding="utf-8"))
    if weather_metrics.get("verdict_before_market_stage") is None:
        raise MarketScoreError("weather-only scoring artifact lacks its staged verdict")
    lock = json.loads(forecast_lock_path.read_text(encoding="utf-8"))
    if lock.get("key_file_sha256") != sha256_file(keys_path):
        raise MarketScoreError("forecast lock key SHA-256 mismatch")
    if lock.get("forecast_file_sha256") != sha256_file(forecast_path):
        raise MarketScoreError("forecast file changed after pre-score lock")
    if lock.get("config_sha256") != hashlib.sha256(config_bytes).hexdigest():
        raise MarketScoreError("forecast lock config SHA-256 mismatch")
    code_commit, dirty, score_commit = git_state()
    if dirty or not score_commit:
        raise MarketScoreError("market RPS requires a clean checkout with committed weather-only score")

    key_payload = json.loads(keys_path.read_text(encoding="utf-8"))
    keys = {
        (row["station"], row["event_local_date"], int(row["decision_epoch"]))
        for row in key_payload["rows"]
    }
    candidate: dict[tuple[str, str, int], dict[str, str]] = {}
    with forecast_path.open("r", encoding="utf-8", newline="") as handle:
        for raw in csv.DictReader(handle):
            key = (raw["station"], raw["event_local_date"], int(raw["decision_epoch"]))
            if key in candidate or key not in keys:
                raise MarketScoreError(f"duplicate or unexpected forecast key: {key}")
            candidate[key] = raw
    market_rows = _read_market_rows(benchmark_path, config["baseline"]["source_artifact_sha256"], set(candidate))
    if set(market_rows) != set(candidate):
        raise MarketScoreError("market row population differs from the locked candidate forecast rows")

    scored: list[dict[str, Any]] = []
    for key in sorted(candidate, key=lambda value: (value[1], value[0], value[2])):
        forecast = candidate[key]
        market = market_rows[key]
        contracts = contract_rows(market)
        q = [float(forecast[field]) for field in ("TXNP1", "TXNP2", "TXNP5", "TXNP7", "TXNP9")]
        candidate_prob = bracket_probabilities(q, contracts)
        c1_prob = decode_vector(market["c1_fixed_probabilities"], field="c1_fixed_probabilities")
        market_prob = decode_vector(market["market_probabilities"], field="market_probabilities")
        winner = int(market["winner_index"])
        candidate_rps = ranked_probability_score(candidate_prob, winner)
        c1_rps = ranked_probability_score(c1_prob, winner)
        market_rps = ranked_probability_score(market_prob, winner)
        if abs(c1_rps - float(market["c1_fixed_rps"])) > 1e-10:
            raise MarketScoreError(f"canonical C1 RPS reconstruction mismatch: {key}")
        if abs(market_rps - float(market["market_rps"])) > 1e-10:
            raise MarketScoreError(f"canonical market RPS reconstruction mismatch: {key}")
        scored.append({
            "station": key[0],
            "event_local_date": key[1],
            "decision_epoch": key[2],
            "winner_index": winner,
            "candidate_rps": candidate_rps,
            "c1_rps": c1_rps,
            "market_rps": market_rps,
            "candidate_minus_c1_rps": candidate_rps - c1_rps,
            "candidate_minus_market_rps": candidate_rps - market_rps,
            **{f"candidate_p_bracket_{index}": value for index, value in enumerate(candidate_prob)},
        })
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in scored:
        grouped[row["event_local_date"]].append(row)
    date_diffs = {
        day: sum(row["candidate_minus_market_rps"] for row in rows) / len(rows)
        for day, rows in grouped.items()
    }
    candidate_market_delta = sum(date_diffs.values()) / len(date_diffs)
    candidate_c1_delta = sum(
        sum(row["candidate_minus_c1_rps"] for row in rows) / len(rows)
        for rows in grouped.values()
    ) / len(grouped)
    bootstrap_ci = _date_bootstrap(scored, int(config["metrics"]["bootstrap_seed"]), int(config["metrics"]["bootstrap_replicates"]))
    max_delta = float(config["advance_gate"]["maximum_market_rps_degradation"])
    market_pass = candidate_market_delta <= max_delta
    weather_pass = bool(weather_metrics.get("gates", {}).get("weather_screen_pass"))
    if weather_pass and market_pass:
        verdict = "DEVELOPMENT_SCREEN_PASS_NOT_CONFIRMATION"
    elif candidate_market_delta > max_delta:
        verdict = "REJECTED_MARKET_RPS_SAFETY_GATE"
    else:
        verdict = "NO_ADVANCE_WEATHER_GATE"

    metrics = {
        "schema_version": 1,
        "experiment_id": config["experiment_id"],
        "verdict": verdict,
        "scored_rows": len(scored),
        "event_dates": len(grouped),
        "candidate_rps_equal_event_date": sum(sum(r["candidate_rps"] for r in rows) / len(rows) for rows in grouped.values()) / len(grouped),
        "c1_rps_equal_event_date": sum(sum(r["c1_rps"] for r in rows) / len(rows) for rows in grouped.values()) / len(grouped),
        "market_rps_equal_event_date": sum(sum(r["market_rps"] for r in rows) / len(rows) for rows in grouped.values()) / len(grouped),
        "candidate_minus_c1_rps_equal_event_date": candidate_c1_delta,
        "candidate_minus_market_rps_equal_event_date": candidate_market_delta,
        "candidate_minus_market_date_bootstrap_95pct_ci": bootstrap_ci,
        "market_safety_limit": max_delta,
        "market_safety_pass": market_pass,
        "weather_screen_gate_pass": weather_pass,
        "input_hashes": {
            "config_sha256": hashlib.sha256(config_bytes).hexdigest(),
            "keys_sha256": sha256_file(keys_path),
            "forecast_lock_sha256": sha256_file(forecast_lock_path),
            "forecast_file_sha256": sha256_file(forecast_path),
            "weather_metrics_sha256": sha256_file(weather_metrics_path),
            "benchmark_source_sha256": config["baseline"]["source_artifact_sha256"],
        },
        "code_commit_at_scoring": code_commit,
        "weather_score_commit": score_commit,
        "market_prices_used_as_features": False,
        "trade_decisions_produced": False,
        "exposure": "visible development data; not fresh confirmation",
    }
    score_path = report_dir / "market_rps_scores.csv"
    metrics_path = report_dir / "market_rps_metrics.json"
    if score_path.exists() or metrics_path.exists():
        raise MarketScoreError("refusing to overwrite existing market RPS score")
    from io import StringIO
    buffer = StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=list(scored[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(scored)
    score_bytes = buffer.getvalue().encode("utf-8")
    metrics["market_scores_sha256"] = hashlib.sha256(score_bytes).hexdigest()
    atomic_write(score_path, score_bytes)
    atomic_write(metrics_path, (json.dumps(metrics, indent=2, sort_keys=True) + "\n").encode("utf-8"))
    return metrics


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("configs/nbm_qmd_maxt_distribution_v1.json"))
    parser.add_argument("--keys", type=Path, default=Path("reports/research/nbm_qmd_maxt_distribution_v1/evaluation_keys.json"))
    parser.add_argument("--benchmark", type=Path, required=True)
    parser.add_argument("--report-dir", type=Path, default=Path("reports/research/nbm_qmd_maxt_distribution_v1"))
    args = parser.parse_args()
    print(json.dumps(score_market(config_path=args.config, keys_path=args.keys, benchmark_path=args.benchmark, report_dir=args.report_dir), sort_keys=True))


if __name__ == "__main__":
    main()
