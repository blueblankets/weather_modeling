"""
collect_sref_raw_slices.py
==========================
Collect raw SREF ensemble-member 2m-temperature GRIB2 slices from NOAA NOMADS.

NOMADS OpenDAP access has been retired, and this repo does not currently ship a
GRIB decoder. This collector therefore writes source-complete raw GRIB2 files
plus a manifest. Downstream parsing can be done with wgrib2/cfgrib/eccodes.

Default output:
  data/external/sref_raw/<init_date>_<cycle>z/
    grib2/*.grib2
    sref_raw_manifest.csv
    metadata.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import requests


ROOT = Path(__file__).resolve().parent.parent.parent
OUT_ROOT = ROOT / "data" / "external" / "sref_raw"

CATALOG_URL = "https://nomads.ncep.noaa.gov/gribfilter.php?ds=sref"
FILTER_URL = "https://nomads.ncep.noaa.gov/cgi-bin/filter_sref.pl"

# CONUS-ish bounding box that covers the 13 core cities in this project.
BBOX = {
    "leftlon": 235.0,   # 125W in 0..360 convention
    "rightlon": 295.0,  # 65W
    "bottomlat": 24.0,
    "toplat": 49.0,
}


def log(msg: str) -> None:
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)


def fetch_catalog() -> str:
    r = requests.get(CATALOG_URL, timeout=30)
    r.raise_for_status()
    return r.text


def discover_default_dir(catalog_html: str) -> tuple[str, str, str]:
    match = re.search(r'name="dir" value="/sref\.(\d{8})/(\d{2})/pgrb', catalog_html)
    if not match:
        raise RuntimeError("Could not discover selected SREF directory from NOMADS catalog.")
    init_date, cycle = match.groups()
    return init_date, cycle, f"/sref.{init_date}/{cycle}/pgrb"


def discover_files(catalog_html: str, cycle: str, forecast_hours: list[int]) -> list[str]:
    files = sorted(set(re.findall(r'value="([^"]+pgrb212[^"]+\.grib2)"', catalog_html)))
    wanted: list[str] = []
    hour_tokens = {f"f{h:02d}" for h in forecast_hours}
    for name in files:
        if f".t{cycle}z." not in name:
            continue
        if ".pgrb212." not in name:
            continue
        if any(f".{token}.grib2" in name for token in hour_tokens):
            wanted.append(name)
    return wanted


def parse_member(file_name: str) -> tuple[str, str, int]:
    # Example: sref_arw.t21z.pgrb212.p3.f24.grib2
    match = re.match(r"sref_(?P<core>[^.]+)\.t\d{2}z\.pgrb212\.(?P<pert>[^.]+)\.f(?P<hour>\d+)\.grib2", file_name)
    if not match:
        return "", "", -1
    return match.group("core"), match.group("pert"), int(match.group("hour"))


def download_slice(out_dir: Path, sref_dir: str, file_name: str) -> dict:
    params = {
        "dir": sref_dir,
        "file": file_name,
        "lev_2_m_above_ground": "on",
        "var_TMP": "on",
        "subregion": "",
        **{k: str(v) for k, v in BBOX.items()},
    }
    url = requests.Request("GET", FILTER_URL, params=params).prepare().url
    assert url is not None

    r = requests.get(url, timeout=90)
    status = r.status_code
    payload = r.content
    sha = hashlib.sha256(payload).hexdigest()

    out_path = out_dir / file_name
    if status == 200 and payload.startswith(b"GRIB"):
        out_path.write_bytes(payload)
        local_file = str(out_path.relative_to(ROOT))
        parse_status = "raw_grib2_saved"
    else:
        local_file = ""
        parse_status = "download_failed_or_non_grib"

    core, perturbation, forecast_hour = parse_member(file_name)
    return {
        "init_date": sref_dir.split("/")[1].replace("sref.", ""),
        "cycle_utc": sref_dir.split("/")[2],
        "forecast_hour": forecast_hour,
        "valid_time_approx_utc": "",
        "core_model": core,
        "member": perturbation,
        "source_file": file_name,
        "local_file": local_file,
        "status_code": status,
        "byte_size": len(payload),
        "sha256": sha,
        "url": url,
        "variable": "TMP",
        "level": "2 m above ground",
        "bbox_leftlon_0_360": BBOX["leftlon"],
        "bbox_rightlon_0_360": BBOX["rightlon"],
        "bbox_bottomlat": BBOX["bottomlat"],
        "bbox_toplat": BBOX["toplat"],
        "parse_status": parse_status,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--forecast-hours", default="24", help="Comma-separated forecast hours, e.g. 24,30,36")
    parser.add_argument("--delay", type=float, default=0.15)
    args = parser.parse_args()

    forecast_hours = [int(x.strip()) for x in args.forecast_hours.split(",") if x.strip()]

    log("Discovering current SREF catalog")
    catalog = fetch_catalog()
    init_date, cycle, sref_dir = discover_default_dir(catalog)
    files = discover_files(catalog, cycle, forecast_hours)
    if not files:
        raise RuntimeError(f"No SREF pgrb212 files found for cycle {cycle} and hours {forecast_hours}.")

    run_dir = OUT_ROOT / f"{init_date}_{cycle}z"
    grib_dir = run_dir / "grib2"
    grib_dir.mkdir(parents=True, exist_ok=True)

    log(f"Selected SREF init {init_date} cycle {cycle}z; files={len(files)}")
    rows: list[dict] = []
    for i, file_name in enumerate(files, 1):
        log(f"  [{i:02d}/{len(files):02d}] {file_name}")
        rows.append(download_slice(grib_dir, sref_dir, file_name))
        time.sleep(args.delay)

    manifest = pd.DataFrame(rows).sort_values(["forecast_hour", "core_model", "member"])
    manifest_path = run_dir / "sref_raw_manifest.csv"
    manifest.to_csv(manifest_path, index=False)

    metadata = {
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "catalog_url": CATALOG_URL,
        "filter_url": FILTER_URL,
        "sref_dir": sref_dir,
        "init_date": init_date,
        "cycle_utc": cycle,
        "forecast_hours": forecast_hours,
        "member_file_count": len(files),
        "raw_grib_files_saved": int((manifest["parse_status"] == "raw_grib2_saved").sum()),
        "bbox": BBOX,
        "purpose": (
            "Raw SREF 2m-temperature ensemble-member slices for spread-error research. "
            "Requires external GRIB decoder for point extraction."
        ),
        "decoder_note": (
            "NOMADS OpenDAP endpoint is retired; this repo currently has no wgrib2, "
            "cfgrib, pygrib, eccodes, xarray, or netCDF4 dependency."
        ),
        "manifest": str(manifest_path.relative_to(ROOT)),
    }
    (run_dir / "metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")

    log(f"Wrote manifest: {manifest_path}")
    log(f"Saved raw GRIB2 files: {metadata['raw_grib_files_saved']}/{len(files)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
