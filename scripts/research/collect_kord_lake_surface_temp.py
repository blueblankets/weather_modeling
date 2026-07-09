"""
collect_kord_lake_surface_temp.py
==================================
Collect Lake Michigan water-temperature observations relevant to KORD.

Primary source is NDBC station 45198 (Chicago Buoy), with Wilmette 45174 and
south Lake Michigan 45007 as fallbacks. Output is designed to mirror the
project's data/external CSV convention and be directly mergeable by date.

Outputs:
  data/external/kord_lake_michigan_sst_hourly.csv
  data/external/kord_lake_michigan_sst_daily_by_station.csv
  data/external/kord_lake_michigan_sst_daily.csv
  data/external/kord_lake_michigan_sst_source_register.json
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
import math
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import requests


ROOT = Path(__file__).resolve().parent.parent.parent
OUT_DIR = ROOT / "data" / "external"

KORD_LAT = 41.9786
KORD_LON = -87.9048

STATIONS = {
    "45198": {
        "name": "Chicago Buoy",
        "lat": 41.892,
        "lon": -87.563,
        "priority": 1,
        "history_start": 2021,
    },
    "45174": {
        "name": "Wilmette Buoy, IL",
        "lat": 42.135,
        "lon": -87.655,
        "priority": 2,
        "history_start": 2015,
    },
    "45007": {
        "name": "South Michigan",
        "lat": 42.674,
        "lon": -87.026,
        "priority": 3,
        "history_start": 1981,
    },
}

HISTORICAL_STD_URL = (
    "https://www.ndbc.noaa.gov/view_text_file.php"
    "?filename={station}h{year}.txt.gz&dir=data/historical/stdmet/"
)
REALTIME_STD_URL = "https://www.ndbc.noaa.gov/data/realtime2/{station}.txt"

MISSING_SENTINELS = {99.0, 999.0, 9999.0}


def log(msg: str) -> None:
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)


def haversine_miles(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    radius_miles = 3958.7613
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lam = math.radians(lon2 - lon1)
    a = math.sin(d_phi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lam / 2) ** 2
    return 2 * radius_miles * math.asin(math.sqrt(a))


def fetch_text(url: str, timeout: int = 45) -> tuple[str | None, dict]:
    meta = {
        "url": url,
        "status_code": None,
        "bytes": 0,
        "sha256": None,
        "fetched_at_utc": datetime.now(timezone.utc).isoformat(),
    }
    try:
        r = requests.get(url, timeout=timeout)
        meta["status_code"] = r.status_code
        meta["bytes"] = len(r.content)
        meta["sha256"] = hashlib.sha256(r.content).hexdigest()
        if r.status_code != 200 or len(r.content) < 50:
            return None, meta
        content = r.content
        if content[:2] == b"\x1f\x8b":
            content = gzip.decompress(content)
        return content.decode("utf-8", errors="replace"), meta
    except Exception as exc:
        meta["error"] = repr(exc)
        return None, meta


def parse_ndbc_stdmet(text: str, station: str, source: str) -> pd.DataFrame:
    lines = [line.rstrip() for line in text.splitlines() if line.strip()]
    header = None
    records: list[dict] = []

    for line in lines:
        if line.startswith("#"):
            candidate = line.lstrip("#").split()
            if {"YY", "MM", "DD", "hh"}.issubset(set(candidate)):
                header = candidate
            continue
        if header is None:
            continue

        parts = line.split()
        if len(parts) < min(len(header), 6):
            continue

        row = {header[i]: parts[i] for i in range(min(len(header), len(parts)))}
        try:
            year = int(row.get("YY", row.get("YYYY", "")))
            if year < 100:
                year += 2000
            month = int(row["MM"])
            day = int(row["DD"])
            hour = int(row["hh"])
            minute = int(row.get("mm", 0))
            dt = datetime(year, month, day, hour, minute, tzinfo=timezone.utc)
        except (KeyError, ValueError):
            continue

        def num(name: str) -> float:
            val = row.get(name)
            if val in (None, "MM", "M", ""):
                return np.nan
            try:
                fval = float(val)
            except ValueError:
                return np.nan
            return np.nan if fval in MISSING_SENTINELS or fval >= 999 else fval

        info = STATIONS[station]
        wtmp_c = num("WTMP")
        atmp_c = num("ATMP")
        records.append(
            {
                "station": station,
                "station_name": info["name"],
                "source": source,
                "datetime_utc": dt.isoformat().replace("+00:00", "Z"),
                "date": dt.date().isoformat(),
                "wtmp_c": wtmp_c,
                "wtmp_f": wtmp_c * 9 / 5 + 32 if not np.isnan(wtmp_c) else np.nan,
                "atmp_c": atmp_c,
                "atmp_f": atmp_c * 9 / 5 + 32 if not np.isnan(atmp_c) else np.nan,
                "latitude": info["lat"],
                "longitude": info["lon"],
                "distance_to_kord_mi": round(
                    haversine_miles(KORD_LAT, KORD_LON, info["lat"], info["lon"]), 2
                ),
                "station_priority": info["priority"],
            }
        )

    return pd.DataFrame.from_records(records)


def collect_station(station: str, start_year: int, end_year: int, delay: float) -> tuple[list[pd.DataFrame], list[dict]]:
    frames: list[pd.DataFrame] = []
    source_meta: list[dict] = []

    info = STATIONS[station]
    first_year = max(start_year, info["history_start"])
    for year in range(first_year, end_year + 1):
        url = HISTORICAL_STD_URL.format(station=station, year=year)
        text, meta = fetch_text(url)
        meta.update({"station": station, "dataset": "historical_stdmet", "year": year})
        source_meta.append(meta)
        if text:
            df = parse_ndbc_stdmet(text, station, f"historical_stdmet_{year}")
            if not df.empty:
                frames.append(df)
                log(f"  {station} {year}: {len(df):,} hourly rows")
        time.sleep(delay)

    url = REALTIME_STD_URL.format(station=station)
    text, meta = fetch_text(url)
    meta.update({"station": station, "dataset": "realtime2_stdmet", "year": end_year})
    source_meta.append(meta)
    if text:
        df = parse_ndbc_stdmet(text, station, "realtime2_last45days")
        if not df.empty:
            frames.append(df)
            log(f"  {station} realtime: {len(df):,} hourly rows")
    time.sleep(delay)

    return frames, source_meta


def choose_daily_station(group: pd.DataFrame) -> pd.Series:
    reliable = group[group["lake_sst_obs_count"] >= 12].copy()
    candidates = reliable if not reliable.empty else group.copy()
    candidates = candidates.sort_values(
        ["station_priority", "lake_sst_obs_count"],
        ascending=[True, False],
    )
    row = candidates.iloc[0].copy()
    row["lake_sst_reliable"] = bool(row["lake_sst_obs_count"] >= 12)
    return row


def build_daily(hourly: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    valid = hourly.dropna(subset=["wtmp_f"]).copy()
    by_station = (
        valid.groupby(["station", "station_name", "date", "station_priority", "distance_to_kord_mi"])
        .agg(
            lake_sst_f_mean=("wtmp_f", "mean"),
            lake_sst_f_min=("wtmp_f", "min"),
            lake_sst_f_max=("wtmp_f", "max"),
            lake_sst_f_std=("wtmp_f", "std"),
            lake_sst_obs_count=("wtmp_f", "count"),
            lake_air_temp_f_mean=("atmp_f", "mean"),
        )
        .reset_index()
    )
    by_station["lake_sst_reliable"] = by_station["lake_sst_obs_count"] >= 12
    for col in ["lake_sst_f_mean", "lake_sst_f_min", "lake_sst_f_max", "lake_sst_f_std", "lake_air_temp_f_mean"]:
        by_station[col] = by_station[col].round(3)

    combined = by_station.groupby("date", group_keys=False).apply(choose_daily_station).reset_index(drop=True)
    combined = combined.rename(
        columns={
            "station": "selected_station",
            "station_name": "selected_station_name",
        }
    )
    combined.insert(0, "target_station", "KORD")
    return by_station, combined


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--start-year", type=int, default=2024)
    parser.add_argument("--end-year", type=int, default=datetime.now(timezone.utc).year)
    parser.add_argument("--stations", default="45198,45174,45007")
    parser.add_argument("--delay", type=float, default=0.2)
    args = parser.parse_args()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    station_ids = [s.strip() for s in args.stations.split(",") if s.strip()]

    log("Collecting KORD Lake Michigan water temperatures")
    frames: list[pd.DataFrame] = []
    source_meta: list[dict] = []
    for station in station_ids:
        if station not in STATIONS:
            raise ValueError(f"Unknown station: {station}")
        log(f"Station {station} ({STATIONS[station]['name']})")
        station_frames, station_meta = collect_station(station, args.start_year, args.end_year, args.delay)
        frames.extend(station_frames)
        source_meta.extend(station_meta)

    if not frames:
        raise RuntimeError("No NDBC water-temperature data collected.")

    hourly = pd.concat(frames, ignore_index=True)
    hourly = hourly.sort_values(["station", "datetime_utc"]).drop_duplicates(
        subset=["station", "datetime_utc"], keep="last"
    )

    by_station, combined = build_daily(hourly)

    hourly_path = OUT_DIR / "kord_lake_michigan_sst_hourly.csv"
    by_station_path = OUT_DIR / "kord_lake_michigan_sst_daily_by_station.csv"
    daily_path = OUT_DIR / "kord_lake_michigan_sst_daily.csv"
    source_path = OUT_DIR / "kord_lake_michigan_sst_source_register.json"

    hourly.to_csv(hourly_path, index=False)
    by_station.to_csv(by_station_path, index=False)
    combined.to_csv(daily_path, index=False)

    register = {
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "purpose": "KORD Lake Michigan surface-temperature feature data",
        "target_station": {"station": "KORD", "lat": KORD_LAT, "lon": KORD_LON},
        "stations": STATIONS,
        "outputs": {
            "hourly": str(hourly_path.relative_to(ROOT)),
            "daily_by_station": str(by_station_path.relative_to(ROOT)),
            "daily_selected": str(daily_path.relative_to(ROOT)),
        },
        "selection_rule": (
            "Use station priority 45198, 45174, 45007 among stations with at least "
            "12 valid WTMP observations per UTC day; otherwise use highest-priority available station."
        ),
        "sources": source_meta,
    }
    source_path.write_text(json.dumps(register, indent=2), encoding="utf-8")

    log(f"Wrote hourly rows: {len(hourly):,} -> {hourly_path}")
    log(f"Wrote daily rows: {len(combined):,} -> {daily_path}")
    reliable = int(combined["lake_sst_reliable"].sum())
    log(f"Reliable daily rows: {reliable:,}/{len(combined):,}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
