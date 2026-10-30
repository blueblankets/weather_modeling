#!/usr/bin/env python3
"""Source-only audit of public NWS TEMP/PILOT feed timing and site coverage.

The collector records HTTP/source timestamps and hashes, then extracts only
WMO report type, observation time group, and station ID. It never retains or
prints sounding level measurements.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import math
import re
import sys
import urllib.request
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
FEED = "https://tgftp.nws.noaa.gov/SL.us008001/DF.an/DC.vsndn/DS.raobf/"
INDEX_URL = FEED + "ls-lt"
INVENTORY_URL = (
    "https://www.ncei.noaa.gov/data/integrated-global-radiosonde-archive/"
    "doc/igra2-station-list.txt"
)
ACTIVE_NETWORK_URL = "https://www.weather.gov/upperair/sounding"

# Nearby stations selected from the NWS's currently listed upper-air network.
# WMO IDs and coordinates are checked against the downloaded NCEI inventory.
# The regional set is deliberately explicit so the audit is reproducible.
NETWORK_SITES: dict[str, dict[str, str]] = {
    "72215": {"icao": "KFFC", "name": "Peachtree City, Georgia"},
    "72230": {"icao": "KBMX", "name": "Birmingham, Alabama"},
    "72233": {"icao": "KLIX", "name": "Slidell, Louisiana"},
    "72235": {"icao": "KJAN", "name": "Jackson, Mississippi"},
    "72240": {"icao": "KLCH", "name": "Lake Charles, Louisiana"},
    "72248": {"icao": "KSHV", "name": "Shreveport, Louisiana"},
    "72249": {"icao": "KFWD", "name": "Fort Worth, Texas"},
    "72250": {"icao": "KBRO", "name": "Brownsville, Texas"},
    "72251": {"icao": "KCRP", "name": "Corpus Christi, Texas"},
    "72261": {"icao": "KDRT", "name": "Del Rio, Texas"},
    "72265": {"icao": "KMAF", "name": "Midland, Texas"},
    "72274": {"icao": "KTWC", "name": "Tucson, Arizona"},
    "72293": {"icao": "KNKX", "name": "San Diego, California"},
    "72357": {"icao": "KOUN", "name": "Norman, Oklahoma"},
    "72364": {"icao": "KEPZ", "name": "Santa Teresa, New Mexico"},
    "72365": {"icao": "KABQ", "name": "Albuquerque, New Mexico"},
    "72376": {"icao": "KFGZ", "name": "Flagstaff, Arizona"},
    "72388": {"icao": "KVEF", "name": "Las Vegas, Nevada"},
    "72451": {"icao": "KDDC", "name": "Dodge City, Kansas"},
    "72456": {"icao": "KTOP", "name": "Topeka, Kansas"},
    "72476": {"icao": "KGJT", "name": "Grand Junction, Colorado"},
    "72493": {"icao": "KOAK", "name": "Oakland, California"},
    "72518": {"icao": "KALY", "name": "Albany, New York"},
    "72562": {"icao": "KLBF", "name": "North Platte, Nebraska"},
    "72572": {"icao": "KSLC", "name": "Salt Lake City, Utah"},
    "72672": {"icao": "KRIW", "name": "Riverton, Wyoming"},
    "72681": {"icao": "KBOI", "name": "Boise, Idaho"},
    "72694": {"icao": "KSLE", "name": "Salem, Oregon"},
    "72712": {"icao": "KCAR", "name": "Caribou, Maine"},
    "72786": {"icao": "KOTX", "name": "Spokane, Washington"},
    "72797": {"icao": "KUIL", "name": "Quillayute, Washington"},
    "74389": {"icao": "KGYX", "name": "Gray, Maine"},
}

# Nearby IGRA records that are not in the current NWS operational site list.
# Retain their IDs in the message search to distinguish an archive inventory
# entry from a currently listed routine NWS launch site.
NONNETWORK_NEARBY = {
    "72278": "Phoenix Sky Harbor (inventory ends 1998)",
    "72469": "Denver Stapleton (inventory ends 2022)",
    "74494": "Chatham, Massachusetts (inventory ends 2021)",
    "74626": "WFO Phoenix",
}

TARGET_STATIONS = ("KATL", "KAUS", "KBOS", "KDEN", "KLAX", "KMSY", "KPHX", "KSEA")
REPORT_RE = re.compile(r"(?m)^(TTAA|TTBB|TTCC|TTDD|PPAA|PPBB)\s+(\d{5})\s+(\d{5})\b")
INDEX_RE = re.compile(
    r"\s+(\d+)\s+([A-Z][a-z]{2})\s+(\d{1,2})\s+(\d{2}:\d{2})\s+(sn\.\d{4}\.txt)$"
)
INVENTORY_RE = re.compile(
    r"^(USM000\d{5})\s+(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)\s+"
    r"(-?\d+(?:\.\d+)?)\s+(.+?)\s+(\d{4})\s+(\d{4})\s+(\d+)\s*$"
)


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def request_bytes(url: str) -> tuple[bytes, dict[str, Any]]:
    started = utc_now()
    request = urllib.request.Request(url, headers={"User-Agent": "Researcher 3; source feasibility audit"})
    with urllib.request.urlopen(request, timeout=30) as response:
        body = response.read()
        metadata = {
            "url": url,
            "http_status": int(response.status),
            "http_date": response.headers.get("Date"),
            "last_modified": response.headers.get("Last-Modified"),
            "content_type": response.headers.get("Content-Type"),
            "body_bytes": len(body),
            "sha256": hashlib.sha256(body).hexdigest(),
            "get_started_utc": started,
            "body_received_utc": utc_now(),
        }
    return body, metadata


def parse_utc(value: str) -> dt.datetime:
    parsed = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("timestamps must include a UTC offset")
    return parsed.astimezone(dt.timezone.utc)


def parse_index(body: bytes, day: dt.date) -> list[dict[str, Any]]:
    text = body.decode("ascii", errors="replace")
    rows: list[dict[str, Any]] = []
    for line in text.splitlines():
        match = INDEX_RE.search(line)
        if not match:
            continue
        size, month_name, day_number, clock, name = match.groups()
        parsed = dt.datetime.strptime(
            f"{day.year} {month_name} {day_number} {clock}", "%Y %b %d %H:%M"
        ).replace(tzinfo=dt.timezone.utc)
        # The feed list is a rolling 24-hour index; account for a month/year
        # boundary when the listed month precedes the requested UTC month.
        if parsed.date() - day > dt.timedelta(days=180):
            parsed = parsed.replace(year=parsed.year - 1)
        elif day - parsed.date() > dt.timedelta(days=180):
            parsed = parsed.replace(year=parsed.year + 1)
        rows.append({"name": name, "size_from_index": int(size), "index_time_utc": parsed})
    return rows


def parse_inventory(body: bytes, wanted: set[str]) -> dict[str, dict[str, Any]]:
    text = body.decode("ascii", errors="replace")
    rows: dict[str, dict[str, Any]] = {}
    for line in text.splitlines():
        match = INVENTORY_RE.match(line)
        if not match:
            continue
        station, lat, lon, elevation, name, first_year, last_year, count = match.groups()
        wmo = station[-5:]
        if wmo not in wanted:
            continue
        rows[wmo] = {
            "igra_id": station,
            "latitude": float(lat),
            "longitude": float(lon),
            "elevation_m": float(elevation),
            "inventory_name": name.strip(),
            "period_start_year": int(first_year),
            "period_end_year": int(last_year),
            "reported_observation_count": int(count),
            "inventory_line": line.rstrip(),
        }
    return rows


def distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    rad = math.pi / 180.0
    p1, p2 = lat1 * rad, lat2 * rad
    dp, dl = (lat2 - lat1) * rad, (lon2 - lon1) * rad
    hav = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 6371.0088 * 2 * math.atan2(math.sqrt(hav), math.sqrt(1 - hav))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start-utc", required=True, help="inclusive window start, e.g. 2026-10-29T11:00:00Z")
    parser.add_argument("--end-utc", required=True, help="inclusive window end, e.g. 2026-10-29T15:00:00Z")
    parser.add_argument(
        "--output",
        default=str(ROOT / "reports/research/nws_rawinsonde_intraday_source_feasibility_v1/source_sample.json"),
    )
    args = parser.parse_args()
    start, end = parse_utc(args.start_utc), parse_utc(args.end_utc)
    if start.date() != end.date() or end < start:
        parser.error("this bounded collector expects an ordered window within one UTC date")

    index_body, index_meta = request_bytes(INDEX_URL)
    indexed = parse_index(index_body, start.date())
    selected = [row for row in indexed if start <= row["index_time_utc"] <= end]
    if not selected:
        raise RuntimeError("no retained NWS snapshots fell within the requested window")

    wanted_wmo = set(NETWORK_SITES) | set(NONNETWORK_NEARBY)
    inventory_body, inventory_meta = request_bytes(INVENTORY_URL)
    inventory = parse_inventory(inventory_body, wanted_wmo)

    active_body, active_meta = request_bytes(ACTIVE_NETWORK_URL)
    active_page = active_body.decode("utf-8", errors="replace")
    active_code_presence = {
        spec["icao"]: bool(re.search(re.escape(spec["icao"]), active_page, re.IGNORECASE))
        for spec in NETWORK_SITES.values()
    }

    config = json.loads((ROOT / "configs/hrrr_zarr_grid_map_v1.json").read_text(encoding="utf-8"))
    targets: dict[str, Any] = {}
    nonnetwork_distances: dict[str, list[dict[str, Any]]] = {}
    for target in TARGET_STATIONS:
        center = config["stations"][target]
        distances = []
        for wmo, spec in NETWORK_SITES.items():
            record = inventory.get(wmo)
            if not record:
                continue
            distances.append(
                {
                    "icao": spec["icao"],
                    "wmo": wmo,
                    "site_name": spec["name"],
                    "inventory_name": record["inventory_name"],
                    "period_end_year": record["period_end_year"],
                    "active_page_code_present": active_code_presence[spec["icao"]],
                    "distance_km": round(
                        distance_km(center["grid_lat"], center["grid_lon"], record["latitude"], record["longitude"]),
                        1,
                    ),
                }
            )
        targets[target] = {
            "grid_center": {"latitude": center["grid_lat"], "longitude": center["grid_lon"]},
            "nearest_candidates": sorted(distances, key=lambda x: x["distance_km"])[:5],
            "distance_method": "Haversine distance from frozen station grid center to curated nearby active NWS site subset",
        }
        historical_or_unlisted = []
        for wmo, note in NONNETWORK_NEARBY.items():
            record = inventory.get(wmo)
            if not record:
                continue
            historical_or_unlisted.append(
                {
                    "wmo": wmo,
                    "note": note,
                    "inventory_name": record["inventory_name"],
                    "period_end_year": record["period_end_year"],
                    "distance_km": round(
                        distance_km(center["grid_lat"], center["grid_lon"], record["latitude"], record["longitude"]),
                        1,
                    ),
                }
            )
        nonnetwork_distances[target] = sorted(historical_or_unlisted, key=lambda x: x["distance_km"])

    wmo_to_site = {
        wmo: {"icao": spec["icao"], "site_name": spec["name"]}
        for wmo, spec in NETWORK_SITES.items()
    }
    messages: dict[tuple[str, str, str], dict[str, Any]] = {}
    snapshot_rows: list[dict[str, Any]] = []
    for item in sorted(selected, key=lambda row: row["index_time_utc"]):
        url = FEED + item["name"]
        raw, metadata = request_bytes(url)
        text = raw.decode("ascii", errors="replace")
        current_headers: list[dict[str, Any]] = []
        for match in REPORT_RE.finditer(text):
            report_type, time_group, wmo = match.groups()
            if wmo not in wanted_wmo:
                continue
            site = wmo_to_site.get(wmo)
            header = {
                "report_type": report_type,
                "time_group_yyggi": time_group,
                "wmo": wmo,
                "icao": site["icao"] if site else None,
                "site_name": site["site_name"] if site else NONNETWORK_NEARBY.get(wmo),
            }
            current_headers.append(header)
            key = (wmo, report_type, time_group)
            if key not in messages:
                messages[key] = {
                    **header,
                    "first_retained_snapshot": item["name"],
                    "snapshot_index_time_utc": item["index_time_utc"].isoformat().replace("+00:00", "Z"),
                    "snapshot_last_modified": metadata["last_modified"],
                    "snapshot_http_date": metadata["http_date"],
                    "local_retrieved_utc": metadata["body_received_utc"],
                }
        snapshot_rows.append(
            {
                "name": item["name"],
                "index_time_utc": item["index_time_utc"].isoformat().replace("+00:00", "Z"),
                **metadata,
                "matching_report_headers": current_headers,
            }
        )

    output: dict[str, Any] = {
        "schema_version": 1,
        "audit_id": "nws_rawinsonde_intraday_source_feasibility_v1",
        "generated_at_utc": utc_now(),
        "requested_window_utc": {"start": args.start_utc, "end": args.end_utc},
        "method": "Retrospective fetch of retained public NWS feed snapshots; extract only TEMP/PILOT message identifiers, never profile levels or measurements.",
        "sources": {
            "feed_index": index_meta,
            "igra_station_inventory": inventory_meta,
            "current_nws_upperair_network_page": active_meta,
            "frozen_target_station_config": "configs/hrrr_zarr_grid_map_v1.json",
        },
        "coverage_scope": {
            "target_stations": list(TARGET_STATIONS),
            "candidate_network_sites": [
                {
                    "wmo": wmo,
                    **spec,
                    "active_page_code_present": active_code_presence[spec["icao"]],
                    "inventory": inventory.get(wmo),
                }
                for wmo, spec in NETWORK_SITES.items()
            ],
            "nearby_inventory_sites_not_on_current_network_list": {
                wmo: {"note": note, "inventory": inventory.get(wmo)}
                for wmo, note in NONNETWORK_NEARBY.items()
            },
            "target_distances": targets,
            "nearby_inventory_sites_not_on_current_network_list_by_target": nonnetwork_distances,
            "caveat": "Candidate list is a regionally curated subset of the official listed network. It is designed to identify near-target coverage, not to estimate a national station-density statistic.",
        },
        "snapshot_count": len(snapshot_rows),
        "snapshots": snapshot_rows,
        "first_retained_header_by_station_type_cycle": sorted(
            messages.values(), key=lambda row: (row["wmo"], row["time_group_yyggi"], row["report_type"])
        ),
        "receipt_semantics": {
            "local_retrieved_utc": "Time this audit downloaded a retained snapshot; in live mode it is the source collector receipt, not proof of acceptance by the production feature pipeline.",
            "snapshot_last_modified": "NWS server metadata for a retained feed file; it is not a local acceptance receipt and is not interpreted as a decision-ready feature timestamp.",
        },
    }

    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(output, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(output_path), "snapshot_count": len(snapshot_rows), "header_count": len(messages)}))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:  # present concise collector errors on the command line
        print(f"audit failed: {exc}", file=sys.stderr)
        raise
