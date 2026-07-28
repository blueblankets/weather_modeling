"""Recheck NOAA object identities used by the locked NBM feature experiment.

The forecast collectors pin each NOAA index and GRIB object with ETag,
Last-Modified, and Content-Length metadata.  This tool independently repeats
HEAD requests after collection and writes a fail-closed, atomic audit manifest.
It never downloads source bodies and therefore cannot recompute payload hashes;
instead it validates that every successful input row carries the original hash
lineage and binds that lineage into the manifest.
"""

from __future__ import annotations

import argparse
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


ALLOWED_NOAA_HOSTS = frozenset(
    {
        "noaa-nbm-grib2-pds.s3.amazonaws.com",
        "noaa-hrrr-bdp-pds.s3.amazonaws.com",
        "noaa-gfs-bdp-pds.s3.amazonaws.com",
    }
)
SHA256_LENGTH = 64
SOURCE_FIELDS = {
    "idx": {
        "url": "noaa_idx_url",
        "etag": "noaa_idx_etag",
        "last_modified": "noaa_idx_last_modified_utc",
        "content_length": "noaa_idx_content_length",
        "sha256": "raw_index_sha256",
    },
    "grib": {
        "url": "noaa_grib_url",
        "etag": "noaa_grib_etag",
        "last_modified": "noaa_grib_last_modified_utc",
        "content_length": "noaa_grib_content_length",
        "sha256": "raw_payload_sha256",
    },
}


class ValidationError(ValueError):
    """An input row or source identity violates the locked schema."""


@dataclass(frozen=True, order=True)
class SourceIdentity:
    source_type: str
    url: str
    etag: str
    last_modified_utc: str
    content_length: int
    lineage_sha256: str
    lineage_field: str

    @property
    def tuple_sha256(self) -> str:
        payload = json.dumps(
            asdict(self), sort_keys=True, separators=(",", ":")
        ).encode("utf-8")
        return hashlib.sha256(payload).hexdigest()


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def iso_utc(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _is_sha256(value: Any) -> bool:
    if not isinstance(value, str) or len(value) != SHA256_LENGTH:
        return False
    return all(character in "0123456789abcdef" for character in value)


def _parse_iso_utc(value: Any, *, field: str) -> str:
    if not isinstance(value, str) or not value:
        raise ValidationError(f"{field} must be a non-empty UTC timestamp")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValidationError(f"{field} is not an ISO timestamp: {value!r}") from exc
    if parsed.tzinfo is None or parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        raise ValidationError(f"{field} must have an explicit UTC offset")
    return iso_utc(parsed)


def _parse_http_last_modified(value: str, *, url: str) -> str:
    try:
        parsed = parsedate_to_datetime(value)
    except (TypeError, ValueError) as exc:
        raise ValidationError(
            f"invalid Last-Modified for {url}: {value!r}"
        ) from exc
    if parsed.tzinfo is None:
        raise ValidationError(f"Last-Modified lacks timezone for {url}")
    return iso_utc(parsed)


def _required_header(headers: Mapping[str, str], name: str, *, url: str) -> str:
    for key, value in headers.items():
        if key.lower() == name.lower() and str(value).strip():
            return str(value).strip()
    raise ValidationError(f"HEAD {url} lacks required {name}")


def _validate_url(value: Any, *, source_type: str) -> str:
    if not isinstance(value, str) or not value:
        raise ValidationError(f"{source_type} URL must be a non-empty string")
    try:
        parsed = urlsplit(value)
        port = parsed.port
    except ValueError as exc:
        raise ValidationError(f"invalid NOAA URL: {value!r}") from exc
    if (
        parsed.scheme != "https"
        or parsed.hostname not in ALLOWED_NOAA_HOSTS
        or parsed.netloc != parsed.hostname
        or not parsed.path.startswith("/")
        or parsed.path == "/"
        or parsed.query
        or parsed.fragment
        or parsed.username
        or parsed.password
        or port is not None
        or "\\" in parsed.path
        or "//" in parsed.path
    ):
        raise ValidationError(f"non-canonical NOAA HTTPS URL: {value!r}")
    if source_type == "idx" and not parsed.path.endswith(".idx"):
        raise ValidationError(f"index URL does not end in .idx: {value}")
    if source_type == "grib" and parsed.path.endswith(".idx"):
        raise ValidationError(f"GRIB URL unexpectedly ends in .idx: {value}")
    return value


def _positive_int(value: Any, *, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ValidationError(f"{field} must be a positive integer")
    return value


def _source_identity(row: Mapping[str, Any], source_type: str) -> SourceIdentity:
    fields = SOURCE_FIELDS[source_type]
    url = _validate_url(row.get(fields["url"]), source_type=source_type)
    etag = row.get(fields["etag"])
    if not isinstance(etag, str) or not etag.strip():
        raise ValidationError(f"{fields['etag']} must be a non-empty string")
    last_modified = _parse_iso_utc(
        row.get(fields["last_modified"]), field=fields["last_modified"]
    )
    content_length = _positive_int(
        row.get(fields["content_length"]), field=fields["content_length"]
    )
    lineage_sha = row.get(fields["sha256"])
    if not _is_sha256(lineage_sha):
        raise ValidationError(
            f"{fields['sha256']} must be a lowercase 64-character SHA-256"
        )
    return SourceIdentity(
        source_type=source_type,
        url=url,
        etag=etag.strip(),
        last_modified_utc=last_modified,
        content_length=content_length,
        lineage_sha256=lineage_sha,
        lineage_field=fields["sha256"],
    )


def _row_config_sha(row: Mapping[str, Any]) -> str:
    values = {
        value
        for field in ("config_sha256", "experiment_config_sha256")
        if (value := row.get(field)) is not None
    }
    if len(values) != 1:
        raise ValidationError(
            "row must carry exactly one consistent config_sha256 or "
            "experiment_config_sha256 value"
        )
    value = values.pop()
    if not _is_sha256(value):
        raise ValidationError("row config SHA must be a lowercase SHA-256")
    return value


def _error(
    code: str,
    message: str,
    *,
    input_kind: str | None = None,
    path: str | None = None,
    line_number: int | None = None,
    url: str | None = None,
) -> dict[str, Any]:
    return {
        key: value
        for key, value in {
            "code": code,
            "message": message,
            "input_kind": input_kind,
            "path": path,
            "line_number": line_number,
            "url": url,
        }.items()
        if value is not None
    }


def _read_input(
    path: Path,
    *,
    kind: str,
    expected_config_sha256: str,
    identities_by_url: dict[str, set[SourceIdentity]],
    source_pairs: set[tuple[str, str, str, str]],
    errors: list[dict[str, Any]],
) -> dict[str, Any]:
    result: dict[str, Any] = {
        "kind": kind,
        "path": str(path.resolve()),
        "sha256": None,
        "row_count": 0,
        "ok_row_count": 0,
        "status": "error",
    }
    try:
        result["sha256"] = sha256_file(path)
        with path.open("r", encoding="utf-8") as handle:
            for line_number, raw_line in enumerate(handle, start=1):
                if not raw_line.strip():
                    continue
                result["row_count"] += 1
                try:
                    row = json.loads(raw_line)
                    if not isinstance(row, dict):
                        raise ValidationError("JSONL row must be an object")
                    if row.get("status") != "ok":
                        continue
                    result["ok_row_count"] += 1
                    config_sha = _row_config_sha(row)
                    if config_sha != expected_config_sha256:
                        raise ValidationError(
                            "row config SHA does not match --expected-config-sha256"
                        )
                    idx_identity = _source_identity(row, "idx")
                    grib_identity = _source_identity(row, "grib")
                    if idx_identity.url != f"{grib_identity.url}.idx":
                        raise ValidationError(
                            "noaa_idx_url must equal noaa_grib_url + '.idx'"
                        )
                    identities_by_url.setdefault(idx_identity.url, set()).add(
                        idx_identity
                    )
                    identities_by_url.setdefault(grib_identity.url, set()).add(
                        grib_identity
                    )
                    source_pairs.add(
                        (
                            idx_identity.url,
                            idx_identity.tuple_sha256,
                            grib_identity.url,
                            grib_identity.tuple_sha256,
                        )
                    )
                except (json.JSONDecodeError, ValidationError, TypeError) as exc:
                    errors.append(
                        _error(
                            "malformed_ok_row",
                            str(exc),
                            input_kind=kind,
                            path=str(path.resolve()),
                            line_number=line_number,
                        )
                    )
        result["status"] = "ok"
    except (OSError, ValueError) as exc:
        errors.append(
            _error(
                "input_read_error",
                str(exc),
                input_kind=kind,
                path=str(path.resolve()),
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
    accessed_at = clock()
    original = {
        "etag": identity.etag,
        "last_modified_utc": identity.last_modified_utc,
        "content_length": identity.content_length,
        "lineage_sha256": identity.lineage_sha256,
        "lineage_field": identity.lineage_field,
    }
    result: dict[str, Any] = {
        "source_type": identity.source_type,
        "url": identity.url,
        "identity_tuple_sha256": identity.tuple_sha256,
        "original": original,
        "rechecked": {
            "accessed_at_utc": iso_utc(accessed_at),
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
            identity.url,
            timeout=timeout,
            allow_redirects=False,
        )
        result["rechecked"]["http_status"] = response.status_code
        if response.status_code != 200:
            raise ValidationError(
                f"HEAD returned HTTP {response.status_code}; required 200"
            )
        etag = _required_header(response.headers, "ETag", url=identity.url)
        modified_raw = _required_header(
            response.headers, "Last-Modified", url=identity.url
        )
        modified = _parse_http_last_modified(modified_raw, url=identity.url)
        raw_length = _required_header(
            response.headers, "Content-Length", url=identity.url
        )
        try:
            content_length = int(raw_length)
        except ValueError as exc:
            raise ValidationError(
                f"invalid Content-Length for {identity.url}: {raw_length!r}"
            ) from exc
        result["rechecked"].update(
            {
                "etag": etag,
                "last_modified_raw": modified_raw,
                "last_modified_utc": modified,
                "content_length": content_length,
            }
        )
        mismatches = []
        if etag != identity.etag:
            mismatches.append("ETag")
        if modified != identity.last_modified_utc:
            mismatches.append("Last-Modified")
        if content_length != identity.content_length:
            mismatches.append("Content-Length")
        if mismatches:
            raise ValidationError(
                "source identity changed: " + ", ".join(mismatches)
            )
        result["status"] = "match"
    except Exception as exc:  # Network implementations raise varied exceptions.
        result["errors"].append(
            {"code": "head_recheck_failed", "message": str(exc)}
        )
    finally:
        close = getattr(session, "close", None)
        if callable(close):
            close()
    return result


def _atomic_write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=path.parent
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
            json.dump(payload, handle, indent=2, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary_name, path)
    except BaseException:
        try:
            os.unlink(temporary_name)
        except FileNotFoundError:
            pass
        raise


def run_recheck(
    *,
    nbm_jsonl: Path,
    comparator_jsonl: Path,
    output_manifest: Path,
    expected_config_sha256: str,
    workers: int = 8,
    timeout: float = 20.0,
    session_factory: Callable[[], Any] = requests.Session,
    clock: Callable[[], datetime] = now_utc,
) -> dict[str, Any]:
    """Validate input lineage, re-HEAD all unambiguous sources, and manifest it."""
    started_at = clock()
    errors: list[dict[str, Any]] = []
    identities_by_url: dict[str, set[SourceIdentity]] = {}
    source_pairs: set[tuple[str, str, str, str]] = set()

    if not _is_sha256(expected_config_sha256):
        errors.append(
            _error(
                "invalid_expected_config_sha256",
                "--expected-config-sha256 must be a lowercase SHA-256",
            )
        )
    if isinstance(workers, bool) or not isinstance(workers, int) or not 1 <= workers <= 64:
        errors.append(_error("invalid_workers", "workers must be between 1 and 64"))
    if not isinstance(timeout, (int, float)) or isinstance(timeout, bool) or not 0 < timeout <= 120:
        errors.append(
            _error("invalid_timeout", "timeout must be greater than 0 and at most 120")
        )

    inputs = []
    if _is_sha256(expected_config_sha256):
        inputs = [
            _read_input(
                nbm_jsonl,
                kind="nbm",
                expected_config_sha256=expected_config_sha256,
                identities_by_url=identities_by_url,
                source_pairs=source_pairs,
                errors=errors,
            ),
            _read_input(
                comparator_jsonl,
                kind="comparator",
                expected_config_sha256=expected_config_sha256,
                identities_by_url=identities_by_url,
                source_pairs=source_pairs,
                errors=errors,
            ),
        ]
    else:
        for kind, path in (("nbm", nbm_jsonl), ("comparator", comparator_jsonl)):
            inputs.append(
                {
                    "kind": kind,
                    "path": str(path.resolve()),
                    "sha256": None,
                    "row_count": 0,
                    "ok_row_count": 0,
                    "status": "not_read",
                }
            )

    if not any(item["ok_row_count"] for item in inputs):
        errors.append(_error("no_ok_rows", "inputs contain no status=ok rows"))
    if not identities_by_url:
        errors.append(
            _error(
                "no_valid_source_identities",
                "inputs contain no valid NOAA source identities",
            )
        )

    unambiguous: list[SourceIdentity] = []
    conflicted_sources: list[dict[str, Any]] = []
    for url, identities in sorted(identities_by_url.items()):
        ordered = sorted(identities)
        if len(ordered) == 1:
            unambiguous.append(ordered[0])
            continue
        # Recheck the URL once even though its original identity is ambiguous.
        # The conflict remains a hard failure and all variants are preserved.
        unambiguous.append(ordered[0])
        conflict = {
            "url": url,
            "status": "conflict",
            "original_identities": [
                {
                    **asdict(identity),
                    "identity_tuple_sha256": identity.tuple_sha256,
                }
                for identity in ordered
            ],
        }
        conflicted_sources.append(conflict)
        errors.append(
            _error(
                "duplicate_conflicting_source_identity",
                f"{url} has {len(ordered)} different original identities",
                url=url,
            )
        )

    checked_sources: list[dict[str, Any]] = []
    if (
        1 <= workers <= 64
        and isinstance(timeout, (int, float))
        and not isinstance(timeout, bool)
        and 0 < timeout <= 120
    ):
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
                    checked_sources.append(future.result())
                except Exception as exc:
                    url = futures[future]
                    checked_sources.append(
                        {
                            "url": url,
                            "status": "error",
                            "errors": [
                                {
                                    "code": "worker_failure",
                                    "message": str(exc),
                                }
                            ],
                        }
                    )
    checked_sources.sort(key=lambda item: item["url"])
    for source in checked_sources:
        for source_error in source.get("errors", []):
            errors.append(
                _error(
                    source_error.get("code", "head_recheck_failed"),
                    source_error.get("message", "unknown source recheck error"),
                    url=source["url"],
                )
            )

    all_inputs_read = len(inputs) == 2 and all(
        item["status"] == "ok" for item in inputs
    )
    all_sources_match = bool(checked_sources) and all(
        source["status"] == "match" for source in checked_sources
    )
    complete = (
        all_inputs_read
        and not errors
        and not conflicted_sources
        and len(checked_sources) == len(identities_by_url)
        and all_sources_match
    )
    manifest = {
        "schema_version": 1,
        "tool": "recheck_nbm_feature_sources",
        "started_at_utc": iso_utc(started_at),
        "completed_at_utc": iso_utc(clock()),
        "complete": complete,
        "expected_config_sha256": expected_config_sha256,
        "inputs": inputs,
        "source_pair_count": len(source_pairs),
        "source_pairs": [
            {
                "idx_url": pair[0],
                "idx_identity_tuple_sha256": pair[1],
                "grib_url": pair[2],
                "grib_identity_tuple_sha256": pair[3],
            }
            for pair in sorted(source_pairs)
        ],
        "unique_source_url_count": len(identities_by_url),
        "checked_source_count": len(checked_sources),
        "sources": checked_sources,
        "conflicted_sources": conflicted_sources,
        "errors": errors,
    }
    _atomic_write_json(output_manifest, manifest)
    return manifest


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--nbm-jsonl", required=True, type=Path)
    parser.add_argument("--comparator-jsonl", required=True, type=Path)
    parser.add_argument("--output-manifest", required=True, type=Path)
    parser.add_argument("--expected-config-sha256", required=True)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--timeout", type=float, default=20.0)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    manifest = run_recheck(
        nbm_jsonl=args.nbm_jsonl,
        comparator_jsonl=args.comparator_jsonl,
        output_manifest=args.output_manifest,
        expected_config_sha256=args.expected_config_sha256,
        workers=args.workers,
        timeout=args.timeout,
    )
    return 0 if manifest["complete"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
