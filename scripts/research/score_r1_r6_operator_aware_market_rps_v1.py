"""One predeclared, existing-data RPS screen for R6 task #72.

The screen is allowed only after #72 passes its frozen weather gates. The
key-only preflight never parses market outcomes; scoring is one-shot and
requires the frozen protocol, candidate lock and preflight to be committed.
"""
from __future__ import annotations

import csv
import gzip
import hashlib
import importlib.util
import io
import json
import math
import subprocess
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np


ROOT = Path(__file__).resolve().parents[2]
EXP = "r1_r6_operator_aware_market_rps_v1"
EXP_ROOT = ROOT / "reports/research" / EXP
PREDECL = EXP_ROOT / "PREDECLARATION.json"
REGISTRY = ROOT / "experiments/registry" / (EXP + ".json")
LOCK = EXP_ROOT / "CANDIDATE_LOCK.json"
PREFLIGHT = EXP_ROOT / "PREFLIGHT.json"
ATTEMPT = EXP_ROOT / "score_attempt.json"
OUTPUT = EXP_ROOT / "scored"
SCRIPT = Path(__file__).resolve()
GRID = np.arange(40.0, 111.0, 1.0)
KEY_FIELDS = ("station", "event_local_date", "decision_time_utc")
MARKET_REQUIRED = (
    *KEY_FIELDS,
    "contract_strike_types",
    "contract_floor_strikes",
    "contract_cap_strikes",
    "winner_index",
    "c1_fixed_probabilities",
    "c1_fixed_rps",
    "market_probabilities",
    "market_rps",
    "local_time_band",
)


class ScreenError(RuntimeError):
    pass


def sha(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def file_identity(path: Path) -> dict[str, Any]:
    payload = path.read_bytes()
    return {"path": path.relative_to(ROOT).as_posix(), "bytes": len(payload), "sha256": sha(payload)}


def git_blob(commit: str, path: str, expected_bytes: int, expected_sha: str) -> bytes:
    payload = subprocess.run(
        ["git", "show", f"{commit}:{path}"], cwd=ROOT,
        check=True, capture_output=True,
    ).stdout
    if len(payload) != int(expected_bytes) or sha(payload) != expected_sha:
        raise ScreenError(f"frozen Git source identity mismatch: {path}")
    return payload


def verify_local(path: Path, spec: dict[str, Any]) -> None:
    if not path.is_file():
        raise ScreenError(f"missing frozen local source: {path}")
    identity = file_identity(path)
    if identity["bytes"] != int(spec["bytes"]) or identity["sha256"] != spec["sha256"]:
        raise ScreenError(f"frozen local source identity mismatch: {path}")


def canonical_key(row: dict[str, str]) -> tuple[str, str, str]:
    station = row["station"].strip()
    event_date = row["event_local_date"].strip()
    dt = datetime.fromisoformat(row["decision_time_utc"].strip().replace("Z", "+00:00"))
    if dt.tzinfo is None:
        raise ScreenError("decision timestamp is not timezone-aware")
    utc = dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return station, event_date, utc


def key_set_sha(keys: set[tuple[str, str, str]]) -> str:
    payload = "".join("\t".join(key) + "\n" for key in sorted(keys)).encode("utf-8")
    return sha(payload)


def parse_helper(protocol: dict[str, Any]):
    spec = protocol["local_sources"]["market_helpers"]
    path = ROOT / spec["path"]
    verify_local(path, spec)
    module_spec = importlib.util.spec_from_file_location("r1_operator_market_helpers", path)
    if module_spec is None or module_spec.loader is None:
        raise ScreenError("cannot load frozen market-RPS helpers")
    module = importlib.util.module_from_spec(module_spec)
    module_spec.loader.exec_module(module)
    return module


def skew_survival(location: float, scale: float, skew: float) -> np.ndarray:
    if not all(math.isfinite(x) for x in (location, scale, skew)) or scale <= 0:
        raise ScreenError("invalid fixed-skew logistic parameters")
    if not (-1.0 < skew < 1.0):
        raise ScreenError("signed skew is outside its valid range")
    delta = location - GRID
    width = np.where(delta > 0.0, scale * (1.0 + skew), scale * (1.0 - skew))
    survival = 1.0 / (1.0 + np.exp(-np.clip(delta / width, -40.0, 40.0)))
    if not np.isfinite(survival).all() or np.any(np.diff(survival) > 1e-12):
        raise ScreenError("invalid or nonmonotone survival distribution")
    return survival


def parse_parameters(row: dict[str, str], fields: tuple[str, str, str]) -> dict[str, Any]:
    try:
        location, scale, skew = (float(row[name]) for name in fields)
    except (KeyError, TypeError, ValueError) as exc:
        raise ScreenError("distribution row does not match the frozen schema") from exc
    survival = skew_survival(location, scale, skew)
    return {"location": location, "scale": scale, "skew": skew, "survival": survival}


def read_predictions(
    blob: bytes,
    expected_rows: int,
    fields: tuple[str, str, str],
    base_center_field: str | None = None,
) -> dict[tuple[str, str, str], dict[str, Any]]:
    rows: dict[tuple[str, str, str], dict[str, Any]] = {}
    with gzip.GzipFile(fileobj=io.BytesIO(blob), mode="rb") as zipped:
        with io.TextIOWrapper(zipped, encoding="utf-8", newline="") as stream:
            reader = csv.DictReader(stream)
            required = {*KEY_FIELDS, *fields}
            if base_center_field is not None:
                required.add(base_center_field)
            if not required.issubset(reader.fieldnames or []):
                raise ScreenError("frozen prediction schema mismatch")
            for source_row in reader:
                key = canonical_key(source_row)
                if key in rows:
                    raise ScreenError(f"duplicate prediction key: {key}")
                parsed = parse_parameters(source_row, fields)
                try:
                    parsed["base_location"] = float(source_row[base_center_field]) if base_center_field else parsed["location"]
                except (KeyError, TypeError, ValueError) as exc:
                    raise ScreenError("missing frozen source-center field") from exc
                rows[key] = parsed
    if len(rows) != int(expected_rows):
        raise ScreenError("frozen prediction row count mismatch")
    return rows


def market_keys_and_c1(blob: bytes, expected_rows: int, helper) -> tuple[list[tuple[str, str, str]], dict]:
    keys: list[tuple[str, str, str]] = []
    c1: dict[tuple[str, str, str], list[float]] = {}
    seen: set[tuple[str, str, str]] = set()
    with gzip.GzipFile(fileobj=io.BytesIO(blob), mode="rb") as zipped:
        with io.TextIOWrapper(zipped, encoding="utf-8", newline="") as stream:
            reader = csv.reader(stream)
            header = next(reader, None)
            if header is None:
                raise ScreenError("market panel is empty")
            indexes = {name: header.index(name) for name in (*KEY_FIELDS, "c1_fixed_probabilities") if name in header}
            if len(indexes) != len(KEY_FIELDS) + 1:
                raise ScreenError("market panel key/C1 schema mismatch")
            for values in reader:
                row = {name: values[indexes[name]] for name in indexes}
                key = canonical_key(row)
                if key in seen:
                    raise ScreenError(f"duplicate market key: {key}")
                seen.add(key)
                keys.append(key)
                c1[key] = helper.parse_vector(row["c1_fixed_probabilities"], "corrected C1 probabilities")
    if len(keys) != int(expected_rows):
        raise ScreenError("market panel row count mismatch")
    return keys, c1


def load_protocol() -> dict[str, Any]:
    predeclared = PREDECL.read_bytes()
    if not REGISTRY.is_file() or REGISTRY.read_bytes() != predeclared:
        raise ScreenError("report predeclaration and canonical experiment registry must match byte-for-byte")
    protocol = json.loads(predeclared.decode("utf-8"))
    if protocol.get("status") != "FROZEN_BEFORE_MARKET_ROW_SCORING":
        raise ScreenError("protocol is not frozen")
    return protocol


def candidate_sources(protocol: dict[str, Any]) -> tuple[dict, bytes, bytes, bytes]:
    if not LOCK.is_file():
        raise ScreenError("candidate result lock is not available")
    lock_bytes = LOCK.read_bytes()
    committed_lock = subprocess.run(
        ["git", "show", f"HEAD:{LOCK.relative_to(ROOT).as_posix()}"],
        cwd=ROOT, check=True, capture_output=True,
    ).stdout
    if lock_bytes != committed_lock:
        raise ScreenError("candidate result lock must be committed unchanged")
    lock = json.loads(lock_bytes.decode("utf-8"))
    if (lock.get("source_task") != 72
            or lock.get("source_branch") != protocol["candidate"]["branch"]
            or lock.get("status") != "WEATHER_GATE_PASS"
            or lock.get("registered_verdict") != protocol["candidate"]["required_registered_verdict"]
            or lock.get("market_outcomes_read") is not False):
        raise ScreenError("R6 #72 did not satisfy the frozen weather-only eligibility gate")
    result_commit = str(lock.get("result_commit", ""))
    if len(result_commit) != 40:
        raise ScreenError("candidate result commit is not a full Git identity")
    blobs = {}
    for name in ("predictions", "metrics", "manifest"):
        spec = lock.get(name, {})
        if spec.get("path") != protocol["candidate"][f"{name if name != 'predictions' else 'result'}_path"]:
            if name == "predictions" and spec.get("path") == protocol["candidate"]["result_path"]:
                pass
            else:
                raise ScreenError(f"candidate lock {name} path differs from the frozen task #72 output")
        blobs[name] = git_blob(result_commit, spec["path"], spec["bytes"], spec["sha256"])
    metrics = json.loads(blobs["metrics"].decode("utf-8"))
    manifest = json.loads(blobs["manifest"].decode("utf-8"))
    registered = protocol["candidate"]["registration"]
    registered_blob = git_blob(protocol["candidate"]["prescore_commit"], registered["path"],
                               registered["bytes"], registered["sha256"])
    if metrics.get("experiment_id") != "researcher6_operator_aware_center_v1" or metrics.get("registered_verdict") != protocol["candidate"]["required_registered_verdict"]:
        raise ScreenError("candidate weather metrics do not bind the frozen #72 pass verdict")
    if (manifest.get("experiment_id") != "researcher6_operator_aware_center_v1"
            or manifest.get("production_inference_enabled") is not False
            or manifest.get("exact_target_operator_bound") is not False
            or manifest.get("exposed_historical_data_only") is not True
            or manifest.get("preregistered_protocol_sha256") != sha(registered_blob)):
        raise ScreenError("candidate manifest does not match the exposed development scope")
    scored = manifest.get("scored_artifacts", {}).get("predictions.csv.gz", {})
    if scored.get("sha256") != lock["predictions"]["sha256"] or int(scored.get("bytes", -1)) != int(lock["predictions"]["bytes"]):
        raise ScreenError("candidate manifest and candidate lock disagree on prediction identity")
    return lock, blobs["predictions"], blobs["metrics"], blobs["manifest"]


def fixed_sources(protocol: dict[str, Any]) -> tuple[bytes, bytes, bytes]:
    reference = protocol["reference_55"]
    market = protocol["market_rows"]
    base_blob = git_blob(reference["commit"], reference["path"], reference["bytes"], reference["sha256"])
    market_blob = git_blob(market["commit"], market["path"], market["bytes"], market["sha256"])
    bench = protocol["benchmark_summary"]
    bench_path = ROOT / bench["path"]
    verify_local(bench_path, bench)
    return base_blob, market_blob, bench_path.read_bytes()


def resolve_inputs(protocol: dict[str, Any]) -> tuple[dict, dict, dict, bytes, bytes, bytes]:
    lock, candidate_blob, metrics_blob, manifest_blob = candidate_sources(protocol)
    base_blob, market_blob, bench_blob = fixed_sources(protocol)
    candidate = read_predictions(candidate_blob, protocol["candidate"]["expected_rows"],
                                 tuple(protocol["distribution"]["candidate_fields"]),
                                 base_center_field="b_location_f")
    reference = read_predictions(base_blob, protocol["reference_55"]["rows"],
                                 tuple(protocol["distribution"]["reference_55_fields"]))
    if set(candidate) != set(reference):
        raise ScreenError("R6 #72 candidate and fixed #55 key sets differ")
    expected_keys_sha = protocol["population"]["candidate_key_set_sha256"] if "candidate_key_set_sha256" in protocol["population"] else protocol["candidate"]["expected_key_set_sha256"]
    if key_set_sha(set(candidate)) != expected_keys_sha:
        raise ScreenError("candidate key set differs from the frozen original B/#55 universe")
    max_base_center_diff = max(abs(candidate[k]["base_location"] - reference[k]["location"]) for k in candidate)
    max_scale_diff = max(abs(candidate[k]["scale"] - reference[k]["scale"]) for k in candidate)
    max_skew_diff = max(abs(candidate[k]["skew"] - reference[k]["skew"]) for k in candidate)
    if max_base_center_diff > 1e-8 or max_scale_diff > 1e-10 or max_skew_diff > 1e-12:
        raise ScreenError("#72 candidate does not retain frozen #55 location/scale/skew inputs")
    helper = parse_helper(protocol)
    market_keys, c1_by_key = market_keys_and_c1(market_blob, protocol["market_rows"]["rows"], helper)
    bench = json.loads(bench_blob.decode("utf-8"))
    if bench.get("status") != "AUTHORITATIVE_C1_INFORMATIONAL_BENCHMARK":
        raise ScreenError("corrected C1 benchmark status mismatch")
    return lock, candidate, reference, market_blob, bench_blob, metrics_blob


def preflight() -> dict[str, Any]:
    protocol = load_protocol()
    assert_committed(PREDECL)
    assert_committed(REGISTRY)
    assert_committed(SCRIPT)
    lock_bytes = assert_committed(LOCK)
    dirty = subprocess.run(["git", "status", "--porcelain"], cwd=ROOT,
                           check=True, capture_output=True, text=True).stdout
    if dirty.strip():
        raise ScreenError("key-only preflight requires a clean committed worktree")
    verify_local(SCRIPT, protocol["scorer"])
    lock, candidate, reference, market_blob, bench_blob, metrics_blob = resolve_inputs(protocol)
    helper = parse_helper(protocol)
    market_keys, c1_by_key = market_keys_and_c1(market_blob, protocol["market_rows"]["rows"], helper)
    candidate_keys = set(candidate)
    market_key_set = set(market_keys)
    fallback_keys = market_key_set - candidate_keys
    matched = market_key_set & candidate_keys
    p = protocol["population"]
    if (len(matched) != p["matched_market_rows"]
            or len(fallback_keys) != p["fallback_rows"]
            or key_set_sha(fallback_keys) != p["fallback_keys_sha256"]
            or key_set_sha(market_key_set) != p["market_key_set_sha256"]):
        raise ScreenError("candidate-to-market coverage or exact fallback identity mismatch")
    max_base_center_diff = max(
        abs(candidate[k]["base_location"] - reference[k]["location"])
        for k in candidate
    )
    counts = dict(sorted(Counter(k[0] for k in fallback_keys).items()))
    station_dates = len({(k[0], k[1]) for k in market_key_set})
    result = {
        "status": "PREFLIGHT_PASS_NO_MARKET_OUTCOME_SCORING",
        "experiment_id": EXP,
        "scoring_performed": False,
        "market_outcomes_read": False,
        "candidate_result_commit": lock["result_commit"],
        "candidate_lock_sha256": sha(lock_bytes),
        "candidate_rows": len(candidate),
        "candidate_key_set_sha256": key_set_sha(candidate_keys),
        "reference_55_rows": len(reference),
        "market_rows": len(market_keys),
        "market_key_set_sha256": key_set_sha(market_key_set),
        "matched_market_rows": len(matched),
        "fallback_rows": len(fallback_keys),
        "fallback_station_counts": counts,
        "fallback_station_dates": len({(k[0], k[1]) for k in fallback_keys}),
        "fallback_keys_sha256": key_set_sha(fallback_keys),
        "candidate_predictions_sha256": lock["predictions"]["sha256"],
        "station_count": len({k[0] for k in market_key_set}),
        "station_dates": station_dates,
        "max_candidate_base_center_vs_reference55_difference_f": max_base_center_diff,
        "max_candidate_center_adjustment_vs_reference55_f": max(abs(candidate[k]["location"] - reference[k]["location"]) for k in candidate),
        "market_rows_sha256": sha(market_blob),
        "candidate_metrics_sha256": sha(metrics_blob),
        "benchmark_sha256": sha(bench_blob),
        "candidate_probability_grid_f": [40, 110],
        "candidate_distributions_reconstructed": True,
        "fallback_policy": "Use same-row frozen corrected C1 vector for the exact 1,433 market-only keys, identically for #72 and #55.",
    }
    if (result["market_rows"] != p["market_rows"]
            or result["station_count"] != len(p["stations"])
            or result["station_dates"] != p["station_dates"]
            or result["fallback_station_counts"] != p["fallback_station_counts"]):
        raise ScreenError("market population differs from frozen design")
    if PREFLIGHT.exists():
        raise ScreenError("preflight output already exists; refusing overwrite")
    PREFLIGHT.write_text(json.dumps(result, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    return result


def assert_committed(path: Path) -> bytes:
    local = path.read_bytes()
    relative = path.relative_to(ROOT).as_posix()
    committed = subprocess.run(["git", "show", f"HEAD:{relative}"], cwd=ROOT,
                               check=True, capture_output=True).stdout
    if local != committed:
        raise ScreenError(f"required frozen file is not committed unchanged: {relative}")
    return local


def score_rows(protocol: dict[str, Any], candidate: dict, reference: dict, market_blob: bytes, helper) -> list[dict[str, Any]]:
    joined: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()
    with gzip.GzipFile(fileobj=io.BytesIO(market_blob), mode="rb") as zipped:
        with io.TextIOWrapper(zipped, encoding="utf-8", newline="") as stream:
            reader = csv.DictReader(stream)
            if not set(MARKET_REQUIRED).issubset(reader.fieldnames or []):
                raise ScreenError("market score panel schema mismatch")
            for market in reader:
                key = canonical_key(market)
                if key in seen:
                    raise ScreenError(f"duplicate market score key: {key}")
                seen.add(key)
                winner = int(market["winner_index"])
                c1 = helper.parse_vector(market["c1_fixed_probabilities"], "corrected C1 probabilities")
                midpoint = helper.parse_vector(market["market_probabilities"], "normalized midpoint probabilities")
                if not math.isclose(helper.rps(c1, winner), float(market["c1_fixed_rps"]), rel_tol=0.0, abs_tol=2e-12):
                    raise ScreenError("stored corrected C1 RPS did not reconstruct")
                if not math.isclose(helper.rps(midpoint, winner), float(market["market_rps"]), rel_tol=0.0, abs_tol=2e-12):
                    raise ScreenError("stored normalized midpoint RPS did not reconstruct")
                cand = candidate.get(key)
                ref = reference.get(key)
                if cand is None or ref is None:
                    candidate_probs = c1
                    reference_probs = c1
                    used_fallback = True
                else:
                    candidate_probs = helper.bracket_probabilities(cand["survival"], market)
                    reference_probs = helper.bracket_probabilities(ref["survival"], market)
                    used_fallback = False
                cand_score = helper.rps(candidate_probs, winner)
                ref_score = helper.rps(reference_probs, winner)
                mid_score = helper.rps(midpoint, winner)
                joined.append({
                    "station": key[0],
                    "event_local_date": key[1],
                    "decision_time_utc": key[2],
                    "local_time_band": market["local_time_band"],
                    "winner_tail": int(winner in (0, 5)),
                    "used_c1_fallback": int(used_fallback),
                    "candidate_rps": cand_score,
                    "reference55_c1_rps": ref_score,
                    "c1_rps": helper.rps(c1, winner),
                    "midpoint_rps": mid_score,
                    "delta_midpoint": cand_score - mid_score,
                    "delta_reference55_c1": cand_score - ref_score,
                })
    if len(joined) != int(protocol["population"]["market_rows"]):
        raise ScreenError("score row count differs from the all-decision denominator")
    return joined


def write_rows(path: Path, rows: list[dict[str, Any]]) -> None:
    columns = ("station", "event_local_date", "decision_time_utc", "local_time_band",
               "winner_tail", "used_c1_fallback", "candidate_rps", "reference55_c1_rps",
               "c1_rps", "midpoint_rps", "delta_midpoint", "delta_reference55_c1")
    raw = io.BytesIO()
    with gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as zipped:
        with io.TextIOWrapper(zipped, encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=columns, lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
    path.write_bytes(raw.getvalue())


def score() -> dict[str, Any]:
    if ATTEMPT.exists() or OUTPUT.exists():
        raise ScreenError("one-score budget already used; refusing rerun or overwrite")
    protocol = load_protocol()
    assert_committed(PREDECL)
    assert_committed(REGISTRY)
    assert_committed(SCRIPT)
    lock_bytes = assert_committed(LOCK)
    preflight_bytes = assert_committed(PREFLIGHT)
    preflight_result = json.loads(preflight_bytes.decode("utf-8"))
    if preflight_result.get("status") != "PREFLIGHT_PASS_NO_MARKET_OUTCOME_SCORING" or preflight_result.get("market_outcomes_read") is not False:
        raise ScreenError("committed key-only preflight is not a pass")
    dirty = subprocess.run(["git", "status", "--porcelain"], cwd=ROOT,
                           check=True, capture_output=True, text=True).stdout
    if dirty.strip():
        raise ScreenError("market scoring requires a clean committed worktree")
    attempt = {
        "experiment_id": EXP,
        "status": "SCORE_ATTEMPT_STARTED",
        "market_outcomes_read": False,
        "head": subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT,
                                check=True, capture_output=True, text=True).stdout.strip(),
        "protocol_sha256": sha(PREDECL.read_bytes()),
        "registry_sha256": sha(REGISTRY.read_bytes()),
        "scorer_sha256": sha(SCRIPT.read_bytes()),
        "candidate_lock_sha256": sha(lock_bytes),
        "preflight_sha256": sha(preflight_bytes),
    }
    try:
        with ATTEMPT.open("x", encoding="utf-8", newline="") as stream:
            json.dump(attempt, stream, sort_keys=True, indent=2)
            stream.write("\n")
    except FileExistsError as exc:
        raise ScreenError("score-attempt marker already exists") from exc

    lock, candidate, reference, market_blob, bench_blob, metrics_blob = resolve_inputs(protocol)
    if (preflight_result.get("candidate_lock_sha256") != sha(lock_bytes)
            or preflight_result.get("candidate_result_commit") != lock["result_commit"]
            or preflight_result.get("candidate_predictions_sha256") != lock["predictions"]["sha256"]):
        raise ScreenError("committed key-only preflight does not match the frozen candidate lock")
    helper = parse_helper(protocol)
    joined = score_rows(protocol, candidate, reference, market_blob, helper)
    benchmark = json.loads(bench_blob.decode("utf-8"))
    reconstructed_c1 = helper.equal_station_date(joined, "c1_rps")
    reconstructed_midpoint = helper.equal_station_date(joined, "midpoint_rps")
    if (not math.isclose(reconstructed_c1, protocol["benchmark_summary"]["c1_rps"], rel_tol=0.0, abs_tol=2e-12)
            or not math.isclose(reconstructed_midpoint, protocol["benchmark_summary"]["normalized_midpoint_rps"], rel_tol=0.0, abs_tol=2e-12)
            or benchmark.get("mapping") != "D011 integer daily-high bracket mapping"):
        raise ScreenError("authoritative C1/midpoint benchmark did not reconstruct")
    p = protocol["population"]
    if sum(int(row["used_c1_fallback"]) for row in joined) != p["fallback_rows"]:
        raise ScreenError("score-time fallback count differs from the frozen preflight")
    metrics = summarize(protocol, joined, helper)
    OUTPUT.mkdir(parents=True, exist_ok=False)
    rows_path = OUTPUT / "scored_rows.csv.gz"
    metrics_path = OUTPUT / "metrics.json"
    write_rows(rows_path, joined)
    metrics_path.write_text(json.dumps(metrics, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    manifest = {
        "experiment_id": EXP,
        "board_task": 89,
        "status": "EXPOSED_INFORMATIONAL_MARKET_RPS_SCREEN",
        "verdict": metrics["verdict"],
        "candidate_task": 72,
        "candidate_result_commit": lock["result_commit"],
        "candidate_predictions_sha256": lock["predictions"]["sha256"],
        "reference55_sha256": protocol["reference_55"]["sha256"],
        "market_rows_sha256": sha(market_blob),
        "protocol_sha256": sha(PREDECL.read_bytes()),
        "scorer_sha256": sha(SCRIPT.read_bytes()),
        "preflight_sha256": sha(PREFLIGHT.read_bytes()),
        "artifacts": {p.name: file_identity(p) for p in (rows_path, metrics_path)},
        "market_data_collected": False,
        "weather_data_collected": False,
        "executable_prices_used": False,
        "production_inference_enabled": False,
    }
    (OUTPUT / "manifest.json").write_text(json.dumps(manifest, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    (EXP_ROOT / "REPORT.md").write_text(render_report(metrics, manifest), encoding="utf-8")
    attempt["status"] = "SCORE_COMPLETED"
    attempt["market_outcomes_read"] = True
    ATTEMPT.write_text(json.dumps(attempt, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    return metrics


def summarize(protocol: dict[str, Any], rows: list[dict[str, Any]], helper) -> dict[str, Any]:
    fields = ("delta_midpoint", "delta_reference55_c1")
    ci, station_ci = helper.bootstrap(rows, fields, protocol["evaluation"]["bootstrap_seed"],
                                      protocol["evaluation"]["bootstrap_resamples"])
    means = {field: helper.equal_station_date(rows, field) for field in fields}
    station_means = {}
    for station in protocol["population"]["stations"]:
        local = [row for row in rows if row["station"] == station]
        station_means[station] = {
            "candidate_minus_midpoint": helper.equal_station_date(local, "delta_midpoint"),
            "candidate_minus_reference55_c1": helper.equal_station_date(local, "delta_reference55_c1"),
            "ci95": station_ci[station],
        }
    tail = [row for row in rows if row["winner_tail"]]
    matched = [row for row in rows if not row["used_c1_fallback"]]
    tail_gaps = {
        "candidate_minus_midpoint": helper.equal_station_date(tail, "delta_midpoint"),
        "candidate_minus_reference55_c1": helper.equal_station_date(tail, "delta_reference55_c1"),
    }
    matched_means = {field: helper.equal_station_date(matched, field) for field in fields}
    gates = protocol["evaluation"]["advance_gates"]
    station_gains_mid = sum(v["candidate_minus_midpoint"] < 0 for v in station_means.values())
    station_gains_55 = sum(v["candidate_minus_reference55_c1"] < 0 for v in station_means.values())
    no_wholly_adverse = all(
        station_ci[s][field][0] <= 0.0
        for s in protocol["population"]["stations"]
        for field in fields
    )
    gate_results = {
        "weather_gate_passed": True,
        "midpoint_effect_and_ci": means["delta_midpoint"] <= gates["midpoint_delta_at_most"] and ci["delta_midpoint"][1] < 0.0,
        "reference55_effect_and_ci": means["delta_reference55_c1"] <= gates["reference_55_c1_delta_at_most"] and ci["delta_reference55_c1"][1] < 0.0,
        "station_improvements": station_gains_mid >= gates["minimum_station_point_improvements_against_both"] and station_gains_55 >= gates["minimum_station_point_improvements_against_both"],
        "station_intervals": no_wholly_adverse,
        "open_tail_safety": tail_gaps["candidate_minus_midpoint"] <= gates["maximum_open_tail_regression_vs_either"] and tail_gaps["candidate_minus_reference55_c1"] <= gates["maximum_open_tail_regression_vs_either"],
        "all_market_rows": len(rows) == gates["all_market_rows_required"],
        "fallback_identity": sum(int(row["used_c1_fallback"]) for row in rows) == protocol["population"]["fallback_rows"],
    }
    return {
        "experiment_id": EXP,
        "board_task": 89,
        "verdict": "ADVANCE_FRESH_CONFIRMATION_ONLY" if all(gate_results.values()) else "NO_ADVANCE",
        "scope": "exposed historical ACIS-proxy outcomes and normalized midpoint; informational only",
        "decision_count": len(rows),
        "station_date_count": len({(r["station"], r["event_local_date"]) for r in rows}),
        "station_count": len(station_means),
        "fallback_rows": sum(int(row["used_c1_fallback"]) for row in rows),
        "policy_rps": {
            "candidate_rps": helper.equal_station_date(rows, "candidate_rps"),
            "reference55_c1_rps": helper.equal_station_date(rows, "reference55_c1_rps"),
            "c1_rps": helper.equal_station_date(rows, "c1_rps"),
            "normalized_midpoint_rps": helper.equal_station_date(rows, "midpoint_rps"),
        },
        "candidate_minus_comparator_rps": means,
        "paired_station_date_ci95": ci,
        "station_results": station_means,
        "local_time_band_results": helper.grouped_means(rows, "local_time_band", (*fields, "candidate_rps", "reference55_c1_rps", "midpoint_rps")),
        "open_tail": {"decision_count": len(tail), "candidate_minus_comparator_rps": tail_gaps},
        "exact_match_only": {"decision_count": len(matched), "candidate_minus_comparator_rps": matched_means},
        "gate_results": gate_results,
        "market_mapping": "D011: lower 1-S(c); inclusive interior S(f)-S(c+1); upper S(f+1)",
        "rps_definition": "mean of five cumulative squared probability errors",
        "bootstrap": {"unit": "event date stratified by station", "resamples": protocol["evaluation"]["bootstrap_resamples"], "seed": protocol["evaluation"]["bootstrap_seed"]},
        "limits": ["no executable quotes, fills, fees or liquidity", "ACIS proxy outcome", "historically exposed market panel", "source-ready timing and exact settlement parity not certified"],
    }


def render_report(metrics: dict[str, Any], manifest: dict[str, Any]) -> str:
    deltas = metrics["candidate_minus_comparator_rps"]
    cis = metrics["paired_station_date_ci95"]
    return f"""# R1 task #89 — conditional market-RPS screen for R6 #72

**Verdict: {metrics['verdict']}**

Candidate result commit: `{manifest['candidate_result_commit']}`.

Screen status: exposed informational historical comparison; no execution claim.

| Comparison | RPS difference | 95% paired station-date interval |
|---|---:|---:|
| #72 policy − normalized midpoint | {deltas['delta_midpoint']:.8f} | [{cis['delta_midpoint'][0]:.8f}, {cis['delta_midpoint'][1]:.8f}] |
| #72 policy − #55/C1 fallback | {deltas['delta_reference55_c1']:.8f} | [{cis['delta_reference55_c1'][0]:.8f}, {cis['delta_reference55_c1'][1]:.8f}] |

Decision rows: {metrics['decision_count']:,} across {metrics['station_date_count']:,} station-dates and {metrics['station_count']} stations; C1 fallback rows: {metrics['fallback_rows']:,}. The complete diagnostics and gate results are in `scored/metrics.json`.

This screen used only committed historical market rows and a saved #72 weather output. It used no new data, executable prices, orders, fills, fees, or liquidity. The outcome is an ACIS proxy and the market panel has already been exposed; any pass requires fresh independent confirmation.
"""


def main() -> None:
    import argparse
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--preflight", action="store_true", help="key and identity checks only; no market outcomes")
    mode.add_argument("--score", action="store_true", help="one frozen market-outcome score after all gates")
    args = parser.parse_args()
    result = preflight() if args.preflight else score()
    print(json.dumps(result, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
