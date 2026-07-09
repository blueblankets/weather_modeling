"""
collect_lmhofs_kord_surface_temp.py
====================================
Collect gridded Lake Michigan-Huron Operational Forecast System (LMHOFS)
surface-water temperature near Chicago for the KORD lake-breeze blocker.

NOAA/GLERL's GLCFS page points users to the operational NOS GLOFS/LMHOFS
archive. This collector uses the NOAA CO-OPS THREDDS OPeNDAP endpoint to
extract only small point subsets from the unstructured FVCOM grid instead of
downloading full ~188 MB field files.

Outputs:
  data/external/lmhofs_kord_surface_temp_hourly.csv
  data/external/lmhofs_kord_surface_temp_daily.csv
  data/external/lmhofs_kord_surface_temp_nodes.csv
  data/external/lmhofs_kord_surface_temp_source_register.json
"""

from __future__ import annotations

import argparse
import json
import math
import re
import time
import urllib.parse
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import requests


ROOT = Path(__file__).resolve().parent.parent.parent
OUT_DIR = ROOT / "data" / "external"

CATALOG_BASE = "https://opendap.co-ops.nos.noaa.gov/thredds/catalog/NOAA/LMHOFS/MODELS"
DODS_BASE = "https://opendap.co-ops.nos.noaa.gov/thredds/dodsC"
DATASET_ROOT = "NOAA/LMHOFS/MODELS"

# Representative water points for KORD lake-breeze exposure. Longitudes are
# converted to 0..360 for LMHOFS coordinates.
TARGET_POINTS = {
    "chicago_buoy_45198": {
        "lat": 41.892,
        "lon": -87.563,
        "priority": 1,
        "description": "NDBC Chicago Buoy / near Chicago lakefront",
    },
    "wilmette_buoy_45174": {
        "lat": 42.135,
        "lon": -87.655,
        "priority": 2,
        "description": "NDBC Wilmette Buoy / north-shore lake breeze source",
    },
    "south_michigan_45007": {
        "lat": 42.674,
        "lon": -87.026,
        "priority": 3,
        "description": "NDBC South Michigan offshore reference",
    },
}

DEFAULT_START = "2026-06-01"
DEFAULT_END = "2026-07-08"


@dataclass(frozen=True)
class DatasetRef:
    date: str
    cycle: str
    file_name: str
    url_path: str


def log(msg: str) -> None:
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)


def to_360(lon: float) -> float:
    return lon % 360.0


def haversine_miles(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    radius_miles = 3958.7613
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lam = math.radians(lon2 - lon1)
    a = math.sin(d_phi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lam / 2) ** 2
    return 2 * radius_miles * math.asin(math.sqrt(a))


def request_text(url: str, timeout: int = 90) -> str:
    r = requests.get(url, timeout=timeout)
    r.raise_for_status()
    return r.text


def opendap_ascii(url_path: str, constraint: str, timeout: int = 90) -> str:
    encoded = urllib.parse.quote(constraint, safe=",:")
    url = f"{DODS_BASE}/{url_path}.ascii?{encoded}"
    return request_text(url, timeout=timeout)


def parse_number_array(text: str, name: str) -> np.ndarray:
    match = re.search(rf"\n{name}(?:\[[^\]]+\])+\n(.*?)(?:\n\n|\Z)", text, re.S)
    if not match:
        raise ValueError(f"Could not find array {name} in OPeNDAP response")
    data_lines = []
    for line in match.group(1).splitlines():
        stripped = line.strip()
        if stripped.startswith("[") and "," in stripped:
            stripped = stripped.split(",", 1)[1].strip()
        data_lines.append(stripped)
    values = re.findall(r"[-+]?(?:\d+\.\d*|\.\d+|\d+)(?:[Ee][-+]?\d+)?", "\n".join(data_lines))
    return np.array([float(v) for v in values], dtype=float)


def parse_times(text: str) -> str:
    match = re.search(r'Times\[1\]\s*\n"([^"]+)"', text)
    if not match:
        raise ValueError("Could not parse Times[1] from OPeNDAP response")
    return match.group(1)


def fetch_grid_coordinates(sample_url_path: str) -> pd.DataFrame:
    log("Fetching LMHOFS grid coordinates once")
    text = opendap_ascii(sample_url_path, "lon,lat,h", timeout=180)
    lon = parse_number_array(text, "lon")
    lat = parse_number_array(text, "lat")
    depth = parse_number_array(text, "h")
    return pd.DataFrame(
        {
            "node_index": np.arange(len(lon), dtype=int),
            "lmhofs_lon_360": lon,
            "lon": np.where(lon > 180, lon - 360, lon),
            "lat": lat,
            "depth_m": depth,
        }
    )


def choose_nearest_nodes(grid: pd.DataFrame, n_neighbors: int = 4) -> pd.DataFrame:
    rows: list[dict] = []
    for point_name, info in TARGET_POINTS.items():
        target_lon_360 = to_360(info["lon"])
        d2 = (grid["lat"] - info["lat"]) ** 2 + (grid["lmhofs_lon_360"] - target_lon_360) ** 2
        nearest = grid.assign(_d2=d2).sort_values("_d2").head(n_neighbors)
        for rank, (_, row) in enumerate(nearest.iterrows(), 1):
            rows.append(
                {
                    "point_name": point_name,
                    "point_priority": info["priority"],
                    "description": info["description"],
                    "target_lat": info["lat"],
                    "target_lon": info["lon"],
                    "neighbor_rank": rank,
                    "node_index": int(row["node_index"]),
                    "node_lat": float(row["lat"]),
                    "node_lon": float(row["lon"]),
                    "node_lmhofs_lon_360": float(row["lmhofs_lon_360"]),
                    "depth_m": float(row["depth_m"]),
                    "distance_mi": round(
                        haversine_miles(info["lat"], info["lon"], float(row["lat"]), float(row["lon"])),
                        4,
                    ),
                }
            )
    return pd.DataFrame(rows)


def daterange(start: date, end: date) -> list[date]:
    days: list[date] = []
    cur = start
    while cur <= end:
        days.append(cur)
        cur += timedelta(days=1)
    return days


def catalog_url(day: date) -> str:
    return f"{CATALOG_BASE}/{day:%Y}/{day:%m}/{day:%d}/catalog.xml"


def discover_daily_datasets(day: date) -> list[DatasetRef]:
    text = request_text(catalog_url(day), timeout=60)
    root = ET.fromstring(text)
    ns = {"th": "http://www.unidata.ucar.edu/namespaces/thredds/InvCatalog/v1.0"}
    refs: list[DatasetRef] = []
    for ds in root.findall(".//th:dataset", ns):
        name = ds.attrib.get("name", "")
        url_path = ds.attrib.get("urlPath", "")
        match = re.match(r"lmhofs\.t(?P<cycle>\d{2})z\.\d{8}\.fields\.n006\.nc$", name)
        if not match or not url_path:
            continue
        refs.append(
            DatasetRef(
                date=day.isoformat(),
                cycle=match.group("cycle"),
                file_name=name,
                url_path=url_path,
            )
        )
    return sorted(refs, key=lambda r: r.cycle)


def fetch_point_temperatures(ref: DatasetRef, nodes: pd.DataFrame, delay: float) -> list[dict]:
    rows: list[dict] = []
    for _, node in nodes.iterrows():
        idx = int(node["node_index"])
        # siglay[0] is the top model layer. tsfc is the model's surface field.
        constraint = f"Times,temp[0:1:0][0:1:0][{idx}:1:{idx}],tsfc[0:1:0][{idx}:1:{idx}]"
        text = opendap_ascii(ref.url_path, constraint)
        valid_time = parse_times(text)
        temp_c = parse_number_array(text, "temp")[0]
        tsfc_c = parse_number_array(text, "tsfc")[0]
        rows.append(
            {
                "date": valid_time[:10],
                "valid_time_utc": valid_time,
                "cycle_utc": ref.cycle,
                "source_date": ref.date,
                "file_name": ref.file_name,
                "point_name": node["point_name"],
                "neighbor_rank": int(node["neighbor_rank"]),
                "node_index": idx,
                "node_lat": float(node["node_lat"]),
                "node_lon": float(node["node_lon"]),
                "distance_mi": float(node["distance_mi"]),
                "depth_m": float(node["depth_m"]),
                "surface_temp_c": temp_c,
                "surface_temp_f": temp_c * 9 / 5 + 32,
                "tsfc_c": tsfc_c,
                "tsfc_f": tsfc_c * 9 / 5 + 32,
                "source_url": f"{DODS_BASE}/{ref.url_path}",
            }
        )
        time.sleep(delay)
    return rows


def aggregate_daily(hourly: pd.DataFrame) -> pd.DataFrame:
    primary = hourly[(hourly["point_name"] == "chicago_buoy_45198") & (hourly["neighbor_rank"] == 1)]
    point_daily = (
        hourly.groupby(["date", "point_name"])
        .agg(
            lmhofs_surface_temp_f_mean=("surface_temp_f", "mean"),
            lmhofs_surface_temp_f_min=("surface_temp_f", "min"),
            lmhofs_surface_temp_f_max=("surface_temp_f", "max"),
            lmhofs_surface_temp_obs_count=("surface_temp_f", "count"),
            lmhofs_tsfc_f_mean=("tsfc_f", "mean"),
        )
        .reset_index()
    )
    wide = point_daily.pivot(index="date", columns="point_name", values="lmhofs_surface_temp_f_mean")
    wide = wide.add_prefix("lmhofs_surface_temp_f_mean_").reset_index()
    daily = (
        primary.groupby("date")
        .agg(
            lmhofs_chicago_surface_temp_f_mean=("surface_temp_f", "mean"),
            lmhofs_chicago_surface_temp_f_min=("surface_temp_f", "min"),
            lmhofs_chicago_surface_temp_f_max=("surface_temp_f", "max"),
            lmhofs_chicago_surface_temp_obs_count=("surface_temp_f", "count"),
            lmhofs_chicago_tsfc_f_mean=("tsfc_f", "mean"),
            lmhofs_node_index=("node_index", "first"),
            lmhofs_node_lat=("node_lat", "first"),
            lmhofs_node_lon=("node_lon", "first"),
            lmhofs_distance_mi=("distance_mi", "first"),
        )
        .reset_index()
    )
    daily = daily.merge(wide, on="date", how="left")
    for col in daily.columns:
        if col.endswith("_mean") or col.endswith("_min") or col.endswith("_max") or col.endswith("_f_mean"):
            daily[col] = daily[col].round(3)
    daily["lmhofs_reliable"] = daily["lmhofs_chicago_surface_temp_obs_count"] >= 4
    return daily


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--start-date", default=DEFAULT_START)
    parser.add_argument("--end-date", default=DEFAULT_END)
    parser.add_argument("--delay", type=float, default=0.05)
    parser.add_argument("--neighbors", type=int, default=1, help="Nearest nodes per target point")
    args = parser.parse_args()

    OUT_DIR.mkdir(parents=True, exist_ok=True)

    start = datetime.strptime(args.start_date, "%Y-%m-%d").date()
    end = datetime.strptime(args.end_date, "%Y-%m-%d").date()
    days = daterange(start, end)

    log(f"Discovering LMHOFS datasets for {start} to {end}")
    refs: list[DatasetRef] = []
    missing_days: list[str] = []
    for day in days:
        try:
            day_refs = discover_daily_datasets(day)
        except Exception as exc:
            log(f"  {day}: catalog unavailable ({exc})")
            missing_days.append(day.isoformat())
            continue
        if not day_refs:
            missing_days.append(day.isoformat())
            log(f"  {day}: no n006 field files")
            continue
        refs.extend(day_refs)
        log(f"  {day}: {len(day_refs)} cycle endpoint(s)")

    if not refs:
        raise RuntimeError("No LMHOFS datasets discovered for requested date range.")

    grid = fetch_grid_coordinates(refs[0].url_path)
    nodes = choose_nearest_nodes(grid, n_neighbors=args.neighbors)
    nodes_path = OUT_DIR / "lmhofs_kord_surface_temp_nodes.csv"
    nodes.to_csv(nodes_path, index=False)
    log(f"Selected {len(nodes)} node(s) -> {nodes_path.name}")

    all_rows: list[dict] = []
    for i, ref in enumerate(refs, 1):
        log(f"  [{i}/{len(refs)}] {ref.file_name}")
        try:
            all_rows.extend(fetch_point_temperatures(ref, nodes, args.delay))
        except Exception as exc:
            log(f"    WARNING: failed {ref.file_name}: {exc}")

    if not all_rows:
        raise RuntimeError("No point temperatures collected.")

    hourly = pd.DataFrame(all_rows).sort_values(["valid_time_utc", "point_name", "neighbor_rank"])
    daily = aggregate_daily(hourly)

    hourly_path = OUT_DIR / "lmhofs_kord_surface_temp_hourly.csv"
    daily_path = OUT_DIR / "lmhofs_kord_surface_temp_daily.csv"
    source_path = OUT_DIR / "lmhofs_kord_surface_temp_source_register.json"

    hourly.to_csv(hourly_path, index=False)
    daily.to_csv(daily_path, index=False)

    register = {
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "purpose": "NOAA LMHOFS gridded Lake Michigan surface-temperature data for KORD lake-breeze blocker",
        "requested_date_range": {"start_date": args.start_date, "end_date": args.end_date},
        "sources": {
            "glcfs_data_access": "https://www.glerl.noaa.gov/res/Programs/ipemf/glcfs_data_access.html",
            "coops_lmhofs_catalog": "https://opendap.co-ops.nos.noaa.gov/thredds/catalog/NOAA/LMHOFS/MODELS/catalog.html",
            "coops_lmhofs_opendap": DODS_BASE,
        },
        "note": (
            "NOAA/GLERL's GLCFS data-access page directs operational users to NOS GLOFS/LMHOFS. "
            "This collector extracts LMHOFS gridded FVCOM surface temperature near Chicago via OPeNDAP."
        ),
        "variable": {
            "surface_temp_source": "temp[time=0][siglay=0][node]",
            "surface_layer_note": "siglay[0] is top layer (-0.025 sigma); tsfc is retained as companion surface field.",
            "units": "C converted to F",
        },
        "temporal_sampling": "n006 nowcast/analysis files for 00z, 06z, 12z, 18z cycles when available",
        "missing_catalog_days": missing_days,
        "outputs": {
            "hourly": str(hourly_path.relative_to(ROOT)),
            "daily": str(daily_path.relative_to(ROOT)),
            "nodes": str(nodes_path.relative_to(ROOT)),
        },
    }
    source_path.write_text(json.dumps(register, indent=2), encoding="utf-8")

    log(f"Wrote hourly rows: {len(hourly)} -> {hourly_path}")
    log(f"Wrote daily rows: {len(daily)} -> {daily_path}")
    log(f"Reliable daily rows: {int(daily['lmhofs_reliable'].sum())}/{len(daily)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
