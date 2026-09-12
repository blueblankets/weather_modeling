"""Deterministic forensic decomposition of the LAV-versus-Kalshi RPS gap."""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
import json
import math
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from statistics import mean
from typing import Any, Iterable
from zoneinfo import ZoneInfo

import numpy as np


REPORT = Path("reports/research/weather_vs_kalshi_root_cause_audit_v1")
V2 = Path("reports/research/lav_vs_kalshi_benchmark_v2")
LAV = Path("reports/research/lav_native_feature_integration_v1")
PAIRED_SHA = "5577a4760ce455f42a2bcd4344449febbe46e53b0465ce910e707b59885c9b88"
PREDICTION_SHA = "d73e8c7b0b9a6d1706be86ff97e7daf7c6468f2284a807238ea6b50d8acab053"
FEATURE_SHA = "64e516bd3c8b794c063755e60c59f64012e6957397cb92af171fde49d6f4d9ad"
FOLDS_SHA = "481c90fac908dec40313777d9b0b47c207bb1c968b268179637ef9aed9e9ddb3"
BOOTSTRAP_SEED = 20260911
BOOTSTRAP_REPLICATES = 20_000
ORACLE_SCALES = np.arange(0.01, 20.001, 0.01)
ARMS = (
    "legacy_v2_c1", "c0_fixed", "c1_fixed", "oracle_center_fixed_scale",
    "fixed_center_oracle_scale", "oracle_center_oracle_scale",
    "point_mass_nearest_integer", "oof_empirical_residual",
    "oof_conditional_scale", "market",
)
TIMEZONES = {
    "KATL": "America/New_York", "KAUS": "America/Chicago",
    "KBOS": "America/New_York", "KDEN": "America/Denver",
    "KLAX": "America/Los_Angeles", "KMSY": "America/Chicago",
    "KPHX": "America/Phoenix", "KSEA": "America/Los_Angeles",
}
MARKET_HEADER = [
    "city", "nws_station", "series_ticker", "event_date", "event_ticker",
    "bracket_ticker", "strike_type", "floor_strike", "cap_strike",
    "candle_ts_utc", "end_period_ts", "yes_bid_open", "yes_bid_high",
    "yes_bid_low", "yes_bid_close", "yes_ask_open", "yes_ask_high",
    "yes_ask_low", "yes_ask_close", "midpoint", "trade_open", "trade_high",
    "trade_low", "trade_close", "trade_volume", "actual_temp", "result",
]


class AuditError(RuntimeError):
    pass


def digest(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            value.update(block)
    return value.hexdigest()


def require_hash(path: Path, expected: str) -> None:
    actual = digest(path)
    if actual != expected:
        raise AuditError(f"hash mismatch {path}: {actual} != {expected}")


def sigmoid(value: np.ndarray | float) -> np.ndarray | float:
    return 1.0 / (1.0 + np.exp(-np.clip(value, -40.0, 40.0)))


def ordered_contracts(definitions: dict[str, tuple[str, str, str]]) -> list[dict[str, Any]]:
    result = []
    for ticker, (kind, floor_text, cap_text) in definitions.items():
        floor = int(float(floor_text)) if floor_text else None
        cap = int(float(cap_text)) if cap_text else None
        result.append({"ticker": ticker, "kind": kind, "floor": floor, "cap": cap})
    less = [item for item in result if item["kind"] == "less" and item["floor"] is None]
    between = sorted(
        [item for item in result if item["kind"] == "between"],
        key=lambda item: item["floor"],
    )
    greater = [item for item in result if item["kind"] == "greater" and item["cap"] is None]
    if len(less) != 1 or len(between) != 4 or len(greater) != 1:
        raise AuditError("event is not one less/four between/one greater")
    if any(item["cap"] - item["floor"] != 1 for item in between):
        raise AuditError("interior bracket is not two integer degrees")
    if less[0]["cap"] != between[0]["floor"]:
        raise AuditError("lower tail does not meet interior partition")
    if any(left["cap"] + 1 != right["floor"] for left, right in zip(between, between[1:])):
        raise AuditError("interior partition gap/overlap")
    if greater[0]["floor"] != between[-1]["cap"]:
        raise AuditError("upper tail does not meet interior partition")
    return less + between + greater


def contract_winner(value: float, contracts: list[dict[str, Any]]) -> int:
    if value != round(value):
        raise AuditError(f"noninteger settlement value {value}")
    matches = []
    for index, item in enumerate(contracts):
        if item["kind"] == "less":
            match = value < item["cap"]
        elif item["kind"] == "between":
            match = item["floor"] <= value <= item["cap"]
        else:
            match = value > item["floor"]
        if match:
            matches.append(index)
    if len(matches) != 1:
        raise AuditError(f"temperature maps to {len(matches)} brackets")
    return matches[0]


def weather_probabilities(location: float, scale: float, contracts: list[dict[str, Any]]) -> list[float]:
    def survival(threshold: int) -> float:
        return float(sigmoid((location - threshold) / scale))

    values = []
    for item in contracts:
        if item["kind"] == "less":
            values.append(1.0 - survival(item["cap"]))
        elif item["kind"] == "between":
            values.append(survival(item["floor"]) - survival(item["cap"] + 1))
        else:
            values.append(survival(item["floor"] + 1))
    validate_probability(values)
    return values


def legacy_probabilities(location: float, scale: float, contracts: list[dict[str, Any]]) -> list[float]:
    def survival(threshold: int) -> float:
        return float(sigmoid((location - threshold) / scale))

    values = []
    for item in contracts:
        if item["kind"] == "less":
            values.append(1.0 - survival(item["cap"] - 1))
        elif item["kind"] == "between":
            values.append(survival(item["floor"] - 1) - survival(item["cap"]))
        else:
            values.append(survival(item["floor"]))
    validate_probability(values)
    return values


def validate_probability(values: Iterable[float]) -> None:
    vector = list(values)
    if len(vector) != 6 or any(not math.isfinite(value) or value < -1e-12 for value in vector):
        raise AuditError(f"invalid probability vector {vector}")
    if not math.isclose(sum(vector), 1.0, rel_tol=1e-11, abs_tol=1e-11):
        raise AuditError(f"probability vector sums to {sum(vector)}")


def decode(value: str) -> list[float]:
    result = [float(item) for item in value.split("|")]
    validate_probability(result)
    return result


def encode(values: Iterable[float]) -> str:
    return "|".join(format(float(value), ".17g") for value in values)


def rps(values: Iterable[float], winner: int) -> float:
    cumulative = 0.0
    score = 0.0
    vector = list(values)
    for index in range(5):
        cumulative += vector[index]
        score += (cumulative - float(winner <= index)) ** 2
    return score / 5.0


def entropy(values: Iterable[float]) -> float:
    return -sum(value * math.log(value) for value in values if value > 0)


def round_settlement(value: float) -> int:
    return math.floor(value + 0.5)


def point_mass(location: float, contracts: list[dict[str, Any]]) -> list[float]:
    winner = contract_winner(float(round_settlement(location)), contracts)
    return [float(index == winner) for index in range(6)]


def scale_grid_probabilities(location: float, contracts: list[dict[str, Any]]) -> np.ndarray:
    scales = ORACLE_SCALES
    columns = []
    for item in contracts:
        if item["kind"] == "less":
            columns.append(1.0 - sigmoid((location - item["cap"]) / scales))
        elif item["kind"] == "between":
            columns.append(
                sigmoid((location - item["floor"]) / scales)
                - sigmoid((location - (item["cap"] + 1)) / scales)
            )
        else:
            columns.append(sigmoid((location - (item["floor"] + 1)) / scales))
    return np.column_stack(columns)


def oracle_scale(location: float, winner: int, contracts: list[dict[str, Any]]) -> tuple[float, list[float]]:
    probabilities = scale_grid_probabilities(location, contracts)
    cumulative = np.cumsum(probabilities, axis=1)[:, :5]
    outcome = np.asarray([float(winner <= index) for index in range(5)])
    scores = np.mean((cumulative - outcome[None, :]) ** 2, axis=1)
    index = int(np.argmin(scores))
    return float(ORACLE_SCALES[index]), [float(value) for value in probabilities[index]]


def local_band(station: str, timestamp: str) -> str:
    local = datetime.fromisoformat(timestamp.replace("Z", "+00:00")).astimezone(
        ZoneInfo(TIMEZONES[station])
    )
    hour = local.hour + local.minute / 60.0
    if hour < 8:
        return "before_08"
    if hour < 10:
        return "08_to_10"
    if hour < 12:
        return "10_to_12"
    if hour < 14:
        return "12_to_14"
    return "14_or_later"


def error_band(value: float) -> str:
    value = abs(value)
    if value <= 0.5:
        return "abs_le_0.5F"
    if value <= 1.0:
        return "abs_gt_0.5_to_1F"
    if value <= 2.0:
        return "abs_gt_1_to_2F"
    return "abs_gt_2F"


def validate_match_timestamps(source: dict[str, str]) -> tuple[list[int], int, int]:
    epochs = [int(value) for value in source["selected_quote_epochs"].split("|")]
    decision = int(
        datetime.fromisoformat(source["decision_time_utc"].replace("Z", "+00:00")).timestamp()
    )
    completion = int(source["market_completion_epoch"])
    if len(epochs) != 6 or min(epochs) < decision or max(epochs) != completion:
        raise AuditError("forward timestamp constraint failed")
    if completion - decision > 900:
        raise AuditError("forward timestamp constraint failed")
    if int(source["exact_same_minute"]) != int(completion == decision):
        raise AuditError("exact-minute flag mismatch")
    return epochs, decision, completion


def resolve_external(repo: Path, value: str) -> Path:
    candidates = (
        repo / value,
        repo.parent / value,
        repo.parent / ".settlement-window-alignment" / value,
    )
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return candidates[0]


def load_primary_rows(repo: Path) -> list[dict[str, str]]:
    path = repo / V2 / "paired_scores_v2.csv.gz"
    require_hash(path, PAIRED_SHA)
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        rows = [
            row for row in csv.DictReader(handle)
            if row["availability_lag_minutes"] == "30" and row["primary_15m_eligible"] == "1"
        ]
    if len(rows) != 31_412 or len({(r["station"], r["event_local_date"]) for r in rows}) != 840:
        raise AuditError("primary V2 population changed")
    return rows


def audit_prediction_identity(repo: Path, paired: list[dict[str, str]]) -> None:
    path = repo / LAV / "predictions.csv.gz"
    require_hash(path, PREDICTION_SHA)
    expected = {
        (row["station"], row["event_local_date"], row["decision_time_utc"]): row
        for row in paired
    }
    seen = set()
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            if row["availability_lag_minutes"] != "30":
                continue
            key = (row["station"], row["event_local_date"], row["decision_time_utc"])
            if key not in expected:
                continue
            match = expected[key]
            for name in ("label_max_temp_f", "c0_location_f", "c1_location_f", "c0_scale_f", "c1_scale_f"):
                if not math.isclose(float(row[name]), float(match[{"label_max_temp_f":"weather_label_max_temp_f"}.get(name, name)]), abs_tol=1e-9):
                    raise AuditError(f"paired/prediction mismatch {key}/{name}")
            seen.add(key)
    if seen != set(expected):
        raise AuditError("paired rows are not an exact subset of frozen C1 predictions")


def raw_market_audit(repo: Path, paired: list[dict[str, str]]) -> tuple[dict[tuple[str, str], Any], dict[tuple[str, str, str, int], tuple[float, float]], dict[str, Any]]:
    manifest = json.loads((repo / V2 / "INPUT_MANIFEST.json").read_text(encoding="utf-8"))
    needed_dates = {(row["station"], row["event_local_date"]) for row in paired}
    requested: dict[tuple[str, str], set[tuple[str, int]]] = defaultdict(set)
    for row in paired:
        tickers = row["contract_tickers"].split("|")
        epochs = [int(value) for value in row["selected_quote_epochs"].split("|")]
        for ticker, epoch in zip(tickers, epochs, strict=True):
            requested[(row["station"], row["event_local_date"])].add((ticker, epoch))
    events: dict[tuple[str, str], Any] = {}
    selected_quotes: dict[tuple[str, str, str, int], tuple[float, float]] = {}
    files = []
    for spec in manifest["market_files"]:
        station = spec["station"]
        path = resolve_external(repo, f"data/external/legacy_gce_20260703/kalshi_1min/{spec['filename']}")
        require_hash(path, spec["sha256"])
        files.append({"station": station, "path": str(path), "bytes": path.stat().st_size, "sha256": spec["sha256"]})
        current_date = None
        definitions: dict[str, tuple[str, str, str]] = {}
        actuals: set[float] = set()
        results: dict[str, set[str]] = defaultdict(set)
        max_times: dict[str, int] = {}
        duplicate_rows: dict[tuple[str, int], tuple[str, ...]] = {}

        def finish() -> None:
            if current_date is None or (station, current_date) not in needed_dates:
                return
            contracts = ordered_contracts(definitions)
            winners = [i for i, item in enumerate(contracts) if results[item["ticker"]] == {"yes"}]
            if len(actuals) != 1 or len(winners) != 1:
                raise AuditError(f"invalid raw outcome {station}/{current_date}")
            actual = next(iter(actuals))
            if contract_winner(actual, contracts) != winners[0]:
                raise AuditError(f"raw payout semantics mismatch {station}/{current_date}")
            events[(station, current_date)] = {
                "contracts": contracts, "actual": actual, "winner": winners[0], "max_times": dict(max_times)
            }

        with path.open("r", encoding="utf-8", newline="") as handle:
            reader = csv.reader(handle)
            if next(reader) != MARKET_HEADER:
                raise AuditError(f"market schema mismatch {path}")
            for raw in reader:
                date = raw[3]
                if current_date is None:
                    current_date = date
                if date != current_date:
                    finish()
                    current_date = date
                    definitions, actuals = {}, set()
                    results, max_times = defaultdict(set), {}
                    duplicate_rows = {}
                if (station, date) not in needed_dates:
                    continue
                ticker, epoch = raw[5], int(raw[10])
                exact = tuple(raw)
                prior = duplicate_rows.get((ticker, epoch))
                if prior is not None and prior != exact:
                    raise AuditError(f"conflicting raw duplicate {ticker}/{epoch}")
                duplicate_rows[(ticker, epoch)] = exact
                definition = (raw[6], raw[7], raw[8])
                if ticker in definitions and definitions[ticker] != definition:
                    raise AuditError(f"contract metadata changed {ticker}")
                definitions[ticker] = definition
                if raw[25]:
                    actuals.add(float(raw[25]))
                if raw[26]:
                    results[ticker].add(raw[26].lower())
                max_times[ticker] = max(max_times.get(ticker, epoch), epoch)
                if (ticker, epoch) in requested[(station, date)]:
                    bid, ask = float(raw[14]), float(raw[18])
                    key = (station, date, ticker, epoch)
                    if key in selected_quotes and selected_quotes[key] != (bid, ask):
                        raise AuditError(f"selected quote conflict {key}")
                    selected_quotes[key] = (bid, ask)
            finish()
    if set(events) != needed_dates:
        raise AuditError("raw market scan did not recover every primary station-date")
    expected_quote_count = sum(len(values) for values in requested.values())
    if len(selected_quotes) != expected_quote_count:
        raise AuditError(f"selected raw quote coverage {len(selected_quotes)} != {expected_quote_count}")
    return events, selected_quotes, {"files": files, "selected_quote_keys": len(selected_quotes)}


def build_repaired_rows(repo: Path, paired: list[dict[str, str]], events: dict[tuple[str, str], Any], quotes: dict[tuple[str, str, str, int], tuple[float, float]]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    output = []
    legacy_differences = 0
    label_mismatches = 0
    later_candle_checks = 0
    final_candle_selections = []
    wrong_local_date = 0
    for source in paired:
        station, date = source["station"], source["event_local_date"]
        event = events[(station, date)]
        contracts = event["contracts"]
        tickers = [item["ticker"] for item in contracts]
        if tickers != source["contract_tickers"].split("|"):
            raise AuditError("paired contract order differs from raw metadata")
        actual = event["actual"]
        winner = event["winner"]
        label_winner = contract_winner(float(source["weather_label_max_temp_f"]), contracts)
        label_mismatches += int(label_winner != winner)
        epochs, decision, completion = validate_match_timestamps(source)
        completion_local = datetime.fromtimestamp(completion, tz=ZoneInfo("UTC")).astimezone(
            ZoneInfo(TIMEZONES[station])
        )
        wrong_local_date += int(completion_local.date().isoformat() != date)
        mids = []
        for ticker, epoch in zip(tickers, epochs, strict=True):
            bid, ask = quotes[(station, date, ticker, epoch)]
            if not 0 <= bid <= ask <= 1:
                raise AuditError("invalid raw BBO")
            mids.append((bid + ask) / 2.0)
            if event["max_times"][ticker] > epoch:
                later_candle_checks += 1
            else:
                final_candle_selections.append({
                    "station": station, "event_local_date": date, "ticker": ticker,
                    "selected_epoch": epoch, "local_time": completion_local.isoformat(),
                })
        market = [value / sum(mids) for value in mids]
        stored_market = decode(source["market_probabilities"])
        if not np.allclose(market, stored_market, atol=1e-14, rtol=1e-14):
            raise AuditError("market midpoint normalization mismatch")
        c1_legacy = legacy_probabilities(float(source["c1_location_f"]), float(source["c1_scale_f"]), contracts)
        if not np.allclose(c1_legacy, decode(source["c1_probabilities"]), atol=1e-14, rtol=1e-14):
            raise AuditError("legacy V2 probability reconstruction failed")
        c0 = weather_probabilities(float(source["c0_location_f"]), float(source["c0_scale_f"]), contracts)
        c1 = weather_probabilities(float(source["c1_location_f"]), float(source["c1_scale_f"]), contracts)
        legacy_differences += int(not np.allclose(c1, c1_legacy, atol=1e-15, rtol=1e-15))
        oracle_center = weather_probabilities(actual, float(source["c1_scale_f"]), contracts)
        fixed_oracle_scale, fixed_oracle_probability = oracle_scale(float(source["c1_location_f"]), winner, contracts)
        joint_oracle_scale, joint_oracle_probability = oracle_scale(actual, winner, contracts)
        point = point_mass(float(source["c1_location_f"]), contracts)
        row: dict[str, Any] = {
            "station": station, "event_local_date": date,
            "decision_time_utc": source["decision_time_utc"],
            "local_time_band": local_band(station, source["decision_time_utc"]),
            "fold_id": int(source["fold_id"]),
            "match_type": "exact_minute" if source["exact_same_minute"] == "1" else "forward_positive_delay",
            "completion_delay_minutes": float(source["market_completion_delay_minutes"]),
            "decision_epoch": decision, "market_completion_epoch": completion,
            "selected_quote_epochs": source["selected_quote_epochs"],
            "winner_index": winner, "winner_type": "tail" if winner in (0, 5) else "interior",
            "settlement_temperature_f": actual,
            "c0_location_f": float(source["c0_location_f"]),
            "c1_location_f": float(source["c1_location_f"]),
            "c1_scale_f": float(source["c1_scale_f"]),
            "c1_center_error_f": float(source["c1_location_f"]) - actual,
            "center_error_band": error_band(float(source["c1_location_f"]) - actual),
            "fixed_center_oracle_scale_f": fixed_oracle_scale,
            "oracle_center_oracle_scale_f": joint_oracle_scale,
            "contract_tickers": source["contract_tickers"],
            "contract_strike_types": "|".join(item["kind"] for item in contracts),
            "contract_floor_strikes": "|".join("" if item["floor"] is None else str(item["floor"]) for item in contracts),
            "contract_cap_strikes": "|".join("" if item["cap"] is None else str(item["cap"]) for item in contracts),
        }
        initial = {
            "legacy_v2_c1": c1_legacy, "c0_fixed": c0, "c1_fixed": c1,
            "oracle_center_fixed_scale": oracle_center,
            "fixed_center_oracle_scale": fixed_oracle_probability,
            "oracle_center_oracle_scale": joint_oracle_probability,
            "point_mass_nearest_integer": point, "market": market,
        }
        for arm, probability in initial.items():
            row[f"{arm}_probabilities"] = encode(probability)
            row[f"{arm}_rps"] = rps(probability, winner)
            row[f"{arm}_entropy"] = entropy(probability)
            row[f"{arm}_winning_probability"] = probability[winner]
        output.append(row)
    if label_mismatches:
        raise AuditError(f"weather/payout winner mismatch rows: {label_mismatches}")
    if wrong_local_date:
        raise AuditError(f"market completions outside event local date: {wrong_local_date}")
    return output, {
        "result": "PASS_AFTER_NARROW_MAPPING_REPAIR",
        "legacy_mapping_semantic_defect": "one_degree_downward_shift",
        "rows_changed_by_mapping_repair": legacy_differences,
        "label_payout_mismatch_rows": label_mismatches,
        "selected_contract_quotes_with_later_raw_candle": later_candle_checks,
        "selected_contract_quotes_at_final_raw_candle": len(final_candle_selections),
        "final_raw_candle_selections": final_candle_selections,
        "market_completions_outside_event_local_date": wrong_local_date,
        "selected_contract_quote_count": len(output) * 6,
    }


def number(row: dict[str, str], name: str) -> float:
    text = row.get(name, "").strip()
    if not text:
        return float("nan")
    value = float(text)
    return value if math.isfinite(value) else float("nan")


def base_features(raw: dict[str, str], timezone_name: str) -> tuple[list[float], float, float, float]:
    consensus, maximum = number(raw, "consensus_remaining_max_f"), number(raw, "max_temp_so_far_f")
    base = max(consensus, maximum)
    current, dewpoint = number(raw, "current_temp_f"), number(raw, "hrrr_supp_dewpoint_f")
    u, v = number(raw, "hrrr_supp_u_wind_ms"), number(raw, "hrrr_supp_v_wind_ms")
    local = datetime.fromisoformat(raw["decision_time_utc"].replace("Z", "+00:00")).astimezone(ZoneInfo(timezone_name))
    angle = 2 * math.pi * (local.hour + local.minute / 60.0) / 24.0

    def minus_base(name: str) -> float:
        value = number(raw, name)
        return value - base if math.isfinite(value) else float("nan")

    values = [
        minus_base("hrrr_remaining_max_f"), minus_base("gfs_remaining_max_f"),
        minus_base("gefs_mean_max_f"), number(raw, "gefs_std_max_f"),
        number(raw, "current_minus_max_f"), number(raw, "mins_since_max_temp"),
        number(raw, "near_max_count_1f"), number(raw, "near_max_duration_mins"),
        number(raw, "temp_slope_30m"), number(raw, "temp_slope_60m"),
        current - dewpoint if math.isfinite(current) and math.isfinite(dewpoint) else float("nan"),
        math.hypot(u, v) if math.isfinite(u) and math.isfinite(v) else float("nan"),
        number(raw, "hrrr_supp_cloud_pct"), number(raw, "model_disagreement_std_f"),
        number(raw, "solar_elevation_deg"), math.sin(angle), math.cos(angle),
        number(raw, "is_missing_hrrr"), number(raw, "is_missing_hrrr_supp"),
        number(raw, "is_missing_gfs"), number(raw, "is_missing_gefs"),
    ]
    return values, base, maximum, number(raw, "label_max_temp_f")


def ridge_predict(matrix: np.ndarray, model: dict[str, Any]) -> np.ndarray:
    medians = np.asarray(model["medians"], dtype=float)
    means = np.asarray(model["means"], dtype=float)
    scales = np.asarray(model["scales"], dtype=float)
    filled = np.where(np.isfinite(matrix), matrix, medians[None, :])
    return float(model["intercept"]) + ((filled - means[None, :]) / scales[None, :]) @ np.asarray(model["coefficients"], dtype=float)


def date_weights(dates: list[str]) -> np.ndarray:
    counts = Counter(dates)
    return np.asarray([1.0 / counts[date] for date in dates], dtype=float)


def fit_ridge(matrix: np.ndarray, target: np.ndarray, dates: list[str], alpha: float) -> dict[str, Any]:
    weights = date_weights(dates)
    medians = np.asarray([
        np.median(column[np.isfinite(column)]) if np.any(np.isfinite(column)) else 0.0
        for column in matrix.T
    ])
    filled = np.where(np.isfinite(matrix), matrix, medians[None, :])
    means = np.average(filled, axis=0, weights=weights)
    variances = np.average((filled - means[None, :]) ** 2, axis=0, weights=weights)
    scales = np.sqrt(variances)
    scales[scales < 1e-12] = 1.0
    transformed = (filled - means[None, :]) / scales[None, :]
    intercept = float(np.average(target, weights=weights))
    centered = target - intercept
    gram = transformed.T @ (transformed * weights[:, None]) + alpha * np.eye(matrix.shape[1])
    coefficients = np.linalg.solve(gram, transformed.T @ (weights * centered))
    return {"medians": medians, "means": means, "scales": scales, "intercept": intercept, "coefficients": coefficients}


def centers(rows: list[dict[str, Any]], model: dict[str, Any]) -> tuple[np.ndarray, np.ndarray]:
    matrix = np.asarray([row["features"] for row in rows], dtype=float)
    correction = np.clip(ridge_predict(matrix, model), -8.0, 8.0)
    location = np.maximum(
        np.asarray([row["maximum"] for row in rows]),
        np.asarray([row["base"] for row in rows]) + correction,
    )
    return location, correction


def continuous_crps(labels: np.ndarray, locations: np.ndarray, scales: np.ndarray, dates: list[str]) -> float:
    grid = np.arange(40.0, 111.0)
    target = (labels[:, None] >= grid[None, :]).astype(float)
    probability = sigmoid((locations[:, None] - grid[None, :]) / scales[:, None])
    row_score = np.sum((probability - target) ** 2, axis=1)
    grouped: dict[str, list[float]] = defaultdict(list)
    for date, value in zip(dates, row_score, strict=True):
        grouped[date].append(float(value))
    return mean(mean(values) for values in grouped.values())


def empirical_distribution(residuals: np.ndarray, weights: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Sort a weighted residual distribution for exact, fast CDF queries."""
    order = np.argsort(residuals, kind="stable")
    ordered = np.asarray(residuals, dtype=float)[order]
    cumulative = np.cumsum(np.asarray(weights, dtype=float)[order])
    cumulative /= cumulative[-1]
    return ordered, cumulative


def empirical_probabilities(
    location: float,
    distribution: tuple[np.ndarray, np.ndarray],
    contracts: list[dict[str, Any]],
) -> list[float]:
    """Map continuous residual draws through half-up integer settlement bins."""
    residuals, cumulative = distribution

    def probability_below_temperature(value: float) -> float:
        # floor(location + residual + 0.5) < value iff
        # residual < value - 0.5 - location.
        threshold = value - 0.5 - location
        index = int(np.searchsorted(residuals, threshold, side="left"))
        return 0.0 if index == 0 else float(cumulative[index - 1])

    boundaries = [contracts[0]["cap"]]
    boundaries.extend(item["cap"] + 1 for item in contracts[1:-1])
    cdf = [probability_below_temperature(float(boundary)) for boundary in boundaries]
    masses = [cdf[0]]
    masses.extend(right - left for left, right in zip(cdf, cdf[1:]))
    masses.append(1.0 - cdf[-1])
    validate_probability(masses)
    return masses


def add_oof_arms(repo: Path, rows: list[dict[str, Any]], events: dict[tuple[str, str], Any]) -> dict[str, Any]:
    require_hash(repo / LAV / "features.csv.gz", FEATURE_SHA)
    require_hash(repo / LAV / "folds.json", FOLDS_SHA)
    experiment = json.loads((repo / LAV / "experiment.json").read_text(encoding="utf-8"))
    config = json.loads((repo / experiment["baseline"]["config_path"]).read_text(encoding="utf-8"))
    lav_by_key = {}
    with gzip.open(repo / LAV / "features.csv.gz", "rt", encoding="utf-8", newline="") as handle:
        for raw in csv.DictReader(handle):
            if raw["availability_lag_minutes"] == "30":
                lav_by_key[(raw["station"], raw["decision_time_utc"])] = raw
    folds = [item for item in json.loads((repo / LAV / "folds.json").read_text(encoding="utf-8")) if int(item["availability_lag_minutes"]) == 30]
    output_by_key = {(row["station"], row["decision_time_utc"]): row for row in rows}
    assigned = set()
    fold_diagnostics = []
    training_sources = []
    frozen_fields = None
    for station in sorted(TIMEZONES):
        contract = config["stations"][station]
        path = resolve_external(repo, contract["path"])
        require_hash(path, contract["sha256"])
        training_sources.append({
            "station": station,
            "configured_path": contract["path"],
            "resolved_path": str(path),
            "bytes": path.stat().st_size,
            "sha256": contract["sha256"],
        })
        station_rows = []
        with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
            for raw in csv.DictReader(handle):
                base_values, base, maximum, label = base_features(raw, contract["timezone"])
                lav = lav_by_key[(station, raw["decision_time_utc"])]
                lav_values = [
                    number(lav, "lav_remaining_max_minus_operator_base_f"),
                    number(lav, "lav_first_remaining_minus_current_temp_f"),
                    number(lav, "forecast_age_minutes"), number(lav, "is_missing_lav"),
                ]
                station_rows.append({
                    "date": raw["event_local_date"], "time": raw["decision_time_utc"],
                    "label": label, "base": base, "maximum": maximum,
                    "features": base_values + lav_values,
                    "gefs_std_max_f": number(raw, "gefs_std_max_f"),
                    "model_disagreement_std_f": number(raw, "model_disagreement_std_f"),
                    "max_temp_so_far_f": maximum,
                    "current_temp_f": number(raw, "current_temp_f"),
                })
        frozen_fields = folds[0]["feature_names"] if frozen_fields is None else frozen_fields
        by_date: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for item in station_rows:
            by_date[item["date"]].append(item)
        for fold in [item for item in folds if item["station"] == station]:
            date_sets = [set(fold[name]) for name in ("train_dates", "calibration_dates", "test_dates")]
            if any(left & right for i, left in enumerate(date_sets) for right in date_sets[i + 1:]):
                raise AuditError("fold date partitions overlap")
            if not (max(date_sets[0]) < min(date_sets[1]) < min(date_sets[2])):
                raise AuditError("fold date partitions are not chronological")
            training = [item for date in fold["train_dates"] for item in by_date[date]]
            calibration = [item for date in fold["calibration_dates"] for item in by_date[date]]
            test_output = [
                output_by_key[(station, item["time"])]
                for date in fold["test_dates"] for item in by_date[date]
                if (station, item["time"]) in output_by_key
            ]
            training_locations, _ = centers(training, fold["ridge_model"])
            calibration_locations, _ = centers(calibration, fold["ridge_model"])
            training_labels = np.asarray([item["label"] for item in training])
            calibration_labels = np.asarray([item["label"] for item in calibration])
            x_train = np.asarray([item["features"] for item in training])
            x_cal = np.asarray([item["features"] for item in calibration])
            target = np.log(np.abs(training_labels - training_locations) + 0.5)
            candidates = []
            for alpha in (0.01, 0.1, 1.0, 10.0):
                model = fit_ridge(x_train, target, [item["date"] for item in training], alpha)
                raw_scale = np.exp(np.clip(ridge_predict(x_cal, model), -20, 20))
                for multiplier in np.arange(0.5, 2.001, 0.05):
                    scales = np.clip(raw_scale * multiplier, 0.75, 12.0)
                    score = continuous_crps(
                        calibration_labels, calibration_locations, scales,
                        [item["date"] for item in calibration],
                    )
                    candidates.append((score, -alpha, float(round(multiplier, 10)), model))
            score, negative_alpha, multiplier, width_model = min(candidates, key=lambda item: item[:3])
            train_dates = [item["date"] for item in training]
            residual = training_labels - training_locations
            weights = date_weights(train_dates)
            weights /= weights.sum()
            residual = residual - float(np.sum(weights * residual))
            distribution = empirical_distribution(residual, weights)
            test_source = {(item["time"]): item for date in fold["test_dates"] for item in by_date[date]}
            if test_output:
                x_test = np.asarray([test_source[row["decision_time_utc"]]["features"] for row in test_output])
                conditional_scale = np.clip(
                    np.exp(np.clip(ridge_predict(x_test, width_model), -20, 20)) * multiplier,
                    0.75, 12.0,
                )
            else:
                conditional_scale = np.asarray([])
            for index, row in enumerate(test_output):
                source = test_source[row["decision_time_utc"]]
                reconstructed, _ = centers([source], fold["ridge_model"])
                if not math.isclose(float(reconstructed[0]), row["c1_location_f"], abs_tol=5e-9):
                    raise AuditError("frozen C1 center reconstruction mismatch")
                contracts = events[(station, row["event_local_date"])]["contracts"]
                empirical = empirical_probabilities(row["c1_location_f"], distribution, contracts)
                conditional = weather_probabilities(row["c1_location_f"], float(conditional_scale[index]), contracts)
                for arm, probability in (("oof_empirical_residual", empirical), ("oof_conditional_scale", conditional)):
                    row[f"{arm}_probabilities"] = encode(probability)
                    row[f"{arm}_rps"] = rps(probability, row["winner_index"])
                    row[f"{arm}_entropy"] = entropy(probability)
                    row[f"{arm}_winning_probability"] = probability[row["winner_index"]]
                row["oof_conditional_scale_f"] = float(conditional_scale[index])
                for name in ("gefs_std_max_f", "model_disagreement_std_f", "max_temp_so_far_f", "current_temp_f"):
                    row[name] = source[name]
                assigned.add((station, row["decision_time_utc"]))
            fold_diagnostics.append({
                "station": station, "fold_id": int(fold["fold_id"]),
                "training_dates": len(fold["train_dates"]), "calibration_dates": len(fold["calibration_dates"]),
                "test_primary_rows": len(test_output), "selected_alpha": -negative_alpha,
                "selected_multiplier": multiplier, "calibration_continuous_crps": score,
                "training_centered_residual_count": len(residual),
            })
    if assigned != set(output_by_key):
        raise AuditError(f"OOF arms assigned {len(assigned)} of {len(output_by_key)} rows")
    forbidden = ("market", "price", "bid", "ask", "result", "payout", "settlement", "label", "future")
    contaminated = [name for name in frozen_fields if any(token in name.lower() for token in forbidden)]
    if contaminated:
        raise AuditError(f"forbidden C1 model fields: {contaminated}")
    return {
        "folds": fold_diagnostics,
        "feature_names": frozen_fields,
        "assigned_rows": len(assigned),
        "training_sources": training_sources,
        "weather_head_isolation": {
            "c1_feature_count": len(frozen_fields),
            "c1_feature_names": frozen_fields,
            "forbidden_feature_name_matches": contaminated,
            "fold_train_calibration_test_dates_disjoint_and_chronological": True,
            "market_values_used_in_fit_or_scale_selection": False,
            "test_settlement_or_payout_used_in_prediction": False,
            "training_labels_used_only_as_historical_supervision": True,
        },
    }


def quantile(values: np.ndarray, probability: float) -> float:
    return float(np.quantile(values, probability))


def summarize_group(rows: list[dict[str, Any]]) -> dict[str, Any]:
    event_scores: dict[str, dict[str, dict[str, list[float]]]] = defaultdict(
        lambda: defaultdict(lambda: defaultdict(list))
    )
    for row in rows:
        for arm in ARMS:
            event_scores[row["station"]][row["event_local_date"]][arm].append(float(row[f"{arm}_rps"]))
    station_events = {
        station: {
            date: {arm: mean(values[arm]) for arm in ARMS}
            for date, values in dates.items()
        }
        for station, dates in event_scores.items()
    }
    scores = {
        arm: mean(mean(values[arm] for values in dates.values()) for dates in station_events.values())
        for arm in ARMS
    }
    diagnostics = {}
    for arm in ARMS:
        metric_events: dict[str, dict[str, dict[str, list[float]]]] = defaultdict(
            lambda: defaultdict(lambda: defaultdict(list))
        )
        for row in rows:
            vector = decode(row[f"{arm}_probabilities"])
            values = {
                "winning_probability": float(row[f"{arm}_winning_probability"]),
                "entropy": float(row[f"{arm}_entropy"]),
                "top_bracket_correct": float(int(np.argmax(vector)) == int(row["winner_index"])),
            }
            for metric, value in values.items():
                metric_events[row["station"]][row["event_local_date"]][metric].append(value)
        diagnostics[arm] = {
            metric: mean(
                mean(mean(day[metric]) for day in station_days.values())
                for station_days in metric_events.values()
            )
            for metric in ("winning_probability", "entropy", "top_bracket_correct")
        }
    rng = np.random.default_rng(BOOTSTRAP_SEED)
    draws = np.zeros((BOOTSTRAP_REPLICATES, len(ARMS)))
    for dates in station_events.values():
        matrix = np.asarray([[values[arm] for arm in ARMS] for values in dates.values()])
        indices = rng.integers(0, len(matrix), size=(BOOTSTRAP_REPLICATES, len(matrix)))
        draws += matrix[indices].mean(axis=1)
    draws /= len(station_events)
    c1_index, market_index = ARMS.index("c1_fixed"), ARMS.index("market")
    gap_draws = draws[:, c1_index] - draws[:, market_index]
    gap = scores["c1_fixed"] - scores["market"]
    comparisons = {}
    for index, arm in enumerate(ARMS):
        difference_draws = draws[:, index] - draws[:, c1_index]
        recovery_draws = (draws[:, c1_index] - draws[:, index]) / gap_draws
        comparisons[arm] = {
            "rps": scores[arm],
            "minus_c1": scores[arm] - scores["c1_fixed"],
            "minus_c1_ci95": [quantile(difference_draws, 0.025), quantile(difference_draws, 0.975)],
            "corrected_gap_recovery_fraction": (scores["c1_fixed"] - scores[arm]) / gap,
            "corrected_gap_recovery_fraction_ci95": [quantile(recovery_draws, 0.025), quantile(recovery_draws, 0.975)],
        }
    return {
        "rows": len(rows), "station_dates": sum(len(dates) for dates in station_events.values()),
        "stations": len(station_events), "corrected_c1_minus_market_gap": gap,
        "corrected_c1_minus_market_gap_ci95": [quantile(gap_draws, 0.025), quantile(gap_draws, 0.975)],
        "arms": comparisons,
        "arm_diagnostics": diagnostics,
    }


def grouped(rows: list[dict[str, Any]], name: str) -> dict[str, Any]:
    values: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        values[str(row[name])].append(row)
    return {key: summarize_group(group) for key, group in sorted(values.items())}


def pearson_pairs(rows: list[dict[str, Any]], x: str, y: str) -> dict[str, Any]:
    pairs = [(float(row[x]), float(row[y])) for row in rows if math.isfinite(float(row[x])) and math.isfinite(float(row[y]))]
    if len(pairs) < 2:
        return {"pairs": len(pairs), "correlation": None}
    left, right = np.asarray([p[0] for p in pairs]), np.asarray([p[1] for p in pairs])
    return {"pairs": len(pairs), "correlation": float(np.corrcoef(left, right)[0, 1])}


def scale_audit(rows: list[dict[str, Any]]) -> dict[str, Any]:
    def distinct(group: list[dict[str, Any]]) -> list[float]:
        return sorted({round(float(row["c1_scale_f"]), 10) for row in group})

    by_station = defaultdict(list)
    by_fold = defaultdict(list)
    by_time = defaultdict(list)
    by_date = defaultdict(list)
    by_error = defaultdict(list)
    for row in rows:
        by_station[row["station"]].append(row)
        by_fold[f"{row['station']}/fold_{row['fold_id']}"].append(row)
        by_time[row["local_time_band"]].append(row)
        by_date[f"{row['station']}/{row['event_local_date']}"].append(row)
        by_error[row["center_error_band"]].append(row)

    def summary(group: list[dict[str, Any]]) -> dict[str, Any]:
        scales = [float(row["c1_scale_f"]) for row in group]
        conditional = [float(row["oof_conditional_scale_f"]) for row in group]
        return {
            "rows": len(group), "distinct_fixed_scales": distinct(group),
            "mean_fixed_scale_f": mean(scales), "mean_oof_conditional_scale_f": mean(conditional),
            "mean_fixed_entropy": mean(float(row["c1_fixed_entropy"]) for row in group),
            "mean_conditional_entropy": mean(float(row["oof_conditional_scale_entropy"]) for row in group),
            "mean_market_entropy": mean(float(row["market_entropy"]) for row in group),
            "mean_abs_center_error_f": mean(abs(float(row["c1_center_error_f"])) for row in group),
        }

    ceilings = []
    exceeds = 0
    for row in rows:
        contracts = row["contract_tickers"].split("|")
        if row["winner_type"] == "tail":
            cap = 1.0
        else:
            scale = float(row["c1_scale_f"])
            cap = float(sigmoid(1.0 / scale) - sigmoid(-1.0 / scale))
        ceilings.append(cap)
        exceeds += int(float(row["market_winning_probability"]) > cap)
    date_distinct = Counter(len(distinct(group)) for group in by_date.values())
    return {
        "schema_version": 1,
        "fixed_scale_selection_from_code": {
            "group": "one value per station/fold selected on calibration-date continuous-temperature CRPS",
            "can_vary_within_station_fold_by_time_or_state": False,
            "variables_directly_affecting_scale": [],
            "current_observation_can_affect_scale": False,
            "already_observed_maximum_can_affect_scale": False,
            "all_25_weather_LAV_inputs_affect_location_only": True,
            "operator_base_location_inputs": ["consensus_remaining_max_f", "max_temp_so_far_f"],
            "distribution_family": "single logistic survival curve translated to discrete contracts",
            "rounding_explicit_in_production_head": False,
        },
        "by_station": {key: summary(value) for key, value in sorted(by_station.items())},
        "by_station_fold_distinct_values": {key: distinct(value) for key, value in sorted(by_fold.items())},
        "by_local_time": {key: summary(value) for key, value in sorted(by_time.items())},
        "by_center_error": {key: summary(value) for key, value in sorted(by_error.items())},
        "station_date_distinct_scale_count_distribution": dict(sorted(date_distinct.items())),
        "associations": {
            "fixed_scale_vs_abs_center_error": pearson_pairs(
                [{**row, "abs_error": abs(float(row["c1_center_error_f"]))} for row in rows], "c1_scale_f", "abs_error"
            ),
            "fixed_scale_vs_gefs_spread": pearson_pairs(rows, "c1_scale_f", "gefs_std_max_f"),
            "fixed_scale_vs_model_disagreement": pearson_pairs(rows, "c1_scale_f", "model_disagreement_std_f"),
            "fixed_scale_vs_observed_maximum": pearson_pairs(rows, "c1_scale_f", "max_temp_so_far_f"),
            "conditional_scale_vs_abs_center_error": pearson_pairs(
                [{**row, "abs_error": abs(float(row["c1_center_error_f"]))} for row in rows],
                "oof_conditional_scale_f", "abs_error",
            ),
            "conditional_scale_vs_gefs_spread": pearson_pairs(
                rows, "oof_conditional_scale_f", "gefs_std_max_f"
            ),
            "conditional_scale_vs_model_disagreement": pearson_pairs(
                rows, "oof_conditional_scale_f", "model_disagreement_std_f"
            ),
            "conditional_scale_vs_observed_maximum": pearson_pairs(
                rows, "oof_conditional_scale_f", "max_temp_so_far_f"
            ),
        },
        "winning_probability_ceiling": {
            "mean_all_rows_including_unit_tail_ceiling": mean(ceilings),
            "market_exceeds_ceiling_rows": exceeds,
            "market_exceeds_ceiling_fraction": exceeds / len(rows),
        },
    }


def write_json(path: Path, value: Any) -> None:
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(value, handle, indent=2, sort_keys=True)
        handle.write("\n")


def write_rows(path: Path, rows: list[dict[str, Any]]) -> None:
    with path.open("wb") as raw:
        with gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as compressed:
            with io.TextIOWrapper(compressed, encoding="utf-8", newline="") as text:
                writer = csv.DictWriter(text, fieldnames=list(rows[0]))
                writer.writeheader()
                writer.writerows(rows)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    args = parser.parse_args()
    repo = args.repo.resolve()
    paired = load_primary_rows(repo)
    audit_prediction_identity(repo, paired)
    events, selected_quotes, raw_evidence = raw_market_audit(repo, paired)
    rows, benchmark = build_repaired_rows(repo, paired, events, selected_quotes)
    oof = add_oof_arms(repo, rows, events)
    decomposition = {
        "schema_version": 1, "audit_id": "weather_vs_kalshi_root_cause_audit_v1",
        "benchmark_gate": benchmark,
        "attribution_is_nonadditive": True,
        "overall": summarize_group(rows),
        "by_local_time": grouped(rows, "local_time_band"),
        "by_station": grouped(rows, "station"),
        "by_center_error": grouped(rows, "center_error_band"),
        "by_winner_type": grouped(rows, "winner_type"),
        "by_match_type": grouped(rows, "match_type"),
        "oof_fit": oof,
        "limitations": [
            "Oracle arms use settlement outcomes and are noncausal upper bounds.",
            "The future-complete market comparison is informational, not executable.",
            "Attribution fractions interact and must not be added.",
        ],
    }
    scale = scale_audit(rows)
    scale["fixed_scale_selection_from_code"]["location_feature_names"] = oof["feature_names"]
    benchmark["weather_head_isolation"] = oof["weather_head_isolation"]
    out = repo / REPORT
    rows_path = out / "decomposition_rows.csv.gz"
    write_rows(rows_path, rows)
    benchmark["raw_market_evidence"] = raw_evidence
    benchmark["decomposition_rows"] = {"rows": len(rows), "bytes": rows_path.stat().st_size, "sha256": digest(rows_path)}
    write_json(out / "BENCHMARK_AUDIT.json", benchmark)
    write_json(out / "DECOMPOSITION.json", decomposition)
    write_json(out / "SCALE_AUDIT.json", scale)
    print(json.dumps({
        "benchmark": benchmark["result"], "rows": len(rows),
        "legacy_c1_rps": decomposition["overall"]["arms"]["legacy_v2_c1"]["rps"],
        "corrected_c1_rps": decomposition["overall"]["arms"]["c1_fixed"]["rps"],
        "market_rps": decomposition["overall"]["arms"]["market"]["rps"],
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
