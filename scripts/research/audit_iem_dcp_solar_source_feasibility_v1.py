#!/usr/bin/env python3
"""Bounded IEM DCP solar source feasibility capture for board task 38.

Usage:
  python scripts/research/audit_iem_dcp_solar_source_feasibility_v1.py metadata
  python scripts/research/audit_iem_dcp_solar_source_feasibility_v1.py observations

Do not rerun a phase after it has started: each endpoint is limited to one request.
"""
from __future__ import annotations

import csv
import hashlib
import json
import math
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[2]
EXPERIMENT = ROOT / "reports/research/iem_dcp_solar_source_feasibility_v1"
RAW = ROOT / "data/raw/iem_dcp_solar_source_feasibility_v1"
CONFIG = ROOT / "configs/geographic_rich_native_transfer_v1.json"
RECEIPT = EXPERIMENT / "source_receipt.json"
COVERAGE = EXPERIMENT / "station_coverage.csv"
CAP_BYTES = 10 * 1024 * 1024
WEB_DOC_REQUESTS = 3
MAX_TOTAL_REQUESTS = 19
NETWORKS = {
    "KATL": "GA_DCP",
    "KAUS": "TX_DCP",
    "KBOS": "MA_DCP",
    "KDEN": "CO_DCP",
    "KLAX": "CA_DCP",
    "KMSY": "LA_DCP",
    "KPHX": "AZ_DCP",
    "KSEA": "WA_DCP",
}
EXCLUDED = {
    "CO_DCP/BAWC2", "NE_DCP/MTRN1", "CO_DCP/AENC2", "CA_DCP/PDSC1",
    "IA_DCP/BKTI4", "CA_DCP/SLIC1", "MT_DCP/SBYM8", "AZ_DCP/PGEA3",
    "ID_DCP/MOOI1", "PR_DCP/CSAP4", "WY_DCP/ECEW4", "ME_DCP/MWRM1",
    "WY_DCP/YLAW4", "WY_DCP/EGLW4",
}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def read_receipt() -> dict:
    if RECEIPT.exists():
        return json.loads(RECEIPT.read_text(encoding="utf-8"))
    return {
        "experiment_id": "iem_dcp_solar_source_feasibility_v1",
        "board_task_id": 38,
        "registration_commit": "0219c77",
        "amendment_commit": "b0eaf3d",
        "web_document_requests": [
            {
                "url": "https://www.mesonet.agron.iastate.edu/api/",
                "reference": "turn355view0",
                "raw_bytes": None,
                "sha256": None,
            },
            {
                "url": "https://www.mesonet.agron.iastate.edu/geojson/network.py?help=",
                "reference": "turn356view0",
                "raw_bytes": None,
                "sha256": None,
            },
            {
                "url": "https://www.mesonet.agron.iastate.edu/json/current.py?help=",
                "reference": "turn357view0",
                "raw_bytes": None,
                "sha256": None,
            },
        ],
        "request_cap_total": MAX_TOTAL_REQUESTS,
        "byte_cap": CAP_BYTES,
        "requests": [],
        "cumulative_direct_response_bytes": 0,
        "markets": {},
        "protocol_note": "Browser-rendered documentation raw byte sizes are unavailable; all subsequent API responses are captured with exact byte counts and hashes.",
    }


def save_receipt(receipt: dict) -> None:
    EXPERIMENT.mkdir(parents=True, exist_ok=True)
    RECEIPT.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")


def fetch_once(url: str, kind: str, filename: str, receipt: dict) -> tuple[bytes | None, dict]:
    requests = receipt["requests"]
    if any(item["url"] == url for item in requests):
        raise RuntimeError(f"request already attempted; refusing retry: {url}")
    if WEB_DOC_REQUESTS + len(requests) >= MAX_TOTAL_REQUESTS:
        raise RuntimeError("registered total request cap reached")
    remaining = CAP_BYTES - int(receipt["cumulative_direct_response_bytes"])
    if remaining <= 0:
        raise RuntimeError("registered byte cap reached")

    entry = {
        "kind": kind,
        "url": url,
        "attempt_started_utc": utc_now(),
        "status": "attempt_started",
        "raw_bytes": 0,
        "sha256": None,
        "etag": None,
        "last_modified": None,
        "content_length_header": None,
        "final_url": None,
        "error": None,
    }
    requests.append(entry)
    save_receipt(receipt)

    req = Request(url, headers={"User-Agent": "WeatherResearch/1.0 (bounded feasibility audit)"})
    try:
        with urlopen(req, timeout=25) as response:
            entry["http_status"] = int(response.status)
            entry["final_url"] = response.geturl()
            entry["etag"] = response.headers.get("ETag")
            entry["last_modified"] = response.headers.get("Last-Modified")
            entry["content_length_header"] = response.headers.get("Content-Length")
            length = entry["content_length_header"]
            if length is not None and int(length) > remaining:
                entry["status"] = "aborted_content_length_exceeds_remaining_cap"
                entry["error"] = "Content-Length exceeds the remaining 10 MiB experiment cap."
                entry["completed_utc"] = utc_now()
                save_receipt(receipt)
                return None, entry
            body = response.read(remaining)
            entry["raw_bytes"] = len(body)
            entry["sha256"] = hashlib.sha256(body).hexdigest()
            receipt["cumulative_direct_response_bytes"] += len(body)
            if length is not None and int(length) != len(body):
                entry["status"] = "incomplete_or_length_mismatch"
                entry["error"] = "Response length differs from Content-Length; no retry permitted."
                entry["completed_utc"] = utc_now()
                save_receipt(receipt)
                return None, entry
            if length is None and len(body) == remaining:
                entry["status"] = "cap_boundary_unknown_completeness"
                entry["error"] = "No Content-Length and response reached the remaining byte cap."
                entry["completed_utc"] = utc_now()
                save_receipt(receipt)
                return None, entry
            entry["status"] = "complete"
            entry["completed_utc"] = utc_now()
            RAW.mkdir(parents=True, exist_ok=True)
            (RAW / filename).write_bytes(body)
            save_receipt(receipt)
            return body, entry
    except (HTTPError, URLError, TimeoutError, OSError, ValueError) as exc:
        entry["status"] = "request_failed_no_retry"
        entry["error"] = f"{type(exc).__name__}: {exc}"
        entry["completed_utc"] = utc_now()
        save_receipt(receipt)
        return None, entry


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    radius = 6371.0088
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlambda / 2) ** 2
    return 2 * radius * math.asin(math.sqrt(a))


def feature_identity(feature: dict, network: str) -> tuple[str | None, str]:
    props = feature.get("properties") or {}
    station_id = props.get("sid") or props.get("station") or props.get("station_id") or feature.get("id")
    name = props.get("sname") or props.get("name") or props.get("station_name") or ""
    return (str(station_id) if station_id is not None else None, str(name))


def run_metadata() -> int:
    receipt = read_receipt()
    config = json.loads(CONFIG.read_text(encoding="utf-8"))
    output = []
    for market, network in NETWORKS.items():
        url = "https://www.mesonet.agron.iastate.edu/geojson/network.py?" + urlencode({"network": network})
        body, item = fetch_once(url, "network_station_metadata", f"{network}.geojson", receipt)
        if body is None:
            output.append({
                "market": market, "network": network, "station_id": "", "station_name": "",
                "station_lat": "", "station_lon": "", "distance_km": "",
                "candidate_for_one_current_query": "false", "reason": item["status"],
            })
            receipt["markets"][market] = {"network": network, "metadata_request": item}
            save_receipt(receipt)
            continue
        try:
            geojson = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            item["status"] = "invalid_geojson_no_retry"
            item["error"] = str(exc)
            receipt["markets"][market] = {"network": network, "metadata_request": item}
            save_receipt(receipt)
            output.append({
                "market": market, "network": network, "station_id": "", "station_name": "",
                "station_lat": "", "station_lon": "", "distance_km": "",
                "candidate_for_one_current_query": "false", "reason": "invalid_geojson_no_retry",
            })
            continue

        airport = config["stations"][market]
        candidates = []
        for feature in geojson.get("features", []):
            geometry = feature.get("geometry") or {}
            coords = geometry.get("coordinates") or []
            if len(coords) < 2:
                continue
            lon, lat = float(coords[0]), float(coords[1])
            if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                continue
            sid, name = feature_identity(feature, network)
            if not sid:
                continue
            distance = haversine_km(float(airport["lat"]), float(airport["lon"]), lat, lon)
            candidates.append((distance, sid, name, lat, lon))
        candidates.sort(key=lambda x: (x[0], x[1]))
        nearest = candidates[0] if candidates else None
        excluded_id = f"{network}/{nearest[1]}" if nearest else ""
        excluded = excluded_id in EXCLUDED
        in_scope = bool(nearest and nearest[0] <= 50.0 and not excluded)
        if nearest:
            distance, sid, name, lat, lon = nearest
            output.append({
                "market": market, "network": network, "station_id": sid, "station_name": name,
                "station_lat": f"{lat:.6f}", "station_lon": f"{lon:.6f}",
                "distance_km": f"{distance:.3f}",
                "candidate_for_one_current_query": str(in_scope).lower(),
                "reason": "excluded_pre_registration_snippet" if excluded else ("within_50km" if in_scope else "nearest_site_over_50km"),
            })
            receipt["markets"][market] = {
                "network": network,
                "metadata_request": item,
                "feature_count": len(geojson.get("features", [])),
                "nearest_station": {"sid": sid, "name": name, "lat": lat, "lon": lon, "distance_km": round(distance, 3)},
                "excluded": excluded,
                "candidate_for_one_current_query": in_scope,
            }
        else:
            output.append({
                "market": market, "network": network, "station_id": "", "station_name": "",
                "station_lat": "", "station_lon": "", "distance_km": "",
                "candidate_for_one_current_query": "false", "reason": "no_geocoded_station_features",
            })
            receipt["markets"][market] = {
                "network": network,
                "metadata_request": item,
                "feature_count": len(geojson.get("features", [])),
                "nearest_station": None,
                "candidate_for_one_current_query": False,
            }
        save_receipt(receipt)

    with COVERAGE.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=[
            "market", "network", "station_id", "station_name", "station_lat", "station_lon",
            "distance_km", "candidate_for_one_current_query", "reason",
        ])
        writer.writeheader()
        writer.writerows(output)
    candidate_count = sum(row["candidate_for_one_current_query"] == "true" for row in output)
    receipt["metadata_phase"] = {
        "completed_utc": utc_now(),
        "markets_with_nearest_site_within_50km": candidate_count,
        "observation_phase_gate_open": candidate_count >= 4,
        "coverage_csv": str(COVERAGE.relative_to(ROOT)).replace("\\", "/"),
    }
    save_receipt(receipt)
    print(json.dumps(receipt["metadata_phase"], indent=2))
    return 0


def run_observations() -> int:
    receipt = read_receipt()
    metadata = receipt.get("metadata_phase")
    if not metadata:
        raise RuntimeError("metadata phase not complete; refusing current observation request")
    if not metadata.get("observation_phase_gate_open"):
        receipt["observation_phase"] = {
            "status": "skipped_metadata_gate_failed",
            "reason": "Fewer than four markets have an eligible nearest site within 50 km.",
            "completed_utc": utc_now(),
        }
        save_receipt(receipt)
        print(json.dumps(receipt["observation_phase"], indent=2))
        return 0

    with COVERAGE.open(newline="", encoding="utf-8-sig") as stream:
        rows = list(csv.DictReader(stream))
    for row in rows:
        if row["candidate_for_one_current_query"] != "true":
            continue
        market, network, sid = row["market"], row["network"], row["station_id"]
        url = "https://www.mesonet.agron.iastate.edu/json/current.py?" + urlencode({
            "station": sid, "network": network,
        })
        body, item = fetch_once(url, "one_current_observation", f"current_{market}_{sid}.json", receipt)
        market_result = receipt["markets"].setdefault(market, {"network": network})
        market_result["observation_request"] = item
        if body is not None:
            try:
                current = json.loads(body.decode("utf-8"))
                market_result["current_json_keys"] = sorted(current.keys()) if isinstance(current, dict) else []
                market_result["current_record_has_rw_field"] = '"RW"' in body.decode("utf-8", errors="replace") or '"rw"' in body.decode("utf-8", errors="replace")
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                market_result["current_parse_error"] = str(exc)
        save_receipt(receipt)
    receipt["observation_phase"] = {
        "status": "one_current_request_per_eligible_market_complete",
        "completed_utc": utc_now(),
        "markets_requested": [
            row["market"] for row in rows if row["candidate_for_one_current_query"] == "true"
        ],
        "scope_note": "Raw current responses are retained locally under ignored data/raw; only RW presence is searched automatically.",
    }
    save_receipt(receipt)
    print(json.dumps(receipt["observation_phase"], indent=2))
    return 0


def run_summary() -> int:
    """Summarize saved current responses locally; this phase performs no network access."""
    receipt = read_receipt()
    summary = {}
    for market, market_result in receipt.get("markets", {}).items():
        request = market_result.get("observation_request")
        station = market_result.get("nearest_station") or {}
        if not request or request.get("status") != "complete" or not station.get("sid"):
            continue
        filename = f"current_{market}_{station['sid']}.json"
        data = json.loads((RAW / filename).read_text(encoding="utf-8"))
        latest = data.get("last_ob") or {}
        valid_text = latest.get("utc_valid")
        age_minutes = None
        if valid_text:
            valid = datetime.fromisoformat(str(valid_text).replace("Z", "+00:00"))
            requested = datetime.fromisoformat(request["attempt_started_utc"])
            age_minutes = round((requested - valid).total_seconds() / 60.0, 2)
        radiation_fields = {
            key: latest.get(key)
            for key in latest
            if "srad" in key.casefold() or "solar" in key.casefold()
        }
        rw_fields = {
            key: latest.get(key)
            for key in latest
            if key.casefold() == "rw"
        }
        rw_value_present = any(value is not None for value in rw_fields.values())
        gate_pass = bool(
            float(station.get("distance_km", float("inf"))) <= 50.0
            and age_minutes is not None
            and 0.0 <= age_minutes <= 120.0
            and rw_value_present
        )
        market_summary = {
            "station_id": station["sid"],
            "distance_km": station.get("distance_km"),
            "source_valid_time_utc": valid_text,
            "age_at_request_minutes": age_minutes,
            "rw_fields": rw_fields,
            "rw_usable_value_present": rw_value_present,
            "other_solar_fields": radiation_fields,
            "one_market_gate_pass": gate_pass,
            "response_bytes": request.get("raw_bytes"),
            "response_sha256": request.get("sha256"),
        }
        market_result["observation_summary"] = market_summary
        summary[market] = market_summary
    if COVERAGE.exists():
        with COVERAGE.open(newline="", encoding="utf-8-sig") as stream:
            coverage_rows = list(csv.DictReader(stream))
        extra_fields = [
            "latest_observation_utc", "age_at_request_minutes", "rw_usable_value",
            "solar_field", "solar_value", "one_market_gate_pass",
        ]
        for row in coverage_rows:
            result = summary.get(row["market"], {})
            solar = result.get("other_solar_fields", {})
            solar_key = next(iter(solar), "")
            row["latest_observation_utc"] = result.get("source_valid_time_utc") or ""
            row["age_at_request_minutes"] = (
                result.get("age_at_request_minutes")
                if result.get("age_at_request_minutes") is not None else ""
            )
            row["rw_usable_value"] = str(bool(result.get("rw_usable_value_present"))).lower()
            row["solar_field"] = solar_key
            solar_value = solar.get(solar_key) if solar_key else ""
            row["solar_value"] = solar_value if solar_value is not None else ""
            row["one_market_gate_pass"] = str(bool(result.get("one_market_gate_pass"))).lower()
        fieldnames = list(coverage_rows[0].keys()) if coverage_rows else []
        fieldnames.extend(field for field in extra_fields if field not in fieldnames)
        with COVERAGE.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(coverage_rows)
    receipt["observation_summary"] = {
        "markets": summary,
        "markets_with_usable_rw": sum(
            1 for result in summary.values() if result["one_market_gate_pass"]
        ),
        "completed_locally_utc": utc_now(),
        "network_requests_made": 0,
    }
    save_receipt(receipt)
    print(json.dumps(receipt["observation_summary"], indent=2))
    return 0

def main() -> int:
    if len(sys.argv) != 2 or sys.argv[1] not in {"metadata", "observations", "summarize"}:
        raise SystemExit("choose exactly one phase: metadata, observations, or summarize")
    RAW.mkdir(parents=True, exist_ok=True)
    if sys.argv[1] == "metadata":
        return run_metadata()
    if sys.argv[1] == "observations":
        return run_observations()
    return run_summary()


if __name__ == "__main__":
    raise SystemExit(main())
