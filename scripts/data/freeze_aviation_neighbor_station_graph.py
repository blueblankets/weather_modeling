from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

API_ROOT = "https://aviationweather.gov/api/data"
USER_AGENT = "CodexResearch/1.0 weather-markets"
TARGET_IDS = ["KATL", "KAUS", "KBOS", "KDEN", "KLAX", "KMSY", "KPHX", "KSEA"]
SECTORS = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical_json(value: Any) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n").encode("utf-8")


def write_new_atomic(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if path.read_bytes() == payload:
            return
        raise FileExistsError(f"refusing to overwrite immutable artifact: {path}")
    temp = path.with_name(path.name + f".tmp.{os.getpid()}.{time.time_ns()}")
    try:
        with temp.open("xb") as f:
            f.write(payload)
            f.flush()
            os.fsync(f.fileno())
        try:
            os.replace(temp, path)
        except FileExistsError:
            if path.read_bytes() != payload:
                raise
    finally:
        if temp.exists():
            temp.unlink()


def fetch_json(params: dict[str, str], timeout: float) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    url = API_ROOT + "/stationinfo?" + urllib.parse.urlencode(params)
    started = utc_now()
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read()
            status = response.status
            content_type = response.headers.get("Content-Type", "")
    except urllib.error.HTTPError as exc:
        body = exc.read()
        raise RuntimeError(f"stationinfo HTTP {exc.code}: {body[:300]!r}") from exc
    finished = utc_now()
    if status != 200:
        raise RuntimeError(f"stationinfo HTTP {status}: {body[:300]!r}")
    try:
        records = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RuntimeError("stationinfo response was not valid UTF-8 JSON") from exc
    if not isinstance(records, list):
        raise RuntimeError("stationinfo response was not a JSON array")
    return records, {
        "url": url,
        "query": params,
        "retrieved_at_start_utc": started,
        "retrieved_at_end_utc": finished,
        "http_status": status,
        "content_type": content_type,
        "response_bytes": len(body),
        "response_sha256": sha256_bytes(body),
        "response_body_utf8": body.decode("utf-8"),
    }


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    rad = math.pi / 180.0
    dlat = (lat2 - lat1) * rad
    dlon = (lon2 - lon1) * rad
    a = math.sin(dlat / 2.0) ** 2 + math.cos(lat1 * rad) * math.cos(lat2 * rad) * math.sin(dlon / 2.0) ** 2
    return 6371.0088 * 2.0 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))


def bearing_deg(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    rad = math.pi / 180.0
    p1, p2 = lat1 * rad, lat2 * rad
    dl = (lon2 - lon1) * rad
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(y, x)) + 360.0) % 360.0


def site_types(row: dict[str, Any]) -> list[str]:
    value = row.get("siteType") or []
    if isinstance(value, str):
        return [value]
    return [str(item) for item in value]


def find_station(rows: list[dict[str, Any]], station_id: str) -> dict[str, Any]:
    found = [r for r in rows if r.get("icaoId") == station_id]
    if len(found) != 1:
        raise RuntimeError(f"expected one stationinfo record for {station_id}; found {len(found)}")
    row = found[0]
    if not isinstance(row.get("lat"), (int, float)) or not isinstance(row.get("lon"), (int, float)):
        raise RuntimeError(f"stationinfo record for {station_id} lacks numeric coordinates")
    return row


def minimal_station(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "icao_id": row.get("icaoId"),
        "site": row.get("site"),
        "lat": row.get("lat"),
        "lon": row.get("lon"),
        "elevation_m": row.get("elev"),
        "site_type": site_types(row),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Freeze the predeclared 200 km eight-sector AWC METAR graph.")
    parser.add_argument("--timeout-seconds", type=float, default=30.0)
    parser.add_argument("--request-gap-seconds", type=float, default=1.0)
    args = parser.parse_args()

    root = Path(__file__).resolve().parents[2]
    report_dir = root / "reports" / "research" / "aviation_neighbor_metar_v1"
    predecl_path = report_dir / "PREDECLARATION.md"
    graph_path = report_dir / "station_graph.json"
    manifest_path = report_dir / "STATION_GRAPH_MANIFEST.json"
    source_dir = report_dir / "stationinfo_snapshots"
    if not predecl_path.is_file():
        raise SystemExit(f"missing frozen predeclaration: {predecl_path}")
    if graph_path.exists() or manifest_path.exists():
        raise SystemExit("station graph already exists; refusing to replace a frozen graph")

    predecl_sha = hashlib.sha256(predecl_path.read_bytes()).hexdigest()
    source_refs: list[dict[str, Any]] = []

    target_rows, target_source = fetch_json({"ids": ",".join(TARGET_IDS), "format": "json"}, args.timeout_seconds)
    target_source["request_purpose"] = "exact target station coordinates and metadata"
    target_source["request_id"] = "targets"
    target_snapshot = canonical_json(target_source)
    target_sha = sha256_bytes(target_snapshot)
    target_rel = Path("stationinfo_snapshots") / f"targets_{target_sha}.json"
    write_new_atomic(report_dir / target_rel, target_snapshot)
    source_refs.append({"request_id": "targets", "path": target_rel.as_posix(), "snapshot_sha256": target_sha, "response_sha256": target_source["response_sha256"]})

    target_meta = {station_id: find_station(target_rows, station_id) for station_id in TARGET_IDS}
    graph_stations: dict[str, Any] = {}
    for index, target_id in enumerate(TARGET_IDS):
        target = target_meta[target_id]
        lat = float(target["lat"])
        lon = float(target["lon"])
        lat_delta = 200.0 / 111.195
        cos_lat = max(0.05, abs(math.cos(math.radians(lat))))
        lon_delta = 200.0 / (111.195 * cos_lat)
        bbox = f"{lat-lat_delta:.6f},{lon-lon_delta:.6f},{lat+lat_delta:.6f},{lon+lon_delta:.6f}"
        rows, source = fetch_json({"bbox": bbox, "format": "json"}, args.timeout_seconds)
        source["request_purpose"] = f"station graph for {target_id}"
        source["request_id"] = target_id
        snapshot = canonical_json(source)
        snapshot_sha = sha256_bytes(snapshot)
        source_rel = Path("stationinfo_snapshots") / f"{target_id}_{snapshot_sha}.json"
        write_new_atomic(report_dir / source_rel, snapshot)
        source_refs.append({"request_id": target_id, "path": source_rel.as_posix(), "snapshot_sha256": snapshot_sha, "response_sha256": source["response_sha256"]})

        # The documented bbox is a rectangle; the frozen Haversine filter makes the radius exact.
        by_id: dict[str, dict[str, Any]] = {}
        for row in rows:
            station_id = row.get("icaoId")
            if not station_id or station_id == target_id or "METAR" not in site_types(row):
                continue
            if not isinstance(row.get("lat"), (int, float)) or not isinstance(row.get("lon"), (int, float)):
                continue
            distance = haversine_km(lat, lon, float(row["lat"]), float(row["lon"]))
            if distance > 200.0:
                continue
            bearing = bearing_deg(lat, lon, float(row["lat"]), float(row["lon"]))
            sector_index = int(math.floor(((bearing + 22.5) % 360.0) / 45.0))
            candidate = {
                **minimal_station(row),
                "distance_km": round(distance, 3),
                "bearing_deg_from_target": round(bearing, 3),
                "sector": SECTORS[sector_index],
            }
            current = by_id.get(station_id)
            if current is None or (candidate["distance_km"], station_id) < (current["distance_km"], station_id):
                by_id[station_id] = candidate
        candidates = list(by_id.values())
        selected: dict[str, dict[str, Any]] = {}
        for sector in SECTORS:
            sector_rows = [row for row in candidates if row["sector"] == sector]
            if sector_rows:
                sector_rows.sort(key=lambda row: (row["distance_km"], row["icao_id"]))
                selected[sector] = sector_rows[0]
        graph_stations[target_id] = {
            "target": minimal_station(target),
            "neighbors_by_sector": {sector: selected.get(sector) for sector in SECTORS},
            "eligible_neighbor_count_within_200km": len(candidates),
            "selected_sector_count": len(selected),
            "source_request_id": target_id,
        }
        if index + 1 < len(TARGET_IDS):
            time.sleep(max(0.0, args.request_gap_seconds))

    all_ids = sorted(set(TARGET_IDS) | {
        row["icao_id"]
        for station in graph_stations.values()
        for row in station["neighbors_by_sector"].values()
        if row is not None
    })
    graph = {
        "schema_version": 1,
        "experiment_id": "aviation_neighbor_metar_v1",
        "base_commit": "392209f8e69b4a2e01093180af1d79dc76b13c3c",
        "generated_at_utc": utc_now(),
        "predeclaration_path": "reports/research/aviation_neighbor_metar_v1/PREDECLARATION.md",
        "predeclaration_sha256": predecl_sha,
        "source_endpoint": API_ROOT + "/stationinfo",
        "target_station_ids": TARGET_IDS,
        "radius_km": 200.0,
        "sector_count": 8,
        "sector_order": SECTORS,
        "selection_rule": "nearest METAR-capable station per 45-degree bearing sector within 200 km; distance Haversine; ties by ICAO ID",
        "station_ids_for_collection": all_ids,
        "station_ids_for_collection_count": len(all_ids),
        "stations": graph_stations,
        "source_snapshots": source_refs,
    }
    graph_bytes = canonical_json(graph)
    graph_sha = sha256_bytes(graph_bytes)
    write_new_atomic(graph_path, graph_bytes)
    script_sha = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    manifest = {
        "schema_version": 1,
        "experiment_id": "aviation_neighbor_metar_v1",
        "graph_path": "reports/research/aviation_neighbor_metar_v1/station_graph.json",
        "graph_sha256": graph_sha,
        "predeclaration_sha256": predecl_sha,
        "freezer_script_path": "scripts/data/freeze_aviation_neighbor_station_graph.py",
        "freezer_script_sha256": script_sha,
        "stationinfo_source_snapshot_count": len(source_refs),
        "station_ids_for_collection_count": len(all_ids),
    }
    write_new_atomic(manifest_path, canonical_json(manifest))
    print(json.dumps({"graph_sha256": graph_sha, "station_ids_for_collection": all_ids, "stations": {
        station_id: {"eligible_neighbors": item["eligible_neighbor_count_within_200km"], "selected": item["selected_sector_count"]}
        for station_id, item in graph_stations.items()
    }}, indent=2))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(2)
