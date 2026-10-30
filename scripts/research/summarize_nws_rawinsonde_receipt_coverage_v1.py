#!/usr/bin/env python3
"""Summarize NWS rawinsonde capture receipts by site and nearest target station.

This operates on metadata-only receipt ledgers. It never opens retained profile
payloads, outcomes, forecasts, or market prices.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import sys
import tempfile
from collections import defaultdict
from pathlib import Path
from typing import Any

from audit_nws_rawinsonde_receipt_capture_v1 import audit_capture
from capture_nws_rawinsonde_receipts_v1 import exclusive_run_lock, read_jsonl


TERMINAL_STATUSES = {"completed", "completed_with_retryable_failures", "interrupted"}


class CoverageSummaryError(ValueError):
    """Raised when a capture cannot support an audited coverage summary."""


def _read_object(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise CoverageSummaryError(f"{path.name} is unreadable: {exc}") from exc
    if not isinstance(value, dict):
        raise CoverageSummaryError(f"{path.name} must contain a JSON object")
    return value


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _timestamp(value: Any) -> dt.datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed.astimezone(dt.timezone.utc) if parsed.tzinfo else None


def _nearest_sites(source_sample: dict[str, Any]) -> dict[str, dict[str, Any]]:
    try:
        targets = source_sample["coverage_scope"]["target_distances"]
    except (KeyError, TypeError) as exc:
        raise CoverageSummaryError("source sample lacks target distance coverage") from exc
    if not isinstance(targets, dict):
        raise CoverageSummaryError("target_distances must be an object")

    nearest: dict[str, dict[str, Any]] = {}
    for target, details in sorted(targets.items()):
        candidates = details.get("nearest_candidates") if isinstance(details, dict) else None
        if not isinstance(candidates, list) or not candidates:
            raise CoverageSummaryError(f"{target} has no nearest candidate site")
        site = candidates[0]
        if not isinstance(site, dict):
            raise CoverageSummaryError(f"{target} nearest candidate is malformed")
        required = ("icao", "wmo", "distance_km")
        if any(key not in site for key in required):
            raise CoverageSummaryError(f"{target} nearest candidate lacks identity or distance")
        nearest[target] = {
            "icao": str(site["icao"]),
            "wmo": str(site["wmo"]),
            "site_name": str(site.get("site_name", "")),
            "distance_km": float(site["distance_km"]),
        }
    return nearest


def _report_key(header: dict[str, Any]) -> tuple[str, str, str]:
    return (
        str(header.get("wmo", "")),
        str(header.get("report_type", "")),
        str(header.get("time_group_yyggi", "")),
    )


def _build_summary_locked(capture_dir: Path, source_sample_path: Path) -> dict[str, Any]:
    audit = audit_capture(capture_dir)
    if audit.get("status") != "pass":
        raise CoverageSummaryError(
            f"terminal integrity audit must pass; got {audit.get('status')}: "
            f"{audit.get('errors', [])} {audit.get('warnings', [])}"
        )

    run = _read_object(capture_dir / "run.json")
    complete = _read_object(capture_dir / "complete.json")
    if complete.get("status") not in TERMINAL_STATUSES:
        raise CoverageSummaryError(f"capture status is not terminal: {complete.get('status')!r}")
    if run.get("profile_values_persisted") is not False or complete.get("profile_values_persisted") is not False:
        raise CoverageSummaryError("capture does not affirm that profile values were discarded")

    planned_end = _timestamp(run.get("planned_end_utc"))
    stopped = _timestamp(complete.get("stopped_utc"))
    if planned_end is None or stopped is None:
        raise CoverageSummaryError("capture start/end metadata is incomplete")

    source_sample_path = source_sample_path.resolve()
    source_sample = _read_object(source_sample_path)
    nearest_by_target = _nearest_sites(source_sample)

    snapshots, issues = read_jsonl(capture_dir / "snapshot_receipts.jsonl")
    if issues:
        raise CoverageSummaryError(f"snapshot ledger has {len(issues)} malformed line(s)")
    accepted = sorted(
        (row for row in snapshots if row.get("status", "accepted") == "accepted"),
        key=lambda row: (str(row.get("body_received_utc", "")), str(row.get("snapshot_name", ""))),
    )

    reports: dict[tuple[str, str, str], dict[str, Any]] = {}
    duplicate_header_occurrences = 0
    for snapshot in accepted:
        receipt = snapshot.get("body_received_utc")
        if _timestamp(receipt) is None:
            raise CoverageSummaryError(f"{snapshot.get('snapshot_name')} has invalid body receipt time")
        headers = snapshot.get("matching_report_headers")
        if not isinstance(headers, list):
            raise CoverageSummaryError(f"{snapshot.get('snapshot_name')} has no report-header list")
        seen_this_snapshot: set[tuple[str, str, str]] = set()
        for header in headers:
            if not isinstance(header, dict):
                raise CoverageSummaryError("report header is not an object")
            key = _report_key(header)
            if not all(key):
                raise CoverageSummaryError("report header is missing station/type/time-group identity")
            if key in seen_this_snapshot:
                duplicate_header_occurrences += 1
                continue
            seen_this_snapshot.add(key)
            record = reports.get(key)
            if record is None:
                record = {
                    "wmo": key[0],
                    "report_type": key[1],
                    "time_group_yyggi": key[2],
                    "icao": header.get("icao"),
                    "site_name": header.get("site_name"),
                    "first_capture_receipt_utc": receipt,
                    "first_snapshot_name": snapshot.get("snapshot_name"),
                    "first_index_time_utc": snapshot.get("index_time_utc"),
                    "first_snapshot_last_modified": snapshot.get("last_modified"),
                    "last_capture_receipt_utc": receipt,
                    "last_snapshot_name": snapshot.get("snapshot_name"),
                    "observed_snapshot_count": 0,
                }
                reports[key] = record
            record["observed_snapshot_count"] += 1
            if str(receipt) < str(record["first_capture_receipt_utc"]):
                record["first_capture_receipt_utc"] = receipt
                record["first_snapshot_name"] = snapshot.get("snapshot_name")
                record["first_index_time_utc"] = snapshot.get("index_time_utc")
                record["first_snapshot_last_modified"] = snapshot.get("last_modified")
            if str(receipt) >= str(record["last_capture_receipt_utc"]):
                record["last_capture_receipt_utc"] = receipt
                record["last_snapshot_name"] = snapshot.get("snapshot_name")

    report_rows = sorted(
        reports.values(),
        key=lambda row: (
            str(row["wmo"]),
            str(row["time_group_yyggi"]),
            str(row["report_type"]),
        ),
    )
    by_site: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for report in report_rows:
        by_site[str(report["wmo"])].append(report)

    target_coverage: dict[str, dict[str, Any]] = {}
    for target, site in nearest_by_target.items():
        site_reports = by_site.get(site["wmo"], [])
        target_coverage[target] = {
            "nearest_site": site,
            "any_report_header_seen": bool(site_reports),
            "unique_report_identity_count": len(site_reports),
            "report_types_seen": sorted({row["report_type"] for row in site_reports}),
            "observation_time_groups_seen": sorted({row["time_group_yyggi"] for row in site_reports}),
            "first_capture_receipt_utc": min(
                (row["first_capture_receipt_utc"] for row in site_reports), default=None
            ),
            "report_identities": [
                {
                    "report_type": row["report_type"],
                    "time_group_yyggi": row["time_group_yyggi"],
                    "first_capture_receipt_utc": row["first_capture_receipt_utc"],
                    "first_snapshot_name": row["first_snapshot_name"],
                }
                for row in site_reports
            ],
        }

    site_rows: list[dict[str, Any]] = []
    for wmo, site_reports in sorted(by_site.items()):
        first_receipts = [row["first_capture_receipt_utc"] for row in site_reports]
        last_receipts = [row["last_capture_receipt_utc"] for row in site_reports]
        site_rows.append(
            {
                "wmo": wmo,
                "icao": site_reports[0]["icao"],
                "site_name": site_reports[0]["site_name"],
                "unique_report_identity_count": len(site_reports),
                "report_types_seen": sorted({row["report_type"] for row in site_reports}),
                "observation_time_groups_seen": sorted({row["time_group_yyggi"] for row in site_reports}),
                "first_capture_receipt_utc": min(first_receipts),
                "last_capture_receipt_utc": max(last_receipts),
                "reports": site_reports,
            }
        )

    receipt_times = [row["body_received_utc"] for row in accepted]
    return {
        "schema_version": 1,
        "summary_type": "metadata_only_nws_rawinsonde_receipt_coverage",
        "capture_id": audit.get("capture_id"),
        "profile_values_persisted": False,
        "completion": {
            "status": complete["status"],
            "planned_window_met": stopped >= planned_end,
            "planned_end_utc": run.get("planned_end_utc"),
            "stopped_utc": complete.get("stopped_utc"),
        },
        "coverage": {
            "integrity_audit_status": audit["status"],
            "accepted_snapshot_count": audit["accepted_snapshot_count"],
            "missing_snapshot_count": audit["missing_snapshot_count"],
            "terminal_failure_count": audit["terminal_failure_count"],
            "poll_count": audit["poll_count"],
            "retryable_poll_failure_count": audit["retryable_poll_failure_count"],
            "unique_report_identity_count": len(report_rows),
            "duplicate_header_occurrences_within_snapshot": duplicate_header_occurrences,
            "first_accepted_snapshot_receipt_utc": min(receipt_times, default=None),
            "last_accepted_snapshot_receipt_utc": max(receipt_times, default=None),
        },
        "target_nearest_site_coverage": target_coverage,
        "sites_with_report_headers": site_rows,
        "inputs": {
            "source_sample_sha256": _sha256(source_sample_path),
            "run_sha256": _sha256(capture_dir / "run.json"),
            "complete_sha256": _sha256(capture_dir / "complete.json"),
            "ledger_sha256": audit["ledger_sha256"],
            "builder_sha256": _sha256(Path(__file__).resolve()),
        },
        "receipt_semantics": {
            "first_capture_receipt_utc": (
                "First local body-receipt time in this monitor whose snapshot contained "
                "the report header; bounded by the polling cadence, not the source first-public time."
            ),
            "downstream_acceptance": (
                "The collector receipt does not establish parsing or acceptance by a C1+B feature pipeline."
            ),
            "profile_data": "Only station, report type, WMO time group, and receipt metadata are summarized.",
        },
    }


def build_coverage_summary(capture_dir: Path, source_sample_path: Path) -> dict[str, Any]:
    capture_dir = capture_dir.resolve()
    with exclusive_run_lock(capture_dir / ".collector.lock"):
        return _build_summary_locked(capture_dir, source_sample_path)


def write_coverage_summary(
    capture_dir: Path, source_sample_path: Path, output_path: Path
) -> dict[str, Any]:
    capture_dir = capture_dir.resolve()
    output_path = output_path.resolve()
    try:
        output_path.relative_to(capture_dir)
    except ValueError:
        pass
    else:
        raise CoverageSummaryError("write the coverage summary beside the capture, not inside it")

    summary = build_coverage_summary(capture_dir, source_sample_path)
    encoded = json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="\n",
            dir=output_path.parent,
            prefix=f"{output_path.name}.",
            suffix=".tmp",
            delete=False,
        ) as temporary:
            temporary_path = Path(temporary.name)
            temporary.write(encoded)
            temporary.flush()
            os.fsync(temporary.fileno())
        verified = json.loads(temporary_path.read_text(encoding="utf-8"))
        if verified != summary:
            raise CoverageSummaryError("temporary coverage summary failed read-back verification")
        temporary_path.replace(output_path)
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture-dir", required=True)
    parser.add_argument("--source-sample", required=True)
    parser.add_argument("--output", help="optional atomic output path beside the capture")
    args = parser.parse_args()

    capture_dir = Path(args.capture_dir)
    source_sample = Path(args.source_sample)
    if args.output:
        result = write_coverage_summary(capture_dir, source_sample, Path(args.output))
        print(
            json.dumps(
                {"status": "written", "capture_id": result["capture_id"], "output": args.output},
                sort_keys=True,
            )
        )
    else:
        print(json.dumps(build_coverage_summary(capture_dir, source_sample), indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"coverage summary failed: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc
