#!/usr/bin/env python3
"""Capture a four-object, receipt-bound GOES FSC winter-storm sample."""

from __future__ import annotations

import hashlib
import json
import os
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SAMPLE_ROOT = Path("reports/research/goes_abi_fsc_snow_source_feasibility_v1/samples")
OUTPUT = SAMPLE_ROOT / "winter_storm_20260125_v1"
CAP_BYTES = 20 * 1024 * 1024
MAX_OBJECT_BYTES = 2 * 1024 * 1024
SCHEMA = "goes_fsc_winter_storm_sample_v1"

OBJECTS = [
    {
        "sample": "winter_storm_morning_20260125T15Z", "satellite": "G18",
        "key": "ABI-L2-FSCC/2026/025/15/OR_ABI-L2-FSCC-M6_G18_s20260251501180_e20260251503553_c20260251505089.nc",
        "listed_size_bytes": 81_055,
    },
    {
        "sample": "winter_storm_morning_20260125T15Z", "satellite": "G19",
        "key": "ABI-L2-FSCC/2026/025/15/OR_ABI-L2-FSCC-M6_G19_s20260251501176_e20260251503549_c20260251505204.nc",
        "listed_size_bytes": 357_208,
    },
    {
        "sample": "winter_storm_afternoon_20260125T21Z", "satellite": "G18",
        "key": "ABI-L2-FSCC/2026/025/21/OR_ABI-L2-FSCC-M6_G18_s20260252101180_e20260252103553_c20260252105065.nc",
        "listed_size_bytes": 253_419,
    },
    {
        "sample": "winter_storm_afternoon_20260125T21Z", "satellite": "G19",
        "key": "ABI-L2-FSCC/2026/025/21/OR_ABI-L2-FSCC-M6_G19_s20260252101176_e20260252103549_c20260252105105.nc",
        "listed_size_bytes": 556_062,
    },
]


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def atomic_json(path: Path, value: dict) -> None:
    temp = path.with_name(path.name + f".{os.getpid()}.part")
    with temp.open("w", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, indent=2)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temp, path)


def list_exact_object(obj: dict) -> tuple[dict, bytes]:
    prefix = obj["key"].rsplit("/", 1)[0] + "/"
    base = f"https://noaa-goes{obj['satellite'][1:]}.s3.amazonaws.com/"
    url = base + "?" + urllib.parse.urlencode({"list-type": "2", "prefix": prefix})
    started = now()
    request = urllib.request.Request(url, headers={"User-Agent": "weather_markets_GOES_FSC_source_preflight/1.0"})
    with urllib.request.urlopen(request, timeout=40) as response:
        status = response.status
        headers = dict(response.headers.items())
        body = response.read(1024 * 1024)
    completed = now()
    if status != 200:
        raise RuntimeError(f"S3 listing status {status}: {url}")
    root = ET.fromstring(body)
    namespace = {"s": "http://s3.amazonaws.com/doc/2006-03-01/"}
    found = []
    for item in root.findall("s:Contents", namespace):
        found.append({
            "key": item.findtext("s:Key", default="", namespaces=namespace),
            "size_bytes": int(item.findtext("s:Size", default="0", namespaces=namespace)),
            "last_modified": item.findtext("s:LastModified", default="", namespaces=namespace),
            "etag": item.findtext("s:ETag", default="", namespaces=namespace),
        })
    matches = [row for row in found if row["key"] == obj["key"]]
    if len(matches) != 1 or matches[0]["size_bytes"] != obj["listed_size_bytes"]:
        raise RuntimeError(f"object listing identity mismatch for {obj['key']}: {matches}")
    receipt = {
        "request_url": url,
        "request_started_utc": started,
        "request_completed_utc": completed,
        "http_status": status,
        "response_date": headers.get("Date") or headers.get("date"),
        "prefix_match_count": len(found),
        **matches[0],
    }
    return receipt, body


def fetch_object(obj: dict, existing: dict | None) -> dict:
    output_dir = ROOT / OUTPUT
    target = output_dir / f"{obj['sample']}_{obj['satellite']}.nc"
    if existing:
        if not target.is_file() or digest(target.read_bytes()) != existing["sha256"]:
            raise RuntimeError(f"resume verification failed for {target}")
        return {**existing, "resume": "verified_existing"}
    if target.exists():
        raise RuntimeError(f"unreceipted target exists; preserve for owner review: {target}")

    listing, _ = list_exact_object(obj)
    base = f"https://noaa-goes{obj['satellite'][1:]}.s3.amazonaws.com/"
    url = base + obj["key"]
    last_error = None
    for attempt in range(1, 4):
        started = now()
        request = urllib.request.Request(url, headers={"User-Agent": "weather_markets_GOES_FSC_source_preflight/1.0"})
        try:
            with urllib.request.urlopen(request, timeout=40) as response:
                status = response.status
                headers = dict(response.headers.items())
                data = response.read(MAX_OBJECT_BYTES + 1)
            completed = now()
            if status != 200 or len(data) > MAX_OBJECT_BYTES:
                raise RuntimeError(f"unexpected status/size for {obj['key']}: {status}/{len(data)}")
            if len(data) != obj["listed_size_bytes"]:
                raise RuntimeError(f"listed/download byte mismatch for {obj['key']}")
            content_length = headers.get("Content-Length") or headers.get("content-length")
            if content_length and int(content_length) != len(data):
                raise RuntimeError(f"Content-Length mismatch for {obj['key']}")
            target.parent.mkdir(parents=True, exist_ok=True)
            temp = target.with_suffix(target.suffix + f".{os.getpid()}.part")
            with temp.open("wb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temp, target)
            return {
                "schema": SCHEMA,
                "status": "accepted",
                "sample": obj["sample"],
                "satellite": obj["satellite"],
                "key": obj["key"],
                "url": url,
                "listing_receipt": listing,
                "get_started_utc": started,
                "get_completed_utc": completed,
                "http_status": status,
                "bytes": len(data),
                "sha256": digest(data),
                "etag": headers.get("ETag") or headers.get("etag"),
                "last_modified": headers.get("Last-Modified") or headers.get("last-modified"),
                "content_type": headers.get("Content-Type") or headers.get("content-type"),
                "attempt": attempt,
                "path": target.relative_to(ROOT).as_posix(),
            }
        except (OSError, RuntimeError, ValueError) as exc:
            last_error = exc
            if attempt < 3:
                time.sleep(2 ** (attempt - 1))
    raise RuntimeError(f"failed after 3 attempts for {obj['key']}: {last_error!r}")


def main() -> int:
    output_dir = ROOT / OUTPUT
    output_dir.mkdir(parents=True, exist_ok=True)
    lock = output_dir / ".capture.lock"
    ledger = output_dir / "receipt_ledger.jsonl"
    receipt_path = output_dir / "receipt.json"
    existing_sample_bytes = sum(p.stat().st_size for p in (ROOT / SAMPLE_ROOT).rglob("*.nc") if OUTPUT not in p.relative_to(ROOT).parents)
    expected_new_bytes = sum(obj["listed_size_bytes"] for obj in OBJECTS)
    if existing_sample_bytes + expected_new_bytes > CAP_BYTES:
        raise RuntimeError("project sample byte cap would be exceeded")
    try:
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError as exc:
        raise RuntimeError(f"capture already running: {lock}") from exc
    try:
        os.write(fd, (json.dumps({"pid": os.getpid(), "started_utc": now()}) + "\n").encode())
        os.fsync(fd)
        os.close(fd)

        selection_path = output_dir / "selection.json"
        selection = {
            "schema": SCHEMA,
            "selection_method": "One NWS/WPC-documented winter storm date, sampled at 15Z and 21Z in both GOES views; no temperature labels or market outcomes used.",
            "event_reference": "https://www.wpc.ncep.noaa.gov/storm_summaries/storm1/stormsum_5.html",
            "event_context": "NWS WPC Storm Summary Number 5, issued 2026-01-25 09:00 CST, describes widespread snow, sleet, and freezing rain from the southern Plains into the Mid-Atlantic and New England.",
            "selected_utc": now(),
            "existing_sample_bytes": existing_sample_bytes,
            "estimated_new_bytes": expected_new_bytes,
            "project_cap_bytes": CAP_BYTES,
            "objects": OBJECTS,
        }
        if selection_path.exists():
            prior = json.loads(selection_path.read_text(encoding="utf-8"))
            if prior.get("objects") != OBJECTS:
                raise RuntimeError("frozen storm selection does not match this collector")
        else:
            atomic_json(selection_path, selection)

        old = {}
        if ledger.exists():
            for line in ledger.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    row = json.loads(line)
                    if row.get("status") == "accepted":
                        old[row["key"]] = row
        accepted = []
        for obj in OBJECTS:
            row = fetch_object(obj, old.get(obj["key"]))
            accepted.append(row)
            if obj["key"] not in old:
                with ledger.open("a", encoding="utf-8", newline="\n") as stream:
                    stream.write(json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n")
                    stream.flush()
                    os.fsync(stream.fileno())
            print(f"{row['satellite']} {row['sample']} {row['bytes']} bytes sha256={row['sha256']}")
        actual_new = sum(obj["bytes"] for obj in accepted)
        aggregate = {
            "schema": SCHEMA,
            "status": "complete",
            "created_utc": now(),
            "objects": accepted,
            "total_new_bytes": actual_new,
            "total_existing_plus_new_bytes": existing_sample_bytes + actual_new,
            "project_cap_bytes": CAP_BYTES,
            "receipt_ledger": ledger.relative_to(ROOT).as_posix(),
        }
        atomic_json(receipt_path, aggregate)
        print(f"COMPLETE new_bytes={actual_new} total_bytes={aggregate['total_existing_plus_new_bytes']}")
        print(receipt_path)
    finally:
        try:
            os.close(fd)
        except OSError:
            pass
        lock.unlink(missing_ok=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
