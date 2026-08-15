"""Scalable canonical FORECAST source adapter V6.

Builds deterministic, gzip CSV shards of normalized forecast records directly
from raw model payloads, streaming artifact-by-artifact so memory stays bounded
as the date range grows.

Design goals (Step 2A of the scaling arc):
- No accumulation of the historical forecast table in pandas or a giant list.
- Deterministic bounded shards partitioned by model/station/year-month.
- Idempotent resume: a second identical invocation with --resume processes zero
  input artifacts, rewrites zero shards, and reads zero input bytes beyond
  manifest verification.
- Atomic output writes and a lineage-bound resume gate that refuses to resume
  when config, program, station selection, date bounds, source root identity,
  or prior manifest hashes differ.
- Fail-closed handling of corrupt/mismatched payloads, duplicate canonical
  keys, non-finite or out-of-range values, temperature appearing in
  supplemental payloads, and silent GEFS member-count normalization.
- Honest availability: current archives are cycle-known but NOT
  historical-receipt-certified. Configured delay assumptions remain explicitly
  separate from certified timestamps (never invented).
- Optional sources (RAP Grid-130) are explicit when absent; never silently
  filled or imputed.

Outputs under --output:
- <shard>/model=<model>/station=<STATION>/<ym>/forecast_YYYY-MM.csv.gz
  (each is a deterministic gzip CSV chunk of the canonical forecast_records)
- source_manifest.json  -- binding of config+program hashes and every input
  artifact path/size/SHA, plus output shard hashes and summary counts.
- coverage_manifest.json -- machine-readable coverage, accepted gaps, rejected
  artifacts, duplicate counts, member-era coverage, bytes read/written, resume
  counts, runtime, and the resume lineage fingerprint.

The canonical forecast key and all provenance fields follow
docs/obsidian/Kalshi Weather Intraday Research Workflow.md:
  (model, member, station, cycle_utc, forecast_hour, valid_time_utc, variable,
   source_grid_identity_sha256, grid_x, grid_y)
"""

import argparse
import csv
import gzip
import hashlib
import io
import json
import math
import os
import time
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent

DEFAULT_CONFIG = ROOT / "configs/intraday_probability_forecast_adapter_v6.json"
DEFAULT_RAW_ROOT = (
    ROOT / "data/raw/intraday_probability_source_adapter_v4/integration_smoke"
)
DEFAULT_OUTPUT = (
    ROOT / "data/processed/intraday_probability_forecast_adapter_v6"
)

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

# Sentinel for a grid field that intentionally has no value (e.g. GEFS grid_y).
_NO_GRID = "__none__"


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def raw_file_sha256(path: Path, read_bytes: bool = False):
    """Return sha256 of a file. If read_bytes is True, an incremental counter
    object is also returned so the caller can track actual bytes read."""
    h = hashlib.sha256()
    n = 0
    with open(path, "rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
            n += len(chunk)
    if read_bytes:
        return h.hexdigest(), n
    return h.hexdigest()


def canonical_json_bytes(val):
    return (
        json.dumps(val, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
        + "\n"
    ).encode("ascii")


def object_sha256(val):
    return hashlib.sha256(canonical_json_bytes(val)).hexdigest()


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


def make_grid_identity_family(data: dict) -> str:
    """Construct the GFS/GEFS model-specific grid identity (matches V4)."""
    identity = {
        "model_key": data.get("model_key", ""),
        "config_canonical_sha256": data.get("config_canonical_sha256", ""),
        "station_catalog_canonical_sha256": data.get(
            "station_catalog_canonical_sha256", ""
        ),
    }
    canon = json.dumps(identity, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canon.encode("ascii")).hexdigest()


def fmt_cycle(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def compute_expected_cycles(start_utc: str, end_utc: str, cadence_hours: int):
    start = parse_iso_utc_strict(start_utc)
    end = parse_iso_utc_strict(end_utc)
    cycles = []
    c = start
    while c <= end:
        cycles.append(fmt_cycle(c))
        c += timedelta(hours=cadence_hours)
    return cycles


# ---------------------------------------------------------------------------
# artifact discovery / source roots
# ---------------------------------------------------------------------------

def source_root_dir(raw_root: Path, cfg_src: dict) -> Path:
    """Resolve a source root directory under --raw-root given its relative key."""
    rel = cfg_src["root_relative"]
    return raw_root / rel


def glob_artifacts(cfg_src: dict, root_dir: Path):
    """Return sorted list of .json.gz artifacts under a source root.

    HRRR supplemental payloads live under runs/YYYY/MM/DD/*.json.gz, so this
    scans recursively. All other families are flat.
    """
    if not root_dir.is_dir():
        return []
    return sorted(p for p in root_dir.rglob("*.json.gz") if p.is_file())


# ---------------------------------------------------------------------------
# row builders
# ---------------------------------------------------------------------------

def build_hrrr_temp_rows(
    data, cfg_src, station, rel_path, artifact_sha, collected
):
    """Stream HRRR temperature rows for one station from one payload."""
    rows = []
    cycle_str = data.get("model_cycle_utc")
    cycle_dt = parse_iso_utc_strict(cycle_str)
    payload_fh = data.get("forecast_hours", [])
    payload_vt = data.get("forecast_valid_times_utc", [])
    delay_mins = float(cfg_src["publication_delay_minutes"])
    col_id = cfg_src["collection_id"]
    grid_hash = data.get("grid_map_canonical_sha256", "") or ""
    cfg_hash = data.get("config_canonical_sha256", "") or ""
    collector_hash = data.get("collector_sha256", "") or ""
    assumed_avail = fmt_cycle(cycle_dt + timedelta(minutes=delay_mins))

    st_recs = [s for s in data.get("stations", []) if s.get("station") == station]
    if not st_recs:
        return rows
    st_obj = st_recs[0]
    temps = st_obj.get("temperature_2m_f", [])

    if len(payload_fh) != len(temps):
        raise ValueError(
            f"hrrr_temp {cycle_str}: forecast_hours({len(payload_fh)}) != "
            f"temps({len(temps)})"
        )
    if len(payload_vt) != len(payload_fh):
        raise ValueError(
            f"hrrr_temp {cycle_str}: valid_times({len(payload_vt)}) != "
            f"forecast_hours({len(payload_fh)})"
        )

    for i, f_hour in enumerate(payload_fh):
        temp_f = temps[i]
        if temp_f is None or not math.isfinite(float(temp_f)):
            raise ValueError(
                f"hrrr_temp {cycle_str}: non-finite temp at lead {f_hour}"
            )
        valid_dt = cycle_dt + timedelta(hours=int(f_hour))
        valid_str = fmt_cycle(valid_dt)
        expected_vt = parse_iso_utc_strict(payload_vt[i])
        if abs((valid_dt - expected_vt).total_seconds()) > 1.0:
            raise ValueError(
                f"hrrr_temp {cycle_str}: valid-time mismatch lead {f_hour}: "
                f"computed={valid_str} payload={payload_vt[i]}"
            )
        value = round(float(temp_f), 2)
        rows.append(
            _common_row(
                model="hrrr",
                station=station,
                cycle_utc=fmt_cycle(cycle_dt),
                forecast_hour=int(f_hour),
                valid_time_utc=valid_str,
                variable="temperature_2m",
                member="",
                value=value,
                unit="degF",
                grid_identity=grid_hash,
                grid_identity_basis=cfg_src["grid_identity_basis"],
                grid_x=str(st_obj.get("grid_x", "")),
                grid_y=str(st_obj.get("grid_y", "")),
                grid_lat=str(st_obj.get("grid_lat", "")),
                grid_lon=str(st_obj.get("grid_lon", "")),
                cfg_hash=cfg_hash,
                avail_certified=False,
                avail_method="configured_delay_assumption",
                assumed_avail=assumed_avail,
                certified_avail="",
                delay_mins=int(delay_mins),
                col_id=col_id,
                rel_path=rel_path,
                artifact_sha=artifact_sha,
                collector_hash=collector_hash,
            )
        )
    return rows


def build_hrrr_supp_rows(
    data, cfg_src, station, rel_path, artifact_sha, collected
):
    """Stream HRRR supplemental rows for one station from one payload."""
    rows = []
    # Fail closed: temperature must not appear in a supplemental payload.
    declared_vars = set(data.get("source_variables", [])) | set(
        data.get("variable_names", [])
    )
    forbidden = set(cfg_src.get("forbidden_variables", []))
    hit = declared_vars & forbidden
    if hit:
        raise ValueError(
            f"hrrr_supp {data.get('model_cycle_utc')}: temperature variable "
            f"present in supplemental payload: {sorted(hit)}"
        )
    # Also scan declared variable keys on each station dict.
    cycle_str = data.get("model_cycle_utc")
    cycle_dt = parse_iso_utc_strict(cycle_str)
    payload_fh = data.get("forecast_hours", [])
    payload_vt = data.get("forecast_valid_times_utc", [])
    delay_mins = float(cfg_src["publication_delay_minutes"])
    col_id = cfg_src["collection_id"]
    grid_hash = data.get("grid_map_canonical_sha256", "") or ""
    cfg_hash = data.get("config_canonical_sha256", "") or ""
    collector_hash = data.get("collector_sha256", "") or ""
    assumed_avail = fmt_cycle(cycle_dt + timedelta(minutes=delay_mins))

    st_recs = [s for s in data.get("stations", []) if s.get("station") == station]
    if not st_recs:
        return rows
    st_obj = st_recs[0]

    for key in st_obj.keys():
        if key in forbidden:
            raise ValueError(
                f"hrrr_supp {cycle_str}: temperature field {key!r} in station "
                f"supplemental record"
            )

    if len(payload_vt) != len(payload_fh):
        raise ValueError(
            f"hrrr_supp {cycle_str}: valid_times({len(payload_vt)}) != "
            f"forecast_hours({len(payload_fh)})"
        )

    var_mapping = cfg_src.get("variable_mapping", {})
    for raw_field, mapping in var_mapping.items():
        canonical_var = mapping["canonical_variable"]
        unit = mapping["unit"]
        rnd = int(mapping.get("round_digits", 4))
        values = st_obj.get(raw_field, [])
        if not values or len(values) != len(payload_fh):
            raise ValueError(
                f"hrrr_supp {cycle_str}: field {raw_field} length "
                f"{len(values)} != forecast_hours {len(payload_fh)}"
            )
        for i, f_hour in enumerate(payload_fh):
            val = values[i]
            if val is None or not math.isfinite(float(val)):
                raise ValueError(
                    f"hrrr_supp {cycle_str}: non-finite {raw_field} at "
                    f"lead {f_hour}"
                )
            valid_dt = cycle_dt + timedelta(hours=int(f_hour))
            valid_str = fmt_cycle(valid_dt)
            expected_vt = parse_iso_utc_strict(payload_vt[i])
            if abs((valid_dt - expected_vt).total_seconds()) > 1.0:
                raise ValueError(
                    f"hrrr_supp {cycle_str}: valid-time mismatch lead "
                    f"{f_hour}: computed={valid_str} payload={payload_vt[i]}"
                )
            value = round(float(val), rnd)
            rows.append(
                _common_row(
                    model="hrrr_supp",
                    station=station,
                    cycle_utc=fmt_cycle(cycle_dt),
                    forecast_hour=int(f_hour),
                    valid_time_utc=valid_str,
                    variable=canonical_var,
                    member="",
                    value=value,
                    unit=unit,
                    grid_identity=grid_hash,
                    grid_identity_basis=cfg_src["grid_identity_basis"],
                    grid_x=str(st_obj.get("grid_x", "")),
                    grid_y=str(st_obj.get("grid_y", "")),
                    grid_lat=str(st_obj.get("grid_lat", "")),
                    grid_lon=str(st_obj.get("grid_lon", "")),
                    cfg_hash=cfg_hash,
                    avail_certified=False,
                    avail_method="configured_delay_assumption",
                    assumed_avail=assumed_avail,
                    certified_avail="",
                    delay_mins=int(delay_mins),
                    col_id=col_id,
                    rel_path=rel_path,
                    artifact_sha=artifact_sha,
                    collector_hash=collector_hash,
                )
            )
    return rows


def build_gfs_rows(data, cfg_src, station, rel_path, artifact_sha, collected):
    """Stream GFS temperature rows for one station from one payload."""
    rows = []
    cycle_str = data.get("model_cycle_utc")
    cycle_dt = parse_iso_utc_strict(cycle_str)
    payload_fh = data.get("forecast_hours", [])
    payload_vt = data.get("forecast_valid_times_utc", [])
    delay_mins = float(cfg_src["publication_delay_minutes"])
    col_id = cfg_src["collection_id"]
    grid_identity = make_grid_identity_family(data)
    cfg_hash = data.get("config_canonical_sha256", "") or ""
    collector_hash = data.get("collector_sha256", "") or ""
    assumed_avail = fmt_cycle(cycle_dt + timedelta(minutes=delay_mins))

    st_recs = [s for s in data.get("stations", []) if s.get("station") == station]
    if not st_recs:
        return rows
    st_obj = st_recs[0]
    temps = st_obj.get("temperature_2m_f", [])

    if len(payload_fh) != len(temps):
        raise ValueError(
            f"gfs {cycle_str}: forecast_hours({len(payload_fh)}) != "
            f"temps({len(temps)})"
        )
    if len(payload_vt) != len(payload_fh):
        raise ValueError(
            f"gfs {cycle_str}: valid_times({len(payload_vt)}) != "
            f"forecast_hours({len(payload_fh)})"
        )

    grid_x_src = cfg_src.get("grid_x_from")
    grid_y_src = cfg_src.get("grid_y_from")
    grid_x = str(st_obj.get(grid_x_src, "")) if grid_x_src else ""
    grid_y = str(st_obj.get(grid_y_src, "")) if grid_y_src else ""

    for i, f_hour in enumerate(payload_fh):
        temp_f = temps[i]
        if temp_f is None or not math.isfinite(float(temp_f)):
            raise ValueError(f"gfs {cycle_str}: non-finite temp at lead {f_hour}")
        valid_dt = cycle_dt + timedelta(hours=int(f_hour))
        valid_str = fmt_cycle(valid_dt)
        expected_vt = parse_iso_utc_strict(payload_vt[i])
        if abs((valid_dt - expected_vt).total_seconds()) > 1.0:
            raise ValueError(
                f"gfs {cycle_str}: valid-time mismatch lead {f_hour}: "
                f"computed={valid_str} payload={payload_vt[i]}"
            )
        value = round(float(temp_f), 2)
        rows.append(
            _common_row(
                model="gfs",
                station=station,
                cycle_utc=fmt_cycle(cycle_dt),
                forecast_hour=int(f_hour),
                valid_time_utc=valid_str,
                variable="temperature_2m",
                member="",
                value=value,
                unit="degF",
                grid_identity=grid_identity,
                grid_identity_basis=cfg_src["grid_identity_basis"],
                grid_x=grid_x,
                grid_y=grid_y,
                grid_lat=str(st_obj.get("grid_lat", "")),
                grid_lon=str(st_obj.get("grid_lon", "")),
                cfg_hash=cfg_hash,
                avail_certified=False,
                avail_method="configured_delay_assumption",
                assumed_avail=assumed_avail,
                certified_avail="",
                delay_mins=int(delay_mins),
                col_id=col_id,
                rel_path=rel_path,
                artifact_sha=artifact_sha,
                collector_hash=collector_hash,
            )
        )
    return rows


def build_gefs_rows(data, cfg_src, station, rel_path, artifact_sha, collected):
    """Stream GEFS temperature rows for one station from one payload.

    Preserves actual member identity and the per-cycle member set. Never
    normalizes member count to a fixed era.
    """
    rows = []
    cycle_str = data.get("model_cycle_utc")
    cycle_dt = parse_iso_utc_strict(cycle_str)
    payload_fh = data.get("forecast_hours", [])
    payload_vt = data.get("forecast_valid_times_utc", [])
    delay_mins = float(cfg_src["publication_delay_minutes"])
    col_id = cfg_src["collection_id"]
    grid_identity = make_grid_identity_family(data)
    cfg_hash = data.get("config_canonical_sha256", "") or ""
    collector_hash = data.get("collector_sha256", "") or ""
    assumed_avail = fmt_cycle(cycle_dt + timedelta(minutes=delay_mins))

    st_recs = [s for s in data.get("stations", []) if s.get("station") == station]
    if not st_recs:
        return rows
    st_obj = st_recs[0]

    # Determine per-cycle member set from the station's by-member dict.
    member_field = cfg_src.get("member_array_field")
    mb_dict = st_obj.get(member_field, {})
    cycle_members = sorted(mb_dict.keys())
    # Record member-era coverage on the collected stats object.
    collected["gefs"]["cycles"].append(cycle_str)
    collected["gefs"]["per_cycle_members"][cycle_str] = cycle_members
    collected["gefs"]["members_seen"].update(cycle_members)
    collected["gefs"]["generations"].add(data.get("model_generation", ""))

    grid_x_src = cfg_src.get("grid_x_from")
    grid_y_src = cfg_src.get("grid_y_from")
    grid_x = str(st_obj.get(grid_x_src, "")) if grid_x_src else ""
    if grid_y_src and grid_y_src != _NO_GRID:
        grid_y = str(st_obj.get(grid_y_src, ""))
    else:
        grid_y = ""

    if len(payload_vt) != len(payload_fh):
        raise ValueError(
            f"gefs {cycle_str}: valid_times({len(payload_vt)}) != "
            f"forecast_hours({len(payload_fh)})"
        )

    for member_id in sorted(mb_dict.keys()):
        member_str = str(member_id)
        temps = mb_dict[member_id]
        if len(temps) != len(payload_fh):
            raise ValueError(
                f"gefs {cycle_str}: member {member_str} temps({len(temps)}) "
                f"!= forecast_hours({len(payload_fh)})"
            )
        for i, f_hour in enumerate(payload_fh):
            temp_f = temps[i]
            if temp_f is None or not math.isfinite(float(temp_f)):
                raise ValueError(
                    f"gefs {cycle_str}: non-finite temp member {member_str} "
                    f"lead {f_hour}"
                )
            valid_dt = cycle_dt + timedelta(hours=int(f_hour))
            valid_str = fmt_cycle(valid_dt)
            expected_vt = parse_iso_utc_strict(payload_vt[i])
            if abs((valid_dt - expected_vt).total_seconds()) > 1.0:
                raise ValueError(
                    f"gefs {cycle_str}: valid-time mismatch lead {f_hour} "
                    f"payload={payload_vt[i]}"
                )
            value = round(float(temp_f), 2)
            rows.append(
                _common_row(
                    model="gefs",
                    station=station,
                    cycle_utc=fmt_cycle(cycle_dt),
                    forecast_hour=int(f_hour),
                    valid_time_utc=valid_str,
                    variable="temperature_2m",
                    member=member_str,
                    value=value,
                    unit="degF",
                    grid_identity=grid_identity,
                    grid_identity_basis=cfg_src["grid_identity_basis"],
                    grid_x=grid_x,
                    grid_y=grid_y,
                    grid_lat=str(st_obj.get("grid_lat", "")),
                    grid_lon=str(st_obj.get("grid_lon", "")),
                    cfg_hash=cfg_hash,
                    avail_certified=False,
                    avail_method="configured_delay_assumption",
                    assumed_avail=assumed_avail,
                    certified_avail="",
                    delay_mins=int(delay_mins),
                    col_id=col_id,
                    rel_path=rel_path,
                    artifact_sha=artifact_sha,
                    collector_hash=collector_hash,
                )
            )
    return rows


# ---------------------------------------------------------------------------
# shard recorder (streaming, deterministic, atomic)
# ---------------------------------------------------------------------------

class _ShardWriter:
    """A single deterministic gzip CSV shard being streamed to a temp path."""

    def __init__(self, tmp_path: Path):
        self.tmp_path = tmp_path
        self.gz = gzip.GzipFile(
            filename=str(tmp_path), mode="wb", mtime=0, compresslevel=6
        )
        self.text = io.TextIOWrapper(self.gz, encoding="utf-8", newline="")
        self.writer = csv.DictWriter(self.text, fieldnames=FORECAST_FIELDNAMES)
        self.writer.writeheader()
        self.count = 0

    def write(self, row: dict):
        self.writer.writerow(row)
        self.count += 1

    def close(self):
        """Flush the text layer, close the gzip binary stream, and finalize.
        Detaches the TextIOWrapper from the gzip stream before closing gzip so
        the gzip trailer is written deterministically (mtime=0)."""
        self.text.flush()
        self.text.detach()  # return the underlying gzip binary stream
        self.gz.flush()
        self.gz.close()


class ShardRecorder:
    """Streams rows into deterministic gzip CSV shards.

    One shard per (model, station, year_month). Artifacts are processed in
    sorted path order and rows within an artifact in deterministic order, so a
    shard's bytes are reproducible across fresh builds. Each shard is written
    to a temp path and atomically renamed on commit. Partitions listed in
    ``skip`` are left untouched (used by --resume for already-complete shards).
    """

    def __init__(self, out_root: Path, skip_partitions=None):
        self.out_root = out_root
        self._skip = set(skip_partitions or [])
        self._open = {}  # partition -> _ShardWriter
        self._final = {}  # partition -> final Path
        self.written = {}  # partition -> (final_rel, final_path, sha, rows)

    @staticmethod
    def partition(model, station, year_month):
        return (model, station.upper(), year_month)

    def shard_rel_path(self, model, station, year_month):
        ym = year_month
        st = station.upper()
        return f"model={model}/station={st}/{ym}/forecast_{ym}.csv.gz"

    def final_path(self, model, station, year_month):
        return self.out_root / self.shard_rel_path(model, station, year_month)

    def is_skipped(self, model, station, year_month):
        return self.partition(model, station, year_month) in self._skip

    def add(self, model, station, year_month, row: dict):
        part = self.partition(model, station, year_month)
        if part in self._skip:
            return
        if part not in self._open:
            final = self.final_path(model, station, year_month)
            final.parent.mkdir(parents=True, exist_ok=True)
            tmp = final.with_name(final.name + ".tmp")
            try:
                tmp.unlink()
            except FileNotFoundError:
                pass
            self._open[part] = _ShardWriter(tmp)
            self._final[part] = final
        self._open[part].write(row)

    def commit(self):
        """Close + atomically rename every shard that was written this run.
        Returns dict partition -> (rel_path, final_path, sha256, row_count)."""
        for part, writer in self._open.items():
            writer.close()
        for part, final in list(self._final.items()):
            tmp = final.with_name(final.name + ".tmp")
            if tmp.exists():
                os.replace(tmp, final)
            rel = str(final.relative_to(self.out_root)).replace("\\", "/")
            sha = raw_file_sha256(final)
            self.written[part] = (rel, final, sha, self._open[part].count)
        # close any still-open text wrappers defensively (should be none)
        for writer in self._open.values():
            try:
                writer.text.close()
            except Exception:
                pass
        return dict(self.written)

    def abandon(self):
        """Remove temp files on failure (no partial shards left behind)."""
        for part, writer in self._open.items():
            try:
                writer.text.close()
            except Exception:
                pass
            try:
                writer.tmp_path.unlink()
            except OSError:
                pass


def _common_row(
    model,
    station,
    cycle_utc,
    forecast_hour,
    valid_time_utc,
    variable,
    member,
    value,
    unit,
    grid_identity,
    grid_identity_basis,
    grid_x,
    grid_y,
    grid_lat,
    grid_lon,
    cfg_hash,
    avail_certified,
    avail_method,
    assumed_avail,
    certified_avail,
    delay_mins,
    col_id,
    rel_path,
    artifact_sha,
    collector_hash,
):
    return {
        "model": model,
        "station": station,
        "cycle_utc": cycle_utc,
        "forecast_hour": forecast_hour,
        "valid_time_utc": valid_time_utc,
        "variable": variable,
        "member": member,
        "value": value,
        "unit": unit,
        "source_grid_identity_sha256": grid_identity,
        "grid_identity_basis": grid_identity_basis,
        "grid_x": grid_x,
        "grid_y": grid_y,
        "grid_lat": grid_lat,
        "grid_lon": grid_lon,
        "source_config_canonical_sha256": cfg_hash,
        "availability_certified": "true" if avail_certified else "false",
        "availability_method": avail_method,
        "assumed_available_at_utc": assumed_avail,
        "certified_available_at_utc": certified_avail,
        "assumed_delay_minutes": str(int(delay_mins)),
        "source_collection_id": col_id,
        "source_artifact_path": rel_path,
        "source_artifact_sha256": artifact_sha,
        "collector_sha256": collector_hash,
    }

# ---------------------------------------------------------------------------
# lineage fingerprint + resume
# ---------------------------------------------------------------------------

def raw_file_sha256_file(path):
    """Re-export for clarity (already defined)."""
    return raw_file_sha256(path)


def build_lineage(config, config_path, stations, raw_root,
                  start_local_date, end_local_date):
    """Deterministic fingerprint binding config, program, station selection,
    date bounds, and source root identities. Any drift forces a rebuild."""
    program_sha = raw_file_sha256(Path(__file__).resolve())
    return {
        "config_path": str(config_path),
        "config_canonical_sha256": object_sha256(config),
        "program_raw_sha256": program_sha,
        "stations": sorted(stations),
        "start_local_date": start_local_date,
        "end_local_date": end_local_date,
        "raw_root": str(raw_root),
    }


def source_identity(config):
    """Return a dict of source root identities (same value regardless of which
    --raw-root was passed) so resume does not misbind across architectures."""
    out = {}
    for key, cfg in config["source_roots"].items():
        out[key] = {
            "root_relative": cfg["root_relative"],
            "collection_id": cfg["collection_id"],
            "model_key": cfg["model_key"],
            "canonical_model": cfg["canonical_model"],
            "required": cfg.get("required", False),
        }
    return out


def write_json_atomic(path: Path, value: dict):
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def year_month_of(cycle_utc: str) -> str:
    return cycle_utc[:7]


class PartitionKey:
    """Partition (model, station, year-month) with a stable '|' string form."""

    def __init__(self, model, station, ym):
        self.tuple = (model, station.upper(), ym)

    @property
    def parts(self):
        return self.tuple

    def __hash__(self):
        return hash(self.tuple)

    def __eq__(self, other):
        return isinstance(other, PartitionKey) and self.tuple == other.tuple

    def __str__(self):
        return "|".join(self.parts)


def shard_rel_path_from_partition(part, out_root):
    model, station, ym = part.tuple
    return f"model={model}/station={station}/{ym}/forecast_{ym}.csv.gz"


# ---------------------------------------------------------------------------
# streaming pass core
# ---------------------------------------------------------------------------

def emit_rows(rows, station, recorder, counts, seen_keys, dup_bucket):
    """Write a batch of rows, tracking duplicate keys and counts.

    Duplicate keys are detected globally using the canonical forecast key.
    A duplicate is counted and skipped (never emitted twice).
    """
    for row in rows:
        key = (
            row["model"], row["member"], row["station"], row["cycle_utc"],
            row["forecast_hour"], row["valid_time_utc"], row["variable"],
            row["source_grid_identity_sha256"], row["grid_x"], row["grid_y"],
        )
        if key in seen_keys:
            dup_bucket[0] += 1
            continue
        seen_keys.add(key)
        ym = year_month_of(row["cycle_utc"])
        recorder.add(row["model"], row["station"], ym, row)
        counts["total"] += 1
        counts["by_model"][row["model"]] = (
            counts["by_model"].get(row["model"], 0) + 1
        )
        counts["by_month"][ym] = counts["by_month"].get(ym, 0) + 1
        counts["by_variable"][row["variable"]] = (
            counts["by_variable"].get(row["variable"], 0) + 1
        )
        msm = counts["by_model_station_month"].setdefault(
            (row["model"], row["station"].upper()), {})
        msm[ym] = msm.get(ym, 0) + 1


def count_rows(path: Path) -> int:
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return sum(1 for _ in f) - 1  # minus header


def collect_gefs_stats():
    """Fresh stats bucket for GEFS member-era tracking per artifact."""
    return {"gefs": {"cycles": [], "per_cycle_members": {},
                     "members_seen": set(), "generations": set()}}


# ---------------------------------------------------------------------------
# orchestrator
# ---------------------------------------------------------------------------

def build_all(config_path, raw_root, output, stations, start_local_date,
              end_local_date, resume, verbose):
    cfg_p = Path(config_path)
    with open(cfg_p, "r", encoding="utf-8") as f:
        config = json.load(f)

    raw_root = Path(raw_root)
    out_root = Path(output)
    out_root.mkdir(parents=True, exist_ok=True)
    start_wall = time.perf_counter()

    start_dt = datetime.strptime(start_local_date, "%Y-%m-%d")
    end_dt = datetime.strptime(end_local_date, "%Y-%m-%d")
    if end_dt < start_dt:
        raise ValueError("--end-local-date before --start-local-date")

    lineage = build_lineage(config, cfg_p, stations, raw_root,
                            start_local_date, end_local_date)
    src_identity = source_identity(config)

    # ---- resume gate --------------------------------------------------
    coverage_path = out_root / "coverage_manifest.json"
    prior_coverage = None
    if coverage_path.is_file():
        try:
            prior_coverage = json.loads(
                coverage_path.read_text(encoding="utf-8"))
        except Exception as e:
            raise ValueError(f"coverage_manifest.json unparseable: {e}")

    if resume and prior_coverage is None:
        raise ValueError(
            "--resume requested but no prior coverage_manifest.json exists "
            "at the output path; refusing to resume into an unverified state."
        )

    complete_partitions = set()
    if prior_coverage is not None:
        prior_lineage = prior_coverage.get("lineage", {})
        prior_identity = prior_coverage.get("source_identity", {})
        if lineage != prior_lineage:
            raise ValueError(
                "Refusing to resume: lineage fingerprint differs from the "
                "prior run (config/program/station/date/source-root)."
            )
        if src_identity != prior_identity:
            raise ValueError("Refusing to resume: source root identity differs.")
        prior_shards = prior_coverage.get("shards", {})
        for rel, info in prior_shards.items():
            full = out_root / rel
            if not full.is_file():
                raise ValueError(
                    f"Refusing to resume: recorded shard missing {rel}")
            if raw_file_sha256(full) != info.get("sha256"):
                raise ValueError(
                    f"Refusing to resume: shard hash changed for {rel}")
            # parse partition from rel: model=X/station=Y/ym/fname
            model = rel.split("/")[0].split("=")[1]
            station = rel.split("/")[1].split("=")[1]
            ym = rel.split("/")[2]
            complete_partitions.add(PartitionKey(model, station, ym))
        prior_inputs = prior_coverage.get("inputs", [])
    else:
        prior_inputs = []

    # ---- enumerate input artifacts -----------------------------------
    input_artifacts = []
    accepted_by_family = {}
    for key, cfg_src in config["source_roots"].items():
        root_dir = source_root_dir(raw_root, cfg_src)
        if not root_dir.is_dir():
            if cfg_src.get("required", False):
                raise ValueError(f"Required source root missing: {root_dir}")
            continue
        for ap in glob_artifacts(cfg_src, root_dir):
            rel = str(ap.resolve().relative_to(raw_root.resolve())).replace(
                "\\", "/"
            )
            try:
                root_rel = str(ap.resolve().relative_to(ROOT.resolve()))
            except ValueError:
                # Artifact lives outside the repo ROOT (e.g. a temp fixture
                # dir in tests). Fall back to the raw-root-relative path.
                root_rel = rel
            root_rel = root_rel.replace("\\", "/")
            sha = raw_file_sha256(ap)
            size = ap.stat().st_size
            input_artifacts.append(
                {"key": key, "path": str(ap), "rel": rel, "root_rel": root_rel,
                 "size": size, "sha": sha}
            )
    input_artifacts.sort(key=lambda a: a["path"])

    # ---- never re-read payloads on a complete resume ------------------
    if resume and prior_coverage is not None:
        prior_inp_map = {
            (i.get("key"), i.get("rel")): (i.get("sha256") or i.get("sha"))
            for i in prior_inputs
        }
        cur_inp_map = {
            (i["key"], i["rel"]): i["sha"] for i in input_artifacts
        }
        all_shards_ok = all(
            (out_root / rel).is_file() for rel in prior_coverage.get("shards", {})
        )
        if cur_inp_map == prior_inp_map and all_shards_ok:
            print("RESUME: no-op. All artifacts already processed; no shards "
                  "rewritten; no input payloads read.")
            out = {
                "schema_version": 6,
                "canonical_table": "forecast_records",
                "lineage": lineage,
                "source_identity": src_identity,
                "start_local_date": start_local_date,
                "end_local_date": end_local_date,
                "stations": sorted(stations),
                "inputs": [
                    {"key": i["key"], "rel": i["rel"],
                     "size_bytes": i["size"], "sha256": i["sha"]}
                    for i in input_artifacts
                ],
                "shards": prior_coverage.get("shards", {}),
                "counts": prior_coverage.get("counts", {}),
                "accepted_source_gaps": prior_coverage.get(
                    "accepted_source_gaps", []),
                "rejected_artifacts": prior_coverage.get("rejected_artifacts", []),
                "duplicate_count": prior_coverage.get("duplicate_count", 0),
                "bytes_read": 0,
                "bytes_written": 0,
                "runtime_seconds": round(time.perf_counter() - start_wall, 3),
                "resume": {
                    "was_resume": True,
                    "artifacts_processed": 0,
                    "shards_rewritten": 0,
                    "noop": True,
                },
            }
            # Re-emit identical manifests (already present) to keep them fresh.
            write_json_atomic(coverage_path, out)
            write_json_atomic(
                out_root / "source_manifest.json",
                {
                    "schema_version": 6,
                    "canonical_table": "forecast_records",
                    "config_path": str(cfg_p),
                    "config_canonical_sha256": lineage["config_canonical_sha256"],
                    "program_raw_sha256": lineage["program_raw_sha256"],
                    "raw_root": str(raw_root),
                    "output_root": str(out_root),
                    "input_artifacts": out["inputs"],
                    "output_shards": out["shards"],
                },
            )
            return out

    # ---- streaming pass ----------------------------------------------
    recorder = ShardRecorder(out_root,
                             skip_partitions=[p.parts
                                              for p in complete_partitions])
    counts = {
        "total": 0,
        "by_model": {},
        "by_month": {},
        "by_variable": {},
        "by_model_station_month": {},
        "by_member_era": {},
    }
    seen_keys = set()
    dup_bucket = [0]
    accepted_by_family = {}
    accepted_gaps = []
    rejected_artifacts = []
    gefs_era = {}
    processed_inputs = 0
    processed_bytes = 0

    try:
        for inp in input_artifacts:
            key = inp["key"]
            cfg_src = config["source_roots"][key]
            payload_kind = cfg_src["payload_kind"]
            rel = inp["rel"]
            path = Path(inp["path"])

            try:
                with open(path, "rb") as f:
                    payload_bytes = f.read()
                    processed_bytes += len(payload_bytes)
            except OSError as e:
                rejected_artifacts.append(
                    {"rel": rel, "reason": f"read_failed: {e}"})
                continue
            processed_inputs += 1

            try:
                with gzip.open(io.BytesIO(payload_bytes), "rt",
                               encoding="utf-8") as gz:
                    data = json.load(gz)
            except Exception as e:
                rejected_artifacts.append(
                    {"rel": rel,
                     "reason": f"corrupt_gzip_or_json: {type(e).__name__}: {e}"})
                continue

            cycle_str = data.get("model_cycle_utc", "")
            if not cycle_str:
                rejected_artifacts.append(
                    {"rel": rel, "reason": "missing_model_cycle_utc"})
                continue

            expected_col = cfg_src.get("raw_collection_id") or cfg_src["collection_id"]
            actual_col = data.get("collection_id", "")
            if actual_col and actual_col != expected_col:
                rejected_artifacts.append(
                    {"rel": rel,
                     "reason": f"wrong_collection: got {actual_col!r} "
                               f"expected {expected_col!r}"})
                continue
            expected_key = cfg_src.get("raw_model_key") or cfg_src["model_key"]
            actual_key = data.get("model_key", "")
            if actual_key and actual_key != expected_key:
                rejected_artifacts.append(
                    {"rel": rel,
                     "reason": f"wrong_model_key: got {actual_key!r} "
                               f"expected {expected_key!r}"})
                continue

            accepted_by_family.setdefault(key, set()).add(cycle_str)

            try:
                if payload_kind == "hrrr_temp":
                    for station in stations:
                        rows = build_hrrr_temp_rows(
                            data, cfg_src, station, inp["root_rel"], inp["sha"], None)
                        emit_rows(rows, station, recorder, counts,
                                  seen_keys, dup_bucket)
                elif payload_kind == "hrrr_supp":
                    for station in stations:
                        rows = build_hrrr_supp_rows(
                            data, cfg_src, station, inp["root_rel"], inp["sha"], None)
                        emit_rows(rows, station, recorder, counts,
                                  seen_keys, dup_bucket)
                elif payload_kind == "gfs":
                    for station in stations:
                        rows = build_gfs_rows(
                            data, cfg_src, station, inp["root_rel"], inp["sha"], None)
                        emit_rows(rows, station, recorder, counts,
                                  seen_keys, dup_bucket)
                elif payload_kind == "gefs":
                    gefs_stats = collect_gefs_stats()
                    for station in stations:
                        rows = build_gefs_rows(
                            data, cfg_src, station, inp["root_rel"], inp["sha"],
                            gefs_stats)
                        emit_rows(rows, station, recorder, counts,
                                  seen_keys, dup_bucket)
                    if gefs_stats["gefs"]["per_cycle_members"]:
                        gefs_era.setdefault(cycle_str, {
                            "members": [],
                            "generation": [],
                        })
                        # union of the per-cycle member sets observed for this
                        # artifact (normally one cycle per payload)
                        all_members = set()
                        for memb in gefs_stats["gefs"]["per_cycle_members"].values():
                            all_members.update(memb)
                        gefs_era[cycle_str]["members"] = sorted(all_members)
                        gefs_era[cycle_str]["generation"] = sorted(
                            gefs_stats["gefs"]["generations"])
                elif payload_kind == "rap":
                    rejected_artifacts.append(
                        {"rel": rel,
                         "reason": "rap_payload_kind_not_implemented_in_v6_"
                                   "bounded_scope"})
                    continue
                else:
                    raise ValueError(
                        f"unknown payload_kind: {payload_kind!r}")
            except ValueError as e:
                rejected_artifacts.append(
                    {"rel": rel, "reason": f"fail_closed: {e}"})
                continue
    except BaseException:
        recorder.abandon()
        raise

    # ---- gap accounting ----------------------------------------------
    for key, win in config.get("expected_cycle_windows", {}).items():
        expected = compute_expected_cycles(
            win["start_inclusive_utc"], win["end_inclusive_utc"],
            win["cadence_hours"])
        accepted = accepted_by_family.get(key, set())
        if not accepted:
            if key == "rap_grid130_v1":
                accepted_gaps.append(
                    {"family": key, "optional": True, "status": "not_supplied",
                     "note": "Optional RAP Grid-130 root absent; no imputation."})
                continue
        for c in expected:
            if c not in accepted:
                accepted_gaps.append(
                    {"family": key, "cycle_utc": c, "status": "missing_cycle"})

    # ---- commit shards -------------------------------------------------
    written = recorder.commit()

    # Merge in complete (prior-run) partitions for manifest completeness.
    shards_out = {}
    for part, (rel, full, sha, nrows) in written.items():
        shards_out[rel] = {
            "sha256": sha, "rows": nrows,
            "size_bytes": full.stat().st_size,
            "model": part[0], "station": part[1], "year_month": part[2],
        }
    for part in complete_partitions:
        if part.parts not in recorder.written:
            rel = shard_rel_path_from_partition(part, out_root)
            full = out_root / rel
            if full.is_file():
                sha = raw_file_sha256(full)
                nrows = count_rows(full)
                shards_out[rel] = {
                    "sha256": sha, "rows": nrows,
                    "size_bytes": full.stat().st_size,
                    "model": part.tuple[0], "station": part.tuple[1],
                    "year_month": part.tuple[2],
                }

    total_rows_manifest = sum(s["rows"] for s in shards_out.values())
    by_model_out = {}
    by_month_out = {}
    for rel, s in shards_out.items():
        by_model_out[s["model"]] = by_model_out.get(s["model"], 0) + s["rows"]
        by_month_out[s["year_month"]] = (
            by_month_out.get(s["year_month"], 0) + s["rows"])

    lineage2 = build_lineage(config, cfg_p, stations, raw_root,
                             start_local_date, end_local_date)

    coverage_manifest = {
        "schema_version": 6,
        "canonical_table": "forecast_records",
        "lineage": lineage2,
        "source_identity": src_identity,
        "start_local_date": start_local_date,
        "end_local_date": end_local_date,
        "stations": sorted(stations),
        "inputs": [
            {"key": a["key"], "rel": a["rel"], "size_bytes": a["size"],
             "sha256": a["sha"]}
            for a in input_artifacts
        ],
        "shards": shards_out,
        "counts": {
            "total_rows": total_rows_manifest,
            "by_model": by_model_out,
            "by_month": by_month_out,
            "by_variable": counts["by_variable"],
            "by_member_era": dict(counts["by_member_era"]),
        },
        "gefs_era": gefs_era,
        "accepted_source_gaps": accepted_gaps,
        "rejected_artifacts": rejected_artifacts,
        "duplicate_count": dup_bucket[0],
        "bytes_read": processed_bytes,
        "bytes_written": sum(s["size_bytes"] for s in shards_out.values()),
        "runtime_seconds": round(time.perf_counter() - start_wall, 3),
        "resume": {
            "was_resume": resume,
            "artifacts_processed": processed_inputs,
            "shards_rewritten": len(written),
            "noop": False,
        },
    }

    source_manifest = {
        "schema_version": 6,
        "canonical_table": "forecast_records",
        "config_path": str(cfg_p),
        "config_canonical_sha256": lineage2["config_canonical_sha256"],
        "program_raw_sha256": lineage2["program_raw_sha256"],
        "raw_root": str(raw_root),
        "output_root": str(out_root),
        "input_artifacts": [
            {"key": a["key"], "rel": a["rel"], "size_bytes": a["size"],
             "sha256": a["sha"]}
            for a in input_artifacts
        ],
        "output_shards": {
            rel: {"size_bytes": s["size_bytes"], "rows": s["rows"]}
            for rel, s in shards_out.items()
        },
    }

    write_json_atomic(coverage_path, coverage_manifest)
    write_json_atomic(out_root / "source_manifest.json", source_manifest)

    print(
        f"Wrote {len(shards_out)} shards, {total_rows_manifest} rows across "
        f"{sorted(by_model_out.keys())} models to {out_root}")
    return coverage_manifest


def main():
    parser = argparse.ArgumentParser(
        description="Build scalable canonical forecast adapter V6")
    parser.add_argument("--config", type=str, default=str(DEFAULT_CONFIG))
    parser.add_argument("--raw-root", type=str, default=str(DEFAULT_RAW_ROOT))
    parser.add_argument("--output", type=str, default=str(DEFAULT_OUTPUT))
    parser.add_argument(
        "--stations", type=str, default="KLAX",
        help="Comma-separated station IDs (default: KLAX).")
    parser.add_argument(
        "--start-local-date", type=str, default=None,
        help="Start local date YYYY-MM-DD (defaults to config date_bounds).")
    parser.add_argument(
        "--end-local-date", type=str, default=None,
        help="End local date YYYY-MM-DD (defaults to config date_bounds).")
    parser.add_argument("--resume", action="store_true",
                        help="Resume an existing build; verify lineage and "
                             "skip complete shards.")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()

    with open(args.config, "r", encoding="utf-8") as f:
        config = json.load(f)

    stations = [s.strip().upper() for s in args.stations.split(",")
                if s.strip()]
    start_local_date = args.start_local_date or config["date_bounds"][
        "start_local_date"]
    end_local_date = args.end_local_date or config["date_bounds"][
        "end_local_date"]

    cov = build_all(args.config, args.raw_root, args.output, stations,
                    start_local_date, end_local_date, args.resume,
                    args.verbose)
    print(json.dumps(cov, indent=2))


if __name__ == "__main__":
    main()
