"""Recover the frozen 32-record Innovation V2 source gap from NOAA NODD.

The collector is deliberately narrow.  It accepts only the request IDs frozen
in SOURCE_WINDOW_AUDIT.json, downloads the indexed TMP:2 m GRIB messages for the
single 2026-07-16 06Z cycle, validates their embedded identities, and writes a
new immutable recovery version.  Existing experiment caches and ledgers are
read-only inputs.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
import os
import re
import subprocess
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, Iterable

import requests


ROOT = Path(__file__).resolve().parents[2]
REPORT_ROOT = ROOT / "reports/research/fixed_lst_innovation_v2_recovery_v1"
RAW_ROOT = ROOT / "data/raw/fixed_lst_innovation_v2_recovery_v1"
AUTHORITATIVE_AUDIT = (
    ROOT
    / "reports/research/intraday_settlement_window_alignment_v1/innovation_v2"
    / "SOURCE_WINDOW_AUDIT.json"
)
STATIONS_PATH = ROOT / "configs/geographic_rich_native_transfer_v1.json"
SOURCE_CYCLE = "2026-07-16T06:00:00Z"
VALID_TIME = "2026-07-17T06:00:00Z"
FORECAST_HOUR = 24
GFS_BASE = "https://noaa-gfs-bdp-pds.s3.amazonaws.com"
GEFS_BASE = "https://noaa-gefs-pds.s3.amazonaws.com"
CONTENT_RANGE_RE = re.compile(r"bytes (\d+)-(\d+)/(\d+)")


class RecoveryError(RuntimeError):
    """Fail-closed source recovery error."""


@dataclass(frozen=True)
class FrozenRequest:
    request_key: str
    kind: str
    member: str


def sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def canonical_bytes(value: Any) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode(
        "ascii"
    )


def deterministic_gzip(payload: bytes) -> bytes:
    output = io.BytesIO()
    with gzip.GzipFile(filename="", fileobj=output, mode="wb", mtime=0) as handle:
        handle.write(payload)
    return output.getvalue()


def atomic_write(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + f".{os.getpid()}.part")
    with temporary.open("wb") as handle:
        handle.write(payload)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def expected_requests() -> list[FrozenRequest]:
    result = [FrozenRequest(f"gfs|{SOURCE_CYCLE}|24", "gfs", "")]
    for member in ["c00", *[f"p{i:02d}" for i in range(1, 31)]]:
        result.append(
            FrozenRequest(f"gefs|{SOURCE_CYCLE}|{member}|24", "gefs", member)
        )
    return result


def load_frozen_requests(path: Path = AUTHORITATIVE_AUDIT) -> list[FrozenRequest]:
    document = json.loads(path.read_bytes())
    rows = document.get("missing_requests")
    if not isinstance(rows, list):
        raise RecoveryError("authoritative audit lacks missing_requests")
    observed: list[FrozenRequest] = []
    for row in rows:
        key = str(row.get("request_key") or "")
        pieces = key.split("|")
        if row.get("kind") == "gfs" and len(pieces) == 3:
            observed.append(FrozenRequest(key, "gfs", ""))
        elif row.get("kind") == "gefs" and len(pieces) == 4:
            observed.append(FrozenRequest(key, "gefs", pieces[2]))
        else:
            raise RecoveryError(f"invalid frozen request row: {row!r}")
    if len({row.request_key for row in observed}) != 32:
        raise RecoveryError("frozen manifest must contain 32 unique requests")
    if observed != expected_requests():
        raise RecoveryError("frozen request set/order differs from exact approved scope")
    return observed


def request_url(request: FrozenRequest) -> str:
    if request.kind == "gfs":
        return (
            f"{GFS_BASE}/gfs.20260716/06/atmos/"
            "gfs.t06z.pgrb2.0p25.f024"
        )
    prefix = "gec" if request.member == "c00" else "gep"
    number = request.member[1:]
    return (
        f"{GEFS_BASE}/gefs.20260716/06/atmos/pgrb2ap5/"
        f"{prefix}{number}.t06z.pgrb2a.0p50.f024"
    )


def select_tmp2m(index_payload: bytes, request: FrozenRequest) -> tuple[str, int, int]:
    try:
        lines = index_payload.decode("ascii").splitlines()
    except UnicodeDecodeError as exc:
        raise RecoveryError("index is not ASCII") from exc
    parsed: list[tuple[str, int, list[str]]] = []
    for line in lines:
        fields = line.strip().split(":")
        if len(fields) < 6:
            continue
        try:
            offset = int(fields[1])
        except ValueError:
            continue
        parsed.append((line.strip(), offset, fields))
    matches = []
    for position, (_, _, fields) in enumerate(parsed):
        if (
            fields[2].strip() == "d=2026071606"
            and fields[3].strip() == "TMP"
            and fields[4].strip() == "2 m above ground"
            and "24 hour fcst" in {field.strip() for field in fields[5:]}
        ):
            matches.append(position)
    if len(matches) != 1:
        raise RecoveryError(f"TMP:2 m index candidate count is {len(matches)}")
    position = matches[0]
    if position + 1 >= len(parsed):
        raise RecoveryError("selected TMP:2 m index record has no following offset")
    line, start, _ = parsed[position]
    end = parsed[position + 1][1] - 1
    if end < start:
        raise RecoveryError("invalid selected byte range")
    if request.kind == "gefs":
        expected_ens = "ENS=low-res ctl" if request.member == "c00" else f"ENS=+{int(request.member[1:])}"
        if expected_ens not in line.split(":"):
            raise RecoveryError(f"GEFS member identity missing from index: {expected_ens}")
    return line, start, end


def _strong_etag(response: requests.Response, context: str) -> str:
    etag = str(response.headers.get("ETag") or "")
    if not etag or etag.startswith("W/"):
        raise RecoveryError(f"{context} lacks a strong ETag")
    return etag


def _last_modified(response: requests.Response, context: str) -> str:
    raw = str(response.headers.get("Last-Modified") or "")
    try:
        parsed = parsedate_to_datetime(raw).astimezone(timezone.utc)
    except (TypeError, ValueError) as exc:
        raise RecoveryError(f"{context} has invalid Last-Modified") from exc
    return parsed.strftime("%Y-%m-%dT%H:%M:%SZ")


def get_with_retries(
    session: requests.Session,
    url: str,
    *,
    headers: dict[str, str] | None = None,
    attempts: int = 5,
    timeout: int = 120,
) -> requests.Response:
    errors = []
    for attempt in range(1, attempts + 1):
        try:
            response = session.get(url, headers=headers, timeout=timeout)
            if response.status_code in {200, 206}:
                return response
            errors.append(f"attempt {attempt}: HTTP {response.status_code}")
        except requests.RequestException as exc:
            errors.append(f"attempt {attempt}: {type(exc).__name__}")
        if attempt < attempts:
            time.sleep(min(8, 2 ** (attempt - 1)))
    raise RecoveryError(f"source request failed for {url}: {'; '.join(errors)}")


def decode_and_extract(
    payload: bytes,
    request: FrozenRequest,
    stations: dict[str, dict[str, Any]],
) -> tuple[dict[str, float], dict[str, Any], dict[str, Any]]:
    try:
        import eccodes
    except ImportError as exc:
        raise RecoveryError("eccodes is required for embedded identity validation") from exc
    handle = None
    try:
        handle = eccodes.codes_new_from_message(payload)
        embedded = {
            "short_name": str(eccodes.codes_get(handle, "shortName")),
            "type_of_level": str(eccodes.codes_get(handle, "typeOfLevel")),
            "level": int(eccodes.codes_get(handle, "level")),
            "data_date": int(eccodes.codes_get(handle, "dataDate")),
            "data_time": int(eccodes.codes_get(handle, "dataTime")),
            "forecast_hour": int(eccodes.codes_get(handle, "endStep")),
            "grid_ni": int(eccodes.codes_get(handle, "Ni")),
            "grid_nj": int(eccodes.codes_get(handle, "Nj")),
        }
        expected_grid = (1440, 721) if request.kind == "gfs" else (720, 361)
        if (
            embedded["short_name"] not in {"2t", "t"}
            or embedded["type_of_level"] != "heightAboveGround"
            or embedded["level"] != 2
            or embedded["data_date"] != 20260716
            or embedded["data_time"] != 600
            or embedded["forecast_hour"] != FORECAST_HOUR
            or (embedded["grid_ni"], embedded["grid_nj"]) != expected_grid
        ):
            raise RecoveryError(f"embedded GRIB identity mismatch: {embedded}")
        values: dict[str, float] = {}
        grid: dict[str, Any] = {}
        for station in sorted(stations):
            target = stations[station]
            nearest = eccodes.codes_grib_find_nearest(
                handle,
                float(target["lat"]),
                float(target["lon"]),
                is_lsm=False,
                npoints=1,
            )[0]
            kelvin = float(nearest["value"])
            if not 180 <= kelvin <= 340:
                raise RecoveryError(f"invalid extracted temperature for {station}")
            values[station] = round((kelvin - 273.15) * 9.0 / 5.0 + 32.0, 4)
            longitude = float(nearest["lon"])
            grid[station] = {
                "requested_lat": float(target["lat"]),
                "requested_lon": float(target["lon"]),
                "grid_lat": float(nearest["lat"]),
                "grid_lon": longitude - 360.0 if longitude > 180 else longitude,
                "grid_index": int(nearest["index"]),
                "temperature_2m_kelvin": round(kelvin, 4),
            }
        embedded["eccodes_version"] = str(getattr(eccodes, "__version__", "unknown"))
        return values, grid, embedded
    except RecoveryError:
        raise
    except Exception as exc:
        raise RecoveryError(f"GRIB decode failed: {type(exc).__name__}:{exc}") from exc
    finally:
        if handle is not None:
            eccodes.codes_release(handle)


def record_path(report_root: Path, request: FrozenRequest) -> Path:
    digest = hashlib.sha256(request.request_key.encode("ascii")).hexdigest()
    return report_root / "source_records" / digest[:2] / f"{digest}.json.gz"


def raw_request_root(raw_root: Path, request: FrozenRequest) -> Path:
    digest = hashlib.sha256(request.request_key.encode("ascii")).hexdigest()
    return raw_root / "requests" / digest[:2] / digest


def read_record(path: Path) -> dict[str, Any]:
    with gzip.open(path, "rt", encoding="ascii") as handle:
        return json.load(handle)


def validate_existing_record(
    path: Path, request: FrozenRequest, root: Path = ROOT
) -> dict[str, Any]:
    try:
        record = read_record(path)
    except Exception as exc:
        raise RecoveryError(f"accepted record is unreadable: {path}") from exc
    if record.get("request_key") != request.request_key or record.get("status") != "ok":
        raise RecoveryError(f"accepted record identity mismatch: {path}")
    payload = record.get("payload", {})
    if (
        payload.get("cycle_utc") != SOURCE_CYCLE
        or int(payload.get("forecast_hour", -1)) != FORECAST_HOUR
        or payload.get("valid_time_utc") != VALID_TIME
        or payload.get("model") != request.kind
        or (request.kind == "gefs" and payload.get("member") != request.member)
    ):
        raise RecoveryError(f"accepted payload identity mismatch: {path}")
    for raw in record.get("raw_objects", {}).values():
        raw_path = root / raw["path"]
        if (
            not raw_path.is_file()
            or raw_path.stat().st_size != int(raw["bytes"])
            or sha256_file(raw_path) != raw["sha256"]
        ):
            raise RecoveryError(f"accepted raw source bytes changed: {raw_path}")
    if set(payload.get("values", {})) != {
        "KATL",
        "KAUS",
        "KBOS",
        "KDEN",
        "KLAX",
        "KMSY",
        "KPHX",
        "KSEA",
    }:
        raise RecoveryError(f"accepted station extraction set mismatch: {path}")
    return record


def _relative(path: Path, root: Path) -> str:
    return path.resolve().relative_to(root.resolve()).as_posix()


def recover_one(
    session: requests.Session,
    request: FrozenRequest,
    stations: dict[str, dict[str, Any]],
    report_root: Path,
    raw_root: Path,
    extractor: dict[str, Any],
) -> dict[str, Any]:
    accepted = record_path(report_root, request)
    if accepted.exists():
        return validate_existing_record(accepted, request)
    raw_dir = raw_request_root(raw_root, request)
    raw_dir.mkdir(parents=True, exist_ok=True)
    for part in raw_dir.glob("*.part"):
        part.unlink()
    url = request_url(request)
    index_response = get_with_retries(session, url + ".idx")
    if index_response.status_code != 200:
        raise RecoveryError("index request did not return HTTP 200")
    index_payload = bytes(index_response.content)
    selected_line, start, end = select_tmp2m(index_payload, request)
    grib_response = get_with_retries(
        session, url, headers={"Range": f"bytes={start}-{end}"}
    )
    if grib_response.status_code != 206:
        raise RecoveryError("GRIB range request did not return HTTP 206")
    range_payload = bytes(grib_response.content)
    content_range = str(grib_response.headers.get("Content-Range") or "")
    match = CONTENT_RANGE_RE.fullmatch(content_range)
    if (
        not match
        or int(match.group(1)) != start
        or int(match.group(2)) != end
        or len(range_payload) != end - start + 1
        or not range_payload.startswith(b"GRIB")
        or not range_payload.endswith(b"7777")
    ):
        raise RecoveryError("GRIB byte-range identity mismatch")
    values, grid, embedded = decode_and_extract(range_payload, request, stations)
    index_path = raw_dir / "source.idx"
    grib_path = raw_dir / "temperature_2m.grib2"
    atomic_write(index_path, index_payload)
    atomic_write(grib_path, range_payload)
    retrieved_at = utc_now()
    payload: dict[str, Any] = {
        "model": request.kind,
        "cycle_utc": SOURCE_CYCLE,
        "forecast_hour": FORECAST_HOUR,
        "valid_time_utc": VALID_TIME,
        "values": values,
        "lineage": {
            "source_archive": "NOAA Open Data Dissemination on AWS",
            "index_url": url + ".idx",
            "index_etag": _strong_etag(index_response, "index"),
            "index_last_modified_utc": _last_modified(index_response, "index"),
            "index_content_length": len(index_payload),
            "index_payload_sha256": sha256_bytes(index_payload),
            "selected_index_record": selected_line,
            "grib_url": url,
            "grib_etag": _strong_etag(grib_response, "GRIB object"),
            "grib_last_modified_utc": _last_modified(grib_response, "GRIB object"),
            "grib_object_length": int(match.group(3)),
            "grib_byte_range": f"{start}-{end}",
            "grib_content_range": content_range,
            "grib_range_payload_sha256": sha256_bytes(range_payload),
            "retrieved_at_utc": retrieved_at,
            "embedded_grib_identity": embedded,
            "station_grid_extraction": grid,
            "extractor": extractor,
        },
    }
    if request.kind == "gefs":
        payload["member"] = request.member
    record = {
        "schema_version": 1,
        "request_key": request.request_key,
        "status": "ok",
        "payload": payload,
        "raw_objects": {
            "index": {
                "path": _relative(index_path, ROOT),
                "bytes": len(index_payload),
                "sha256": sha256_bytes(index_payload),
            },
            "grib_range": {
                "path": _relative(grib_path, ROOT),
                "bytes": len(range_payload),
                "sha256": sha256_bytes(range_payload),
            },
        },
    }
    atomic_write(accepted, deterministic_gzip(canonical_bytes(record)))
    return validate_existing_record(accepted, request)


def git_head() -> str:
    return subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
    ).strip()


def extractor_identity() -> dict[str, Any]:
    script = Path(__file__).resolve()
    return {
        "commit": git_head(),
        "path": script.relative_to(ROOT).as_posix(),
        "sha256": sha256_file(script),
    }


def write_manifest(
    report_root: Path,
    raw_root: Path,
    requests_: Iterable[FrozenRequest],
    records: list[dict[str, Any]],
    extractor: dict[str, Any],
) -> Path:
    requests_list = list(requests_)
    if len(records) != len(requests_list) or len(records) != 32:
        raise RecoveryError("refusing to write an incomplete recovery manifest")
    request_keys = [record["request_key"] for record in records]
    if request_keys != [request.request_key for request in requests_list]:
        raise RecoveryError("accepted record order/identity differs from frozen manifest")
    paths = [record_path(report_root, request) for request in requests_list]
    manifest = {
        "schema_version": 1,
        "recovery_id": "fixed_lst_innovation_v2_recovery_v1",
        "verdict": "PASS_ALL_32_EXACT_RECORDS_RECOVERED",
        "completed_at_utc": utc_now(),
        "authoritative_request_manifest": {
            "path": _relative(AUTHORITATIVE_AUDIT, ROOT),
            "sha256": sha256_file(AUTHORITATIVE_AUDIT),
        },
        "cycle_utc": SOURCE_CYCLE,
        "forecast_hour": FORECAST_HOUR,
        "valid_time_utc": VALID_TIME,
        "record_count": 32,
        "gfs_record_count": 1,
        "gefs_record_count": 31,
        "gefs_members": ["c00", *[f"p{i:02d}" for i in range(1, 31)]],
        "raw_root": _relative(raw_root, ROOT),
        "extractor": extractor,
        "records": [
            {
                "request_key": request.request_key,
                "path": _relative(path, ROOT),
                "bytes": path.stat().st_size,
                "sha256": sha256_file(path),
                "source_url": record["payload"]["lineage"]["grib_url"],
                "source_etag": record["payload"]["lineage"]["grib_etag"],
                "raw_range_sha256": record["payload"]["lineage"][
                    "grib_range_payload_sha256"
                ],
            }
            for request, path, record in zip(requests_list, paths, records, strict=True)
        ],
    }
    path = report_root / "SOURCE_RECOVERY_MANIFEST.json"
    atomic_write(path, canonical_bytes(manifest))
    return path


def cleanup_parts(*roots: Path) -> None:
    survivors = []
    for root in roots:
        if not root.exists():
            continue
        for path in root.rglob("*.part"):
            path.unlink()
        survivors.extend(root.rglob("*.part"))
    if survivors:
        raise RecoveryError(f"partial files survive completion: {survivors}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audit", type=Path, default=AUTHORITATIVE_AUDIT)
    parser.add_argument("--report-root", type=Path, default=REPORT_ROOT)
    parser.add_argument("--raw-root", type=Path, default=RAW_ROOT)
    parser.add_argument("--max-records", type=int, default=0)
    args = parser.parse_args()
    requests_ = load_frozen_requests(args.audit.resolve())
    stations_document = json.loads(STATIONS_PATH.read_bytes())["stations"]
    stations = {
        station: stations_document[station]
        for station in ["KATL", "KAUS", "KBOS", "KDEN", "KLAX", "KMSY", "KPHX", "KSEA"]
    }
    extractor = extractor_identity()
    selected = requests_[: args.max_records or None]
    records = []
    with requests.Session() as session:
        for number, request in enumerate(selected, 1):
            records.append(
                recover_one(
                    session,
                    request,
                    stations,
                    args.report_root.resolve(),
                    args.raw_root.resolve(),
                    extractor,
                )
            )
            print(
                json.dumps(
                    {
                        "accepted": number,
                        "selected": len(selected),
                        "request_key": request.request_key,
                    },
                    sort_keys=True,
                ),
                flush=True,
            )
    cleanup_parts(args.report_root.resolve(), args.raw_root.resolve())
    if len(selected) == 32:
        manifest = write_manifest(
            args.report_root.resolve(),
            args.raw_root.resolve(),
            requests_,
            records,
            extractor,
        )
        print(json.dumps({"verdict": "PASS", "manifest": str(manifest)}))
    else:
        print(json.dumps({"verdict": "PARTIAL_SMOKE", "records": len(records)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
