"""Resumable collection of NOAA NBM v4.3 NBP daily-MaxT text forecasts."""

from __future__ import annotations

import argparse
import csv
import errno
import gzip
import hashlib
import json
import os
import re
import shutil
import tempfile
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping


PARSER_VERSION = "nbm-nbp-maxt-v1"
QUANTILES = (("TXNP1", 0.10), ("TXNP2", 0.25), ("TXNP5", 0.50), ("TXNP7", 0.75), ("TXNP9", 0.90))
BASE_URL = "https://noaa-nbm-grib2-pds.s3.amazonaws.com"
HEADER_RE = re.compile(
    r"^\s*(?P<station>[A-Z0-9]{3,6})\s+NBM\s+V(?P<version>[0-9.]+)\s+"
    r"NBP GUIDANCE\s+(?P<date>\d{1,2}/\d{1,2}/\d{4})\s+"
    r"(?P<cycle>\d{4}) UTC\s*$"
)
ANY_HEADER_RE = re.compile(r"^\s*[A-Z0-9]{3,6}\s+NBM\s+V[0-9.]+\s+NBP GUIDANCE\b")


class CollectionError(RuntimeError):
    """A fail-closed source, identity, timing, parser, or storage error."""


class MissingObject(CollectionError):
    """The public archive has no object at the declared URL."""


class RetryableRequest(CollectionError):
    """A public source request failed in a way that can be retried."""


@dataclass(frozen=True)
class ObjectMetadata:
    last_modified: datetime
    etag: str
    content_length: int


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def utc_iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def atomic_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = (json.dumps(payload, indent=2, sort_keys=True) + "\n").encode("utf-8")
    fd, temp_name = tempfile.mkstemp(prefix=path.name + ".", suffix=".partial", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_name, path)
    finally:
        if os.path.exists(temp_name):
            os.unlink(temp_name)


def append_ledger(path: Path, event: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(dict(event), sort_keys=True, separators=(",", ":")) + "\n")
        handle.flush()
        os.fsync(handle.fileno())


def source_url(event_date: str) -> str:
    compact = date.fromisoformat(event_date).strftime("%Y%m%d")
    return f"{BASE_URL}/blend.{compact}/07/text/blend_nbptx.t07z"


def _metadata(headers: Mapping[str, str], url: str) -> ObjectMetadata:
    raw_date = headers.get("Last-Modified")
    etag = headers.get("ETag")
    raw_length = headers.get("Content-Length")
    if not raw_date or not etag or not raw_length:
        raise CollectionError(f"missing Last-Modified, ETag, or Content-Length: {url}")
    try:
        last_modified = datetime.strptime(raw_date, "%a, %d %b %Y %H:%M:%S GMT").replace(
            tzinfo=timezone.utc
        )
        content_length = int(raw_length)
    except (TypeError, ValueError) as exc:
        raise CollectionError(f"invalid object metadata: {url}") from exc
    if content_length <= 0 or not etag.strip():
        raise CollectionError(f"invalid object length or ETag: {url}")
    return ObjectMetadata(last_modified, etag.strip(), content_length)


def parse_station_quantiles(
    bulletin: bytes,
    *,
    issue_date: str,
    stations: Iterable[str],
    fhr: int = 17,
) -> dict[str, dict[str, float]]:
    """Parse only the requested station blocks and five frozen TXNP fields."""
    try:
        lines = bulletin.decode("ascii").splitlines()
    except UnicodeDecodeError as exc:
        raise CollectionError("NBP bulletin is not ASCII text") from exc
    requested = set(stations)
    if not requested:
        raise CollectionError("no station blocks requested")
    matches: dict[str, list[tuple[int, re.Match[str]]]] = {station: [] for station in requested}
    headers: list[tuple[int, re.Match[str]]] = []
    for index, line in enumerate(lines):
        match = HEADER_RE.match(line)
        if match:
            headers.append((index, match))
            station = match.group("station")
            if station in requested:
                matches[station].append((index, match))

    expected_issue = date.fromisoformat(issue_date)
    result: dict[str, dict[str, float]] = {}
    for station in sorted(requested):
        station_headers = matches[station]
        if len(station_headers) != 1:
            raise CollectionError(
                f"expected exactly one NBP block for {station} on {issue_date}; found {len(station_headers)}"
            )
        start, header = station_headers[0]
        observed_date = datetime.strptime(header.group("date"), "%m/%d/%Y").date()
        if observed_date != expected_issue:
            raise CollectionError(f"issue date mismatch for {station}: {observed_date}")
        if header.group("version") != "4.3" or header.group("cycle") != "0700":
            raise CollectionError(
                f"wrong NBP version or issue cycle for {station}: "
                f"V{header.group('version')} {header.group('cycle')}"
            )
        end = len(lines)
        for next_start, _next_header in headers:
            if next_start > start:
                end = next_start
                break
        block = lines[start + 1 : end]
        fhr_values = _row_values(block, "FHR")
        target_indexes = [index for index, value in enumerate(fhr_values) if value == fhr]
        if len(target_indexes) != 1:
            raise CollectionError(f"expected exactly one FHR={fhr} for {station}")
        column_index = target_indexes[0]
        values: dict[str, float] = {}
        for field, _probability in QUANTILES:
            row = _row_values(block, field)
            if column_index >= len(row):
                raise CollectionError(f"{field} lacks FHR={fhr} for {station}")
            values[field] = float(row[column_index])
        q = [values[field] for field, _ in QUANTILES]
        if any(not math_is_finite(value) for value in q):
            raise CollectionError(f"non-finite TXNP values for {station}")
        if any(left > right for left, right in zip(q, q[1:])):
            raise CollectionError(f"crossing TXNP quantiles for {station}: {q}")
        result[station] = values
    return result


def _row_values(lines: Iterable[str], field: str) -> list[int]:
    pattern = re.compile(rf"^\s*{re.escape(field)}\s+(.*?)\s*$")
    matches = [pattern.match(line) for line in lines]
    rows = [match.group(1) for match in matches if match]
    if len(rows) != 1:
        raise CollectionError(f"expected one {field} row; found {len(rows)}")
    tokens = re.split(r"[\s|]+", rows[0].strip())
    try:
        return [int(token) for token in tokens if token]
    except ValueError as exc:
        raise CollectionError(f"invalid value in {field} row") from exc


def math_is_finite(value: float) -> bool:
    return value == value and abs(value) != float("inf")


def _read_keys(path: Path, expected_sha256: str) -> tuple[dict[str, Any], dict[str, list[dict[str, Any]]]]:
    actual = sha256_file(path)
    if actual != expected_sha256:
        raise CollectionError(f"key-file SHA-256 mismatch: {actual}")
    payload = json.loads(path.read_text(encoding="utf-8"))
    grouped: dict[str, list[dict[str, Any]]] = {}
    seen: set[tuple[str, str, int]] = set()
    for row in payload.get("rows", []):
        event_date = date.fromisoformat(row["event_local_date"]).isoformat()
        station = row["station"]
        epoch = int(row["decision_epoch"])
        identity = (station, event_date, epoch)
        if identity in seen:
            raise CollectionError(f"duplicate evaluation key: {identity}")
        seen.add(identity)
        grouped.setdefault(event_date, []).append(row)
    if len(seen) != int(payload.get("row_count", -1)):
        raise CollectionError("key-file row count mismatch")
    return payload, grouped


def _check_availability(metadata: ObjectMetadata, key_rows: Iterable[Mapping[str, Any]], margin: timedelta) -> None:
    available = metadata.last_modified + margin
    for row in key_rows:
        decision = datetime.fromtimestamp(int(row["decision_epoch"]), timezone.utc)
        if available > decision:
            raise CollectionError(
                f"archive source late for {row['station']} {row['event_local_date']}: "
                f"available={utc_iso(available)} decision={utc_iso(decision)}"
            )


def _request(url: str, method: str, timeout: float) -> Any:
    request = urllib.request.Request(
        url,
        method=method,
        headers={"User-Agent": "weather-market-research/nbm-nbp-maxt-v1"},
    )
    try:
        return urllib.request.urlopen(request, timeout=timeout)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise MissingObject(f"archive object is missing: {url}") from exc
        if exc.code == 429 or 500 <= exc.code <= 599:
            raise RetryableRequest(f"HTTP {exc.code}: {url}") from exc
        raise CollectionError(f"terminal HTTP {exc.code}: {url}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise RetryableRequest(f"request failed: {url}: {exc}") from exc


def _head(url: str, timeout: float) -> ObjectMetadata:
    with _request(url, "HEAD", timeout) as response:
        if response.status != 200:
            raise CollectionError(f"unexpected HEAD status {response.status}: {url}")
        return _metadata(response.headers, url)


def _same_metadata(expected: ObjectMetadata, observed: ObjectMetadata, url: str) -> None:
    if expected != observed:
        raise CollectionError(f"source identity changed between HEAD and GET: {url}")


def _download_verified(
    url: str,
    *,
    expected_metadata: ObjectMetadata,
    raw_temp: Path,
    timeout: float,
    opener: Callable[[str, str, float], Any],
) -> tuple[str, int]:
    digest = hashlib.sha256()
    size = 0
    with opener(url, "GET", timeout) as response:
        if response.status != 200:
            raise CollectionError(f"unexpected GET status {response.status}: {url}")
        observed = _metadata(response.headers, url)
        _same_metadata(expected_metadata, observed, url)
        with raw_temp.open("wb") as output:
            while True:
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                output.write(chunk)
                digest.update(chunk)
                size += len(chunk)
            output.flush()
            os.fsync(output.fileno())
    if size != expected_metadata.content_length:
        raise CollectionError(
            f"response length mismatch: got {size}, expected {expected_metadata.content_length}"
        )
    return digest.hexdigest(), size


def _gzip_atomic(raw_temp: Path, final_path: Path) -> str:
    final_path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=final_path.name + ".", suffix=".partial", dir=final_path.parent)
    try:
        with os.fdopen(fd, "wb") as target:
            with gzip.GzipFile(filename="", mode="wb", fileobj=target, compresslevel=6, mtime=0) as gz:
                with raw_temp.open("rb") as source:
                    shutil.copyfileobj(source, gz, length=1024 * 1024)
            target.flush()
            os.fsync(target.fileno())
        os.replace(temp_name, final_path)
    finally:
        if os.path.exists(temp_name):
            os.unlink(temp_name)
    return sha256_file(final_path)


def _verify_local(path: Path, entry: Mapping[str, Any]) -> None:
    if not path.is_file():
        raise CollectionError(f"verified object missing locally: {path}")
    if sha256_file(path) != entry["compressed_sha256"]:
        raise CollectionError(f"compressed object hash mismatch: {path}")
    digest = hashlib.sha256()
    try:
        with gzip.open(path, "rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
    except (OSError, EOFError) as exc:
        raise CollectionError(f"compressed object is corrupt: {path}") from exc
    if digest.hexdigest() != entry["raw_sha256"]:
        raise CollectionError(f"raw object hash mismatch after decompression: {path}")


def _load_manifest(path: Path, config_sha256: str, key_sha256: str) -> dict[str, Any]:
    if not path.exists():
        return {
            "schema_version": 1,
            "experiment_id": "nbm_qmd_maxt_distribution_v1",
            "parser_version": PARSER_VERSION,
            "config_sha256": config_sha256,
            "key_file_sha256": key_sha256,
            "objects": {},
        }
    manifest = json.loads(path.read_text(encoding="utf-8"))
    if (
        manifest.get("experiment_id") != "nbm_qmd_maxt_distribution_v1"
        or manifest.get("parser_version") != PARSER_VERSION
        or manifest.get("config_sha256") != config_sha256
        or manifest.get("key_file_sha256") != key_sha256
    ):
        raise CollectionError("existing manifest identity differs from this frozen experiment")
    if not isinstance(manifest.get("objects"), dict):
        raise CollectionError("manifest objects field is invalid")
    return manifest


def _write_quantiles_csv(path: Path, objects: Mapping[str, Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=path.name + ".", suffix=".partial", dir=path.parent)
    fields = ["station", "event_local_date", "TXNP1", "TXNP2", "TXNP5", "TXNP7", "TXNP9", "source_url", "raw_sha256"]
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n")
            writer.writeheader()
            for event_date in sorted(objects):
                entry = objects[event_date]
                for station in sorted(entry["stations"]):
                    q = entry["stations"][station]
                    writer.writerow({
                        "station": station,
                        "event_local_date": event_date,
                        **{field: q[field] for field, _ in QUANTILES},
                        "source_url": entry["url"],
                        "raw_sha256": entry["raw_sha256"],
                    })
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_name, path)
    finally:
        if os.path.exists(temp_name):
            os.unlink(temp_name)


class ProcessLock:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.owned = False

    def __enter__(self) -> "ProcessLock":
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps({"pid": os.getpid(), "created_at": utc_iso(utc_now())})
        for _ in range(2):
            try:
                fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                break
            except FileExistsError as exc:
                try:
                    existing = json.loads(self.path.read_text(encoding="utf-8"))
                    pid = int(existing["pid"])
                    os.kill(pid, 0)
                except ProcessLookupError:
                    self.path.unlink(missing_ok=True)
                    continue
                except OSError as check_error:
                    if check_error.errno == errno.ESRCH:
                        self.path.unlink(missing_ok=True)
                        continue
                    raise CollectionError(
                        f"cannot establish whether collector lock owner is alive: {self.path}"
                    ) from check_error
                except Exception as check_error:
                    raise CollectionError(
                        f"invalid existing collector lock; inspect before recovery: {self.path}"
                    ) from check_error
                raise CollectionError(f"another collector owns lock {self.path}") from exc
        else:
            raise CollectionError(f"could not acquire collector lock {self.path}")
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        self.owned = True
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        if self.owned:
            try:
                self.path.unlink()
            except FileNotFoundError:
                pass


def collect(
    *,
    config_path: Path,
    keys_path: Path,
    output_root: Path,
    only_date: str | None = None,
    limit: int | None = None,
    recheck: bool = False,
    opener: Callable[[str, str, float], Any] | None = None,
    now: Callable[[], datetime] = utc_now,
    sleep: Callable[[float], None] = time.sleep,
    request_delay_seconds: float = 1.0,
    max_attempts: int = 4,
    timeout_seconds: float = 90.0,
) -> dict[str, Any]:
    config_bytes = config_path.read_bytes()
    config = json.loads(config_bytes)
    config_hash = sha256_bytes(config_bytes)
    expected_key_sha = config["scope"]["key_file_sha256"]
    keys_payload, grouped = _read_keys(keys_path, expected_key_sha)
    dates = sorted(grouped)
    if only_date:
        if only_date not in grouped:
            raise CollectionError(f"requested smoke date is outside frozen keys: {only_date}")
        dates = [only_date]
    if limit is not None:
        if limit < 1:
            raise ValueError("limit must be positive")
        dates = dates[:limit]

    output_root.mkdir(parents=True, exist_ok=True)
    raw_dir = output_root / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = output_root / "manifest.json"
    ledger_path = output_root / "ledger.jsonl"
    csv_path = output_root / "nbp_quantiles.csv"
    lock_path = output_root / ".collector.lock"
    opener = opener or (lambda url, method, timeout: _request(url, method, timeout))
    latency = timedelta(minutes=15)
    accepted = 0
    skipped = 0
    missing = 0
    failed = 0
    manifest = _load_manifest(manifest_path, config_hash, expected_key_sha)
    if not manifest_path.exists():
        atomic_json(manifest_path, manifest)

    with ProcessLock(lock_path):
        for event_date in dates:
            target_path = raw_dir / f"{event_date.replace('-', '')}.txt.gz"
            existing = manifest["objects"].get(event_date)
            append_ledger(ledger_path, {"time": utc_iso(now()), "event_local_date": event_date, "status": "started"})
            if existing:
                try:
                    _verify_local(target_path, existing)
                    if recheck:
                        url = existing["url"]
                        response = opener(url, "HEAD", timeout_seconds)
                        with response as head_response:
                            current = _metadata(head_response.headers, url)
                        recorded = ObjectMetadata(
                            datetime.fromisoformat(existing["last_modified"].replace("Z", "+00:00")),
                            existing["etag"],
                            int(existing["content_length"]),
                        )
                        _same_metadata(recorded, current, url)
                        _check_availability(current, grouped[event_date], latency)
                        append_ledger(ledger_path, {"time": utc_iso(now()), "event_local_date": event_date, "status": "rechecked"})
                    skipped += 1
                    continue
                except Exception as exc:
                    append_ledger(ledger_path, {"time": utc_iso(now()), "event_local_date": event_date, "status": "terminal_failure", "error": str(exc)})
                    failed += 1
                    continue
            if target_path.exists():
                append_ledger(ledger_path, {"time": utc_iso(now()), "event_local_date": event_date, "status": "terminal_failure", "error": "orphan raw file has no manifest identity"})
                failed += 1
                continue

            url = source_url(event_date)
            last_error: str | None = None
            terminal_counted = False
            for attempt in range(1, max_attempts + 1):
                append_ledger(ledger_path, {"time": utc_iso(now()), "event_local_date": event_date, "status": "attempt", "attempt": attempt, "url": url})
                raw_temp: Path | None = None
                try:
                    head_response = opener(url, "HEAD", timeout_seconds)
                    with head_response as response:
                        if response.status != 200:
                            raise CollectionError(f"unexpected HEAD status {response.status}: {url}")
                        metadata = _metadata(response.headers, url)
                    append_ledger(ledger_path, {
                        "time": utc_iso(now()),
                        "event_local_date": event_date,
                        "status": "preflight",
                        "url": url,
                        "http_status": 200,
                        "last_modified": utc_iso(metadata.last_modified),
                        "etag": metadata.etag,
                        "content_length": metadata.content_length,
                        "availability_after_margin": utc_iso(metadata.last_modified + latency),
                    })
                    _check_availability(metadata, grouped[event_date], latency)
                    fd, temp_name = tempfile.mkstemp(prefix=target_path.name + ".", suffix=".raw.partial", dir=raw_dir)
                    os.close(fd)
                    raw_temp = Path(temp_name)
                    digest, byte_count = _download_verified(
                        url,
                        expected_metadata=metadata,
                        raw_temp=raw_temp,
                        timeout=timeout_seconds,
                        opener=opener,
                    )
                    bulletin = raw_temp.read_bytes()
                    station_values = parse_station_quantiles(
                        bulletin,
                        issue_date=event_date,
                        stations=(row["station"] for row in grouped[event_date]),
                        fhr=int(config["candidate"]["target_column_fhr"]),
                    )
                    compressed_hash = _gzip_atomic(raw_temp, target_path)
                    entry = {
                        "event_local_date": event_date,
                        "url": url,
                        "http_status": 200,
                        "last_modified": utc_iso(metadata.last_modified),
                        "etag": metadata.etag,
                        "content_length": metadata.content_length,
                        "retrieved_at": utc_iso(now()),
                        "raw_bytes": byte_count,
                        "raw_sha256": digest,
                        "compressed_sha256": compressed_hash,
                        "parser_version": PARSER_VERSION,
                        "fhr": int(config["candidate"]["target_column_fhr"]),
                        "stations": station_values,
                    }
                    manifest["objects"][event_date] = entry
                    atomic_json(manifest_path, manifest)
                    append_ledger(ledger_path, {
                        "time": utc_iso(now()),
                        "event_local_date": event_date,
                        "status": "accepted",
                        "raw_sha256": digest,
                        "compressed_sha256": compressed_hash,
                    })
                    accepted += 1
                    last_error = None
                    break
                except MissingObject as exc:
                    missing += 1
                    last_error = str(exc)
                    append_ledger(ledger_path, {"time": utc_iso(now()), "event_local_date": event_date, "status": "missing", "error": last_error})
                    break
                except RetryableRequest as exc:
                    last_error = str(exc)
                    append_ledger(ledger_path, {"time": utc_iso(now()), "event_local_date": event_date, "status": "retryable_failure", "attempt": attempt, "error": last_error})
                    if attempt < max_attempts:
                        sleep(min(60.0, 2.0 ** (attempt - 1)))
                    else:
                        failed += 1
                        terminal_counted = True
                except Exception as exc:
                    last_error = str(exc)
                    append_ledger(ledger_path, {"time": utc_iso(now()), "event_local_date": event_date, "status": "terminal_failure", "attempt": attempt, "error": last_error})
                    failed += 1
                    terminal_counted = True
                    break
                finally:
                    if raw_temp is not None:
                        try:
                            raw_temp.unlink()
                        except FileNotFoundError:
                            pass
            if last_error and not terminal_counted and "archive object is missing" not in last_error:
                failed += 1
            if request_delay_seconds > 0 and event_date != dates[-1]:
                sleep(request_delay_seconds)
        _write_quantiles_csv(csv_path, manifest["objects"])

    return {
        "status": (
            "smoke_complete"
            if only_date and not failed and not missing and only_date in manifest["objects"]
            else "complete"
            if not failed and not missing and len(manifest["objects"]) == len(grouped)
            else "partial"
        ),
        "processed_dates": len(dates),
        "accepted_new": accepted,
        "verified_skipped": skipped,
        "missing": missing,
        "failed": failed,
        "manifest": str(manifest_path),
        "manifest_sha256": sha256_file(manifest_path),
        "quantiles_csv": str(csv_path),
        "quantiles_csv_sha256": sha256_file(csv_path),
        "key_rows": int(keys_payload["row_count"]),
        "collected_objects": len(manifest["objects"]),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("configs/nbm_qmd_maxt_distribution_v1.json"))
    parser.add_argument("--keys", type=Path, default=Path("reports/research/nbm_qmd_maxt_distribution_v1/evaluation_keys.json"))
    parser.add_argument("--output-root", type=Path, default=Path("data/external/nbm_qmd_maxt_distribution_v1"))
    parser.add_argument("--date", help="collect or verify one frozen event date, for a live smoke test")
    parser.add_argument("--limit", type=int, help="process at most the first N frozen event dates")
    parser.add_argument("--recheck", action="store_true", help="HEAD-check already collected object identities")
    parser.add_argument("--request-delay", type=float, default=1.0)
    args = parser.parse_args()
    summary = collect(
        config_path=args.config,
        keys_path=args.keys,
        output_root=args.output_root,
        only_date=args.date,
        limit=args.limit,
        recheck=args.recheck,
        request_delay_seconds=args.request_delay,
    )
    print(json.dumps(summary, sort_keys=True))
    if summary["failed"] or summary["missing"]:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
