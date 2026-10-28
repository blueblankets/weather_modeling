from __future__ import annotations

import argparse
import hashlib
import json
import math
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


STATION_LIST_URL = (
    "https://www.ncei.noaa.gov/oa/global-historical-climatology-network/"
    "hourly/doc/ghcnh-station-list.txt"
)
EARTH_RADIUS_KM = 6371.0088
REVIEW_DISTANCE_KM = 2.0


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(a))


def read_station_list(path: Path) -> tuple[bytes, list[dict[str, Any]]]:
    raw = path.read_bytes()
    rows: list[dict[str, Any]] = []
    for line_number, raw_line in enumerate(raw.decode("ascii").splitlines(), start=1):
        if len(raw_line) < 88:
            continue
        station_id = raw_line[0:11].strip()
        if not station_id:
            continue
        try:
            latitude = float(raw_line[12:20])
            longitude = float(raw_line[21:30])
        except ValueError:
            continue
        elevation_text = raw_line[31:37].strip()
        rows.append(
            {
                "line_number": line_number,
                "station_id": station_id,
                "latitude": latitude,
                "longitude": longitude,
                "elevation_m": float(elevation_text) if elevation_text else None,
                "state": raw_line[38:40].strip(),
                "name": raw_line[41:71].strip(),
                "wmo_id": raw_line[80:85].strip(),
                "country_code": raw_line[86:88].strip(),
            }
        )
    if not rows:
        raise ValueError(f"no station records parsed from {path}")
    return raw, rows


def graph_sites(graph: dict[str, Any]) -> dict[str, dict[str, Any]]:
    sites: dict[str, dict[str, Any]] = {}

    def add(icao: str, metadata: dict[str, Any], role: str, target: str | None = None) -> None:
        item = sites.setdefault(
            icao,
            {
                "icao": icao,
                "latitude": float(metadata["lat"]),
                "longitude": float(metadata["lon"]),
                "graph_name": metadata.get("site", ""),
                "roles": set(),
                "targets": set(),
            },
        )
        if abs(item["latitude"] - float(metadata["lat"])) > 0.0001 or abs(
            item["longitude"] - float(metadata["lon"])
        ) > 0.0001:
            raise ValueError(f"conflicting frozen graph coordinates for {icao}")
        item["roles"].add(role)
        if target:
            item["targets"].add(target)

    stations = graph["stations"]
    for target, station in stations.items():
        add(target, station["target"], "target")
        for neighbor in station["neighbors_by_sector"].values():
            if neighbor is not None:
                add(neighbor["icao_id"], neighbor, "neighbor", target)

    for item in sites.values():
        item["roles"] = sorted(item["roles"])
        item["targets"] = sorted(item["targets"])
    return sites


def match_sites(sites: dict[str, dict[str, Any]], rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    output = []
    for icao, site in sorted(sites.items()):
        ranked = sorted(
            (
                {
                    **row,
                    "distance_km": haversine_km(
                        site["latitude"], site["longitude"], row["latitude"], row["longitude"]
                    ),
                }
                for row in rows
            ),
            key=lambda row: (row["distance_km"], row["station_id"]),
        )
        exact_network_icao = [
            row for row in ranked
            if row["station_id"].startswith("USI") and row["station_id"][-4:] == icao
        ]
        if len(exact_network_icao) == 1 and exact_network_icao[0]["distance_km"] <= REVIEW_DISTANCE_KM:
            status = "network_I_exact_id_coordinate_review"
        elif len(exact_network_icao) == 1:
            status = "network_I_exact_id_coordinate_conflict_review"
        elif len(exact_network_icao) > 1:
            status = "duplicate_network_I_id_review"
        elif ranked[0]["distance_km"] <= 0.5:
            status = "nearest_coordinate_within_0_5km_candidate"
        elif ranked[0]["distance_km"] <= REVIEW_DISTANCE_KM:
            status = "coordinate_review_0_5_to_2km"
        else:
            status = "unmatched_over_2km"

        def compact(row: dict[str, Any]) -> dict[str, Any]:
            return {
                "station_id": row["station_id"],
                "name": row["name"],
                "latitude": row["latitude"],
                "longitude": row["longitude"],
                "distance_km": round(row["distance_km"], 3),
            }

        output.append(
            {
                **site,
                "status": status,
                "network_I_exact_id_candidates": [compact(row) for row in exact_network_icao],
                "nearest_coordinate_candidates": [compact(row) for row in ranked[:3]],
            }
        )
    return output


def fetch_inventory(cache_path: Path, timeout_seconds: float) -> tuple[Path, dict[str, Any]]:
    request = urllib.request.Request(
        STATION_LIST_URL,
        headers={"User-Agent": "CodexResearch/1.0 weather-markets", "Accept": "text/plain"},
    )
    started = utc_now()
    with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
        body = response.read()
        metadata = {
            "url": STATION_LIST_URL,
            "retrieved_at_utc": utc_now(),
            "request_started_at_utc": started,
            "http_status": response.status,
            "content_type": response.headers.get("Content-Type", ""),
            "last_modified": response.headers.get("Last-Modified"),
            "etag": response.headers.get("ETag"),
            "bytes": len(body),
            "sha256": sha256_bytes(body),
        }
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path = cache_path.with_name(f"{cache_path.stem}_{metadata['sha256'][:16]}{cache_path.suffix}")
    if cache_path.exists() and cache_path.read_bytes() != body:
        raise RuntimeError(f"content-addressed station-list cache collision: {cache_path}")
    if not cache_path.exists():
        cache_path.write_bytes(body)
    return cache_path, metadata


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Audit frozen AviationWeather ICAO IDs against the official GHCNh station list."
    )
    parser.add_argument(
        "--graph",
        type=Path,
        default=Path("reports/research/aviation_neighbor_metar_v1/station_graph.json"),
    )
    parser.add_argument("--station-list", type=Path)
    parser.add_argument(
        "--cache-path", type=Path, default=Path("data/external/ghcnh_station_list.txt")
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("reports/research/aviation_neighbor_metar_v1/GHCNH_STATION_IDENTITY_AUDIT.json"),
    )
    parser.add_argument("--timeout-seconds", type=float, default=30)
    args = parser.parse_args()

    root = Path(__file__).resolve().parents[2]
    graph_path = (root / args.graph).resolve()
    output_path = (root / args.output).resolve()
    graph_bytes = graph_path.read_bytes()
    graph = json.loads(graph_bytes)

    source_metadata: dict[str, Any]
    if args.station_list:
        station_list_path = (root / args.station_list).resolve()
        source_metadata = {
            "url": STATION_LIST_URL,
            "retrieved_at_utc": None,
            "local_input_path": str(station_list_path.relative_to(root)),
        }
    else:
        station_list_path, source_metadata = fetch_inventory(
            (root / args.cache_path).resolve(), args.timeout_seconds
        )
        source_metadata["local_cache_path"] = str(station_list_path.relative_to(root))

    station_bytes, inventory = read_station_list(station_list_path)
    source_metadata.update({"bytes": len(station_bytes), "sha256": sha256_bytes(station_bytes)})
    sites = graph_sites(graph)
    matches = match_sites(sites, inventory)
    counts: dict[str, int] = {}
    for match in matches:
        counts[match["status"]] = counts.get(match["status"], 0) + 1

    result = {
        "schema_version": 1,
        "generated_at_utc": utc_now(),
        "graph": {
            "path": str(graph_path.relative_to(root)),
            "sha256": sha256_bytes(graph_bytes),
            "site_count": len(sites),
            "station_id_count_in_graph": graph.get("station_ids_for_collection_count"),
        },
        "source": source_metadata,
        "method": {
            "source_format": "The captured station-list text has 88-character records ending in a country code in columns 87-88; these bytes contain no dedicated ICAO field.",
            "documented_format_conflict": "The linked official PDF documentation describes ICAO in columns 87-90, but that layout does not match the downloaded station-list text. This audit follows the captured bytes and does not infer an ICAO field.",
            "official_documentation_url": "https://www.ncei.noaa.gov/oa/global-historical-climatology-network/hourly/doc/ghcnh_DOCUMENTATION.pdf",
            "exact_identity_rule": "For network-I station IDs only, the last four station-ID characters are treated as the ICAO identifier; other records are coordinate-ranked candidates.",
            "coordinate_candidate_threshold_km": 0.5,
            "manual_review_band_km": [0.5, REVIEW_DISTANCE_KM],
            "fallback_policy": "Nearest coordinates are reported as review candidates only; never auto-substituted.",
        },
        "inventory": {
            "parsed_station_rows": len(inventory),
            "unique_station_ids": len({row["station_id"] for row in inventory}),
            "rows_with_network_I_ids": sum(row["station_id"].startswith("USI") for row in inventory),
        },
        "status_counts": counts,
        "matches": matches,
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(output_path), "source_sha256": source_metadata["sha256"], "status_counts": counts}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
