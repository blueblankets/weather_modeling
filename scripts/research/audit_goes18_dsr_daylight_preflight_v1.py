#!/usr/bin/env python3
"""Read-only qualification audit for the registered GOES-18 DSR daylight preflight."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.research.collect_goes18_dsr_prospective_v1 import (
    DAYLIGHT_PREFLIGHT_CAP_BYTES,
    DAYLIGHT_PREFLIGHT_EDGE_SCAN_COUNT,
    DAYLIGHT_PREFLIGHT_GOOD_STATION_LZA_DEG,
    DAYLIGHT_PREFLIGHT_ID,
    DAYLIGHT_PREFLIGHT_TARGET_SCAN_COUNT,
    DAYLIGHT_PREFLIGHT_ALL_STATION_LZA_DEG,
    atomic_write_json,
    daylight_preflight_events,
    daylight_scan_tier,
    load_reference,
    parse_object_key,
    parse_utc,
    receipt_path_for_key,
    scalar_attribute,
    verify_receipt,
)

STATIONS = tuple(DAYLIGHT_PREFLIGHT_ALL_STATION_LZA_DEG)
STRICT_STATIONS = tuple(DAYLIGHT_PREFLIGHT_GOOD_STATION_LZA_DEG)
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
DEFAULT_RUN_DIR = ROOT / "data" / "raw" / "goes18_dsr_prospective_capture_v1"


class AuditError(RuntimeError):
    """Raised when sample identity or raw receipt content fails validation."""


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def read_ledger(run_dir: Path) -> tuple[list[dict[str, Any]], str]:
    paths = sorted((run_dir / "ledger").glob("events_*.jsonl"))
    if not paths:
        raise AuditError("collector ledger is missing")
    events: list[dict[str, Any]] = []
    digest = hashlib.sha256()
    for path_index, path in enumerate(paths):
        raw = path.read_bytes()
        digest.update(path.name.encode("utf-8"))
        digest.update(b"\0")
        digest.update(raw)
        lines = raw.splitlines(keepends=True)
        for line_index, line in enumerate(lines):
            if not line.strip():
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError as exc:
                final_partial = (
                    path_index == len(paths) - 1
                    and line_index == len(lines) - 1
                    and not line.endswith(b"\n")
                )
                if final_partial:
                    continue
                raise AuditError(f"malformed non-tail ledger line in {path.name}") from exc
            if not isinstance(event, dict):
                raise AuditError(f"ledger line is not an object in {path.name}")
            events.append(event)
    return events, digest.hexdigest()


def json_object(path: Path) -> tuple[dict[str, Any], str]:
    raw = path.read_bytes()
    value = json.loads(raw)
    if not isinstance(value, dict):
        raise AuditError(f"expected a JSON object in {path}")
    return value, sha256_bytes(raw)


def require_matrix(value: Any, *, name: str) -> list[list[int]]:
    if not isinstance(value, list) or len(value) != 5:
        raise AuditError(f"{name} must have five rows")
    result: list[list[int]] = []
    for row in value:
        if not isinstance(row, list) or len(row) != 5:
            raise AuditError(f"{name} must have five columns per row")
        try:
            result.append([int(item) for item in row])
        except (TypeError, ValueError) as exc:
            raise AuditError(f"{name} contains a non-integer value") from exc
    return result


def valid_pixel_count(
    receipt: dict[str, Any], station: str, *, fill_value: int, scale: float, offset: float
) -> dict[str, int]:
    item = receipt["station_windows"][station]
    raw_dsr = require_matrix(item.get("raw_dsr_5x5"), name=f"{station}.raw_dsr_5x5")
    raw_dqf = require_matrix(item.get("raw_dqf_5x5"), name=f"{station}.raw_dqf_5x5")
    good = 0
    dqf_zero = 0
    nonfill = 0
    for dsr_row, dqf_row in zip(raw_dsr, raw_dqf, strict=True):
        for raw_value, quality in zip(dsr_row, dqf_row, strict=True):
            if quality == 0:
                dqf_zero += 1
            if raw_value != fill_value:
                nonfill += 1
            decoded = raw_value * scale + offset
            if quality == 0 and raw_value != fill_value and math.isfinite(decoded):
                good += 1
    if int(item.get("dqf_zero_pixels", -1)) != dqf_zero:
        raise AuditError(f"{station} DQF count disagrees with preserved raw grid")
    if int(item.get("fill_pixels", -1)) != 25 - nonfill:
        raise AuditError(f"{station} fill count disagrees with preserved raw grid")
    return {"usable_pixels": good, "dqf_zero_pixels": dqf_zero, "nonfill_pixels": nonfill}


def validate_receipt(
    run_dir: Path,
    key: str,
    accepted_event: dict[str, Any],
    expected_tier: str,
    reference: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any]]:
    path = receipt_path_for_key(run_dir, key)
    receipt, receipt_digest = json_object(path)
    if not verify_receipt(receipt):
        raise AuditError(f"receipt integrity hash failed: {key}")
    if receipt.get("experiment_id") != "goes18_dsr_prospective_capture_v1":
        raise AuditError(f"unexpected experiment identity: {key}")
    if receipt.get("object_key") != key:
        raise AuditError(f"receipt key mismatch: {key}")
    if receipt.get("receipt_sha256") != accepted_event.get("receipt_sha256"):
        raise AuditError(f"accepted ledger event does not bind this receipt: {key}")
    if not SHA256_RE.fullmatch(str(accepted_event.get("receipt_sha256", ""))):
        raise AuditError(f"invalid accepted-event receipt hash: {key}")

    parsed = parse_object_key(key)
    scan = receipt.get("scan", {})
    if (
        scan.get("scan_start_utc") != parsed["scan_start_utc"]
        or scan.get("scan_end_utc") != parsed["scan_end_utc"]
    ):
        raise AuditError(f"scan interval disagrees with object identity: {key}")
    if daylight_scan_tier(key, reference) != expected_tier:
        raise AuditError(f"scan does not belong to the registered {expected_tier} stratum: {key}")

    windows = receipt.get("station_windows")
    if not isinstance(windows, dict) or set(windows) != set(STATIONS):
        raise AuditError(f"receipt does not contain the frozen eight station windows: {key}")
    dsr_attrs = receipt.get("source_metadata", {}).get("dsr_attributes", {})
    fill_value = int(scalar_attribute(dsr_attrs.get("_FillValue", 65535), name="DSR._FillValue"))
    scale = float(scalar_attribute(dsr_attrs.get("scale_factor", 1.0), name="DSR.scale_factor"))
    offset = float(scalar_attribute(dsr_attrs.get("add_offset", 0.0), name="DSR.add_offset"))
    station_counts = {
        station: valid_pixel_count(
            receipt, station, fill_value=fill_value, scale=scale, offset=offset
        )
        for station in STATIONS
    }

    scan_end = parse_utc(parsed["scan_end_utc"])
    retrieval = receipt.get("retrieval", {})
    retrieval_end = parse_utc(str(retrieval.get("end_utc")))
    first_listing = parse_utc(
        str(receipt.get("s3_listing", {}).get("first_observed_listing_utc"))
    )
    retrieval_lag = (retrieval_end - scan_end).total_seconds()
    listing_lag = (first_listing - scan_end).total_seconds()
    recorded_retrieval_lag = float(retrieval.get("lag_from_scan_end_seconds"))
    if abs(recorded_retrieval_lag - retrieval_lag) > 0.002:
        raise AuditError(f"retrieval lag disagrees with receipt timestamps: {key}")
    geometry = {}
    midpoint = parse_utc(parsed["scan_start_utc"]) + (
        scan_end - parse_utc(parsed["scan_start_utc"])
    ) / 2
    from scripts.research.collect_goes18_dsr_prospective_v1 import solar_zenith_deg

    for station in STATIONS:
        config = reference["station_configs"][station]
        sza = solar_zenith_deg(
            midpoint, float(config["latitude"]), float(config["longitude"])
        )
        lza = float(DAYLIGHT_PREFLIGHT_ALL_STATION_LZA_DEG[station])
        geometry[station] = {
            "sza_deg": round(sza, 3),
            "solar_elevation_deg": round(90 - sza, 3),
            "lza_deg": lza,
            "production_geometry": sza <= 90 and lza <= 90,
            "strict_good_geometry": (
                station in STRICT_STATIONS
                and lza <= 70
                and 90 - sza > 25
                and sza <= 70
            ),
        }
    return receipt, {
        "object_key": key,
        "receipt_sha256": receipt["receipt_sha256"],
        "receipt_file_sha256": receipt_digest,
        "scan_start_utc": parsed["scan_start_utc"],
        "scan_end_utc": parsed["scan_end_utc"],
        "first_local_listing_utc": first_listing.isoformat().replace("+00:00", "Z"),
        "first_listing_lag_seconds": round(listing_lag, 3),
        "retrieval_end_utc": retrieval_end.isoformat().replace("+00:00", "Z"),
        "retrieval_lag_seconds": round(retrieval_lag, 3),
        "station_window_counts": station_counts,
        "station_geometry": geometry,
    }


def distribution(values: list[float]) -> dict[str, int | float | None]:
    if not values:
        return {"count": 0, "min": None, "median": None, "max": None}
    ordered = sorted(values)
    return {
        "count": len(ordered),
        "min": ordered[0],
        "median": ordered[(len(ordered) - 1) // 2]
        if len(ordered) % 2
        else (ordered[len(ordered) // 2 - 1] + ordered[len(ordered) // 2]) / 2,
        "max": ordered[-1],
    }


def audit_preflight(run_dir: Path) -> dict[str, Any]:
    run_dir = run_dir.resolve()
    events, ledger_digest = read_ledger(run_dir)
    start, _ = daylight_preflight_events(events)
    if start is None:
        raise AuditError("daylight preflight has not been armed")
    sample = next(
        (
            event
            for event in events
            if event.get("event") == "daylight_preflight_sample_complete"
            and event.get("preflight_id") == DAYLIGHT_PREFLIGHT_ID
        ),
        None,
    )
    start_utc = str(start["time_utc"])
    base_keys = {
        "strict_good": list((sample or {}).get("strict_good_sample_object_keys", [])),
        "sza_edge": list((sample or {}).get("sza_edge_sample_object_keys", [])),
    }
    expected = {
        "strict_good": DAYLIGHT_PREFLIGHT_TARGET_SCAN_COUNT,
        "sza_edge": DAYLIGHT_PREFLIGHT_EDGE_SCAN_COUNT,
    }
    if sample is None or any(len(base_keys[tier]) != expected[tier] for tier in expected):
        return {
            "schema_version": 1,
            "preflight_id": DAYLIGHT_PREFLIGHT_ID,
            "status": "incomplete",
            "reason": "registered 12 strict plus 3 SZA-edge accepted scans are not complete",
            "sample_counts": {tier: len(keys) for tier, keys in base_keys.items()},
            "ledger_sha256": ledger_digest,
        }
    all_keys = base_keys["strict_good"] + base_keys["sza_edge"]
    if len(set(all_keys)) != len(all_keys):
        raise AuditError("sample strata contain duplicate or overlapping object keys")

    accepted: dict[str, dict[str, Any]] = {}
    for event in events:
        key = event.get("object_key")
        if (
            event.get("event") == "object_accepted"
            and key in all_keys
            and parse_utc(str(event.get("time_utc"))) >= parse_utc(start_utc)
        ):
            accepted[str(key)] = event
    reference, reference_sha = load_reference()
    strict_rows = []
    edge_rows = []
    for tier, target, output in (
        ("strict_good", base_keys["strict_good"], strict_rows),
        ("sza_edge", base_keys["sza_edge"], edge_rows),
    ):
        for key in target:
            event = accepted.get(key)
            if event is None:
                raise AuditError(f"sample key lacks a post-arm accepted event: {key}")
            _, row = validate_receipt(run_dir, key, event, tier, reference)
            output.append(row)
    strict_rows.sort(key=lambda row: (row["scan_end_utc"], row["object_key"]))
    edge_rows.sort(key=lambda row: (row["scan_end_utc"], row["object_key"]))

    station_summary = {}
    for station in STATIONS:
        strict_counts = [
            row["station_window_counts"][station]["usable_pixels"]
            for row in strict_rows
            if row["station_geometry"][station]["strict_good_geometry"]
        ]
        edge_counts = [
            row["station_window_counts"][station]["usable_pixels"]
            for row in edge_rows
            if row["station_geometry"][station]["production_geometry"]
        ]
        station_summary[station] = {
            "strict_usable_scan_count": sum(count >= 13 for count in strict_counts),
            "strict_scan_count": len(strict_counts),
            "strict_usable_pixel_counts": strict_counts,
            "sza_edge_usable_pixel_counts": edge_counts,
            "sza_edge_scan_count": len(edge_counts),
        }

    reserved_dsr = sum(
        int(event.get("expected_bytes", 0))
        for event in events
        if event.get("event") == "transfer_reserved"
        and event.get("category") == "dsr_range_payload"
        and parse_utc(str(event.get("time_utc"))) >= parse_utc(start_utc)
    )
    station_pass = sum(
        station in STRICT_STATIONS
        and station_summary[station]["strict_usable_scan_count"] >= 9
        for station in STATIONS
    ) >= 6
    timely_count = sum(
        0 <= row["retrieval_lag_seconds"] <= 600 for row in strict_rows
    )
    timing_pass = timely_count >= 9
    sample_pass = len(strict_rows) == 12 and len(edge_rows) == 3
    cap_pass = reserved_dsr <= DAYLIGHT_PREFLIGHT_CAP_BYTES
    passed = sample_pass and cap_pass and station_pass and timing_pass
    return {
        "schema_version": 1,
        "preflight_id": DAYLIGHT_PREFLIGHT_ID,
        "status": "passed" if passed else "failed",
        "qualification_outcome": "passed" if passed else "failed",
        "criteria": {
            "strict_good_scans": "12 unique accepted scans; all seven eligible station centers meet LZA<=70, solar elevation>25, SZA<=70",
            "sza_edge_scans": "3 unique accepted scans with at least one eligible station center at 65<=SZA<=90",
            "usable_station_window": "at least 13 of 25 raw pixels have DQF=0, DSR raw value not fill, and finite decoded flux",
            "station_coverage": "at least 6 of 7 eligible stations usable on at least 9 of 12 strict scans",
            "receipt_timing": "at least 9 of 12 strict accepted receipts complete within 600 seconds of scan end",
            "range_reservation_cap_bytes": DAYLIGHT_PREFLIGHT_CAP_BYTES,
        },
        "checks": {
            "sample_complete": sample_pass,
            "additional_dsr_range_cap": cap_pass,
            "eligible_station_coverage": station_pass,
            "strict_receipt_timing": timing_pass,
            "strict_receipts_within_600_seconds": timely_count,
            "eligible_stations_passing": sum(
                station in STRICT_STATIONS
                and station_summary[station]["strict_usable_scan_count"] >= 9
                for station in STATIONS
            ),
            "additional_dsr_range_reserved_bytes": reserved_dsr,
        },
        "sample_counts": {"strict_good": len(strict_rows), "sza_edge": len(edge_rows)},
        "station_summary": station_summary,
        "strict_good_scans": strict_rows,
        "sza_edge_scans": edge_rows,
        "strict_first_listing_lag_seconds": distribution(
            [row["first_listing_lag_seconds"] for row in strict_rows]
        ),
        "strict_retrieval_lag_seconds": distribution(
            [row["retrieval_lag_seconds"] for row in strict_rows]
        ),
        "sza_edge_first_listing_lag_seconds": distribution(
            [row["first_listing_lag_seconds"] for row in edge_rows]
        ),
        "sza_edge_retrieval_lag_seconds": distribution(
            [row["retrieval_lag_seconds"] for row in edge_rows]
        ),
        "reference_sha256": reference_sha,
        "ledger_sha256": ledger_digest,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, default=DEFAULT_RUN_DIR)
    parser.add_argument(
        "--output",
        type=Path,
        help="JSON output path; defaults to audits/daylight_preflight_qualification_v1.json",
    )
    args = parser.parse_args(argv)
    result = audit_preflight(args.run_dir)
    output = args.output or (
        args.run_dir / "audits" / "daylight_preflight_qualification_v1.json"
    )
    atomic_write_json(output, result)
    print(json.dumps({"audit_path": str(output), "result": result}, indent=2))
    return 0 if result["status"] == "passed" else (2 if result["status"] == "incomplete" else 1)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AuditError, OSError, ValueError, KeyError, TypeError) as exc:
        print(f"daylight preflight audit failed closed: {type(exc).__name__}: {exc}", file=sys.stderr)
        raise SystemExit(3)
