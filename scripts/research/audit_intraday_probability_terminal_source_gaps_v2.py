"""Build exact per-cycle evidence for terminal GEFS and HRRR source gaps.

No family-wide status is accepted.  Every disposition binds the reviewed retry
job, its original immutable evidence identity, and fresh source checks.  GEFS
also checks NOAA NCEI's independent historical catalog; HRRR checks both the
reviewed Utah Zarr archive and NOAA's native GRIB archive, with neighboring
native objects as URL-template controls.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import threading
import urllib.parse
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/research"))

import run_intraday_probability_source_targeted_retries_v1 as runner  # noqa: E402


DEFAULT_RETRY_ROOT = ROOT / "data/raw/intraday_probability_source_gap_retries_v1"
DEFAULT_REPORT_ROOT = (
    ROOT
    / "reports/research/intraday_probability_forecast_adapter_v6/"
    "source_gap_retry_v2"
)
NCEI_LIST_ENDPOINT = "https://www.ncei.noaa.gov/oa/prod-model"
HRRR_AWS_BASE = "https://noaa-hrrr-bdp-pds.s3.amazonaws.com"
HRRR_GCS_BASE = "https://storage.googleapis.com/high-resolution-rapid-refresh"
THREAD_STATE = threading.local()
UTC = timezone.utc


class GapAuditError(ValueError):
    pass


def iso_now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_cycle(value: str) -> datetime:
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)


def sha_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def session() -> requests.Session:
    value = getattr(THREAD_STATE, "session", None)
    if value is None:
        value = requests.Session()
        value.headers.update(
            {"User-Agent": "kalshi-weather-terminal-gap-audit-v2/1.0"}
        )
        THREAD_STATE.session = value
    return value


def hrrr_index_url(cycle: datetime) -> str:
    return (
        f"{HRRR_AWS_BASE}/hrrr.{cycle:%Y%m%d}/conus/"
        f"hrrr.t{cycle:%H}z.wrfsfcf00.grib2.idx"
    )


def hrrr_terminal_check_urls(
    cycle: datetime, terminal: dict[str, Any]
) -> list[str]:
    reason = str(terminal.get("missing_reason") or "")
    if reason == "hrrr_grib_cycle_has_no_forecast_index_set":
        hour = 0
        suffix = ".grib2.idx"
    else:
        missing = re.fullmatch(
            r"hrrr_forecast_hour_absent_all_mirrors:(\d+)", reason
        )
        short = re.fullmatch(
            r"hrrr_grib_forecast_length_not_allowed:(\d+)", reason
        )
        if missing:
            hour = int(missing.group(1))
            suffix = ".grib2.idx"
        elif short:
            hour = int(short.group(1)) + 1
            suffix = ".grib2.idx"
        elif reason.startswith("hrrr_public_mirrors_failed:"):
            segments = reason.split("|")
            if len(segments) != 2 or any("https://" not in item for item in segments):
                raise GapAuditError(
                    f"malformed HRRR mirror failure for {cycle}: {reason}"
                )
            urls = ["https://" + item.rsplit("https://", 1)[1] for item in segments]
            return sorted(urls)
        else:
            raise GapAuditError(
                f"unrecognized exact HRRR terminal reason for {cycle}: {reason}"
            )
    relative = f"{aws_cycle_prefix(cycle)}{hour:02d}{suffix}"
    return [f"{HRRR_AWS_BASE}/{relative}", f"{HRRR_GCS_BASE}/{relative}"]


def aws_cycle_prefix(cycle: datetime) -> str:
    return f"hrrr.{cycle:%Y%m%d}/conus/hrrr.t{cycle:%H}z.wrfsfcf"


def ncei_gefs_day_listing_url(cycle: datetime) -> str:
    prefix = (
        "global-ensemble-forecast-system/access/historical/"
        f"{cycle:%Y%m}/{cycle:%Y%m%d}/"
    )
    query = urllib.parse.urlencode(
        {"list-type": "2", "prefix": prefix, "delimiter": "/", "max-keys": "1"}
    )
    return f"{NCEI_LIST_ENDPOINT}?{query}"


def gefs_neighbor_control_url(target_url: str) -> str:
    match = re.search(r"/ge(c00|p\d{2})(\.t\d{2}z\.)", target_url)
    if not match:
        raise GapAuditError(f"cannot identify GEFS member in {target_url}")
    member = match.group(1)
    replacement = "p02" if member == "p01" else "p01"
    return target_url[: match.start(1)] + replacement + target_url[match.end(1) :]


def exact_gefs_url(job: dict[str, Any]) -> str:
    match = re.search(r"(https://\S+\.idx)$", str(job.get("missing_reason") or ""))
    if match:
        return match.group(1)
    cycle = parse_cycle(job["cycle_utc"])
    reason = str(job.get("missing_reason") or "")
    identity = re.search(r"(c00|p\d{2}):f(\d{3})", reason)
    if not identity:
        raise GapAuditError(f"cannot recover GEFS object identity: {job['cycle_utc']}")
    member, lead = identity.groups()
    return (
        "https://noaa-gefs-pds.s3.amazonaws.com/"
        f"gefs.{cycle:%Y%m%d}/{cycle:%H}/pgrb2a/ge{member}.t{cycle:%H}z."
        f"pgrb2af{int(lead)}.idx"
    )


def capture_http(url: str, full_payload: bool = False) -> dict[str, Any]:
    headers = {} if full_payload else {"Range": "bytes=0-65535"}
    started = iso_now()
    try:
        response = session().get(url, headers=headers, timeout=45)
        payload = bytes(response.content)
        observed = {
            "requested_url": url,
            "requested_at_utc": started,
            "response_at_utc": iso_now(),
            "response_status": response.status_code,
            "request_headers": headers,
            "response_headers": {
                key: str(response.headers.get(key) or "")
                for key in (
                    "Content-Length",
                    "Content-Range",
                    "ETag",
                    "Last-Modified",
                    "Date",
                )
            },
            "payload_bytes": len(payload),
            "payload_sha256": sha_bytes(payload),
            "error": "",
            "_payload": payload,
        }
    except requests.RequestException as exc:
        observed = {
            "requested_url": url,
            "requested_at_utc": started,
            "response_at_utc": iso_now(),
            "response_status": None,
            "request_headers": headers,
            "response_headers": {},
            "payload_bytes": 0,
            "payload_sha256": "",
            "error": f"{type(exc).__name__}:{exc}",
            "_payload": b"",
        }
    return observed


def public_capture(value: dict[str, Any]) -> dict[str, Any]:
    return {key: item for key, item in value.items() if key != "_payload"}


def ncei_key_count(capture: dict[str, Any]) -> int:
    if capture["response_status"] != 200:
        raise GapAuditError("NCEI catalog request was not successful")
    try:
        root = ET.fromstring(capture["_payload"])
    except ET.ParseError as exc:
        raise GapAuditError("NCEI catalog returned malformed XML") from exc
    values = [
        int(element.text or "-1")
        for element in root.iter()
        if element.tag.rsplit("}", 1)[-1] == "KeyCount"
    ]
    if len(values) != 1:
        raise GapAuditError("NCEI catalog lacks one KeyCount")
    return values[0]


def tmp2m_index_lines(payload: bytes) -> list[str]:
    try:
        text = payload.decode("ascii")
    except UnicodeDecodeError as exc:
        raise GapAuditError("GEFS index is not ASCII") from exc
    return [
        line.strip()
        for line in text.splitlines()
        if ":TMP:2 m above ground:" in line
    ]


def load_jobs() -> dict[tuple[str, str], dict[str, Any]]:
    jobs = runner.load_jobs(runner.DEFAULT_REMEDIATION, sorted(runner.FAMILY_SPECS))
    return {(job["family"], job["cycle_utc"]): job for job in jobs}


def audit(retry_root: Path, report_root: Path, workers: int) -> dict[str, Any]:
    remaining_path = report_root / "remaining_non_ok_cycles.json"
    if not remaining_path.is_file():
        raise GapAuditError("run the targeted retry audit before terminal-gap audit")
    remaining = json.loads(remaining_path.read_text(encoding="utf-8"))
    identities = {(row["family"], row["cycle_utc"]) for row in remaining}
    expected_counts = {
        "gefs_operational_v1": 18,
        "hrrr_temp_v1": 24,
        "hrrr_supp_v1": 24,
    }
    observed_counts: dict[str, int] = {}
    for family, _ in identities:
        observed_counts[family] = observed_counts.get(family, 0) + 1
    if observed_counts != expected_counts or len(identities) != len(remaining):
        raise GapAuditError(
            f"unexpected terminal gap partition: {observed_counts}"
        )

    jobs = load_jobs()
    attempts = runner.latest_attempts(retry_root / "retry_attempts.jsonl")
    checks: dict[str, bool] = {}
    hrrr_cycles = sorted({cycle for family, cycle in identities if family.startswith("hrrr_")})
    gefs_cycles = sorted(cycle for family, cycle in identities if family == "gefs_operational_v1")
    for cycle_text in hrrr_cycles:
        cycle = parse_cycle(cycle_text)
        sample_attempt = attempts.get(("hrrr_temp_v1", cycle_text)) or attempts.get(
            ("hrrr_supp_v1", cycle_text)
        )
        terminal = (sample_attempt or {}).get("collector_terminal") or {}
        for url in hrrr_terminal_check_urls(cycle, terminal):
            checks[url] = False
    for cycle_text in gefs_cycles:
        job = jobs[("gefs_operational_v1", cycle_text)]
        target = exact_gefs_url(job)
        checks[target] = True
        checks[gefs_neighbor_control_url(target)] = False
        checks[ncei_gefs_day_listing_url(parse_cycle(cycle_text))] = True

    captures: dict[str, dict[str, Any]] = {}
    with ThreadPoolExecutor(max_workers=max(1, workers)) as executor:
        futures = {
            executor.submit(capture_http, url, full): url
            for url, full in checks.items()
        }
        for future in as_completed(futures):
            url = futures[future]
            captures[url] = future.result()

    rows = []
    blockers = []
    for family, cycle_text in sorted(identities):
        identity = (family, cycle_text)
        job = jobs[identity]
        attempt = attempts[identity]
        expected_job_hash = runner.sha_bytes(runner.canonical(job))
        if attempt.get("retry_job_sha256") != expected_job_hash:
            raise GapAuditError(f"retry job hash drift: {identity}")
        common = {
            "family": family,
            "cycle_utc": cycle_text,
            "retry_job_sha256": expected_job_hash,
            "reviewed_evidence_content_sha256": job["evidence_content_sha256"],
            "reviewed_evidence_generation": job["evidence_generation"],
            "reviewed_terminal_row_sha256": job["final_row_sha256"],
            "reviewed_lineage": job["lineage"],
            "reviewed_missing_reason": job["missing_reason"],
            "retry_outcome": attempt["outcome"],
        }
        if family.startswith("hrrr_"):
            original = attempt.get("probe") or {}
            cycle = parse_cycle(cycle_text)
            terminal = attempt.get("collector_terminal") or {}
            target_urls = hrrr_terminal_check_urls(cycle, terminal)
            targets = [captures[url] for url in target_urls]
            terminal_binding = {
                key: terminal.get(key)
                for key in (
                    "status",
                    "missing_reason",
                    "source_recovery_method",
                    "base_collector_sha256",
                    "fallback_collector_sha256",
                )
            }
            accepted = (
                attempt.get("outcome") == "collector_non_ok"
                and original.get("response_status") in (404, 410)
                and original.get("available") is False
                and terminal.get("source_recovery_method")
                in {
                    "noaa_hrrr_aws_indexed_grib_range_v3",
                    "noaa_hrrr_aws_gcs_indexed_grib_range_v4",
                }
                and terminal.get("status") != "ok"
                and all(
                    target.get("response_status") in (404, 410)
                    for target in targets
                )
            )
            evidence = {
                "reviewed_zarr_probe": original,
                "retry_terminal_binding": terminal_binding,
                "exact_missing_native_objects": [
                    public_capture(item) for item in targets
                ],
            }
        else:
            target_url = exact_gefs_url(job)
            target = captures[target_url]
            control = captures[gefs_neighbor_control_url(target_url)]
            ncei = captures[ncei_gefs_day_listing_url(parse_cycle(cycle_text))]
            key_count = ncei_key_count(ncei)
            if attempt.get("outcome") == "source_still_unavailable":
                aws_condition = target.get("response_status") in (404, 410)
                index_lines: list[str] = []
            else:
                index_lines = tmp2m_index_lines(target["_payload"])
                expected_step = int(re.search(r":f(\d{3})", job["missing_reason"]).group(1))
                expected_member = re.search(r"(c00|p\d{2}):f", job["missing_reason"]).group(1)
                aws_condition = (
                    target.get("response_status") in (200, 206)
                    and index_lines
                    and not any(
                        f"ENS={expected_member[-2:]}" in line
                        and f":{expected_step} hour fcst:" in line
                        for line in index_lines
                    )
                )
            accepted = (
                aws_condition
                and key_count == 0
            )
            evidence = {
                "noaa_aws_exact_index": public_capture(target),
                "noaa_aws_neighbor_member_advisory_control": public_capture(control),
                "noaa_ncei_exact_day_catalog": {
                    **public_capture(ncei),
                    "key_count": key_count,
                },
                "tmp_2m_index_lines": index_lines,
            }
        row = {
            **common,
            "disposition": (
                "accepted_terminal_source_gap" if accepted else "recovery_or_review_required"
            ),
            "source_checks": evidence,
        }
        rows.append(row)
        if not accepted:
            blockers.append({"family": family, "cycle_utc": cycle_text})

    document = {
        "schema_version": 2,
        "package_id": "intraday_probability_terminal_source_gaps_v2",
        "generated_at_utc": iso_now(),
        "audit_program_sha256": runner.sha_file(Path(__file__).resolve()),
        "retry_attempts_sha256": runner.sha_file(retry_root / "retry_attempts.jsonl"),
        "remaining_inventory_sha256": runner.sha_file(remaining_path),
        "accepted_disposition": "accepted_terminal_source_gap",
        "accepted_counts_by_family": {
            family: sum(
                row["family"] == family
                and row["disposition"] == "accepted_terminal_source_gap"
                for row in rows
            )
            for family in sorted(expected_counts)
        },
        "review_required_count": len(blockers),
        "review_required": blockers,
        "cycles": rows,
    }
    output = report_root / "terminal_source_gap_evidence.json"
    output.write_bytes(runner.canonical(document))
    if blockers:
        raise GapAuditError(f"{len(blockers)} cycles require recovery or review")
    return document


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--retry-root", type=Path, default=DEFAULT_RETRY_ROOT)
    parser.add_argument("--report-root", type=Path, default=DEFAULT_REPORT_ROOT)
    parser.add_argument("--workers", type=int, default=24)
    args = parser.parse_args(argv)
    try:
        result = audit(args.retry_root.resolve(), args.report_root.resolve(), args.workers)
    except (GapAuditError, runner.RetryError, OSError, json.JSONDecodeError) as exc:
        print(f"FAIL-CLOSED: {exc}", file=sys.stderr)
        return 1
    print(
        json.dumps(
            {
                "accepted_counts_by_family": result["accepted_counts_by_family"],
                "review_required_count": result["review_required_count"],
            },
            indent=2,
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
