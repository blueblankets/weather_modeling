"""Independent reconstruction audit for the weather-versus-Kalshi decomposition."""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
import json
import math
from collections import defaultdict
from pathlib import Path
from statistics import mean
from typing import Any, Callable

import numpy as np


REPORT = Path("reports/research/weather_vs_kalshi_root_cause_audit_v1")
V2_ROWS = Path("reports/research/lav_vs_kalshi_benchmark_v2/paired_scores_v2.csv.gz")
EXPECTED_V2_SHA = "5577a4760ce455f42a2bcd4344449febbe46e53b0465ce910e707b59885c9b88"
SEED = 20260911
REPLICATES = 20_000
ARMS = (
    "legacy_v2_c1", "c0_fixed", "c1_fixed", "oracle_center_fixed_scale",
    "fixed_center_oracle_scale", "oracle_center_oracle_scale",
    "point_mass_nearest_integer", "oof_empirical_residual",
    "oof_conditional_scale", "market",
)


class IndependentAuditError(RuntimeError):
    pass


def digest(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            value.update(block)
    return value.hexdigest()


def close(left: float, right: float, tolerance: float = 2e-11) -> None:
    if not math.isclose(float(left), float(right), rel_tol=tolerance, abs_tol=tolerance):
        raise IndependentAuditError(f"numeric mismatch: {left} != {right}")


def decode(text: str) -> list[float]:
    return [float(value) for value in text.split("|")]


def parse_contracts(row: dict[str, str]) -> list[dict[str, Any]]:
    kinds = row["contract_strike_types"].split("|")
    floors = row["contract_floor_strikes"].split("|")
    caps = row["contract_cap_strikes"].split("|")
    if len(kinds) != 6 or len(floors) != 6 or len(caps) != 6:
        raise IndependentAuditError("invalid saved contract definition")
    return [
        {
            "kind": kind,
            "floor": None if floor == "" else int(floor),
            "cap": None if cap == "" else int(cap),
        }
        for kind, floor, cap in zip(kinds, floors, caps, strict=True)
    ]


def winner(value: float, contracts: list[dict[str, Any]]) -> int:
    found = []
    for index, contract in enumerate(contracts):
        if contract["kind"] == "less":
            contains = value < contract["cap"]
        elif contract["kind"] == "between":
            contains = contract["floor"] <= value <= contract["cap"]
        else:
            contains = value > contract["floor"]
        if contains:
            found.append(index)
    if len(found) != 1:
        raise IndependentAuditError("settlement does not map to exactly one contract")
    return found[0]


def logistic_survival(location: float, scale: float, threshold: int) -> float:
    argument = max(-40.0, min(40.0, (location - threshold) / scale))
    return 1.0 / (1.0 + math.exp(-argument))


def partition(location: float, scale: float, contracts: list[dict[str, Any]], legacy: bool) -> list[float]:
    values = []
    for contract in contracts:
        if legacy:
            if contract["kind"] == "less":
                values.append(1.0 - logistic_survival(location, scale, contract["cap"] - 1))
            elif contract["kind"] == "between":
                values.append(
                    logistic_survival(location, scale, contract["floor"] - 1)
                    - logistic_survival(location, scale, contract["cap"])
                )
            else:
                values.append(logistic_survival(location, scale, contract["floor"]))
        elif contract["kind"] == "less":
            values.append(1.0 - logistic_survival(location, scale, contract["cap"]))
        elif contract["kind"] == "between":
            values.append(
                logistic_survival(location, scale, contract["floor"])
                - logistic_survival(location, scale, contract["cap"] + 1)
            )
        else:
            values.append(logistic_survival(location, scale, contract["floor"] + 1))
    return values


def score(probability: list[float], outcome: int) -> float:
    cumulative = 0.0
    total = 0.0
    for index in range(5):
        cumulative += probability[index]
        total += (cumulative - float(outcome <= index)) ** 2
    return total / 5.0


def entropy(probability: list[float]) -> float:
    return -sum(value * math.log(value) for value in probability if value > 0)


def station_date_estimate(rows: list[dict[str, str]], value: Callable[[dict[str, str]], float]) -> float:
    events: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    for row in rows:
        events[row["station"]][row["event_local_date"]].append(value(row))
    return mean(mean(mean(day) for day in dates.values()) for dates in events.values())


def verify_group(rows: list[dict[str, str]], published: dict[str, Any]) -> None:
    station_dates = {(row["station"], row["event_local_date"]) for row in rows}
    if published["rows"] != len(rows) or published["station_dates"] != len(station_dates):
        raise IndependentAuditError("group population mismatch")
    if published["stations"] != len({row["station"] for row in rows}):
        raise IndependentAuditError("group station count mismatch")
    estimates = {
        arm: station_date_estimate(rows, lambda row, name=arm: float(row[f"{name}_rps"]))
        for arm in ARMS
    }
    gap = estimates["c1_fixed"] - estimates["market"]
    close(gap, published["corrected_c1_minus_market_gap"])
    for arm in ARMS:
        arm_published = published["arms"][arm]
        close(estimates[arm], arm_published["rps"])
        close(estimates[arm] - estimates["c1_fixed"], arm_published["minus_c1"])
        close((estimates["c1_fixed"] - estimates[arm]) / gap, arm_published["corrected_gap_recovery_fraction"])
        diagnostics = published["arm_diagnostics"][arm]
        close(
            station_date_estimate(rows, lambda row, name=arm: float(row[f"{name}_winning_probability"])),
            diagnostics["winning_probability"],
        )
        close(
            station_date_estimate(rows, lambda row, name=arm: float(row[f"{name}_entropy"])),
            diagnostics["entropy"],
        )
        close(
            station_date_estimate(
                rows,
                lambda row, name=arm: float(
                    int(np.argmax(decode(row[f"{name}_probabilities"]))) == int(row["winner_index"])
                ),
            ),
            diagnostics["top_bracket_correct"],
        )


def verify_overall_bootstrap(rows: list[dict[str, str]], published: dict[str, Any]) -> None:
    events: dict[str, dict[str, dict[str, list[float]]]] = defaultdict(
        lambda: defaultdict(lambda: defaultdict(list))
    )
    for row in rows:
        for arm in ARMS:
            events[row["station"]][row["event_local_date"]][arm].append(float(row[f"{arm}_rps"]))
    rng = np.random.default_rng(SEED)
    draws = np.zeros((REPLICATES, len(ARMS)))
    for dates in events.values():
        matrix = np.asarray(
            [[mean(values[arm]) for arm in ARMS] for values in dates.values()], dtype=float
        )
        sampled = rng.integers(0, len(matrix), size=(REPLICATES, len(matrix)))
        draws += matrix[sampled].mean(axis=1)
    draws /= len(events)
    c1, market = ARMS.index("c1_fixed"), ARMS.index("market")
    gap_draws = draws[:, c1] - draws[:, market]
    expected_gap = [float(np.quantile(gap_draws, q)) for q in (0.025, 0.975)]
    for actual, expected in zip(published["corrected_c1_minus_market_gap_ci95"], expected_gap, strict=True):
        close(actual, expected)
    for index, arm in enumerate(ARMS):
        difference = draws[:, index] - draws[:, c1]
        recovery = (draws[:, c1] - draws[:, index]) / gap_draws
        expected_difference = [float(np.quantile(difference, q)) for q in (0.025, 0.975)]
        expected_recovery = [float(np.quantile(recovery, q)) for q in (0.025, 0.975)]
        for actual, expected in zip(published["arms"][arm]["minus_c1_ci95"], expected_difference, strict=True):
            close(actual, expected)
        for actual, expected in zip(
            published["arms"][arm]["corrected_gap_recovery_fraction_ci95"], expected_recovery, strict=True
        ):
            close(actual, expected)


def verify_scale(rows: list[dict[str, str]], scale: dict[str, Any]) -> None:
    grouped: dict[str, set[float]] = defaultdict(set)
    for row in rows:
        grouped[f"{row['station']}/fold_{row['fold_id']}"].add(float(row["c1_scale_f"]))
    if any(len(values) != 1 for values in grouped.values()):
        raise IndependentAuditError("fixed C1 scale varies within station/fold")
    expected = {key: sorted(values) for key, values in sorted(grouped.items())}
    if expected != scale["by_station_fold_distinct_values"]:
        raise IndependentAuditError("published station/fold scale values differ")
    ceiling = []
    exceeds = 0
    for row in rows:
        if row["winner_type"] == "tail":
            cap = 1.0
        else:
            fixed = float(row["c1_scale_f"])
            cap = 1.0 / (1.0 + math.exp(-1.0 / fixed)) - 1.0 / (1.0 + math.exp(1.0 / fixed))
        ceiling.append(cap)
        exceeds += int(float(row["market_winning_probability"]) > cap)
    close(mean(ceiling), scale["winning_probability_ceiling"]["mean_all_rows_including_unit_tail_ceiling"])
    if exceeds != scale["winning_probability_ceiling"]["market_exceeds_ceiling_rows"]:
        raise IndependentAuditError("winning-probability ceiling exceedance mismatch")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    args = parser.parse_args()
    repo = args.repo.resolve()
    if digest(repo / V2_ROWS) != EXPECTED_V2_SHA:
        raise IndependentAuditError("frozen V2 row artifact hash mismatch")
    benchmark = json.loads((repo / REPORT / "BENCHMARK_AUDIT.json").read_text(encoding="utf-8"))
    decomposition = json.loads((repo / REPORT / "DECOMPOSITION.json").read_text(encoding="utf-8"))
    scale = json.loads((repo / REPORT / "SCALE_AUDIT.json").read_text(encoding="utf-8"))
    row_path = repo / REPORT / "decomposition_rows.csv.gz"
    if digest(row_path) != benchmark["decomposition_rows"]["sha256"]:
        raise IndependentAuditError("decomposition row artifact hash mismatch")
    with gzip.open(row_path, "rt", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    with gzip.open(repo / V2_ROWS, "rt", encoding="utf-8", newline="") as handle:
        source = {
            (row["station"], row["event_local_date"], row["decision_time_utc"]): row
            for row in csv.DictReader(handle)
            if row["availability_lag_minutes"] == "30" and row["primary_15m_eligible"] == "1"
        }
    if len(rows) != 31_412 or len(source) != len(rows):
        raise IndependentAuditError("unexpected independent population size")
    seen = set()
    mapping_changed = 0
    final_cases = {
        (item["station"], item["event_local_date"], item["ticker"], int(item["selected_epoch"]))
        for item in benchmark["final_raw_candle_selections"]
    }
    final_candle_rows = set()
    for row in rows:
        key = (row["station"], row["event_local_date"], row["decision_time_utc"])
        if key not in source or key in seen:
            raise IndependentAuditError("row key mismatch or duplicate")
        seen.add(key)
        original = source[key]
        contracts = parse_contracts(row)
        outcome = winner(float(row["settlement_temperature_f"]), contracts)
        if outcome != int(row["winner_index"]):
            raise IndependentAuditError("saved winner conflicts with saved contracts")
        epochs = [int(value) for value in row["selected_quote_epochs"].split("|")]
        decision, completion = int(row["decision_epoch"]), int(row["market_completion_epoch"])
        if len(epochs) != 6 or min(epochs) < decision or max(epochs) != completion or completion - decision > 900:
            raise IndependentAuditError("independent forward timestamp failure")
        if (row["match_type"] == "exact_minute") != (completion == decision):
            raise IndependentAuditError("independent match-type failure")
        if row["selected_quote_epochs"] != original["selected_quote_epochs"]:
            raise IndependentAuditError("selected quote lineage mismatch")
        for ticker, epoch in zip(row["contract_tickers"].split("|"), epochs, strict=True):
            if (row["station"], row["event_local_date"], ticker, epoch) in final_cases:
                final_candle_rows.add(key)
        reconstructed = {
            "legacy_v2_c1": partition(float(row["c1_location_f"]), float(row["c1_scale_f"]), contracts, True),
            "c0_fixed": partition(float(row["c0_location_f"]), float(original["c0_scale_f"]), contracts, False),
            "c1_fixed": partition(float(row["c1_location_f"]), float(row["c1_scale_f"]), contracts, False),
            "oracle_center_fixed_scale": partition(
                float(row["settlement_temperature_f"]), float(row["c1_scale_f"]), contracts, False
            ),
        }
        point_winner = winner(float(math.floor(float(row["c1_location_f"]) + 0.5)), contracts)
        reconstructed["point_mass_nearest_integer"] = [float(index == point_winner) for index in range(6)]
        for arm, expected in reconstructed.items():
            actual = decode(row[f"{arm}_probabilities"])
            if not np.allclose(actual, expected, rtol=2e-12, atol=2e-12):
                raise IndependentAuditError(f"probability reconstruction mismatch: {key}/{arm}")
        if not np.allclose(decode(row["legacy_v2_c1_probabilities"]), decode(original["c1_probabilities"]), atol=2e-12):
            raise IndependentAuditError("legacy V2 vector lineage mismatch")
        if not np.allclose(decode(row["market_probabilities"]), decode(original["market_probabilities"]), atol=2e-12):
            raise IndependentAuditError("market vector lineage mismatch")
        mapping_changed += int(
            not np.allclose(
                decode(row["legacy_v2_c1_probabilities"]), decode(row["c1_fixed_probabilities"]), atol=1e-15
            )
        )
        for arm in ARMS:
            probability = decode(row[f"{arm}_probabilities"])
            if len(probability) != 6 or min(probability) < -1e-12 or not math.isclose(sum(probability), 1.0, abs_tol=2e-11):
                raise IndependentAuditError(f"invalid probability vector: {key}/{arm}")
            close(score(probability, outcome), float(row[f"{arm}_rps"]))
            close(entropy(probability), float(row[f"{arm}_entropy"]))
            close(probability[outcome], float(row[f"{arm}_winning_probability"]))
    if seen != set(source) or mapping_changed != len(rows):
        raise IndependentAuditError("population or repaired mapping coverage mismatch")
    verify_group(rows, decomposition["overall"])
    for field, section in (
        ("local_time_band", "by_local_time"), ("station", "by_station"),
        ("center_error_band", "by_center_error"), ("winner_type", "by_winner_type"),
        ("match_type", "by_match_type"),
    ):
        groups: dict[str, list[dict[str, str]]] = defaultdict(list)
        for row in rows:
            groups[row[field]].append(row)
        if set(groups) != set(decomposition[section]):
            raise IndependentAuditError(f"slice labels differ: {section}")
        for label, group in groups.items():
            verify_group(group, decomposition[section][label])
    verify_overall_bootstrap(rows, decomposition["overall"])
    verify_scale(rows, scale)
    overall = decomposition["overall"]
    without_final = [
        row for row in rows
        if (row["station"], row["event_local_date"], row["decision_time_utc"]) not in final_candle_rows
    ]
    without_final_c1 = station_date_estimate(without_final, lambda row: float(row["c1_fixed_rps"]))
    without_final_market = station_date_estimate(without_final, lambda row: float(row["market_rps"]))
    final = {
        "schema_version": 1,
        "audit_id": "weather_vs_kalshi_root_cause_audit_v1_independent",
        "status": "PASS",
        "verdict": "BENCHMARK_DEFECT_FOUND",
        "checks": {
            "frozen_v2_input_hash": True,
            "exact_primary_population_and_lineage": True,
            "corrected_and_legacy_probability_reconstruction": True,
            "payout_and_contract_semantics": True,
            "probability_normalization_and_rps": True,
            "timestamp_constraints": True,
            "all_saved_slice_point_estimates": True,
            "overall_station_stratified_bootstrap": True,
            "fixed_scale_grouping_and_ceiling": True,
        },
        "population": {"rows": len(rows), "station_dates": 840, "stations": 8},
        "results": {
            "legacy_c1_rps": overall["arms"]["legacy_v2_c1"]["rps"],
            "corrected_c1_rps": overall["arms"]["c1_fixed"]["rps"],
            "market_rps": overall["arms"]["market"]["rps"],
            "corrected_c1_minus_market_gap": overall["corrected_c1_minus_market_gap"],
            "corrected_gap_ci95": overall["corrected_c1_minus_market_gap_ci95"],
            "oracle_center_recovery_fraction": overall["arms"]["oracle_center_fixed_scale"]["corrected_gap_recovery_fraction"],
            "oracle_scale_recovery_fraction": overall["arms"]["fixed_center_oracle_scale"]["corrected_gap_recovery_fraction"],
            "joint_oracle_recovery_fraction": overall["arms"]["oracle_center_oracle_scale"]["corrected_gap_recovery_fraction"],
            "oof_empirical_recovery_fraction": overall["arms"]["oof_empirical_residual"]["corrected_gap_recovery_fraction"],
            "oof_conditional_scale_recovery_fraction": overall["arms"]["oof_conditional_scale"]["corrected_gap_recovery_fraction"],
            "final_raw_candle_sensitivity": {
                "excluded_rows": len(final_candle_rows),
                "corrected_c1_rps": without_final_c1,
                "market_rps": without_final_market,
                "c1_minus_market_gap": without_final_c1 - without_final_market,
            },
        },
        "artifact_hashes": {
            "decomposition_rows.csv.gz": digest(row_path),
            "BENCHMARK_AUDIT.json": digest(repo / REPORT / "BENCHMARK_AUDIT.json"),
            "DECOMPOSITION.json": digest(repo / REPORT / "DECOMPOSITION.json"),
            "SCALE_AUDIT.json": digest(repo / REPORT / "SCALE_AUDIT.json"),
        },
        "limitations": [
            "The independent reconstruction validates saved diagnostic vectors and aggregation; it does not claim oracle arms are causal.",
            "The informational midpoint comparison does not establish executability or profitability.",
        ],
    }
    path = repo / REPORT / "FINAL_AUDIT.json"
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(final, handle, indent=2, sort_keys=True)
        handle.write("\n")
    print(json.dumps({"status": "PASS", "rows": len(rows), "verdict": final["verdict"]}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
