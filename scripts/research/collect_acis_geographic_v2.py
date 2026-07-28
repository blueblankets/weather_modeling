"""Collect lineage-certified ACIS daily maxima for geographic v2.

The collector deliberately owns its evidence format. It never consumes legacy
ACIS CSVs, and it only resumes a response that can be revalidated from its
content-addressed raw bytes under the current policy and collector hashes.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Callable

import requests


ACIS_URL = "https://data.rcc-acis.org/StnData"
SCHEMA_VERSION = 1
EXPECTED_START = date(2025, 9, 1)
EXPECTED_END = date(2026, 6, 30)
EXPECTED_STATION_COUNT = 20
COORDINATE_TOLERANCE_DEGREES = 0.15
CSV_FIELDS = ("station", "date", "maxt")


class CollectionError(RuntimeError):
    """Raised when evidence or the locked collection surface is invalid."""


@dataclass(frozen=True)
class Station:
    code: str
    latitude: float
    longitude: float
    catalog_name: str


@dataclass(frozen=True)
class Surface:
    policy_sha256: str
    catalog_sha256: str
    start_date: date
    end_date: date
    dates: tuple[str, ...]
    stations: tuple[Station, ...]


@dataclass(frozen=True)
class ParsedResponse:
    rows: tuple[dict[str, str], ...]
    meta: dict[str, Any]
    duplicate_count: int
    missing_dates: tuple[str, ...]
    nonnumeric_count: int


def canonical_json_bytes(value: Any) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=True,
        allow_nan=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def normalized_file_sha256(path: Path) -> str:
    text = path.read_text(encoding="utf-8")
    return sha256_bytes(text.replace("\r\n", "\n").encode("utf-8"))


def inclusive_dates(start: date, end: date) -> tuple[str, ...]:
    count = (end - start).days + 1
    return tuple((start + timedelta(days=offset)).isoformat() for offset in range(count))


def load_surface(policy_path: Path) -> Surface:
    policy_path = policy_path.resolve()
    policy = json.loads(policy_path.read_text(encoding="utf-8"))
    start = date.fromisoformat(str(policy["data_start"]))
    end = date.fromisoformat(str(policy["holdout_end"]))
    if (start, end) != (EXPECTED_START, EXPECTED_END):
        raise CollectionError(
            "geographic v2 ACIS surface must be exactly "
            f"{EXPECTED_START} through {EXPECTED_END}"
        )

    root = policy_path.parent.parent
    catalog_path = (root / str(policy["station_catalog_source"])).resolve()
    expected_catalog_hash = str(policy["station_catalog_source_normalized_sha256"])
    catalog_hash = normalized_file_sha256(catalog_path)
    if catalog_hash != expected_catalog_hash:
        raise CollectionError(
            "station catalog hash mismatch: "
            f"expected={expected_catalog_hash} observed={catalog_hash}"
        )
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))

    core = [str(item) for item in policy["core_market_training_stations"]]
    holdout = [str(item) for item in policy["holdout_stations"]]
    codes = core + holdout
    if len(codes) != EXPECTED_STATION_COUNT or len(set(codes)) != len(codes):
        raise CollectionError("policy must contain exactly 20 unique locked stations")
    if set(core) & set(holdout):
        raise CollectionError("core and holdout station surfaces overlap")

    stations = []
    for code in sorted(codes):
        item = catalog["stations"].get(code)
        if not isinstance(item, dict):
            raise CollectionError(f"station {code} is absent from the locked catalog")
        stations.append(
            Station(
                code=code,
                latitude=float(item["lat"]),
                longitude=float(item["lon"]),
                catalog_name=str(item["name"]),
            )
        )

    dates = inclusive_dates(start, end)
    if len(dates) != 303:
        raise CollectionError(f"locked date surface unexpectedly has {len(dates)} dates")
    return Surface(
        policy_sha256=normalized_file_sha256(policy_path),
        catalog_sha256=catalog_hash,
        start_date=start,
        end_date=end,
        dates=dates,
        stations=tuple(stations),
    )


def request_payload(station: Station, surface: Surface) -> dict[str, Any]:
    return {
        "edate": surface.end_date.isoformat(),
        "elems": [{"interval": "dly", "name": "maxt"}],
        "output": "json",
        "sdate": surface.start_date.isoformat(),
        "sid": f"{station.code} icao",
    }


def _canonical_number(value: Any) -> str | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = Decimal(str(value).strip())
    except (InvalidOperation, ValueError):
        return None
    if not number.is_finite():
        return None
    rendered = format(number, "f")
    if "." in rendered:
        rendered = rendered.rstrip("0").rstrip(".")
    return rendered or "0"


def _validate_meta(meta: Any, station: Station) -> dict[str, Any]:
    if not isinstance(meta, dict):
        raise CollectionError("ACIS response meta is not an object")

    raw_sids = meta.get("sids")
    if not isinstance(raw_sids, list) or not raw_sids:
        raise CollectionError("ACIS response meta has no station identifiers")
    identities: set[tuple[str, str]] = set()
    normalized_sids: list[str] = []
    for item in raw_sids:
        if not isinstance(item, str):
            raise CollectionError("ACIS response station identifier is not text")
        parts = item.strip().rsplit(maxsplit=1)
        if len(parts) != 2 or not parts[1].isdigit():
            raise CollectionError(
                f"ACIS response station identifier is malformed: {item!r}"
            )
        identities.add((parts[0].casefold(), parts[1]))
        normalized_sids.append(f"{parts[0]} {parts[1]}")
    expected_sid = (station.code.casefold(), "5")
    if expected_sid not in identities:
        raise CollectionError(
            "ACIS station substitution: exact ICAO identifier "
            f"{station.code!r} type 5 absent from response meta"
        )

    name = meta.get("name")
    if not isinstance(name, str) or not name.strip():
        raise CollectionError("ACIS response meta has no station name")

    coordinates = meta.get("ll")
    if (
        not isinstance(coordinates, (list, tuple))
        or len(coordinates) != 2
        or isinstance(coordinates[0], bool)
        or isinstance(coordinates[1], bool)
    ):
        raise CollectionError("ACIS response meta has no valid [lon, lat] coordinates")
    try:
        longitude = float(coordinates[0])
        latitude = float(coordinates[1])
    except (TypeError, ValueError) as exc:
        raise CollectionError("ACIS response coordinates are nonnumeric") from exc
    if not math.isfinite(latitude) or not math.isfinite(longitude):
        raise CollectionError("ACIS response coordinates are non-finite")
    if (
        abs(latitude - station.latitude) > COORDINATE_TOLERANCE_DEGREES
        or abs(longitude - station.longitude) > COORDINATE_TOLERANCE_DEGREES
    ):
        raise CollectionError(
            "ACIS station coordinates do not match the locked catalog: "
            f"expected=({station.latitude},{station.longitude}) "
            f"observed=({latitude},{longitude})"
        )

    return {
        "name": name.strip(),
        "sids": sorted(normalized_sids, key=str.casefold),
        "latitude": latitude,
        "longitude": longitude,
        "catalog_name": station.catalog_name,
    }


def parse_response(raw: bytes, station: Station, dates: tuple[str, ...]) -> ParsedResponse:
    try:
        body = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise CollectionError("ACIS response is not valid JSON") from exc
    if not isinstance(body, dict):
        raise CollectionError("ACIS response root is not an object")
    meta = _validate_meta(body.get("meta"), station)
    data = body.get("data")
    if not isinstance(data, list):
        raise CollectionError("ACIS response data is not a list")

    expected = set(dates)
    by_date: dict[str, str] = {}
    duplicate_count = 0
    nonnumeric_count = 0
    out_of_surface: list[str] = []
    malformed_count = 0
    for item in data:
        if not isinstance(item, list) or len(item) < 2:
            malformed_count += 1
            continue
        day = str(item[0])
        if day not in expected:
            out_of_surface.append(day)
            continue
        if day in by_date:
            duplicate_count += 1
            continue
        value = _canonical_number(item[1])
        if value is None:
            nonnumeric_count += 1
            continue
        by_date[day] = value

    missing = tuple(day for day in dates if day not in by_date)
    if malformed_count:
        raise CollectionError(f"ACIS response contains {malformed_count} malformed rows")
    if out_of_surface:
        raise CollectionError(
            f"ACIS response contains {len(out_of_surface)} out-of-surface dates"
        )
    if duplicate_count or missing or nonnumeric_count:
        raise CollectionError(
            "ACIS response is incomplete: "
            f"duplicates={duplicate_count} missing={len(missing)} "
            f"nonnumeric={nonnumeric_count}"
        )

    rows = tuple(
        {"station": station.code, "date": day, "maxt": by_date[day]}
        for day in dates
    )
    return ParsedResponse(
        rows=rows,
        meta=meta,
        duplicate_count=duplicate_count,
        missing_dates=missing,
        nonnumeric_count=nonnumeric_count,
    )


def _atomic_write(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.write_bytes(content)
    os.replace(temporary, path)


def preserve_raw(output_dir: Path, raw: bytes) -> tuple[str, Path]:
    digest = sha256_bytes(raw)
    path = output_dir / "raw" / "sha256" / digest[:2] / f"{digest}.json"
    if path.exists():
        if path.read_bytes() != raw:
            raise CollectionError(f"content-address collision at {path}")
    else:
        _atomic_write(path, raw)
    return digest, path


def _record_hash(record: dict[str, Any]) -> str:
    return sha256_bytes(canonical_json_bytes(record))


def append_evidence(path: Path, record: dict[str, Any]) -> None:
    body = dict(record)
    body["evidence_sha256"] = _record_hash(body)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(canonical_json_bytes(body).decode("ascii") + "\n")
        handle.flush()
        os.fsync(handle.fileno())


def read_evidence(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    records = []
    with path.open(encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError as exc:
                raise CollectionError(
                    f"malformed evidence JSON at line {line_number}"
                ) from exc
            claimed = record.pop("evidence_sha256", None)
            observed = _record_hash(record)
            if claimed != observed:
                raise CollectionError(
                    f"evidence hash mismatch at line {line_number}"
                )
            record["evidence_sha256"] = claimed
            records.append(record)
    return records


def _safe_raw_path(output_dir: Path, digest: str, claimed: str) -> Path:
    expected = output_dir / "raw" / "sha256" / digest[:2] / f"{digest}.json"
    try:
        resolved_claimed = (output_dir / claimed).resolve()
    except (OSError, RuntimeError) as exc:
        raise CollectionError("invalid raw evidence path") from exc
    if resolved_claimed != expected.resolve():
        raise CollectionError("raw evidence path is not canonical")
    return expected


def resume_records(
    output_dir: Path,
    evidence: list[dict[str, Any]],
    surface: Surface,
    collector_sha256: str,
) -> dict[str, tuple[ParsedResponse, dict[str, Any]]]:
    resumed: dict[str, tuple[ParsedResponse, dict[str, Any]]] = {}
    for station in surface.stations:
        payload = request_payload(station, surface)
        request_body = canonical_json_bytes(payload)
        request_hash = sha256_bytes(request_body)
        candidates = [
            item
            for item in evidence
            if item.get("record_type") == "acis_response"
            and item.get("validation_status") == "valid"
            and item.get("station") == station.code
            and item.get("policy_normalized_sha256") == surface.policy_sha256
            and item.get("collector_normalized_sha256") == collector_sha256
            and item.get("request_body_sha256") == request_hash
            and item.get("request_body_utf8") == request_body.decode("ascii")
        ]
        validated: list[tuple[ParsedResponse, dict[str, Any]]] = []
        for candidate in candidates:
            digest = str(candidate.get("raw_sha256", ""))
            raw_path = _safe_raw_path(
                output_dir, digest, str(candidate.get("raw_path", ""))
            )
            if not raw_path.is_file():
                raise CollectionError(f"missing raw evidence for {station.code}")
            raw = raw_path.read_bytes()
            if len(raw) != candidate.get("raw_length") or sha256_bytes(raw) != digest:
                raise CollectionError(f"raw evidence mismatch for {station.code}")
            parsed = parse_response(raw, station, surface.dates)
            rows_hash = sha256_bytes(canonical_json_bytes(parsed.rows))
            if rows_hash != candidate.get("rows_sha256"):
                raise CollectionError(f"parsed row hash mismatch for {station.code}")
            validated.append((parsed, candidate))

        distinct = {item[1]["raw_sha256"] for item in validated}
        if len(distinct) > 1:
            raise CollectionError(
                f"conflicting valid ACIS responses exist for {station.code}"
            )
        if validated:
            resumed[station.code] = validated[-1]
    return resumed


def _error_audit(raw: bytes | None, station: Station, dates: tuple[str, ...]) -> dict[str, Any]:
    audit = {
        "duplicate_count": 0,
        "missing_count": len(dates),
        "missing_dates": list(dates),
        "nonnumeric_count": 0,
    }
    if raw is None:
        return audit
    try:
        body = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError):
        return audit
    data = body.get("data") if isinstance(body, dict) else None
    if not isinstance(data, list):
        return audit
    expected = set(dates)
    seen: set[str] = set()
    duplicates = 0
    nonnumeric = 0
    for item in data:
        if not isinstance(item, list) or len(item) < 2:
            continue
        day = str(item[0])
        if day not in expected:
            continue
        if day in seen:
            duplicates += 1
            continue
        seen.add(day)
        if _canonical_number(item[1]) is None:
            nonnumeric += 1
            continue
    missing = [day for day in dates if day not in seen]
    return {
        "duplicate_count": duplicates,
        "missing_count": len(missing),
        "missing_dates": missing,
        "nonnumeric_count": nonnumeric,
    }


def _response_headers(response: Any) -> dict[str, str]:
    return {str(key): str(value) for key, value in response.headers.items()}


def fetch_station(
    *,
    session: Any,
    output_dir: Path,
    evidence_path: Path,
    station: Station,
    surface: Surface,
    collector_sha256: str,
    timeout: int,
    attempts: int,
    clock: Callable[[], datetime],
    sleeper: Callable[[float], None],
) -> tuple[ParsedResponse | None, dict[str, Any] | None, dict[str, Any]]:
    payload = request_payload(station, surface)
    request_body = canonical_json_bytes(payload)
    request_text = request_body.decode("ascii")
    request_hash = sha256_bytes(request_body)
    latest_audit = _error_audit(None, station, surface.dates)
    for attempt in range(1, attempts + 1):
        retrieved_at = clock().astimezone(timezone.utc).isoformat()
        raw: bytes | None = None
        raw_details: dict[str, Any] = {}
        response_headers: dict[str, str] = {}
        status_code: int | None = None
        try:
            response = session.post(
                ACIS_URL,
                data=request_body,
                headers={
                    "Accept": "application/json",
                    "Content-Type": "application/json",
                    "User-Agent": "kalshi-weather-research/acis-geographic-v2",
                },
                timeout=timeout,
            )
            status_code = int(response.status_code)
            response_headers = _response_headers(response)
            raw = bytes(response.content)
            digest, raw_path = preserve_raw(output_dir, raw)
            raw_details = {
                "raw_sha256": digest,
                "raw_length": len(raw),
                "raw_path": raw_path.relative_to(output_dir).as_posix(),
            }
            if status_code != 200:
                raise CollectionError(f"ACIS returned HTTP {status_code}, expected 200")
            parsed = parse_response(raw, station, surface.dates)
            record = {
                "schema_version": SCHEMA_VERSION,
                "record_type": "acis_response",
                "validation_status": "valid",
                "station": station.code,
                "policy_normalized_sha256": surface.policy_sha256,
                "station_catalog_normalized_sha256": surface.catalog_sha256,
                "collector_normalized_sha256": collector_sha256,
                "source_url": ACIS_URL,
                "request_payload": payload,
                "request_body_utf8": request_text,
                "request_body_sha256": request_hash,
                "retrieved_at_utc": retrieved_at,
                "http_status": status_code,
                "response_headers": response_headers,
                **raw_details,
                "acis_meta": parsed.meta,
                "rows_sha256": sha256_bytes(canonical_json_bytes(parsed.rows)),
                "row_count": len(parsed.rows),
                "duplicate_count": parsed.duplicate_count,
                "missing_count": len(parsed.missing_dates),
                "nonnumeric_count": parsed.nonnumeric_count,
            }
            append_evidence(evidence_path, record)
            return parsed, record, latest_audit
        except (requests.RequestException, CollectionError, TypeError, ValueError) as exc:
            latest_audit = _error_audit(raw, station, surface.dates)
            error_record = {
                "schema_version": SCHEMA_VERSION,
                "record_type": "acis_response",
                "validation_status": "error",
                "station": station.code,
                "policy_normalized_sha256": surface.policy_sha256,
                "station_catalog_normalized_sha256": surface.catalog_sha256,
                "collector_normalized_sha256": collector_sha256,
                "source_url": ACIS_URL,
                "request_payload": payload,
                "request_body_utf8": request_text,
                "request_body_sha256": request_hash,
                "retrieved_at_utc": retrieved_at,
                "http_status": status_code,
                "response_headers": response_headers,
                **raw_details,
                **latest_audit,
                "error_type": type(exc).__name__,
                "error": str(exc),
                "attempt": attempt,
            }
            append_evidence(evidence_path, error_record)
            if attempt < attempts:
                sleeper(float(2 ** (attempt - 1)))
    return None, None, latest_audit


def _csv_bytes(rows: tuple[dict[str, str], ...]) -> bytes:
    import io

    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(
        buffer, fieldnames=CSV_FIELDS, lineterminator="\n", extrasaction="raise"
    )
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue().encode("ascii")


def write_station_csv(
    output_dir: Path, station: Station, parsed: ParsedResponse
) -> dict[str, Any]:
    content = _csv_bytes(parsed.rows)
    path = output_dir / "stations" / f"acis_{station.code}_daily_max.csv"
    _atomic_write(path, content)
    return {
        "path": path.relative_to(output_dir).as_posix(),
        "sha256": sha256_bytes(content),
        "length": len(content),
        "row_count": len(parsed.rows),
    }


def run_collection(
    *,
    policy_path: Path,
    output_dir: Path,
    session: Any | None = None,
    timeout: int = 60,
    attempts: int = 3,
    clock: Callable[[], datetime] | None = None,
    sleeper: Callable[[float], None] = time.sleep,
    collector_path: Path | None = None,
) -> dict[str, Any]:
    if attempts < 1:
        raise ValueError("attempts must be positive")
    output_dir = output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    surface = load_surface(policy_path)
    collector_path = (collector_path or Path(__file__)).resolve()
    collector_hash = normalized_file_sha256(collector_path)
    evidence_path = output_dir / "acis_geographic_v2_evidence.jsonl"
    evidence = read_evidence(evidence_path)
    resumed = resume_records(output_dir, evidence, surface, collector_hash)
    session = session or requests.Session()
    clock = clock or (lambda: datetime.now(timezone.utc))

    valid: dict[str, tuple[ParsedResponse, dict[str, Any]]] = dict(resumed)
    unresolved_audits: dict[str, dict[str, Any]] = {}
    for station in surface.stations:
        if station.code in valid:
            continue
        parsed, record, audit = fetch_station(
            session=session,
            output_dir=output_dir,
            evidence_path=evidence_path,
            station=station,
            surface=surface,
            collector_sha256=collector_hash,
            timeout=timeout,
            attempts=attempts,
            clock=clock,
            sleeper=sleeper,
        )
        if parsed is not None and record is not None:
            valid[station.code] = (parsed, record)
        else:
            unresolved_audits[station.code] = audit

    station_summaries: dict[str, Any] = {}
    csv_files: dict[str, Any] = {}
    valid_station_days = 0
    for station in surface.stations:
        if station.code in valid:
            parsed, record = valid[station.code]
            csv_info = write_station_csv(output_dir, station, parsed)
            csv_files[station.code] = csv_info
            valid_station_days += len(parsed.rows)
            station_summaries[station.code] = {
                "status": "valid",
                "expected_date_count": len(surface.dates),
                "valid_date_count": len(parsed.rows),
                "first_date": parsed.rows[0]["date"],
                "last_date": parsed.rows[-1]["date"],
                "covered_dates_sha256": sha256_bytes(
                    canonical_json_bytes([item["date"] for item in parsed.rows])
                ),
                "duplicate_count": 0,
                "missing_count": 0,
                "missing_dates": [],
                "nonnumeric_count": 0,
                "request_body_sha256": record["request_body_sha256"],
                "raw_sha256": record["raw_sha256"],
                "raw_length": record["raw_length"],
                "raw_path": record["raw_path"],
                "retrieved_at_utc": record["retrieved_at_utc"],
                "acis_meta": record["acis_meta"],
                "csv": csv_info,
                "resumed": station.code in resumed,
            }
        else:
            audit = unresolved_audits.get(
                station.code, _error_audit(None, station, surface.dates)
            )
            station_summaries[station.code] = {
                "status": "error",
                "expected_date_count": len(surface.dates),
                "valid_date_count": 0,
                **audit,
                "resumed": False,
            }

    expected_station_days = len(surface.stations) * len(surface.dates)
    current_evidence = read_evidence(evidence_path)
    current_errors = sum(
        item.get("validation_status") == "error"
        and item.get("policy_normalized_sha256") == surface.policy_sha256
        and item.get("collector_normalized_sha256") == collector_hash
        for item in current_evidence
    )
    complete = (
        len(valid) == EXPECTED_STATION_COUNT
        and valid_station_days == expected_station_days
        and expected_station_days == 6060
        and not unresolved_audits
    )
    manifest = {
        "schema_version": SCHEMA_VERSION,
        "dataset": "acis_geographic_v2_daily_max",
        "complete": complete,
        "source_url": ACIS_URL,
        "policy_path": str(policy_path.resolve()),
        "policy_normalized_sha256": surface.policy_sha256,
        "station_catalog_normalized_sha256": surface.catalog_sha256,
        "collector_path": str(collector_path),
        "collector_normalized_sha256": collector_hash,
        "date_start": surface.start_date.isoformat(),
        "date_end": surface.end_date.isoformat(),
        "expected_dates_per_station": len(surface.dates),
        "expected_station_count": len(surface.stations),
        "valid_station_count": len(valid),
        "expected_station_days": expected_station_days,
        "valid_station_days": valid_station_days,
        "duplicate_count": sum(
            item["duplicate_count"] for item in station_summaries.values()
        ),
        "missing_count": sum(
            item["missing_count"] for item in station_summaries.values()
        ),
        "nonnumeric_count": sum(
            item["nonnumeric_count"] for item in station_summaries.values()
        ),
        "unresolved_stations": sorted(set(station_summaries) - set(valid)),
        "current_lineage_error_attempts": current_errors,
        "evidence": {
            "path": evidence_path.relative_to(output_dir).as_posix(),
            "sha256": sha256_bytes(evidence_path.read_bytes()),
            "length": evidence_path.stat().st_size,
            "record_count": len(current_evidence),
        },
        "csv_files": csv_files,
        "stations": station_summaries,
    }
    manifest_path = output_dir / "manifest.json"
    _atomic_write(
        manifest_path,
        json.dumps(manifest, indent=2, sort_keys=True).encode("ascii") + b"\n",
    )
    return manifest


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--policy",
        type=Path,
        default=Path("configs/geographic_rich_native_transfer_v2.json"),
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("data/external/acis_geographic_v2"),
    )
    parser.add_argument("--timeout", type=int, default=60)
    parser.add_argument("--attempts", type=int, default=3)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        manifest = run_collection(
            policy_path=args.policy,
            output_dir=args.output_dir,
            timeout=args.timeout,
            attempts=args.attempts,
        )
    except (CollectionError, OSError, ValueError, KeyError) as exc:
        print(f"ACIS geographic v2 collection failed closed: {exc}")
        return 2
    print(
        "ACIS geographic v2: "
        f"{manifest['valid_station_days']}/{manifest['expected_station_days']} "
        "station-days"
    )
    return 0 if manifest["complete"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
