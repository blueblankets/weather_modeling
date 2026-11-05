#!/usr/bin/env python3
"""Capture four public GOES FSC scans one day after a documented snowstorm."""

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
SAMPLES = Path("reports/research/goes_abi_fsc_snow_source_feasibility_v1/samples")
OUTPUT = SAMPLES / "winter_poststorm_20260126_v1"
CAP_BYTES = 20 * 1024 * 1024
MAX_OBJECT_BYTES = 2 * 1024 * 1024
SCHEMA = "goes_fsc_poststorm_sample_v1"
WPC_REFERENCE = "https://www.wpc.ncep.noaa.gov/storm_summaries/storm1/stormsum_5.html"
OBJECTS = [
    ("poststorm_morning_20260126T15Z", "G18", "ABI-L2-FSCC/2026/026/15/OR_ABI-L2-FSCC-M6_G18_s20260261501181_e20260261503555_c20260261505160.nc", 80_591),
    ("poststorm_morning_20260126T15Z", "G19", "ABI-L2-FSCC/2026/026/15/OR_ABI-L2-FSCC-M6_G19_s20260261501177_e20260261503550_c20260261505158.nc", 516_688),
    ("poststorm_afternoon_20260126T21Z", "G18", "ABI-L2-FSCC/2026/026/21/OR_ABI-L2-FSCC-M6_G18_s20260262101182_e20260262103555_c20260262105144.nc", 211_250),
    ("poststorm_afternoon_20260126T21Z", "G19", "ABI-L2-FSCC/2026/026/21/OR_ABI-L2-FSCC-M6_G19_s20260262101177_e20260262103550_c20260262105175.nc", 604_891),
]


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def atomic_json(path: Path, value: dict) -> None:
    temp = path.with_name(path.name + f".{os.getpid()}.part")
    with temp.open("w", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, indent=2)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temp, path)


def list_object(sat: str, key: str, size: int) -> dict:
    prefix = key.rsplit("/", 1)[0] + "/"
    base = f"https://noaa-goes{sat[1:]}.s3.amazonaws.com/"
    url = base + "?" + urllib.parse.urlencode({"list-type": "2", "prefix": prefix})
    started = utc_now()
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "weather_markets_GOES_FSC_preflight/1.0"}), timeout=40) as response:
        status, headers, body = response.status, dict(response.headers.items()), response.read(1_000_000)
    completed = utc_now()
    if status != 200:
        raise RuntimeError(f"listing failed: {status} {url}")
    root = ET.fromstring(body)
    ns = {"s": "http://s3.amazonaws.com/doc/2006-03-01/"}
    rows = [
        {"key": n.findtext("s:Key", default="", namespaces=ns),
         "size_bytes": int(n.findtext("s:Size", default="0", namespaces=ns)),
         "last_modified": n.findtext("s:LastModified", default="", namespaces=ns)}
        for n in root.findall("s:Contents", ns)
    ]
    match = [row for row in rows if row["key"] == key]
    if len(match) != 1 or match[0]["size_bytes"] != size:
        raise RuntimeError(f"listing identity/size mismatch: {key} {match}")
    return {"url": url, "started_utc": started, "completed_utc": completed,
            "status": status, "response_date": headers.get("Date"), "prefix_count": len(rows), **match[0]}


def main() -> int:
    out = ROOT / OUTPUT
    out.mkdir(parents=True, exist_ok=True)
    lock = out / ".capture.lock"
    ledger = out / "receipt_ledger.jsonl"
    receipt_path = out / "receipt.json"
    objects = [{"sample": name, "satellite": sat, "key": key, "listed_size_bytes": size}
               for name, sat, key, size in OBJECTS]
    projected = sum(row["listed_size_bytes"] for row in objects)
    prior_bytes = sum(p.stat().st_size for p in (ROOT / SAMPLES).rglob("*.nc") if OUTPUT not in p.relative_to(ROOT).parents)
    if projected + prior_bytes > CAP_BYTES:
        raise RuntimeError("20 MiB all-sample cap would be exceeded")
    try:
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError as exc:
        raise RuntimeError(f"capture lock exists: {lock}") from exc
    try:
        os.write(fd, json.dumps({"pid": os.getpid(), "started_utc": utc_now()}).encode())
        os.fsync(fd)
        os.close(fd)
        selection_path = out / "selection.json"
        selection = {
            "schema": SCHEMA,
            "selection_method": "Four GOES scans one day after the NWS/WPC-documented Jan 24-26 2026 winter storm; use product DQF/FSC only, no temperature labels or market outcomes.",
            "event_reference": WPC_REFERENCE,
            "selected_utc": utc_now(),
            "prior_sample_bytes": prior_bytes,
            "estimated_new_bytes": projected,
            "all_sample_cap_bytes": CAP_BYTES,
            "objects": objects,
        }
        if selection_path.exists():
            old_selection = json.loads(selection_path.read_text(encoding="utf-8"))
            if old_selection.get("objects") != objects:
                raise RuntimeError("poststorm sample config changed after freeze")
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
        for item in objects:
            target = out / f"{item['sample']}_{item['satellite']}.nc"
            if item["key"] in old:
                record = old[item["key"]]
                if not target.is_file() or sha(target.read_bytes()) != record["sha256"]:
                    raise RuntimeError(f"resume hash mismatch: {target}")
                accepted.append(record)
                continue
            if target.exists():
                raise RuntimeError(f"unreceipted file exists; preserve: {target}")
            listing = list_object(item["satellite"], item["key"], item["listed_size_bytes"])
            url = f"https://noaa-goes{item['satellite'][1:]}.s3.amazonaws.com/{item['key']}"
            last_error = None
            for attempt in range(1, 4):
                started = utc_now()
                try:
                    request = urllib.request.Request(url, headers={"User-Agent": "weather_markets_GOES_FSC_preflight/1.0"})
                    with urllib.request.urlopen(request, timeout=40) as response:
                        status, headers = response.status, dict(response.headers.items())
                        data = response.read(MAX_OBJECT_BYTES + 1)
                    completed = utc_now()
                    if status != 200 or len(data) > MAX_OBJECT_BYTES or len(data) != item["listed_size_bytes"]:
                        raise RuntimeError(f"bad response status/size {status}/{len(data)} for {item['key']}")
                    content_length = headers.get("Content-Length")
                    if content_length and int(content_length) != len(data):
                        raise RuntimeError(f"Content-Length mismatch for {item['key']}")
                    tmp = target.with_suffix(target.suffix + f".{os.getpid()}.part")
                    with tmp.open("wb") as stream:
                        stream.write(data)
                        stream.flush()
                        os.fsync(stream.fileno())
                    os.replace(tmp, target)
                    record = {
                        "schema": SCHEMA, "status": "accepted", **item,
                        "url": url, "listing_receipt": listing,
                        "get_started_utc": started, "get_completed_utc": completed,
                        "http_status": status, "bytes": len(data), "sha256": sha(data),
                        "etag": headers.get("ETag"), "last_modified": headers.get("Last-Modified"),
                        "content_type": headers.get("Content-Type"), "attempt": attempt,
                        "path": target.relative_to(ROOT).as_posix(),
                    }
                    with ledger.open("a", encoding="utf-8", newline="\n") as stream:
                        stream.write(json.dumps(record, sort_keys=True, separators=(",", ":")) + "\n")
                        stream.flush()
                        os.fsync(stream.fileno())
                    accepted.append(record)
                    print(f"{item['satellite']} {item['sample']} {len(data)} bytes sha256={record['sha256']}")
                    break
                except (OSError, RuntimeError, ValueError) as exc:
                    last_error = exc
                    if attempt < 3:
                        time.sleep(2 ** (attempt - 1))
            else:
                raise RuntimeError(f"failed after 3 attempts for {item['key']}: {last_error!r}")

        new_bytes = sum(row["bytes"] for row in accepted)
        receipt = {
            "schema": SCHEMA, "status": "complete", "created_utc": utc_now(),
            "objects": accepted, "new_bytes": new_bytes,
            "prior_samples_plus_this_sample_bytes": prior_bytes + new_bytes,
            "all_sample_cap_bytes": CAP_BYTES,
            "receipt_ledger": ledger.relative_to(ROOT).as_posix(),
        }
        atomic_json(receipt_path, receipt)
        print(f"COMPLETE new_bytes={new_bytes} total_bytes={prior_bytes + new_bytes}")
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
