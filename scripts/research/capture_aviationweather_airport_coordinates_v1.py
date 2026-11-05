#!/usr/bin/env python3
"""Capture authoritative airport reference coordinates for GOES pixel mapping."""

from __future__ import annotations

import hashlib
import json
import os
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = ROOT / "reports/research/goes_abi_fsc_snow_source_feasibility_v1/station_metadata"
STATIONS = ["KATL", "KAUS", "KBOS", "KDEN", "KLAX", "KMSY", "KPHX", "KSEA"]


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def atomic_write(path: Path, data: bytes) -> None:
    temp = path.with_name(path.name + f".{os.getpid()}.part")
    with temp.open("wb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temp, path)


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    query = urllib.parse.urlencode({"ids": ",".join(STATIONS), "format": "json"})
    url = "https://aviationweather.gov/api/data/airport?" + query
    started = now()
    request = urllib.request.Request(url, headers={"User-Agent": "weather_markets_GOES_FSC_source_preflight/1.0"})
    with urllib.request.urlopen(request, timeout=30) as response:
        status = response.status
        headers = dict(response.headers.items())
        raw = response.read(1_000_000)
    completed = now()
    if status != 200:
        raise RuntimeError(f"airport API returned HTTP {status}")
    records = json.loads(raw)
    by_station = {row.get("icaoId"): row for row in records}
    if set(by_station) != set(STATIONS):
        raise RuntimeError(f"airport API station mismatch: {sorted(by_station)}")
    for station, row in by_station.items():
        if row.get("type") != "ARP" or row.get("source") != "FAA":
            raise RuntimeError(f"unexpected location authority/type for {station}")
        if not isinstance(row.get("lat"), (int, float)) or not isinstance(row.get("lon"), (int, float)):
            raise RuntimeError(f"missing coordinates for {station}")

    raw_path = OUT_DIR / "aviationweather_airport_coordinates_raw.json"
    atomic_write(raw_path, raw)
    receipt = {
        "schema": "aviationweather_airport_coordinate_receipt_v1",
        "source_url": url,
        "request_started_utc": started,
        "request_completed_utc": completed,
        "http_status": status,
        "response_date": headers.get("Date"),
        "content_length_header": headers.get("Content-Length"),
        "bytes": len(raw),
        "sha256": hashlib.sha256(raw).hexdigest(),
        "raw_path": raw_path.relative_to(ROOT).as_posix(),
        "station_count": len(records),
        "coordinates": [
            {"icao_id": station, "source": by_station[station]["source"],
             "type": by_station[station]["type"], "lat": by_station[station]["lat"],
             "lon": by_station[station]["lon"], "name": by_station[station]["name"]}
            for station in STATIONS
        ],
    }
    receipt_path = OUT_DIR / "receipt.json"
    atomic_write(receipt_path, (json.dumps(receipt, indent=2) + "\n").encode("utf-8"))
    print(json.dumps({"station_count": len(records), "bytes": len(raw), "sha256": receipt["sha256"]}, sort_keys=True))
    print(receipt_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
