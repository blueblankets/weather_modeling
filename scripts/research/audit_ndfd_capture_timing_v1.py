"""Reproducibly audit NDFD receipt timing against GRIB cycles and LST windows.

This source-integrity utility does not read labels, Kalshi prices, or scores.
It performs a full parser reparse by default, verifies that an alignment file
contains exactly the audited object set, and writes timestamped JSON artifacts.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import statistics
import sys
import tempfile
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.research import ndfd_edited_maxt_c1b_v1 as ndfd

UTC = timezone.utc
DERIVED_ROOT = ndfd.ROOT / "data" / "derived" / "ndfd_edited_maxt_c1b_v1"


def parse_time(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"timestamp must include a timezone: {value}")
    return parsed.astimezone(UTC)


def latest_objects(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    latest: dict[str, dict[str, Any]] = {}
    for entry in entries:
        if entry.get("entry_type") in {"OBJECT_READY", "OBJECT_REPAIRED"}:
            latest[entry["key"]] = entry
    return [latest[key] for key in sorted(latest)]


def cycle_clock_rows(objects: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = []
    for entry in objects:
        parsed = entry["parsed"]
        issue = parse_time(parsed["wmo"]["issue_time_utc"])
        reference = parse_time(parsed["bands"][0]["forecast_reference_time_utc"])
        receipt = parse_time(entry["source_receipt_utc"])
        early_minutes = (reference - receipt).total_seconds() / 60
        rows.append({
            "issue_time_utc": ndfd.iso_utc(issue),
            "key": entry["key"],
            "receipt_before_reference_minutes": early_minutes if early_minutes > 0 else None,
            "receipt_utc": ndfd.iso_utc(receipt),
            "reference_minus_issue_minutes": (reference - issue).total_seconds() / 60,
            "reference_time_utc": ndfd.iso_utc(reference),
        })
    return rows


def summarize_receipt_window(
    rows: list[dict[str, Any]], event_date: str
) -> dict[str, Any]:
    selected = [
        row for row in rows
        if row.get("record_type") != "manifest"
        and row.get("event_date_if_unambiguous") == event_date
    ]
    if not selected:
        raise ValueError(f"alignment has no unambiguous rows for {event_date}")
    before = during = after = 0
    remaining_hours = []
    for row in selected:
        receipt = parse_time(row["successful_get_receipt_utc"])
        start = parse_time(row["interval_start_utc"])
        end = parse_time(row["interval_end_utc"])
        if receipt < start:
            before += 1
        elif receipt < end:
            during += 1
        else:
            after += 1
        remaining_hours.append((end - receipt).total_seconds() / 3600)
    return {
        "event_date_fixed_lstd": event_date,
        "hours_from_receipt_to_interval_end": {
            "max": max(remaining_hours),
            "median": statistics.median(remaining_hours),
            "min": min(remaining_hours),
        },
        "receipt_at_or_after_interval_end": after,
        "receipt_before_interval_start": before,
        "receipt_during_interval": during,
        "receipt_window_rule": "before: receipt < start; during: start <= receipt < end; at/after end: receipt >= end",
        "row_count": len(selected),
    }


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = (json.dumps(payload, indent=2, sort_keys=True) + "\n").encode("utf-8")
    fd, temp_name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_name, path)
    finally:
        if os.path.exists(temp_name):
            os.unlink(temp_name)


def run(config_path: Path, alignment_path: Path, event_date: str, stamp: str, reparse: bool = True) -> dict[str, Any]:
    if not re.fullmatch(r"\d{8}T\d{6}Z", stamp):
        raise ValueError("stamp must use YYYYMMDDTHHMMSSZ")
    config_path = config_path if config_path.is_absolute() else ndfd.ROOT / config_path
    alignment_path = alignment_path if alignment_path.is_absolute() else ndfd.ROOT / alignment_path
    config = ndfd.load_config(config_path)
    capture = ndfd.audit(config, repo_root=ndfd.ROOT, reparse=reparse)
    ledger = ndfd.HashChainLedger(ndfd.resolve_path(config, "ledger_path"))
    objects = latest_objects(ledger.entries)
    if len(objects) != capture["unique_verified_objects"]:
        raise RuntimeError("ledger object set changed during audit")
    if (ledger.entries[-1]["entry_hash"] if ledger.entries else None) != capture["ledger_tail_sha256"]:
        raise RuntimeError("ledger changed during audit")

    alignment_rows = read_jsonl(alignment_path)
    if not alignment_rows or alignment_rows[0].get("record_type") != "manifest":
        raise ValueError("alignment JSONL is missing its manifest")
    manifest = alignment_rows[0]
    config_digest = hashlib.sha256(config_path.read_bytes()).hexdigest()
    if manifest.get("source_config_sha256") != config_digest:
        raise RuntimeError("alignment config identity does not match the requested config")
    if manifest.get("labels_or_market_data_read") is not False:
        raise RuntimeError("alignment manifest does not prove source-only scope")
    alignment_object_hashes: dict[str, str] = {}
    for row in alignment_rows[1:]:
        key = row["source_object_key"]
        digest = row["source_object_sha256"]
        if key in alignment_object_hashes and alignment_object_hashes[key] != digest:
            raise RuntimeError(f"alignment contains conflicting hashes for {key}")
        alignment_object_hashes[key] = digest
    audited_hashes = {entry["key"]: entry["sha256"] for entry in objects}
    if alignment_object_hashes != audited_hashes:
        raise RuntimeError("alignment object identities do not match the audited capture")
    alignment_hash = hashlib.sha256(alignment_path.read_bytes()).hexdigest()

    capture_name = f"capture_audit_asof_{stamp}.json"
    cycle_name = f"grib_cycle_clock_audit_asof_{stamp}.json"
    receipt_name = f"receipt_interval_timing_asof_{stamp}.json"
    capture_path = DERIVED_ROOT / capture_name
    cycle_path = DERIVED_ROOT / cycle_name
    receipt_path = DERIVED_ROOT / receipt_name
    if any(path.exists() for path in (capture_path, cycle_path, receipt_path)):
        raise FileExistsError("refusing to overwrite an existing as-of audit artifact")

    atomic_json(capture_path, capture)
    clock_rows = cycle_clock_rows(objects)
    early = [row["receipt_before_reference_minutes"] for row in clock_rows if row["receipt_before_reference_minutes"] is not None]
    clock_audit = {
        "audit_completed_utc": ndfd.iso_utc(datetime.now(UTC)),
        "capture_audit_path": capture_path.relative_to(ndfd.ROOT).as_posix(),
        "interpretation": "GRIB reference time labels a production cycle, not local first availability. Use successful local GET receipt as the as-of cutoff; this does not establish first-public availability or forecast accuracy.",
        "labels_or_market_data_read": False,
        "ledger_entries": capture["ledger_entries"],
        "ledger_tail_sha256": capture["ledger_tail_sha256"],
        "measure": "first local successful GET receipt versus GRIB forecast reference time and WMO issue time",
        "object_count": len(objects),
        "raw_rows": clock_rows,
        "receipt_at_or_after_reference_count": len(clock_rows) - len(early),
        "receipt_before_reference_count": len(early),
        "receipt_before_reference_early_minutes": {
            "max": max(early) if early else None,
            "min": min(early) if early else None,
        },
        "reference_minus_issue_minutes_unique": sorted({row["reference_minus_issue_minutes"] for row in clock_rows}),
        "schema_version": 1,
        "verified_raw_bytes": capture["verified_bytes"],
    }
    receipt = summarize_receipt_window(alignment_rows, event_date)
    receipt.update({
        "as_of_utc": max(entry["source_receipt_utc"] for entry in objects),
        "interpretation": "Source timing only for prospective local GET receipts; this does not establish first-public availability or forecast skill.",
        "labels_or_market_data_read": False,
        "missed_asof_key_count_on_finalized_utc_dates": capture["missed_asof_key_count"],
        "schema_version": 1,
        "source_alignment_path": alignment_path.relative_to(ndfd.ROOT).as_posix(),
        "source_alignment_sha256": alignment_hash,
        "source_ledger_tail_sha256": capture["ledger_tail_sha256"],
        "source_ready_object_count": capture["unique_verified_objects"],
        "source_verified_bytes": capture["verified_bytes"],
    })
    atomic_json(cycle_path, clock_audit)
    atomic_json(receipt_path, receipt)
    return {
        "capture_audit_path": capture_path.relative_to(ndfd.ROOT).as_posix(),
        "cycle_clock_audit_path": cycle_path.relative_to(ndfd.ROOT).as_posix(),
        "receipt_timing_path": receipt_path.relative_to(ndfd.ROOT).as_posix(),
        "object_count": capture["unique_verified_objects"],
        "verified_bytes": capture["verified_bytes"],
        "ledger_tail_sha256": capture["ledger_tail_sha256"],
        "alignment_sha256": alignment_hash,
        "receipt_summary": receipt,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=ndfd.DEFAULT_CONFIG)
    parser.add_argument("--alignment", type=Path, required=True)
    parser.add_argument("--event-date", required=True, help="fixed-LST event date, YYYY-MM-DD")
    parser.add_argument("--stamp", required=True, help="artifact suffix, YYYYMMDDTHHMMSSZ")
    parser.add_argument("--no-reparse", action="store_true", help="hash-only audit mode")
    args = parser.parse_args()
    print(json.dumps(run(args.config, args.alignment, args.event_date, args.stamp, not args.no_reparse), indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
