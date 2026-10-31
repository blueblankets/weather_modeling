#!/usr/bin/env python3
"""Bounded USCRN station-coverage screen for daily-high markets."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import sys
import urllib.request
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
SOURCE_URL = "https://www.ncei.noaa.gov/access/crn/station-listing"
MAX_INVENTORY_BYTES = 10_485_760
TARGETS = ("KATL", "KAUS", "KBOS", "KDEN", "KLAX", "KMSY", "KPHX", "KSEA")
RADIUS_EARTH_KM = 6371.0088


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class TableParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.tables: list[list[list[str]]] = []
        self.depth = 0
        self.rows: list[list[str]] | None = None
        self.row: list[str] | None = None
        self.cell_parts: list[str] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        if tag == "table":
            self.depth += 1
            if self.depth == 1:
                self.rows = []
        elif self.depth == 1 and tag == "tr":
            self.row = []
        elif self.depth == 1 and tag in {"th", "td"}:
            self.cell_parts = []

    def handle_data(self, data: str) -> None:
        if self.cell_parts is not None:
            self.cell_parts.append(data)

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if self.depth == 1 and tag in {"th", "td"} and self.cell_parts is not None:
            value = " ".join(" ".join(self.cell_parts).split())
            if self.row is not None:
                self.row.append(value)
            self.cell_parts = None
        elif self.depth == 1 and tag == "tr" and self.row is not None:
            if self.rows is not None and self.row:
                self.rows.append(self.row)
            self.row = None
        elif tag == "table" and self.depth:
            self.depth -= 1
            if self.depth == 0 and self.rows is not None:
                self.tables.append(self.rows)
                self.rows = None


def fetch_inventory(path: Path) -> dict[str, Any]:
    started = utc_now()
    request = urllib.request.Request(
        SOURCE_URL,
        headers={"User-Agent": "weather-markets-research/1.0"},
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        status = int(response.status)
        content_length = int(response.headers.get("Content-Length", "-1"))
        if status != 200:
            raise RuntimeError(f"station inventory returned HTTP {status}")
        if content_length > MAX_INVENTORY_BYTES:
            raise RuntimeError(f"station inventory Content-Length exceeds cap: {content_length}")
        raw = response.read(MAX_INVENTORY_BYTES + 1)
        if len(raw) > MAX_INVENTORY_BYTES:
            raise RuntimeError("station inventory response exceeded cap")
        receipt = {
            "source_url": SOURCE_URL,
            "request_start_utc": started,
            "request_end_utc": utc_now(),
            "response_status": status,
            "etag": response.headers.get("ETag"),
            "last_modified": response.headers.get("Last-Modified"),
            "declared_content_length": content_length,
            "bytes_received": len(raw),
            "sha256": hashlib.sha256(raw).hexdigest(),
        }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    return {"raw": raw, "receipt": receipt}


def clean_header(value: str) -> str:
    return "".join(ch.lower() for ch in value if ch.isalnum())


def parse_active_crn(raw: bytes) -> list[dict[str, Any]]:
    parser = TableParser()
    parser.feed(raw.decode("utf-8", errors="replace"))
    required = {"station", "network", "operationaldate", "closeddate", "latitude", "longitude"}
    selected: list[dict[str, Any]] | None = None
    for table in parser.tables:
        for header_idx, row in enumerate(table):
            index = {clean_header(cell): i for i, cell in enumerate(row)}
            if not required.issubset(index):
                continue
            selected = []
            for data_row in table[header_idx + 1 :]:
                if max(index.values()) >= len(data_row):
                    continue
                network = data_row[index["network"]].strip().upper()
                closed = data_row[index["closeddate"]].strip()
                if network != "CRN" or closed:
                    continue
                try:
                    selected.append({
                        "station": data_row[index["station"]].strip(),
                        "network": network,
                        "operational_date": data_row[index["operationaldate"]].strip(),
                        "latitude": float(data_row[index["latitude"]]),
                        "longitude": float(data_row[index["longitude"]]),
                    })
                except (ValueError, IndexError):
                    continue
            break
        if selected is not None:
            break
    if not selected:
        raise RuntimeError("no active CRN station rows parsed from official inventory")
    unique: dict[str, dict[str, Any]] = {}
    for station in selected:
        old = unique.get(station["station"])
        if old is None or station["operational_date"] > old["operational_date"]:
            unique[station["station"]] = station
    return list(unique.values())


def distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * RADIUS_EARTH_KM * math.asin(math.sqrt(min(1.0, a)))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--targets", type=Path, default=ROOT / "configs/geographic_rich_native_transfer_v1.json")
    parser.add_argument("--raw", type=Path, default=ROOT / "data/raw/uscrn_ground_solar_radiation_feasibility_v1/station_listing.html")
    parser.add_argument("--receipt", type=Path, default=ROOT / "reports/research/uscrn_ground_solar_radiation_feasibility_v1/station_inventory_receipt.json")
    parser.add_argument("--coverage", type=Path, default=ROOT / "reports/research/uscrn_ground_solar_radiation_feasibility_v1/station_coverage.csv")
    args = parser.parse_args()

    config_raw = args.targets.read_bytes()
    config_hash = hashlib.sha256(config_raw).hexdigest()
    config = json.loads(config_raw)
    downloaded = fetch_inventory(args.raw)
    stations = parse_active_crn(downloaded["raw"])
    rows: list[dict[str, Any]] = []
    for target in TARGETS:
        entry = config.get("stations", {}).get(target)
        if not entry:
            raise RuntimeError(f"target market missing from frozen coordinate file: {target}")
        nearest = min(
            stations,
            key=lambda station: distance_km(
                float(entry["lat"]), float(entry["lon"]), station["latitude"], station["longitude"]
            ),
        )
        distance = distance_km(
            float(entry["lat"]), float(entry["lon"]), nearest["latitude"], nearest["longitude"]
        )
        rows.append({
            "market_station": target,
            "market_latitude": entry["lat"],
            "market_longitude": entry["lon"],
            "nearest_uscrn_station": nearest["station"],
            "uscrn_latitude": nearest["latitude"],
            "uscrn_longitude": nearest["longitude"],
            "distance_km": round(distance, 3),
            "within_50km": distance <= 50,
            "within_100km": distance <= 100,
        })
    args.coverage.parent.mkdir(parents=True, exist_ok=True)
    with args.coverage.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    receipt = {
        "schema_version": 1,
        "experiment_id": "uscrn_ground_solar_radiation_feasibility_v1",
        "source": downloaded["receipt"],
        "station_inventory_active_crn_count": len(stations),
        "target_coordinates_path": str(args.targets.relative_to(ROOT)),
        "target_coordinates_sha256": config_hash,
        "distance_method": "great-circle haversine, Earth radius 6371.0088 km",
        "nearest_station_count_within_50km": sum(row["within_50km"] for row in rows),
        "nearest_station_count_within_100km": sum(row["within_100km"] for row in rows),
    }
    args.receipt.write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"active_uscrn_sites": len(stations), "coverage": rows, "receipt": receipt}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
