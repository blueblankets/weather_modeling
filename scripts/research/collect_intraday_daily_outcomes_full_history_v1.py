"""Collect hash-bound ACIS daily maxima over the frozen full-history surface."""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
import os
import time
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Callable

import requests


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = ROOT / "configs/intraday_daily_outcomes_full_history_v1.json"


class FullHistoryOutcomeError(RuntimeError):
    """Raised when a source, identity, or surface invariant fails."""


@dataclass(frozen=True)
class Station:
    code: str
    latitude: float
    longitude: float
    name: str


@dataclass(frozen=True)
class Chunk:
    station: Station
    start: date
    end: date

    @property
    def chunk_id(self) -> str:
        return f"{self.station.code}_{self.start.isoformat()}_{self.end.isoformat()}"


def digest_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def digest(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            value.update(block)
    return value.hexdigest()


def canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")


def atomic_write(path: Path, value: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.write_bytes(value)
    os.replace(temporary, path)


def inclusive_dates(start: date, end: date) -> list[str]:
    if end < start:
        raise FullHistoryOutcomeError("date end precedes start")
    return [(start + timedelta(days=index)).isoformat() for index in range((end - start).days + 1)]


def load_contract(config_path: Path) -> tuple[dict[str, Any], list[Station], list[Chunk]]:
    config_path = config_path.resolve()
    config = json.loads(config_path.read_text(encoding="utf-8"))
    if config.get("status") != "FROZEN_BEFORE_COLLECTION":
        raise FullHistoryOutcomeError("collection contract is not frozen")
    catalog_contract = config["station_catalog"]
    catalog_path = (ROOT / catalog_contract["path"]).resolve()
    if digest(catalog_path) != catalog_contract["sha256"]:
        raise FullHistoryOutcomeError("station catalog identity mismatch")
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    codes = [str(value) for value in config["stations"]]
    if len(codes) != int(config["expected_station_count"]) or len(codes) != len(set(codes)):
        raise FullHistoryOutcomeError("station surface count or uniqueness mismatch")
    stations = []
    for code in codes:
        item = catalog["stations"].get(code)
        if not isinstance(item, dict):
            raise FullHistoryOutcomeError(f"station absent from catalog: {code}")
        stations.append(Station(code, float(item["lat"]), float(item["lon"]), str(item["name"])))
    start, end = date.fromisoformat(config["date_start"]), date.fromisoformat(config["date_end"])
    dates = inclusive_dates(start, end)
    if len(dates) != int(config["expected_dates_per_station"]):
        raise FullHistoryOutcomeError("date surface count mismatch")
    if len(dates) * len(stations) != int(config["expected_station_dates"]):
        raise FullHistoryOutcomeError("station-date surface count mismatch")
    chunks = []
    for station in stations:
        for year in range(start.year, end.year + 1):
            chunk_start = max(start, date(year, 1, 1))
            chunk_end = min(end, date(year, 12, 31))
            chunks.append(Chunk(station, chunk_start, chunk_end))
    if len(chunks) != len(stations) * int(config["expected_chunk_count_per_station"]):
        raise FullHistoryOutcomeError("chunk surface count mismatch")
    return config, stations, chunks


def request_payload(chunk: Chunk) -> dict[str, Any]:
    return {
        "edate": chunk.end.isoformat(),
        "elems": [{"interval": "dly", "name": "maxt"}],
        "output": "json",
        "sdate": chunk.start.isoformat(),
        "sid": f"{chunk.station.code} icao",
    }


def canonical_number(value: Any) -> str | None:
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


def validate_meta(meta: Any, station: Station, tolerance: float) -> dict[str, Any]:
    if not isinstance(meta, dict):
        raise FullHistoryOutcomeError("response meta is not an object")
    raw_sids = meta.get("sids")
    if not isinstance(raw_sids, list):
        raise FullHistoryOutcomeError("response meta lacks station identifiers")
    identities = set()
    for raw in raw_sids:
        parts = str(raw).strip().rsplit(maxsplit=1)
        if len(parts) != 2 or not parts[1].isdigit():
            raise FullHistoryOutcomeError("malformed response station identifier")
        identities.add((parts[0].casefold(), parts[1]))
    if (station.code.casefold(), "5") not in identities:
        raise FullHistoryOutcomeError("exact ICAO type-5 identity absent from response")
    coordinates = meta.get("ll")
    if not isinstance(coordinates, (list, tuple)) or len(coordinates) != 2:
        raise FullHistoryOutcomeError("response coordinates absent")
    try:
        longitude, latitude = float(coordinates[0]), float(coordinates[1])
    except (TypeError, ValueError) as exc:
        raise FullHistoryOutcomeError("response coordinates nonnumeric") from exc
    if not math.isfinite(latitude) or not math.isfinite(longitude):
        raise FullHistoryOutcomeError("response coordinates nonfinite")
    if abs(latitude - station.latitude) > tolerance or abs(longitude - station.longitude) > tolerance:
        raise FullHistoryOutcomeError("response coordinates differ from locked catalog")
    return {"sids": sorted(str(value) for value in raw_sids), "latitude": latitude, "longitude": longitude, "name": str(meta.get("name", "")).strip()}


def parse_response(raw: bytes, chunk: Chunk, config: dict[str, Any]) -> tuple[list[dict[str, str]], dict[str, Any]]:
    try:
        body = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise FullHistoryOutcomeError("response is not valid JSON") from exc
    if not isinstance(body, dict) or not isinstance(body.get("data"), list):
        raise FullHistoryOutcomeError("response root or data is invalid")
    meta = validate_meta(body.get("meta"), chunk.station, float(config["identity_policy"]["coordinate_tolerance_degrees"]))
    expected_dates = inclusive_dates(chunk.start, chunk.end)
    expected = set(expected_dates)
    missing_tokens = {str(value) for value in config["missing_policy"]["accepted_tokens"]}
    values: dict[str, tuple[str, str]] = {}
    for item in body["data"]:
        if not isinstance(item, list) or len(item) < 2:
            raise FullHistoryOutcomeError("response contains malformed data row")
        day = str(item[0])
        if day not in expected:
            raise FullHistoryOutcomeError("response contains out-of-surface date")
        if day in values:
            raise FullHistoryOutcomeError("response contains duplicate date")
        raw_value = item[1]
        if raw_value is not None and str(raw_value) in missing_tokens:
            values[day] = ("", "missing_source_value")
            continue
        number = canonical_number(raw_value)
        if number is None:
            raise FullHistoryOutcomeError("response contains invalid daily maximum")
        numeric = float(number)
        if numeric < -100 or numeric > 150:
            raise FullHistoryOutcomeError("response contains implausible daily maximum")
        values[day] = (number, "valid")
    rows = []
    for day in expected_dates:
        value, status = values.get(day, ("", "missing_not_returned"))
        rows.append({"station": chunk.station.code, "date": day, "maxt": value, "status": status})
    return rows, meta


def record_hash(record: dict[str, Any]) -> str:
    return digest_bytes(canonical(record))


def append_evidence(path: Path, record: dict[str, Any]) -> None:
    body = dict(record)
    body["evidence_sha256"] = record_hash(body)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="ascii", newline="\n") as handle:
        handle.write(canonical(body).decode("ascii") + "\n")
        handle.flush()
        os.fsync(handle.fileno())


def read_evidence(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    result = []
    with path.open(encoding="ascii") as handle:
        for line_number, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            record = json.loads(line)
            claimed = record.pop("evidence_sha256", None)
            if claimed != record_hash(record):
                raise FullHistoryOutcomeError(f"evidence hash mismatch at line {line_number}")
            record["evidence_sha256"] = claimed
            result.append(record)
    return result


def preserve_raw(output_dir: Path, raw: bytes) -> tuple[str, Path]:
    sha = digest_bytes(raw)
    path = output_dir / "raw" / "sha256" / sha[:2] / f"{sha}.json"
    if path.exists() and path.read_bytes() != raw:
        raise FullHistoryOutcomeError("content-address collision")
    if not path.exists():
        atomic_write(path, raw)
    return sha, path


def request_identity(chunk: Chunk) -> tuple[bytes, str]:
    body = canonical(request_payload(chunk))
    return body, digest_bytes(body)


def resume_chunk(
    chunk: Chunk, config: dict[str, Any], output_dir: Path,
    evidence: list[dict[str, Any]], config_sha: str, collector_sha: str,
) -> tuple[list[dict[str, str]], dict[str, Any]] | None:
    _body, request_sha = request_identity(chunk)
    candidates = [
        record for record in evidence
        if record.get("validation_status") == "valid"
        and record.get("chunk_id") == chunk.chunk_id
        and record.get("config_sha256") == config_sha
        and record.get("collector_sha256") == collector_sha
        and record.get("request_body_sha256") == request_sha
    ]
    if not candidates:
        return None
    raw_hashes = {str(record["raw_sha256"]) for record in candidates}
    if len(raw_hashes) != 1:
        raise FullHistoryOutcomeError(f"conflicting accepted raw responses for {chunk.chunk_id}")
    record = candidates[-1]
    sha = str(record["raw_sha256"])
    path = output_dir / "raw" / "sha256" / sha[:2] / f"{sha}.json"
    if not path.is_file() or path.stat().st_size != int(record["raw_bytes"]) or digest(path) != sha:
        raise FullHistoryOutcomeError(f"resume raw identity mismatch for {chunk.chunk_id}")
    rows, meta = parse_response(path.read_bytes(), chunk, config)
    if digest_bytes(canonical(rows)) != record["parsed_rows_sha256"]:
        raise FullHistoryOutcomeError(f"resume parsed rows mismatch for {chunk.chunk_id}")
    return rows, {**record, "meta": meta, "resumed": True}


def fetch_chunk(
    chunk: Chunk, config: dict[str, Any], output_dir: Path, evidence_path: Path,
    session: Any, config_sha: str, collector_sha: str, timeout: int,
    attempts: int, clock: Callable[[], datetime], sleeper: Callable[[float], None],
) -> tuple[list[dict[str, str]], dict[str, Any]] | None:
    request_body, request_sha = request_identity(chunk)
    for attempt in range(1, attempts + 1):
        retrieved = clock().astimezone(timezone.utc).isoformat()
        raw_details: dict[str, Any] = {}
        try:
            response = session.post(
                config["source"]["url"], data=request_body,
                headers={"Accept": "application/json", "Content-Type": "application/json", "User-Agent": "kalshi-weather-research/full-history-outcomes-v1"},
                timeout=timeout,
            )
            raw = bytes(response.content)
            sha, raw_path = preserve_raw(output_dir, raw)
            raw_details = {
                "raw_sha256": sha,
                "raw_bytes": len(raw),
                "raw_path": raw_path.relative_to(output_dir).as_posix(),
            }
            if int(response.status_code) != 200:
                raise FullHistoryOutcomeError(f"HTTP {response.status_code}")
            rows, meta = parse_response(raw, chunk, config)
            record = {
                "schema_version": 1, "record_type": "acis_station_year_response",
                "validation_status": "valid", "chunk_id": chunk.chunk_id,
                "station": chunk.station.code, "date_start": chunk.start.isoformat(),
                "date_end": chunk.end.isoformat(), "config_sha256": config_sha,
                "collector_sha256": collector_sha, "request_body_sha256": request_sha,
                "request_body_utf8": request_body.decode("ascii"),
                "retrieved_at_utc": retrieved, "http_status": int(response.status_code),
                **raw_details,
                "parsed_rows_sha256": digest_bytes(canonical(rows)),
                "row_count": len(rows), "valid_count": sum(row["status"] == "valid" for row in rows),
                "missing_count": sum(row["status"] != "valid" for row in rows), "meta": meta,
            }
            append_evidence(evidence_path, record)
            return rows, {**record, "resumed": False}
        except (requests.RequestException, FullHistoryOutcomeError, ValueError, TypeError) as exc:
            append_evidence(
                evidence_path,
                {
                    "schema_version": 1, "record_type": "acis_station_year_response",
                    "validation_status": "error", "chunk_id": chunk.chunk_id,
                    "station": chunk.station.code, "date_start": chunk.start.isoformat(),
                    "date_end": chunk.end.isoformat(), "config_sha256": config_sha,
                    "collector_sha256": collector_sha, "request_body_sha256": request_sha,
                    "retrieved_at_utc": retrieved, "attempt": attempt,
                    **raw_details,
                    "error_type": type(exc).__name__, "error": str(exc),
                },
            )
            if attempt < attempts:
                sleeper(float(2 ** (attempt - 1)))
    return None


def station_csv(rows: list[dict[str, str]]) -> bytes:
    buffer = io.StringIO(newline="")
    fields = ["station", "date", "maxt", "status", "source_raw_sha256", "source_retrieved_at_utc"]
    writer = csv.DictWriter(buffer, fieldnames=fields, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue().encode("ascii")


def run(
    config_path: Path, *, session: Any | None = None, timeout: int = 60,
    attempts: int = 3, clock: Callable[[], datetime] | None = None,
    sleeper: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    config_path = config_path.resolve()
    config, stations, chunks = load_contract(config_path)
    output_dir = resolve_output(config["output_directory"])
    output_dir.mkdir(parents=True, exist_ok=True)
    evidence_path = output_dir / "evidence.jsonl"
    config_sha, collector_sha = digest(config_path), digest(Path(__file__))
    evidence = read_evidence(evidence_path)
    session = session or requests.Session()
    clock = clock or (lambda: datetime.now(timezone.utc))
    by_station: dict[str, list[dict[str, str]]] = defaultdict(list)
    chunk_records: dict[str, dict[str, Any]] = {}
    unresolved = []
    for chunk in chunks:
        accepted = resume_chunk(chunk, config, output_dir, evidence, config_sha, collector_sha)
        if accepted is None:
            accepted = fetch_chunk(chunk, config, output_dir, evidence_path, session, config_sha, collector_sha, timeout, attempts, clock, sleeper)
        if accepted is None:
            unresolved.append(chunk.chunk_id)
            continue
        rows, record = accepted
        for row in rows:
            by_station[chunk.station.code].append(
                {**row, "source_raw_sha256": record["raw_sha256"], "source_retrieved_at_utc": record["retrieved_at_utc"]}
            )
        chunk_records[chunk.chunk_id] = {
            "raw_sha256": record["raw_sha256"], "raw_bytes": record["raw_bytes"],
            "request_body_sha256": record["request_body_sha256"],
            "retrieved_at_utc": record["retrieved_at_utc"], "resumed": bool(record["resumed"]),
            "valid_count": record["valid_count"], "missing_count": record["missing_count"],
        }
    artifacts: dict[str, Any] = {}
    valid_count = missing_count = 0
    if not unresolved:
        expected_dates = inclusive_dates(date.fromisoformat(config["date_start"]), date.fromisoformat(config["date_end"]))
        for station in stations:
            rows = by_station[station.code]
            keys = [row["date"] for row in rows]
            if keys != expected_dates or len(keys) != len(set(keys)):
                raise FullHistoryOutcomeError(f"final station surface mismatch for {station.code}")
            content = station_csv(rows)
            path = output_dir / "stations" / f"daily_max_{station.code}.csv"
            atomic_write(path, content)
            artifacts[station.code] = {"path": path.relative_to(output_dir).as_posix(), "bytes": len(content), "sha256": digest_bytes(content), "rows": len(rows)}
            valid_count += sum(row["status"] == "valid" for row in rows)
            missing_count += sum(row["status"] != "valid" for row in rows)
    manifest = {
        "schema_version": 1, "collection_id": config["collection_id"],
        "verdict": "PASS" if not unresolved else "INCOMPLETE",
        "claim_scope": config["claim_scope"], "config_sha256": config_sha,
        "collector_sha256": collector_sha, "date_start": config["date_start"],
        "date_end": config["date_end"], "station_count": len(stations),
        "expected_station_dates": config["expected_station_dates"],
        "valid_station_dates": valid_count, "missing_station_dates": missing_count,
        "accepted_chunk_count": len(chunk_records), "expected_chunk_count": len(chunks),
        "unresolved_chunks": unresolved, "chunks": chunk_records, "station_artifacts": artifacts,
        "evidence": {"path": evidence_path.relative_to(output_dir).as_posix(), "bytes": evidence_path.stat().st_size, "sha256": digest(evidence_path), "records": len(read_evidence(evidence_path))},
        "market_authoritative": False, "missing_values_imputed": False,
    }
    atomic_write(output_dir / "manifest.json", canonical(manifest) + b"\n")
    return manifest


def resolve_output(value: str) -> Path:
    path = Path(value)
    return path.resolve() if path.is_absolute() else (ROOT / path).resolve()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--timeout", type=int, default=60)
    parser.add_argument("--attempts", type=int, default=3)
    args = parser.parse_args()
    try:
        result = run(args.config, timeout=args.timeout, attempts=args.attempts)
    except (OSError, KeyError, ValueError, json.JSONDecodeError, FullHistoryOutcomeError) as exc:
        print(f"ERROR: {exc}")
        return 2
    print(f"{result['verdict']}: {result['accepted_chunk_count']}/{result['expected_chunk_count']} chunks; {result['valid_station_dates']} valid and {result['missing_station_dates']} missing station-dates")
    return 0 if result["verdict"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
