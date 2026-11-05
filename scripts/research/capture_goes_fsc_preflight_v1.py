#!/usr/bin/env python3
"""Bounded, resumable real-source sample for GOES ABI fractional snow cover."""

from __future__ import annotations

import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = "goes_fsc_stratified_source_preflight_v1"
SAMPLE_ROOT = Path("reports/research/goes_abi_fsc_snow_source_feasibility_v1/samples")
OUTPUT = SAMPLE_ROOT / "stratified_source_preflight_v1"
CAP_BYTES = 20 * 1024 * 1024
MAX_OBJECT_BYTES = 5 * 1024 * 1024

OBJECTS = [
    {
        "sample": "winter_morning_20260115T15Z", "satellite": "G18",
        "key": "ABI-L2-FSCC/2026/015/15/OR_ABI-L2-FSCC-M6_G18_s20260151501186_e20260151503559_c20260151505104.nc",
        "listed_size_bytes": 80_013,
    },
    {
        "sample": "winter_morning_20260115T15Z", "satellite": "G19",
        "key": "ABI-L2-FSCC/2026/015/15/OR_ABI-L2-FSCC-M6_G19_s20260151501180_e20260151503553_c20260151505084.nc",
        "listed_size_bytes": 312_182,
    },
    {
        "sample": "winter_afternoon_20260115T21Z", "satellite": "G18",
        "key": "ABI-L2-FSCC/2026/015/21/OR_ABI-L2-FSCC-M6_G18_s20260152101187_e20260152103560_c20260152105225.nc",
        "listed_size_bytes": 229_816,
    },
    {
        "sample": "winter_afternoon_20260115T21Z", "satellite": "G19",
        "key": "ABI-L2-FSCC/2026/015/21/OR_ABI-L2-FSCC-M6_G19_s20260152101164_e20260152103537_c20260152105075.nc",
        "listed_size_bytes": 385_307,
    },
    {
        "sample": "summer_morning_20260715T15Z", "satellite": "G18",
        "key": "ABI-L2-FSCC/2026/196/15/OR_ABI-L2-FSCC-M6_G18_s20261961501192_e20261961503566_c20261961504310.nc",
        "listed_size_bytes": 182_802,
    },
    {
        "sample": "summer_morning_20260715T15Z", "satellite": "G19",
        "key": "ABI-L2-FSCC/2026/196/15/OR_ABI-L2-FSCC-M6_G19_s20261961501178_e20261961503554_c20261961504299.nc",
        "listed_size_bytes": 350_639,
    },
    {
        "sample": "summer_afternoon_20260715T20Z", "satellite": "G18",
        "key": "ABI-L2-FSCC/2026/196/20/OR_ABI-L2-FSCC-M6_G18_s20261962001193_e20261962003566_c20261962004338.nc",
        "listed_size_bytes": 203_004,
    },
    {
        "sample": "summer_afternoon_20260715T20Z", "satellite": "G19",
        "key": "ABI-L2-FSCC/2026/196/20/OR_ABI-L2-FSCC-M6_G19_s20261962001179_e20261962003553_c20261962004331.nc",
        "listed_size_bytes": 421_277,
    },
]


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def read_ledger(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def append_jsonl(path: Path, item: dict) -> None:
    with path.open("a", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(item, sort_keys=True, separators=(",", ":")) + "\n")
        stream.flush()
        os.fsync(stream.fileno())


def atomic_json(path: Path, item: dict) -> None:
    tmp = path.with_name(path.name + f".{os.getpid()}.part")
    with tmp.open("w", encoding="utf-8", newline="\n") as stream:
        json.dump(item, stream, indent=2)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(tmp, path)


def fetch_one(obj: dict, repo: Path, ledger_path: Path, existing: list[dict]) -> dict:
    output_dir = repo / OUTPUT
    target = output_dir / f"{obj['sample']}_{obj['satellite']}.nc"
    accepted = next(
        (
            row for row in reversed(existing)
            if row.get("key") == obj["key"] and row.get("status") == "accepted"
        ),
        None,
    )
    if accepted and target.exists():
        digest = hashlib.sha256(target.read_bytes()).hexdigest()
        if digest != accepted.get("sha256"):
            raise RuntimeError(f"retained file hash differs from accepted receipt: {target}")
        return {**accepted, "resume": "verified_existing"}
    if target.exists():
        raise RuntimeError(f"unreceipted target already exists; preserve for owner review: {target}")

    url = "https://noaa-goes{}.s3.amazonaws.com/{}".format(obj["satellite"][1:], obj["key"])
    if obj["listed_size_bytes"] > MAX_OBJECT_BYTES:
        raise RuntimeError(f"object exceeds per-object cap: {obj['key']}")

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
            if status != 200:
                raise RuntimeError(f"unexpected HTTP status {status}: {url}")
            if len(data) > MAX_OBJECT_BYTES:
                raise RuntimeError(f"response exceeded per-object cap: {url}")
            if len(data) != obj["listed_size_bytes"]:
                raise RuntimeError(
                    f"listed/download byte mismatch for {obj['key']}: "
                    f"{obj['listed_size_bytes']} vs {len(data)}"
                )
            content_length = headers.get("Content-Length") or headers.get("content-length")
            if content_length is not None and int(content_length) != len(data):
                raise RuntimeError(f"Content-Length mismatch for {obj['key']}")
            tmp = target.with_suffix(target.suffix + ".part")
            with tmp.open("wb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(tmp, target)
            record = {
                "schema": SCHEMA,
                "status": "accepted",
                "sample": obj["sample"],
                "satellite": obj["satellite"],
                "key": obj["key"],
                "url": url,
                "request_started_utc": started,
                "request_completed_utc": completed,
                "http_status": status,
                "bytes": len(data),
                "sha256": sha256_bytes(data),
                "etag": headers.get("ETag") or headers.get("etag"),
                "last_modified": headers.get("Last-Modified") or headers.get("last-modified"),
                "content_type": headers.get("Content-Type") or headers.get("content-type"),
                "attempt": attempt,
                "path": str(target.relative_to(repo)).replace("\\", "/"),
            }
            append_jsonl(ledger_path, record)
            return record
        except (OSError, urllib.error.URLError, RuntimeError, ValueError) as exc:
            last_error = exc
            if attempt < 3:
                time.sleep(2 ** (attempt - 1))
    failure = {
        "schema": SCHEMA,
        "status": "retryable_failure",
        "sample": obj["sample"],
        "satellite": obj["satellite"],
        "key": obj["key"],
        "url": url,
        "recorded_utc": now(),
        "attempts": 3,
        "error": repr(last_error),
    }
    append_jsonl(ledger_path, failure)
    raise RuntimeError(f"failed after 3 attempts: {failure['error']}")


def main() -> int:
    repo = Path(__file__).resolve().parents[2]
    output_dir = repo / OUTPUT
    output_dir.mkdir(parents=True, exist_ok=True)
    ledger_path = output_dir / "receipt_ledger.jsonl"
    aggregate_path = output_dir / "receipt.json"
    lock_path = output_dir / ".capture.lock"

    est_new = sum(obj["listed_size_bytes"] for obj in OBJECTS)
    existing_bytes = sum(
        p.stat().st_size for p in (repo / SAMPLE_ROOT).rglob("*.nc")
        if OUTPUT not in p.relative_to(repo).parents
    )
    if existing_bytes + est_new > CAP_BYTES:
        raise RuntimeError(
            f"20 MiB cap exceeded: existing={existing_bytes}, estimated_new={est_new}"
        )

    try:
        fd = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError as exc:
        raise RuntimeError(f"another capture holds {lock_path}") from exc
    try:
        os.write(fd, (json.dumps({"pid": os.getpid(), "started_utc": now()}) + "\n").encode())
        os.fsync(fd)
        os.close(fd)

        selection_path = output_dir / "selection.json"
        selection = {
            "schema": SCHEMA,
            "selection_method": "public NOAA S3 ListObjectsV2 by exact YYYY/DDD/HH prefixes",
            "selection_checked_utc": now(),
            "seasons_windows": ["2026-01-15 15Z", "2026-01-15 21Z", "2026-07-15 15Z", "2026-07-15 20Z"],
            "selection_note": "G19 2026-07-15 21Z and 22Z prefixes had zero objects; 20Z was selected as the nearest same-day afternoon scan available from both satellites.",
            "estimated_new_bytes": est_new,
            "existing_sample_bytes_at_run": existing_bytes,
            "cap_bytes": CAP_BYTES,
            "objects": OBJECTS,
        }
        if selection_path.exists():
            prior_selection = json.loads(selection_path.read_text(encoding="utf-8"))
            if prior_selection.get("objects") != OBJECTS:
                raise RuntimeError("frozen selection differs from this collector configuration")
        else:
            atomic_json(selection_path, selection)

        records = read_ledger(ledger_path)
        for obj in OBJECTS:
            record = fetch_one(obj, repo, ledger_path, records)
            if not any(r.get("key") == record.get("key") and r.get("sha256") == record.get("sha256") for r in records):
                records.append(record)
            print(
                f"{record['satellite']} {record['sample']}: "
                f"{record['bytes']} bytes sha256={record['sha256']} "
                f"GET={record['request_completed_utc']}"
            )

        records = read_ledger(ledger_path)
        accepted = [r for r in records if r.get("status") == "accepted"]
        by_key = {}
        for row in accepted:
            by_key[row["key"]] = row
        expected = {obj["key"] for obj in OBJECTS}
        missing = sorted(expected - set(by_key))
        if missing:
            raise RuntimeError(f"receipt missing accepted keys: {missing}")
        aggregate = {
            "schema": SCHEMA,
            "status": "complete",
            "created_utc": now(),
            "objects": [by_key[obj["key"]] for obj in OBJECTS],
            "total_new_bytes": sum(by_key[obj["key"]]["bytes"] for obj in OBJECTS),
            "total_existing_plus_new_bytes": existing_bytes + sum(by_key[obj["key"]]["bytes"] for obj in OBJECTS),
            "cap_bytes": CAP_BYTES,
            "receipt_ledger": str(ledger_path.relative_to(repo)).replace("\\", "/"),
        }
        atomic_json(aggregate_path, aggregate)
        print(f"COMPLETE new_bytes={aggregate['total_new_bytes']} total_bytes={aggregate['total_existing_plus_new_bytes']}")
        print(str(aggregate_path))
    finally:
        try:
            os.close(fd)
        except OSError:
            pass
        lock_path.unlink(missing_ok=True)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"capture failed: {exc}", file=sys.stderr)
        raise
