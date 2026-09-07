"""Build label-blind July-August V2 feature and prediction surface.

Requires PASS native forecast collection plus the pre-July historical alignment
and frozen second-stage model.  Produces C0/H/G/HG locations and innovations,
but deliberately has no label reader and computes no score.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
import json
import math
import os
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
RESEARCH = ROOT / "scripts/research"
if str(RESEARCH) not in sys.path:
    sys.path.insert(0, str(RESEARCH))

import build_intraday_probability_panel_v2 as panel  # noqa: E402
import train_intraday_probability_model_v5_operator_residual as v5  # noqa: E402
import collect_intraday_probability_residual_innovation_v2_forecasts as source  # noqa: E402
import build_intraday_probability_residual_innovation_v2_training as training  # noqa: E402


DEFAULT_CONFIG = ROOT / "configs/intraday_probability_residual_innovation_v2.json"


class FreshSurfaceError(RuntimeError):
    pass


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_csv_gz(path: Path, rows: list[dict[str, Any]], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("wb") as raw:
        with gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as compressed:
            with io.TextIOWrapper(compressed, encoding="utf-8", newline="") as text:
                writer = csv.DictWriter(text, fieldnames=fields, lineterminator="\n")
                writer.writeheader()
                writer.writerows(rows)
    os.replace(temporary, path)


def load_cache(root: Path, key: str, model: str) -> dict[str, Any]:
    path = source.cache_path(root / model, key)
    if not path.is_file():
        raise FreshSurfaceError(f"missing immutable forecast cache record: {key}")
    with gzip.open(path, "rt", encoding="ascii") as handle:
        record = json.load(handle)
    if record.get("status") != "ok" or record.get("request_key") != key:
        raise FreshSurfaceError(f"invalid cache record: {key}")
    return record["payload"]


def load_historical(path: Path) -> list[dict[str, Any]]:
    rows = []
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        for raw in csv.DictReader(handle):
            row: dict[str, Any] = dict(raw)
            for field in (
                "solar_elevation_deg", "aligned_hrrr_obs_error_f", "aligned_gfs_obs_error_f"
            ):
                try:
                    row[field] = float(raw[field])
                except (ValueError, TypeError):
                    row[field] = float("nan")
            rows.append(row)
    return rows


def fresh_expected_bias(
    history: list[dict[str, Any]], row: dict[str, Any], model: str, config: dict[str, Any]
) -> tuple[float, str, int]:
    station = row["station"]
    cap = date.fromisoformat(config["bias_climatology"]["confirmation_history_cap_local_date"])
    lookback = int(config["bias_climatology"]["lookback_calendar_days"])
    min_regime = int(config["bias_climatology"]["minimum_regime_values"])
    min_fallback = int(config["bias_climatology"]["minimum_fallback_values"])
    field = f"aligned_{model}_obs_error_f"
    candidates = []
    for prior in history:
        if prior["station"] != station:
            continue
        prior_day = date.fromisoformat(prior["event_local_date"])
        if prior_day > cap:
            raise FreshSurfaceError("fresh confirmation row entered climatology history")
        delta = (cap - prior_day).days
        value = float(prior[field])
        if 0 <= delta < lookback and math.isfinite(value):
            candidates.append(prior)
    regime_values = [
        float(prior[field]) for prior in candidates
        if prior["solar_regime"] == row["solar_regime"]
    ]
    if len(regime_values) >= min_regime:
        return float(np.mean(regime_values)), "station_model_solar_120d", len(regime_values)
    fallback = [float(prior[field]) for prior in candidates]
    if len(fallback) >= min_fallback:
        return float(np.mean(fallback)), "station_model_120d_fallback", len(fallback)
    return float("nan"), "insufficient_history", len(fallback)


def fixed_c0_models(config: dict[str, Any]) -> dict[str, dict[str, Any]]:
    contract = config["fixed_c0_folds"]
    path = ROOT / contract["path"]
    if sha256(path) != contract["sha256"]:
        raise FreshSurfaceError("fixed C0 fold artifact identity mismatch")
    folds = json.loads(path.read_text(encoding="utf-8"))
    by_station: dict[str, list[dict[str, Any]]] = {}
    for fold in folds:
        by_station.setdefault(fold["station"], []).append(fold)
    output = {}
    for station in config["stations"]:
        selected = max(by_station[station], key=lambda row: int(row["fold_id"]))
        output[station] = {
            "fold_id": int(selected["fold_id"]),
            "model": selected["c0_model"],
            "scale_f": float(selected["c0_scale_f"]),
        }
    return output


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    args = parser.parse_args()
    config = json.loads(args.config.read_text(encoding="utf-8"))
    report_root = ROOT / config["report_root"]
    collection_path = report_root / "FRESH_SOURCE_COLLECTION.json"
    if not collection_path.is_file():
        raise FreshSurfaceError("fresh forecast collection report is absent")
    collection = json.loads(collection_path.read_text(encoding="ascii"))
    if collection.get("verdict") != "PASS" or int(collection.get("failure_count", -1)) != 0:
        raise FreshSurfaceError("fresh forecast collection is not PASS")
    model_path = report_root / "SECOND_STAGE_MODEL.json"
    if not model_path.is_file():
        raise FreshSurfaceError("second-stage model is absent")
    second = json.loads(model_path.read_text(encoding="ascii"))
    if second.get("fresh_confirmation_labels_read") is not False:
        raise FreshSurfaceError("second-stage model scope changed")
    hist_contract = second["historical_alignment_surface"]
    hist_path = ROOT / hist_contract["path"]
    if sha256(hist_path) != hist_contract["sha256"]:
        raise FreshSurfaceError("historical alignment surface identity mismatch")
    history = load_historical(hist_path)
    c0 = fixed_c0_models(config)

    states = {station: source.load_observation_state(config, station) for station in config["stations"]}
    planned = source.plan(config, states)
    cache_root = ROOT / config["fresh_source_root"] / "native_forecast_cache"
    request_lookup = {}
    for key, req in planned["requests"].items():
        request_lookup[(req["kind"], source.utc_text(req["cycle"]), req.get("hour"), req.get("member", ""))] = key

    def hrrr_payload(cycle: str, hour: int) -> dict[str, Any]:
        key = request_lookup[("hrrr", cycle, hour, "")]
        return load_cache(cache_root, key, "hrrr")

    def gfs_payload(cycle: str, hour: int) -> dict[str, Any]:
        key = request_lookup[("gfs", cycle, hour, "")]
        return load_cache(cache_root, key, "gfs")

    def gefs_payload(cycle: str, member: str, hour: int) -> dict[str, Any]:
        key = request_lookup[("gefs", cycle, hour, member)]
        return load_cache(cache_root, key, "gefs")

    beta_h = float(second["primary"]["beta"])
    beta_g = float(second["secondary_gfs"]["beta"])
    beta_hg = [float(value) for value in second["secondary_hg"]["betas"]]
    cap = float(config["second_stage"]["incremental_correction_cap_f"])
    max_minutes = float(config["time_alignment"]["maximum_bracket_distance_minutes"])
    rows = []

    for planned_row in planned["rows"]:
        station = planned_row["station"]
        decision = source.parse_utc(planned_row["decision_time_utc"])
        observed = source.parse_utc(planned_row["observation_time_utc"])
        hc, gc, ec = planned_row["hrrr_cycle_utc"], planned_row["gfs_cycle_utc"], planned_row["gefs_cycle_utc"]

        h_values = [
            float(hrrr_payload(hc, hour)["values"]["temperature_2m"][station])
            for hour in planned_row["hrrr_future_hours"]
        ]
        g_values = [
            float(gfs_payload(gc, hour)["values"][station])
            for hour in planned_row["gfs_parent_hours"]
        ]
        if not h_values or not g_values:
            continue
        hrrr_max = max(h_values)
        gfs_max = max(g_values)

        per_member_max = []
        for member in ["c00", *[f"p{i:02d}" for i in range(1, 31)]]:
            values = [
                float(gefs_payload(ec, member, hour)["values"][station])
                for hour in planned_row["gefs_future_hours"]
            ]
            if values:
                per_member_max.append(max(values))
        if len(per_member_max) != 31:
            continue
        gefs_mean = float(np.mean(per_member_max))
        gefs_std = float(np.std(per_member_max, ddof=0))

        supp = hrrr_payload(hc, 1)["values"]
        dew = float(supp["dewpoint_2m"][station])
        u = float(supp["u_wind_10m"][station])
        v = float(supp["v_wind_10m"][station])
        cloud = float(supp["total_cloud_cover"][station])

        current = float(planned_row["observation_temp_f"])
        maximum = float(planned_row["max_temp_so_far_f"])
        remaining = [hrrr_max, gfs_max, gefs_mean]
        consensus = float(np.mean(remaining))
        disagreement = float(np.std(remaining, ddof=0))
        solar = float(panel._solar_elevation(
            float((json.loads((ROOT / "configs/geographic_rich_native_transfer_v1.json").read_text()))["stations"][station]["lat"]),
            float((json.loads((ROOT / "configs/geographic_rich_native_transfer_v1.json").read_text()))["stations"][station]["lon"]),
            decision,
        ))

        def aligned(model: str, cycle_text: str, hours: list[int]) -> tuple[float, float]:
            if not hours:
                return float("nan"), float("nan")
            if len(hours) == 1:
                low = high = hours[0]
            else:
                low, high = min(hours), max(hours)
            cycle = source.parse_utc(cycle_text)
            if model == "hrrr":
                lv = float(hrrr_payload(cycle_text, low)["values"]["temperature_2m"][station])
                hv = float(hrrr_payload(cycle_text, high)["values"]["temperature_2m"][station])
            else:
                lv = float(gfs_payload(cycle_text, low)["values"][station])
                hv = float(gfs_payload(cycle_text, high)["values"][station])
            model_at_obs = training.interpolate(observed, cycle, low, high, lv, hv, max_minutes)
            error = current - model_at_obs if math.isfinite(model_at_obs) else float("nan")
            return model_at_obs, error

        h_model, h_error = aligned("hrrr", hc, planned_row["hrrr_alignment_hours"])
        g_model, g_error = aligned("gfs", gc, planned_row["gfs_alignment_hours"])
        fresh_row: dict[str, Any] = {
            "station": station,
            "event_local_date": planned_row["event_local_date"],
            "decision_time_utc": planned_row["decision_time_utc"],
            "observation_time_utc": planned_row["observation_time_utc"],
            "current_temp_f": current,
            "max_temp_so_far_f": maximum,
            "mins_since_max_temp": float(planned_row["mins_since_max_temp"]),
            "near_max_count_1f": float(planned_row["near_max_count_1f"]),
            "near_max_duration_mins": float(planned_row["near_max_count_1f"]),
            "temp_slope_30m": planned_row["temp_slope_30m"],
            "temp_slope_60m": planned_row["temp_slope_60m"],
            "current_minus_max_f": current - maximum,
            "hrrr_remaining_max_f": hrrr_max,
            "gfs_remaining_max_f": gfs_max,
            "gefs_mean_max_f": gefs_mean,
            "gefs_std_max_f": gefs_std,
            "hrrr_supp_dewpoint_f": dew,
            "hrrr_supp_u_wind_ms": u,
            "hrrr_supp_v_wind_ms": v,
            "hrrr_supp_cloud_pct": cloud,
            "model_disagreement_std_f": disagreement,
            "consensus_remaining_max_f": consensus,
            "solar_elevation_deg": solar,
            "is_missing_hrrr": 0,
            "is_missing_hrrr_supp": 0,
            "is_missing_gfs": 0,
            "is_missing_gefs": 0,
            "aligned_hrrr_model_temp_f": h_model,
            "aligned_hrrr_obs_error_f": h_error,
            "aligned_gfs_model_temp_f": g_model,
            "aligned_gfs_obs_error_f": g_error,
            "hrrr_cycle_utc": hc,
            "gfs_cycle_utc": gc,
            "gefs_cycle_utc": ec,
            "source_product": planned_row["source_product"],
            "source_artifact_sha256": planned_row["source_artifact_sha256"],
        }
        fresh_row["solar_regime"] = training.solar_regime(config, solar)
        for model in ("hrrr", "gfs"):
            bias, method, n = fresh_expected_bias(history, fresh_row, model, config)
            raw_error = float(fresh_row[f"aligned_{model}_obs_error_f"])
            fresh_row[f"expected_{model}_bias_f"] = bias
            fresh_row[f"expected_{model}_bias_method"] = method
            fresh_row[f"expected_{model}_bias_n"] = n
            fresh_row[f"{model}_innovation_f"] = raw_error - bias if math.isfinite(raw_error) and math.isfinite(bias) else float("nan")

        raw_for_v5 = {
            key: ("" if value is None else str(value))
            for key, value in fresh_row.items()
        }
        features = np.asarray([v5.feature_values(raw_for_v5, config["stations"][station])], dtype=float)
        fixed = c0[station]
        correction = float(np.clip(v5.predict_ridge(features, fixed["model"])[0], -8.0, 8.0))
        base = max(consensus, maximum)
        c0_location = max(maximum, base + correction)
        h_innov = float(fresh_row["hrrr_innovation_f"])
        g_innov = float(fresh_row["gfs_innovation_f"])
        delta_h = float(np.clip(beta_h * h_innov, -cap, cap)) if math.isfinite(h_innov) else 0.0
        delta_g = float(np.clip(beta_g * g_innov, -cap, cap)) if math.isfinite(g_innov) else 0.0
        if math.isfinite(h_innov) and math.isfinite(g_innov):
            delta_hg = float(np.clip(beta_hg[0] * h_innov + beta_hg[1] * g_innov, -cap, cap))
        elif math.isfinite(h_innov):
            delta_hg = delta_h
        elif math.isfinite(g_innov):
            delta_hg = delta_g
        else:
            delta_hg = 0.0
        fresh_row.update({
            "fixed_c0_fold_id": fixed["fold_id"],
            "operator_base_location_f": base,
            "c0_residual_correction_f": correction,
            "c0_location_f": c0_location,
            "c0_scale_f": fixed["scale_f"],
            "h_delta_f": delta_h,
            "h_location_f": max(maximum, c0_location + delta_h),
            "g_delta_f": delta_g,
            "g_location_f": max(maximum, c0_location + delta_g),
            "hg_delta_f": delta_hg,
            "hg_location_f": max(maximum, c0_location + delta_hg),
        })
        rows.append(fresh_row)

    rows.sort(key=lambda row: (row["station"], row["event_local_date"]))
    if not rows:
        raise FreshSurfaceError("fresh label-blind surface is empty")
    fields = list(rows[0].keys())
    if any(list(row.keys()) != fields for row in rows):
        raise FreshSurfaceError("fresh row schema changed within build")
    output = ROOT / config["fresh_feature_root"] / "fresh_label_blind_predictions_2026-07_2026-08.csv.gz"
    write_csv_gz(output, rows, fields)
    manifest = {
        "schema_version": 1,
        "experiment_id": config["experiment_id"],
        "verdict": "PASS",
        "fresh_labels_read": False,
        "row_count": len(rows),
        "station_row_counts": {
            station: sum(row["station"] == station for row in rows)
            for station in sorted(config["stations"])
        },
        "fixed_c0_folds_sha256": config["fixed_c0_folds"]["sha256"],
        "second_stage_model_sha256": sha256(model_path),
        "fresh_source_collection_sha256": sha256(collection_path),
        "output": {
            "path": output.relative_to(ROOT).as_posix(),
            "bytes": output.stat().st_size,
            "sha256": sha256(output),
        },
    }
    manifest_path = report_root / "FRESH_LABEL_BLIND_SURFACE.json"
    manifest_path.write_text(json.dumps(manifest, sort_keys=True, separators=(",", ":")) + "\n", encoding="ascii")
    print(json.dumps(manifest, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
