"""Canonical Source Adapter V4.

Normalizes raw canonical weather forecasts, observations, and settlement labels
for a real, bounded KLAX integration sample (June 15-19, 2026 America/Los_Angeles).

Fixes V3 defects:
- Uses payload forecast_hours instead of enumerate()
- Uses exact KLAX local-event UTC window
- Model-specific grid identity (not shared HRRR hash)
- Explicit availability certification fields
- Rejects naive timestamps
- ZoneInfo for timezone conversion
"""

import argparse
import csv
import gzip
import hashlib
import io
import json
import math
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "scripts/research"))

DEFAULT_CONFIG_PATH = ROOT / "configs/intraday_probability_source_adapter_v4.json"
LA_TZ = ZoneInfo("America/Los_Angeles")


def canonical_json_bytes(val):
    return (
        json.dumps(val, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
        + "\n"
    ).encode("ascii")


def object_sha256(val):
    return hashlib.sha256(canonical_json_bytes(val)).hexdigest()


def raw_file_sha256(path: Path) -> str:
    if not path.is_file():
        return ""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
    return h.hexdigest()


def parse_iso_utc_strict(ts_str: str) -> datetime:
    """Parse ISO 8601 UTC timestamp. Rejects naive timestamps."""
    if not ts_str or not isinstance(ts_str, str):
        raise ValueError(f"Invalid timestamp: {ts_str!r}")
    ts_str = ts_str.strip()
    if ts_str.endswith("Z"):
        ts_str = ts_str[:-1] + "+00:00"
    dt = datetime.fromisoformat(ts_str)
    if dt.tzinfo is None:
        raise ValueError(f"Naive timestamp rejected: {ts_str!r}")
    return dt.astimezone(timezone.utc)


def make_grid_identity_gfs(raw_data: dict) -> str:
    """Construct GFS model-specific grid identity from raw metadata."""
    identity = {
        "model_key": raw_data.get("model_key", ""),
        "config_canonical_sha256": raw_data.get("config_canonical_sha256", ""),
        "station_catalog_canonical_sha256": raw_data.get(
            "station_catalog_canonical_sha256", ""
        ),
    }
    canon = json.dumps(identity, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canon.encode("ascii")).hexdigest()


def make_grid_identity_gefs(raw_data: dict) -> str:
    """Construct GEFS model-specific grid identity from raw metadata."""
    identity = {
        "model_key": raw_data.get("model_key", ""),
        "config_canonical_sha256": raw_data.get("config_canonical_sha256", ""),
        "station_catalog_canonical_sha256": raw_data.get(
            "station_catalog_canonical_sha256", ""
        ),
    }
    canon = json.dumps(identity, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canon.encode("ascii")).hexdigest()


# ── HRRR temperature ────────────────────────────────────────────────────

def process_hrrr_v1(raw_cache_dir, station, config):
    records, sources = [], []
    cfg_src = config["sources"]["hrrr_v1"]
    col_id = cfg_src["collection_id"]
    delay_mins = float(cfg_src["publication_delay_minutes"])
    hrrr_dir = raw_cache_dir / "hrrr_v1"
    if not hrrr_dir.is_dir():
        return [], []

    for gz_path in sorted(hrrr_dir.glob("*.json.gz")):
        rel_path = str(gz_path.resolve().relative_to(ROOT.resolve())).replace("\\", "/")
        sha256_val = raw_file_sha256(gz_path)
        sources.append({
            "collection_id": col_id,
            "source_artifact_path": rel_path,
            "source_artifact_sha256": sha256_val,
        })
        try:
            with gzip.open(gz_path, "rt", encoding="utf-8") as f:
                data = json.load(f)
        except Exception as e:
            print(f"Warning: Failed to read {gz_path}: {e}")
            continue

        cycle_str = data.get("model_cycle_utc")
        if not cycle_str:
            continue
        cycle_dt = parse_iso_utc_strict(cycle_str)

        # Read explicit forecast_hours and valid_times from payload
        payload_fh = data.get("forecast_hours", [])
        payload_vt = data.get("forecast_valid_times_utc", [])

        st_recs = [s for s in data.get("stations", []) if s.get("station") == station]
        if not st_recs:
            continue
        st_obj = st_recs[0]
        temps = st_obj.get("temperature_2m_f", [])

        # Require consistent lengths
        if len(payload_fh) != len(temps):
            print(f"Warning: forecast_hours length {len(payload_fh)} != temps length {len(temps)} for {cycle_str}")
            continue
        if payload_vt and len(payload_vt) != len(payload_fh):
            print(f"Warning: valid_times length {len(payload_vt)} != forecast_hours length {len(payload_fh)} for {cycle_str}")
            continue

        grid_hash = data.get("grid_map_canonical_sha256", "")
        grid_y = str(st_obj.get("grid_y", ""))
        grid_x = str(st_obj.get("grid_x", ""))
        grid_lat = str(st_obj.get("grid_lat", ""))
        grid_lon = str(st_obj.get("grid_lon", ""))
        config_hash = data.get("config_canonical_sha256", "")
        collector_hash = data.get("collector_sha256", "")
        assumed_avail_dt = cycle_dt + timedelta(minutes=delay_mins)
        assumed_avail_str = assumed_avail_dt.strftime("%Y-%m-%dT%H:%M:%SZ")

        for i, f_hour in enumerate(payload_fh):
            temp_f = temps[i]
            if temp_f is None or not math.isfinite(float(temp_f)):
                continue
            valid_dt = cycle_dt + timedelta(hours=int(f_hour))
            valid_str = valid_dt.strftime("%Y-%m-%dT%H:%M:%SZ")

            if payload_vt:
                expected_vt = parse_iso_utc_strict(payload_vt[i])
                if abs((valid_dt - expected_vt).total_seconds()) > 1.0:
                    raise ValueError(
                        f"HRRR valid-time mismatch for {cycle_str} f{f_hour}: "
                        f"computed={valid_str}, payload={payload_vt[i]}"
                    )

            records.append({
                "model": "hrrr",
                "station": station,
                "cycle_utc": cycle_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "forecast_hour": int(f_hour),
                "valid_time_utc": valid_str,
                "variable": "temperature_2m",
                "member": "",
                "value": round(float(temp_f), 2),
                "unit": "degF",
                "source_grid_identity_sha256": grid_hash,
                "grid_identity_basis": "hrrr_grid_map",
                "grid_x": grid_x,
                "grid_y": grid_y,
                "grid_lat": grid_lat,
                "grid_lon": grid_lon,
                "source_config_canonical_sha256": config_hash,
                "availability_certified": "false",
                "availability_method": "configured_delay_assumption",
                "assumed_available_at_utc": assumed_avail_str,
                "certified_available_at_utc": "",
                "assumed_delay_minutes": str(int(delay_mins)),
                "source_collection_id": col_id,
                "source_artifact_path": rel_path,
                "source_artifact_sha256": sha256_val,
                "collector_sha256": collector_hash,
            })
    return records, sources


# ── HRRR supplemental ────────────────────────────────────────────────────

def process_hrrr_supp_v1(raw_cache_dir, station, config):
    records, sources = [], []
    cfg_src = config["sources"]["hrrr_supp_v1"]
    col_id = cfg_src["collection_id"]
    delay_mins = float(cfg_src["publication_delay_minutes"])
    var_mapping = cfg_src["variable_mapping"]

    supp_dir = raw_cache_dir / "hrrr_supp_v1" / "runs"
    if not supp_dir.is_dir():
        # Also check flat layout
        supp_dir = raw_cache_dir / "hrrr_supp_v1"
    if not supp_dir.is_dir():
        return [], []

    for gz_path in sorted(supp_dir.rglob("*.json.gz")):
        rel_path = str(gz_path.resolve().relative_to(ROOT.resolve())).replace("\\", "/")
        sha256_val = raw_file_sha256(gz_path)
        sources.append({
            "collection_id": col_id,
            "source_artifact_path": rel_path,
            "source_artifact_sha256": sha256_val,
        })
        try:
            with gzip.open(gz_path, "rt", encoding="utf-8") as f:
                data = json.load(f)
        except Exception as e:
            print(f"Warning: Failed to read {gz_path}: {e}")
            continue

        cycle_str = data.get("model_cycle_utc")
        if not cycle_str:
            continue
        cycle_dt = parse_iso_utc_strict(cycle_str)

        payload_fh = data.get("forecast_hours", [])
        payload_vt = data.get("forecast_valid_times_utc", [])
        if payload_vt and len(payload_vt) != len(payload_fh):
            raise ValueError(
                f"HRRR supplemental valid-time length mismatch for {cycle_str}"
            )

        st_recs = [s for s in data.get("stations", []) if s.get("station") == station]
        if not st_recs:
            continue
        st_obj = st_recs[0]

        grid_hash = data.get("grid_map_canonical_sha256", "")
        grid_y = str(st_obj.get("grid_y", ""))
        grid_x = str(st_obj.get("grid_x", ""))
        grid_lat = str(st_obj.get("grid_lat", ""))
        grid_lon = str(st_obj.get("grid_lon", ""))
        config_hash = data.get("config_canonical_sha256", "")
        collector_hash = data.get("collector_sha256", "")

        assumed_avail_dt = cycle_dt + timedelta(minutes=delay_mins)
        assumed_avail_str = assumed_avail_dt.strftime("%Y-%m-%dT%H:%M:%SZ")

        for raw_field, mapping in var_mapping.items():
            canonical_var = mapping["canonical_variable"]
            unit = mapping["unit"]
            values = st_obj.get(raw_field, [])

            if not values or len(values) != len(payload_fh):
                continue

            for i, f_hour in enumerate(payload_fh):
                val = values[i]
                if val is None or not math.isfinite(float(val)):
                    continue
                valid_dt = cycle_dt + timedelta(hours=int(f_hour))
                valid_str = valid_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
                if payload_vt:
                    expected_vt = parse_iso_utc_strict(payload_vt[i])
                    if abs((valid_dt - expected_vt).total_seconds()) > 1.0:
                        raise ValueError(
                            f"HRRR supplemental valid-time mismatch for "
                            f"{cycle_str} f{f_hour}"
                        )

                records.append({
                    "model": "hrrr_supp",
                    "station": station,
                    "cycle_utc": cycle_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "forecast_hour": int(f_hour),
                    "valid_time_utc": valid_str,
                    "variable": canonical_var,
                    "member": "",
                    "value": round(float(val), 4),
                    "unit": unit,
                    "source_grid_identity_sha256": grid_hash,
                    "grid_identity_basis": "hrrr_grid_map",
                    "grid_x": grid_x,
                    "grid_y": grid_y,
                    "grid_lat": grid_lat,
                    "grid_lon": grid_lon,
                    "source_config_canonical_sha256": config_hash,
                    "availability_certified": "false",
                    "availability_method": "configured_delay_assumption",
                    "assumed_available_at_utc": assumed_avail_str,
                    "certified_available_at_utc": "",
                    "assumed_delay_minutes": str(int(delay_mins)),
                    "source_collection_id": col_id,
                    "source_artifact_path": rel_path,
                    "source_artifact_sha256": sha256_val,
                    "collector_sha256": collector_hash,
                })
    return records, sources


# ── GFS ────────────────────────────────────────────────────────────────

def process_gfs_v1(raw_cache_dir, station, config):
    records, sources = [], []
    cfg_src = config["sources"]["gfs_v1"]
    col_id = cfg_src["collection_id"]
    delay_mins = float(cfg_src["publication_delay_minutes"])
    gfs_dir = raw_cache_dir / "gfs_v1"
    if not gfs_dir.is_dir():
        return [], []

    for gz_path in sorted(gfs_dir.glob("*.json.gz")):
        rel_path = str(gz_path.resolve().relative_to(ROOT.resolve())).replace("\\", "/")
        sha256_val = raw_file_sha256(gz_path)
        sources.append({
            "collection_id": col_id,
            "source_artifact_path": rel_path,
            "source_artifact_sha256": sha256_val,
        })
        try:
            with gzip.open(gz_path, "rt", encoding="utf-8") as f:
                data = json.load(f)
        except Exception as e:
            print(f"Warning: Failed to read {gz_path}: {e}")
            continue

        cycle_str = data.get("model_cycle_utc")
        if not cycle_str:
            continue
        cycle_dt = parse_iso_utc_strict(cycle_str)

        payload_fh = data.get("forecast_hours", [])
        payload_vt = data.get("forecast_valid_times_utc", [])

        st_recs = [s for s in data.get("stations", []) if s.get("station") == station]
        if not st_recs:
            continue
        st_obj = st_recs[0]
        temps = st_obj.get("temperature_2m_f", [])

        if len(payload_fh) != len(temps):
            raise ValueError(f"GFS forecast_hours/temps length mismatch for {cycle_str}")
        if payload_vt and len(payload_vt) != len(payload_fh):
            raise ValueError(f"GFS valid-time length mismatch for {cycle_str}")

        # Model-specific grid identity
        grid_identity = make_grid_identity_gfs(data)
        grid_lat = str(st_obj.get("grid_lat", ""))
        grid_lon = str(st_obj.get("grid_lon", ""))
        grid_lat_idx = str(st_obj.get("grid_lat_index_in_subset", ""))
        grid_lon_idx = str(st_obj.get("grid_lon_index_in_subset", ""))
        config_hash = data.get("config_canonical_sha256", "")
        collector_hash = data.get("collector_sha256", "")

        assumed_avail_dt = cycle_dt + timedelta(minutes=delay_mins)
        assumed_avail_str = assumed_avail_dt.strftime("%Y-%m-%dT%H:%M:%SZ")

        for i, f_hour in enumerate(payload_fh):
            temp_f = temps[i]
            if temp_f is None or not math.isfinite(float(temp_f)):
                continue
            valid_dt = cycle_dt + timedelta(hours=int(f_hour))
            valid_str = valid_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
            if payload_vt:
                expected_vt = parse_iso_utc_strict(payload_vt[i])
                if abs((valid_dt - expected_vt).total_seconds()) > 1.0:
                    raise ValueError(
                        f"GFS valid-time mismatch for {cycle_str} f{f_hour}"
                    )

            records.append({
                "model": "gfs",
                "station": station,
                "cycle_utc": cycle_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "forecast_hour": int(f_hour),
                "valid_time_utc": valid_str,
                "variable": "temperature_2m",
                "member": "",
                "value": round(float(temp_f), 2),
                "unit": "degF",
                "source_grid_identity_sha256": grid_identity,
                "grid_identity_basis": "gfs_config_station_catalog",
                "grid_x": grid_lon_idx,
                "grid_y": grid_lat_idx,
                "grid_lat": grid_lat,
                "grid_lon": grid_lon,
                "source_config_canonical_sha256": config_hash,
                "availability_certified": "false",
                "availability_method": "configured_delay_assumption",
                "assumed_available_at_utc": assumed_avail_str,
                "certified_available_at_utc": "",
                "assumed_delay_minutes": str(int(delay_mins)),
                "source_collection_id": col_id,
                "source_artifact_path": rel_path,
                "source_artifact_sha256": sha256_val,
                "collector_sha256": collector_hash,
            })
    return records, sources


# ── GEFS ────────────────────────────────────────────────────────────────

def process_gefs_v1(raw_cache_dir, station, config):
    records, sources = [], []
    gefs_members_found = set()
    gefs_members_by_cycle = {}
    cfg_src = config["sources"]["gefs_v1"]
    col_id = cfg_src["collection_id"]
    delay_mins = float(cfg_src["publication_delay_minutes"])
    gefs_dir = raw_cache_dir / "gefs_v1"
    if not gefs_dir.is_dir():
        return [], [], set(), {}

    for gz_path in sorted(gefs_dir.glob("*.json.gz")):
        rel_path = str(gz_path.resolve().relative_to(ROOT.resolve())).replace("\\", "/")
        sha256_val = raw_file_sha256(gz_path)
        sources.append({
            "collection_id": col_id,
            "source_artifact_path": rel_path,
            "source_artifact_sha256": sha256_val,
        })
        try:
            with gzip.open(gz_path, "rt", encoding="utf-8") as f:
                data = json.load(f)
        except Exception as e:
            print(f"Warning: Failed to read {gz_path}: {e}")
            continue

        cycle_str = data.get("model_cycle_utc")
        if not cycle_str:
            continue
        cycle_dt = parse_iso_utc_strict(cycle_str)

        payload_fh = data.get("forecast_hours", [])
        payload_vt = data.get("forecast_valid_times_utc", [])
        if payload_vt and len(payload_vt) != len(payload_fh):
            raise ValueError(f"GEFS valid-time length mismatch for {cycle_str}")

        st_recs = [s for s in data.get("stations", []) if s.get("station") == station]
        if not st_recs:
            continue
        st_obj = st_recs[0]
        mb_dict = st_obj.get("temperature_2m_f_by_member", {})

        # Model-specific grid identity
        grid_identity = make_grid_identity_gefs(data)
        grid_lat = str(st_obj.get("grid_lat", ""))
        grid_lon = str(st_obj.get("grid_lon", ""))
        grid_index = str(st_obj.get("grid_index", ""))
        config_hash = data.get("config_canonical_sha256", "")
        collector_hash = data.get("collector_sha256", "")

        cycle_members = set()
        assumed_avail_dt = cycle_dt + timedelta(minutes=delay_mins)
        assumed_avail_str = assumed_avail_dt.strftime("%Y-%m-%dT%H:%M:%SZ")

        for member_id, temps in mb_dict.items():
            member_str = str(member_id)
            gefs_members_found.add(member_str)
            cycle_members.add(member_str)

            if len(temps) != len(payload_fh):
                raise ValueError(
                    f"GEFS member {member_id} temps/fh length mismatch for {cycle_str}"
                )

            for i, f_hour in enumerate(payload_fh):
                temp_f = temps[i]
                if temp_f is None or not math.isfinite(float(temp_f)):
                    continue
                valid_dt = cycle_dt + timedelta(hours=int(f_hour))
                valid_str = valid_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
                if payload_vt:
                    expected_vt = parse_iso_utc_strict(payload_vt[i])
                    if abs((valid_dt - expected_vt).total_seconds()) > 1.0:
                        raise ValueError(
                            f"GEFS valid-time mismatch for {cycle_str} f{f_hour}"
                        )

                records.append({
                    "model": "gefs",
                    "station": station,
                    "cycle_utc": cycle_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "forecast_hour": int(f_hour),
                    "valid_time_utc": valid_str,
                    "variable": "temperature_2m",
                    "member": member_str,
                    "value": round(float(temp_f), 2),
                    "unit": "degF",
                    "source_grid_identity_sha256": grid_identity,
                    "grid_identity_basis": "gefs_config_station_catalog",
                    "grid_x": grid_index,
                    "grid_y": "",
                    "grid_lat": grid_lat,
                    "grid_lon": grid_lon,
                    "source_config_canonical_sha256": config_hash,
                    "availability_certified": "false",
                    "availability_method": "configured_delay_assumption",
                    "assumed_available_at_utc": assumed_avail_str,
                    "certified_available_at_utc": "",
                    "assumed_delay_minutes": str(int(delay_mins)),
                    "source_collection_id": col_id,
                    "source_artifact_path": rel_path,
                    "source_artifact_sha256": sha256_val,
                    "collector_sha256": collector_hash,
                })

        gefs_members_by_cycle[cycle_str] = sorted(cycle_members)

    return records, sources, gefs_members_found, gefs_members_by_cycle


# ── ASOS 1-minute observations ──────────────────────────────────────────

def process_asos_1min(station, config):
    cfg_src = config["sources"]["asos_1min"]
    col_id = cfg_src["collection_id"]
    rel_path = cfg_src["local_path"]
    archive_name = cfg_src.get("source_archive", "IEM_ASOS_1MIN_HISTORICAL_CSV")
    avail_method = cfg_src.get("availability_method", "uncertified_historical_archive")

    start_win = parse_iso_utc_strict(config["observation_window"]["start_inclusive_utc"])
    end_win = parse_iso_utc_strict(config["observation_window"]["end_exclusive_utc"])

    full_p = ROOT / rel_path
    if not full_p.is_file():
        return [], []

    sha256_val = raw_file_sha256(full_p)
    sources = [{
        "collection_id": col_id,
        "source_artifact_path": rel_path,
        "source_artifact_sha256": sha256_val,
    }]

    df = pd.read_csv(full_p)
    records = []

    for row in df.itertuples():
        raw_ts = getattr(row, "valid_utc", None)
        raw_tmpf = getattr(row, "tmpf", None)
        if raw_ts is None or raw_tmpf is None or pd.isna(raw_tmpf):
            continue

        # IEM ASOS 1-min timestamps are UTC but stored as naive strings
        ts_str = str(raw_ts).strip()
        if not ts_str.endswith("Z") and "+00:00" not in ts_str and "-" in ts_str:
            ts_str += "+00:00"
        try:
            obs_dt = parse_iso_utc_strict(ts_str)
        except ValueError:
            continue

        if not (start_win <= obs_dt < end_win):
            continue

        obs_str = obs_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
        records.append({
            "station": station,
            "observation_time_utc": obs_str,
            "availability_method": avail_method,
            "causal_availability_certified": "false",
            "certified_available_at_utc": "",
            "source_archive": archive_name,
            "variable": "temperature_2m",
            "value": round(float(raw_tmpf), 2),
            "unit": "degF",
            "source_collection_id": col_id,
            "source_artifact_path": rel_path,
            "source_artifact_sha256": sha256_val,
        })
    return records, sources


# ── ACIS settlement labels ──────────────────────────────────────────────

def process_acis_labels(station, config):
    cfg_src = config["sources"]["acis_daily_max"]
    col_id = cfg_src["collection_id"]
    rel_path = cfg_src["local_path"]
    auth_kalshi = cfg_src.get("authoritative_for_kalshi", False)
    proxy_reason = cfg_src.get("proxy_reason", "")
    delay_hours = float(cfg_src.get("publication_delay_hours_after_local_day_end", 24))

    event_dates = set(config.get("event_dates", []))
    full_p = ROOT / rel_path
    if not full_p.is_file():
        return [], []

    sha256_val = raw_file_sha256(full_p)
    sources = [{
        "collection_id": col_id,
        "source_artifact_path": rel_path,
        "source_artifact_sha256": sha256_val,
    }]

    df = pd.read_csv(full_p)
    records = []

    for row in df.itertuples():
        st = getattr(row, "station", "")
        dt_str = getattr(row, "date", "")
        maxt = getattr(row, "maxt", None)
        if st != station or dt_str not in event_dates or maxt is None or pd.isna(maxt):
            continue

        # Use ZoneInfo for local day end calculation
        ev_naive = datetime.strptime(dt_str, "%Y-%m-%d")
        la_day_end = datetime(
            ev_naive.year, ev_naive.month, ev_naive.day, tzinfo=LA_TZ
        ) + timedelta(days=1)
        avail_dt = la_day_end.astimezone(timezone.utc) + timedelta(hours=delay_hours)

        records.append({
            "station": station,
            "event_local_date": dt_str,
            "settlement_max_temp_f": float(maxt),
            "label_available_at_utc": avail_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "authoritative_for_kalshi": "false" if not auth_kalshi else "true",
            "proxy_reason": proxy_reason,
            "settlement_source": "acis_rcc_noaa",
            "source_collection_id": col_id,
            "source_artifact_path": rel_path,
            "source_artifact_sha256": sha256_val,
        })
    return records, sources


# ── Main builder ────────────────────────────────────────────────────────

def write_gz_csv(path, fieldnames, rows):
    tmp_path = path.with_name(path.name + ".tmp")
    with gzip.GzipFile(filename=tmp_path, mode="wb", mtime=0) as gz:
        with io.TextIOWrapper(gz, encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)
    os.replace(tmp_path, path)


def write_json_atomic(path: Path, value: dict) -> None:
    tmp_path = path.with_name(path.name + ".tmp")
    tmp_path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp_path, path)


def main():
    parser = argparse.ArgumentParser(description="Build Source Adapter V4")
    parser.add_argument("--config", type=str, default=str(DEFAULT_CONFIG_PATH))
    parser.add_argument(
        "--raw-cache-dir", type=str,
        default=str(ROOT / "data/raw/intraday_probability_source_adapter_v4/integration_smoke"),
    )
    parser.add_argument(
        "--output-dir", type=str,
        default=str(ROOT / "data/processed/intraday_probability_source_adapter_v4/integration_smoke"),
    )
    args = parser.parse_args()

    cfg_p = Path(args.config)
    with open(cfg_p, "r", encoding="utf-8") as f:
        config = json.load(f)

    raw_cache_dir = Path(args.raw_cache_dir)
    out_dir = Path(args.output_dir)

    # Atomic write: clear stale outputs
    if out_dir.is_dir():
        for item in out_dir.glob("*"):
            if item.is_file():
                item.unlink()
    out_dir.mkdir(parents=True, exist_ok=True)

    station = config.get("target_station", "KLAX")
    print(f"Building V4 Source Adapter for station={station}...")

    all_sources = []

    # Process forecasts
    hrrr_recs, hrrr_src = process_hrrr_v1(raw_cache_dir, station, config)
    hrrr_supp_recs, hrrr_supp_src = process_hrrr_supp_v1(raw_cache_dir, station, config)
    gfs_recs, gfs_src = process_gfs_v1(raw_cache_dir, station, config)
    gefs_recs, gefs_src, gefs_members, gefs_members_by_cycle = process_gefs_v1(
        raw_cache_dir, station, config
    )

    forecast_recs = hrrr_recs + hrrr_supp_recs + gfs_recs + gefs_recs
    all_sources.extend(hrrr_src + hrrr_supp_src + gfs_src + gefs_src)

    # Process observations
    obs_recs, obs_src = process_asos_1min(station, config)
    all_sources.extend(obs_src)

    # Process labels
    label_recs, label_src = process_acis_labels(station, config)
    all_sources.extend(label_src)

    # Write outputs
    forecast_gz = out_dir / "forecast_records.csv.gz"
    if forecast_recs:
        fieldnames = list(forecast_recs[0].keys())
        write_gz_csv(forecast_gz, fieldnames, forecast_recs)
    else:
        with gzip.GzipFile(filename=forecast_gz, mode="wb", mtime=0) as gz:
            with io.TextIOWrapper(gz, encoding="utf-8", newline="") as f:
                f.write("")

    obs_gz = out_dir / "observation_records.csv.gz"
    if obs_recs:
        fieldnames = list(obs_recs[0].keys())
        write_gz_csv(obs_gz, fieldnames, obs_recs)
    else:
        with gzip.GzipFile(filename=obs_gz, mode="wb", mtime=0) as gz:
            with io.TextIOWrapper(gz, encoding="utf-8", newline="") as f:
                f.write("")

    labels_gz = out_dir / "daily_labels.csv.gz"
    if label_recs:
        fieldnames = list(label_recs[0].keys())
        write_gz_csv(labels_gz, fieldnames, label_recs)
    else:
        with gzip.GzipFile(filename=labels_gz, mode="wb", mtime=0) as gz:
            with io.TextIOWrapper(gz, encoding="utf-8", newline="") as f:
                f.write("")

    # Deduplicate sources
    unique_sources = []
    seen_src = set()
    for s in all_sources:
        s_key = (s["collection_id"], s["source_artifact_path"])
        if s_key not in seen_src:
            seen_src.add(s_key)
            unique_sources.append(s)

    # Source manifest
    manifest = {
        "schema_version": 4,
        "created_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "config_canonical_sha256": object_sha256(config),
        "program_raw_sha256": raw_file_sha256(Path(__file__).resolve()),
        "station": station,
        "event_dates_local": config.get("event_dates", []),
        "timezone": config.get("timezone", "America/Los_Angeles"),
        "gefs_members_found": sorted(gefs_members),
        "gefs_members_by_cycle": gefs_members_by_cycle,
        "sources": unique_sources,
        "row_counts": {
            "forecast_records": len(forecast_recs),
            "hrrr_temperature_rows": len(hrrr_recs),
            "hrrr_supplemental_rows": len(hrrr_supp_recs),
            "gfs_rows": len(gfs_recs),
            "gefs_rows": len(gefs_recs),
            "observation_records": len(obs_recs),
            "daily_labels": len(label_recs),
        },
        "output_files": {
            "forecast_records_sha256": raw_file_sha256(forecast_gz),
            "observation_records_sha256": raw_file_sha256(obs_gz),
            "daily_labels_sha256": raw_file_sha256(labels_gz),
        },
    }

    manifest_p = out_dir / "source_manifest.json"
    write_json_atomic(manifest_p, manifest)

    print(f"Successfully wrote V4 source adapter outputs to {out_dir}")
    print(f"Row counts: forecast={len(forecast_recs)} "
          f"(hrrr_temp={len(hrrr_recs)}, hrrr_supp={len(hrrr_supp_recs)}, "
          f"gfs={len(gfs_recs)}, gefs={len(gefs_recs)}), "
          f"observation={len(obs_recs)}, labels={len(label_recs)}")
    print(f"GEFS members: {sorted(gefs_members)} ({len(gefs_members)} members)")


if __name__ == "__main__":
    main()
