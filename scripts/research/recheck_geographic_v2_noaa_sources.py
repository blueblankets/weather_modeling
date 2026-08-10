"""Recheck NOAA identities immediately before geographic-v2 evaluation."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import tempfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence
from urllib.parse import urlsplit

import requests


ALLOWED_HOSTS = frozenset(
    {
        "noaa-hrrr-bdp-pds.s3.amazonaws.com",
        "noaa-gfs-bdp-pds.s3.amazonaws.com",
    }
)
SHA256_LENGTH = 64
REQUIRED_ROW_FIELDS = frozenset(
    {
        "source_schema_version",
        "source_record_sha256",
        "policy_canonical_sha256",
        "collector_normalized_sha256",
        "station",
        "noaa_grib_url",
        "noaa_idx_url",
        "noaa_byte_range",
        "noaa_grib_last_modified_utc",
        "noaa_idx_last_modified_utc",
        "noaa_grib_etag",
        "noaa_idx_etag",
        "noaa_grib_range_etag",
        "noaa_idx_get_etag",
        "noaa_grib_recheck_etag",
        "noaa_idx_recheck_etag",
        "noaa_grib_range_last_modified_utc",
        "noaa_idx_get_last_modified_utc",
        "noaa_grib_recheck_last_modified_utc",
        "noaa_idx_recheck_last_modified_utc",
        "noaa_grib_object_length",
        "noaa_idx_object_length",
        "noaa_grib_range_content_length",
        "noaa_grib_content_range",
        "noaa_grib_range_payload_sha256",
        "noaa_idx_full_payload_sha256",
        "noaa_grib_sha256",
        "noaa_idx_sha256",
        "http_status_grib_head_initial",
        "http_status_idx_head_initial",
        "http_status_grib_range_get",
        "http_status_idx_get",
        "http_status_grib_head_recheck",
        "http_status_idx_head_recheck",
        "http_status_grib",
        "http_status_idx",
        "status",
        "error",
    }
)


class ValidationError(ValueError):
    """Local evidence does not satisfy the locked geographic-v2 schema."""


@dataclass(frozen=True, order=True)
class SourceIdentity:
    source_type: str
    url: str
    etag: str
    last_modified_utc: str
    content_length: int
    payload_sha256: str

    @property
    def identity_sha256(self) -> str:
        return object_sha256(asdict(self))


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def iso_utc(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def canonical_json_bytes(value: Any) -> bytes:
    return json.dumps(
        value, ensure_ascii=True, separators=(",", ":"), sort_keys=True
    ).encode("utf-8")


def object_sha256(value: Any) -> str:
    return hashlib.sha256(canonical_json_bytes(value)).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def normalized_file_sha256(path: Path) -> str:
    content = path.read_text(encoding="utf-8").replace("\r\n", "\n")
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def _is_sha256(value: Any) -> bool:
    return (
        isinstance(value, str)
        and len(value) == SHA256_LENGTH
        and all(character in "0123456789abcdef" for character in value)
    )


def _strict_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValidationError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def _load_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(
            path.read_text(encoding="utf-8"), object_pairs_hook=_strict_object
        )
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValidationError(f"cannot read JSON {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise ValidationError(f"JSON root must be an object: {path}")
    return value


def _parse_iso_utc(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value:
        raise ValidationError(f"{field} must be a UTC timestamp")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValidationError(f"{field} is not an ISO timestamp") from exc
    if parsed.tzinfo is None or parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        raise ValidationError(f"{field} must have an explicit UTC offset")
    return iso_utc(parsed)


def _parse_http_date(value: str, url: str) -> str:
    try:
        parsed = parsedate_to_datetime(value)
    except (TypeError, ValueError) as exc:
        raise ValidationError(f"invalid Last-Modified for {url}") from exc
    if parsed.tzinfo is None:
        raise ValidationError(f"Last-Modified lacks timezone for {url}")
    return iso_utc(parsed)


def _positive_int(value: Any, field: str) -> int:
    try:
        parsed = int(str(value))
    except (TypeError, ValueError) as exc:
        raise ValidationError(f"{field} must be a positive integer") from exc
    if parsed < 1 or isinstance(value, bool):
        raise ValidationError(f"{field} must be a positive integer")
    return parsed


def _required_header(headers: Mapping[str, str], name: str, url: str) -> str:
    for key, value in headers.items():
        if key.lower() == name.lower() and str(value).strip():
            return str(value).strip()
    raise ValidationError(f"HEAD {url} lacks {name}")


def _canonical_url(value: Any, source_type: str) -> str:
    if not isinstance(value, str) or not value:
        raise ValidationError(f"{source_type} URL is empty")
    try:
        parsed = urlsplit(value)
        port = parsed.port
    except ValueError as exc:
        raise ValidationError(f"invalid NOAA URL: {value!r}") from exc
    if (
        parsed.scheme != "https"
        or parsed.hostname not in ALLOWED_HOSTS
        or parsed.netloc != parsed.hostname
        or port is not None
        or parsed.username
        or parsed.password
        or not parsed.path.startswith("/")
        or parsed.path == "/"
        or parsed.query
        or parsed.fragment
        or "\\" in parsed.path
        or "//" in parsed.path
    ):
        raise ValidationError(f"non-canonical NOAA S3 HTTPS URL: {value!r}")
    if source_type == "idx" and not parsed.path.endswith(".idx"):
        raise ValidationError(f"index URL must end in .idx: {value}")
    if source_type == "grib" and parsed.path.endswith(".idx"):
        raise ValidationError(f"GRIB URL ends in .idx: {value}")
    return value


def _strong_etag(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value or value.startswith("W/"):
        raise ValidationError(f"{field} must be a non-empty strong ETag")
    return value


def _same(row: Mapping[str, str], fields: Sequence[str], label: str) -> str:
    values = {row.get(field, "") for field in fields}
    if len(values) != 1 or not next(iter(values)):
        raise ValidationError(f"inconsistent {label}: {', '.join(fields)}")
    return next(iter(values))


def _validate_record_hash(row: Mapping[str, str], fieldnames: Sequence[str]) -> None:
    claimed = row.get("source_record_sha256")
    if not _is_sha256(claimed):
        raise ValidationError("source_record_sha256 is invalid")
    calculated = object_sha256(
        {
            column: "" if row.get(column) is None else str(row.get(column))
            for column in fieldnames
            if column != "source_record_sha256"
        }
    )
    if claimed != calculated:
        raise ValidationError("source_record_sha256 mismatch")


def _parse_row(
    row: Mapping[str, str],
    *,
    fieldnames: Sequence[str],
    station: str,
    policy_sha256: str,
) -> tuple[SourceIdentity, SourceIdentity]:
    if row.get("status") != "ok" or row.get("error"):
        raise ValidationError("snapshot row must be status=ok with no error")
    if row.get("station") != station:
        raise ValidationError("row station does not match snapshot filename")
    if row.get("policy_canonical_sha256") != policy_sha256:
        raise ValidationError("row policy_canonical_sha256 mismatch")
    if not _is_sha256(row.get("collector_normalized_sha256")):
        raise ValidationError("collector_normalized_sha256 is invalid")
    if _positive_int(row.get("source_schema_version"), "source_schema_version") < 3:
        raise ValidationError("source_schema_version predates hardened lineage")
    _validate_record_hash(row, fieldnames)

    expected_codes = {
        "http_status_grib_head_initial": 200,
        "http_status_idx_head_initial": 200,
        "http_status_grib_range_get": 206,
        "http_status_idx_get": 200,
        "http_status_grib_head_recheck": 200,
        "http_status_idx_head_recheck": 200,
        "http_status_grib": 206,
        "http_status_idx": 200,
    }
    for field, expected in expected_codes.items():
        if _positive_int(row.get(field), field) != expected:
            raise ValidationError(f"{field} must equal {expected}")

    grib_url = _canonical_url(row.get("noaa_grib_url"), "grib")
    idx_url = _canonical_url(row.get("noaa_idx_url"), "idx")
    if idx_url != f"{grib_url}.idx":
        raise ValidationError("noaa_idx_url must equal noaa_grib_url + '.idx'")

    grib_etag = _strong_etag(
        _same(
            row,
            (
                "noaa_grib_etag",
                "noaa_grib_range_etag",
                "noaa_grib_recheck_etag",
            ),
            "GRIB ETag lineage",
        ),
        "noaa_grib_etag",
    )
    idx_etag = _strong_etag(
        _same(
            row,
            ("noaa_idx_etag", "noaa_idx_get_etag", "noaa_idx_recheck_etag"),
            "index ETag lineage",
        ),
        "noaa_idx_etag",
    )
    grib_modified = _parse_iso_utc(
        _same(
            row,
            (
                "noaa_grib_last_modified_utc",
                "noaa_grib_range_last_modified_utc",
                "noaa_grib_recheck_last_modified_utc",
            ),
            "GRIB Last-Modified lineage",
        ),
        "noaa_grib_last_modified_utc",
    )
    idx_modified = _parse_iso_utc(
        _same(
            row,
            (
                "noaa_idx_last_modified_utc",
                "noaa_idx_get_last_modified_utc",
                "noaa_idx_recheck_last_modified_utc",
            ),
            "index Last-Modified lineage",
        ),
        "noaa_idx_last_modified_utc",
    )
    grib_length = _positive_int(
        row.get("noaa_grib_object_length"), "noaa_grib_object_length"
    )
    idx_length = _positive_int(
        row.get("noaa_idx_object_length"), "noaa_idx_object_length"
    )

    try:
        start_text, end_text = str(row.get("noaa_byte_range")).split("-", 1)
        start, end = int(start_text), int(end_text)
    except (TypeError, ValueError) as exc:
        raise ValidationError("noaa_byte_range is malformed") from exc
    if start < 0 or end < start or end >= grib_length:
        raise ValidationError("noaa_byte_range is outside the GRIB object")
    range_length = _positive_int(
        row.get("noaa_grib_range_content_length"),
        "noaa_grib_range_content_length",
    )
    if range_length != end - start + 1:
        raise ValidationError("GRIB range Content-Length mismatch")
    expected_content_range = f"bytes {start}-{end}/{grib_length}"
    if row.get("noaa_grib_content_range") != expected_content_range:
        raise ValidationError("GRIB Content-Range mismatch")

    grib_payload_sha = _same(
        row,
        ("noaa_grib_range_payload_sha256", "noaa_grib_sha256"),
        "GRIB payload SHA-256",
    )
    idx_payload_sha = _same(
        row,
        ("noaa_idx_full_payload_sha256", "noaa_idx_sha256"),
        "index payload SHA-256",
    )
    if not _is_sha256(grib_payload_sha) or not _is_sha256(idx_payload_sha):
        raise ValidationError("payload SHA fields must be lowercase SHA-256 values")

    return (
        SourceIdentity(
            "idx", idx_url, idx_etag, idx_modified, idx_length, idx_payload_sha
        ),
        SourceIdentity(
            "grib",
            grib_url,
            grib_etag,
            grib_modified,
            grib_length,
            grib_payload_sha,
        ),
    )


def _error(code: str, message: str, **context: Any) -> dict[str, Any]:
    return {
        "code": code,
        "message": message,
        **{key: value for key, value in context.items() if value is not None},
    }


def _read_snapshot(
    path: Path,
    *,
    station: str,
    policy_sha256: str,
    identities: dict[str, set[SourceIdentity]],
    source_pairs: set[tuple[str, str, str, str]],
    collector_hashes: set[str],
    errors: list[dict[str, Any]],
) -> dict[str, Any]:
    result = {
        "path": str(path.resolve()),
        "station": station,
        "sha256": None,
        "row_count": 0,
        "ok_row_count": 0,
        "status": "error",
    }
    try:
        result["sha256"] = sha256_file(path)
        with path.open("r", encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            if (
                reader.fieldnames is None
                or len(reader.fieldnames) != len(set(reader.fieldnames))
                or not REQUIRED_ROW_FIELDS.issubset(reader.fieldnames)
            ):
                raise ValidationError("missing or duplicate required CSV columns")
            for line_number, row in enumerate(reader, start=2):
                result["row_count"] += 1
                try:
                    idx, grib = _parse_row(
                        row,
                        fieldnames=reader.fieldnames,
                        station=station,
                        policy_sha256=policy_sha256,
                    )
                    result["ok_row_count"] += 1
                    collector_hashes.add(row["collector_normalized_sha256"])
                    identities.setdefault(idx.url, set()).add(idx)
                    identities.setdefault(grib.url, set()).add(grib)
                    source_pairs.add(
                        (
                            idx.url,
                            idx.identity_sha256,
                            grib.url,
                            grib.identity_sha256,
                        )
                    )
                except (ValidationError, TypeError) as exc:
                    errors.append(
                        _error(
                            "malformed_snapshot_row",
                            str(exc),
                            path=str(path.resolve()),
                            line_number=line_number,
                            station=station,
                        )
                    )
        if result["row_count"] == 0:
            raise ValidationError("snapshot has no rows")
        result["status"] = "ok"
    except (OSError, UnicodeError, csv.Error, ValidationError) as exc:
        errors.append(
            _error(
                "snapshot_read_error",
                str(exc),
                path=str(path.resolve()),
                station=station,
            )
        )
    return result


def _head_one(
    identity: SourceIdentity,
    *,
    timeout: float,
    session_factory: Callable[[], Any],
    clock: Callable[[], datetime],
) -> dict[str, Any]:
    result: dict[str, Any] = {
        "source_type": identity.source_type,
        "url": identity.url,
        "original": asdict(identity),
        "original_identity_sha256": identity.identity_sha256,
        "recheck": {
            "accessed_at_utc": iso_utc(clock()),
            "http_status": None,
            "etag": None,
            "last_modified_raw": None,
            "last_modified_utc": None,
            "content_length": None,
        },
        "status": "error",
        "errors": [],
    }
    session = None
    try:
        session = session_factory()
        response = session.head(
            identity.url, timeout=timeout, allow_redirects=False
        )
        result["recheck"]["http_status"] = response.status_code
        if response.status_code != 200:
            raise ValidationError(f"HEAD returned {response.status_code}, not 200")
        etag = _required_header(response.headers, "ETag", identity.url)
        modified_raw = _required_header(
            response.headers, "Last-Modified", identity.url
        )
        modified = _parse_http_date(modified_raw, identity.url)
        length = _positive_int(
            _required_header(response.headers, "Content-Length", identity.url),
            "HEAD Content-Length",
        )
        result["recheck"].update(
            {
                "etag": etag,
                "last_modified_raw": modified_raw,
                "last_modified_utc": modified,
                "content_length": length,
            }
        )
        changed = []
        if etag != identity.etag:
            changed.append("ETag")
        if modified != identity.last_modified_utc:
            changed.append("Last-Modified")
        if length != identity.content_length:
            changed.append("Content-Length")
        if changed:
            raise ValidationError("source changed: " + ", ".join(changed))
        result["status"] = "match"
    except Exception as exc:  # requests implementations raise varied exceptions.
        result["errors"].append(
            {"code": "source_recheck_failed", "message": str(exc)}
        )
    finally:
        close = getattr(session, "close", None)
        if callable(close):
            close()
    return result


def _atomic_json(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=path.parent
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
            json.dump(value, handle, indent=2, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    except BaseException:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise


def _validate_manifest_files(
    directory: Path,
    collector_manifest: Mapping[str, Any],
    expected_snapshot_names: set[str],
    errors: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    declared = collector_manifest.get("file_hashes_sha256")
    if not isinstance(declared, dict):
        errors.append(
            _error("invalid_collector_manifest", "file_hashes_sha256 is not an object")
        )
        return []
    snapshot_keys = {key for key in declared if str(key).startswith("snapshots_")}
    if snapshot_keys != expected_snapshot_names:
        errors.append(
            _error(
                "snapshot_manifest_set_mismatch",
                "collector manifest does not declare exactly the 20 expected snapshots",
                expected=sorted(expected_snapshot_names),
                observed=sorted(snapshot_keys),
            )
        )
    inputs = []
    for name, claimed in sorted(declared.items()):
        item = {"name": name, "path": None, "claimed_sha256": claimed, "sha256": None}
        try:
            if (
                not isinstance(name, str)
                or Path(name).name != name
                or name in {"", ".", "..", "manifest.json"}
            ):
                raise ValidationError(f"unsafe manifest filename: {name!r}")
            if not _is_sha256(claimed):
                raise ValidationError(f"invalid declared hash for {name}")
            path = directory / name
            item["path"] = str(path.resolve())
            observed = sha256_file(path)
            item["sha256"] = observed
            if observed != claimed:
                raise ValidationError(f"collector manifest hash mismatch for {name}")
        except (OSError, ValidationError) as exc:
            errors.append(_error("collector_file_hash_error", str(exc), path=item["path"]))
        inputs.append(item)
    return inputs


def run_recheck(
    *,
    noaa_directory: Path,
    policy_path: Path,
    expected_policy_sha256: str,
    output_manifest: Path,
    workers: int = 8,
    timeout: float = 20.0,
    session_factory: Callable[[], Any] | None = None,
    clock: Callable[[], datetime] = now_utc,
) -> dict[str, Any]:
    """Validate local lineage, re-HEAD every source, and atomically manifest it."""
    started = clock()
    directory = noaa_directory.resolve()
    policy_path = policy_path.resolve()
    errors: list[dict[str, Any]] = []
    identities_by_url: dict[str, set[SourceIdentity]] = {}
    source_pairs: set[tuple[str, str, str, str]] = set()
    collector_hashes: set[str] = set()
    session_factory = session_factory or requests.Session

    policy: dict[str, Any] = {}
    policy_raw_sha = None
    policy_normalized_sha = None
    policy_canonical_sha = None
    try:
        policy_raw_sha = sha256_file(policy_path)
        policy_normalized_sha = normalized_file_sha256(policy_path)
        policy = _load_json(policy_path)
        policy_canonical_sha = object_sha256(policy)
        if not _is_sha256(expected_policy_sha256):
            raise ValidationError("--expected-policy-sha256 is not a lowercase SHA-256")
        if policy_raw_sha != expected_policy_sha256:
            raise ValidationError("raw policy SHA does not match expected value")
    except (OSError, UnicodeError, ValidationError) as exc:
        errors.append(_error("policy_validation_error", str(exc), path=str(policy_path)))

    stations: list[str] = []
    if policy:
        core = policy.get("core_market_training_stations")
        holdout = policy.get("holdout_stations")
        if (
            not isinstance(core, list)
            or not isinstance(holdout, list)
            or any(not isinstance(item, str) for item in [*core, *holdout])
            or set(core) & set(holdout)
            or len(set(core) | set(holdout)) != 20
        ):
            errors.append(
                _error(
                    "policy_station_set_error",
                    "policy must define 20 unique, disjoint core/holdout stations",
                )
            )
        else:
            stations = sorted(set(core) | set(holdout))

    collector_manifest_path = directory / "manifest.json"
    collector_manifest: dict[str, Any] = {}
    collector_manifest_sha = None
    try:
        collector_manifest_sha = sha256_file(collector_manifest_path)
        collector_manifest = _load_json(collector_manifest_path)
        if collector_manifest.get("dataset_complete") is not True:
            raise ValidationError("collector manifest dataset_complete is not true")
        if collector_manifest.get("manifest_schema_version") != 3:
            raise ValidationError("collector manifest schema version is not 3")
        if collector_manifest.get("policy_canonical_sha256") != policy_canonical_sha:
            raise ValidationError("collector manifest canonical policy SHA mismatch")
        if collector_manifest.get("policy_normalized_sha256") != policy_normalized_sha:
            raise ValidationError("collector manifest normalized policy SHA mismatch")
        if not _is_sha256(collector_manifest.get("collector_normalized_sha256")):
            raise ValidationError("collector manifest collector SHA is invalid")
    except (OSError, UnicodeError, ValidationError) as exc:
        errors.append(
            _error(
                "collector_manifest_error",
                str(exc),
                path=str(collector_manifest_path.resolve()),
            )
        )

    expected_names = {f"snapshots_{station.lower()}.csv" for station in stations}
    actual_names = {path.name for path in directory.glob("snapshots_*.csv")}
    if stations and actual_names != expected_names:
        errors.append(
            _error(
                "snapshot_file_set_mismatch",
                "NOAA directory does not contain exactly the 20 expected snapshots",
                expected=sorted(expected_names),
                observed=sorted(actual_names),
            )
        )

    declared_inputs = (
        _validate_manifest_files(
            directory, collector_manifest, expected_names, errors
        )
        if collector_manifest
        else []
    )
    snapshots = []
    if policy_canonical_sha is not None:
        for station in stations:
            snapshots.append(
                _read_snapshot(
                    directory / f"snapshots_{station.lower()}.csv",
                    station=station,
                    policy_sha256=policy_canonical_sha,
                    identities=identities_by_url,
                    source_pairs=source_pairs,
                    collector_hashes=collector_hashes,
                    errors=errors,
                )
            )

    expected_collector_sha = collector_manifest.get("collector_normalized_sha256")
    if collector_hashes and collector_hashes != {expected_collector_sha}:
        errors.append(
            _error(
                "collector_hash_lineage_mismatch",
                "snapshot rows do not carry exactly the collector manifest SHA",
                observed=sorted(collector_hashes),
                expected=expected_collector_sha,
            )
        )
    if not any(item["ok_row_count"] for item in snapshots):
        errors.append(_error("no_ok_rows", "snapshots contain no valid status=ok rows"))

    unambiguous: list[SourceIdentity] = []
    conflicts: list[dict[str, Any]] = []
    for url, identities in sorted(identities_by_url.items()):
        ordered = sorted(identities)
        if len(ordered) == 1:
            unambiguous.append(ordered[0])
            continue
        # Recheck each unique URL once, but preserve ambiguity as a hard failure.
        unambiguous.append(ordered[0])
        conflicts.append(
            {
                "url": url,
                "original_identities": [
                    {**asdict(item), "identity_sha256": item.identity_sha256}
                    for item in ordered
                ],
            }
        )
        errors.append(
            _error(
                "conflicting_original_identity",
                f"{url} has {len(ordered)} original identities",
                url=url,
            )
        )

    valid_workers = isinstance(workers, int) and not isinstance(workers, bool) and 1 <= workers <= 64
    valid_timeout = (
        isinstance(timeout, (int, float))
        and not isinstance(timeout, bool)
        and 0 < timeout <= 120
    )
    if not valid_workers:
        errors.append(_error("invalid_workers", "workers must be between 1 and 64"))
    if not valid_timeout:
        errors.append(_error("invalid_timeout", "timeout must be in (0, 120]"))

    sources: list[dict[str, Any]] = []
    all_snapshots_valid = len(snapshots) == 20 and all(
        item["status"] == "ok"
        and item["row_count"] > 0
        and item["row_count"] == item["ok_row_count"]
        for item in snapshots
    )
    lineage_ready = bool(
        policy_raw_sha == expected_policy_sha256
        and collector_manifest
        and collector_manifest.get("dataset_complete") is True
        and actual_names == expected_names
        and all_snapshots_valid
        and collector_hashes == {expected_collector_sha}
        and identities_by_url
    )
    if valid_workers and valid_timeout and lineage_ready:
        with ThreadPoolExecutor(max_workers=workers) as executor:
            futures = {
                executor.submit(
                    _head_one,
                    identity,
                    timeout=float(timeout),
                    session_factory=session_factory,
                    clock=clock,
                ): identity.url
                for identity in unambiguous
            }
            for future in as_completed(futures):
                try:
                    sources.append(future.result())
                except Exception as exc:
                    sources.append(
                        {
                            "url": futures[future],
                            "status": "error",
                            "errors": [
                                {"code": "worker_failure", "message": str(exc)}
                            ],
                        }
                    )
    sources.sort(key=lambda item: item["url"])
    for source in sources:
        for item in source.get("errors", []):
            errors.append(
                _error(
                    item.get("code", "source_recheck_failed"),
                    item.get("message", "unknown source recheck error"),
                    url=source["url"],
                )
            )

    complete = bool(
        policy_raw_sha == expected_policy_sha256
        and collector_manifest
        and collector_manifest.get("dataset_complete") is True
        and all_snapshots_valid
        and identities_by_url
        and not conflicts
        and len(sources) == len(identities_by_url)
        and all(source["status"] == "match" for source in sources)
        and not errors
    )
    manifest = {
        "schema_version": 1,
        "tool": "recheck_geographic_v2_noaa_sources",
        "started_at_utc": iso_utc(started),
        "completed_at_utc": iso_utc(clock()),
        "complete": complete,
        "policy": {
            "path": str(policy_path),
            "raw_sha256": policy_raw_sha,
            "normalized_sha256": policy_normalized_sha,
            "canonical_sha256": policy_canonical_sha,
            "expected_raw_sha256": expected_policy_sha256,
        },
        "collector_manifest": {
            "path": str(collector_manifest_path.resolve()),
            "sha256": collector_manifest_sha,
        },
        "declared_input_files": declared_inputs,
        "snapshots": snapshots,
        "snapshot_count": len(snapshots),
        "source_pair_count": len(source_pairs),
        "source_pairs": [
            {
                "idx_url": item[0],
                "idx_identity_sha256": item[1],
                "grib_url": item[2],
                "grib_identity_sha256": item[3],
            }
            for item in sorted(source_pairs)
        ],
        "unique_source_url_count": len(identities_by_url),
        "checked_source_count": len(sources),
        "sources": sources,
        "conflicts": conflicts,
        "errors": errors,
    }
    _atomic_json(output_manifest, manifest)
    return manifest


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--noaa-directory", required=True, type=Path)
    parser.add_argument("--policy", required=True, type=Path)
    parser.add_argument("--expected-policy-sha256", required=True)
    parser.add_argument("--output-manifest", required=True, type=Path)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--timeout", type=float, default=20.0)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    result = run_recheck(
        noaa_directory=args.noaa_directory,
        policy_path=args.policy,
        expected_policy_sha256=args.expected_policy_sha256,
        output_manifest=args.output_manifest,
        workers=args.workers,
        timeout=args.timeout,
    )
    return 0 if result["complete"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
