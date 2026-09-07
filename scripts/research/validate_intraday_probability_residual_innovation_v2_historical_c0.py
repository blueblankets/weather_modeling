"""Pre-label historical reproduction audit for residual-innovation V2 C0.

Selects the latest three source-complete exact-05 Page-2 rows per station using
only source completeness/date (never error or score), reconstructs the weather
surface through the same native NOAA HRRR/GFS/GEFS path used for the fresh
block, and compares the complete V5 raw/21-feature/C0 surface to the frozen
historical training views.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import math
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
RESEARCH = ROOT / "scripts/research"
if str(RESEARCH) not in sys.path:
    sys.path.insert(0, str(RESEARCH))

import build_intraday_probability_panel_v2 as panel  # noqa: E402
import train_intraday_probability_model_v5_operator_residual as v5  # noqa: E402
import collect_intraday_probability_residual_innovation_v2_forecasts as source  # noqa: E402
import build_intraday_probability_residual_innovation_v2_fresh_surface as fresh  # noqa: E402


DEFAULT_CONFIG = ROOT / "configs/intraday_probability_residual_innovation_v2.json"
OLD_EXPERIMENT_CONFIG = ROOT / "configs/intraday_probability_current_run_residual_augmentation_v1.json"
HRRR_CONFIG = ROOT / "configs/hrrr_zarr_every_cycle_v1.json"
GFS_CONFIG = ROOT / "configs/gfs_gdex_every_cycle_v1.json"
GEFS_CONFIG = ROOT / "configs/gefs_operational_every_cycle_v1.json"
GRID_MAP = ROOT / "configs/hrrr_zarr_grid_map_v1.json"
STATION_CATALOG = ROOT / "configs/geographic_rich_native_transfer_v1.json"


class HistoricalC0AuditError(RuntimeError):
    pass


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def num(row: dict[str, Any], field: str) -> float:
    raw = row.get(field, "")
    try:
        value = float(raw)
    except (ValueError, TypeError):
        return float("nan")
    return value if math.isfinite(value) else float("nan")


def canonical_sample(config: dict[str, Any]) -> dict[str, list[dict[str, str]]]:
    package_contract = config["historical_residual_training_package"]
    package_path = ROOT / package_contract["path"]
    if sha256(package_path) != package_contract["sha256"]:
        raise HistoricalC0AuditError("historical training package identity mismatch")
    package = json.loads(package_path.read_text(encoding="utf-8"))
    n = int(config["historical_c0_reproduction_audit"]["sample_dates_per_station"])
    output = {}
    required_numeric = [
        "consensus_remaining_max_f", "hrrr_remaining_max_f", "gfs_remaining_max_f",
        "gefs_mean_max_f", "gefs_std_max_f", "max_temp_so_far_f", "current_temp_f",
        "mins_since_max_temp", "current_minus_max_f", "near_max_count_1f",
        "near_max_duration_mins", "temp_slope_30m", "temp_slope_60m",
        "hrrr_supp_dewpoint_f", "hrrr_supp_u_wind_ms", "hrrr_supp_v_wind_ms",
        "hrrr_supp_cloud_pct", "model_disagreement_std_f", "solar_elevation_deg",
    ]
    for station, timezone_name in sorted(config["stations"].items()):
        entry = package["stations"][station]
        path = ROOT / entry["view_path"]
        if sha256(path) != entry["view_sha256"]:
            raise HistoricalC0AuditError(f"{station} historical training view identity mismatch")
        tz = ZoneInfo(timezone_name)
        candidates = []
        with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                decision = v5.parse_utc(row["decision_time_utc"])
                local = decision.astimezone(tz)
                if (local.hour, local.minute, local.second, local.microsecond) != (5, 0, 0, 0):
                    continue
                if row.get("current_observation_source_product") != "page2":
                    continue
                if any(num(row, flag) != 0.0 for flag in (
                    "is_missing_hrrr", "is_missing_hrrr_supp", "is_missing_gfs", "is_missing_gefs"
                )):
                    continue
                if not all(math.isfinite(num(row, field)) for field in required_numeric):
                    continue
                candidates.append(dict(row))
        if len(candidates) < n:
            raise HistoricalC0AuditError(f"{station} lacks {n} source-complete audit rows")
        output[station] = candidates[-n:]
    return output


def observation_rebuild(
    old_config: dict[str, Any], station: str, rows: list[dict[str, str]]
) -> dict[str, dict[str, float]]:
    contract = old_config["stations"][station]
    panel_config_path = ROOT / contract["derived_panel_config_path"]
    if sha256(panel_config_path) != contract["derived_panel_config_sha256"]:
        raise HistoricalC0AuditError(f"{station} old panel config identity mismatch")
    panel_config = json.loads(panel_config_path.read_text(encoding="utf-8"))
    obs_contract = panel_config["inputs"]["observations"]
    obs_path = ROOT / obs_contract["path"]
    if sha256(obs_path) != obs_contract["sha256"]:
        raise HistoricalC0AuditError(f"{station} old observation source identity mismatch")
    dates = {row["event_local_date"] for row in rows}
    by_date, _ = panel.load_observations(obs_path, panel_config, dates)
    result = {}
    for canonical in rows:
        day = canonical["event_local_date"]
        decision = v5.parse_utc(canonical["decision_time_utc"])
        day_start, _ = panel.event_day_bounds(day, panel_config["timezone"])
        available = [
            row for row in by_date.get(day, [])
            if day_start <= row["_observed"] <= decision and row["_available"] <= decision
        ]
        accepted, rejected = panel.apply_observation_quality_policy(
            available, panel_config.get("observation_quality_policy")
        )
        fresh_rows = [
            row for row in accepted
            if (decision - row["_observed"]).total_seconds() / 3600.0
            <= float(panel_config["max_staleness_hours"]["asos"])
        ]
        if not fresh_rows:
            raise HistoricalC0AuditError(f"{station}/{day} audit observation unexpectedly absent")
        current = fresh_rows[-1]
        pairs = [(row["_observed"], row["_value"]) for row in accepted]
        maximum = max(value for _, value in pairs)
        max_time = max(ts for ts, value in pairs if value == maximum)
        result[day] = {
            "current_temp_f": float(current["_value"]),
            "max_temp_so_far_f": float(maximum),
            "mins_since_max_temp": (decision - max_time).total_seconds() / 60.0,
            "current_minus_max_f": float(current["_value"]) - float(maximum),
            "near_max_count_1f": float(sum(abs(value - maximum) <= 1.0 for _, value in pairs)),
            "near_max_duration_mins": float(sum(abs(value - maximum) <= 1.0 for _, value in pairs)),
            "temp_slope_30m": panel._slope(pairs, decision, 1800),
            "temp_slope_60m": panel._slope(pairs, decision, 3600),
            "observation_qc_excluded_count": float(len(rejected)),
        }
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--workers", type=int, default=8)
    args = parser.parse_args()
    config = json.loads(args.config.read_text(encoding="utf-8"))
    old_contract = config["historical_residual_experiment_config"]
    if old_contract["path"] != OLD_EXPERIMENT_CONFIG.relative_to(ROOT).as_posix():
        raise HistoricalC0AuditError("historical residual experiment config path changed")
    if sha256(OLD_EXPERIMENT_CONFIG) != old_contract["sha256"]:
        raise HistoricalC0AuditError("historical residual experiment config identity mismatch")
    old_config = json.loads(OLD_EXPERIMENT_CONFIG.read_text(encoding="utf-8"))
    sample = canonical_sample(config)
    obs_state = {station: observation_rebuild(old_config, station, rows) for station, rows in sample.items()}

    station_doc = json.loads(STATION_CATALOG.read_text(encoding="utf-8"))["stations"]
    stations = {station: station_doc[station] for station in config["stations"]}
    full_grid = json.loads(GRID_MAP.read_text(encoding="utf-8"))
    grid = dict(full_grid)
    grid["stations"] = {station: full_grid["stations"][station] for station in config["stations"]}
    hcfg = json.loads(HRRR_CONFIG.read_text(encoding="utf-8"))
    gcfg = json.loads(GFS_CONFIG.read_text(encoding="utf-8"))
    ecfg = json.loads(GEFS_CONFIG.read_text(encoding="utf-8"))
    ecfg["history_end_utc"] = "2026-12-31T18:00:00Z"
    ecfg["generations"][-1]["end_utc"] = "2026-12-31T18:00:00Z"
    cache_root = ROOT / config["fresh_source_root"] / "historical_c0_audit_cache"
    requests: dict[str, dict[str, Any]] = {}
    plans: dict[tuple[str, str], dict[str, Any]] = {}

    for station, rows in sample.items():
        timezone_name = config["stations"][station]
        for canonical in rows:
            day = canonical["event_local_date"]
            decision = v5.parse_utc(canonical["decision_time_utc"])
            _, day_end = panel.event_day_bounds(day, timezone_name)
            hc = source.selected_cycle(decision, int(config["availability_delay_minutes"]["hrrr"]), 1)
            gc = source.selected_cycle(decision, int(config["availability_delay_minutes"]["gfs"]), 6)
            ec = source.selected_cycle(decision, int(config["availability_delay_minutes"]["gefs"]), 6)
            if canonical["hrrr_selected_cycle_utc"] != source.utc_text(hc):
                raise HistoricalC0AuditError(f"{station}/{day} derived HRRR cycle differs from frozen")
            if canonical["gfs_selected_cycle_utc"] != source.utc_text(gc):
                raise HistoricalC0AuditError(f"{station}/{day} derived GFS cycle differs from frozen")
            h_hours = [hour for hour in range(1, 20) if decision < hc + timedelta(hours=hour) < day_end]
            if hc.hour not in {0, 6, 12, 18}:
                h_hours = [hour for hour in h_hours if hour <= 18]
            g_hours = [hour for hour in range(0, 49, 3) if decision < gc + timedelta(hours=hour) < day_end]
            e_hours = [hour for hour in range(0, 49, 3) if decision < ec + timedelta(hours=hour) < day_end]
            for hour in sorted(set(h_hours) | {1}):
                variables = ["temperature_2m"]
                if hour == 1:
                    variables += ["dewpoint_2m", "u_wind_10m", "v_wind_10m", "total_cloud_cover"]
                key = f"hrrr|{source.utc_text(hc)}|{hour}|{','.join(variables)}"
                requests[key] = {"kind": "hrrr", "cycle": hc, "hour": hour, "variables": variables}
            for hour in g_hours:
                key = f"gfs|{source.utc_text(gc)}|{hour}"
                requests[key] = {"kind": "gfs", "cycle": gc, "hour": hour}
            for member in ["c00", *[f"p{i:02d}" for i in range(1, 31)]]:
                for hour in e_hours:
                    key = f"gefs|{source.utc_text(ec)}|{member}|{hour}"
                    requests[key] = {"kind": "gefs", "cycle": ec, "hour": hour, "member": member}
            plans[(station, day)] = {
                "hrrr_cycle": source.utc_text(hc), "gfs_cycle": source.utc_text(gc),
                "gefs_cycle": source.utc_text(ec), "hrrr_hours": h_hours,
                "gfs_hours": g_hours, "gefs_hours": e_hours,
            }

    def collect_one(item: tuple[str, dict[str, Any]]) -> str:
        key, req = item
        if req["kind"] == "hrrr":
            fn = lambda: source.hrrr_request(hcfg, grid, req["cycle"], req["hour"], req["variables"])
        elif req["kind"] == "gfs":
            fn = lambda: source.gfs_request(gcfg, stations, req["cycle"], req["hour"])
        else:
            fn = lambda: source.gefs_request(ecfg, stations, req["cycle"], req["member"], req["hour"])
        source.cache_get_or_fetch(cache_root / req["kind"], key, fn)
        return key

    failures = []
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as executor:
        futures = {executor.submit(collect_one, item): item[0] for item in requests.items()}
        completed = 0
        for future in as_completed(futures):
            try:
                future.result()
            except Exception as exc:
                failures.append({"request_key": futures[future], "error": f"{type(exc).__name__}:{exc}"})
            completed += 1
            if completed == 1 or completed % 250 == 0:
                print(json.dumps({"audit_requests_completed": completed, "total": len(requests), "failures": len(failures)}), flush=True)
    if failures:
        raise HistoricalC0AuditError(f"historical C0 audit source failures: {failures[:5]}")

    def load(key: str, kind: str) -> dict[str, Any]:
        path = source.cache_path(cache_root / kind, key)
        with gzip.open(path, "rt", encoding="ascii") as handle:
            return json.load(handle)["payload"]

    fixed_models = fresh.fixed_c0_models(config)
    raw_fields = [
        "consensus_remaining_max_f", "hrrr_remaining_max_f", "gfs_remaining_max_f",
        "gefs_mean_max_f", "gefs_std_max_f", "max_temp_so_far_f", "current_temp_f",
        "mins_since_max_temp", "current_minus_max_f", "near_max_count_1f",
        "near_max_duration_mins", "temp_slope_30m", "temp_slope_60m",
        "hrrr_supp_dewpoint_f", "hrrr_supp_u_wind_ms", "hrrr_supp_v_wind_ms",
        "hrrr_supp_cloud_pct", "model_disagreement_std_f", "solar_elevation_deg",
        "is_missing_hrrr", "is_missing_hrrr_supp", "is_missing_gfs", "is_missing_gefs",
    ]
    audit_rows = []
    max_raw_diff = 0.0
    max_feature_diff = 0.0
    max_location_diff = 0.0
    for station, canonical_rows in sample.items():
        for canonical in canonical_rows:
            day = canonical["event_local_date"]
            plan = plans[(station, day)]
            hvals = [
                float(load(f"hrrr|{plan['hrrr_cycle']}|{hour}|temperature_2m", "hrrr")["values"]["temperature_2m"][station])
                for hour in plan["hrrr_hours"]
            ]
            gvals = [
                float(load(f"gfs|{plan['gfs_cycle']}|{hour}", "gfs")["values"][station])
                for hour in plan["gfs_hours"]
            ]
            member_max = []
            for member in ["c00", *[f"p{i:02d}" for i in range(1, 31)]]:
                vals = [
                    float(load(f"gefs|{plan['gefs_cycle']}|{member}|{hour}", "gefs")["values"][station])
                    for hour in plan["gefs_hours"]
                ]
                member_max.append(max(vals))
            hrrr_max, gfs_max = max(hvals), max(gvals)
            gefs_mean, gefs_std = float(np.mean(member_max)), float(np.std(member_max, ddof=0))
            supp = load(f"hrrr|{plan['hrrr_cycle']}|1|temperature_2m,dewpoint_2m,u_wind_10m,v_wind_10m,total_cloud_cover", "hrrr")["values"]
            obs = obs_state[station][day]
            remaining = [hrrr_max, gfs_max, gefs_mean]
            decision = v5.parse_utc(canonical["decision_time_utc"])
            rebuilt: dict[str, Any] = {
                **obs,
                "hrrr_remaining_max_f": hrrr_max,
                "gfs_remaining_max_f": gfs_max,
                "gefs_mean_max_f": gefs_mean,
                "gefs_std_max_f": gefs_std,
                "hrrr_supp_dewpoint_f": float(supp["dewpoint_2m"][station]),
                "hrrr_supp_u_wind_ms": float(supp["u_wind_10m"][station]),
                "hrrr_supp_v_wind_ms": float(supp["v_wind_10m"][station]),
                "hrrr_supp_cloud_pct": float(supp["total_cloud_cover"][station]),
                "model_disagreement_std_f": float(np.std(remaining, ddof=0)),
                "consensus_remaining_max_f": float(np.mean(remaining)),
                "solar_elevation_deg": float(panel._solar_elevation(
                    float(station_doc[station]["lat"]), float(station_doc[station]["lon"]), decision
                )),
                "is_missing_hrrr": 0.0, "is_missing_hrrr_supp": 0.0,
                "is_missing_gfs": 0.0, "is_missing_gefs": 0.0,
                "decision_time_utc": canonical["decision_time_utc"],
            }
            raw_diffs = {
                field: abs(float(rebuilt[field]) - num(canonical, field))
                for field in raw_fields
                if math.isfinite(float(rebuilt[field])) and math.isfinite(num(canonical, field))
            }
            row_max_raw = max(raw_diffs.values())
            canonical_features = np.asarray(v5.feature_values(canonical, config["stations"][station]), dtype=float)
            rebuilt_text = {key: ("" if value is None else str(value)) for key, value in rebuilt.items()}
            rebuilt_features = np.asarray(v5.feature_values(rebuilt_text, config["stations"][station]), dtype=float)
            finite = np.isfinite(canonical_features) & np.isfinite(rebuilt_features)
            feature_diff = float(np.max(np.abs(canonical_features[finite] - rebuilt_features[finite])))
            fixed = fixed_models[station]
            c_corr = float(np.clip(v5.predict_ridge(canonical_features[None, :], fixed["model"])[0], -8.0, 8.0))
            r_corr = float(np.clip(v5.predict_ridge(rebuilt_features[None, :], fixed["model"])[0], -8.0, 8.0))
            c_base = max(num(canonical, "consensus_remaining_max_f"), num(canonical, "max_temp_so_far_f"))
            r_base = max(float(rebuilt["consensus_remaining_max_f"]), float(rebuilt["max_temp_so_far_f"]))
            c_loc = max(num(canonical, "max_temp_so_far_f"), c_base + c_corr)
            r_loc = max(float(rebuilt["max_temp_so_far_f"]), r_base + r_corr)
            location_diff = abs(c_loc - r_loc)
            max_raw_diff = max(max_raw_diff, row_max_raw)
            max_feature_diff = max(max_feature_diff, feature_diff)
            max_location_diff = max(max_location_diff, location_diff)
            audit_rows.append({
                "station": station, "event_local_date": day,
                "max_raw_feature_abs_difference": row_max_raw,
                "max_v5_feature_abs_difference": feature_diff,
                "fixed_c0_location_abs_difference_f": location_diff,
                "raw_feature_differences": raw_diffs,
            })

    rule = config["historical_c0_reproduction_audit"]
    verdict = (
        "PASS" if max_raw_diff <= float(rule["maximum_other_numeric_feature_difference"])
        and max_feature_diff <= float(rule["maximum_other_numeric_feature_difference"])
        and max_location_diff <= float(rule["maximum_c0_location_difference_f"])
        else "FAIL"
    )
    report = {
        "schema_version": 1,
        "experiment_id": config["experiment_id"],
        "verdict": verdict,
        "fresh_labels_read": False,
        "historical_residual_experiment_config_sha256": sha256(OLD_EXPERIMENT_CONFIG),
        "historical_training_package_sha256": sha256(
            ROOT / config["historical_residual_training_package"]["path"]
        ),
        "selection": rule["selection"],
        "sample_rows": len(audit_rows),
        "sample_dates_per_station": int(rule["sample_dates_per_station"]),
        "max_raw_feature_abs_difference": max_raw_diff,
        "max_v5_feature_abs_difference": max_feature_diff,
        "max_fixed_c0_location_abs_difference_f": max_location_diff,
        "rows": audit_rows,
    }
    output = ROOT / config["report_root"] / "HISTORICAL_C0_REPRODUCTION.json"
    output.write_text(json.dumps(report, sort_keys=True, separators=(",", ":")) + "\n", encoding="ascii")
    print(json.dumps({key: report[key] for key in (
        "verdict", "sample_rows", "max_raw_feature_abs_difference",
        "max_v5_feature_abs_difference", "max_fixed_c0_location_abs_difference_f"
    )}, indent=2))
    return 0 if verdict == "PASS" else 2


if __name__ == "__main__":
    raise SystemExit(main())
