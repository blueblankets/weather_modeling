"""One frozen market-RPS screen of saved Researcher 5 task #51 output."""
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
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np


ROOT = Path(__file__).resolve().parents[2]
EXP = "r1_r5_hrrr_path_market_rps_v1"
EXP_ROOT = ROOT / "reports/research" / EXP
PREDECL = EXP_ROOT / "PREDECLARATION.json"
PREFLIGHT = EXP_ROOT / "PREFLIGHT.json"
SCRIPT = Path(__file__).resolve()
OUTPUT = EXP_ROOT / "scored"
STATIONS = ("KATL", "KAUS", "KBOS", "KDEN", "KLAX", "KMSY", "KPHX", "KSEA")
KEY_FIELDS = ("station", "event_local_date", "decision_time_utc")
MARKET_FIELDS = (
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
CANDIDATE_FIELDS = (
    *KEY_FIELDS,
    "fold_id",
    "local_time",
    "b_location_f",
    "candidate_location_f",
    "b_scale_f",
    "candidate_scale_f",
    "candidate_survival_40_to_110_f",
)
B_FIELDS = (*KEY_FIELDS, "candidate_location_f", "candidate_scale_f")


class MarketScreenError(RuntimeError):
    pass


def sha(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def file_sha(path: Path) -> str:
    return sha(path.read_bytes())


def verify_local(path: Path, spec: dict[str, Any]) -> None:
    if not path.is_file():
        raise MarketScreenError(f"missing frozen local source: {path}")
    if path.stat().st_size != int(spec["bytes"]) or file_sha(path) != spec["sha256"]:
        raise MarketScreenError(f"frozen local source identity mismatch: {path}")


def git_blob(commit: str, path: str, expected_bytes: int, expected_sha: str) -> bytes:
    payload = subprocess.run(
        ["git", "show", f"{commit}:{path}"], cwd=ROOT,
        check=True, capture_output=True,
    ).stdout
    if len(payload) != int(expected_bytes) or sha(payload) != expected_sha:
        raise MarketScreenError(f"frozen Git source identity mismatch: {path}")
    return payload


def canonical_key(row: dict[str, str]) -> tuple[str, str, str]:
    station = row["station"].strip()
    event_date = row["event_local_date"].strip()
    parsed = datetime.fromisoformat(row["decision_time_utc"].strip().replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise MarketScreenError("decision time is missing a timezone")
    utc = parsed.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return station, event_date, utc


def key_set_sha(keys: set[tuple[str, str, str]]) -> str:
    payload = "".join("\t".join(key) + "\n" for key in sorted(keys)).encode("utf-8")
    return sha(payload)


def load_module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise MarketScreenError(f"cannot import frozen helper: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def frozen_inputs() -> tuple[dict, dict, dict, dict, dict, bytes, bytes, bytes]:
    protocol = json.loads(PREDECL.read_text(encoding="utf-8"))
    if protocol.get("status") != "FROZEN_BEFORE_MARKET_ROW_SCORING":
        raise MarketScreenError("market screen protocol is not frozen")
    verify_local(SCRIPT, protocol["scorer"])

    source = protocol["candidate"]
    candidate_blob = git_blob(
        source["commit"], source["predictions"]["path"],
        source["predictions"]["bytes"], source["predictions"]["sha256"],
    )
    manifest_blob = git_blob(
        source["commit"], source["manifest"]["path"],
        source["manifest"]["bytes"], source["manifest"]["sha256"],
    )
    metrics_blob = git_blob(
        source["commit"], source["metrics"]["path"],
        source["metrics"]["bytes"], source["metrics"]["sha256"],
    )
    audit_blob = git_blob(
        source["commit"], source["saved_output_audit"]["path"],
        source["saved_output_audit"]["bytes"], source["saved_output_audit"]["sha256"],
    )
    bspec = protocol["family_b_predictions"]
    b_blob = git_blob(bspec["commit"], bspec["path"], bspec["bytes"], bspec["sha256"])
    mspec = protocol["market_rows"]
    market_blob = git_blob(mspec["commit"], mspec["path"], mspec["bytes"], mspec["sha256"])

    for name, spec in protocol["local_sources"].items():
        verify_local(ROOT / spec["path"], spec)
    manifest = json.loads(manifest_blob.decode("utf-8"))
    metrics = json.loads(metrics_blob.decode("utf-8"))
    audit = json.loads(audit_blob.decode("utf-8"))
    benchmark = json.loads((ROOT / protocol["benchmark_summary"]["path"]).read_text(encoding="utf-8"))

    if (manifest.get("verdict") != "ADVANCE_FRESH_CONFIRMATION_ONLY"
            or manifest.get("status") != "EXPOSED_DEVELOPMENT_NO_PROMOTION"
            or manifest.get("predictions_sha256") != source["predictions"]["sha256"]
            or int(manifest.get("prediction_rows", -1)) != int(source["predictions"]["rows"])):
        raise MarketScreenError("#51 immutable candidate manifest does not bind its saved predictions")
    if (metrics.get("experiment_id") != "researcher5_hrrr_path_gate_v1"
            or int(metrics.get("decision_count", -1)) != int(source["predictions"]["rows"])
            or metrics.get("market_prices_used") is not False
            or metrics.get("authoritative_kalshi_settlement_labels") is not False
            or metrics.get("confirmed_model_improvement") is not False):
        raise MarketScreenError("#51 weather-only development metrics identity changed")
    if audit.get("status") != "PASS_OUTPUT_ARITHMETIC_NOT_INDEPENDENT_TRAINING":
        raise MarketScreenError("#51 saved-output arithmetic audit is not PASS")

    expected_panel = protocol["market_population"]
    if (benchmark.get("status") != "AUTHORITATIVE_C1_INFORMATIONAL_BENCHMARK"
            or benchmark.get("source_row_artifact_sha256") != mspec["sha256"]
            or int(benchmark.get("population", {}).get("decisions", -1)) != int(expected_panel["decisions"])
            or int(benchmark.get("population", {}).get("station_dates", -1)) != int(expected_panel["station_dates"])):
        raise MarketScreenError("frozen benchmark summary does not bind the market row source")
    mapping = benchmark.get("mapping", {})
    if (mapping.get("survival_semantics") != "S(k)=P(integer settlement temperature >= k)"
            or mapping.get("lower_tail_T_lt_c") != "1-S(c)"
            or mapping.get("inclusive_interior_f_le_T_le_c") != "S(f)-S(c+1)"
            or mapping.get("upper_tail_T_gt_f") != "S(f+1)"):
        raise MarketScreenError("D011 integer-bracket mapping contract changed")
    return protocol, manifest, metrics, audit, benchmark, candidate_blob, b_blob, market_blob


def read_candidate_rows(blob: bytes, expected_rows: int) -> dict[tuple[str, str, str], dict[str, Any]]:
    output = {}
    with gzip.GzipFile(fileobj=io.BytesIO(blob), mode="rb") as zipped:
        with io.TextIOWrapper(zipped, encoding="utf-8", newline="") as stream:
            reader = csv.DictReader(stream)
            if not set(CANDIDATE_FIELDS).issubset(reader.fieldnames or []):
                raise MarketScreenError("#51 saved prediction schema mismatch")
            for row in reader:
                key = canonical_key(row)
                if key in output:
                    raise MarketScreenError(f"duplicate #51 prediction key: {key}")
                try:
                    survival = np.asarray(
                        [float(token) for token in row["candidate_survival_40_to_110_f"].split("|")],
                        dtype=float,
                    )
                    numeric = {
                        "fold_id": int(row["fold_id"]),
                        "local_time": row["local_time"],
                        "b_location_f": float(row["b_location_f"]),
                        "candidate_location_f": float(row["candidate_location_f"]),
                        "b_scale_f": float(row["b_scale_f"]),
                        "candidate_scale_f": float(row["candidate_scale_f"]),
                        "survival": survival,
                    }
                except (TypeError, ValueError) as exc:
                    raise MarketScreenError(f"invalid saved #51 forecast values for {key}") from exc
                if (survival.shape != (71,) or not np.isfinite(survival).all()
                        or float(np.min(survival)) < -1e-10 or float(np.max(survival)) > 1.0 + 1e-10
                        or np.any(np.diff(survival) > 1e-10)
                        or not math.isfinite(numeric["candidate_location_f"])
                        or not math.isfinite(numeric["b_location_f"])
                        or not math.isfinite(numeric["candidate_scale_f"])
                        or not math.isfinite(numeric["b_scale_f"])
                        or numeric["candidate_scale_f"] <= 0 or numeric["b_scale_f"] <= 0):
                    raise MarketScreenError(f"invalid saved #51 distribution for {key}")
                output[key] = numeric
    if len(output) != int(expected_rows):
        raise MarketScreenError("#51 prediction row count mismatch")
    return output


def read_b_rows(blob: bytes, expected_rows: int) -> dict[tuple[str, str, str], dict[str, float]]:
    output = {}
    with gzip.GzipFile(fileobj=io.BytesIO(blob), mode="rb") as zipped:
        with io.TextIOWrapper(zipped, encoding="utf-8", newline="") as stream:
            reader = csv.DictReader(stream)
            if not set(B_FIELDS).issubset(reader.fieldnames or []):
                raise MarketScreenError("frozen family-B prediction schema mismatch")
            for row in reader:
                key = canonical_key(row)
                if key in output:
                    raise MarketScreenError(f"duplicate family-B prediction key: {key}")
                try:
                    location = float(row["candidate_location_f"])
                    scale = float(row["candidate_scale_f"])
                except (TypeError, ValueError) as exc:
                    raise MarketScreenError(f"invalid family-B forecast values for {key}") from exc
                if not math.isfinite(location) or not math.isfinite(scale) or scale <= 0:
                    raise MarketScreenError(f"invalid family-B distribution for {key}")
                output[key] = {"location_f": location, "scale_f": scale}
    if len(output) != int(expected_rows):
        raise MarketScreenError("family-B prediction row count mismatch")
    return output


def read_market_keys(blob: bytes, expected_rows: int) -> list[tuple[str, str, str]]:
    keys = []
    seen = set()
    with gzip.GzipFile(fileobj=io.BytesIO(blob), mode="rb") as zipped:
        with io.TextIOWrapper(zipped, encoding="utf-8", newline="") as stream:
            reader = csv.DictReader(stream)
            if not set(KEY_FIELDS).issubset(reader.fieldnames or []):
                raise MarketScreenError("benchmark key schema mismatch")
            for row in reader:
                key = canonical_key(row)
                if key in seen:
                    raise MarketScreenError(f"duplicate benchmark key: {key}")
                seen.add(key)
                keys.append(key)
    if len(keys) != int(expected_rows):
        raise MarketScreenError("benchmark key row count mismatch")
    return keys


def load_v5(protocol: dict):
    evaluator_spec = protocol["local_sources"]["baseline_evaluator"]
    evaluator = load_module(ROOT / evaluator_spec["path"], "r1_r5_market_v5_evaluator")
    return evaluator.V5


def preflight_result() -> dict:
    protocol, _, _, _, _, candidate_blob, b_blob, market_blob = frozen_inputs()
    population = protocol["market_population"]
    candidate = read_candidate_rows(candidate_blob, population["candidate_rows"])
    b_rows = read_b_rows(b_blob, population["family_b_rows"])
    market_keys = read_market_keys(market_blob, population["decisions"])
    candidate_keys = set(candidate)
    b_keys = set(b_rows)
    market_key_set = set(market_keys)
    if candidate_keys != b_keys:
        raise MarketScreenError("#51 candidate and frozen B keys differ")

    max_b_location_diff = 0.0
    max_b_scale_diff = 0.0
    for key, row in candidate.items():
        base = b_rows[key]
        max_b_location_diff = max(max_b_location_diff, abs(row["b_location_f"] - base["location_f"]))
        max_b_scale_diff = max(max_b_scale_diff, abs(row["b_scale_f"] - base["scale_f"]))
    if max_b_location_diff > 1e-8 or max_b_scale_diff > 1e-10:
        raise MarketScreenError("#51 saved B columns do not match the frozen family-B artifact")

    v5 = load_v5(protocol)
    grid = np.arange(40.0, 111.0, 1.0)
    max_survival_diff = 0.0
    scale_groups: dict[float, list[tuple[tuple[str, str, str], dict[str, Any]]]] = defaultdict(list)
    for item in candidate.items():
        scale_groups[item[1]["candidate_scale_f"]].append(item)
    for scale, items in scale_groups.items():
        locations = np.asarray([item[1]["candidate_location_f"] for item in items], dtype=float)
        saved = np.asarray([item[1]["survival"] for item in items], dtype=float)
        reconstructed = v5.logistic(locations, grid, float(scale))
        max_survival_diff = max(max_survival_diff, float(np.max(np.abs(reconstructed - saved))))
    if max_survival_diff > 1e-9:
        raise MarketScreenError("saved #51 probability vectors do not reconstruct from its frozen center and scale")

    fallback = market_key_set - candidate_keys
    counts = dict(sorted(Counter(key[0] for key in fallback).items()))
    matched = market_key_set & candidate_keys
    station_dates = len({(key[0], key[1]) for key in market_key_set})
    result = {
        "status": "PREFLIGHT_PASS_NO_MARKET_OUTCOME_SCORING",
        "experiment_id": EXP,
        "scoring_performed": False,
        "market_prices_or_outcomes_used": False,
        "candidate_rows": len(candidate_keys),
        "candidate_key_set_sha256": key_set_sha(candidate_keys),
        "family_b_rows": len(b_keys),
        "family_b_key_set_sha256": key_set_sha(b_keys),
        "market_rows": len(market_keys),
        "market_key_set_sha256": key_set_sha(market_key_set),
        "candidate_market_matched_rows": len(matched),
        "candidate_c1_fallback_rows": len(fallback),
        "candidate_c1_fallback_station_counts": counts,
        "candidate_c1_fallback_station_dates": len({(key[0], key[1]) for key in fallback}),
        "candidate_c1_fallback_keys_sha256": key_set_sha(fallback),
        "station_count": len({key[0] for key in market_key_set}),
        "station_date_count": station_dates,
        "max_abs_family_b_location_difference_f": max_b_location_diff,
        "max_abs_family_b_scale_difference_f": max_b_scale_diff,
        "max_abs_saved_candidate_survival_reconstruction_difference": max_survival_diff,
        "fallback_policy": "stored corrected C1 probability vector on the exact frozen 1,433-key miss set, identically for candidate and family B",
        "candidate_predictions_sha256": protocol["candidate"]["predictions"]["sha256"],
        "family_b_predictions_sha256": protocol["family_b_predictions"]["sha256"],
        "market_rows_sha256": protocol["market_rows"]["sha256"],
    }
    expected = protocol["market_population"]
    exact = (
        result["candidate_rows"] == int(expected["candidate_rows"])
        and result["family_b_rows"] == int(expected["family_b_rows"])
        and result["market_rows"] == int(expected["decisions"])
        and result["candidate_market_matched_rows"] == int(expected["candidate_market_matched_rows"])
        and result["candidate_c1_fallback_rows"] == int(expected["c1_fallback"]["rows"])
        and counts == expected["c1_fallback"]["station_counts"]
        and result["candidate_c1_fallback_station_dates"] == int(expected["c1_fallback"]["station_dates"])
        and result["candidate_c1_fallback_keys_sha256"] == expected["c1_fallback"]["keys_sha256"]
        and result["market_key_set_sha256"] == expected["market_key_set_sha256"]
        and result["candidate_key_set_sha256"] == expected["candidate_key_set_sha256"]
        and result["station_count"] == 8
        and result["station_date_count"] == int(expected["station_dates"])
    )
    if not exact or matched | fallback != market_key_set or matched & fallback:
        raise MarketScreenError("key-only preflight differs from the frozen full-panel population")
    return result


def save_or_check_preflight(result: dict, protocol: dict) -> None:
    rendered = (json.dumps(result, indent=2, sort_keys=True) + "\n").encode("utf-8")
    frozen = protocol.get("preflight")
    if frozen:
        verify_local(PREFLIGHT, frozen)
        if PREFLIGHT.read_bytes() != rendered:
            raise MarketScreenError("key-only preflight changed after it was frozen")
        return
    if PREFLIGHT.exists() and PREFLIGHT.read_bytes() != rendered:
        raise MarketScreenError("existing key-only preflight differs; refusing overwrite")
    PREFLIGHT.write_bytes(rendered)


def verify_committed_and_pushed(protocol: dict) -> str:
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, check=True,
                          capture_output=True, text=True).stdout.strip()
    for path in (PREDECL, SCRIPT, PREFLIGHT):
        relative = path.relative_to(ROOT).as_posix()
        committed = subprocess.run(["git", "show", f"{head}:{relative}"], cwd=ROOT,
                                   check=True, capture_output=True).stdout
        if committed != path.read_bytes():
            raise MarketScreenError("protocol, scorer, and preflight must be committed before scoring")
    dirty = subprocess.run(["git", "status", "--porcelain"], cwd=ROOT, check=True,
                           capture_output=True, text=True).stdout
    if dirty.strip():
        raise MarketScreenError("scoring requires a clean committed worktree")
    upstream = subprocess.run(["git", "rev-parse", "@{u}"], cwd=ROOT, check=True,
                              capture_output=True, text=True).stdout.strip()
    if upstream != head:
        raise MarketScreenError("the frozen protocol and scorer must be pushed before scoring")
    return head


def score() -> dict:
    if OUTPUT.exists():
        raise MarketScreenError("one-score budget already used; refusing overwrite")
    protocol, _, _, _, _, candidate_blob, b_blob, market_blob = frozen_inputs()
    pfe = preflight_result()
    verify_local(PREFLIGHT, protocol["preflight"])
    if pfe != json.loads(PREFLIGHT.read_text(encoding="utf-8")):
        raise MarketScreenError("current key-only preflight differs from the frozen artifact")
    head = verify_committed_and_pushed(protocol)

    helpers = load_module(ROOT / protocol["local_sources"]["market_rps_helpers"]["path"],
                          "r1_existing_market_rps_helpers")
    baseline = load_module(ROOT / protocol["local_sources"]["baseline_evaluator"]["path"],
                           "r1_r5_market_v5_evaluator")
    v5 = baseline.V5
    candidate = read_candidate_rows(candidate_blob, protocol["market_population"]["candidate_rows"])
    b_rows = read_b_rows(b_blob, protocol["market_population"]["family_b_rows"])
    grid = np.arange(40.0, 111.0, 1.0)
    fields = ("candidate_rps", "family_b_rps", "c1_rps", "market_rps",
              "candidate_minus_market_rps", "family_b_minus_market_rps", "candidate_minus_b_rps")
    joined = []
    seen = set()
    fallback_count = 0
    fallback_station_counts: dict[str, int] = defaultdict(int)
    with gzip.GzipFile(fileobj=io.BytesIO(market_blob), mode="rb") as zipped:
        with io.TextIOWrapper(zipped, encoding="utf-8", newline="") as stream:
            reader = csv.DictReader(stream)
            if not set(MARKET_FIELDS).issubset(reader.fieldnames or []):
                raise MarketScreenError("frozen benchmark scoring schema mismatch")
            for market in reader:
                key = canonical_key(market)
                if key in seen:
                    raise MarketScreenError(f"duplicate market score key: {key}")
                seen.add(key)
                c1_probs = helpers.parse_vector(market["c1_fixed_probabilities"], "C1 probabilities")
                midpoint_probs = helpers.parse_vector(market["market_probabilities"], "normalized midpoint probabilities")
                forecast = candidate.get(key)
                if forecast is None:
                    fallback_count += 1
                    fallback_station_counts[key[0]] += 1
                    candidate_probs = c1_probs
                    b_probs = c1_probs
                else:
                    b = b_rows[key]
                    b_survival = v5.logistic(np.asarray([b["location_f"]]), grid, b["scale_f"])[0]
                    candidate_survival = forecast["survival"]
                    candidate_probs = helpers.bracket_probabilities(candidate_survival, market)
                    b_probs = helpers.bracket_probabilities(b_survival, market)
                winner = int(market["winner_index"])
                c1_score = helpers.rps(c1_probs, winner)
                midpoint_score = helpers.rps(midpoint_probs, winner)
                if not math.isclose(c1_score, float(market["c1_fixed_rps"]), rel_tol=0.0, abs_tol=2e-12):
                    raise MarketScreenError("stored corrected C1 RPS did not reconstruct")
                if not math.isclose(midpoint_score, float(market["market_rps"]), rel_tol=0.0, abs_tol=2e-12):
                    raise MarketScreenError("stored normalized-midpoint RPS did not reconstruct")
                candidate_score = helpers.rps(candidate_probs, winner)
                b_score = helpers.rps(b_probs, winner)
                joined.append({
                    "station": key[0],
                    "event_local_date": key[1],
                    "decision_time_utc": key[2],
                    "local_time_band": market["local_time_band"],
                    "tail_class": "open_tail" if winner in (0, 5) else "interior",
                    "candidate_c1_fallback": forecast is None,
                    "candidate_rps": candidate_score,
                    "family_b_rps": b_score,
                    "c1_rps": c1_score,
                    "market_rps": midpoint_score,
                    "candidate_minus_market_rps": candidate_score - midpoint_score,
                    "family_b_minus_market_rps": b_score - midpoint_score,
                    "candidate_minus_b_rps": candidate_score - b_score,
                })

    population = protocol["market_population"]
    fallback = population["c1_fallback"]
    if (len(joined) != int(population["decisions"])
            or len(seen) != int(population["decisions"])
            or fallback_count != int(fallback["rows"])
            or dict(sorted(fallback_station_counts.items())) != fallback["station_counts"]):
        raise MarketScreenError("scored market rows or C1 fallback population differs from the frozen protocol")
    if key_set_sha(seen) != population["market_key_set_sha256"]:
        raise MarketScreenError("scored market key population differs from the frozen protocol")

    means = {field: helpers.equal_station_date(joined, field) for field in fields}
    delta_fields = ("candidate_minus_market_rps", "candidate_minus_b_rps", "family_b_minus_market_rps")
    pooled_ci, station_ci = helpers.bootstrap(
        joined, delta_fields, int(protocol["evaluation"]["bootstrap_seed"]),
        int(protocol["evaluation"]["bootstrap_resamples"]),
    )
    station_means = {}
    for station in STATIONS:
        rows = [row for row in joined if row["station"] == station]
        station_means[station] = {field: helpers.equal_station_date(rows, field) for field in fields}
    tail_rows = [row for row in joined if row["tail_class"] == "open_tail"]
    tail_means = {field: helpers.equal_station_date(tail_rows, field) for field in fields}
    time_means = helpers.grouped_means(joined, "local_time_band", fields)
    gates = protocol["evaluation"]["advance_gate"]
    wins_market = sum(station_means[s]["candidate_minus_market_rps"] < 0 for s in STATIONS)
    wins_b = sum(station_means[s]["candidate_minus_b_rps"] < 0 for s in STATIONS)
    no_adverse_market_station = all(station_ci[s]["candidate_minus_market_rps"][0] <= 0 for s in STATIONS)
    no_adverse_b_station = all(station_ci[s]["candidate_minus_b_rps"][0] <= 0 for s in STATIONS)
    gate_results = {
        "all_31412_keys_required": len(joined) == int(population["decisions"]),
        "exact_fallback_key_identity_required": key_set_sha(set(seen) - set(candidate)) == fallback["keys_sha256"],
        "candidate_market_rps_practical_difference_pass": means["candidate_minus_market_rps"] <= float(gates["candidate_minus_market_rps_at_or_below"]),
        "candidate_market_rps_ci_pass": pooled_ci["candidate_minus_market_rps"][1] < 0,
        "candidate_family_b_rps_practical_difference_pass": means["candidate_minus_b_rps"] <= float(gates["candidate_minus_b_rps_at_or_below"]),
        "candidate_family_b_rps_ci_pass": pooled_ci["candidate_minus_b_rps"][1] < 0,
        "minimum_station_gains_pass": wins_market >= int(gates["minimum_station_point_improvements"]) and wins_b >= int(gates["minimum_station_point_improvements"]),
        "station_safeguards_pass": no_adverse_market_station and no_adverse_b_station,
        "open_tail_safeguard_pass": tail_means["candidate_minus_market_rps"] <= float(gates["open_tail_max_regression_vs_market"]) and tail_means["candidate_minus_b_rps"] <= float(gates["open_tail_max_regression_vs_b"]),
    }
    gate_results["all_pass"] = all(gate_results.values())
    ref = protocol["benchmark_reference"]
    if (not math.isclose(means["c1_rps"], float(ref["c1_rps"]), rel_tol=0.0, abs_tol=2e-12)
            or not math.isclose(means["market_rps"], float(ref["normalized_midpoint_rps"]), rel_tol=0.0, abs_tol=2e-12)):
        raise MarketScreenError("benchmark-level corrected C1 or normalized midpoint RPS changed")

    metrics = {
        "schema_version": 1,
        "experiment_id": EXP,
        "task": 79,
        "status": "ADVANCE_FRESH_CONFIRMATION_ONLY" if gate_results["all_pass"] else "NO_ADVANCE",
        "verdict": "INFORMATIONAL_EXPOSED_RETROSPECTIVE_SCREEN",
        "decisions": len(joined),
        "station_dates": len({(row["station"], row["event_local_date"]) for row in joined}),
        "station_count": len({row["station"] for row in joined}),
        "candidate_market_matched_rows": len(joined) - fallback_count,
        "candidate_c1_fallback_rows": fallback_count,
        "candidate_c1_fallback_station_counts": dict(sorted(fallback_station_counts.items())),
        "candidate_c1_fallback_station_dates": fallback["station_dates"],
        "candidate_c1_fallback_keys_sha256": fallback["keys_sha256"],
        "equal_station_date_means": means,
        "paired_station_stratified_date_bootstrap_95pct_ci": pooled_ci,
        "station_bootstrap_95pct_ci": station_ci,
        "station_equal_date_means": station_means,
        "station_point_improvement_count_vs_midpoint": wins_market,
        "station_point_improvement_count_vs_family_b_policy": wins_b,
        "no_station_ci_entirely_adverse_vs_midpoint": no_adverse_market_station,
        "no_station_ci_entirely_adverse_vs_family_b_policy": no_adverse_b_station,
        "open_tail_diagnostics": {"decisions": len(tail_rows), "equal_station_date_means": tail_means},
        "by_local_time_band": time_means,
        "advance_gate": gate_results,
        "protocol_sha256": file_sha(PREDECL),
        "preflight_sha256": file_sha(PREFLIGHT),
        "scorer_sha256": file_sha(SCRIPT),
        "scoring_commit": head,
        "market_prices_used_for_model_fit": False,
        "model_fit_or_tuning_performed": False,
        "new_data_collected": False,
        "fresh_independent_dates": 0,
        "authoritative_settlement_labels": False,
        "execution_edge_established": False,
        "limitations": protocol["limits"],
    }

    OUTPUT.mkdir(parents=True, exist_ok=False)
    scored_path = OUTPUT / "scored_rows.csv.gz"
    columns = (
        "station", "event_local_date", "decision_time_utc", "local_time_band", "tail_class",
        "candidate_c1_fallback", *fields,
    )
    with gzip.open(scored_path, "wt", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(joined)
    metrics_path = OUTPUT / "metrics.json"
    metrics_bytes = (json.dumps(metrics, indent=2, sort_keys=True) + "\n").encode("utf-8")
    metrics_path.write_bytes(metrics_bytes)
    manifest = {
        "schema_version": 1,
        "experiment_id": EXP,
        "status": metrics["status"],
        "verdict": metrics["verdict"],
        "protocol_sha256": metrics["protocol_sha256"],
        "preflight_sha256": metrics["preflight_sha256"],
        "scorer_sha256": metrics["scorer_sha256"],
        "scoring_commit": head,
        "candidate_commit": protocol["candidate"]["commit"],
        "candidate_predictions_sha256": protocol["candidate"]["predictions"]["sha256"],
        "family_b_predictions_sha256": protocol["family_b_predictions"]["sha256"],
        "market_rows_commit": protocol["market_rows"]["commit"],
        "market_rows_sha256": protocol["market_rows"]["sha256"],
        "prediction_rows": len(joined),
        "candidate_c1_fallback_keys_sha256": fallback["keys_sha256"],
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
            protocol, *_ = frozen_inputs()
            result = preflight_result()
            save_or_check_preflight(result, protocol)
            print(json.dumps(result, indent=2, sort_keys=True))
        else:
            print(json.dumps(score(), indent=2, sort_keys=True))
    except (MarketScreenError, subprocess.CalledProcessError, OSError, ValueError) as exc:
        raise SystemExit(f"NO_SCORE: {exc}") from exc


if __name__ == "__main__":
    main()
