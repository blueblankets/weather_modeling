from __future__ import annotations

import hashlib
import json
import math
from collections import defaultdict
from datetime import date, datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

WORKTREE_ROOT = Path(__file__).resolve().parents[2]
PROJECT_ROOT = WORKTREE_ROOT.parents[1]
EXPERIMENT_DIR = WORKTREE_ROOT / "reports/research/researcher2_remaining_maximum_analog_v1"
PANEL_ROOT = PROJECT_ROOT / "data/processed/full_history_causal_training_panel_v1"
PANEL_MANIFEST = PANEL_ROOT / "PANEL_MANIFEST.json"
SCHEMA_PATH = WORKTREE_ROOT / "reports/research/full_history_c1_b_shadow_v1/SHADOW_INPUT_SCHEMA.json"
PREDICTION_REL = Path(".worktrees/researcher7-prequential-width-v1/reports/research/researcher7_prequential_width_v1/scored/predictions.csv.gz")
PREDICTIONS = PROJECT_ROOT / PREDICTION_REL
EXPECTED_PREDICTIONS_SHA256 = "41dc2784d466a56ed46a03e4b52a604c6ebca05dcde7d69ff96f83de7e2a5264"
EXPECTED_PANEL_MANIFEST_SHA256 = "3c9f3d456b4a90efaae1867c2446cd7310f7b8d53c162cdf5c799095885b3325"
KEY = ["station", "event_local_date", "decision_time_utc"]
TEST_COLUMNS = [*KEY, "fold_id", "local_time"]
FEATURE_COLUMNS = [*KEY, "max_temp_so_far_f", "consensus_remaining_max_f"]


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def parse_date(value: str) -> date:
    return date.fromisoformat(str(value)[:10])


def parse_utc(value: str) -> datetime:
    stamp = str(value).replace("Z", "+00:00")
    parsed = datetime.fromisoformat(stamp)
    if parsed.tzinfo is None:
        raise ValueError(f"naive decision timestamp: {value}")
    return parsed


def local_slot(value: str, timezone_name: str) -> int:
    local = parse_utc(value).astimezone(ZoneInfo(timezone_name))
    return local.hour * 60 + local.minute


def doy366(value: date) -> int:
    return date(2000, value.month, value.day).timetuple().tm_yday


def seasonal_distance(left: int, right: int) -> int:
    difference = abs(left - right)
    return min(difference, 366 - difference)


def finite(value: object) -> bool:
    try:
        return math.isfinite(float(value))
    except (TypeError, ValueError):
        return False


def main() -> None:
    expected = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    zones = expected["station_timezones"]
    if not {"max_temp_so_far_f", "consensus_remaining_max_f"}.issubset(
        set(expected["required_operator_columns"])
    ):
        raise RuntimeError("frozen schema does not declare both required state fields")

    prediction_hash = sha256_file(PREDICTIONS)
    if prediction_hash != EXPECTED_PREDICTIONS_SHA256:
        raise RuntimeError(f"#53 prediction SHA mismatch: {prediction_hash}")
    panel_hash = sha256_file(PANEL_MANIFEST)
    if panel_hash != EXPECTED_PANEL_MANIFEST_SHA256:
        raise RuntimeError(f"Stage-1 panel manifest SHA mismatch: {panel_hash}")
    panel = json.loads(PANEL_MANIFEST.read_text(encoding="utf-8"))
    schema_hash = sha256_file(SCHEMA_PATH)

    # Only key, fold, and local-clock columns are materialized from #53.
    test = pd.read_csv(PREDICTIONS, usecols=TEST_COLUMNS, dtype={
        "station": "string", "event_local_date": "string",
        "decision_time_utc": "string", "local_time": "string",
    })[TEST_COLUMNS]
    if test.duplicated(KEY).any():
        raise RuntimeError("duplicate #53 keys")
    if len(test) != 42657 or test.groupby(KEY[:2]).ngroups != 814:
        raise RuntimeError("#53 key population changed")
    if test["fold_id"].nunique() != 5 or test.groupby(["station", "fold_id"]).ngroups != 28 or set(test["station"].unique()) != set(zones):
        raise RuntimeError("#53 fold or station population changed")

    test_rows: dict[tuple[str, str, str], dict[str, object]] = {}
    for row in test.itertuples(index=False, name=None):
        station, date_text, decision_utc, fold_id, local_text = row
        local_time = time.fromisoformat(str(local_text))
        test_rows[(str(station), str(date_text), str(decision_utc))] = {
            "station": str(station), "date": parse_date(str(date_text)),
            "doy": doy366(parse_date(str(date_text))),
            "slot": local_time.hour * 60 + local_time.minute,
            "fold_id": int(fold_id),
        }

    partitions = sorted(PANEL_ROOT.glob("partitions/station=*/month=*/training_view.csv.gz"))
    if len(partitions) != int(panel["partition_count"]):
        raise RuntimeError(f"partition count mismatch: {len(partitions)}")

    inventory = []
    by_slot: dict[tuple[str, int], list[tuple[int, int, float]]] = defaultdict(list)
    matched: dict[tuple[str, str, str], tuple[float | None, float | None, int]] = {}
    seen_test: set[tuple[str, str, str]] = set()
    missing_test_key = 0
    rows_read = 0
    for path in partitions:
        rel = path.relative_to(PROJECT_ROOT).as_posix()
        size = path.stat().st_size
        digest = sha256_file(path)
        inventory.append({"path": rel, "bytes": size, "sha256": digest})
        for chunk in pd.read_csv(path, usecols=FEATURE_COLUMNS, chunksize=50000, dtype={
            "station": "string", "event_local_date": "string", "decision_time_utc": "string",
        }):
            rows_read += len(chunk)
            for station, date_text, decision_utc, maximum, consensus in chunk.itertuples(index=False, name=None):
                key = (str(station), str(date_text), str(decision_utc))
                station_name = str(station)
                if station_name not in zones:
                    continue
                event_date = parse_date(str(date_text))
                slot = local_slot(str(decision_utc), zones[station_name])
                if key in test_rows:
                    if key in seen_test:
                        raise RuntimeError(f"duplicate Stage-1 key: {key}")
                    seen_test.add(key)
                    expected_slot = int(test_rows[key]["slot"])
                    if slot != expected_slot:
                        raise RuntimeError(f"#53 local-time mismatch at {key}: {slot} vs {expected_slot}")
                    max_value = float(maximum) if finite(maximum) else None
                    consensus_value = float(consensus) if finite(consensus) else None
                    matched[key] = (max_value, consensus_value, slot)
                if finite(maximum) and finite(consensus):
                    gap = float(consensus) - float(maximum)
                    by_slot[(station_name, slot)].append((event_date.toordinal(), doy366(event_date), gap))

    missing_test_key = len(test_rows) - len(seen_test)
    if missing_test_key:
        raise RuntimeError(f"Stage-1 feature panel missing {missing_test_key} #53 keys")

    support_counts: list[int] = []
    feature_missing_max = 0
    feature_missing_consensus = 0
    feature_rows = 0
    per_station: dict[str, dict[str, object]] = {
        station: {"rows": 0, "feature_complete": 0, "support_ge_50": 0,
                  "support_min": None, "support_median": None, "support_max": 0}
        for station in sorted(zones)
    }
    support_by_station: dict[str, list[int]] = defaultdict(list)
    support_by_band: dict[str, list[int]] = defaultdict(list)

    for key, query in test_rows.items():
        station = str(query["station"])
        event_date = query["date"]
        doy = int(query["doy"])
        slot = int(query["slot"])
        maximum, consensus, _ = matched[key]
        stats = per_station[station]
        stats["rows"] = int(stats["rows"]) + 1
        if maximum is None:
            feature_missing_max += 1
        if consensus is None:
            feature_missing_consensus += 1
        if maximum is None or consensus is None:
            continue
        feature_rows += 1
        stats["feature_complete"] = int(stats["feature_complete"]) + 1
        cutoff_ordinal = event_date.toordinal() - 7
        support = sum(
            1 for ordinal, analog_doy, _ in by_slot[(station, slot)]
            if ordinal < cutoff_ordinal and seasonal_distance(analog_doy, doy) <= 45
        )
        support_counts.append(support)
        support_by_station[station].append(support)
        local_hour = slot // 60
        band = "05-09" if local_hour < 10 else ("10-14" if local_hour < 15 else "15-19")
        support_by_band[band].append(support)
        stats["support_ge_50"] = int(stats["support_ge_50"]) + int(support >= 50)
        stats["support_max"] = max(int(stats["support_max"]), support)

    def summarize(values: list[int]) -> dict[str, float | int | None]:
        if not values:
            return {"n": 0, "min": None, "p25": None, "median": None, "p75": None, "max": None}
        ordered = sorted(values)
        def q(probability: float) -> int:
            return ordered[round((len(ordered) - 1) * probability)]
        return {"n": len(values), "min": ordered[0], "p25": q(0.25),
                "median": q(0.5), "p75": q(0.75), "max": ordered[-1]}

    for station, values in support_by_station.items():
        summary = summarize(values)
        per_station[station]["support_min"] = summary["min"]
        per_station[station]["support_median"] = summary["median"]

    inventory_hash = hashlib.sha256(
        "\n".join(f"{item['path']}\t{item['bytes']}\t{item['sha256']}" for item in inventory).encode()
    ).hexdigest()
    output = {
        "experiment_id": "researcher2_remaining_maximum_analog_v1",
        "status": "PASS_INPUT_ONLY" if len(seen_test) == len(test_rows) else "NO_SCORE",
        "outcome_values_loaded": False,
        "market_or_price_fields_loaded": False,
        "network_or_collection_used": False,
        "prediction_source": str(PREDICTION_REL).replace("\\", "/"),
        "prediction_sha256": prediction_hash,
        "prediction_rows": len(test),
        "station_dates": int(test.groupby(KEY[:2]).ngroups),
        "outer_fold_ids": sorted(int(value) for value in test["fold_id"].unique()),
        "station_fold_groups": int(test.groupby(["station", "fold_id"]).ngroups),
        "stations": sorted(str(value) for value in test["station"].unique()),
        "panel_manifest_path": str(PANEL_MANIFEST.relative_to(PROJECT_ROOT)).replace("\\", "/"),
        "panel_manifest_sha256": panel_hash,
        "panel_id": panel.get("panel_id"),
        "panel_rows_declared": panel.get("materialized_row_count"),
        "panel_partition_count": len(partitions),
        "panel_rows_feature_columns_read": rows_read,
        "panel_partition_inventory_sha256": panel.get("merge_provenance", {}).get("partition_inventory_sha256"),
        "read_partition_inventory_sha256": inventory_hash,
        "partition_hashes": inventory,
        "schema_sha256": schema_hash,
        "stage1_exact_key_matches": len(seen_test),
        "test_keys_missing_from_stage1": missing_test_key,
        "test_local_time_mismatches": 0,
        "feature_complete_test_keys": feature_rows,
        "missing_max_test_keys": feature_missing_max,
        "missing_consensus_test_keys": feature_missing_consensus,
        "feature_support_count_before_label_filter": summarize(support_counts),
        "feature_support_ge_50": sum(value >= 50 for value in support_counts),
        "feature_support_fallback_lt_50": sum(value < 50 for value in support_counts),
        "support_by_station": {station: {
            "rows": value["rows"], "feature_complete": value["feature_complete"],
            "support_ge_50": value["support_ge_50"], "support_min": value["support_min"],
            "support_median": value["support_median"], "support_max": value["support_max"],
        } for station, value in per_station.items()},
        "support_by_local_time_band": {band: summarize(values) for band, values in sorted(support_by_band.items())},
        "preflight_protocol": {
            "same_station": True, "same_civil_local_15min_slot": True,
            "seasonal_window_calendar_days_circular_366": 45,
            "strict_training_date_cutoff_days": 7,
            "candidate_k": 50, "feature_gap": "consensus_remaining_max_f - max_temp_so_far_f",
        },
    }
    output_path = EXPERIMENT_DIR / "PREFLIGHT.json"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(output, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({
        "status": output["status"], "rows": len(test), "station_dates": output["station_dates"],
        "panel_rows_read": rows_read, "key_matches": len(seen_test),
        "feature_complete": feature_rows, "support_ge_50": output["feature_support_ge_50"],
        "support_fallback_lt_50": output["feature_support_fallback_lt_50"],
        "preflight_path": str(output_path), "inventory_sha256": inventory_hash,
    }, sort_keys=True))


if __name__ == "__main__":
    main()





