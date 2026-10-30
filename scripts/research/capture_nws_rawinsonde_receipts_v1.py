#!/usr/bin/env python3
"""Bounded live receipt capture for the public NWS rawinsonde feed.

Only feed/snapshot metadata, hashes, WMO station IDs, report types, and WMO
time groups are persisted. Snapshot contents and sounding measurements are
discarded after parsing in memory.
"""

from __future__ import annotations

import argparse
import datetime as dt
import email.utils
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any

from audit_nws_rawinsonde_source_v1 import (
    FEED,
    INDEX_RE,
    INDEX_URL,
    NETWORK_SITES,
    NONNETWORK_NEARBY,
    REPORT_RE,
    request_bytes,
    utc_now,
)


def parse_listing(body: bytes, reference_time: dt.datetime) -> list[dict[str, Any]]:
    text = body.decode("ascii", errors="replace")
    rows: list[dict[str, Any]] = []
    for line in text.splitlines():
        match = INDEX_RE.search(line)
        if not match:
            continue
        _, month_name, day_number, clock, name = match.groups()
        month = dt.datetime.strptime(month_name, "%b").month
        day = int(day_number)
        hour, minute = map(int, clock.split(":"))
        candidates = []
        for year in (reference_time.year - 1, reference_time.year, reference_time.year + 1):
            try:
                candidates.append(
                    dt.datetime(year, month, day, hour, minute, tzinfo=dt.timezone.utc)
                )
            except ValueError:
                pass
        if not candidates:
            continue
        parsed = min(candidates, key=lambda value: abs(value - reference_time))
        rows.append({"name": name, "index_time_utc": parsed})
    return rows


def append_jsonl(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n")
        stream.flush()
        os.fsync(stream.fileno())


def atomic_json(path: Path, value: dict[str, Any]) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--duration-hours", type=float, default=24.0)
    parser.add_argument("--interval-seconds", type=int, default=300)
    parser.add_argument("--output-dir", required=True)
    args = parser.parse_args()
    if args.duration_hours <= 0 or args.interval_seconds < 30:
        parser.error("duration must be positive and polling interval at least 30 seconds")

    output_dir = Path(args.output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    polls_path = output_dir / "poll_receipts.jsonl"
    snapshots_path = output_dir / "snapshot_receipts.jsonl"
    state_path = output_dir / "state.json"
    run_started = dt.datetime.now(dt.timezone.utc)
    run_id = run_started.strftime("%Y%m%dT%H%M%SZ")
    monotonic_deadline = time.monotonic() + args.duration_hours * 3600
    already_seen: set[str] = set()
    if state_path.exists():
        try:
            existing = json.loads(state_path.read_text(encoding="utf-8"))
            already_seen.update(existing.get("seen_snapshot_names", []))
        except (OSError, json.JSONDecodeError):
            pass
    site_by_wmo = {
        wmo: {"icao": site["icao"], "site_name": site["name"]}
        for wmo, site in NETWORK_SITES.items()
    }
    wanted_wmo = set(NETWORK_SITES) | set(NONNETWORK_NEARBY)
    # The directory index rounds file timestamps to minutes. Keep a small
    # startup cushion so the latest published five-minute snapshot is not
    # skipped when the collector starts just after its rounded minute.
    lead_seconds = max(args.interval_seconds, 360)
    poll_number = 0
    snapshot_count = 0
    error_count = 0

    atomic_json(
        output_dir / "run.json",
        {
            "schema_version": 1,
            "run_id": run_id,
            "run_started_utc": run_started.isoformat().replace("+00:00", "Z"),
            "planned_end_utc": (run_started + dt.timedelta(hours=args.duration_hours)).isoformat().replace("+00:00", "Z"),
            "duration_hours": args.duration_hours,
            "interval_seconds": args.interval_seconds,
            "feed_index_url": INDEX_URL,
            "profile_values_persisted": False,
        },
    )

    while time.monotonic() < monotonic_deadline:
        poll_number += 1
        poll_started = utc_now()
        try:
            index_body, index_meta = request_bytes(INDEX_URL)
            reference = email.utils.parsedate_to_datetime(index_meta["http_date"]).astimezone(dt.timezone.utc)
            entries = parse_listing(index_body, reference)
            # Re-read one recent file on the first poll so the log contains a
            # local receipt at monitor start. Later polls fetch only new names.
            recent_cutoff = run_started - dt.timedelta(seconds=lead_seconds)
            pending = [
                row for row in entries
                if row["index_time_utc"] >= recent_cutoff and row["name"] not in already_seen
            ]
            new_names: list[str] = []
            for item in sorted(pending, key=lambda row: row["index_time_utc"]):
                body, metadata = request_bytes(FEED + item["name"])
                text = body.decode("ascii", errors="replace")
                headers: list[dict[str, Any]] = []
                for match in REPORT_RE.finditer(text):
                    report_type, time_group, wmo = match.groups()
                    if wmo not in wanted_wmo:
                        continue
                    site = site_by_wmo.get(wmo)
                    headers.append(
                        {
                            "report_type": report_type,
                            "time_group_yyggi": time_group,
                            "wmo": wmo,
                            "icao": site["icao"] if site else None,
                            "site_name": site["site_name"] if site else NONNETWORK_NEARBY.get(wmo),
                        }
                    )
                append_jsonl(
                    snapshots_path,
                    {
                        "run_id": run_id,
                        "snapshot_name": item["name"],
                        "index_time_utc": item["index_time_utc"].isoformat().replace("+00:00", "Z"),
                        **metadata,
                        "matching_report_headers": headers,
                    },
                )
                already_seen.add(item["name"])
                new_names.append(item["name"])
                snapshot_count += 1
                atomic_json(state_path, {"seen_snapshot_names": sorted(already_seen), "updated_utc": utc_now()})
            append_jsonl(
                polls_path,
                {
                    "run_id": run_id,
                    "poll_number": poll_number,
                    "poll_started_utc": poll_started,
                    "index_receipt": index_meta,
                    "indexed_snapshot_count": len(entries),
                    "new_snapshot_names": new_names,
                    "error": None,
                },
            )
        except Exception as exc:
            error_count += 1
            append_jsonl(
                polls_path,
                {
                    "run_id": run_id,
                    "poll_number": poll_number,
                    "poll_started_utc": poll_started,
                    "error": f"{type(exc).__name__}: {exc}",
                },
            )
        remaining = monotonic_deadline - time.monotonic()
        if remaining <= 0:
            break
        time.sleep(min(args.interval_seconds, remaining))

    summary = {
        "run_id": run_id,
        "started_utc": run_started.isoformat().replace("+00:00", "Z"),
        "stopped_utc": utc_now(),
        "poll_count": poll_number,
        "snapshot_count": snapshot_count,
        "poll_error_count": error_count,
        "seen_snapshot_count": len(already_seen),
    }
    atomic_json(output_dir / "complete.json", summary)
    print(json.dumps(summary, sort_keys=True), flush=True)
    return 0 if error_count == 0 else 2


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"capture failed: {exc}", file=sys.stderr)
        raise
