"""Run the matched 05:00 V6/geographic-v2 source-ablation factorial.

This is a retrospective engineering experiment. It reuses the frozen V5
operator-residual implementation, but limits the evaluation to the 1,949
station-dates for which the retained V6/geographic-v2 source comparison has a
matching exact-05:00 row. The four source arms keep V6 GEFS fixed and replace
V6 HRRR and/or GFS with geographic-v2 values. A mixed-intraday V6 reference is
also fit on the same matched dates and scored only at 05:00.

The script does not modify production inputs or the frozen V5 outputs.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import math
import os
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = ROOT / "configs/intraday_probability_model_v5_operator_residual.json"
DEFAULT_SHARED = (
    ROOT / "reports/research/requested_weather_diagnostics_v1/"
    "geographic_v2_vs_v6_shared_1949.csv"
)
DEFAULT_OUTPUT = ROOT / "reports/research/intraday_probability_source_ablation_v1"

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.research.train_intraday_probability_model_v5_operator_residual import (  # noqa: E402
    build_folds,
    candidate_location,
    choose_baseline_scale,
    choose_candidate,
    crps_rows,
    feature_values,
    logistic,
    parse_utc,
    target_survival,
    thresholds,
    scales,
)


STATION_ZONES = {
    "KATL": "America/New_York",
    "KAUS": "America/Chicago",
    "KBOS": "America/New_York",
    "KDEN": "America/Denver",
    "KLAX": "America/Los_Angeles",
    "KMSY": "America/Chicago",
    "KPHX": "America/Phoenix",
    "KSEA": "America/Los_Angeles",
}

ARMS = (
    "reference_mixed_intraday_v6",
    "c0_0500_v6",
    "c1_0500_geo_gfs",
    "c2_0500_geo_hrrr",
    "c3_0500_geo_gfs_hrrr",
)


def number(raw: dict[str, str], name: str) -> float:
    text = raw.get(name, "").strip()
    if not text:
        return float("nan")
    try:
        value = float(text)
    except ValueError as exc:
        raise ValueError(f"invalid numeric field {name}: {text!r}") from exc
    return value if math.isfinite(value) else float("nan")


def parse_optional(raw: str) -> float | None:
    value = raw.strip()
    if not value:
        return None
    result = float(value)
    return result if math.isfinite(result) else None


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_shared(path: Path) -> dict[tuple[str, str], dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    result: dict[tuple[str, str], dict[str, str]] = {}
    for row in rows:
        key = (row["station"], row["event_local_date"])
        if key in result:
            raise ValueError(f"duplicate shared source row: {key}")
        result[key] = row
    if len(result) != 1949:
        raise ValueError(f"expected 1,949 shared rows, found {len(result)}")
    return result


def load_training_rows(path: Path, station: str) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            if row.get("station") != station:
                raise ValueError(f"station mismatch in {path}: {row.get('station')}")
            rows.append(row)
    if not rows:
        raise ValueError(f"empty training view: {path}")
    return rows


def local_hour(row: dict[str, str], station: str) -> tuple[int, int]:
    local = parse_utc(row["decision_time_utc"]).astimezone(
        ZoneInfo(STATION_ZONES[station])
    )
    return local.hour, local.minute


def set_numeric(raw: dict[str, str], name: str, value: float | None) -> None:
    raw[name] = "" if value is None else f"{value:.10f}"


def derive_consensus(raw: dict[str, str]) -> None:
    values = [
        number(raw, "hrrr_remaining_max_f"),
        number(raw, "gfs_remaining_max_f"),
        number(raw, "gefs_mean_max_f"),
    ]
    finite = [value for value in values if math.isfinite(value)]
    if not finite:
        set_numeric(raw, "consensus_remaining_max_f", None)
        set_numeric(raw, "model_disagreement_std_f", None)
        return
    set_numeric(raw, "consensus_remaining_max_f", float(np.mean(finite)))
    set_numeric(
        raw,
        "model_disagreement_std_f",
        float(np.std(finite, ddof=0)) if len(finite) > 1 else None,
    )


def override_sources(
    raw: dict[str, str], source: dict[str, str], use_geo_gfs: bool, use_geo_hrrr: bool
) -> dict[str, str]:
    result = dict(raw)
    hrrr = parse_optional(
        source["geo_hrrr_daily_max_f"] if use_geo_hrrr else source["v6_hrrr_daily_max_f"]
    )
    gfs = parse_optional(
        source["geo_gfs_daily_max_f"] if use_geo_gfs else source["v6_gfs_daily_max_f"]
    )
    gefs = parse_optional(source["v6_gefs_daily_max_mean_f"])
    gefs_spread = parse_optional(source["v6_gefs_daily_max_spread_f"])
    set_numeric(result, "hrrr_remaining_max_f", hrrr)
    set_numeric(result, "gfs_remaining_max_f", gfs)
    set_numeric(result, "gefs_mean_max_f", gefs)
    set_numeric(result, "gefs_std_max_f", gefs_spread)
    result["is_missing_hrrr"] = "0" if hrrr is not None else "1"
    result["is_missing_gfs"] = "0" if gfs is not None else "1"
    result["is_missing_gefs"] = "0" if gefs is not None else "1"
    if source.get("v6_gefs_members_used", "").strip():
        result["gefs_member_count"] = source["v6_gefs_members_used"]
    derive_consensus(result)
    return result


def as_model_row(raw: dict[str, str], station: str) -> dict[str, Any]:
    label = number(raw, "label_max_temp_f")
    consensus = number(raw, "consensus_remaining_max_f")
    maximum = number(raw, "max_temp_so_far_f")
    if not all(math.isfinite(value) for value in (label, consensus, maximum)):
        raise ValueError(f"nonfinite core row: {station}/{raw.get('event_local_date')}")
    if raw.get("label_authoritative_for_kalshi", "").lower() != "false":
        raise ValueError("weather-proxy authority changed")
    if parse_utc(raw["label_available_at_utc"]) <= parse_utc(raw["decision_time_utc"]):
        raise ValueError("label available by decision time")
    return {
        "station": station,
        "date": raw["event_local_date"],
        "time": raw["decision_time_utc"],
        "label_available": raw["label_available_at_utc"],
        "label": label,
        "consensus": consensus,
        "maximum": maximum,
        "base": max(consensus, maximum),
        "features": feature_values(raw, STATION_ZONES[station]),
    }


def date_arrays(rows: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "features": np.asarray([row["features"] for row in rows], dtype=float),
        "labels": np.asarray([row["label"] for row in rows], dtype=float),
        "base": np.asarray([row["base"] for row in rows], dtype=float),
        "maximum": np.asarray([row["maximum"] for row in rows], dtype=float),
        "dates": [row["date"] for row in rows],
    }


def is_0500(row: dict[str, Any], station: str) -> bool:
    local = parse_utc(row["time"]).astimezone(ZoneInfo(STATION_ZONES[station]))
    return local.hour == 5 and local.minute == 0


def prepare_arm_rows(
    raw_rows: list[dict[str, str]],
    shared: dict[tuple[str, str], dict[str, str]],
    station: str,
    arm: str,
) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for raw in raw_rows:
        key = (station, raw["event_local_date"])
        if key not in shared:
            continue
        exact = local_hour(raw, station) == (5, 0)
        if arm == "reference_mixed_intraday_v6":
            effective = dict(raw)
        else:
            if not exact:
                continue
            use_geo_gfs = arm in {"c1_0500_geo_gfs", "c3_0500_geo_gfs_hrrr"}
            use_geo_hrrr = arm in {"c2_0500_geo_hrrr", "c3_0500_geo_gfs_hrrr"}
            effective = override_sources(
                raw, shared[key], use_geo_gfs=use_geo_gfs, use_geo_hrrr=use_geo_hrrr
            )
        result.append(as_model_row(effective, station))
    if not result:
        raise ValueError(f"no rows for {station}/{arm}")
    if arm != "reference_mixed_intraday_v6":
        dates = [row["date"] for row in result]
        if len(dates) != len(set(dates)):
            raise ValueError(f"duplicate 05:00 dates for {station}/{arm}")
    return result


def score_arm(
    config: dict[str, Any],
    station: str,
    rows: list[dict[str, Any]],
    matched_dates: list[str],
    arm: str,
    grid: np.ndarray,
    scale_grid: np.ndarray,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    # The source-comparison intersection is shorter than the full V5 view for
    # some stations. One common fold is the largest valid frozen schedule for
    # every station: 120 train dates, 30 calibration dates, 2 embargo dates,
    # and 30 test dates.
    fold_count = 1
    folds = build_folds(matched_dates, config, fold_count)
    alpha_grid = [
        float(value)
        for value in config["location_residual_model"]["ridge_alphas"]
    ]
    predictions: list[dict[str, Any]] = []
    station_daily: dict[str, list[dict[str, float]]] = defaultdict(list)
    feature_names = config["location_residual_model"]["features"]
    if len(feature_names) != 21:
        raise ValueError("unexpected V5 feature count")

    for fold in folds:
        train = [row for row in rows if row["date"] in set(fold["train_dates"])]
        calibration = [row for row in rows if row["date"] in set(fold["calibration_dates"])]
        test = [row for row in rows if row["date"] in set(fold["test_dates"])]
        if not train or not calibration or not test:
            raise ValueError(f"empty fold for {station}/{arm}/{fold['fold_id']}")
        first_test = min(parse_utc(row["time"]) for row in test)
        if any(parse_utc(row["label_available"]) > first_test for row in [*train, *calibration]):
            raise ValueError(f"label embargo failed for {station}/{arm}/{fold['fold_id']}")

        train_values = date_arrays(train)
        calibration_values = date_arrays(calibration)
        test_values = date_arrays(test)
        operator_scale, _ = choose_baseline_scale(calibration_values, grid, scale_grid)
        model, candidate_scale, _ = choose_candidate(
            train_values, calibration_values, grid, scale_grid, alpha_grid
        )
        correction_values = np.clip(
            __import__(
                "scripts.research.train_intraday_probability_model_v5_operator_residual",
                fromlist=["predict_ridge"],
            ).predict_ridge(test_values["features"], model),
            -8.0,
            8.0,
        )
        locations = candidate_location(test_values, correction_values)
        target = target_survival(test_values["labels"], grid)
        operator_probability = logistic(test_values["base"], grid, operator_scale)
        candidate_probability = logistic(locations, grid, candidate_scale)
        operator_crps = crps_rows(target, operator_probability)
        candidate_crps = crps_rows(target, candidate_probability)

        for index, row in enumerate(test):
            if not is_0500(row, station):
                continue
            record = {
                "arm": arm,
                "station": station,
                "fold_id": fold["fold_id"],
                "event_local_date": row["date"],
                "decision_time_utc": row["time"],
                "label_max_temp_f": float(row["label"]),
                "base_location_f": float(row["base"]),
                "location_f": float(locations[index]),
                "operator_crps_degf": float(operator_crps[index]),
                "model_crps_degf": float(candidate_crps[index]),
                "operator_scale_f": float(operator_scale),
                "model_scale_f": float(candidate_scale),
                "abs_base_error_f": abs(float(row["base"]) - float(row["label"])),
                "abs_location_error_f": abs(
                    float(locations[index]) - float(row["label"])
                ),
            }
            predictions.append(record)
            station_daily[row["date"]].append(record)

    expected_eval_dates = {
        date for fold in folds for date in fold["test_dates"]
    }
    if len(predictions) != len(expected_eval_dates):
        raise ValueError(
            f"expected one 05:00 evaluation row/date for {station}/{arm}; "
            f"got {len(predictions)} for {len(expected_eval_dates)}"
        )
    daily = [
        {
            "date": day,
            "base_mae_f": float(np.mean([row["abs_base_error_f"] for row in values])),
            "model_mae_f": float(np.mean([row["abs_location_error_f"] for row in values])),
            "operator_crps_degf": float(np.mean([row["operator_crps_degf"] for row in values])),
            "model_crps_degf": float(np.mean([row["model_crps_degf"] for row in values])),
        }
        for day, values in sorted(station_daily.items())
    ]
    return predictions, {
        "arm": arm,
        "station": station,
        "n": len(predictions),
        "base_mae_f": float(np.mean([row["abs_base_error_f"] for row in predictions])),
        "model_mae_f": float(np.mean([row["abs_location_error_f"] for row in predictions])),
        "operator_crps_degf": float(np.mean([row["operator_crps_degf"] for row in predictions])),
        "model_crps_degf": float(np.mean([row["model_crps_degf"] for row in predictions])),
        "daily": daily,
    }


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        raise ValueError(f"refusing to write empty CSV: {path}")
    fields = list(rows[0])
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    os.replace(temporary, path)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--shared", type=Path, default=DEFAULT_SHARED)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()

    config = json.loads(args.config.read_text(encoding="utf-8"))
    shared_path = args.shared.resolve()
    output = args.output.resolve()
    shared = load_shared(shared_path)
    grid = thresholds(config)
    scale_grid = scales(config)

    all_predictions: list[dict[str, Any]] = []
    station_metrics: list[dict[str, Any]] = []
    by_arm_key: dict[tuple[str, str, str], dict[str, Any]] = {}

    for station in sorted(STATION_ZONES):
        contract = config["stations"][station]
        training_path = (ROOT / contract["path"]).resolve()
        raw_rows = load_training_rows(training_path, station)
        matched_dates = sorted(
            {date for (st, date) in shared if st == station}
        )
        for arm in ARMS:
            model_rows = prepare_arm_rows(raw_rows, shared, station, arm)
            predictions, metric = score_arm(
                config, station, model_rows, matched_dates, arm, grid, scale_grid
            )
            all_predictions.extend(predictions)
            station_metrics.append({k: v for k, v in metric.items() if k != "daily"})
            for prediction in predictions:
                by_arm_key[(arm, station, prediction["event_local_date"])] = prediction

    summary: list[dict[str, Any]] = []
    for metric in station_metrics:
        summary.append(metric)

    for arm in ARMS:
        station_rows = [row for row in station_metrics if row["arm"] == arm]
        summary.append(
            {
                "arm": arm,
                "station": "ALL_POOLED",
                "n": sum(int(row["n"]) for row in station_rows),
                "base_mae_f": float(
                    np.average(
                        [row["base_mae_f"] for row in station_rows],
                        weights=[row["n"] for row in station_rows],
                    )
                ),
                "model_mae_f": float(
                    np.average(
                        [row["model_mae_f"] for row in station_rows],
                        weights=[row["n"] for row in station_rows],
                    )
                ),
                "operator_crps_degf": float(
                    np.average(
                        [row["operator_crps_degf"] for row in station_rows],
                        weights=[row["n"] for row in station_rows],
                    )
                ),
                "model_crps_degf": float(
                    np.average(
                        [row["model_crps_degf"] for row in station_rows],
                        weights=[row["n"] for row in station_rows],
                    )
                ),
            }
        )
        summary.append(
            {
                "arm": arm,
                "station": "ALL_STATION_EQUAL",
                "n": sum(int(row["n"]) for row in station_rows),
                "base_mae_f": float(np.mean([row["base_mae_f"] for row in station_rows])),
                "model_mae_f": float(np.mean([row["model_mae_f"] for row in station_rows])),
                "operator_crps_degf": float(
                    np.mean([row["operator_crps_degf"] for row in station_rows])
                ),
                "model_crps_degf": float(
                    np.mean([row["model_crps_degf"] for row in station_rows])
                ),
            }
        )

    paired_keys = sorted(
        {
            (station, date)
            for (arm, station, date) in by_arm_key
            if all((other, station, date) in by_arm_key for other in ARMS)
        }
    )
    paired_rows: list[dict[str, Any]] = []
    for station, date in paired_keys:
        row: dict[str, Any] = {"station": station, "event_local_date": date}
        for arm in ARMS:
            prediction = by_arm_key[(arm, station, date)]
            slug = arm.replace("reference_mixed_intraday_v6", "reference").replace(
                "c0_0500_v6", "c0"
            ).replace("c1_0500_geo_gfs", "c1").replace("c2_0500_geo_hrrr", "c2").replace(
                "c3_0500_geo_gfs_hrrr", "c3"
            )
            row[f"{slug}_base_f"] = prediction["base_location_f"]
            row[f"{slug}_location_f"] = prediction["location_f"]
            row[f"{slug}_base_abs_error_f"] = prediction["abs_base_error_f"]
            row[f"{slug}_location_abs_error_f"] = prediction["abs_location_error_f"]
            row[f"{slug}_crps_degf"] = prediction["model_crps_degf"]
        paired_rows.append(row)

    comparison_rows: list[dict[str, Any]] = []
    for arm in ("reference", "c1", "c2", "c3"):
        grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for row in paired_rows:
            grouped[row["station"]].append(row)
        for station_name, values in [
            *sorted(grouped.items()),
            ("ALL_POOLED", paired_rows),
        ]:
            location_delta = [
                float(row[f"{arm}_location_abs_error_f"])
                - float(row["c0_location_abs_error_f"])
                for row in values
            ]
            crps_delta = [
                float(row[f"{arm}_crps_degf"]) - float(row["c0_crps_degf"])
                for row in values
            ]
            comparison_rows.append(
                {
                    "arm": arm,
                    "station": station_name,
                    "n": len(values),
                    "location_mae_delta_vs_c0_f": float(np.mean(location_delta)),
                    "crps_delta_vs_c0_degf": float(np.mean(crps_delta)),
                    "location_win_fraction": float(np.mean(np.asarray(location_delta) < 0)),
                    "crps_win_fraction": float(np.mean(np.asarray(crps_delta) < 0)),
                }
            )
        station_values = [
            row for row in comparison_rows if row["arm"] == arm and row["station"] != "ALL_POOLED"
        ]
        comparison_rows.append(
            {
                "arm": arm,
                "station": "ALL_STATION_EQUAL",
                "n": sum(int(row["n"]) for row in station_values),
                "location_mae_delta_vs_c0_f": float(
                    np.mean([row["location_mae_delta_vs_c0_f"] for row in station_values])
                ),
                "crps_delta_vs_c0_degf": float(
                    np.mean([row["crps_delta_vs_c0_degf"] for row in station_values])
                ),
                "location_win_fraction": float(
                    np.mean([row["location_win_fraction"] for row in station_values])
                ),
                "crps_win_fraction": float(
                    np.mean([row["crps_win_fraction"] for row in station_values])
                ),
            }
        )

    output.mkdir(parents=True, exist_ok=True)
    write_csv(output / "summary.csv", summary)
    write_csv(output / "paired_0500_rows.csv", paired_rows)
    write_csv(output / "comparison_to_c0.csv", comparison_rows)
    write_csv(output / "predictions.csv", all_predictions)
    manifest = {
        "schema_version": 1,
        "experiment_id": "intraday_probability_source_ablation_v1",
        "verdict": "PASS_RETROSPECTIVE_ENGINEERING_RUN",
        "arms": list(ARMS),
        "station_count": len(STATION_ZONES),
        "shared_source_rows": len(shared),
        "shared_source_sha256": sha256(shared_path),
        "source_path": str(shared_path),
        "training_policy": {
            "reference_mixed_intraday_v6": "all retained intraday rows on matched dates",
            "c0_c3": "one exact 05:00 row per matched event date",
            "folds": "same matched-date fold schedule across arms",
            "fold_count": 1,
            "fold_rule": "120 train / 30 calibration / 2 embargo / 30 test",
            "gefs": "V6 GEFS fields held fixed in C0-C3",
        },
        "primary_metric": "equal_station_05:00_location_mae_f",
        "crps_note": "existing bounded 40-110F one-degree survival-grid score; not a tail-repaired proper CRPS",
        "outputs": {
            "summary": str(output / "summary.csv"),
            "paired_rows": str(output / "paired_0500_rows.csv"),
            "comparison_to_c0": str(output / "comparison_to_c0.csv"),
            "predictions": str(output / "predictions.csv"),
        },
    }
    (output / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(json.dumps({"verdict": manifest["verdict"], "rows": len(shared), "output": str(output)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
