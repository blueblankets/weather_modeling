"""Independent standard-library-only validator for canonical FORECAST adapter V6.

This validator does NOT import the V6 builder package or any of its modules.
It uses only the Python standard library plus subprocess to re-run the builder
as an external black box when a clean build / resume / determinism check is
requested.

PRIMARY PATH IS GENERIC. There is no hardcoded KLAX / June / 24,500 / fixed
31-member set. Instead the validator independently derives expected cycles per
station+family from:

- the config's source_cadence (cadence_hours + epoch lattice) and
  availability.era,
- the requested inclusive local dates,
- each selected station's IANA timezone,

and validates the built rows against those expectations, streaming shards
row-by-row (bounded memory) with SQLite-backed / per-partition duplicate
detection.

GEFS member identity is validated from the OUTPUT itself + the manifest's
recorded gefs_era (historical per-cycle member identity is preserved; the
validator never assumes a fixed 31-member count).

OPTIONAL BOUNDED REGRESSION MODE. ``--exact-equivalence`` concatenates the
shards only when explicitly requested and compares exact row-set equality to a
given accepted V4 CSV (e.g. the real five-day KLAX 24,500-row fixture). This is
bounded/optional, not the primary path.

Checks performed:
- lineage binding (config/program/station/date/source/evidence) against the
  active generation
- expected-cycle derivations (cadence/date/station) independent of builder
- per-row valid-time arithmetic, finiteness, provenance/availability honesty
- requested-date scoping (each row's local date within the requested range)
- no duplicate canonical keys (per-partition / SQLite bounded)
- GEFS per-cycle member identity consistency vs manifest gefs_era
- shard gzip determinism (mtime=0) and hash/size/row-count bound
- optional exact-equivalence (bounded regression)
"""

import argparse
import csv
import gzip
import hashlib
import json
import math
import re
import sqlite3
import subprocess
import sys
import tempfile
import shutil
import os
from datetime import datetime, timedelta, timezone as _dt_tz
from pathlib import Path
from zoneinfo import ZoneInfo

_utc = _dt_tz.utc

ROOT = Path(__file__).resolve().parent.parent.parent
BUILDER = ROOT / "scripts/research/build_intraday_probability_forecast_adapter_v6.py"
BUILDER_CORE = ROOT / "scripts/research/forecast_adapter_v6/builder.py"
CONFIG_PATH = ROOT / "configs/intraday_probability_forecast_adapter_v6.json"
DEFAULT_OUTPUT = (
    ROOT / "data/processed/intraday_probability_forecast_adapter_v6"
)
DEFAULT_RAW_ROOT = (
    ROOT / "data/raw/intraday_probability_source_adapter_v4/integration_smoke"
)
ACCEPTED_CSV = (
    ROOT / "data/processed/intraday_probability_source_adapter_v4"
          "/integration_smoke/forecast_records.csv.gz"
)

CANONICAL_KEY_FIELDS = [
    "model", "member", "station", "cycle_utc", "forecast_hour",
    "valid_time_utc", "variable", "source_grid_identity_sha256",
    "grid_x", "grid_y",
]
CANONICAL_COLUMNS = [
    "model", "station", "cycle_utc", "forecast_hour", "valid_time_utc",
    "variable", "member", "value", "unit", "source_grid_identity_sha256",
    "grid_identity_basis", "grid_x", "grid_y", "grid_lat", "grid_lon",
    "source_config_canonical_sha256", "availability_certified",
    "availability_method", "assumed_available_at_utc",
    "certified_available_at_utc", "assumed_delay_minutes",
    "source_collection_id", "source_artifact_path",
    "source_artifact_sha256", "collector_sha256",
]
HEX_SHA256_RE = re.compile(r"[0-9a-f]{64}")


# ---------------------------------------------------------------------------
# stdlib helpers (re-implemented; no builder import)
# ---------------------------------------------------------------------------

def raw_file_sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
    return h.hexdigest()


def raw_file_sha256_count(path):
    h = hashlib.sha256()
    n = 0
    with open(path, "rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
            n += len(chunk)
    return h.hexdigest(), n


def parse_iso_utc_strict(ts_str):
    if not ts_str or not isinstance(ts_str, str):
        raise ValueError(f"Invalid timestamp: {ts_str!r}")
    ts_str = ts_str.strip()
    if ts_str.endswith("Z"):
        ts_str = ts_str[:-1] + "+00:00"
    dt = datetime.fromisoformat(ts_str)
    if dt.tzinfo is None or dt.utcoffset() != timedelta(0):
        raise ValueError(f"Non-UTC timestamp rejected: {ts_str!r}")
    return dt


def fmt_cycle(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def canonical_json_bytes(val):
    return (
        json.dumps(val, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
        + "\n"
    ).encode("ascii")


def object_sha256(val):
    return hashlib.sha256(canonical_json_bytes(val)).hexdigest()


def is_sha256(value):
    return bool(HEX_SHA256_RE.fullmatch(str(value or "")))


def parse_local_date(s):
    return datetime.strptime(s, "%Y-%m-%d").date()


def local_date_of_cycle(cycle_utc, tz):
    dt = parse_iso_utc_strict(cycle_utc)
    return dt.astimezone(tz).strftime("%Y-%m-%d")


# ---------------------------------------------------------------------------
# independent cadence / availability derivation (not from the builder)
# ---------------------------------------------------------------------------

def _epoch_epoch():
    return datetime(1970, 1, 1, tzinfo=_utc)


def utc_interval_for_station(tz_name, start_local_date, end_local_date):
    tz = ZoneInfo(tz_name)
    start_d = parse_local_date(start_local_date)
    end_d = parse_local_date(end_local_date)
    start_local_dt = datetime(start_d.year, start_d.month, start_d.day, tzinfo=tz)
    start_utc = start_local_dt.astimezone(_utc)
    next_end_local_dt = (datetime(end_d.year, end_d.month, end_d.day, tzinfo=tz)
                         + timedelta(days=1))
    end_utc = next_end_local_dt.astimezone(_utc)
    return start_utc, end_utc


def availability_bounds(cfg_src):
    avail = (cfg_src.get("availability") or {})
    era = avail.get("era") or {}
    s = era.get("start_date")
    e = era.get("end_date")
    if not s or not e:
        raise ValueError(
            f"source {cfg_src.get('root_relative')} missing availability.era")
    return parse_local_date(s), parse_local_date(e)


def iter_expected_cycles(cadence_hours, utc_start, utc_end):
    """Yield every lattice cycle string in [utc_start, utc_end)."""
    anchor = _epoch_epoch()
    step = timedelta(hours=int(cadence_hours))
    cyc = anchor
    if utc_start > anchor:
        idx = (utc_start - anchor) // step
        cyc = anchor + step * idx
        if cyc < utc_start:
            cyc += step
    while cyc < utc_end:
        yield fmt_cycle(cyc)
        cyc += step


def stations_tz_map(config):
    out = {}
    for st, tz_name in (config.get("station_timezones", {}) or {}).items():
        out[st.upper()] = tz_name
    return out


def derive_expected(config, family, station, stations_tz, start_local_date,
                    end_local_date):
    """Independently derive the set of expected in-scope cycles for a family.

    Returns (cadence_hours, expected_cycles_set). Raises if any requested date
    is outside the declared availability era.
    """
    cadence, utc_start, utc_end = derive_expected_window(
        config, family, station, stations_tz, start_local_date, end_local_date)
    return cadence, set(iter_expected_cycles(cadence, utc_start, utc_end))


def derive_expected_window(config, family, station, stations_tz,
                           start_local_date, end_local_date):
    """Return the bounded cadence window without materializing its cycles."""
    cfg_src = config["source_roots"][family]
    s_d, e_d = availability_bounds(cfg_src)
    req_s = parse_local_date(start_local_date)
    req_e = parse_local_date(end_local_date)
    if req_s < s_d or req_e > e_d:
        raise ValueError(
            f"requested date outside availability era [{s_d}, {e_d}] for "
            f"{family}")
    cad = config.get("source_cadence", {}).get(family, {}).get("cadence_hours")
    if cad is None:
        raise ValueError(f"config missing source_cadence for {family}")
    tz_name = stations_tz.get(station, config.get("target_timezone"))
    us, ue = utc_interval_for_station(tz_name, start_local_date, end_local_date)
    return int(cad), us, ue


def cycle_in_expected_window(cycle_dt, cadence_hours, utc_start, utc_end):
    """Return whether a timestamp lies on the expected UTC cadence lattice."""
    if not utc_start <= cycle_dt < utc_end:
        return False
    step_seconds = int(cadence_hours) * 3600
    return int((cycle_dt - _epoch_epoch()).total_seconds()) % step_seconds == 0


def _gap_evidence_path(raw_root, rel):
    return Path(raw_root).joinpath(*str(rel).split("/"))


def validate_gap_evidence_independent(config, raw_root, errors):
    """Reconstruct accepted gap sets without importing the builder parser."""
    accepted = {}
    hashes = {}
    for family, entry in (config.get("gap_evidence") or {}).items():
        path = _gap_evidence_path(raw_root, entry.get("path", ""))
        if not path.is_file():
            errors.append(f"gap evidence missing: {path}")
            continue
        actual_hash = raw_file_sha256(path)
        hashes[entry["path"]] = actual_hash
        if actual_hash != entry.get("expected_sha256"):
            errors.append(f"gap evidence hash mismatch: {entry['path']}")
            continue
        try:
            obj = json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:
            errors.append(f"gap evidence unparseable {entry['path']}: {exc}")
            continue
        family_key = entry.get("family_key") or family
        if family_key != family or family_key not in config.get("source_roots", {}):
            errors.append(f"gap evidence family binding mismatch: {family}")
            continue
        evidence_type = entry.get("type")
        try:
            if evidence_type == "immutable_transfer_manifest":
                cycles = _validate_transfer_gap_doc(
                    config, family, entry, obj, errors)
            elif evidence_type == "terminal_gap_inventory":
                cycles = _validate_terminal_gap_doc(
                    family, entry, obj, errors)
            elif evidence_type == "source_retry_terminal_dispositions_v2":
                cycles = _validate_source_retry_gap_doc(
                    family, entry, obj, errors)
            else:
                errors.append(
                    f"unsupported independent gap evidence type {evidence_type}")
                cycles = set()
        except (TypeError, ValueError) as exc:
            errors.append(f"gap evidence invalid for {family}: {exc}")
            cycles = set()
        accepted[family] = cycles
    return accepted, hashes


def _validate_transfer_gap_doc(config, family, entry, obj, errors):
    if obj.get("schema_version") != 4:
        raise ValueError("transfer manifest schema_version != 4")
    station = entry.get("expected_target_station")
    if not station or obj.get("target_station") != station:
        raise ValueError("transfer manifest target station is not bound")
    win = obj.get("observation_window") or {}
    start = parse_iso_utc_strict(win.get("start_inclusive_utc"))
    end = parse_iso_utc_strict(win.get("end_exclusive_utc"))
    cadence = int(config["source_cadence"][family]["cadence_hours"])
    expected = set(iter_expected_cycles(cadence, start, end))
    evidence_family = entry.get("evidence_family_key") or family
    summary = (obj.get("summary") or {}).get(evidence_family)
    if not isinstance(summary, dict):
        raise ValueError("transfer manifest family summary missing")
    missing_list = [str(c) for c in summary.get("missing_cycles", [])]
    missing = set(missing_list)
    if len(missing) != len(missing_list) or not missing <= expected:
        raise ValueError("transfer missing cycles duplicate/outside window")
    prefix = entry.get("expected_gcs_uri_prefix")
    generation = entry.get("expected_gcs_generation")
    if not prefix or not generation:
        raise ValueError("transfer checkpoint URI/generation not bound")
    found = set()
    for rec in obj.get("records", []):
        if rec.get("source_family_key") != evidence_family:
            continue
        cycle = str(rec.get("model_cycle") or "")
        if cycle in found or cycle not in expected:
            raise ValueError("transfer record duplicate/outside cadence window")
        if (rec.get("station") != station or
                rec.get("gcs_generation") != generation or
                not str(rec.get("exact_gs_uri") or "").startswith(prefix) or
                not is_sha256(rec.get("local_compressed_sha256")) or
                not isinstance(rec.get("gcs_size_bytes"), int) or
                rec.get("gcs_size_bytes", 0) <= 0 or
                rec.get("gcs_size_bytes") != rec.get("local_size_bytes")):
            raise ValueError(f"transfer record identity invalid for {cycle}")
        found.add(cycle)
    if found & missing or found | missing != expected:
        raise ValueError("transfer records and gaps do not partition cadence")
    if (summary.get("expected_cycles") != len(expected) or
            summary.get("found_objects_count") != len(found) or
            summary.get("missing_cycles_count") != len(missing)):
        raise ValueError("transfer summary counts are inconsistent")
    return missing


def _validate_terminal_gap_doc(family, entry, obj, errors):
    if obj.get("schema_version") != 1:
        raise ValueError("terminal gap schema_version != 1")
    expected_lineage = entry.get("expected_lineage_hashes") or {}
    actual_lineage = obj.get("exact_lineage_hashes") or {}
    for key in ("collector_sha256", "config_canonical_sha256",
                "grid_map_canonical_sha256",
                "selected_station_catalog_canonical_sha256"):
        if not is_sha256(expected_lineage.get(key)):
            raise ValueError(f"terminal gap config does not bind {key}")
        if actual_lineage.get(key) != expected_lineage[key]:
            raise ValueError(f"terminal gap lineage mismatch: {key}")
    expected_list = [str(c) for c in obj.get("expected_cycles_utc", [])]
    failed_list = [str(c) for c in obj.get("failed_cycles_utc", [])]
    pending_list = [str(c) for c in obj.get("pending_cycles_utc", [])]
    expected = set(expected_list)
    failed = set(failed_list)
    if (len(expected) != len(expected_list) or len(failed) != len(failed_list) or
            not failed <= expected):
        raise ValueError("terminal gap cycle sets are inconsistent")
    if (obj.get("expected_cycles") != len(expected) or
            obj.get("failed_cycles") != len(failed) or
            obj.get("pending_cycles") != len(pending_list) or
            obj.get("ok_cycles", 0) + len(failed) + len(pending_list) !=
            len(expected)):
        raise ValueError("terminal gap counts do not partition expected cycles")
    grouped = obj.get("failure_reasons_grouped_by_status") or {}
    if failed and sum(v for v in grouped.values() if isinstance(v, int)) < len(failed):
        raise ValueError("terminal gaps lack non-success status accounting")
    return failed


def _validate_source_retry_gap_doc(family, entry, obj, errors):
    if (obj.get("schema_version") != 2 or
            obj.get("package_id") !=
            "intraday_probability_terminal_source_gaps_v2"):
        raise ValueError("source retry gap schema/package mismatch")
    if (obj.get("accepted_disposition") !=
            "accepted_terminal_source_gap" or
            obj.get("review_required_count") != 0 or
            obj.get("review_required") not in ([], None)):
        raise ValueError("source retry gap evidence has unresolved reviews")
    expected_lineage = entry.get("expected_lineage") or {}
    if not expected_lineage:
        raise ValueError("source retry gap lineage is not bound")
    seen = set()
    accepted = set()
    counts = {}
    for row in obj.get("cycles", []):
        identity = (row.get("family"), row.get("cycle_utc"))
        if identity in seen:
            raise ValueError("source retry gap duplicate identity")
        seen.add(identity)
        row_family, cycle = identity
        counts[row_family] = counts.get(row_family, 0) + 1
        if row.get("disposition") != "accepted_terminal_source_gap":
            raise ValueError("source retry gap includes non-accepted row")
        if any(not is_sha256(row.get(key)) for key in (
                "retry_job_sha256", "reviewed_evidence_content_sha256",
                "reviewed_terminal_row_sha256")):
            raise ValueError("source retry gap identity hash invalid")
        parse_iso_utc_strict(str(cycle))
        if row_family != family:
            continue
        if row.get("reviewed_lineage") != expected_lineage:
            raise ValueError("source retry gap lineage mismatch")
        checks = row.get("source_checks") or {}
        if family.startswith("hrrr_"):
            probe = checks.get("reviewed_zarr_probe") or {}
            terminal = checks.get("retry_terminal_binding") or {}
            missing = checks.get("exact_missing_native_objects")
            if (probe.get("available") is not False or
                    probe.get("response_status") not in (404, 410) or
                    terminal.get("status") == "ok" or
                    terminal.get("source_recovery_method") not in {
                        "noaa_hrrr_aws_indexed_grib_range_v3",
                        "noaa_hrrr_aws_gcs_indexed_grib_range_v4",
                    } or not isinstance(missing, list) or len(missing) != 2 or
                    any(item.get("response_status") not in (404, 410)
                        for item in missing)):
                raise ValueError("source retry HRRR proof invalid")
        elif family == "gefs_operational_v1":
            exact = checks.get("noaa_aws_exact_index") or {}
            ncei = checks.get("noaa_ncei_exact_day_catalog") or {}
            if (ncei.get("response_status") != 200 or
                    ncei.get("key_count") != 0 or
                    exact.get("response_status") not in (200, 206, 404, 410)):
                raise ValueError("source retry GEFS proof invalid")
            if (exact.get("response_status") in (200, 206) and
                    not checks.get("tmp_2m_index_lines")):
                raise ValueError("source retry GEFS corrupt-index proof invalid")
        else:
            raise ValueError("source retry gap family unsupported")
        accepted.add(str(cycle))
    claimed = obj.get("accepted_counts_by_family") or {}
    if claimed != counts or claimed.get(family) != len(accepted):
        raise ValueError("source retry gap count mismatch")
    return accepted


# ---------------------------------------------------------------------------
# manifest / lineage binding
# ---------------------------------------------------------------------------

def _resolve_gen(output):
    """Return (gen_path, coverage_manifest_dict, gen_id) for the CURRENT
    generation, or raise on a malformed/missing generation."""
    cur = Path(output) / "CURRENT"
    if not cur.is_file():
        return None, None, None
    gen_id = cur.read_text(encoding="utf-8").strip()
    if not gen_id:
        return None, None, None
    gen = Path(output) / "generations" / gen_id
    cm = gen / "coverage_manifest.json"
    if not cm.is_file():
        return gen, None, gen_id
    return gen, json.loads(cm.read_text(encoding="utf-8")), gen_id


def validate_lineage(output, cfg_path, errors):
    gen, cov, gen_id = _resolve_gen(output)
    if gen is None:
        errors.append("no CURRENT generation resolved")
        return None, None
    if cov is None:
        errors.append(f"current generation {gen_id} missing coverage_manifest")
        return gen, None
    lin = cov.get("lineage", {})
    config = json.loads(cfg_path.read_text(encoding="utf-8"))
    if object_sha256(config) != lin.get("config_canonical_sha256"):
        errors.append("config_canonical_sha256 mismatch")
    if raw_file_sha256(BUILDER_CORE) != lin.get("program_raw_sha256"):
        errors.append("builder program_raw_sha256 mismatch")
    catalog_cfg = config.get("station_catalog") or {}
    catalog_path = Path(catalog_cfg.get("path", ""))
    if not catalog_path.is_absolute():
        catalog_path = ROOT / catalog_path
    if (not catalog_path.is_file() or
            raw_file_sha256(catalog_path) != catalog_cfg.get("expected_sha256") or
            lin.get("station_catalog_canonical_sha256") !=
            catalog_cfg.get("expected_sha256")):
        errors.append("station catalog hash/lineage mismatch")
    if lin.get("source_cadence") != config.get("source_cadence"):
        errors.append("lineage source_cadence does not equal config")
    expected_identity = {}
    for family, src in config.get("source_roots", {}).items():
        expected_identity[family] = {
            key: src.get(key) for key in (
                "root_relative", "collection_id", "model_key",
                "canonical_model", "required", "payload_kind", "availability")
        }
        expected_identity[family]["overlay_root_relatives"] = list(
            src.get("overlay_root_relatives", [])
        )
    if cov.get("source_identity") != expected_identity:
        errors.append("source_identity does not equal configured identity")
    if object_sha256(expected_identity) != lin.get(
            "source_identity_canonical_sha256"):
        errors.append("source_identity_canonical_sha256 mismatch")
    source_manifest_path = gen / "source_manifest.json"
    if not source_manifest_path.is_file():
        errors.append("source_manifest.json missing from current generation")
    else:
        try:
            source_manifest = json.loads(source_manifest_path.read_text(
                encoding="utf-8"))
            if source_manifest.get("config_canonical_sha256") != lin.get(
                    "config_canonical_sha256"):
                errors.append("source manifest config hash mismatch")
            if source_manifest.get("program_raw_sha256") != lin.get(
                    "program_raw_sha256"):
                errors.append("source manifest program hash mismatch")
            if source_manifest.get("lineage_shards") != cov.get(
                    "lineage_shards"):
                errors.append("source manifest lineage shard mismatch")
            manifest_shards = source_manifest.get("output_shards") or {}
            expected_shards = {
                rel: {"size_bytes": info.get("size_bytes"),
                      "rows": info.get("rows")}
                for rel, info in (cov.get("shards") or {}).items()
            }
            if manifest_shards != expected_shards:
                errors.append("source manifest output shard inventory mismatch")
        except Exception as exc:
            errors.append(f"source_manifest.json unparseable: {exc}")
    return gen, cov


def load_and_validate_source_lineage(gen, cov, raw_root, config, stations,
                                     errors):
    """Verify lineage shards and source bytes; return accepted cycle metadata."""
    accepted = {}
    selected = set(stations)
    lineage_shards = cov.get("lineage_shards") or []
    if not lineage_shards:
        errors.append("coverage manifest has no lineage shards")
        return accepted
    for info in lineage_shards:
        path = gen / info.get("rel", "")
        if (not path.is_file() or path.stat().st_size != info.get("size_bytes") or
                raw_file_sha256(path) != info.get("sha256")):
            errors.append(f"lineage shard hash/size mismatch: {info.get('rel')}")
            continue
        try:
            handle = gzip.open(path, "rt", encoding="utf-8")
            with handle:
                for line in handle:
                    rec = json.loads(line)
                    if rec.get("status") != "accepted":
                        continue
                    family = rec.get("family")
                    cycle = rec.get("cycle_utc")
                    if family not in config.get("source_roots", {}):
                        errors.append(f"lineage has unknown family {family}")
                        continue
                    key = (family, cycle)
                    if key in accepted:
                        errors.append(f"duplicate accepted lineage cycle: {key}")
                        continue
                    emitted = set(rec.get("stations_emitted") or [])
                    if not emitted or not emitted <= selected:
                        errors.append(f"invalid lineage stations_emitted for {key}")
                    rel = rec.get("rel")
                    source_path = _gap_evidence_path(raw_root, rel or "")
                    if not source_path.is_file():
                        errors.append(f"accepted source artifact missing: {rel}")
                        continue
                    digest = raw_file_sha256(source_path)
                    if (digest != rec.get("sha256") or
                            source_path.stat().st_size != rec.get("size_bytes")):
                        errors.append(f"accepted source artifact hash/size drift: {rel}")
                        continue
                    try:
                        with gzip.open(source_path, "rt", encoding="utf-8") as src:
                            payload = json.load(src)
                    except Exception as exc:
                        errors.append(f"accepted source artifact corrupt {rel}: {exc}")
                        continue
                    src_cfg = config["source_roots"][family]
                    expected_collection = (src_cfg.get("raw_collection_id") or
                                           src_cfg.get("collection_id"))
                    expected_model = src_cfg.get("raw_model_key") or src_cfg.get(
                        "model_key")
                    if payload.get("collection_id") != expected_collection:
                        errors.append(f"source collection mismatch: {rel}")
                    if payload.get("model_key") != expected_model:
                        errors.append(f"source model mismatch: {rel}")
                    if payload.get("model_cycle_utc") != cycle:
                        errors.append(f"source cycle mismatch: {rel}")
                    for field in ("config_canonical_sha256", "collector_sha256"):
                        if not is_sha256(payload.get(field)):
                            errors.append(f"source {field} invalid: {rel}")
                    forecast_hours = payload.get("forecast_hours") or []
                    if (not forecast_hours or len(set(forecast_hours)) !=
                            len(forecast_hours)):
                        errors.append(f"source forecast_hours invalid: {rel}")
                    station_payloads = {
                        item.get("station"): item
                        for item in (payload.get("stations") or [])
                    }
                    expected_rows = {}
                    allowed_members = {}
                    variable_count = len(src_cfg.get("variable_mapping") or {})
                    for station in emitted:
                        station_payload = station_payloads.get(station)
                        if station_payload is None:
                            errors.append(
                                f"lineage station absent from source: {rel}/{station}")
                            continue
                        if src_cfg.get("payload_kind") == "gefs":
                            members = set((station_payload.get(
                                "temperature_2m_f_by_member") or {}).keys())
                            if not members:
                                errors.append(f"source GEFS members missing: {rel}")
                            allowed_members[station] = members
                            expected_rows[station] = len(forecast_hours) * len(members)
                        else:
                            allowed_members[station] = {""}
                            expected_rows[station] = len(forecast_hours) * variable_count
                    accepted[key] = {
                        "sha256": digest,
                        "rel": str(rel).replace("\\", "/"),
                        "stations": emitted,
                        "source_config_canonical_sha256": payload.get(
                            "config_canonical_sha256"),
                        "collector_sha256": payload.get("collector_sha256"),
                        "collection_id": src_cfg.get("collection_id"),
                        "forecast_hours": set(int(h) for h in forecast_hours),
                        "members": allowed_members,
                        "expected_rows": expected_rows,
                    }
        except Exception as exc:
            errors.append(f"lineage shard unparseable {path.name}: {exc}")
    return accepted


# ---------------------------------------------------------------------------
# streaming row validation (bounded; per-partition duplicate detection)
# ---------------------------------------------------------------------------

def _shard_rows(gen, rel, errors=None):
    full = gen / "shards" / rel
    with gzip.open(full, "rt", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        if errors is not None and reader.fieldnames != CANONICAL_COLUMNS:
            errors.append(
                f"canonical columns mismatch in {rel}: {reader.fieldnames}")
        for row in reader:
            yield row


def validate_streaming_generic(gen, cov, config, stations, stations_tz,
                               start_local_date, end_local_date, source_lineage,
                               independent_gaps, errors):
    """Validate every row against the independently-derived expectations with
    bounded memory and SQLite-backed duplicate detection."""
    expected = {}  # family -> {station: (cadence, utc_start, utc_end)}
    for fam, cfg_src in config["source_roots"].items():
        if cfg_src.get("payload_kind") == "rap":
            continue  # unsupported/deferred, never processed
        if not cfg_src.get("required", False):
            continue
        expected[fam] = {}
        for st in stations:
            expected[fam][st] = derive_expected_window(
                config, fam, st, stations_tz, start_local_date,
                end_local_date)
    req_start = parse_local_date(start_local_date)
    req_end = parse_local_date(end_local_date)

    nrows = 0
    nper_model = {}
    shard_row_counts = {}

    # bounded duplicate detection: one SQLite table per validation run; we only
    # ever hold the current partition's keys, and UNIQUE enforces global dups
    # without loading all rows into RAM.
    dbfd, dbpath = tempfile.mkstemp(prefix="v6val_", suffix=".sqlite")
    os.close(dbfd)
    conn = sqlite3.connect(dbpath)
    conn.execute("CREATE TABLE keys (k TEXT PRIMARY KEY, shard TEXT)")
    conn.execute(
        "CREATE TABLE observed_cycles (family TEXT, station TEXT, cycle TEXT, "
        "PRIMARY KEY (family, station, cycle))")
    conn.execute(
        "CREATE TABLE lineage_stations (family TEXT, cycle TEXT, station TEXT, "
        "PRIMARY KEY (family, cycle, station))")
    conn.execute(
        "CREATE TABLE lineage_row_counts (family TEXT, cycle TEXT, station TEXT, "
        "n INTEGER NOT NULL, PRIMARY KEY (family, cycle, station))")
    conn.execute(
        "CREATE TABLE gefs_members (cycle TEXT, member TEXT, "
        "PRIMARY KEY (cycle, member))")
    part_month = None

    shards = cov.get("shards", {})
    for rel in sorted(shards):
        parts = rel.split("/")
        ym = parts[2] if len(parts) == 4 else None
        info = shards.get(rel) or {}
        if (len(parts) != 4 or not parts[0].startswith("model=") or
                not parts[1].startswith("station=") or
                info.get("model") != parts[0][len("model="):] or
                info.get("station") != parts[1][len("station="):] or
                info.get("year_month") != ym):
            errors.append(f"shard partition/manifest mismatch: {rel}")
        if ym != part_month:
            # month partition boundary: no need to checkpoint (keys are global
            # dedup via PK), but resetting is only for memory clarity.
            part_month = ym
        cnt = 0
        for row in _shard_rows(gen, rel, errors):
            cnt += 1
            nrows += 1
            model = row.get("model")
            if (model != info.get("model") or row.get("station") !=
                    info.get("station") or str(row.get("cycle_utc"))[:7] != ym):
                errors.append(f"row does not match shard partition: {rel}")
            nper_model[model] = nper_model.get(model, 0) + 1
            key = tuple(str(row.get(f, "")) for f in CANONICAL_KEY_FIELDS)
            key_s = json.dumps(list(key))
            try:
                conn.execute("INSERT INTO keys (k, shard) VALUES (?,?)",
                             (key_s, rel))
            except sqlite3.IntegrityError:
                errors.append(f"duplicate canonical key across partitions: {key}")
            cycle = row.get("cycle_utc")
            try:
                cycle_dt = parse_iso_utc_strict(cycle)
            except ValueError as e:
                errors.append(f"invalid cycle {cycle}: {e}")
                continue
            try:
                fh = int(row.get("forecast_hour"))
            except (TypeError, ValueError):
                errors.append(f"non-integer forecast_hour {row.get('forecast_hour')}")
                continue
            vt = parse_iso_utc_strict(row.get("valid_time_utc"))
            calc = cycle_dt + timedelta(hours=fh)
            if abs((calc - vt).total_seconds()) > 1.0:
                errors.append(f"valid-time mismatch model={model} {cycle} fh={fh}")
            v = row.get("value")
            try:
                numeric_value = float(v)
                if not math.isfinite(numeric_value):
                    errors.append(f"non-finite value {v!r} model={model} {cycle}")
                    numeric_value = None
            except (TypeError, ValueError):
                errors.append(f"non-numeric value {v!r} model={model} {cycle}")
                numeric_value = None
            for f_ in ("source_grid_identity_sha256",
                       "source_config_canonical_sha256", "source_artifact_sha256",
                       "collector_sha256"):
                if not is_sha256(row.get(f_)):
                    errors.append(f"invalid provenance {f_} model={model} {cycle}")
            if row.get("availability_certified") != "false":
                errors.append(f"availability_certified not false: model={model} {cycle}")
            # requested-date scope
            st = row.get("station")
            if st not in stations:
                errors.append(f"row station {st!r} is not selected")
                continue
            tz_name = stations_tz.get(st, config.get("target_timezone"))
            ld = local_date_of_cycle(cycle, ZoneInfo(tz_name))
            if not (req_start <= parse_local_date(ld) <= req_end):
                errors.append(f"row outside requested local date: {cycle} st={st}")
            # cycle must be an independently-derived expected cycle for this
            # station+family
            fam = _family_for_model(config, model)
            if fam is None or fam not in expected:
                errors.append(f"row model {model!r} has no required source family")
                continue
            cadence, utc_start, utc_end = expected[fam][st]
            if not cycle_in_expected_window(
                    cycle_dt, cadence, utc_start, utc_end):
                errors.append(
                    f"row cycle {cycle} not in independently-derived "
                    f"expected for {fam}/{st}")
            else:
                conn.execute(
                    "INSERT OR IGNORE INTO observed_cycles "
                    "(family, station, cycle) VALUES (?,?,?)",
                    (fam, st, cycle))
            source_meta = source_lineage.get((fam, cycle))
            if source_meta is None:
                errors.append(f"row has no accepted source lineage: {fam}/{cycle}")
            else:
                conn.execute(
                    "INSERT OR IGNORE INTO lineage_stations "
                    "(family, cycle, station) VALUES (?,?,?)",
                    (fam, cycle, st))
                conn.execute(
                    "INSERT INTO lineage_row_counts (family, cycle, station, n) "
                    "VALUES (?,?,?,1) ON CONFLICT(family, cycle, station) "
                    "DO UPDATE SET n=n+1", (fam, cycle, st))
                if st not in source_meta["stations"]:
                    errors.append(
                        f"row station absent from lineage stations_emitted: "
                        f"{fam}/{cycle}/{st}")
                expected_path = source_meta["rel"]
                row_path = str(row.get("source_artifact_path") or "").replace(
                    "\\", "/")
                if not row_path.endswith(expected_path):
                    errors.append(f"source artifact path mismatch: {fam}/{cycle}")
                expected_provenance = {
                    "source_artifact_sha256": source_meta["sha256"],
                    "source_config_canonical_sha256": source_meta[
                        "source_config_canonical_sha256"],
                    "collector_sha256": source_meta["collector_sha256"],
                }
                for field, expected_value in expected_provenance.items():
                    if row.get(field) != expected_value:
                        errors.append(
                            f"row/source lineage {field} mismatch: {fam}/{cycle}")
                if row.get("source_collection_id") != source_meta["collection_id"]:
                    errors.append(
                        f"row/source collection mismatch: {fam}/{cycle}")
                if fh not in source_meta["forecast_hours"]:
                    errors.append(
                        f"forecast hour absent from source payload: {fam}/{cycle}/{fh}")
                if row.get("member") not in source_meta["members"].get(st, set()):
                    errors.append(
                        f"member absent from source payload: {fam}/{cycle}/"
                        f"{st}/{row.get('member')}")
            src_cfg = config["source_roots"][fam]
            variable_spec = _variable_spec(src_cfg, row.get("variable"))
            if variable_spec is None:
                errors.append(
                    f"variable {row.get('variable')!r} not allowed for {fam}")
            else:
                if row.get("unit") != variable_spec.get("unit"):
                    errors.append(f"unit mismatch for {fam}/{row.get('variable')}")
                bounds = _range_bounds(variable_spec)
                if (numeric_value is not None and bounds is not None and
                        not (bounds[0] <= numeric_value <= bounds[1])):
                    errors.append(
                        f"value out of configured range for {fam}/"
                        f"{row.get('variable')}: {numeric_value}")
            delay = int(src_cfg.get("publication_delay_minutes", 0))
            assumed = cycle_dt + timedelta(minutes=delay)
            if (row.get("availability_method") !=
                    (src_cfg.get("availability") or {}).get("method") or
                    row.get("certified_available_at_utc") not in ("", None) or
                    row.get("assumed_delay_minutes") != str(delay) or
                    row.get("assumed_available_at_utc") != fmt_cycle(assumed)):
                errors.append(f"availability contract mismatch: {fam}/{cycle}")
            if model == "gefs":
                conn.execute(
                    "INSERT OR IGNORE INTO gefs_members (cycle, member) "
                    "VALUES (?,?)", (cycle, row.get("member")))
            elif row.get("member") != "":
                errors.append(f"non-GEFS member must be empty: {fam}/{cycle}")
        shard_row_counts[rel] = cnt

    # GEFS per-cycle member identity consistency vs manifest gefs_era
    gefs_era = cov.get("gefs_era", {})
    gefs_cycle_count = 0
    for (cyc,) in conn.execute(
            "SELECT DISTINCT cycle FROM gefs_members ORDER BY cycle"):
        gefs_cycle_count += 1
        members = {
            row[0] for row in conn.execute(
                "SELECT member FROM gefs_members WHERE cycle=?", (cyc,))
        }
        if not members:
            errors.append(f"GEFS cycle {cyc} has empty member set")
        recorded = sorted(gefs_era.get(cyc, {}).get("members", []))
        if recorded and sorted(members) != recorded:
            errors.append(
                f"GEFS cycle {cyc} member set {sorted(members)} != recorded "
                f"{recorded} (historical era identity must be preserved)")
    # Exact expected-cycle completeness: every expected family/station cycle is
    # represented by rows or by independently revalidated gap evidence.
    required_manifest_gaps = set()
    for fam, by_station in expected.items():
        proven = independent_gaps.get(fam, set())
        for station, (cadence, utc_start, utc_end) in by_station.items():
            unproven = []
            for cycle in iter_expected_cycles(cadence, utc_start, utc_end):
                observed = conn.execute(
                    "SELECT 1 FROM observed_cycles WHERE family=? AND "
                    "station=? AND cycle=?", (fam, station, cycle)).fetchone()
                is_gap = cycle in proven
                if observed and is_gap:
                    errors.append(
                        f"cycle both observed and marked gap: "
                        f"{fam}/{station}/{cycle}")
                elif not observed and is_gap:
                    required_manifest_gaps.add((fam, cycle))
                elif not observed and len(unproven) < 5:
                    unproven.append(cycle)
            if unproven:
                errors.append(
                    f"incomplete expected-cycle coverage for {fam}/{station}: "
                    f"unproven={unproven}")
    manifest_gaps = set()
    evidence_by_family = config.get("gap_evidence") or {}
    for gap in cov.get("accepted_source_gaps", []):
        family = gap.get("family")
        cycle = gap.get("cycle_utc")
        entry = evidence_by_family.get(family) or {}
        key = (family, cycle)
        if key in manifest_gaps:
            errors.append(f"duplicate accepted_source_gap: {key}")
        manifest_gaps.add(key)
        if (gap.get("status") != "missing_cycle" or
                gap.get("evidence_source") != entry.get("path") or
                gap.get("evidence_sha256") != entry.get("expected_sha256") or
                gap.get("evidence_type") != entry.get("type") or
                cycle not in independent_gaps.get(family, set())):
            errors.append(f"accepted_source_gap evidence mismatch: {key}")
    if manifest_gaps != required_manifest_gaps:
        errors.append(
            "accepted_source_gaps do not exactly equal required proven gaps: "
            f"missing={sorted(required_manifest_gaps-manifest_gaps)[:5]} "
            f"extra={sorted(manifest_gaps-required_manifest_gaps)[:5]}")
    for source_key, meta in source_lineage.items():
        seen_stations = {
            row[0] for row in conn.execute(
                "SELECT station FROM lineage_stations WHERE family=? AND "
                "cycle=?", source_key)
        }
        if seen_stations != meta["stations"]:
            errors.append(
                f"accepted lineage cycle does not exactly emit its stations: "
                f"{source_key}")
        for station, expected_rows in meta["expected_rows"].items():
            row_count = conn.execute(
                "SELECT n FROM lineage_row_counts WHERE family=? AND cycle=? "
                "AND station=?", (*source_key, station)).fetchone()
            actual_rows = row_count[0] if row_count else 0
            if actual_rows != expected_rows:
                errors.append(
                    f"source/output row completeness mismatch for {source_key}/"
                    f"{station}: {actual_rows} != {expected_rows}")
    # shard row counts must match manifest
    for rel, cnt in shard_row_counts.items():
        info = shards.get(rel, {})
        if info.get("rows", -1) != cnt:
            errors.append(f"shard {rel} row count {cnt} != manifest {info.get('rows')}")

    conn.commit()
    db_dups = 0  # keys has a primary key; every rejected insert was reported.
    conn.close()
    try:
        os.unlink(dbpath)
    except OSError:
        pass

    return {
        "nrows": nrows,
        "nper_model": nper_model,
        "expected_families": len(expected),
        "gefs_cycles": gefs_cycle_count,
        "duplicate_rows_total": db_dups,
        "expected_cycle_coverage_checked": True,
    }


def _family_for_model(config, model):
    for key, cfg_src in config["source_roots"].items():
        if cfg_src.get("canonical_model") == model:
            return key
        if cfg_src.get("model_key") == model:
            return key
    return None


def _variable_spec(source_config, canonical_variable):
    matches = [spec for spec in (source_config.get("variable_mapping") or {}).values()
               if spec.get("canonical_variable") == canonical_variable]
    return matches[0] if len(matches) == 1 else None


def _range_bounds(variable_spec):
    ranges = [value for key, value in variable_spec.items()
              if key.startswith("range_")]
    if len(ranges) != 1 or not isinstance(ranges[0], list) or len(ranges[0]) != 2:
        return None
    return float(ranges[0][0]), float(ranges[0][1])


# ---------------------------------------------------------------------------
# shards + determinism
# ---------------------------------------------------------------------------

def validate_shards(gen, cov, errors):
    shards = cov.get("shards", {})
    if not shards:
        errors.append("coverage_manifest has no shards")
    total = 0
    for rel, info in shards.items():
        full = gen / "shards" / rel
        if not full.is_file():
            errors.append(f"shard missing: {rel}")
            continue
        with open(full, "rb") as rh:
            head = rh.read(10)
        if len(head) >= 2 and (head[0] != 0x1F or head[1] != 0x8B):
            errors.append(f"shard not gzip: {rel}")
        elif len(head) >= 8:
            mtime_le = int.from_bytes(head[4:8], "little")
            if mtime_le != 0:
                errors.append(f"shard gzip mtime != 0: {rel} ({mtime_le})")
        if raw_file_sha256(full) != info.get("sha256"):
            errors.append(f"shard hash mismatch: {rel}")
        if full.stat().st_size != info.get("size_bytes"):
            errors.append(f"shard size mismatch: {rel}")
        total += info.get("rows", 0)
    return total


# ---------------------------------------------------------------------------
# bounded exact V4 equivalence regression (optional, in-memory)
# ---------------------------------------------------------------------------

def read_gz_csv_rows(path):
    rows = []
    with gzip.open(path, "rt", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            rows.append(row)
    return rows


def key_of(row):
    return tuple(str(row.get(f, "")) for f in CANONICAL_KEY_FIELDS)


def validate_exact_equivalence(gen, cov, accepted_path, errors, expected_total):
    v6_rows = []
    for rel in sorted(cov.get("shards", {})):
        full = gen / "shards" / rel
        if full.is_file():
            v6_rows.extend(read_gz_csv_rows(full))
    if expected_total is not None and len(v6_rows) != expected_total:
        errors.append(f"V6 rows {len(v6_rows)} != expected {expected_total}")
    if not v6_rows:
        errors.append("no V6 rows")
        return
    accepted_rows = read_gz_csv_rows(accepted_path)
    if expected_total is not None and len(accepted_rows) != expected_total:
        errors.append(f"accepted rows {len(accepted_rows)} != {expected_total}")
    v6_cols = set(v6_rows[0].keys())
    acc_cols = set(accepted_rows[0].keys())
    if v6_cols != acc_cols:
        errors.append(f"V6 cols differ from accepted: only_v6="
                      f"{sorted(v6_cols-acc_cols)} only_acc="
                      f"{sorted(acc_cols-v6_cols)}")
    acc_map = {key_of(r): r for r in accepted_rows}
    v6_seen = set()
    mismatch = 0
    missing_in_acc = 0
    for row in v6_rows:
        k = key_of(row)
        if k in v6_seen:
            errors.append(f"V6 duplicate key: {k}")
        v6_seen.add(k)
        if k not in acc_map:
            missing_in_acc += 1
            continue
        a = acc_map[k]
        for col in (v6_cols & acc_cols):
            if row.get(col) != a.get(col):
                mismatch += 1
                if mismatch <= 10:
                    errors.append(f"field mismatch {col} for {k}: "
                                  f"v6={row.get(col)!r} acc={a.get(col)!r}")
    if missing_in_acc:
        errors.append(f"{missing_in_acc} V6 rows absent from accepted")
    acc_keys = set(acc_map.keys())
    missing_v6 = sorted(acc_keys - v6_seen)
    if missing_v6:
        errors.append(f"{len(missing_v6)} accepted rows absent from V6 "
                      f"(first 3: {missing_v6[:3]})")


# ---------------------------------------------------------------------------
# orchestration
# ---------------------------------------------------------------------------

def validate_generic(output, raw_root, cfg_path, start_local_date,
                     end_local_date, stations, exact_equivalence=False,
                     accepted_path=None, expected_total=None,
                     run_resume=False, run_clean_build=False,
                     run_determinism=False):
    errors = []
    config = json.loads(cfg_path.read_text(encoding="utf-8"))
    stations = [s.strip().upper() for s in stations if s.strip()]
    stations_tz = stations_tz_map(config)
    catalog_path = Path((config.get("station_catalog") or {}).get("path", ""))
    if not catalog_path.is_absolute():
        catalog_path = ROOT / catalog_path
    if catalog_path.is_file():
        catalog_stations = {
            item.strip().upper()
            for item in catalog_path.read_text(encoding="utf-8").replace(
                ",", "\n").splitlines() if item.strip()
        }
        unknown = sorted(set(stations) - catalog_stations)
        if unknown:
            errors.append(f"selected stations absent from bound catalog: {unknown}")
    else:
        errors.append("bound station catalog missing")
    independent_gaps, gap_hashes = validate_gap_evidence_independent(
        config, raw_root, errors)

    gen, cov = validate_lineage(output, cfg_path, errors)
    stream = {}
    if cov is not None:
        # linkage of requested scope to manifest scope
        if cov.get("start_local_date") != start_local_date:
            errors.append("manifest start_local_date != requested")
        if cov.get("end_local_date") != end_local_date:
            errors.append("manifest end_local_date != requested")
        if sorted(cov.get("stations", [])) != sorted(stations):
            errors.append(f"manifest stations {cov.get('stations')} != "
                           f"requested {stations}")
        if cov.get("lineage", {}).get("gap_evidence_sha256s") != gap_hashes:
            errors.append("lineage gap evidence hashes mismatch")
        source_lineage = load_and_validate_source_lineage(
            gen, cov, raw_root, config, stations, errors)
        stream = validate_streaming_generic(
            gen, cov, config, stations, stations_tz, start_local_date,
            end_local_date, source_lineage, independent_gaps, errors)
        total = validate_shards(gen, cov, errors)
        if cov.get("counts", {}).get("total_rows") is not None:
            if total != cov["counts"]["total_rows"]:
                errors.append(f"manifest shard row sum {total} != recorded "
                              f"{cov['counts']['total_rows']}")
        if exact_equivalence and accepted_path is not None:
            validate_exact_equivalence(gen, cov, Path(accepted_path), errors,
                                       expected_total)

    if run_resume:
        _validate_resume(gen, cov, output, raw_root, cfg_path, errors,
                         start_local_date, end_local_date, stations)
    if run_clean_build or run_determinism:
        _validate_clean_builds(raw_root, cfg_path, errors, start_local_date,
                               end_local_date, stations, run_determinism)

    status = "PASS" if not errors else "FAIL"
    return {
        "schema_version": 6,
        "status": status,
        "generic_expected_families": stream.get("expected_families"),
        "stream_rows": stream.get("nrows"),
        "model_counts": stream.get("nper_model", {}),
        "gefs_cycles": stream.get("gefs_cycles"),
        "checks": {
            "lineage_bound": cov is not None,
            "generic_streaming_derivation_ran": True,
            "bounded_duplicate_detection_ran": True,
            "expected_cycle_completeness_ran": stream.get(
                "expected_cycle_coverage_checked", False),
            "exact_equivalence_ran": exact_equivalence,
        },
        "error_count": len(errors),
        "errors": errors,
    }


def _validate_resume(gen, cov, output, raw_root, cfg_path, errors,
                     start, end, stations):
    """Black-box resume must be a no-op: 0 payloads, 0 shards rewritten,
    0 payload bytes, nonzero verification bytes, hashes/mtimes unchanged."""
    if cov is None:
        errors.append("resume: no coverage to verify")
        return
    pre = {}
    for rel in cov.get("shards", {}):
        p = gen / "shards" / rel
        if p.is_file():
            pre[rel] = (raw_file_sha256(p), p.stat().st_mtime)
    cmd = [sys.executable, str(BUILDER), "--config", str(cfg_path),
           "--raw-root", str(raw_root), "--output", str(output),
           "--stations", ",".join(stations), "--start-local-date", start,
           "--end-local-date", end, "--resume"]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
    if proc.returncode != 0:
        errors.append(f"resume subprocess failed rc={proc.returncode}: "
                      f"{(proc.stderr or '')[-1500:]}")
        return
    # Resume now returns its verification report on stdout and does NOT persist
    # any rewrite into the immutable generation, so we read the report from the
    # subprocess output.
    report = None
    try:
        report = json.loads(proc.stdout)
    except Exception as e:
        errors.append(f"resume subprocess stdout unparseable: {e}")
        return
    rc = report.get("resume", {})
    if rc.get("noop") is not True:
        errors.append(f"resume not no-op: {rc}")
    if rc.get("artifacts_processed", -1) != 0:
        errors.append(f"resume processed {rc.get('artifacts_processed')}")
    if rc.get("shards_rewritten", -1) != 0:
        errors.append(f"resume rewrote {rc.get('shards_rewritten')} shards")
    if report.get("bytes_read_payload", -1) != 0:
        errors.append("resume payload bytes != 0")
    if report.get("bytes_verification", 0) <= 0:
        errors.append("resume verification(rehash) bytes must be nonzero")
    for rel, (h, m) in pre.items():
        p = gen / "shards" / rel
        if not p.is_file():
            errors.append(f"resume lost shard {rel}")
            continue
        if raw_file_sha256(p) != h:
            errors.append(f"resume changed shard bytes: {rel}")
        if p.stat().st_mtime != m:
            errors.append(f"resume changed shard mtime: {rel}")


def _validate_clean_builds(raw_root, cfg_path, errors, start, end, stations,
                           determinism):
    """Run two clean builds into temp dirs and assert identical shard hashes
    (determinism) when requested."""
    built = []  # (tag, cov)
    for tag in ("d1", "d2"):
        out = Path(tempfile.mkdtemp(prefix=f"v6_{tag}_"))
        try:
            cmd = [sys.executable, str(BUILDER), "--config", str(cfg_path),
                   "--raw-root", str(raw_root), "--output", str(out),
                   "--stations", ",".join(stations), "--start-local-date", start,
                   "--end-local-date", end]
            proc = subprocess.run(cmd, capture_output=True, text=True,
                                  timeout=1200)
            if proc.returncode != 0:
                errors.append(f"clean build {tag} failed rc={proc.returncode}: "
                              f"{(proc.stderr or '')[-1500:]}")
            else:
                _, covi, _ = _resolve_gen(out)
                if covi is None:
                    errors.append(f"clean build {tag} produced no generation")
                else:
                    built.append((tag, covi))
        finally:
            shutil.rmtree(out, ignore_errors=True)
    if determinism and len(built) == 2:
        h1 = {r: s["sha256"] for r, s in built[0][1]["shards"].items()}
        h2 = {r: s["sha256"] for r, s in built[1][1]["shards"].items()}
        if h1 != h2:
            errors.append("two clean builds produced different shard hashes")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Independent generic validator for forecast adapter V6")
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT))
    parser.add_argument("--raw-root", default=str(DEFAULT_RAW_ROOT))
    parser.add_argument("--config", default=str(CONFIG_PATH))
    parser.add_argument("--start-local-date", required=True)
    parser.add_argument("--end-local-date", required=True)
    parser.add_argument("--stations", default="KLAX")
    parser.add_argument("--exact-equivalence", action="store_true",
                        help="Enable the optional in-memory V4 regression")
    parser.add_argument("--accepted", default=str(ACCEPTED_CSV))
    parser.add_argument("--expected-total", type=int, default=None,
                        help="Expected total rows for the exact-equivalence "
                             "regression (default: none / derive from output)")
    parser.add_argument("--run-resume", action="store_true")
    parser.add_argument("--run-clean-build", action="store_true")
    parser.add_argument("--run-determinism", action="store_true")
    args = parser.parse_args(argv)

    result = validate_generic(
        Path(args.output), Path(args.raw_root), Path(args.config),
        args.start_local_date, args.end_local_date,
        args.stations.split(","),
        exact_equivalence=args.exact_equivalence,
        accepted_path=args.accepted,
        expected_total=args.expected_total,
        run_resume=args.run_resume,
        run_clean_build=args.run_clean_build,
        run_determinism=args.run_determinism,
    )
    print(json.dumps(result, indent=2))
    sys.exit(0 if result["status"] == "PASS" else 1)


if __name__ == "__main__":
    main()
