#!/usr/bin/env python3
"""Collect bounded, raw IEM AFOS ZIP archives for the ASOS version audit.

The ZIP member filename is not a unique product key: correction reports can
share it with the original. This collector opens members by ZipInfo, hashes
their raw bytes, and records the WMO header/correction marker independently.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_PLAN = (
    REPO_ROOT
    / "reports"
    / "research"
    / "asos_cli_settlement_version_audit_v1"
    / "COLLECTION_PLAN.json"
)
PRODUCT_PREFIXES = {"CLI", "DSM", "CF6"}
WMO_RE = re.compile(
    rb"(?m)^([A-Z]{4}\d{2})\s+([A-Z]{4})\s+(\d{6})(?:\s+([A-Z]{3}))?\s*$"
)
ARCHIVE_STAMP_RE = re.compile(r"_(\d{12})\.", re.IGNORECASE)
PIL_RE = re.compile(rb"(?m)^\s*(CLI[A-Z]{3}|DSM[A-Z]{3}|CF6[A-Z]{3})\s*$")
SUMMARY_DATE_RE = re.compile(
    r"CLIMATE SUMMARY FOR\s+([A-Z]+)\s+(\d{1,2})\s+(\d{4})", re.IGNORECASE
)
MAXIMUM_RE = re.compile(
    r"^\s*MAXIMUM\s+(MM|-?\d+)(?:R)?(?:\s+(\d{1,2}:\d{2}\s*[AP]M|MM))?(?=\s|$)",
    re.MULTILINE,
)
MONTHS = {
    "JANUARY": 1,
    "FEBRUARY": 2,
    "MARCH": 3,
    "APRIL": 4,
    "MAY": 5,
    "JUNE": 6,
    "JULY": 7,
    "AUGUST": 8,
    "SEPTEMBER": 9,
    "OCTOBER": 10,
    "NOVEMBER": 11,
    "DECEMBER": 12,
}


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical_json_bytes(value: Any) -> bytes:
    return (json.dumps(value, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode(
        "utf-8"
    )


def write_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".tmp.{os.getpid()}")
    with tmp.open("wb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(tmp, path)


def load_plan(path: Path) -> tuple[dict[str, Any], str]:
    raw = path.read_bytes()
    plan = json.loads(raw)
    return plan, sha256(raw)


def output_root(plan: dict[str, Any], override: str | None) -> Path:
    if override:
        return Path(override).expanduser().resolve()
    target = plan["storage"]["path_from_repository_root"]
    return (REPO_ROOT / target).resolve()


def archive_url(
    endpoint: str,
    pil: str,
    center: str,
    start: str,
    end: str,
    limit: int,
) -> str:
    query = urllib.parse.urlencode(
        {
            "pil": pil,
            "center": center,
            "fmt": "zip",
            "limit": limit,
            "sdate": start.replace(":00Z", "Z"),
            "edate": end.replace(":00Z", "Z"),
        }
    )
    return endpoint + "?" + query


def parse_member(
    info: zipfile.ZipInfo,
    raw: bytes,
    station: str,
    group: str,
    request_center: str,
    requested_pil: str,
) -> dict[str, Any]:
    text = raw.decode("latin-1", errors="replace")
    head = raw[:1500]
    wmo_match = WMO_RE.search(head)
    pil_match = PIL_RE.search(head)
    stamp_match = ARCHIVE_STAMP_RE.search(info.filename)
    wmo_header = None
    wmo_code = None
    wmo_center = None
    wmo_ddhhmm = None
    correction = None
    if wmo_match:
        wmo_code = wmo_match.group(1).decode("ascii")
        wmo_center = wmo_match.group(2).decode("ascii")
        wmo_ddhhmm = wmo_match.group(3).decode("ascii")
        correction = wmo_match.group(4).decode("ascii") if wmo_match.group(4) else None
        wmo_header = wmo_match.group(0).decode("ascii")
    pil = pil_match.group(1).decode("ascii") if pil_match else None
    archive_stamp = stamp_match.group(1) if stamp_match else None
    product_id_candidate = None
    identity_method = "unresolved"
    if archive_stamp and wmo_center and wmo_code and pil:
        product_id_candidate = f"{archive_stamp}-{wmo_center}-{wmo_code}-{pil}"
        if correction:
            product_id_candidate += f"-{correction}"
            identity_method = "reconstructed_archive_timestamp_plus_WMO_and_correction"
        else:
            identity_method = "reconstructed_archive_timestamp_plus_WMO"
    elif archive_stamp and group == "DSM":
        identity_method = "archive_timestamp_request_center_PIL_and_member_hash_no_WMO_header"

    event_date = None
    summary_match = SUMMARY_DATE_RE.search(text)
    if summary_match:
        month = MONTHS.get(summary_match.group(1).upper())
        if month:
            try:
                event_date = datetime(
                    int(summary_match.group(3)), month, int(summary_match.group(2))
                ).date().isoformat()
            except ValueError:
                event_date = None
    dsm_station_code = None
    if event_date is None and group == "DSM":
        dsm_date_match = re.search(
            r"(?m)^\s*([A-Z0-9]{4})\s+DS(?:\s+\d{4})?\s+(\d{2})/(\d{2})\b",
            text,
        )
        if dsm_date_match and archive_stamp:
            dsm_station_code = dsm_date_match.group(1)
            report_day, report_month = map(int, dsm_date_match.groups()[1:])
            archive_year = int(archive_stamp[:4])
            candidates = []
            for year in (archive_year - 1, archive_year, archive_year + 1):
                try:
                    candidates.append(datetime(year, report_month, report_day).date())
                except ValueError:
                    continue
            if candidates:
                issue_day = datetime.strptime(archive_stamp, "%Y%m%d%H%M").date()
                event_date = min(candidates, key=lambda candidate: abs((candidate - issue_day).days)).isoformat()

    daily_high_f: int | None = None
    maximum_time: str | None = None
    preliminary_match = re.search(
        r"(?im)^\s*(?:VALID\s+TODAY\s+AS\s+OF|VALID\s+AS\s+OF)\s+[^\r\n]+",
        text,
    )
    temperature_section = re.search(
        r"TEMPERATURE\s*\(F\)(.*?)(?:\n\s*PRECIPITATION\s*\(IN\)|\Z)",
        text,
        flags=re.IGNORECASE | re.DOTALL,
    )
    if temperature_section:
        maximum_match = MAXIMUM_RE.search(temperature_section.group(1))
        if maximum_match and maximum_match.group(1).upper() != "MM":
            daily_high_f = int(maximum_match.group(1))
            maximum_time = (maximum_match.group(2) or "").strip() or None

    issue_timestamp = None
    issue_timestamp_inferred = None
    issue_timestamp_method = None
    if archive_stamp and not correction:
        issue_timestamp = datetime.strptime(archive_stamp, "%Y%m%d%H%M").replace(
            tzinfo=timezone.utc
        ).isoformat().replace("+00:00", "Z")
        issue_timestamp_method = "IEM_archive_filename_timestamp"
    elif archive_stamp and wmo_ddhhmm:
        original = datetime.strptime(archive_stamp, "%Y%m%d%H%M").replace(
            tzinfo=timezone.utc
        )
        day = int(wmo_ddhhmm[:2])
        hour = int(wmo_ddhhmm[2:4])
        minute = int(wmo_ddhhmm[4:6])
        year, month = original.year, original.month
        if day < original.day or (day == original.day and (hour, minute) < (original.hour, original.minute)):
            if month == 12:
                year, month = year + 1, 1
            else:
                month += 1
        try:
            inferred = datetime(year, month, day, hour, minute, tzinfo=timezone.utc)
            if inferred >= original:
                issue_timestamp_inferred = inferred.isoformat().replace("+00:00", "Z")
                issue_timestamp_method = "inferred_only_WMO_day_time_anchored_to_IEM_archive_month"
        except ValueError:
            pass

    expected_group = group
    member_hash = sha256(raw)
    source_member_key = "|".join(
        [archive_stamp or "", request_center, requested_pil, member_hash]
    )
    return {
        "station": station,
        "requested_group": expected_group,
        "request_center": request_center,
        "archive_query_pil": requested_pil,
        "dsm_station_code": dsm_station_code,
        "archive_member_name": info.filename,
        "archive_filename_timestamp": archive_stamp,
        "archive_member_bytes": len(raw),
        "raw_member_sha256": member_hash,
        "source_member_key": source_member_key,
        "wmo_header": wmo_header,
        "wmo_product_code": wmo_code,
        "wmo_center": wmo_center,
        "wmo_transmission_ddhhmm_utc": wmo_ddhhmm,
        "correction_marker": correction,
        "pil": pil,
        "product_id_candidate": product_id_candidate,
        "identity_method": identity_method,
        "event_date": event_date,
        "daily_high_f": daily_high_f if group == "CLI" else None,
        "maximum_time_local": maximum_time if group == "CLI" else None,
        "is_preliminary_cli": bool(preliminary_match) if group == "CLI" else None,
        "preliminary_marker_text": preliminary_match.group(0).strip() if preliminary_match else None,
        "is_corrected_product": bool(correction or re.search(r"(?im)^\s*CORRECTED\s*$", text)),
        "issue_timestamp_utc": issue_timestamp,
        "issue_timestamp_exact": issue_timestamp is not None,
        "issue_timestamp_inferred_utc": issue_timestamp_inferred,
        "issue_timestamp_method": issue_timestamp_method,
        "location_text_excerpt": extract_location_excerpt(text),
    }


def extract_location_excerpt(text: str) -> str | None:
    match = re.search(r"(?:THE\s+)?(.{0,120}?)\s+CLIMATE SUMMARY FOR", text, re.IGNORECASE)
    if not match:
        return None
    return re.sub(r"\s+", " ", match.group(1)).strip(" .\t\r\n")[:180]


def validate_zip(raw: bytes) -> list[dict[str, Any]]:
    products: list[dict[str, Any]] = []
    with zipfile.ZipFile(io.BytesIO(raw)) as zf:
        bad = zf.testzip()
        if bad:
            raise ValueError(f"CRC failure in ZIP member {bad!r}")
        for info in zf.infolist():
            if info.is_dir():
                continue
            member = zf.open(info).read()
            products.append({"info": info, "raw": member})
    return products


def fetch_archive(
    url: str,
    timeout: int,
    max_bytes: int,
    attempts: int,
    backoff: list[int],
) -> tuple[bytes, dict[str, str]]:
    last_error: Exception | None = None
    for attempt in range(attempts):
        try:
            request = urllib.request.Request(
                url,
                headers={"User-Agent": "weather-market-research/ASOS-version-audit-v1"},
            )
            with urllib.request.urlopen(request, timeout=timeout) as response:
                headers = {key.lower(): value for key, value in response.headers.items()}
                size_header = headers.get("content-length")
                if size_header and int(size_header) > max_bytes:
                    raise ValueError(
                        f"Content-Length {size_header} exceeds remaining byte budget {max_bytes}"
                    )
                chunks: list[bytes] = []
                total = 0
                while True:
                    block = response.read(min(1024 * 1024, max_bytes - total + 1))
                    if not block:
                        break
                    chunks.append(block)
                    total += len(block)
                    if total > max_bytes:
                        raise ValueError(f"response exceeds remaining byte budget {max_bytes}")
                body = b"".join(chunks)
                if not zipfile.is_zipfile(io.BytesIO(body)):
                    raise ValueError(
                        f"response is not a ZIP archive (content-type={headers.get('content-type')!r})"
                    )
                return body, headers
        except (urllib.error.URLError, TimeoutError, ValueError, OSError) as exc:
            last_error = exc
            if attempt + 1 < attempts:
                delay = backoff[min(attempt, len(backoff) - 1)] if backoff else 1
                time.sleep(delay)
    raise RuntimeError(f"archive fetch failed after {attempts} attempts: {last_error}")


def archive_record_valid(path: Path, record: dict[str, Any]) -> bool:
    if not path.is_file():
        return False
    raw = path.read_bytes()
    if sha256(raw) != record.get("archive_sha256"):
        return False
    try:
        products = validate_zip(raw)
    except (OSError, ValueError, zipfile.BadZipFile):
        return False
    return len(products) == record.get("member_count")


def load_manifest(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"schema_version": 1, "archives": [], "products": []}
    return json.loads(path.read_text(encoding="utf-8"))


def append_ledger(path: Path, record: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("ab") as stream:
        stream.write(canonical_json_bytes(record))
        stream.flush()
        os.fsync(stream.fileno())


def collect(args: argparse.Namespace) -> int:
    plan_path = Path(args.plan).resolve()
    plan, plan_sha = load_plan(plan_path)
    source = plan["source"]
    storage = plan["storage"]
    root = output_root(plan, args.output)
    root.mkdir(parents=True, exist_ok=True)
    lock = root / "collector.lock"
    try:
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError as exc:
        raise RuntimeError(f"collection lock already exists: {lock}; inspect owner before removal") from exc
    with os.fdopen(fd, "w", encoding="utf-8") as stream:
        stream.write(
            json.dumps(
                {
                    "pid": os.getpid(),
                    "started_at_utc": datetime.now(timezone.utc).isoformat(),
                    "experiment_id": plan["experiment_id"],
                }
            )
            + "\n"
        )
        stream.flush()
        os.fsync(stream.fileno())

    try:
        manifest_path = root / storage["manifest"]
        ledger_path = root / storage["ledger"]
        manifest = load_manifest(manifest_path)
        manifest.update(
            {
                "experiment_id": plan["experiment_id"],
                "collection_plan_sha256": plan_sha,
                "updated_at_utc": datetime.now(timezone.utc).isoformat(),
            }
        )
        max_total = int(source["max_archive_bytes_total"])
        already_bytes = sum(
            int(item.get("archive_bytes", 0)) for item in manifest.get("archives", [])
        )
        if already_bytes > max_total:
            raise RuntimeError("existing manifest already exceeds the configured total byte cap")

        start = args.start or plan["archive_retrieval_window_utc"]["start_inclusive"]
        end = args.end or plan["archive_retrieval_window_utc"]["end_exclusive"]
        selected_stations = [args.station] if args.station else list(plan["station_map"])
        selected_groups = [args.product] if args.product else source["products"]
        last_request_start = 0.0
    except Exception:
        lock.unlink(missing_ok=True)
        raise
    try:
        for station in selected_stations:
            if station not in plan["station_map"]:
                raise ValueError(f"unknown station {station!r}")
            mapping = plan["station_map"][station]
            for group in selected_groups:
                if group not in PRODUCT_PREFIXES:
                    raise ValueError(f"unsupported product group {group!r}")
                pil = group + mapping["airport_code"]
                center = mapping["dsm_center"] if group == "DSM" else mapping["wfo_center"]
                url = archive_url(
                    source["endpoint"],
                    pil,
                    center,
                    start,
                    end,
                    int(source["limit"]),
                )
                key = (station, group)
                target_dir = root / station / group
                target = target_dir / f"{station}_{group}_{start[:10]}_{end[:10]}.zip"
                prior = next(
                    (
                        item
                        for item in manifest["archives"]
                        if (item.get("station"), item.get("product_group")) == key
                        and item.get("start_utc") == start
                        and item.get("end_utc") == end
                    ),
                    None,
                )
                if (
                    prior
                    and prior.get("request_url") == url
                    and archive_record_valid(target, prior)
                ):
                    refreshed_products = [
                        dict(
                            parse_member(
                                item["info"],
                                item["raw"],
                                station,
                                group,
                                center,
                                pil,
                            ),
                            archive_range=[start, end],
                        )
                        for item in validate_zip(target.read_bytes())
                    ]
                    manifest["products"] = [
                        item
                        for item in manifest.get("products", [])
                        if not (
                            item.get("station") == station
                            and item.get("requested_group") == group
                            and item.get("archive_range") == [start, end]
                        )
                    ] + refreshed_products
                    write_atomic(manifest_path, canonical_json_bytes(manifest))
                    print(f"SKIP verified {station} {group} {prior['archive_bytes']} bytes")
                    continue

                if target.exists():
                    if prior and prior.get("request_url") != url:
                        suffix = "superseded"
                    elif prior:
                        suffix = "invalid"
                    else:
                        suffix = "orphan"
                    quarantine = target.with_name(
                        target.name + f".{suffix}.{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}"
                    )
                    os.replace(target, quarantine)

                interval = float(source["minimum_seconds_between_request_starts"])
                wait = interval - (time.monotonic() - last_request_start)
                if last_request_start and wait > 0:
                    time.sleep(wait)
                last_request_start = time.monotonic()
                remaining = min(
                    int(source["max_response_bytes"]), max_total - already_bytes
                )
                if remaining <= 0:
                    raise RuntimeError("collection reached its configured total-byte cap")
                print(f"FETCH {station} {group} {pil} {start} .. {end} (cap remaining {remaining})")
                body, headers = fetch_archive(
                    url,
                    int(source["timeout_seconds"]),
                    remaining,
                    int(source["max_attempts"]),
                    list(source["backoff_seconds"]),
                )
                members = validate_zip(body)
                products = [
                    parse_member(
                        item["info"],
                        item["raw"],
                        station,
                        group,
                        center,
                        pil,
                    )
                    for item in members
                ]
                retrieval_time = datetime.now(timezone.utc).isoformat()
                target_dir.mkdir(parents=True, exist_ok=True)
                write_atomic(target, body)
                archive = {
                    "station": station,
                    "product_group": group,
                    "pil": pil,
                    "request_center": center,
                    "start_utc": start,
                    "end_utc": end,
                    "request_url": url,
                    "retrieved_at_utc": retrieval_time,
                    "http_content_type": headers.get("content-type"),
                    "archive_relative_path": target.relative_to(root).as_posix(),
                    "archive_bytes": len(body),
                    "archive_sha256": sha256(body),
                    "member_count": len(products),
                    "distinct_member_name_count": len({p["info"].filename for p in members}),
                    "duplicate_member_names": sorted(
                        name
                        for name in {p["info"].filename for p in members}
                        if sum(1 for p in members if p["info"].filename == name) > 1
                    ),
                    "response_headers": headers,
                }
                manifest["archives"] = [
                    item
                    for item in manifest.get("archives", [])
                    if not (
                        item.get("station") == station
                        and item.get("product_group") == group
                        and item.get("start_utc") == start
                        and item.get("end_utc") == end
                    )
                ] + [archive]
                manifest["products"] = [
                    item
                    for item in manifest.get("products", [])
                    if not (
                        item.get("station") == station
                        and item.get("requested_group") == group
                        and item.get("archive_filename_timestamp")
                        and item.get("archive_range") == [start, end]
                    )
                ] + [dict(item, archive_range=[start, end]) for item in products]
                already_bytes += len(body)
                append_ledger(ledger_path, {"record_type": "archive", **archive})
                write_atomic(manifest_path, canonical_json_bytes(manifest))
                print(
                    f"SAVED {station} {group}: {len(body)} bytes, {len(products)} members, "
                    f"{archive['archive_sha256']}"
                )
    finally:
        lock.unlink(missing_ok=True)
    manifest["updated_at_utc"] = datetime.now(timezone.utc).isoformat()
    write_atomic(manifest_path, canonical_json_bytes(manifest))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", default=str(DEFAULT_PLAN), help="frozen collection-plan JSON")
    parser.add_argument("--output", help="override the external output directory")
    parser.add_argument("--station", choices=sorted(["KATL", "KAUS", "KBOS", "KDEN", "KLAX", "KMSY", "KPHX", "KSEA"]))
    parser.add_argument("--product", choices=sorted(PRODUCT_PREFIXES))
    parser.add_argument("--start", help="inclusive UTC ISO timestamp override")
    parser.add_argument("--end", help="exclusive UTC ISO timestamp override")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    try:
        return collect(args)
    except Exception as exc:  # command-line error with an actionable message
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
