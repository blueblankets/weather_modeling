#!/usr/bin/env python3
"""Audit local listing-poll continuity against GOES-18 CSM object receipts.

This audit separates long gaps in the local collector's successful S3 listing
polls from the time between scan end and local discovery. S3 LastModified and
the first local listing are not treated as proof of first public availability.
"""

from __future__ import annotations

import argparse
import bisect
import hashlib
import json
import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def parse_utc(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)


def seconds_after(later: str, earlier: str) -> float:
    return (parse_utc(later) - parse_utc(earlier)).total_seconds()


def distribution(values: list[float]) -> dict[str, int | float] | None:
    ordered = sorted(values)
    if not ordered:
        return None
    count = len(ordered)
    return {
        "count": count,
        "min_seconds": round(ordered[0], 3),
        "median_seconds": round((ordered[(count - 1) // 2] + ordered[count // 2]) / 2, 3),
        "p90_nearest_rank_seconds": round(ordered[math.ceil(0.9 * count) - 1], 3),
        "max_seconds": round(ordered[-1], 3),
    }


def read_ledger(path: Path) -> tuple[list[dict[str, Any]], str, bool]:
    raw = path.read_bytes()
    lines = raw.splitlines(keepends=True)
    ignored_tail = bool(lines and not lines[-1].endswith((b"\n", b"\r")))
    if ignored_tail:
        lines = lines[:-1]
    records = [json.loads(line) for line in lines if line.strip()]
    return records, hashlib.sha256(raw).hexdigest(), ignored_tail


def poll_groups(records: list[dict[str, Any]], group_seconds: float) -> list[list[datetime]]:
    times = sorted(
        parse_utc(str(row["recorded_at_utc"]))
        for row in records
        if row.get("event_type") == "listing"
        and row.get("status") == "accepted"
        and row.get("recorded_at_utc")
    )
    groups: list[list[datetime]] = []
    for stamp in times:
        if not groups or (stamp - groups[-1][-1]).total_seconds() > group_seconds:
            groups.append([stamp])
        else:
            groups[-1].append(stamp)
    return groups


def closest_poll_group(
    stamp: datetime, starts: list[datetime], tolerance_seconds: float
) -> int | None:
    right = bisect.bisect_left(starts, stamp)
    candidates = [index for index in (right - 1, right) if 0 <= index < len(starts)]
    if not candidates:
        return None
    nearest = min(candidates, key=lambda index: abs((starts[index] - stamp).total_seconds()))
    if abs((starts[nearest] - stamp).total_seconds()) > tolerance_seconds:
        return None
    return nearest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--poll-group-seconds", type=float, default=5.0)
    parser.add_argument("--poll-gap-seconds", type=float, default=90.0)
    args = parser.parse_args()

    ledger_path = args.capture_root / "capture_ledger.jsonl"
    manifest_path = args.capture_root / "capture_manifest.json"
    records, ledger_sha256, ignored_tail = read_ledger(ledger_path)
    manifest_bytes = manifest_path.read_bytes()
    manifest = json.loads(manifest_bytes)
    groups = poll_groups(records, args.poll_group_seconds)
    starts = [group[0] for group in groups]

    gaps = []
    for index in range(1, len(starts)):
        duration = (starts[index] - starts[index - 1]).total_seconds()
        if duration > args.poll_gap_seconds:
            gaps.append({
                "from_poll_utc": starts[index - 1].isoformat().replace("+00:00", "Z"),
                "to_poll_utc": starts[index].isoformat().replace("+00:00", "Z"),
                "gap_seconds": round(duration, 3),
            })

    capture_start = str(manifest["capture_start_utc"])
    scans = [
        row for row in records
        if row.get("event_type") == "accepted"
        and row.get("status") == "accepted"
        and row.get("scan_start_utc")
        and str(row["scan_start_utc"]) >= capture_start
        and row.get("scan_end_utc")
        and row.get("first_listed_at_local_utc")
    ]

    all_listing_lags: list[float] = []
    continuous_listing_lags: list[float] = []
    continuous_mtime_lags: list[float] = []
    get_after_listing: list[float] = []
    after_gap = 0
    unmatched = 0
    outliers: list[dict[str, Any]] = []
    for row in scans:
        listed = str(row["first_listed_at_local_utc"])
        end = str(row["scan_end_utc"])
        all_listing_lags.append(seconds_after(listed, end))
        if row.get("retrieved_at_utc"):
            get_after_listing.append(seconds_after(str(row["retrieved_at_utc"]), listed))
        poll_index = closest_poll_group(parse_utc(listed), starts, tolerance_seconds=5.0)
        if poll_index is None:
            unmatched += 1
            continue
        poll_gap = (
            (starts[poll_index] - starts[poll_index - 1]).total_seconds()
            if poll_index > 0 else None
        )
        if poll_gap is not None and poll_gap > args.poll_gap_seconds:
            after_gap += 1
            outliers.append({
                "source_key": row.get("source_key", row.get("key")),
                "scan_end_utc": end,
                "first_listed_at_local_utc": listed,
                "preceding_poll_gap_seconds": round(poll_gap, 3),
                "scan_end_to_listing_seconds": round(seconds_after(listed, end), 3),
            })
        elif poll_gap is not None:
            continuous_listing_lags.append(seconds_after(listed, end))
            if row.get("s3_last_modified_utc"):
                continuous_mtime_lags.append(
                    seconds_after(listed, str(row["s3_last_modified_utc"]))
                )
        else:
            unmatched += 1

    gaps.sort(key=lambda item: item["gap_seconds"], reverse=True)
    outliers.sort(key=lambda item: item["scan_end_to_listing_seconds"], reverse=True)
    result = {
        "schema_version": 1,
        "experiment_id": str(manifest["experiment_id"]),
        "audited_at_utc": datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
        "capture_window_utc": {
            "start": capture_start,
            "end": str(manifest["capture_end_utc"]),
        },
        "manifest_snapshot": {
            "status": manifest.get("status"),
            "accepted_objects": manifest.get("accepted_objects"),
            "accepted_bytes": manifest.get("accepted_bytes"),
            "last_poll_finished_at_utc": manifest.get("last_poll_finished_at_utc"),
        },
        "ledger_sha256": ledger_sha256,
        "manifest_sha256": hashlib.sha256(manifest_bytes).hexdigest(),
        "ignored_unterminated_ledger_tail": ignored_tail,
        "poll_grouping": {
            "accepted_listing_records": sum(
                row.get("event_type") == "listing" and row.get("status") == "accepted"
                for row in records
            ),
            "listing_records_by_status": {
                status: sum(
                    row.get("event_type") == "listing" and row.get("status") == status
                    for row in records
                )
                for status in sorted({
                    str(row.get("status")) for row in records
                    if row.get("event_type") == "listing"
                })
            },
            "grouped_poll_count": len(groups),
            "grouping_gap_seconds": args.poll_group_seconds,
            "continuity_gap_threshold_seconds": args.poll_gap_seconds,
            "gaps_over_threshold_count": len(gaps),
            "gaps_over_threshold": gaps,
        },
        "post_launch_scan_receipts": {
            "accepted_scan_count": len(scans),
            "mapped_to_poll_gaps": after_gap,
            "unmatched_to_poll_group": unmatched,
            "first_local_listing_minus_scan_end_all": distribution(all_listing_lags),
            "first_local_listing_minus_scan_end_nominal_poll": distribution(continuous_listing_lags),
            "first_local_listing_minus_s3_last_modified_nominal_poll": distribution(continuous_mtime_lags),
            "completed_get_minus_first_local_listing": distribution(get_after_listing),
            "largest_gap_associated_receipts": outliers[:10],
        },
        "interpretation": (
            "The audit measures only this collector's successful listing cadence and local receipt records. "
            "It does not establish first-public source availability or upstream delay. Poll gaps confound "
            "scan-to-first-listing lag; nominal-poll subsets are descriptive, not a source-availability guarantee."
        ),
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    temporary = args.output.with_suffix(args.output.suffix + ".tmp")
    temporary.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temporary.replace(args.output)
    print(json.dumps({
        "output": str(args.output),
        "ledger_sha256": ledger_sha256,
        "accepted_scan_count": len(scans),
        "grouped_poll_count": len(groups),
        "gaps_over_threshold_count": len(gaps),
        "nominal_poll_scan_count": len(continuous_listing_lags),
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
