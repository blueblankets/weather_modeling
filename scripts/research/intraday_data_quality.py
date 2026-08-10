"""Shared fail-closed quality helpers for intraday data collectors."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def iso_utc(value: datetime) -> str:
    if value.tzinfo is None:
        raise ValueError("timestamp lacks timezone")
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def canonical_json_bytes(value: Any) -> bytes:
    return (
        json.dumps(
            value,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=True,
        )
        + "\n"
    ).encode("ascii")


def object_sha256(value: Any) -> str:
    return hashlib.sha256(canonical_json_bytes(value)).hexdigest()


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def bytes_sha256(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def atomic_write_bytes(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(
        prefix=f".{path.name}.", dir=path.parent
    )
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    except BaseException:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise


def atomic_write_json(path: Path, value: Any) -> None:
    atomic_write_bytes(path, canonical_json_bytes(value))


def append_jsonl(path: Path, values: Iterable[dict[str, Any]]) -> None:
    rows = list(values)
    if not rows:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("ab") as handle:
        for row in rows:
            handle.write(canonical_json_bytes(row))
        handle.flush()
        os.fsync(handle.fileno())


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def require_keys(value: dict[str, Any], keys: Iterable[str], label: str) -> None:
    missing = [key for key in keys if key not in value]
    if missing:
        raise ValueError(f"{label} lacks required fields: {missing}")


def reject_forbidden_tokens(
    value: Any, forbidden_tokens: Iterable[str], path: str = "$"
) -> None:
    forbidden = {token.strip().upper() for token in forbidden_tokens}
    if isinstance(value, dict):
        for key, item in value.items():
            reject_forbidden_tokens(item, forbidden, f"{path}.{key}")
    elif isinstance(value, list):
        for position, item in enumerate(value):
            reject_forbidden_tokens(item, forbidden, f"{path}[{position}]")
    elif isinstance(value, str) and value.strip().upper() in forbidden:
        raise ValueError(f"forbidden missing token at {path}: {value!r}")


def validate_config_missing_tokens(config: dict[str, Any]) -> None:
    """Validate config values without rejecting the forbidden-token catalog."""

    contract = dict(config["quality_contract"])
    forbidden = contract.pop("forbidden_missing_tokens")
    candidate = dict(config)
    candidate["quality_contract"] = contract
    reject_forbidden_tokens(candidate, forbidden)


def validate_terminal_record(
    record: dict[str, Any], config: dict[str, Any]
) -> None:
    contract = config["quality_contract"]
    reject_forbidden_tokens(record, contract["forbidden_missing_tokens"])
    status = record.get("status")
    if status not in contract["allowed_terminal_statuses"]:
        raise ValueError(f"unsupported terminal status: {status!r}")
    require_keys(
        record,
        (
            "schema_version",
            "collection_id",
            "recorded_at_utc",
            "product",
            "target_month",
            "station",
            "status",
            "missing_reason",
        ),
        "terminal record",
    )
    if status == "ok":
        if record["missing_reason"] != "":
            raise ValueError("ok terminal record has a missing_reason")
        require_keys(
            record,
            (
                "source_url",
                "source_etag",
                "source_last_modified_utc",
                "source_content_length",
                "source_payload_sha256",
                "source_object_name",
                "raw_payload_sha256",
                "stored_object_path",
                "stored_object_sha256",
            ),
            "ok terminal record",
        )
    elif not str(record["missing_reason"]).strip():
        raise ValueError("non-ok terminal record lacks missing_reason")
