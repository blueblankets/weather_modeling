"""
compare_openmeteo_noaa_hrrr_grib.py
===================================
Compare Open-Meteo Single Runs HRRR values against raw NOAA HRRR GRIB slices.

The script range-downloads only the 2-meter temperature message from a NOAA
HRRR GRIB file, decodes it with cfgrib/eccodes, selects the nearest grid point
to a Kalshi station, then compares it to Open-Meteo's Single Runs API for the
same model run and forecast hour.

Example:
  .venv/Scripts/python.exe scripts/research/compare_openmeteo_noaa_hrrr_grib.py --city KORD --run 2026-04-23T00:00 --forecast-hour 0
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import numpy as np
import requests
import xarray as xr

sys.path.insert(0, str(Path(__file__).resolve().parent))
from intraday_weather_model_collector import CORE_CITIES, append_csv, parse_csv_arg  # noqa: E402


ROOT = Path(__file__).resolve().parent.parent.parent
OUT_DIR = ROOT / "data" / "intraday_weather_model_backfill" / "noaa_grib_checks"
OUT_DIR.mkdir(parents=True, exist_ok=True)

HRRR_BASE = "https://noaa-hrrr-bdp-pds.s3.amazonaws.com"
OPEN_METEO_SINGLE_RUNS = "https://single-runs-api.open-meteo.com/v1/forecast"

OUTPUT_COLUMNS = [
    "comparison_id",
    "station",
    "run_time_utc",
    "forecast_hour",
    "forecast_valid_time_utc",
    "noaa_tmp2m_f",
    "open_meteo_single_run_tmp2m_f",
    "difference_f_noaa_minus_open_meteo",
    "nearest_noaa_grid_lat",
    "nearest_noaa_grid_lon",
    "noaa_grib_url",
    "noaa_idx_url",
    "byte_range",
    "grib_sha256",
    "open_meteo_response_sha256",
    "status",
    "error",
]


def parse_utc(value: str) -> datetime:
    text = value.strip().replace("Z", "+00:00")
    dt = datetime.fromisoformat(text)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).replace(minute=0, second=0, microsecond=0)


def iso_utc(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def hrrr_key(run_time: datetime, forecast_hour: int) -> str:
    return (
        f"hrrr.{run_time:%Y%m%d}/conus/"
        f"hrrr.t{run_time:%H}z.wrfnatf{forecast_hour:02d}.grib2"
    )


def fetch_text(url: str) -> str:
    r = requests.get(url, timeout=60)
    r.raise_for_status()
    return r.content.decode("utf-8")


def tmp2m_byte_range(idx_text: str) -> tuple[int, int]:
    lines = [line.strip() for line in idx_text.splitlines() if line.strip()]
    for i, line in enumerate(lines):
        parts = line.split(":")
        if len(parts) < 5:
            continue
        if parts[3] == "TMP" and parts[4] == "2 m above ground":
            start = int(parts[1])
            if i + 1 >= len(lines):
                return start, -1
            end = int(lines[i + 1].split(":")[1]) - 1
            return start, end
    raise ValueError("TMP:2 m above ground not found in HRRR index")


def download_range(url: str, start: int, end: int, path: Path) -> str:
    headers = {"Range": f"bytes={start}-"} if end < 0 else {"Range": f"bytes={start}-{end}"}
    r = requests.get(url, headers=headers, timeout=90)
    r.raise_for_status()
    path.write_bytes(r.content)
    return hashlib.sha256(r.content).hexdigest()


def decode_nearest_tmp2m_f(grib_path: Path, lat_target: float, lon_target: float) -> tuple[float, float, float]:
    ds = xr.open_dataset(grib_path, engine="cfgrib", backend_kwargs={"indexpath": ""})
    var_name = list(ds.data_vars)[0]
    lat = ds["latitude"].values
    lon = ds["longitude"].values
    lon_cmp = np.where(lon > 180, lon - 360, lon)
    dist2 = (lat - lat_target) ** 2 + (lon_cmp - lon_target) ** 2
    y_idx, x_idx = np.unravel_index(np.nanargmin(dist2), dist2.shape)
    kelvin = float(ds[var_name].values[y_idx, x_idx])
    temp_f = (kelvin - 273.15) * 9 / 5 + 32
    return temp_f, float(lat[y_idx, x_idx]), float(lon_cmp[y_idx, x_idx])


def fetch_open_meteo(city: dict, run_time: datetime, forecast_hour: int) -> tuple[float | None, str]:
    params = {
        "latitude": city["lat"],
        "longitude": city["lon"],
        "hourly": "temperature_2m",
        "temperature_unit": "fahrenheit",
        "timezone": "GMT",
        "forecast_hours": forecast_hour + 1,
        "models": "ncep_hrrr_conus",
        "run": run_time.strftime("%Y-%m-%dT%H:%M"),
    }
    for attempt in range(1, 4):
        r = requests.get(OPEN_METEO_SINGLE_RUNS, params=params, timeout=60)
        sha = hashlib.sha256(r.content).hexdigest()
        if r.status_code == 200:
            data = r.json()
            vals = data.get("hourly", {}).get("temperature_2m", [])
            return (vals[forecast_hour] if forecast_hour < len(vals) else None), sha
        if attempt < 3:
            time.sleep(2.0 * attempt)
    r.raise_for_status()
    return None, sha


def compare(city_code: str, run_time: datetime, forecast_hour: int) -> dict[str, Any]:
    city = CORE_CITIES[city_code]
    key = hrrr_key(run_time, forecast_hour)
    grib_url = f"{HRRR_BASE}/{key}"
    idx_url = f"{grib_url}.idx"
    comparison_id = f"hrrr_noaa_openmeteo_{city_code}_{run_time:%Y%m%d_%H%M}_f{forecast_hour:02d}"
    out_grib = OUT_DIR / f"{comparison_id}_tmp2m.grib2"
    row: dict[str, Any] = {
        "comparison_id": comparison_id,
        "station": city_code,
        "run_time_utc": iso_utc(run_time),
        "forecast_hour": forecast_hour,
        "forecast_valid_time_utc": iso_utc(run_time + timedelta(hours=forecast_hour)),
        "noaa_grib_url": grib_url,
        "noaa_idx_url": idx_url,
        "status": "error",
        "error": "",
    }
    try:
        idx_text = fetch_text(idx_url)
        start, end = tmp2m_byte_range(idx_text)
        row["byte_range"] = f"{start}-{end if end >= 0 else ''}"
        row["grib_sha256"] = download_range(grib_url, start, end, out_grib)
        noaa_f, grid_lat, grid_lon = decode_nearest_tmp2m_f(out_grib, city["lat"], city["lon"])
        open_meteo_f, om_sha = fetch_open_meteo(city, run_time, forecast_hour)
        row.update(
            {
                "noaa_tmp2m_f": round(noaa_f, 4),
                "open_meteo_single_run_tmp2m_f": open_meteo_f,
                "difference_f_noaa_minus_open_meteo": (
                    round(noaa_f - float(open_meteo_f), 4) if open_meteo_f is not None else ""
                ),
                "nearest_noaa_grid_lat": round(grid_lat, 6),
                "nearest_noaa_grid_lon": round(grid_lon, 6),
                "open_meteo_response_sha256": om_sha,
                "status": "ok",
                "error": "",
            }
        )
    except Exception as exc:
        row["error"] = repr(exc)
    return row


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--city", default="KORD")
    parser.add_argument("--run", default="2026-04-23T00:00")
    parser.add_argument("--forecast-hour", type=int, default=0)
    args = parser.parse_args()
    city = parse_csv_arg(args.city, set(CORE_CITIES.keys()), "cities")[0]
    row = compare(city, parse_utc(args.run), args.forecast_hour)
    out_csv = OUT_DIR / "openmeteo_vs_noaa_hrrr_checks.csv"
    append_csv(out_csv, OUTPUT_COLUMNS, [row])
    out_json = OUT_DIR / f"{row['comparison_id']}.json"
    out_json.write_text(json.dumps(row, indent=2, sort_keys=True), encoding="utf-8")
    print(json.dumps({**row, "output_csv": str(out_csv.relative_to(ROOT))}, indent=2, sort_keys=True))
    return 0 if row["status"] == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
