"""Canonical FORECAST adapter V6 -- schema constants and shared helpers.

Owned namespace for the V6 bounded scalable forecast adapter. This module is
imported by the builder package only; the independent validator deliberately
does NOT import any of this (it is stdlib-only and re-implements the small
hash/time helpers it needs).
"""

import hashlib
import json
from datetime import datetime, timedelta

from pathlib import Path

FORECAST_FIELDNAMES = [
    "model",
    "station",
    "cycle_utc",
    "forecast_hour",
    "valid_time_utc",
    "variable",
    "member",
    "value",
    "unit",
    "source_grid_identity_sha256",
    "grid_identity_basis",
    "grid_x",
    "grid_y",
    "grid_lat",
    "grid_lon",
    "source_config_canonical_sha256",
    "availability_certified",
    "availability_method",
    "assumed_available_at_utc",
    "certified_available_at_utc",
    "assumed_delay_minutes",
    "source_collection_id",
    "source_artifact_path",
    "source_artifact_sha256",
    "collector_sha256",
]

CANONICAL_KEY_FIELDS = [
    "model", "member", "station", "cycle_utc", "forecast_hour",
    "valid_time_utc", "variable", "source_grid_identity_sha256",
    "grid_x", "grid_y",
]

# Sentinel for a grid field that intentionally has no value (e.g. GEFS grid_y).
_NO_GRID = "__none__"


def canonical_json_bytes(val):
    return (
        json.dumps(val, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
        + "\n"
    ).encode("ascii")


def object_sha256(val):
    return hashlib.sha256(canonical_json_bytes(val)).hexdigest()


def raw_file_sha256(path):
    """sha256 of a file, streaming (constant memory)."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
    return h.hexdigest()


def raw_file_sha256_count(path):
    """Return (sha256, bytes_read) streaming sha256 of a file."""
    h = hashlib.sha256()
    n = 0
    with open(path, "rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
            n += len(chunk)
    return h.hexdigest(), n


def parse_iso_utc_strict(ts_str):
    """Parse an ISO 8601 UTC timestamp. Rejects naive and non-UTC."""
    if not ts_str or not isinstance(ts_str, str):
        raise ValueError(f"Invalid timestamp: {ts_str!r}")
    ts_str = ts_str.strip()
    if ts_str.endswith("Z"):
        ts_str = ts_str[:-1] + "+00:00"
    dt = datetime.fromisoformat(ts_str)
    if dt.tzinfo is None:
        raise ValueError(f"Naive timestamp rejected: {ts_str!r}")
    utc_offset = dt.utcoffset()
    if utc_offset is None or utc_offset != timedelta(0):
        raise ValueError(f"Non-UTC timestamp rejected: {ts_str!r}")
    return dt


def fmt_cycle(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def make_grid_identity_family(data: dict) -> str:
    """GFS/GEFS model-specific grid identity (matches V4)."""
    identity = {
        "model_key": data.get("model_key", ""),
        "config_canonical_sha256": data.get("config_canonical_sha256", ""),
        "station_catalog_canonical_sha256": data.get(
            "station_catalog_canonical_sha256", ""),
    }
    canon = json.dumps(identity, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canon.encode("ascii")).hexdigest()


def year_month_of(cycle_utc: str) -> str:
    return cycle_utc[:7]


def normalize_station_list(stations):
    """Uppercase/dedupe a station list, preserving first-occurrence order."""
    seen = set()
    out = []
    for s in stations:
        s = s.strip().upper()
        if not s:
            continue
        if s not in seen:
            seen.add(s)
            out.append(s)
    return out


def write_json_atomic(path: Path, value: dict):
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
    import os
    os.replace(tmp, path)
