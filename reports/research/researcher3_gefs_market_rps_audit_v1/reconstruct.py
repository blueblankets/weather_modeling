#!/usr/bin/env python3
"""Independent stdlib reconstruction of the frozen GEFS bracket-RPS screen."""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
import json
import math
import subprocess
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

import numpy as np

OWNER_RESULT = "4cc261e"
PRESCORE_FREEZE = "4f1fc08"
CANDIDATE_COMMIT = "74b9ae4a13a85f371dfc1fcd77f7f9ab3971cf79"
CANDIDATE_PATH = "reports/research/gefs_member_shape_timing_v1/scored/predictions.csv.gz"
CANDIDATE_SHA256 = "dde9877d6c32a6df0c5feca6bc31a75b1f91aaf1aff5770b3695f92b2e416ea5"
CANDIDATE_BYTES = 3_090_811
CANDIDATE_ROWS = 42_657
BENCHMARK_COMMIT = "79768185f2a97ed9381e2f9e6b3c033eff791c9a"
BENCHMARK_PATH = "reports/research/weather_vs_kalshi_root_cause_audit_v1/decomposition_rows.csv.gz"
BENCHMARK_SHA256 = "0f6cf97fc4f069cf2d598253f0abe1a6fab0c1ae8e67950d9a828e8de1331f77"
BENCHMARK_BYTES = 16_518_194
BENCHMARK_ROWS = 31_412
STATIONS = ("KATL", "KAUS", "KBOS", "KDEN", "KLAX", "KMSY", "KPHX", "KSEA")
REPLICATES = 20_000
SEED = 20261104
EXPECTED_C1 = 0.08820384644044978
EXPECTED_MIDPOINT = 0.05653957119684724
INPUT_FIELDS = {
    "candidate": ("station", "event_local_date", "decision_time_utc",
                  "candidate_location_f", "candidate_scale_f"),
    "benchmark": ("station", "event_local_date", "decision_time_utc",
                  "contract_strike_types", "contract_floor_strikes",
                  "contract_cap_strikes", "winner_index", "c1_fixed_probabilities",
                  "c1_fixed_rps", "market_probabilities", "market_rps",
                  "local_time_band"),
}
SCORE_COLUMNS = ("policy_rps", "c1_rps", "midpoint_rps", "policy_minus_c1",
                 "policy_minus_midpoint")


def blob(root: Path, revision: str, path: str) -> bytes:
    result = subprocess.run(["git", "show", f"{revision}:{path}"], cwd=root,
                            check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    return result.stdout


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def require_identity(root: Path, revision: str, path: str, nbytes: int, sha: str) -> bytes:
    data = blob(root, revision, path)
    if len(data) != nbytes or digest(data) != sha:
        raise ValueError(f"frozen input identity mismatch: {revision}:{path}")
    return data


def csv_rows(data: bytes, fields: Iterable[str]) -> tuple[list[dict[str, str]], list[str]]:
    with gzip.GzipFile(fileobj=io.BytesIO(data), mode="rb") as stream:
        reader = csv.reader(io.TextIOWrapper(stream, encoding="utf-8", newline=""))
        header = next(reader)
        positions = {name: i for i, name in enumerate(header)}
        wanted = tuple(fields)
        absent = sorted(set(wanted) - set(positions))
        if absent:
            raise ValueError(f"missing input columns: {absent}")
        result = []
        for row in reader:
            if len(row) != len(header):
                raise ValueError("malformed CSV row width")
            result.append({name: row[positions[name]] for name in wanted})
    return result, header


def key_of(row: dict[str, str]) -> tuple[str, str, str]:
    stamp = datetime.fromisoformat(row["decision_time_utc"].replace("Z", "+00:00"))
    if stamp.tzinfo is None:
        raise ValueError("decision timestamp has no timezone")
    canonical = stamp.astimezone(timezone.utc).isoformat()
    return row["station"], row["event_local_date"], canonical


def vector(token: str, name: str) -> list[float]:
    values = [float(value) for value in token.split("|")]
    if len(values) != 6 or any(not math.isfinite(x) for x in values):
        raise ValueError(f"{name} must have six finite values")
    if min(values) < -1e-12 or max(values) > 1.0 + 1e-12:
        raise ValueError(f"{name} is outside [0,1]")
    if not math.isclose(math.fsum(values), 1.0, rel_tol=0.0, abs_tol=2e-9):
        raise ValueError(f"{name} is not normalized")
    return values


def strike(token: str) -> int | None:
    if token.strip().lower() in {"", "none", "nan", "null"}:
        return None
    value = float(token)
    if not value.is_integer():
        raise ValueError(f"noninteger strike: {token}")
    return int(value)


def survival(location: float, scale: float, threshold: int) -> float:
    z = (location - threshold) / scale
    if z >= 0:
        return 1.0 / (1.0 + math.exp(-z))
    ez = math.exp(z)
    return ez / (1.0 + ez)


def mapped_vector(location: float, scale: float, row: dict[str, str]) -> tuple[list[float], bool]:
    if not math.isfinite(location) or not math.isfinite(scale) or scale <= 0:
        raise ValueError("candidate location/scale is invalid")
    kinds = row["contract_strike_types"].lower().split("|")
    floors = [strike(v) for v in row["contract_floor_strikes"].split("|")]
    caps = [strike(v) for v in row["contract_cap_strikes"].split("|")]
    if len(kinds) != 6 or len(floors) != 6 or len(caps) != 6:
        raise ValueError("contract partition does not contain six classes")
    if kinds[0] != "less" or kinds[-1] != "greater" or kinds[1:5] != ["between"] * 4:
        raise ValueError("unexpected six-class contract order")
    if caps[0] is None or floors[1] != caps[0]:
        raise ValueError("lower-tail/interior boundary is not contiguous")
    for i in range(1, 4):
        if floors[i] is None or caps[i] is None or floors[i] > caps[i]:
            raise ValueError("invalid interior strike range")
        if i > 1 and floors[i] != caps[i - 1] + 1:
            raise ValueError("interior strike ranges have a gap or overlap")
    if floors[5] is None or caps[4] is None or floors[5] != caps[4]:
        raise ValueError("upper-tail/interior boundary is not contiguous")
    masses = [1.0 - survival(location, scale, caps[0])]
    for i in range(1, 5):
        if floors[i] is None or caps[i] is None:
            raise ValueError("interior bracket has an open boundary")
        masses.append(survival(location, scale, floors[i]) -
                      survival(location, scale, caps[i] + 1))
    masses.append(survival(location, scale, floors[5] + 1))
    if min(masses) < -1e-12:
        raise ValueError("D011 mapping produced negative probability mass")
    # Monotonicity of S makes each class mass nonnegative; do not renormalize.
    if not math.isclose(math.fsum(masses), 1.0, rel_tol=0.0, abs_tol=2e-9):
        raise ValueError("D011 class probabilities do not sum to one")
    return masses, True


def rps(values: list[float], winner: int) -> float:
    if len(values) != 6 or not 0 <= winner < 6:
        raise ValueError("invalid RPS vector or winner class")
    running = 0.0
    total = 0.0
    for i in range(5):
        running += values[i]
        total += (running - (1.0 if winner <= i else 0.0)) ** 2
    return total / 5.0


def grouped_means(rows: list[dict[str, Any]]) -> dict[str, Any]:
    days: dict[tuple[str, str], list[float]] = {}
    counts: dict[tuple[str, str], int] = defaultdict(int)
    for row in rows:
        k = (row["station"], row["date"])
        if k not in days:
            days[k] = [0.0] * len(SCORE_COLUMNS)
        counts[k] += 1
        for j, column in enumerate(SCORE_COLUMNS):
            days[k][j] += row[column]
    station_day_means: dict[str, list[list[float]]] = {s: [] for s in STATIONS}
    for (station, _date), sums in sorted(days.items()):
        station_day_means.setdefault(station, []).append(
            [value / counts[(station, _date)] for value in sums]
        )
    station_means: dict[str, dict[str, float]] = {}
    for station in STATIONS:
        sample = station_day_means[station]
        if not sample:
            continue
        station_means[station] = {
            column: math.fsum(values[j] for values in sample) / len(sample)
            for j, column in enumerate(SCORE_COLUMNS)
        }
    present = sorted(station_means)
    means = {
        column: math.fsum(station_means[s][column] for s in present) / len(present)
        for column in SCORE_COLUMNS
    }
    return {"decision_rows": len(rows), "station_date_count": len(days),
            "station_count": len(present), "means": means,
            "station_means": station_means,
            "station_day_means": station_day_means}


def paired_bootstrap(grouped: dict[str, Any]) -> dict[str, list[float]]:
    rng = np.random.default_rng(SEED)
    collected: list[np.ndarray] = []
    for station in STATIONS:
        values = np.asarray(grouped["station_day_means"][station], dtype=float)
        if values.size == 0:
            raise ValueError(f"no station-date units for {station}")
        indices = rng.integers(0, len(values), size=(REPLICATES, len(values)))
        collected.append(values[indices].mean(axis=1))
    draws = np.stack(collected, axis=0).mean(axis=0)
    return {
        column: [float(x) for x in np.quantile(draws[:, SCORE_COLUMNS.index(column)], [0.025, 0.975])]
        for column in ("policy_minus_c1", "policy_minus_midpoint")
    }


def station_intervals(grouped: dict[str, Any], column: str) -> dict[str, list[float]]:
    result: dict[str, list[float]] = {}
    j = SCORE_COLUMNS.index(column)
    for station in STATIONS:
        values = np.asarray([x[j] for x in grouped["station_day_means"][station]], dtype=float)
        seed_offset = int(hashlib.sha256(station.encode()).hexdigest()[:8], 16)
        rng = np.random.default_rng(SEED + seed_offset)
        indices = rng.integers(0, len(values), size=(REPLICATES, len(values)))
        draws = values[indices].mean(axis=1)
        result[station] = [float(x) for x in np.quantile(draws, [0.025, 0.975])]
    return result


def summarize(root: Path) -> dict[str, Any]:
    candidate_data = require_identity(root, CANDIDATE_COMMIT, CANDIDATE_PATH,
                                      CANDIDATE_BYTES, CANDIDATE_SHA256)
    benchmark_data = require_identity(root, BENCHMARK_COMMIT, BENCHMARK_PATH,
                                      BENCHMARK_BYTES, BENCHMARK_SHA256)
    candidate_rows, candidate_header = csv_rows(candidate_data, INPUT_FIELDS["candidate"])
    benchmark_rows, _benchmark_header = csv_rows(benchmark_data, INPUT_FIELDS["benchmark"])
    if len(candidate_rows) != CANDIDATE_ROWS or len(benchmark_rows) != BENCHMARK_ROWS:
        raise ValueError("frozen row count mismatch")

    candidates: dict[tuple[str, str, str], tuple[float, float]] = {}
    candidate_stations: set[str] = set()
    for row in candidate_rows:
        key = key_of(row)
        if key in candidates:
            raise ValueError("duplicate candidate key")
        loc, scale = float(row["candidate_location_f"]), float(row["candidate_scale_f"])
        if not math.isfinite(loc) or not math.isfinite(scale) or scale <= 0:
            raise ValueError("invalid frozen candidate parameters")
        candidates[key] = (loc, scale)
        candidate_stations.add(key[0])

    benchmark_keys: set[tuple[str, str, str]] = set()
    benchmark_stations: set[str] = set()
    scored: list[dict[str, Any]] = []
    norm_stats = {"c1_max_abs_sum_error": 0.0, "midpoint_max_abs_sum_error": 0.0,
                  "candidate_max_abs_sum_error": 0.0, "candidate_min_mass": 1.0}
    boundary_valid = 0
    baseline_max_error = {"c1": 0.0, "midpoint": 0.0}
    fallback_station_counts: dict[str, int] = defaultdict(int)
    match_count = 0
    for row in benchmark_rows:
        key = key_of(row)
        if key in benchmark_keys:
            raise ValueError("duplicate benchmark key")
        benchmark_keys.add(key)
        benchmark_stations.add(key[0])
        winner = int(row["winner_index"])
        c1 = vector(row["c1_fixed_probabilities"], "C1")
        midpoint = vector(row["market_probabilities"], "normalized midpoint")
        norm_stats["c1_max_abs_sum_error"] = max(
            norm_stats["c1_max_abs_sum_error"], abs(math.fsum(c1) - 1.0))
        norm_stats["midpoint_max_abs_sum_error"] = max(
            norm_stats["midpoint_max_abs_sum_error"], abs(math.fsum(midpoint) - 1.0))
        c1_score, midpoint_score = rps(c1, winner), rps(midpoint, winner)
        baseline_max_error["c1"] = max(baseline_max_error["c1"],
                                       abs(c1_score - float(row["c1_fixed_rps"])))
        baseline_max_error["midpoint"] = max(baseline_max_error["midpoint"],
                                              abs(midpoint_score - float(row["market_rps"])))
        if baseline_max_error["c1"] > 2e-12 or baseline_max_error["midpoint"] > 2e-12:
            raise ValueError("stored row-level baseline RPS does not reconstruct")
        if key in candidates:
            match_count += 1
            candidate_vector, valid = mapped_vector(*candidates[key], row)
            boundary_valid += int(valid)
            norm_stats["candidate_max_abs_sum_error"] = max(
                norm_stats["candidate_max_abs_sum_error"], abs(math.fsum(candidate_vector) - 1.0))
            norm_stats["candidate_min_mass"] = min(norm_stats["candidate_min_mass"],
                                                   min(candidate_vector))
            policy_score = rps(candidate_vector, winner)
        else:
            fallback_station_counts[key[0]] += 1
            policy_score = c1_score
        tail = "open_tail" if winner in (0, 5) else "interior"
        scored.append({"station": key[0], "date": key[1],
                       "time_band": row["local_time_band"], "winner_class": tail,
                       "exact": key in candidates,
                       "policy_rps": policy_score, "c1_rps": c1_score,
                       "midpoint_rps": midpoint_score,
                       "policy_minus_c1": policy_score - c1_score,
                       "policy_minus_midpoint": policy_score - midpoint_score})

    exact_rows = [row for row in scored if row["exact"]]
    all_summary = grouped_means(scored)
    exact_summary = grouped_means(exact_rows)
    all_ci = paired_bootstrap(all_summary)
    exact_ci = paired_bootstrap(exact_summary)
    station_ci_c1 = station_intervals(all_summary, "policy_minus_c1")
    station_ci_midpoint = station_intervals(all_summary, "policy_minus_midpoint")
    station = {}
    for name in STATIONS:
        means = all_summary["station_means"][name]
        station[name] = {
            "station_dates": len(all_summary["station_day_means"][name]),
            "candidate_minus_c1": means["policy_minus_c1"],
            "candidate_minus_c1_ci95": station_ci_c1[name],
            "candidate_minus_midpoint": means["policy_minus_midpoint"],
            "candidate_minus_midpoint_ci95": station_ci_midpoint[name],
            "c1_fallback_decisions": fallback_station_counts.get(name, 0),
        }

    subgroups = {}
    for field in ("time_band", "winner_class"):
        subgroups[field] = {}
        for group in sorted({row[field] for row in scored}):
            subgroups[field][group] = grouped_means([r for r in scored if r[field] == group])

    outside = len(set(candidates) - benchmark_keys)
    fallback = len(benchmark_keys) - match_count
    if (len(candidates) != 42_657 or len(benchmark_keys) != 31_412 or
            match_count != 29_979 or fallback != 1_433 or outside != 12_678 or
            fallback_station_counts != {"KLAX": 1_433}):
        raise ValueError("frozen key census differs from declaration")
    if benchmark_stations != set(STATIONS) or candidate_stations != set(STATIONS):
        raise ValueError("frozen station set differs from declaration")
    if not math.isclose(all_summary["means"]["c1_rps"], EXPECTED_C1,
                        rel_tol=0.0, abs_tol=2e-12):
        raise ValueError("equal-station/date C1 baseline failed")
    if not math.isclose(all_summary["means"]["midpoint_rps"], EXPECTED_MIDPOINT,
                        rel_tol=0.0, abs_tol=2e-12):
        raise ValueError("equal-station/date midpoint baseline failed")

    owner = json.loads(blob(root, OWNER_RESULT,
                            "reports/research/researcher2_gefs_shape_market_rps_v1/AUDIT.json"))
    owner_scorer = blob(root, OWNER_RESULT,
                        "scripts/research/evaluate_researcher2_gefs_shape_market_rps_v1.py")
    prescore_scorer = blob(root, PRESCORE_FREEZE,
                           "scripts/research/evaluate_researcher2_gefs_shape_market_rps_v1.py")
    registry = json.loads(blob(root, PRESCORE_FREEZE,
                               "experiments/registry/researcher2_gefs_shape_market_rps_v1.json"))
    pre_score = json.loads(blob(root, OWNER_RESULT,
                                "reports/research/researcher2_gefs_shape_market_rps_v1/PRE_SCORE_VALIDATION.json"))
    if digest(owner_scorer) != digest(prescore_scorer):
        raise ValueError("owner scorer changed between freeze and result")
    if digest(owner_scorer) != registry["scorer"]["sha256"]:
        raise ValueError("owner scorer does not match frozen registry digest")
    if pre_score.get("candidate_score_run") is not False:
        raise ValueError("prescore validation unexpectedly records candidate scoring")

    owner_all = owner["all_key_policy"]["equal_station_date_means"]
    owner_exact = owner["exact_match_only"]["equal_station_date_means"]
    independent_means = all_summary["means"]
    compared = {
        "policy_rps": "policy_rps", "c1_rps": "c1_rps_rebuilt",
        "midpoint_rps": "market_rps_rebuilt", "policy_minus_c1": "policy_minus_c1",
        "policy_minus_midpoint": "policy_minus_market",
    }
    owner_differences = {}
    for local, owner_name in compared.items():
        expected = float(owner_all[owner_name])
        actual = independent_means[local]
        owner_differences[local] = {"owner": expected, "independent": actual,
                                    "absolute_difference": abs(expected - actual)}
        if abs(expected - actual) > 2e-12:
            raise ValueError(f"all-key metric differs from owner: {local}")
    exact_differences = {}
    for local, owner_name in compared.items():
        expected = float(owner_exact[owner_name])
        actual = exact_summary["means"][local]
        exact_differences[local] = {"owner": expected, "independent": actual,
                                    "absolute_difference": abs(expected - actual)}
        if abs(expected - actual) > 2e-12:
            raise ValueError(f"exact-key metric differs from owner: {local}")
    owner_exact_ci = owner["exact_match_only"]["paired_station_stratified_nominal_interval95"]
    exact_ci_differences = {}
    for local, owner_name in (("policy_minus_c1", "policy_minus_c1"),
                              ("policy_minus_midpoint", "policy_minus_market")):
        expected = owner_exact_ci[owner_name]
        actual = exact_ci[local]
        exact_ci_differences[local] = [abs(expected[i] - actual[i]) for i in range(2)]
        if max(exact_ci_differences[local]) > 1e-12:
            raise ValueError(f"exact-key date-block interval differs from owner: {local}")
    owner_all_ci = owner["all_key_policy"]["paired_station_stratified_nominal_interval95"]
    ci_differences = {}
    for local, owner_name in (("policy_minus_c1", "policy_minus_c1"),
                              ("policy_minus_midpoint", "policy_minus_market")):
        expected = owner_all_ci[owner_name]
        actual = all_ci[local]
        ci_differences[local] = [abs(expected[i] - actual[i]) for i in range(2)]
        if max(ci_differences[local]) > 1e-12:
            raise ValueError(f"date-block interval differs from owner: {local}")

    station_comparison: dict[str, Any] = {}
    owner_stations = owner["all_key_policy"]["station_effects"]
    for name in STATIONS:
        expected = owner_stations[name]
        actual = station[name]
        fields = (("candidate_minus_c1", "candidate_minus_c1"),
                  ("candidate_minus_midpoint", "candidate_minus_midpoint"))
        diffs = {ours: abs(float(expected[theirs]) - actual[ours])
                 for ours, theirs in fields}
        interval_diffs = {
            "candidate_minus_c1": [
                abs(expected["candidate_minus_c1_nominal_interval95"][i] -
                    actual["candidate_minus_c1_ci95"][i]) for i in range(2)],
            "candidate_minus_midpoint": [
                abs(expected["candidate_minus_midpoint_nominal_interval95"][i] -
                    actual["candidate_minus_midpoint_ci95"][i]) for i in range(2)],
        }
        if (max(diffs.values()) > 2e-12 or
                max(max(v) for v in interval_diffs.values()) > 1e-12 or
                int(expected["station_dates"]) != actual["station_dates"] or
                int(expected["c1_fallback_decisions"]) != actual["c1_fallback_decisions"]):
            raise ValueError(f"station diagnostic differs from owner: {name}")
        station_comparison[name] = {"point_estimate_abs_differences": diffs,
                                    "interval_endpoint_abs_differences": interval_diffs}

    metric_aliases = {"policy_rps": "policy_rps", "c1_rps": "c1_rps_rebuilt",
                      "midpoint_rps": "market_rps_rebuilt",
                      "policy_minus_c1": "policy_minus_c1",
                      "policy_minus_midpoint": "policy_minus_market"}
    owner_fixed = owner["fixed_diagnostics"]
    subgroup_comparison: dict[str, Any] = {"time_band": {}, "winner_class": {}}
    for subgroup_name, our_groups, owner_groups in (
            ("time_band", subgroups["time_band"], owner_fixed["local_time_band"]),
            ("winner_class", subgroups["winner_class"],
             owner_fixed["open_tail_vs_interior_winner"])):
        if set(our_groups) != set(owner_groups):
            raise ValueError(f"diagnostic group set differs from owner: {subgroup_name}")
        for group_name, actual in our_groups.items():
            expected = owner_groups[group_name]
            if int(expected["decision_rows"]) != actual["decision_rows"]:
                raise ValueError(f"diagnostic row count differs: {subgroup_name}/{group_name}")
            diffs = {}
            for local, owner_name in metric_aliases.items():
                diff = abs(float(expected["equal_station_date_means"][owner_name]) -
                           actual["means"][local])
                diffs[local] = diff
                if diff > 2e-12:
                    raise ValueError(f"diagnostic mean differs: {subgroup_name}/{group_name}/{local}")
            subgroup_comparison[subgroup_name][group_name] = {
                "point_estimate_abs_differences": diffs}

    # Resampling inputs stay transient; preserve only aggregate subgroup evidence.
    public_subgroups = {
        family: {
            group_name: {key: value for key, value in summary.items()
                         if key != "station_day_means"}
            for group_name, summary in groups.items()
        }
        for family, groups in subgroups.items()
    }

    return {
        "schema_version": 1,
        "audit_id": "researcher3_gefs_market_rps_audit_v1",
        "status": "INDEPENDENT_RECONSTRUCTION_PASS",
        "scope": "exposed historical ACIS-proxy development panel; no model refit or data collection",
        "source_identities": {
            "owner_result_commit": OWNER_RESULT,
            "prescore_freeze_commit": PRESCORE_FREEZE,
            "owner_scorer_sha256": digest(owner_scorer),
            "prescore_scorer_sha256": digest(prescore_scorer),
            "candidate_commit": CANDIDATE_COMMIT,
            "candidate_path": CANDIDATE_PATH,
            "candidate_bytes": len(candidate_data),
            "candidate_sha256": digest(candidate_data),
            "candidate_rows": len(candidates),
            "benchmark_commit": BENCHMARK_COMMIT,
            "benchmark_path": BENCHMARK_PATH,
            "benchmark_bytes": len(benchmark_data),
            "benchmark_sha256": digest(benchmark_data),
            "benchmark_rows": len(benchmark_keys),
            "auditor_loaded_candidate_fields": list(INPUT_FIELDS["candidate"]),
            "candidate_label_or_saved_score_fields_loaded": False,
        },
        "census": {"candidate_keys": len(candidates), "benchmark_keys": len(benchmark_keys),
                   "exact_matches": match_count, "c1_fallbacks": fallback,
                   "fallback_by_station": dict(fallback_station_counts),
                   "candidate_only_keys_excluded": outside,
                   "station_date_units": all_summary["station_date_count"]},
        "mapping_and_normalization": {
            "D011_mapping_valid_for_exact_rows": boundary_valid == match_count,
            "D011_exact_rows_checked": boundary_valid,
            "equations": ["P(T<cap)=1-S(cap)",
                          "P(floor<=T<=cap)=S(floor)-S(cap+1)",
                          "P(T>floor)=S(floor+1)"],
            "probability_normalization_max_abs_error": norm_stats,
            "minimum_candidate_class_mass": norm_stats["candidate_min_mass"],
            "row_rps_baseline_max_abs_error": baseline_max_error,
        },
        "all_key_policy": {"equal_station_date_means": independent_means,
                            "paired_station_stratified_ci95": all_ci,
                            "owner_metric_comparison": owner_differences,
                            "owner_interval_endpoint_abs_differences": ci_differences},
        "exact_key_policy": {"equal_station_date_means": exact_summary["means"],
                             "station_date_units": exact_summary["station_date_count"],
                             "paired_station_stratified_ci95": exact_ci,
                             "owner_metric_comparison": exact_differences,
                             "owner_interval_endpoint_abs_differences": exact_ci_differences},
        "station_diagnostics": station,
        "owner_station_diagnostic_comparison": station_comparison,
        "subgroups": public_subgroups,
        "owner_subgroup_diagnostic_comparison": subgroup_comparison,
        "bootstrap": {"unit": "station-date, resampled within each station",
                      "replicates": REPLICATES, "seed": SEED,
                      "interpretation": "nominal descriptive intervals only"},
        "conclusion": {
            "all_key_candidate_minus_c1": independent_means["policy_minus_c1"],
            "all_key_candidate_minus_midpoint": independent_means["policy_minus_midpoint"],
            "beats_c1_on_exposed_panel": independent_means["policy_minus_c1"] < 0,
            "beats_midpoint_on_exposed_panel": independent_means["policy_minus_midpoint"] < 0,
            "station_point_regressions_vs_c1": [s for s in STATIONS
                                                if station[s]["candidate_minus_c1"] > 0],
            "all_open_tail_or_interior_metrics_reconstructed": True,
            "market_edge_or_execution_claim_supported": False,
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[3])
    parser.add_argument("--output", type=Path,
                        default=Path(__file__).with_name("INDEPENDENT_AUDIT.json"))
    args = parser.parse_args()
    result = summarize(args.root)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"status": result["status"], "output": str(args.output),
                      "all_key": result["all_key_policy"]["equal_station_date_means"],
                      "ci95": result["all_key_policy"]["paired_station_stratified_ci95"]}, indent=2))


if __name__ == "__main__":
    main()
