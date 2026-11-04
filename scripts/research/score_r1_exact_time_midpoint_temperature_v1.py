"""Prequential temperature calibration of exact-time market midpoint PMFs."""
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
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import numpy as np


ROOT = Path(__file__).resolve().parents[2]
EXP = "r1_exact_time_midpoint_temperature_v1"
EXP_ROOT = ROOT / "reports/research" / EXP
PREDECL = EXP_ROOT / "PREDECLARATION.json"
PREFLIGHT = EXP_ROOT / "PREFLIGHT.json"
SCRIPT = Path(__file__).resolve()
OUTPUT = EXP_ROOT / "scored"
STATIONS = ("KATL", "KAUS", "KBOS", "KDEN", "KLAX", "KMSY", "KPHX", "KSEA")
KEY_FIELDS = ("station", "event_local_date", "decision_time_utc")
PREFLIGHT_FIELDS = (*KEY_FIELDS, "match_type", "decision_epoch", "market_completion_epoch", "selected_quote_epochs")
SCORE_FIELDS = (
    *PREFLIGHT_FIELDS,
    "local_time_band",
    "winner_index",
    "market_probabilities",
    "market_rps",
    "c1_fixed_probabilities",
    "c1_fixed_rps",
)


class CalibrationError(RuntimeError):
    pass


def sha(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def file_sha(path: Path) -> str:
    return sha(path.read_bytes())


def verify_local(path: Path, spec: dict[str, Any]) -> None:
    if not path.is_file() or path.stat().st_size != int(spec["bytes"]) or file_sha(path) != spec["sha256"]:
        raise CalibrationError(f"frozen local source identity mismatch: {path}")


def git_blob(commit: str, path: str, expected_bytes: int, expected_sha: str) -> bytes:
    payload = subprocess.run(
        ["git", "show", f"{commit}:{path}"], cwd=ROOT,
        check=True, capture_output=True,
    ).stdout
    if len(payload) != int(expected_bytes) or sha(payload) != expected_sha:
        raise CalibrationError(f"frozen Git source identity mismatch: {path}")
    return payload


def canonical_key(row: dict[str, str]) -> tuple[str, str, str]:
    station = row["station"].strip()
    event_date = row["event_local_date"].strip()
    parsed = datetime.fromisoformat(row["decision_time_utc"].strip().replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise CalibrationError("decision timestamp is missing a timezone")
    return station, event_date, parsed.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def key_set_sha(keys: set[tuple[str, str, str]]) -> str:
    payload = "".join("\t".join(key) + "\n" for key in sorted(keys)).encode("utf-8")
    return sha(payload)


def load_module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise CalibrationError(f"cannot import frozen helper: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def frozen_inputs() -> tuple[dict, dict, bytes]:
    protocol = json.loads(PREDECL.read_text(encoding="utf-8"))
    if protocol.get("status") != "FROZEN_BEFORE_OUTCOME_SCORING":
        raise CalibrationError("market-model protocol is not frozen")
    verify_local(SCRIPT, protocol["scorer"])
    for spec in protocol["local_sources"].values():
        verify_local(ROOT / spec["path"], spec)
    source = protocol["market_rows"]
    market_blob = git_blob(source["commit"], source["path"], source["bytes"], source["sha256"])
    benchmark = json.loads((ROOT / protocol["local_sources"]["benchmark_summary"]["path"]).read_text(encoding="utf-8"))
    if (benchmark.get("status") != "AUTHORITATIVE_C1_INFORMATIONAL_BENCHMARK"
            or benchmark.get("source_row_artifact_sha256") != source["sha256"]):
        raise CalibrationError("benchmark summary no longer binds the frozen source rows")
    return protocol, benchmark, market_blob


def date_blocks(dates: list[date], warmup_fraction: float, block_count: int) -> tuple[list[date], list[list[date]]]:
    warmup_count = int(len(dates) * warmup_fraction)
    warmup = dates[:warmup_count]
    test_dates = dates[warmup_count:]
    blocks = []
    for index in range(block_count):
        start = index * len(test_dates) // block_count
        end = (index + 1) * len(test_dates) // block_count
        blocks.append(test_dates[start:end])
    if not warmup or any(not block for block in blocks):
        raise CalibrationError("date split produced an empty warmup or test block")
    return warmup, blocks


def exact_rows(blob: bytes, expected_rows: int, *, scored: bool) -> list[dict[str, Any]]:
    required = set(SCORE_FIELDS if scored else PREFLIGHT_FIELDS)
    output = []
    seen = set()
    with gzip.GzipFile(fileobj=io.BytesIO(blob), mode="rb") as zipped:
        with io.TextIOWrapper(zipped, encoding="utf-8", newline="") as stream:
            reader = csv.reader(stream)
            header = next(reader, None)
            if header is None or not required.issubset(header):
                raise CalibrationError("frozen market panel schema mismatch")
            index = {field: header.index(field) for field in required}
            for values in reader:
                if values[index["match_type"]] != "exact_minute":
                    continue
                row = {field: values[position] for field, position in index.items()}
                key = canonical_key(row)
                if key in seen:
                    raise CalibrationError(f"duplicate exact-minute decision row: {key}")
                seen.add(key)
                epoch = int(row["decision_epoch"])
                quote_epochs = [int(token) for token in row["selected_quote_epochs"].split("|")]
                if (len(quote_epochs) != 6 or any(value != epoch for value in quote_epochs)
                        or int(row["market_completion_epoch"]) != epoch):
                    raise CalibrationError(f"exact-minute row has a nonmatching quote/completion time: {key}")
                item: dict[str, Any] = {
                    "station": key[0],
                    "event_local_date": key[1],
                    "decision_time_utc": key[2],
                    "event_date": date.fromisoformat(key[1]),
                }
                if scored:
                    item["local_time_band"] = row["local_time_band"]
                    item["winner_index"] = int(row["winner_index"])
                    item["market_probabilities"] = row["market_probabilities"]
                    item["market_rps"] = float(row["market_rps"])
                    item["c1_fixed_probabilities"] = row["c1_fixed_probabilities"]
                    item["c1_fixed_rps"] = float(row["c1_fixed_rps"])
                output.append(item)
    if len(output) != int(expected_rows):
        raise CalibrationError(f"exact-minute row count mismatch: expected {expected_rows}, found {len(output)}")
    return output


def preflight_result() -> dict:
    protocol, _, market_blob = frozen_inputs()
    population = protocol["population"]
    rows = exact_rows(market_blob, population["rows"], scored=False)
    keys = {(row["station"], row["event_local_date"], row["decision_time_utc"]) for row in rows}
    dates = sorted({row["event_date"] for row in rows})
    warmup, blocks = date_blocks(dates, population["warmup_fraction"], population["test_block_count"])
    date_to_block = {event_date: index + 1 for index, block in enumerate(blocks) for event_date in block}
    warmup_keys = {key for key in keys if key[1] in {day.isoformat() for day in warmup}}
    test_keys = keys - warmup_keys
    test_station_counts = dict(sorted(Counter(key[0] for key in test_keys).items()))
    outer_blocks = []
    for index, block in enumerate(blocks, start=1):
        block_keys = {key for key in keys if date_to_block.get(date.fromisoformat(key[1])) == index}
        outer_blocks.append({
            "block": index,
            "test_date_start": block[0].isoformat(),
            "test_date_end": block[-1].isoformat(),
            "test_unique_dates": len(block),
            "test_rows": len(block_keys),
            "test_station_dates": len({(key[0], key[1]) for key in block_keys}),
            "test_station_count": len({key[0] for key in block_keys}),
            "test_key_set_sha256": key_set_sha(block_keys),
        })
    result = {
        "status": "PREFLIGHT_PASS_NO_OUTCOME_OR_PROBABILITY_SCORING",
        "experiment_id": EXP,
        "scoring_performed": False,
        "market_probabilities_or_outcomes_used": False,
        "exact_minute_rows": len(rows),
        "unique_key_count": len(keys),
        "key_set_sha256": key_set_sha(keys),
        "station_count": len({key[0] for key in keys}),
        "station_dates": len({(key[0], key[1]) for key in keys}),
        "event_date_count": len(dates),
        "event_date_start": dates[0].isoformat(),
        "event_date_end": dates[-1].isoformat(),
        "quote_timestamp_equal_to_decision_for_all_six_contracts": True,
        "market_completion_equal_to_decision": True,
        "warmup_fraction": population["warmup_fraction"],
        "warmup_date_count": len(warmup),
        "warmup_rows": len(warmup_keys),
        "warmup_key_set_sha256": key_set_sha(warmup_keys),
        "outer_test_date_count": len(dates) - len(warmup),
        "outer_test_rows": len(test_keys),
        "outer_test_station_counts": test_station_counts,
        "outer_test_station_count": len(test_station_counts),
        "outer_test_key_set_sha256": key_set_sha(test_keys),
        "outer_blocks": outer_blocks,
        "market_rows_sha256": protocol["market_rows"]["sha256"],
    }
    exact = (
        result["exact_minute_rows"] == int(population["rows"])
        and result["station_count"] == 8
        and result["station_dates"] == int(population["station_dates"])
        and result["event_date_count"] == int(population["event_date_count"])
        and result["key_set_sha256"] == population["key_set_sha256"]
        and result["event_date_start"] == population["event_date_start"]
        and result["event_date_end"] == population["event_date_end"]
        and result["warmup_date_count"] == int(population["warmup_date_count"])
        and result["outer_test_date_count"] == int(population["outer_test_date_count"])
        and result["outer_test_station_count"] == 8
        and result["outer_test_rows"] > 0
    )
    if not exact:
        raise CalibrationError("key-only exact-time population differs from the frozen protocol")
    return result


def save_or_check_preflight(result: dict, protocol: dict) -> None:
    payload = (json.dumps(result, indent=2, sort_keys=True) + "\n").encode("utf-8")
    frozen = protocol.get("preflight")
    if frozen:
        verify_local(PREFLIGHT, frozen)
        if PREFLIGHT.read_bytes() != payload:
            raise CalibrationError("key-only preflight changed after it was frozen")
    elif PREFLIGHT.exists() and PREFLIGHT.read_bytes() != payload:
        raise CalibrationError("existing key-only preflight differs; refusing overwrite")
    else:
        PREFLIGHT.write_bytes(payload)


def verify_committed_and_pushed(protocol: dict) -> str:
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, check=True,
                          capture_output=True, text=True).stdout.strip()
    for path in (PREDECL, SCRIPT, PREFLIGHT):
        relative = path.relative_to(ROOT).as_posix()
        committed = subprocess.run(["git", "show", f"{head}:{relative}"], cwd=ROOT,
                                   check=True, capture_output=True).stdout
        if committed != path.read_bytes():
            raise CalibrationError("protocol, scorer, and preflight must be committed before outcome scoring")
    dirty = subprocess.run(["git", "status", "--porcelain"], cwd=ROOT, check=True,
                           capture_output=True, text=True).stdout
    if dirty.strip():
        raise CalibrationError("outcome scoring requires a clean committed worktree")
    upstream = subprocess.run(["git", "rev-parse", "@{u}"], cwd=ROOT, check=True,
                              capture_output=True, text=True).stdout.strip()
    if upstream != head:
        raise CalibrationError("protocol and scorer must be pushed before outcome scoring")
    return head


def transformed(probabilities: np.ndarray, gamma: float) -> np.ndarray:
    powered = np.power(probabilities, float(gamma))
    totals = powered.sum(axis=1, keepdims=True)
    if np.any(totals <= 0) or not np.isfinite(totals).all():
        raise CalibrationError("temperature transform produced invalid probability mass")
    return powered / totals


def train_weights(rows: list[dict], helper) -> np.ndarray:
    counts_station_dates: dict[tuple[str, str], int] = defaultdict(int)
    station_dates: dict[str, set[str]] = defaultdict(set)
    for row in rows:
        key = (row["station"], row["event_local_date"])
        counts_station_dates[key] += 1
        station_dates[row["station"]].add(row["event_local_date"])
    nstations = len(station_dates)
    return np.asarray([
        1.0 / nstations / len(station_dates[row["station"]]) / counts_station_dates[(row["station"], row["event_local_date"])]
        for row in rows
    ], dtype=float)


def fit_gamma(training: list[dict], gamma_grid: list[float], helper) -> tuple[float, float]:
    market = np.asarray([row["market_vector"] for row in training], dtype=float)
    winner = np.asarray([row["winner_index"] for row in training], dtype=int)
    weights = train_weights(training, helper)
    thresholds = np.arange(5)[None, :]
    results = []
    for gamma in gamma_grid:
        probs = transformed(market, gamma)
        cumulative = np.cumsum(probs, axis=1)[:, :5]
        observed_cumulative = (winner[:, None] <= thresholds).astype(float)
        row_rps = np.mean((cumulative - observed_cumulative) ** 2, axis=1)
        results.append((float(gamma), float(np.dot(weights, row_rps))))
    best_score = min(score for _, score in results)
    tied = [gamma for gamma, score in results if score <= best_score + 1e-12]
    selected = min(tied, key=lambda value: (abs(value - 1.0), value))
    return selected, dict(results)[selected]


def score() -> dict:
    if OUTPUT.exists():
        raise CalibrationError("one-score budget already used; refusing overwrite")
    protocol, _, market_blob = frozen_inputs()
    pfe = preflight_result()
    verify_local(PREFLIGHT, protocol["preflight"])
    if pfe != json.loads(PREFLIGHT.read_text(encoding="utf-8")):
        raise CalibrationError("current key-only preflight differs from its frozen artifact")
    head = verify_committed_and_pushed(protocol)
    helper = load_module(ROOT / protocol["local_sources"]["market_rps_helpers"]["path"],
                         "r1_midpoint_temperature_rps_helpers")
    rows = exact_rows(market_blob, protocol["population"]["rows"], scored=True)
    gamma_grid = [float(value) for value in protocol["model"]["gamma_grid"]]
    date_values = sorted({row["event_date"] for row in rows})
    warmup, blocks = date_blocks(date_values, protocol["population"]["warmup_fraction"],
                                 protocol["population"]["test_block_count"])
    block_by_date = {event_date: index + 1 for index, block in enumerate(blocks) for event_date in block}
    for row in rows:
        row["market_vector"] = np.asarray(helper.parse_vector(row["market_probabilities"], "midpoint PMF"), dtype=float)
        row["c1_vector"] = np.asarray(helper.parse_vector(row["c1_fixed_probabilities"], "C1 PMF"), dtype=float)
        if not 0 <= row["winner_index"] < 6:
            raise CalibrationError("proxy winner index is outside the six frozen categories")
        if not math.isfinite(row["market_rps"]) or not math.isfinite(row["c1_fixed_rps"]):
            raise CalibrationError("stored benchmark score is nonfinite")

    gamma_min_rows = int(protocol["model"]["minimum_training_rows"])
    gamma_min_station_dates = int(protocol["model"]["minimum_training_station_dates"])
    gamma_grid = [float(value) for value in protocol["model"]["gamma_grid"]]
    joined = []
    block_metrics = []
    for block_index, block in enumerate(blocks, start=1):
        block_start = block[0]
        cutoff = block_start - timedelta(days=int(protocol["model"]["label_age_buffer_days"]))
        training = [row for row in rows if row["event_date"] <= cutoff]
        training_station_dates = len({(row["station"], row["event_local_date"]) for row in training})
        training_stations = {row["station"] for row in training}
        support_pass = (
            len(training) >= gamma_min_rows
            and training_station_dates >= gamma_min_station_dates
            and training_stations == set(STATIONS)
        )
        if support_pass:
            gamma, training_rps = fit_gamma(training, gamma_grid, helper)
        else:
            gamma, training_rps = 1.0, None
        test_rows = [row for row in rows
                     if row["event_date"] in block_by_date
                     and block_by_date[row["event_date"]] == block_index]
        test_output = []
        for row in test_rows:
            winner = row["winner_index"]
            candidate_vector = transformed(row["market_vector"][None, :], gamma)[0]
            market_score = helper.rps(row["market_vector"].tolist(), winner)
            c1_score = helper.rps(row["c1_vector"].tolist(), winner)
            if not math.isclose(market_score, row["market_rps"], rel_tol=0.0, abs_tol=2e-12):
                raise CalibrationError("stored exact-time market RPS did not reconstruct")
            if not math.isclose(c1_score, row["c1_fixed_rps"], rel_tol=0.0, abs_tol=2e-12):
                raise CalibrationError("stored exact-time C1 RPS did not reconstruct")
            candidate_score = helper.rps(candidate_vector.tolist(), winner)
            scored = {
                "station": row["station"],
                "event_local_date": row["event_local_date"],
                "decision_time_utc": row["decision_time_utc"],
                "local_time_band": row["local_time_band"],
                "outer_block": block_index,
                "gamma": gamma,
                "tail_class": "open_tail" if winner in (0, 5) else "interior",
                "candidate_rps": candidate_score,
                "market_rps": market_score,
                "c1_rps": c1_score,
                "candidate_minus_market_rps": candidate_score - market_score,
                "candidate_minus_c1_rps": candidate_score - c1_score,
            }
            joined.append(scored)
            test_output.append(scored)
        block_means = {field: helper.equal_station_date(test_output, field) for field in
                       ("candidate_rps", "market_rps", "c1_rps", "candidate_minus_market_rps", "candidate_minus_c1_rps")}
        block_metrics.append({
            "block": block_index,
            "test_date_start": block[0].isoformat(),
            "test_date_end": block[-1].isoformat(),
            "test_unique_dates": len(block),
            "training_cutoff_inclusive": cutoff.isoformat(),
            "training_rows": len(training),
            "training_station_dates": training_station_dates,
            "training_stations": len(training_stations),
            "training_support_pass": support_pass,
            "selected_gamma": gamma,
            "training_rps_at_selected_gamma": training_rps,
            "test_rows": len(test_output),
            "test_station_dates": len({(row["station"], row["event_local_date"]) for row in test_output}),
            "test_equal_station_date_means": block_means,
        })

    fields = ("candidate_rps", "market_rps", "c1_rps", "candidate_minus_market_rps", "candidate_minus_c1_rps")
    means = {field: helper.equal_station_date(joined, field) for field in fields}
    delta_fields = ("candidate_minus_market_rps", "candidate_minus_c1_rps")
    pooled_ci, station_ci = helper.bootstrap(
        joined, delta_fields, int(protocol["evaluation"]["bootstrap_seed"]),
        int(protocol["evaluation"]["bootstrap_resamples"]),
    )
    station_means = {}
    for station in STATIONS:
        station_rows = [row for row in joined if row["station"] == station]
        station_means[station] = {field: helper.equal_station_date(station_rows, field) for field in fields}
    gains = sum(station_means[station]["candidate_minus_market_rps"] < 0 for station in STATIONS)
    max_station_delta = max(station_means[station]["candidate_minus_market_rps"] for station in STATIONS)
    station_ci_safe = all(station_ci[station]["candidate_minus_market_rps"][0] <= 0 for station in STATIONS)
    tail_rows = [row for row in joined if row["tail_class"] == "open_tail"]
    tail_means = {field: helper.equal_station_date(tail_rows, field) for field in fields}
    time_means = helper.grouped_means(joined, "local_time_band", fields)
    gamma_identity_tolerance = float(protocol["model"]["identity_tolerance"])
    nonidentity_blocks = sum(abs(float(item["selected_gamma"]) - 1.0) > gamma_identity_tolerance for item in block_metrics)
    gate = protocol["evaluation"]["advance_gate"]
    gate_results = {
        "all_exact_minute_test_rows_required": len(joined) == int(pfe["outer_test_rows"]),
        "candidate_minus_market_practical_pass": means["candidate_minus_market_rps"] <= float(gate["candidate_minus_market_rps_at_or_below"]),
        "candidate_minus_market_ci_pass": pooled_ci["candidate_minus_market_rps"][1] < 0,
        "nonidentity_gamma_blocks_pass": nonidentity_blocks >= int(gate["minimum_nonidentity_gamma_blocks"]),
        "minimum_station_gains_pass": gains >= int(gate["minimum_station_point_improvements"]),
        "station_safeguards_pass": max_station_delta <= float(gate["maximum_station_point_degradation"]) and station_ci_safe,
        "open_tail_safeguard_pass": tail_means["candidate_minus_market_rps"] <= float(gate["open_tail_max_regression_vs_market"]),
    }
    gate_results["all_pass"] = all(gate_results.values())
    metrics = {
        "schema_version": 1,
        "experiment_id": EXP,
        "task": 82,
        "status": "ADVANCE_FRESH_CONFIRMATION_ONLY" if gate_results["all_pass"] else "NO_ADVANCE",
        "verdict": "EXPOSED_ACIS_PROXY_DEVELOPMENT_ONLY",
        "decisions": len(joined),
        "station_dates": len({(row["station"], row["event_local_date"]) for row in joined}),
        "station_count": len({row["station"] for row in joined}),
        "event_dates": len({row["event_local_date"] for row in joined}),
        "equal_station_date_means": means,
        "paired_station_stratified_date_bootstrap_95pct_ci": pooled_ci,
        "station_bootstrap_95pct_ci": station_ci,
        "station_equal_date_means": station_means,
        "station_point_improvement_count_vs_market": gains,
        "maximum_station_point_degradation_vs_market": max_station_delta,
        "no_station_ci_entirely_adverse_vs_market": station_ci_safe,
        "open_tail_diagnostics": {"decisions": len(tail_rows), "equal_station_date_means": tail_means},
        "by_local_time_band": time_means,
        "outer_blocks": block_metrics,
        "nonidentity_gamma_blocks": nonidentity_blocks,
        "advance_gate": gate_results,
        "protocol_sha256": file_sha(PREDECL),
        "preflight_sha256": file_sha(PREFLIGHT),
        "scorer_sha256": file_sha(SCRIPT),
        "scoring_commit": head,
        "uses_market_prices_for_model_fit": True,
        "produces_market_probabilities": True,
        "produces_trade_decisions": False,
        "new_data_collected": False,
        "fresh_independent_dates": 0,
        "exact_settlement_labels": False,
        "execution_edge_established": False,
        "limitations": protocol["limits"],
    }
    OUTPUT.mkdir(parents=True, exist_ok=False)
    columns = (
        "station", "event_local_date", "decision_time_utc", "local_time_band", "outer_block",
        "gamma", "tail_class", "candidate_rps", "market_rps", "c1_rps",
        "candidate_minus_market_rps", "candidate_minus_c1_rps",
    )
    scored_path = OUTPUT / "scored_rows.csv.gz"
    with gzip.open(scored_path, "wt", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(joined)
    metrics_bytes = (json.dumps(metrics, indent=2, sort_keys=True) + "\n").encode("utf-8")
    (OUTPUT / "metrics.json").write_bytes(metrics_bytes)
    manifest = {
        "schema_version": 1,
        "experiment_id": EXP,
        "status": metrics["status"],
        "verdict": metrics["verdict"],
        "protocol_sha256": metrics["protocol_sha256"],
        "preflight_sha256": metrics["preflight_sha256"],
        "scorer_sha256": metrics["scorer_sha256"],
        "scoring_commit": head,
        "market_rows_commit": protocol["market_rows"]["commit"],
        "market_rows_sha256": protocol["market_rows"]["sha256"],
        "exact_minute_key_set_sha256": protocol["population"]["key_set_sha256"],
        "test_key_set_sha256": pfe["outer_test_key_set_sha256"],
        "prediction_rows": len(joined),
        "artifacts": {
            "metrics.json": {"bytes": len(metrics_bytes), "sha256": sha(metrics_bytes)},
            "scored_rows.csv.gz": {"bytes": scored_path.stat().st_size, "sha256": file_sha(scored_path)},
        },
    }
    (OUTPUT / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return metrics


def main() -> None:
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--preflight-only", action="store_true")
    group.add_argument("--score", action="store_true")
    args = parser.parse_args()
    try:
        if args.preflight_only:
            protocol, _, _ = frozen_inputs()
            result = preflight_result()
            save_or_check_preflight(result, protocol)
            print(json.dumps(result, indent=2, sort_keys=True))
        else:
            print(json.dumps(score(), indent=2, sort_keys=True))
    except (CalibrationError, subprocess.CalledProcessError, OSError, ValueError) as exc:
        raise SystemExit(f"NO_SCORE: {exc}") from exc


if __name__ == "__main__":
    main()
