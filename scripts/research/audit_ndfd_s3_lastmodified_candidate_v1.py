"""Audit S3 LastModified timing as a candidate NDFD archive-version clock.

This is a source-only audit. It reads the existing NDFD collector ledger and
does not read labels, Kalshi prices, payouts, or model scores. LastModified is
reported as candidate object-storage timing, not adopted as first-public
availability evidence.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import statistics
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_LEDGER = ROOT / "data/raw/ndfd_edited_maxt_c1b_v1/collector_ledger.jsonl"
DEFAULT_OUTPUT_ROOT = ROOT / "data/derived/ndfd_edited_maxt_c1b_v1"

UTC = timezone.utc


def parse_utc(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"timestamp must include a timezone: {value}")
    return parsed.astimezone(UTC)


def iso_utc(value: datetime) -> str:
    return value.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def summarize(values: list[float]) -> dict[str, float]:
    return {
        "max": round(max(values), 6),
        "median": round(statistics.median(values), 6),
        "min": round(min(values), 6),
    }


def audit(ledger_path: Path) -> dict[str, Any]:
    ledger_bytes = ledger_path.read_bytes()
    entries = [
        json.loads(line)
        for line in ledger_bytes.decode("utf-8").splitlines()
        if line.strip()
    ]
    ready_events = [
        entry for entry in entries
        if entry.get("entry_type") in {"OBJECT_READY", "OBJECT_REPAIRED"}
    ]
    latest_by_key: dict[str, dict[str, Any]] = {}
    versions_by_key: dict[str, int] = {}
    for entry in ready_events:
        key = entry["key"]
        latest_by_key[key] = entry
        versions_by_key[key] = versions_by_key.get(key, 0) + 1
    if not latest_by_key:
        raise ValueError("ledger contains no ready NDFD objects")

    rows = []
    modified_after_issue = []
    receipt_after_modified = []
    reference_times = []
    for key in sorted(latest_by_key):
        entry = latest_by_key[key]
        parsed = entry["parsed"]
        issue = parse_utc(parsed["wmo"]["issue_time_utc"])
        reference = parse_utc(parsed["bands"][0]["forecast_reference_time_utc"])
        reference_times.append(reference)
        modified = parse_utc(entry["bucket_object_modified_utc"])
        receipt = parse_utc(entry["source_receipt_utc"])
        modified_lag = (modified - issue).total_seconds() / 60
        receipt_lag = (receipt - modified).total_seconds() / 60
        modified_after_issue.append(modified_lag)
        receipt_after_modified.append(receipt_lag)
        rows.append({
            "bucket_last_modified_utc": iso_utc(modified),
            "etag_from_listing_and_verified_get": entry["etag"],
            "grib_reference_time_utc": iso_utc(reference),
            "key": key,
            "last_modified_minus_issue_minutes": round(modified_lag, 6),
            "last_modified_minus_reference_minutes": round(
                (modified - reference).total_seconds() / 60, 6
            ),
            "local_get_receipt_utc": iso_utc(receipt),
            "local_receipt_minus_last_modified_minutes": round(receipt_lag, 6),
            "payload_sha256_at_local_receipt": entry["sha256"],
            "wmo_issue_time_utc": iso_utc(issue),
        })

    reference_times.sort()
    reference_gaps = [
        round((later - earlier).total_seconds() / 60, 6)
        for earlier, later in zip(reference_times, reference_times[1:])
    ]
    reference_gap_counts: dict[str, int] = {}
    for gap in reference_gaps:
        label = f"{gap:g}"
        reference_gap_counts[label] = reference_gap_counts.get(label, 0) + 1

    latest_entry = entries[-1]
    as_of_utc = (
        latest_entry.get("timestamp_utc")
        or latest_entry.get("ended_utc")
        or latest_entry.get("at_utc")
    )
    if not as_of_utc:
        raise ValueError("latest ledger entry has no audit timestamp")
    counts: dict[str, int] = {}
    for entry in entries:
        kind = entry.get("entry_type", "UNKNOWN")
        counts[kind] = counts.get(kind, 0) + 1
    return {
        "as_of_utc": as_of_utc,
        "input_ledger": ledger_path.relative_to(ROOT).as_posix(),
        "input_ledger_entries": len(entries),
        "input_ledger_sha256": hashlib.sha256(ledger_bytes).hexdigest(),
        "interpretation": (
            "Candidate S3 object-version storage clock only; not adopted as a "
            "first-public-availability rule. No labels, market data, payouts, "
            "or scores read."
        ),
        "latest_ready_object_count": len(rows),
        "ready_event_count": len(ready_events),
        "ready_event_type_counts": {
            kind: counts.get(kind, 0)
            for kind in ("OBJECT_READY", "OBJECT_REPAIRED")
        },
        "reference_time_gap_count_minutes": reference_gap_counts,
        "same_key_additional_ready_event_count": sum(
            count - 1 for count in versions_by_key.values()
        ),
        "summary_minutes": {
            "bucket_last_modified_minus_wmo_issue": summarize(modified_after_issue),
            "local_get_receipt_minus_bucket_last_modified": summarize(receipt_after_modified),
        },
        "rows": rows,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ledger", type=Path, default=DEFAULT_LEDGER)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = audit(args.ledger)
    as_of = parse_utc(result["as_of_utc"])
    output = args.output or (
        DEFAULT_OUTPUT_ROOT
        / f"s3_lastmodified_timing_candidate_asof_{as_of:%Y%m%dT%H%M%SZ}.json"
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({
        "output": output.relative_to(ROOT).as_posix(),
        "input_ledger_sha256": result["input_ledger_sha256"],
        "latest_ready_object_count": result["latest_ready_object_count"],
        "same_key_additional_ready_event_count": result["same_key_additional_ready_event_count"],
        "summary_minutes": result["summary_minutes"],
    }, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
