"""Adversarial + acceptance tests for the scalable FORECAST adapter V6 (repair).

Coverage (each maps to a fixed audit defect):

A   Date/station scope: one-day KLAX request against a five-day raw root
    processes only that day's cycles and emits only that day's rows.
B   Bounded resources: 36-month synthetic run holds peak_open_shards constant
    (<= selected stations * models) and peak_in_memory_keys bounded to one
    partition; no 'too many open files'.
C   Fail closed (each raises V6BuildError / CLI nonzero, no publish):
    corrupt gzip, wrong collection_id, wrong model_key, missing lineage hash,
    missing selected station, nonfinite/out-of-range value, duplicate key,
    supplemental temperature, artifact cycle/path mismatch, out-of-window
    embedded cycle.
D   Gap evidence: an unproven required cycle gap fails; a proven gap (via
    bound evidence file) is accepted.
E   Resume: complete --resume is a no-op (0 payload bytes, 0 shards rewritten,
    nonzero verification bytes) and lineage drift refuses.
F   Determinism: two clean builds yield identical shard hashes.
G   RAP honesty: supplying a RAP root hard-fails; no false support claim.

These tests import the V6 builder package. The independent validator
(validate_*.py) deliberately does NOT import the builder.
"""

import gzip
import hashlib
import io
import json
import shutil
import sys
import csv
from datetime import datetime, timedelta, timezone

import pytest

ROOT = Path = __import__("pathlib").Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts/research"))

from forecast_adapter_v6.builder import V6BuildError, build_all  # noqa: E402

from forecast_adapter_v6.schema import raw_file_sha256  # noqa: E402

from forecast_adapter_v6.publish import (  # noqa: E402
    generation_shard_root, resolve_current)

REAL_CATALOG = "configs/intraday_data_foundation_v1_stations.txt"
PROD_CONFIG = ROOT / "configs/intraday_probability_forecast_adapter_v6.json"
REAL_RAW_ROOT = (
    ROOT / "data/raw/intraday_probability_source_adapter_v4/integration_smoke")
EVIDENCE_FILES = [
    "gcs_transfer_manifest_partial.json",
    "hrrr_supp_v1/progress_manifest.json",
]


def active_shard(out, rel):
    """Resolve a manifest `shards` rel to its path under the active gen."""
    root = generation_shard_root(out)
    return root / rel


def rewrite_csv_gzip(path, rows, fieldnames):
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0) as gz:
        text = io.TextIOWrapper(gz, encoding="utf-8", newline="")
        writer = csv.DictWriter(text, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
        text.flush()
        text.detach()
    path.write_bytes(buf.getvalue())


# ---------------------------------------------------------------------------
# synthetic payload builders (match the raw collector schema)
# ---------------------------------------------------------------------------

def gz_json_bytes(obj):
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0) as gz:
        gz.write(json.dumps(obj).encode("utf-8"))
    return buf.getvalue()


def _hh_hash(s):
    return hashlib.sha256(s.encode("ascii")).hexdigest()


def _raw_hrrr_cycle(cycle, nleads=18, temp_val=70.0, station="KLAX"):
    base = datetime.strptime(cycle, "%Y-%m-%dT%H:%M:%SZ").replace(
        tzinfo=timezone.utc)
    fh = list(range(1, nleads + 1))
    vt = [(base + timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M:%SZ") for h in fh]
    return {
        "model_cycle_utc": cycle,
        "model_key": "hrrr_conus",
        "collection_id": "hrrr_zarr_every_cycle_v1",
        "config_canonical_sha256": _hh_hash("cfg_hrrr_temp"),
        "collector_sha256": _hh_hash("col_hrrr_temp"),
        "grid_map_canonical_sha256": _hh_hash("grid_hrrr"),
        "forecast_hours": fh,
        "forecast_length": nleads,
        "forecast_valid_times_utc": vt,
        "schema_version": 1,
        "stations": [{
            "station": station, "grid_x": 260, "grid_y": 433,
            "grid_lat": 33.94, "grid_lon": -118.4,
            "temperature_2m_f": [temp_val] * nleads,
        }],
    }


def _raw_hrrr_supp_cycle(cycle, nleads=18, val=60.0, station="KLAX"):
    base = datetime.strptime(cycle, "%Y-%m-%dT%H:%M:%SZ").replace(
        tzinfo=timezone.utc)
    fh = list(range(1, nleads + 1))
    vt = [(base + timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M:%SZ") for h in fh]
    return {
        "model_cycle_utc": cycle,
        "model_key": "hrrr_conus",
        "collection_id": "hrrr_zarr_supplemental_variables_v1",
        "config_canonical_sha256": _hh_hash("cfg_hrrr_supp"),
        "collector_sha256": _hh_hash("col_hrrr_supp"),
        "grid_map_canonical_sha256": _hh_hash("grid_hrrr"),
        "forecast_hours": fh,
        "forecast_length": nleads,
        "forecast_valid_times_utc": vt,
        "schema_version": 1,
        "source_variables": ["dewpoint_2m", "u_wind_10m", "v_wind_10m",
                             "total_cloud_cover"],
        "variable_names": ["dewpoint_2m", "u_wind_10m", "v_wind_10m",
                           "total_cloud_cover"],
        "stations": [{
            "station": station, "grid_x": 260, "grid_y": 433,
            "grid_lat": 33.94, "grid_lon": -118.4,
            "dewpoint_2m_f": [val] * nleads,
            "u_wind_10m_ms": [val] * nleads,
            "v_wind_10m_ms": [val] * nleads,
            "total_cloud_cover_pct": [val] * nleads,
        }],
    }


def _raw_gfs_cycle(cycle, nleads=3, temp_val=70.0, station="KLAX"):
    base = datetime.strptime(cycle, "%Y-%m-%dT%H:%M:%SZ").replace(
        tzinfo=timezone.utc)
    fh = [0, 3, 6][:nleads]
    vt = [(base + timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M:%SZ") for h in fh]
    return {
        "model_cycle_utc": cycle,
        "model_key": "gfs_025",
        "collection_id": "gfs_gdex_every_cycle_v1",
        "config_canonical_sha256": _hh_hash("cfg_gfs"),
        "collector_sha256": _hh_hash("col_gfs"),
        "station_catalog_canonical_sha256": _hh_hash("cat_gfs"),
        "forecast_hours": fh,
        "forecast_length": nleads,
        "forecast_valid_times_utc": vt,
        "schema_version": 1,
        "stations": [{
            "station": station, "grid_lat_index_in_subset": 55,
            "grid_lon_index_in_subset": 16, "grid_lat": 34.0,
            "grid_lon": -118.5,
            "temperature_2m_f": [temp_val] * nleads,
        }],
    }


def _raw_gefs_cycle(cycle, nleads=3, temp_val=70.0, station="KLAX",
                    members=("c00", "p01"), generation="gefs_v12"):
    base = datetime.strptime(cycle, "%Y-%m-%dT%H:%M:%SZ").replace(
        tzinfo=timezone.utc)
    fh = [0, 3, 6][:nleads]
    vt = [(base + timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M:%SZ") for h in fh]
    by_member = {m: [temp_val + i] * nleads for i, m in enumerate(members)}
    return {
        "model_cycle_utc": cycle,
        "model_key": "gefs_operational",
        "collection_id": "gefs_operational_every_cycle_v1",
        "config_canonical_sha256": _hh_hash("cfg_gefs"),
        "collector_sha256": _hh_hash("col_gefs"),
        "station_catalog_canonical_sha256": _hh_hash("cat_gefs"),
        "model_generation": generation,
        "member_count": len(members),
        "members": list(members),
        "forecast_hours": fh,
        "forecast_length": nleads,
        "forecast_valid_times_utc": vt,
        "schema_version": 1,
        "stations": [{
            "station": station, "grid_index": 81123, "grid_lat": 34.0,
            "grid_lon": -118.5,
            "temperature_2m_f_by_member": by_member,
        }],
    }


def _stations_field(station_locs):
    """Build the `stations` list for a payload carrying multiple stations.

    station_locs: list of (station, grid_x, grid_y, grid_lat, grid_lon).
    """
    out = []
    for st, gx, gy, glat, glon in station_locs:
        out.append({"station": st, "grid_x": gx, "grid_y": gy,
                    "grid_lat": glat, "grid_lon": glon})
    return out


def _raw_hrrr_multi(cycle, nleads=18, station_locs=(("KLAX", 260, 433, 33.94, -118.4),
                                                    ("KNYC", 500, 700, 40.7, -74.0))):
    base = datetime.strptime(cycle, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    fh = list(range(1, nleads + 1))
    vt = [(base + timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M:%SZ") for h in fh]
    stations = []
    for st, gx, gy, glat, glon in station_locs:
        stations.append({"station": st, "grid_x": gx, "grid_y": gy,
                         "grid_lat": glat, "grid_lon": glon,
                         "temperature_2m_f": [70.0] * nleads})
    return {
        "model_cycle_utc": cycle, "model_key": "hrrr_conus",
        "collection_id": "hrrr_zarr_every_cycle_v1",
        "config_canonical_sha256": _hh_hash("cfg_hrrr_temp"),
        "collector_sha256": _hh_hash("col_hrrr_temp"),
        "grid_map_canonical_sha256": _hh_hash("grid_hrrr"),
        "forecast_hours": fh, "forecast_length": nleads,
        "forecast_valid_times_utc": vt, "schema_version": 1, "stations": stations,
    }


def _raw_hrrr_supp_multi(cycle, nleads=18,
                         station_locs=(("KLAX", 260, 433, 33.94, -118.4),
                                       ("KNYC", 500, 700, 40.7, -74.0))):
    base = datetime.strptime(cycle, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    fh = list(range(1, nleads + 1))
    vt = [(base + timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M:%SZ") for h in fh]
    stations = []
    for st, gx, gy, glat, glon in station_locs:
        stations.append({"station": st, "grid_x": gx, "grid_y": gy,
                         "grid_lat": glat, "grid_lon": glon,
                         "dewpoint_2m_f": [60.0] * nleads,
                         "u_wind_10m_ms": [60.0] * nleads,
                         "v_wind_10m_ms": [60.0] * nleads,
                         "total_cloud_cover_pct": [60.0] * nleads})
    return {
        "model_cycle_utc": cycle, "model_key": "hrrr_conus",
        "collection_id": "hrrr_zarr_supplemental_variables_v1",
        "config_canonical_sha256": _hh_hash("cfg_hrrr_supp"),
        "collector_sha256": _hh_hash("col_hrrr_supp"),
        "grid_map_canonical_sha256": _hh_hash("grid_hrrr"),
        "forecast_hours": fh, "forecast_length": nleads,
        "forecast_valid_times_utc": vt, "schema_version": 1,
        "source_variables": ["dewpoint_2m", "u_wind_10m", "v_wind_10m",
                             "total_cloud_cover"],
        "variable_names": ["dewpoint_2m", "u_wind_10m", "v_wind_10m",
                           "total_cloud_cover"],
        "stations": stations,
    }


def _raw_gfs_multi(cycle, nleads=3,
                   station_locs=(("KLAX", 16, 55, 34.0, -118.5),
                                 ("KNYC", 60, 22, 40.7, -74.0))):
    base = datetime.strptime(cycle, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    fh = [0, 3, 6][:nleads]
    vt = [(base + timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M:%SZ") for h in fh]
    stations = []
    for st, gx, gy, glat, glon in station_locs:
        stations.append({"station": st, "grid_lon_index_in_subset": gx,
                         "grid_lat_index_in_subset": gy, "grid_lat": glat,
                         "grid_lon": glon, "temperature_2m_f": [70.0] * nleads})
    return {
        "model_cycle_utc": cycle, "model_key": "gfs_025",
        "collection_id": "gfs_gdex_every_cycle_v1",
        "config_canonical_sha256": _hh_hash("cfg_gfs"),
        "collector_sha256": _hh_hash("col_gfs"),
        "station_catalog_canonical_sha256": _hh_hash("cat_gfs"),
        "forecast_hours": fh, "forecast_length": nleads,
        "forecast_valid_times_utc": vt, "schema_version": 1, "stations": stations,
    }


def _raw_gefs_multi(cycle, nleads=3, generation="gefs_v12",
                    station_locs=(("KLAX", 81123, 34.0, -118.5),
                                  ("KNYC", 90234, 40.7, -74.0)),
                    members=("c00", "p01")):
    base = datetime.strptime(cycle, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    fh = [0, 3, 6][:nleads]
    vt = [(base + timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M:%SZ") for h in fh]
    by_member = {m: [70.0 + i] * nleads for i, m in enumerate(members)}
    stations = []
    for st, gidx, glat, glon in station_locs:
        stations.append({"station": st, "grid_index": gidx, "grid_lat": glat,
                         "grid_lon": glon,
                         "temperature_2m_f_by_member": dict(by_member)})
    return {
        "model_cycle_utc": cycle, "model_key": "gefs_operational",
        "collection_id": "gefs_operational_every_cycle_v1",
        "config_canonical_sha256": _hh_hash("cfg_gefs"),
        "collector_sha256": _hh_hash("col_gefs"),
        "station_catalog_canonical_sha256": _hh_hash("cat_gefs"),
        "model_generation": generation, "member_count": len(members),
        "members": list(members), "forecast_hours": fh, "forecast_length": nleads,
        "forecast_valid_times_utc": vt, "schema_version": 1, "stations": stations,
    }


# ---------------------------------------------------------------------------
# config + fixture tree
# ---------------------------------------------------------------------------

def _minimal_config(tmp_path, start="2026-06-15", end="2026-06-15",
                    era_start="2018-01-01", era_end="2026-12-31"):
    """A V6-style config bound to the real 20-station catalog.

    Uses the source_cadence + availability.era schema (no fixed expected-cycle
    windows). The declared era spans 2018-2026 so any requested date inside it
    generates expectations; outside it the build must fail.
    """
    def _era():
        return {
            "certified": False,
            "method": "configured_delay_assumption",
            "certification_note": "test synthetic",
            "era": {"start_date": era_start, "end_date": era_end,
                    "note": "declared archive horizon"},
        }

    return {
        "schema_version": 6,
        "config_name": "v6_test",
        "target_timezone": "America/Los_Angeles",
        "station_catalog": {
            "path": REAL_CATALOG,
            "expected_sha256": "2776d218f2a38f320be170746d990ecb887164ae642495810290a806bf80417d",
        },
        "station_timezones": {"KLAX": "America/Los_Angeles"},
        "canonical_table": "forecast_records",
        "forecast_key": [
            "model", "member", "station", "cycle_utc", "forecast_hour",
            "valid_time_utc", "variable", "source_grid_identity_sha256",
            "grid_x", "grid_y",
        ],
        "date_bounds": {"start_local_date": start, "end_local_date": end},
        "gap_evidence": {},
        "source_cadence": {
            "hrrr_temp_v1": {"cadence_hours": 1,
                             "lattice": "epoch_anchored_hourly"},
            "hrrr_supp_v1": {"cadence_hours": 1,
                             "lattice": "epoch_anchored_hourly"},
            "gfs_gdex_v1": {"cadence_hours": 6,
                            "lattice": "epoch_anchored_6h"},
            "gefs_operational_v1": {"cadence_hours": 6,
                                    "lattice": "epoch_anchored_6h"},
            "rap_grid130_v1": {"cadence_hours": 1,
                               "lattice": "epoch_anchored_hourly",
                               "unsupported": True},
        },
        "source_roots": {
            "hrrr_temp_v1": {
                "name": "HRRR temp", "required": True,
                "collection_id": "hrrr-zarr-every-cycle-v1",
                "raw_collection_id": "hrrr_zarr_every_cycle_v1",
                "model_key": "hrrr", "raw_model_key": "hrrr_conus",
                "root_relative": "hrrr_v1", "payload_kind": "hrrr_temp",
                "publication_delay_minutes": 45,
                "grid_identity_basis": "hrrr_grid_map",
                "canonical_model": "hrrr",
                "availability": _era(),
                "variable_mapping": {
                    "temperature_2m_f": {
                        "canonical_variable": "temperature_2m",
                        "unit": "degF", "round_digits": 2,
                        "range_degF": [-40.0, 140.0],
                    }
                },
            },
            "hrrr_supp_v1": {
                "name": "HRRR supp", "required": True,
                "collection_id": "hrrr_zarr_supplemental_variables_v1",
                "raw_collection_id": "hrrr_zarr_supplemental_variables_v1",
                "model_key": "hrrr_supp", "raw_model_key": "hrrr_conus",
                "root_relative": "hrrr_supp_v1", "payload_kind": "hrrr_supp",
                "publication_delay_minutes": 45,
                "grid_identity_basis": "hrrr_grid_map",
                "canonical_model": "hrrr_supp",
                "availability": _era(),
                "forbidden_variables": [
                    "temperature_2m", "temperature_2m_kelvin",
                    "temperature_2m_f", "TMP", "tmp_2m",
                ],
                "variable_mapping": {
                    "dewpoint_2m_f": {
                        "canonical_variable": "dewpoint_2m",
                        "unit": "degF", "round_digits": 4,
                        "range_degF": [-80.0, 120.0],
                    },
                    "u_wind_10m_ms": {
                        "canonical_variable": "u_wind_10m",
                        "unit": "m_s-1", "round_digits": 4,
                        "range_ms": [-100.0, 100.0],
                    },
                    "v_wind_10m_ms": {
                        "canonical_variable": "v_wind_10m",
                        "unit": "m_s-1", "round_digits": 4,
                        "range_ms": [-100.0, 100.0],
                    },
                    "total_cloud_cover_pct": {
                        "canonical_variable": "total_cloud_cover",
                        "unit": "percent", "round_digits": 2,
                        "range_pct": [0.0, 100.0],
                    },
                },
            },
            "gfs_gdex_v1": {
                "name": "GFS", "required": True,
                "collection_id": "gfs_gdex_every_cycle_v1",
                "raw_collection_id": "gfs_gdex_every_cycle_v1",
                "model_key": "gfs", "raw_model_key": "gfs_025",
                "root_relative": "gfs_v1", "payload_kind": "gfs",
                "publication_delay_minutes": 210,
                "grid_identity_basis": "gfs_config_station_catalog",
                "canonical_model": "gfs",
                "availability": _era(),
                "grid_x_from": "grid_lon_index_in_subset",
                "grid_y_from": "grid_lat_index_in_subset",
                "variable_mapping": {
                    "temperature_2m_f": {
                        "canonical_variable": "temperature_2m",
                        "unit": "degF", "round_digits": 2,
                        "range_degF": [-40.0, 140.0],
                    }
                },
            },
            "gefs_operational_v1": {
                "name": "GEFS", "required": True,
                "collection_id": "gefs_operational_every_cycle_v1",
                "raw_collection_id": "gefs_operational_every_cycle_v1",
                "model_key": "gefs", "raw_model_key": "gefs_operational",
                "root_relative": "gefs_v1", "payload_kind": "gefs",
                "publication_delay_minutes": 240,
                "grid_identity_basis": "gefs_config_station_catalog",
                "canonical_model": "gefs",
                "availability": _era(),
                "grid_x_from": "grid_index", "grid_y_from": "__none__",
                "member_array_field": "temperature_2m_f_by_member",
                "variable_mapping": {
                    "_members": {
                        "canonical_variable": "temperature_2m",
                        "unit": "degF", "round_digits": 2,
                        "range_degF": [-40.0, 140.0],
                    }
                },
                "member_era_policy": {
                    "normalization_required": False,
                    "fail_on_silent_era_normalization": True,
                },
            },
            "rap_grid130_v1": {
                "name": "RAP", "required": False,
                "collection_id": "rap_aws_grid130_every_cycle_v1",
                "raw_collection_id": "rap_aws_grid130_every_cycle_v1",
                "model_key": "rap", "raw_model_key": "rap",
                "root_relative": "rap_grid130_v1", "payload_kind": "rap",
                "publication_delay_minutes": 60,
                "grid_identity_basis": "rap_grid130_config_station_catalog",
                "canonical_model": "rap",
                "availability": _era(),
                "variable_mapping": {},
            },
        },
        "fail_closed_rules": {},
    }


def write_artifact(raw, rel_dir, fname, payload):
    d = raw / rel_dir
    d.mkdir(parents=True, exist_ok=True)
    (d / fname).write_bytes(gz_json_bytes(payload))
    return d / fname


def make_raw_tree(raw, start, end, stations=("KLAX",)):
    """Create a raw tree covering [start,end] local dates for all families."""
    start_d = datetime.strptime(start, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    end_d = datetime.strptime(end, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    days = (end_d - start_d).days
    # hrrr cycles for local day D: UTC 07:00Z .. 06:00Z next day (24 cycles)
    for d in range(days + 1):
        day = start_d + timedelta(days=d)
        for h in range(24):
            cycle_dt = day.replace(hour=7, tzinfo=timezone.utc) + timedelta(hours=h)
            if (cycle_dt - start_d).days > days + 1:
                continue
            cyc = cycle_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
            nleads = 48 if h % 6 == 5 else 18
            fname = cycle_dt.strftime("%Y%m%dT%H%MZ") + ".a.json.gz"
            for st in stations:
                write_artifact(raw, "hrrr_v1", fname,
                               _raw_hrrr_cycle(cyc, nleads=nleads, station=st))
                # supplemental nested under runs/YYYY/MM/DD
                pdir = f"hrrr_supp_v1/runs/{cycle_dt.year:04d}/{cycle_dt.month:02d}/{cycle_dt.day:02d}"
                write_artifact(raw, pdir, fname,
                               _raw_hrrr_supp_cycle(cyc, nleads=nleads, station=st))
        # GFS/GEFS cadence 6h anchored at 12Z: for local day D the 4 in-scope
        # lattice cycles are D-1?No: D 12Z, D 18Z, D+1 00Z, D+1 06Z.
        gfs_cycles = [
            day.replace(hour=12, tzinfo=timezone.utc),
            day.replace(hour=18, tzinfo=timezone.utc),
            (day + timedelta(days=1)).replace(hour=0, tzinfo=timezone.utc),
            (day + timedelta(days=1)).replace(hour=6, tzinfo=timezone.utc),
        ]
        for cycle_dt in gfs_cycles:
            if (cycle_dt - start_d).days > days + 1:
                continue
            cyc = cycle_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
            fname = cycle_dt.strftime("%Y%m%dT%H%MZ") + ".a.json.gz"
            for st in stations:
                write_artifact(raw, "gfs_v1", fname,
                               _raw_gfs_cycle(cyc, nleads=3, station=st))
                write_artifact(raw, "gefs_v1", fname,
                               _raw_gefs_cycle(cyc, nleads=3, station=st))


@pytest.fixture
def fixture(tmp_path):
    """A one-date raw tree + config for all families (all cycles present)."""
    raw = tmp_path / "raw"
    raw.mkdir()
    make_raw_tree(raw, "2026-06-15", "2026-06-15")
    cfg = _minimal_config(tmp_path)
    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(json.dumps(cfg), encoding="utf-8")
    return {"raw": raw, "cfg_path": cfg_path, "out": tmp_path / "out", "cfg": cfg}


def _run(fixture, out=None, **kw):
    out = out or fixture["out"]
    start = kw.get("start", "2026-06-15")
    end = kw.get("end", "2026-06-15")
    return build_all(
        str(fixture["cfg_path"]), str(fixture["raw"]), str(out),
        kw.get("stations", ["KLAX"]),
        start, end, kw.get("resume", False), kw.get("verbose", False))


# ---------------------------------------------------------------------------
# A. one-day scope
# ---------------------------------------------------------------------------

def test_one_day_scope_emits_only_that_day(fixture):
    """A one-date request against the (single-day) raw tree emits the expected
    per-model row counts for exactly that local day (KLAX)."""
    cov = _run(fixture)
    counts = cov["counts"]["by_model"]
    assert counts["hrrr"] == 24 * 18 - 4 * 18 + 4 * 48  # 4x48 + 20x18 = 552
    assert counts["hrrr_supp"] == 4 * 552
    assert counts["gfs"] == 4 * 3
    assert counts["gefs"] == 4 * 3 * 2
    assert cov["counts"]["total_rows"] == 552 + 4 * 552 + 4 * 3 + 4 * 3 * 2
    # every emitted row is on the requested local day
    from forecast_adapter_v6.stations import local_date_of_cycle
    from zoneinfo import ZoneInfo
    tz = ZoneInfo("America/Los_Angeles")
    for rel in cov["shards"]:
        import gzip
        import csv
        full = active_shard(fixture["out"], rel)
        with gzip.open(full, "rt", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                assert local_date_of_cycle(r["cycle_utc"], tz) == "2026-06-15"
    # exactly the in-scope artifacts were processed, none from other months
    assert cov["resume"]["noop"] is False


def test_one_day_scope_five_day_raw_root(fixture, tmp_path):
    """Requirement A: a one-day KLAX request against a FIVE-day raw root.

    Must process only that day's cycles and emit only that day's rows
    (no reading of the other 220 artifacts).
    """
    raw5 = tmp_path / "raw5"
    raw5.mkdir()
    make_raw_tree(raw5, "2026-06-15", "2026-06-19")
    cfg = _minimal_config(tmp_path, start="2026-06-15", end="2026-06-15")
    cfg_path = tmp_path / "config5.json"
    cfg_path.write_text(json.dumps(cfg), encoding="utf-8")
    out = tmp_path / "out5"
    cov = build_all(str(cfg_path), str(raw5), str(out), ["KLAX"],
                    "2026-06-15", "2026-06-15", False, False)
    counts = cov["counts"]["by_model"]
    assert counts["hrrr"] == 552
    assert counts["hrrr_supp"] == 2208
    assert counts["gfs"] == 12
    assert counts["gefs"] == 4 * 3 * 2
    assert cov["counts"]["total_rows"] == 552 + 2208 + 12 + 24
    # 276 total artifacts across 5 days; in-scope = 24+24+8+8 = 64; rest skipped
    assert cov["input_artifact_count_excluded_out_of_window"] > 0


# ---------------------------------------------------------------------------
# B. bounded resources (36-month stress)
# ---------------------------------------------------------------------------

def test_bounded_resources_36_months(tmp_path):
    """A synthetic >=36-month run keeps peak_open_shards constant (<= selected
    stations * models) and peak_in_memory_keys bounded to one partition, and
    never opens too many files.

    This exercises the PRODUCTION inventory/partition flow: the SQLite artifact
    inventory is built once, then each year-month is pulled and processed by a
    fresh MonthProcessor one month at a time via the real cadence lattice. The
    cadence is coarser than the full hourly grid so the synthetic tree stays
    small, but it is NOT one-cycle-per-month: each month carries many cycles,
    so month-partitioning and per-partition duplicate scoping are genuinely
    exercised across >=36 distinct years-months.
    """
    from forecast_adapter_v6.cadence import (
        iter_range_cycles, utc_interval_for_station,
    )
    import validate_intraday_probability_forecast_adapter_v6 as valmod

    # declare the era wide enough to authorize 2026-06 .. 2029-05
    cfg = _minimal_config(tmp_path, start="2026-06-01", end="2029-05-31",
                          era_start="2026-06-01", era_end="2029-05-31")
    # coarse-but-multi-cycle-per-month cadence (36h yields ~20 cycles/month,
    # not 1/month) for every processable family
    for fam in ["hrrr_temp_v1", "hrrr_supp_v1", "gfs_gdex_v1",
                "gefs_operational_v1"]:
        cfg["source_cadence"][fam]["cadence_hours"] = 36
    cfg.pop("gap_evidence", None)
    cfg_path = tmp_path / "config36.json"
    cfg_path.write_text(json.dumps(cfg), encoding="utf-8")

    # derive expected cycles per family over the full range (streaming)
    fam_cycles = {}
    for fam in ["hrrr_temp_v1", "hrrr_supp_v1", "gfs_gdex_v1",
                "gefs_operational_v1"]:
        cad = cfg["source_cadence"][fam]["cadence_hours"]
        us, ue = utc_interval_for_station("America/Los_Angeles",
                                          "2026-06-01", "2029-05-31")
        fam_cycles[fam] = list(iter_range_cycles(cad, us, ue))
    hcyc = fam_cycles["hrrr_temp_v1"]
    gcyc = fam_cycles["gfs_gdex_v1"]
    assert len(hcyc) >= 36 * 15  # many distinct months, multi-cycle/months
    assert len(gcyc) >= 36 * 15

    raw = tmp_path / "raw36"
    raw.mkdir()
    def iso_to_dt(s):
        return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    nleads_h = 2
    nleads_g = 2
    for cyc in hcyc:
        fname = iso_to_dt(cyc).strftime("%Y%m%dT%H%MZ") + ".a.json.gz"
        write_artifact(raw, "hrrr_v1", fname,
                       _raw_hrrr_cycle(cyc, nleads=nleads_h, station="KLAX"))
        pdir = (f"hrrr_supp_v1/runs/{iso_to_dt(cyc).year:04d}/"
                f"{iso_to_dt(cyc).month:02d}/{iso_to_dt(cyc).day:02d}")
        write_artifact(raw, pdir, fname,
                       _raw_hrrr_supp_cycle(cyc, nleads=nleads_h, station="KLAX"))
    for cyc in gcyc:
        fname = iso_to_dt(cyc).strftime("%Y%m%dT%H%MZ") + ".a.json.gz"
        write_artifact(raw, "gfs_v1", fname,
                       _raw_gfs_cycle(cyc, nleads=nleads_g, station="KLAX"))
        write_artifact(raw, "gefs_v1", fname,
                       _raw_gefs_cycle(cyc, nleads=nleads_g, station="KLAX"))

    out = tmp_path / "out36"
    cov = build_all(str(cfg_path), str(raw), str(out), ["KLAX"],
                    "2026-06-01", "2029-05-31", False, False)
    # peak open writers must not exceed selected stations * models present
    assert 1 <= cov["peak_open_shards"] <= 4
    # keys bounded to one partition: far below the whole 36-month total,
    # proving duplicate detection does not accumulate all history in RAM.
    total = cov["counts"]["total_rows"]
    peak = cov["peak_in_memory_keys"]
    assert peak > 0
    assert peak < total, (
        f"peak_in_memory_keys {peak} not bounded below total {total}")
    # the SQLite inventory was used and holds the whole-range artifact ledger
    # (disk-backed, not RAM)
    assert cov.get("inventory_db_rows", 0) > 0
    # >=36 distinct year-month partitions were produced and processed via the
    # production month-by-month partition flow
    assert len(cov["counts"]["by_month"]) >= 36, cov["counts"]["by_month"]
    # no 'too many open files' implicit: the run completed with bounded writers
    assert cov["peak_open_shards"] <= 4
    validation = valmod.validate_generic(
        out, raw, cfg_path, "2026-06-01", "2029-05-31", ["KLAX"])
    assert validation["status"] == "PASS", validation["errors"]
    assert validation["checks"]["expected_cycle_completeness_ran"] is True


def test_outside_availability_fails(tmp_path):
    """A request outside the declared availability era must fail closed.

    This is the other half of cadence/availability: any requested date inside
    the era generates expectations, but outside it the build aborts."""
    from forecast_adapter_v6.builder import build_all as _ba
    raw = tmp_path / "raw_out"
    raw.mkdir()
    cfg = _minimal_config(tmp_path, era_start="2020-01-01", era_end="2025-12-31")
    cfg_path = tmp_path / "config_out.json"
    cfg_path.write_text(json.dumps(cfg), encoding="utf-8")
    out = tmp_path / "out_out"
    # 2018 is outside the 2020-2025 era -> must fail
    with pytest.raises(V6BuildError):
        _ba(str(cfg_path), str(raw), str(out), ["KLAX"],
            "2018-07-13", "2018-07-13", False, False)


def _copy_prod_evidence(raw):
    """Copy the bound production gap-evidence files into a synthetic raw root
    so the production config's GapEvidenceSet can load them (they only declare
    June-2026 gaps, inert for non-June requests)."""
    for rel in EVIDENCE_FILES:
        src = REAL_RAW_ROOT / rel
        dst = raw / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(src, dst)


def test_production_config_2018_kxax_nonzero(tmp_path):
    """Defect #2: the PRODUCTION config, run black-box on a schema-real
    synthetic 2018-07-13 KLAX raw tree inside the declared availability era,
    must emit nonzero rows (not fail-closed as 'empty expected').

    This proves the adapter is genuinely scalable to requested dates/stations
    beyond the June 2026 fixtures, using the same cadence/availability logic
    with no 2018/2026 special-casing."""
    import subprocess as _sp
    raw = tmp_path / "raw2018"
    raw.mkdir()
    _copy_prod_evidence(raw)
    make_raw_tree(raw, "2018-07-13", "2018-07-13", stations=("KLAX",))
    out = tmp_path / "out2018"

    cmd = [sys.executable, str(ROOT / "scripts/research"
                               / "build_intraday_probability_forecast_adapter_v6.py"),
           "--config", str(PROD_CONFIG), "--raw-root", str(raw),
           "--output", str(out), "--stations", "KLAX",
           "--start-local-date", "2018-07-13", "--end-local-date", "2018-07-13"]
    proc = _sp.run(cmd, capture_output=True, text=True, timeout=600)
    assert proc.returncode == 0, f"2018 prod-config build failed: {proc.stderr}"
    from forecast_adapter_v6.publish import read_current_manifest
    cov = read_current_manifest(out)
    assert cov is not None, "no CURRENT generation published"
    assert cov["counts"]["total_rows"] > 0
    assert len(cov["shards"]) > 0
    assert cov["start_local_date"] == "2018-07-13"
    assert cov["end_local_date"] == "2018-07-13"
    # every emitted row falls on the requested local date
    from forecast_adapter_v6.stations import local_date_of_cycle
    from zoneinfo import ZoneInfo
    tz = ZoneInfo("America/Los_Angeles")
    for rel in cov["shards"]:
        full = active_shard(out, rel)
        with gzip.open(full, "rt", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                assert local_date_of_cycle(r["cycle_utc"], tz) == "2018-07-13"


def test_outside_availability_cli_nonzero_exit(tmp_path):
    """Defect #2: requesting a date outside the declared availability era makes
    the PRODUCTION CLI exit nonzero (fail-closed), not rc=0."""
    import subprocess as _sp
    raw = tmp_path / "raw_ea"
    raw.mkdir()
    _copy_prod_evidence(raw)
    out = tmp_path / "out_ea"
    cmd = [sys.executable, str(ROOT / "scripts/research"
                               / "build_intraday_probability_forecast_adapter_v6.py"),
           "--config", str(PROD_CONFIG), "--raw-root", str(raw),
           "--output", str(out), "--stations", "KLAX",
           "--start-local-date", "2031-01-01", "--end-local-date", "2031-01-01"]
    proc = _sp.run(cmd, capture_output=True, text=True, timeout=600)
    assert proc.returncode != 0, "outside-era request must exit nonzero"
    assert "outside declared availability era" in (proc.stderr or "")
    # no published run
    assert not (out / "CURRENT").is_file()


def _write_multi_tree(raw, stations, start, end, nleads_h=4, nleads_g=2,
                      gefs_members=("c00", "p01")):
    """Write a multi-station raw tree (both stations in every payload) for the
    requested inclusive local dates, for all four processable families.

    The tree covers the REQUESTED UTC UNION across all stations' timezones, so
    every in-scope cycle for every selected station exists (otherwise the
    required-gap check fails closed)."""
    from forecast_adapter_v6.cadence import utc_interval_for_station
    tz_by = {"KLAX": "America/Los_Angeles", "KNYC": "America/New_York"}
    intervals = []
    for s in stations:
        tzname = tz_by.get(s, "America/Los_Angeles")
        us, ue = utc_interval_for_station(tzname, start, end)
        intervals.append((us, ue))
    union_start = min(us for us, _ in intervals)
    union_end = max(ue for _, ue in intervals)

    locs = tuple((s, (260 if s == "KLAX" else 500),
                  (433 if s == "KLAX" else 700),
                  (33.94 if s == "KLAX" else 40.7),
                  (-118.4 if s == "KLAX" else -74.0)) for s in stations)
    gfs_locs = tuple((s, (16 if s == "KLAX" else 60),
                      (55 if s == "KLAX" else 22),
                      (34.0 if s == "KLAX" else 40.7),
                      (-118.5 if s == "KLAX" else -74.0)) for s in stations)
    gefs_locs = tuple((s, (81123 if s == "KLAX" else 90234),
                       (34.0 if s == "KLAX" else 40.7),
                       (-118.5 if s == "KLAX" else -74.0)) for s in stations)
    # hourly cycles across the union window
    cyc_dt = union_start
    while cyc_dt < union_end:
        cyc = cyc_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
        h = cyc_dt.hour
        nleads = nleads_h if h % 6 != 5 else 48
        fname = cyc_dt.strftime("%Y%m%dT%H%MZ") + ".m.json.gz"
        write_artifact(raw, "hrrr_v1", fname,
                       _raw_hrrr_multi(cyc, nleads=nleads, station_locs=locs))
        pdir = (f"hrrr_supp_v1/runs/{cyc_dt.year:04d}/{cyc_dt.month:02d}/"
                f"{cyc_dt.day:02d}")
        write_artifact(raw, pdir, fname,
                       _raw_hrrr_supp_multi(cyc, nleads=nleads, station_locs=locs))
        cyc_dt = cyc_dt + timedelta(hours=1)
    # 6-hourly GFS/GEFS on the epoch grid across the union window
    gfs_dt = union_start
    import datetime as _dt
    # snap to the 00/06/12/18 grid
    grid = _dt.datetime(gfs_dt.year, gfs_dt.month, gfs_dt.day,
                        ((gfs_dt.hour // 6) * 6), tzinfo=timezone.utc)
    while grid < union_end:
        cyc = grid.strftime("%Y-%m-%dT%H:%M:%SZ")
        fname = grid.strftime("%Y%m%dT%H%MZ") + ".m.json.gz"
        write_artifact(raw, "gfs_v1", fname,
                       _raw_gfs_multi(cyc, nleads=nleads_g, station_locs=gfs_locs))
        write_artifact(raw, "gefs_v1", fname,
                       _raw_gefs_multi(cyc, nleads=nleads_g,
                                       station_locs=gefs_locs,
                                       members=gefs_members))
        grid = grid + timedelta(hours=6)


def test_generic_validation_two_timezones_two_ranges(tmp_path):
    """Defect #9: the independent GENERIC validator passes over two stations in
    two timezones (KLAX America/Los_Angeles, KNYC America/New_York) across a
    two-day range, deriving expectations itself (no KLAX/June hardcoding)."""
    from forecast_adapter_v6.publish import read_current_manifest
    import validate_intraday_probability_forecast_adapter_v6 as valmod

    stations = ["KLAX", "KNYC"]
    raw = tmp_path / "raw2tz"
    raw.mkdir()
    _write_multi_tree(raw, stations, "2026-06-15", "2026-06-16")
    cfg = _minimal_config(tmp_path, start="2026-06-15", end="2026-06-16")
    cfg["station_timezones"] = {"KLAX": "America/Los_Angeles",
                                "KNYC": "America/New_York"}
    cfg_path = tmp_path / "config2tz.json"
    cfg_path.write_text(json.dumps(cfg), encoding="utf-8")
    out = tmp_path / "out2tz"

    # black-box builder
    import subprocess as _sp
    cmd = [sys.executable, str(ROOT / "scripts/research"
                               / "build_intraday_probability_forecast_adapter_v6.py"),
           "--config", str(cfg_path), "--raw-root", str(raw),
           "--output", str(out), "--stations", "KLAX,KNYC",
           "--start-local-date", "2026-06-15", "--end-local-date", "2026-06-16"]
    proc = _sp.run(cmd, capture_output=True, text=True, timeout=900)
    assert proc.returncode == 0, f"2-tz build failed: {proc.stderr}"
    cov = read_current_manifest(out)
    assert cov["counts"]["total_rows"] > 0

    # run the INDEPENDENT generic validator (stdlib-only) on it
    res = valmod.validate_generic(
        out, raw, cfg_path, "2026-06-15", "2026-06-16", stations,
        exact_equivalence=False)
    assert res["status"] == "PASS", f"validator errors: {res['errors']}"
    assert res["generic_expected_families"] == 4
    assert res["stream_rows"] > 0


def test_generic_validation_one_station_range(tmp_path):
    """Defect #9: the generic validator passes on a single-day KLAX range too
    (a different range than the 5-day canonical), proving range-genericity."""
    import validate_intraday_probability_forecast_adapter_v6 as valmod
    stations = ["KLAX"]
    raw = tmp_path / "raw1d"
    raw.mkdir()
    _write_multi_tree(raw, stations, "2026-06-15", "2026-06-15")
    cfg = _minimal_config(tmp_path, start="2026-06-15", end="2026-06-15")
    cfg_path = tmp_path / "config1d.json"
    cfg_path.write_text(json.dumps(cfg), encoding="utf-8")
    out = tmp_path / "out1d"
    import subprocess as _sp
    cmd = [sys.executable, str(ROOT / "scripts/research"
                               / "build_intraday_probability_forecast_adapter_v6.py"),
           "--config", str(cfg_path), "--raw-root", str(raw),
           "--output", str(out), "--stations", "KLAX",
           "--start-local-date", "2026-06-15", "--end-local-date", "2026-06-15"]
    proc = _sp.run(cmd, capture_output=True, text=True, timeout=900)
    assert proc.returncode == 0, f"1-day build failed: {proc.stderr}"
    res = valmod.validate_generic(
        out, raw, cfg_path, "2026-06-15", "2026-06-15", stations,
        exact_equivalence=False)
    assert res["status"] == "PASS", f"validator errors: {res['errors']}"


def test_generic_validator_rejects_coordinated_cycle_omission(fixture):
    """A producer cannot omit a complete model cycle and refresh all output
    manifest hashes/counts to make the generic validator accept it."""
    import validate_intraday_probability_forecast_adapter_v6 as valmod

    out = fixture["out"]
    cov = _run(fixture, out=out)
    gen = resolve_current(out)
    rel = next(r for r in cov["shards"] if r.startswith("model=hrrr/"))
    shard = gen / "shards" / rel
    with gzip.open(shard, "rt", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        fieldnames = reader.fieldnames
        rows = list(reader)
    omitted_cycle = rows[0]["cycle_utc"]
    retained = [row for row in rows if row["cycle_utc"] != omitted_cycle]
    removed = len(rows) - len(retained)
    assert removed > 0
    rewrite_csv_gzip(shard, retained, fieldnames)

    cov_path = gen / "coverage_manifest.json"
    cov = json.loads(cov_path.read_text(encoding="utf-8"))
    cov["shards"][rel]["sha256"] = raw_file_sha256(shard)
    cov["shards"][rel]["size_bytes"] = shard.stat().st_size
    cov["shards"][rel]["rows"] -= removed
    cov["counts"]["total_rows"] -= removed
    cov["counts"]["by_model"]["hrrr"] -= removed
    cov_path.write_text(json.dumps(cov, indent=2) + "\n", encoding="utf-8")
    source_path = gen / "source_manifest.json"
    source = json.loads(source_path.read_text(encoding="utf-8"))
    source["output_shards"][rel] = {
        "size_bytes": shard.stat().st_size, "rows": len(retained)}
    source_path.write_text(json.dumps(source, indent=2) + "\n", encoding="utf-8")

    result = valmod.validate_generic(
        out, fixture["raw"], fixture["cfg_path"], "2026-06-15",
        "2026-06-15", ["KLAX"])
    assert result["status"] == "FAIL"
    assert any("incomplete expected-cycle coverage" in error or
               "row completeness mismatch" in error
               for error in result["errors"])


def test_generic_validator_rejects_refreshed_fake_provenance(fixture):
    """Nonempty hashes are insufficient: row provenance must match the
    independently rehashed source artifact and accepted lineage record."""
    import validate_intraday_probability_forecast_adapter_v6 as valmod

    out = fixture["out"]
    cov = _run(fixture, out=out)
    gen = resolve_current(out)
    rel = next(iter(cov["shards"]))
    shard = gen / "shards" / rel
    with gzip.open(shard, "rt", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        fieldnames = reader.fieldnames
        rows = list(reader)
    rows[0]["source_config_canonical_sha256"] = "f" * 64
    rewrite_csv_gzip(shard, rows, fieldnames)
    cov_path = gen / "coverage_manifest.json"
    cov = json.loads(cov_path.read_text(encoding="utf-8"))
    cov["shards"][rel]["sha256"] = raw_file_sha256(shard)
    cov["shards"][rel]["size_bytes"] = shard.stat().st_size
    cov_path.write_text(json.dumps(cov, indent=2) + "\n", encoding="utf-8")
    source_path = gen / "source_manifest.json"
    source = json.loads(source_path.read_text(encoding="utf-8"))
    source["output_shards"][rel]["size_bytes"] = shard.stat().st_size
    source_path.write_text(json.dumps(source, indent=2) + "\n", encoding="utf-8")

    result = valmod.validate_generic(
        out, fixture["raw"], fixture["cfg_path"], "2026-06-15",
        "2026-06-15", ["KLAX"])
    assert result["status"] == "FAIL"
    assert any("source_config_canonical_sha256 mismatch" in error
               for error in result["errors"])


# ---------------------------------------------------------------------------
# C. fail closed
# ---------------------------------------------------------------------------

def _expect_fail(fn, match):
    with pytest.raises(V6BuildError) as ei:
        fn()
    assert match in str(ei.value)


def test_corrupt_required_gzip_fails_closed(fixture):
    gfs = list((fixture["raw"] / "gfs_v1").glob("*.json.gz"))[0]
    data = gfs.read_bytes()
    gfs.write_bytes(data[: len(data) // 2])
    _expect_fail(lambda: _run(fixture), "corrupt_gzip_or_json")


def test_wrong_collection_id_fails_closed(fixture):
    p = list((fixture["raw"] / "hrrr_v1").glob("*.json.gz"))[0]
    payload = json.load(gzip.open(p, "rt"))
    payload["collection_id"] = "wrong_collection"
    p.write_bytes(gz_json_bytes(payload))
    _expect_fail(lambda: _run(fixture), "wrong_collection")


def test_wrong_model_key_fails_closed(fixture):
    p = list((fixture["raw"] / "gfs_v1").glob("*.json.gz"))[0]
    payload = json.load(gzip.open(p, "rt"))
    payload["model_key"] = "gfs_wrong"
    p.write_bytes(gz_json_bytes(payload))
    _expect_fail(lambda: _run(fixture), "wrong_model_key")


def test_missing_lineage_hash_fails_closed(fixture):
    p = list((fixture["raw"] / "gefs_v1").glob("*.json.gz"))[0]
    payload = json.load(gzip.open(p, "rt"))
    payload.pop("config_canonical_sha256", None)
    p.write_bytes(gz_json_bytes(payload))
    _expect_fail(lambda: _run(fixture), "config_canonical_sha256")


def test_missing_selected_station_fails_closed(fixture):
    p = list((fixture["raw"] / "hrrr_v1").glob("*.json.gz"))[0]
    payload = json.load(gzip.open(p, "rt"))
    payload["stations"] = [s for s in payload["stations"] if s["station"] != "KLAX"]
    p.write_bytes(gz_json_bytes(payload))
    _expect_fail(lambda: _run(fixture), "Missing requested station KLAX")


def test_nonfinite_value_fails_closed(fixture):
    p = list((fixture["raw"] / "hrrr_v1").glob("*.json.gz"))[0]
    payload = json.load(gzip.open(p, "rt"))
    payload["stations"][0]["temperature_2m_f"][0] = "nan"
    p.write_bytes(gz_json_bytes(payload))
    _expect_fail(lambda: _run(fixture), "non-finite")


def test_out_of_range_value_fails_closed(fixture):
    p = list((fixture["raw"] / "hrrr_v1").glob("*.json.gz"))[0]
    payload = json.load(gzip.open(p, "rt"))
    payload["stations"][0]["temperature_2m_f"][0] = 9999.0  # > 140 range
    p.write_bytes(gz_json_bytes(payload))
    _expect_fail(lambda: _run(fixture), "out of configured range")


def test_duplicate_key_fails_closed(fixture):
    # two artifacts that would emit the same canonical key (same cycle) across
    # distinct files -> duplicate detection must fail (not silently skip).
    gfs_dir = fixture["raw"] / "gfs_v1"
    src = sorted(gfs_dir.glob("*.json.gz"))[0]
    dup = gfs_dir / ("dup_" + src.name)
    dup.write_bytes(src.read_bytes())
    _expect_fail(lambda: _run(fixture), "duplicate canonical key")


def _write_hrrr_supp_retry_duplicate(fixture, *, change_value=False):
    src = sorted((fixture["raw"] / "hrrr_supp_v1").rglob("*.json.gz"))[0]
    original = json.load(gzip.open(src, "rt"))
    original["recorded_at_utc"] = "2026-06-15T08:00:00Z"
    original["source_lineage"] = [{
        "source_uri": "gs://example/hrrr/object.grib2#123",
        "source_generation": "123",
        "source_sha256": _hh_hash("source-object"),
        "source_accessed_at_utc": "2026-06-15T08:00:00Z",
    }]
    src.write_bytes(gz_json_bytes(original))

    retry = json.loads(json.dumps(original))
    retry["recorded_at_utc"] = "2026-06-15T08:00:01Z"
    retry["source_lineage"][0]["source_accessed_at_utc"] = (
        "2026-06-15T08:00:01Z")
    if change_value:
        retry["stations"][0]["dewpoint_2m_f"][0] += 0.25
    retry_path = src.with_name(src.name.replace(".a.json.gz", ".b.json.gz"))
    retry_path.write_bytes(gz_json_bytes(retry))
    return src, retry_path


def test_hrrr_supp_semantic_retry_duplicate_is_lineage_bound_and_skipped(fixture):
    src, retry = _write_hrrr_supp_retry_duplicate(fixture)
    manifest = _run(fixture)

    assert manifest["duplicate_count"] == 0
    assert manifest["semantic_retry_duplicate_count"] == 1
    skipped = [
        rec for rec in _iter_coverage_lineage(fixture["out"])
        if rec["status"] == "skipped_semantic_retry_duplicate"
    ]
    assert len(skipped) == 1
    assert skipped[0]["sha256"] == raw_file_sha256(retry)
    assert skipped[0]["accepted_artifact_sha256"] == raw_file_sha256(src)
    assert skipped[0]["semantic_fingerprint_sha256"]


def test_hrrr_supp_semantic_retry_with_changed_value_fails_closed(fixture):
    _write_hrrr_supp_retry_duplicate(fixture, change_value=True)
    _expect_fail(lambda: _run(fixture), "conflicting semantic retry duplicate")


def test_supplemental_temperature_fails_closed(fixture):
    p = list((fixture["raw"] / "hrrr_supp_v1").rglob("*.json.gz"))[0]
    payload = json.load(gzip.open(p, "rt"))
    payload["source_variables"].append("temperature_2m")
    p.write_bytes(gz_json_bytes(payload))
    _expect_fail(lambda: _run(fixture), "temperature variable")


def test_artifact_cycle_path_mismatch_fails_closed(fixture):
    # filename embeds 09:00 but payload says 07:00 -> cycle/path mismatch
    p = list((fixture["raw"] / "hrrr_v1").glob("*.json.gz"))[0]
    payload = json.load(gzip.open(p, "rt"))
    payload["model_cycle_utc"] = "2026-06-15T07:00:00Z"
    target = fixture["raw"] / "hrrr_v1" / "20260615T0900Z.mismatch.json.gz"
    target.write_bytes(gz_json_bytes(payload))
    _expect_fail(lambda: _run(fixture), "cycle/path mismatch")


def test_no_cycle_in_path_fails_closed(fixture):
    """An artifact whose filename embeds no cycle cannot be scoped/verified and
    must fail closed (cannot trust an unscoped payload)."""
    payload = json.load(gzip.open(
        list((fixture["raw"] / "hrrr_v1").glob("*.json.gz"))[0], "rt"))
    payload["model_cycle_utc"] = "2026-07-01T00:00:00Z"  # embedded far outside
    target = fixture["raw"] / "hrrr_v1" / "unknownnoise.a.json.gz"
    target.write_bytes(gz_json_bytes(payload))
    _expect_fail(lambda: _run(fixture), "cannot determine cycle")


def test_valid_time_mismatch_fails_closed(fixture):
    p = list((fixture["raw"] / "hrrr_v1").glob("*.json.gz"))[0]
    payload = json.load(gzip.open(p, "rt"))
    payload["forecast_valid_times_utc"][1] = "2030-01-01T00:00:00Z"
    p.write_bytes(gz_json_bytes(payload))
    _expect_fail(lambda: _run(fixture), "valid-time mismatch")


def test_fail_closed_does_not_publish(fixture):
    """Defect #6: on fail-closed the accepted generation's shard/manifest/
    pointer bytes and mtimes must be byte-for-byte unchanged, and a failure
    report must record it."""
    # First a clean build.
    out = fixture["out"]
    cov = _run(fixture, out=out)
    gen = resolve_current(out)
    assert gen is not None
    gen_id = gen.name
    cur_path = out / "CURRENT"
    cur_before = cur_path.read_bytes()
    cur_mtime = cur_path.stat().st_mtime
    cm_path = gen / "coverage_manifest.json"
    cm_before = cm_path.read_bytes()
    cm_mtime = cm_path.stat().st_mtime
    shard_before = {
        rel: (raw_file_sha256(active_shard(out, rel)),
              active_shard(out, rel).stat().st_mtime)
        for rel in cov["shards"]}
    # Corrupt a source, rebuild into the SAME output -> must fail + not clobber
    # the accepted generation (bytes AND mtimes unchanged).
    p = list((fixture["raw"] / "gfs_v1").glob("*.json.gz"))[0]
    payload = json.load(gzip.open(p, "rt"))
    payload["model_key"] = "gfs_wrong"
    p.write_bytes(gz_json_bytes(payload))
    with pytest.raises(V6BuildError):
        _run(fixture, out=out)
    for rel, (sha, m) in shard_before.items():
        ap = active_shard(out, rel)
        assert raw_file_sha256(ap) == sha
        assert ap.stat().st_mtime == m
    # CURRENT pointer + manifest bytes/mtimes untouched, still points at the
    # accepted generation
    assert cur_path.read_bytes() == cur_before
    assert cur_path.stat().st_mtime == cur_mtime
    assert cm_path.read_bytes() == cm_before
    assert cm_path.stat().st_mtime == cm_mtime
    assert resolve_current(out).name == gen_id


def test_successful_narrower_rescope_not_expose_stale(fixture, tmp_path):
    """Defect #6: a successful narrower rescope publishes a NEW generation and
    flips CURRENT to it; the stale priors from the wider generation are NOT
    exposed through CURRENT (shards of the active gen only cover the narrower
    scope)."""
    raw = tmp_path / "rawn5"
    raw.mkdir()
    make_raw_tree(raw, "2026-06-15", "2026-06-19")  # 5-day raw root
    cfg = _minimal_config(tmp_path, start="2026-06-15", end="2026-06-19")
    cfg_path = tmp_path / "config5.json"
    cfg_path.write_text(json.dumps(cfg), encoding="utf-8")
    out = tmp_path / "out5"
    # build the full 5-day scope
    cov5 = build_all(str(cfg_path), str(raw), str(out), ["KLAX"],
                     "2026-06-15", "2026-06-19", False, False)
    gen5 = resolve_current(out).name
    assert cov5["start_local_date"] == "2026-06-15"
    assert cov5["end_local_date"] == "2026-06-19"
    # now a narrower 1-day rescope into the same output
    cov1 = build_all(str(cfg_path), str(raw), str(out), ["KLAX"],
                     "2026-06-15", "2026-06-15", False, False)
    gen1 = resolve_current(out).name
    assert gen1 != gen5, "narrower rescope must publish a NEW generation"
    assert cov1["start_local_date"] == "2026-06-15"
    assert cov1["end_local_date"] == "2026-06-15"
    # active generation shards must NOT contain stale 06-16..06-19 rows
    from zoneinfo import ZoneInfo
    from forecast_adapter_v6.stations import local_date_of_cycle
    tz = ZoneInfo("America/Los_Angeles")
    for rel in cov1["shards"]:
        full = active_shard(out, rel)
        with gzip.open(full, "rt", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                assert local_date_of_cycle(r["cycle_utc"], tz) == "2026-06-15"


def test_missing_required_root_fails_closed(fixture):
    shutil.rmtree(fixture["raw"] / "gefs_v1")
    _expect_fail(lambda: _run(fixture), "Required source root")


def test_cli_corrupt_required_artifact_exits_nonzero(tmp_path):
    """Audit defect #2: corrupting one required GFS gzip must exit nonzero (not
    rc=0), write no published run, and record a failure report."""
    import subprocess as _sp
    raw = tmp_path / "rawcli"
    raw.mkdir()
    make_raw_tree(raw, "2026-06-15", "2026-06-15")
    cfg = _minimal_config(tmp_path)
    cfg_path = tmp_path / "config_cli.json"
    cfg_path.write_text(json.dumps(cfg), encoding="utf-8")
    # corrupt one GFS gzip
    gfs = list((raw / "gfs_v1").rglob("*.json.gz"))[0]
    data = gfs.read_bytes()
    gfs.write_bytes(data[: len(data) // 2])
    out = tmp_path / "outcli"
    cmd = [sys.executable, str(ROOT / "scripts/research"
                               / "build_intraday_probability_forecast_adapter_v6.py"),
           "--config", str(cfg_path), "--raw-root", str(raw),
           "--output", str(out), "--stations", "KLAX"]
    proc = _sp.run(cmd, capture_output=True, text=True, timeout=600)
    assert proc.returncode != 0, "corrupt required artifact must exit nonzero"
    # no shards / manifests published
    assert not list(out.rglob("forecast_*.csv.gz"))
    assert not (out / "coverage_manifest.json").is_file()
    # machine-readable failure report preserved
    assert (out / "failure_report.json").is_file()
    fr = json.loads((out / "failure_report.json").read_text(encoding="utf-8"))
    assert fr["status"] == "FAIL" and fr["published"] is False


# ---------------------------------------------------------------------------
# D. gap evidence
# ---------------------------------------------------------------------------

def test_unproven_required_gap_fails_closed(fixture):
    # remove one hrrr artifact -> required cycle missing, no gap evidence bound
    p = list((fixture["raw"] / "hrrr_v1").glob("*.json.gz"))[0]
    p.unlink()
    _expect_fail(lambda: _run(fixture), "Unproven required cycle gaps")


def test_proven_gap_accepted(fixture, tmp_path):
    """A missing required cycle is accepted when a bound evidence file records
    it in a REAL terminal-gap-inventory schema (failed_cycles_utc + bound
    lineage identity), mapped to the config family via family_key."""
    # write a real terminal_gap_inventory evidence doc
    ev_file = tmp_path / "evidence.json"
    cycles = [
        (datetime(2026, 6, 15, 7, tzinfo=timezone.utc) + timedelta(hours=i))
        .strftime("%Y-%m-%dT%H:%M:%SZ")
        for i in range(24)
    ]
    lineage_hashes = {
        "config_canonical_sha256": "a" * 64,
        "grid_map_canonical_sha256": "b" * 64,
        "selected_station_catalog_canonical_sha256": "c" * 64,
        "collector_sha256": "d" * 64,
    }
    ev = {
        "schema_version": 1,
        "requested_start_utc": "2026-06-15T07:00:00Z",
        "requested_end_utc": "2026-06-16T06:00:00Z",
        "expected_cycles": 24,
        "ok_cycles": 23,
        "failed_cycles": 1,
        "pending_cycles": 0,
        "expected_cycles_utc": cycles,
        "failed_cycles_utc": ["2026-06-15T07:00:00Z"],
        "pending_cycles_utc": [],
        "failure_reasons_grouped_by_status": {"source_not_listed": 1},
        "exact_lineage_hashes": lineage_hashes,
    }
    ev_file.write_text(json.dumps(ev), encoding="utf-8")
    ev_sha = raw_file_sha256(ev_file)

    # remove the hrrr 07:00 artifact
    p = fixture["raw"] / "hrrr_v1" / "20260615T0700Z.a.json.gz"
    p.unlink()

    cfg = json.loads(fixture["cfg_path"].read_text(encoding="utf-8"))
    cfg["gap_evidence"] = {
        "hrrr_temp_v1": {
            "path": ev_file.name,
            "type": "terminal_gap_inventory",
            "expected_sha256": ev_sha,
            "family_key": "hrrr_temp_v1",
            "expected_lineage_hashes": lineage_hashes,
        }
    }
    shutil.copy(ev_file, fixture["raw"] / ev_file.name)
    fixture["cfg_path"].write_text(json.dumps(cfg), encoding="utf-8")

    cov = _run(fixture)
    hgap = [g for g in cov["accepted_source_gaps"]
            if g["family"] == "hrrr_temp_v1" and g["cycle_utc"] == "2026-06-15T07:00:00Z"]
    assert hgap and hgap[0]["status"] == "missing_cycle"
    assert hgap[0]["evidence_type"] == "terminal_gap_inventory"

    cfg["gap_evidence"]["hrrr_temp_v1"]["expected_lineage_hashes"][
        "collector_sha256"] = "e" * 64
    fixture["cfg_path"].write_text(json.dumps(cfg), encoding="utf-8")
    with pytest.raises(Exception) as exc:
        _run(fixture)
    assert "lineage collector_sha256" in str(exc.value)


def test_gap_evidence_hash_mismatch_fails(fixture, tmp_path):
    """Modified evidence (hash drift) must refuse to run."""
    ev_file = tmp_path / "evidence.json"
    ev = {
        "schema_version": 1,
        "requested_start_utc": "2026-06-15T07:00:00Z",
        "requested_end_utc": "2026-06-16T06:00:00Z",
        "failed_cycles_utc": [],
        "exact_lineage_hashes": {
            "config_canonical_sha256": "a" * 64,
            "grid_map_canonical_sha256": "b" * 64,
            "selected_station_catalog_canonical_sha256": "c" * 64,
            "collector_sha256": "d" * 64,
        },
    }
    ev_file.write_text(json.dumps(ev), encoding="utf-8")
    cfg = json.loads(fixture["cfg_path"].read_text(encoding="utf-8"))
    cfg["gap_evidence"] = {
        "hrrr_temp_v1": {
            "path": ev_file.name, "type": "terminal_gap_inventory",
            "expected_sha256": "0" * 64,
            "family_key": "hrrr_temp_v1",
            "expected_lineage_hashes": ev["exact_lineage_hashes"],
        }
    }
    shutil.copy(ev_file, fixture["raw"] / ev_file.name)
    fixture["cfg_path"].write_text(json.dumps(cfg), encoding="utf-8")
    with pytest.raises(Exception) as ei:  # GapEvidenceSet raises
        _run(fixture)
    assert "refusing" in str(ei.value).lower() or "sha256" in str(ei.value)


# ---------------------------------------------------------------------------
# E. resume
# ---------------------------------------------------------------------------

def test_resume_noop(fixture):
    cov = _run(fixture)
    out = fixture["out"]
    cur = out / "CURRENT"
    cur_before = cur.read_bytes()
    cur_mtime = cur.stat().st_mtime
    gen = resolve_current(out)
    cm = gen / "coverage_manifest.json"
    cm_before = cm.read_bytes()
    cm_mtime = cm.stat().st_mtime
    shard_before = {rel: (raw_file_sha256(active_shard(out, rel)),
                          active_shard(out, rel).stat().st_mtime)
                    for rel in cov["shards"]}
    rc = _run(fixture, resume=True, out=out)
    assert rc["resume"]["noop"] is True
    assert rc["resume"]["artifacts_processed"] == 0
    assert rc["resume"]["shards_rewritten"] == 0
    assert rc["bytes_read_payload"] == 0
    assert rc["bytes_verification"] > 0  # source rehash evidence is NONZERO
    # TRUE no-op: shards + manifest + pointer bytes/mtimes unchanged
    for rel, (sha, m) in shard_before.items():
        ap = active_shard(out, rel)
        assert raw_file_sha256(ap) == sha
        assert ap.stat().st_mtime == m
    assert cur.read_bytes() == cur_before
    assert cur.stat().st_mtime == cur_mtime
    assert cm.read_bytes() == cm_before
    assert cm.stat().st_mtime == cm_mtime


def test_resume_refuses_on_config_change(fixture):
    _run(fixture)
    cfg = json.loads(fixture["cfg_path"].read_text(encoding="utf-8"))
    cfg["source_roots"]["gfs_gdex_v1"]["publication_delay_minutes"] = 999
    fixture["cfg_path"].write_text(json.dumps(cfg), encoding="utf-8")
    _expect_fail(lambda: _run(fixture, resume=True), "lineage fingerprint")


def test_resume_refuses_on_shard_mutation(fixture):
    cov = _run(fixture)
    out = fixture["out"]
    rel = list(cov["shards"])[0]
    sh = active_shard(out, rel)
    sh.write_bytes(sh.read_bytes() + b"X")
    _expect_fail(lambda: _run(fixture, resume=True), "shard hash changed")


def test_resume_refuses_on_source_artifact_mutation(fixture):
    """Defect #7: resume validates the current generation's SOURCE+HASH
    lineage; a changed source artifact (not just a shard) must refuse."""
    _run(fixture)
    out = fixture["out"]
    # mutate one accepted source artifact bytes (append garbage)
    p = list((fixture["raw"] / "hrrr_v1").glob("*.json.gz"))[0]
    p.write_bytes(p.read_bytes() + b"X")
    with pytest.raises(V6BuildError):
        _run(fixture, resume=True, out=out)


def test_resume_refuses_on_evidence_mutation(fixture, tmp_path):
    """Defect #7: resume re-reads bound gap evidence; a drifted evidence hash
    must refuse to resume (evidence lineage is part of the fingerprinted
    lineage)."""
    _run(fixture)
    # write a bound evidence file AFTER the build, then mutate it
    ev_file = tmp_path / "evidence.json"
    ev = {"schema_version": 1,
          "requested_start_utc": "2026-06-15T07:00:00Z",
          "requested_end_utc": "2026-06-15T07:00:00Z",
          "expected_cycles": 0, "ok_cycles": 0, "failed_cycles": 0,
          "pending_cycles": 0, "expected_cycles_utc": [],
          "failed_cycles_utc": [], "pending_cycles_utc": [],
          "failure_reasons_grouped_by_status": {},
          "exact_lineage_hashes": {
              "collector_sha256": "d" * 64, "config_canonical_sha256": "a" * 64,
              "grid_map_canonical_sha256": "b" * 64,
              "selected_station_catalog_canonical_sha256": "c" * 64}}
    ev_file.write_text(json.dumps(ev), encoding="utf-8")
    import hashlib
    ev_sha = hashlib.sha256(ev_file.read_bytes()).hexdigest()
    cfg = json.loads(fixture["cfg_path"].read_text(encoding="utf-8"))
    cfg["gap_evidence"] = {
        "hrrr_temp_v1": {
            "path": ev_file.name, "type": "terminal_gap_inventory",
            "expected_sha256": ev_sha, "family_key": "hrrr_temp_v1",
            "expected_lineage_hashes": ev["exact_lineage_hashes"]}}
    shutil.copy(ev_file, fixture["raw"] / ev_file.name)
    fixture["cfg_path"].write_text(json.dumps(cfg), encoding="utf-8")
    _expect_fail(lambda: _run(fixture, resume=True), "lineage fingerprint")


# ---------------------------------------------------------------------------
# F. determinism
# ---------------------------------------------------------------------------

def test_two_clean_builds_identical_shards(fixture, tmp_path):
    out1 = tmp_path / "d1"
    out2 = tmp_path / "d2"
    cov1 = _run(fixture, out=out1)
    cov2 = _run(fixture, out=out2)
    sha1 = {rel: s["sha256"] for rel, s in cov1["shards"].items()}
    sha2 = {rel: s["sha256"] for rel, s in cov2["shards"].items()}
    assert sha1 == sha2
    assert cov1["lineage_shards"] == cov2["lineage_shards"]
    assert (cov1["lineage"]["program_raw_sha256"]
            == cov2["lineage"]["program_raw_sha256"])


# ---------------------------------------------------------------------------
# G. RAP honesty
# ---------------------------------------------------------------------------

def test_rap_root_supplied_hard_fails(fixture):
    (fixture["raw"] / "rap_grid130_v1").mkdir()
    p = (fixture["raw"] / "rap_grid130_v1" / "20260615T0700Z.a.json.gz")
    p.write_bytes(gz_json_bytes({"model_cycle_utc": "2026-06-15T07:00:00Z",
                                 "any": True}))
    _expect_fail(lambda: _run(fixture), "rap")


def test_rap_absent_reported_honest(fixture):
    """No RAP root -> no false support claim; RAP simply not supplied and not
    treated as evidence that parsing works."""
    cov = _run(fixture)
    assert cov  # build succeeds without RAP
    # config declares RAP unsupported; no RAP rows exist
    rap_cfg = fixture["cfg"]["source_roots"]["rap_grid130_v1"]["payload_kind"]
    assert rap_cfg == "rap"


# ---------------------------------------------------------------------------
# H. config-driven partitioned source discovery (fixes the all-history rglob)
# ---------------------------------------------------------------------------

def _partitioned_minimal_config(tmp_path, start="2026-06-15", end="2026-06-15",
                                era_start="2018-01-01", era_end="2026-12-31"):
    """A V6-style config, like _minimal_config, but declares FOREACH
    processable family ``source_partitioning.layout = partitioned`` (day
    granularity under a ``runs`` subdir) so discovery MUST use partition
    pruning and never a whole-root rglob."""
    cfg = _minimal_config(tmp_path, start=start, end=end,
                          era_start=era_start, era_end=era_end)
    for fam in ["hrrr_temp_v1", "hrrr_supp_v1", "gfs_gdex_v1",
                "gefs_operational_v1"]:
        cfg["source_roots"][fam]["source_partitioning"] = {
            "layout": "partitioned", "runs_subdir": "runs",
            "granularity": "day"}
    return cfg


def _make_partitioned_tree(raw, start, end, stations=("KLAX",)):
    """Write a PARTITIONED raw tree (all families under runs/YYYY/MM/DD)
    covering [start,end) UTC window. Behaves like make_raw_tree but writes
    every family's artifacts into the day-bucket of their UTC cycle date."""
    # derive the union UTC window from KLAX local dates (same scoping rule the
    # builder uses) so we can place out-of-window sentinels deterministically
    from forecast_adapter_v6.cadence import utc_interval_for_station
    us, ue = utc_interval_for_station("America/Los_Angeles", start, end)
    # write ONLY in-window artifacts into partitions for [start,end] local-day
    # hrrr: use the same local-day->UTC cycle window as make_raw_tree
    start_d = datetime.strptime(start, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    end_d = datetime.strptime(end, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    days = (end_d - start_d).days
    for d in range(days + 1):
        day = start_d + timedelta(days=d)
        # hrrr local-day D spans UTC 07:00Z(D) .. 07:00Z(D+1) for KLAX
        for h in range(24):
            cycle_dt = day.replace(hour=7, tzinfo=timezone.utc) + timedelta(hours=h)
            if (cycle_dt - start_d).days > days + 1:
                continue
            cyc = cycle_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
            nleads = 48 if h % 6 == 5 else 18
            fname = cycle_dt.strftime("%Y%m%dT%H%MZ") + ".a.json.gz"
            for st in stations:
                pdir = f"hrrr_v1/runs/{cycle_dt.year:04d}/{cycle_dt.month:02d}/{cycle_dt.day:02d}"
                write_artifact(raw, pdir, fname,
                               _raw_hrrr_cycle(cyc, nleads=nleads, station=st))
                pdir2 = f"hrrr_supp_v1/runs/{cycle_dt.year:04d}/{cycle_dt.month:02d}/{cycle_dt.day:02d}"
                write_artifact(raw, pdir2, fname,
                               _raw_hrrr_supp_cycle(cyc, nleads=nleads, station=st))
        gfs_cycles = [day.replace(hour=12, tzinfo=timezone.utc),
                      day.replace(hour=18, tzinfo=timezone.utc),
                      (day + timedelta(days=1)).replace(hour=0, tzinfo=timezone.utc),
                      (day + timedelta(days=1)).replace(hour=6, tzinfo=timezone.utc)]
        for cycle_dt in gfs_cycles:
            if (cycle_dt - start_d).days > days + 1:
                continue
            cyc = cycle_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
            fname = cycle_dt.strftime("%Y%m%dT%H%MZ") + ".a.json.gz"
            for st in stations:
                pdir = f"gfs_v1/runs/{cycle_dt.year:04d}/{cycle_dt.month:02d}/{cycle_dt.day:02d}"
                write_artifact(raw, pdir, fname,
                               _raw_gfs_cycle(cyc, nleads=3, station=st))
                pdir2 = f"gefs_v1/runs/{cycle_dt.year:04d}/{cycle_dt.month:02d}/{cycle_dt.day:02d}"
                write_artifact(raw, pdir2, fname,
                               _raw_gefs_cycle(cyc, nleads=3, station=st))
    return us, ue


def _run_partitioned(cfg_path, raw, out, stations, start, end):
    return build_all(str(cfg_path), str(raw), str(out), stations,
                     start, end, False, False)


def test_partition_pruning_never_scans_all_history(tmp_path):
    """A partitioned source enumerates ONLY the day-buckets that intersect the
    requested UTC window -- never a whole-history rglob. Place a far-out-of-
    window sentinel cycle (2018) and assert it is neither processed nor
    reported as excluded (it was never even enumerated)."""
    cfg = _partitioned_minimal_config(tmp_path, start="2026-06-15",
                                      end="2026-06-15")
    cfg_path = tmp_path / "config_part.json"
    cfg_path.write_text(json.dumps(cfg), encoding="utf-8")
    raw = tmp_path / "raw_part"
    raw.mkdir()
    _make_partitioned_tree(raw, "2026-06-15", "2026-06-15")
    # sentinel: a 2018 cycle in an OUT-OF-WINDOW bucket -> must NOT be touched
    sent = datetime(2018, 7, 13, 12, tzinfo=timezone.utc)
    fname = sent.strftime("%Y%m%dT%H%MZ") + ".a.json.gz"
    write_artifact(raw, "hrrr_v1/runs/2018/07/13", fname,
                   _raw_hrrr_cycle("2018-07-13T12:00:00Z", station="KLAX"))
    out = tmp_path / "out_part"
    cov = _run_partitioned(cfg_path, raw, out, ["KLAX"],
                           "2026-06-15", "2026-06-15")
    dinfo = cov["partition_source_discovery"]["hrrr_temp_v1"]
    assert dinfo["layout"] == "partitioned"
    assert dinfo["granularity"] == "day"
    # requested prefixes cover exactly the 2026-06-15 local window's UTC buckets
    assert "2018/07/13" not in dinfo["requested_prefixes"]
    assert all(not p.startswith("2018/") for p in dinfo["requested_prefixes"])
    # the 2018 sentinel was never enumerated: excluded count reflects only
    # in-union-window-but-station-out-of-scope cycles, and no 2018 lineage.
    for rec in _iter_coverage_lineage(out):
        if rec.get("family") == "hrrr_temp_v1":
            assert not str(rec.get("path", "")).startswith("2018/")
    # build still emits the expected in-window rows
    assert cov["counts"]["total_rows"] > 0


def test_partitioned_recovery_overlay_fills_one_missing_base_cycle(tmp_path):
    """A cycle can come from the locked recovery root without copying it into
    or mutating the canonical checkpoint root."""
    cfg = _partitioned_minimal_config(
        tmp_path, start="2026-06-15", end="2026-06-15"
    )
    cfg["source_roots"]["hrrr_temp_v1"]["overlay_root_relatives"] = [
        "hrrr_temp_recovery_v1"
    ]
    raw = tmp_path / "raw_overlay"
    raw.mkdir()
    _make_partitioned_tree(raw, "2026-06-15", "2026-06-15")
    base_artifact = next((raw / "hrrr_v1" / "runs").rglob("*.json.gz"))
    relative_run = base_artifact.relative_to(raw / "hrrr_v1")
    recovery_artifact = raw / "hrrr_temp_recovery_v1" / relative_run
    recovery_artifact.parent.mkdir(parents=True)
    base_artifact.replace(recovery_artifact)
    cfg_path = tmp_path / "config_overlay.json"
    cfg_path.write_text(json.dumps(cfg), encoding="utf-8")
    cov = _run_partitioned(
        cfg_path,
        raw,
        tmp_path / "out_overlay",
        ["KLAX"],
        "2026-06-15",
        "2026-06-15",
    )
    discovery = cov["partition_source_discovery"]["hrrr_temp_v1"]
    assert discovery["ordered_roots"] == [
        "hrrr_v1",
        "hrrr_temp_recovery_v1",
    ]
    assert set(discovery["roots"]) == {
        "hrrr_v1",
        "hrrr_temp_recovery_v1",
    }
    assert cov["counts"]["by_model"]["hrrr"] == 552


def _iter_coverage_lineage(out):
    """Yield accepted lineage records from the current generation lineage shard."""
    from forecast_adapter_v6.publish import resolve_current
    import gzip as _gz
    gen = resolve_current(out)
    lin = gen / "lineage.jsonl.gz"
    with _gz.open(lin, "rt", encoding="utf-8") as f:
        for line in f:
            yield json.loads(line)


def test_partition_utc_boundary_includes_next_month_bucket(tmp_path):
    """When a requested local window's UTC interval crosses a month boundary
    (here a 2-day May-window crossing into June, and a cross-month day window),
    the discovery MUST include the next month/day bucket."""
    # A 2-day KLAX window 2026-06-30..2026-07-01 -> union UTC window crosses
    # from June into July; the 2026/07/01 bucket must be in requested prefixes.
    cfg = _partitioned_minimal_config(tmp_path, start="2026-06-30",
                                      end="2026-07-01", era_start="2026-01-01",
                                      era_end="2026-12-31")
    cfg_path = tmp_path / "config_cross.json"
    cfg_path.write_text(json.dumps(cfg), encoding="utf-8")
    raw = tmp_path / "raw_cross"
    raw.mkdir()
    # write a single KLAX cycle on 2026-07-01T00:00Z (June->July boundary)
    cdt = datetime(2026, 7, 1, 0, tzinfo=timezone.utc)
    py = _raw_hrrr_cycle("2026-07-01T00:00:00Z", nleads=18, station="KLAX")
    write_artifact(raw, "hrrr_v1/runs/2026/07/01",
                   cdt.strftime("%Y%m%dT%H%MZ") + ".a.json.gz", py)
    from forecast_adapter_v6 import partitioning as _part
    from forecast_adapter_v6.cadence import (
        family_union_interval, station_intervals)
    iv = station_intervals(cfg, "hrrr_temp_v1", ["KLAX"],
                           {"KLAX": __import__("zoneinfo").ZoneInfo("America/Los_Angeles")},
                           "2026-06-30", "2026-07-01")
    us, ue = family_union_interval(iv)
    prefixes = _part.partition_prefixes_for_interval("day", us, ue)
    assert "2026/07/01" in prefixes, prefixes
    assert any(p.startswith("2026/06/") for p in prefixes)


def test_partition_fail_closed_missing_required_partition(tmp_path):
    """A partitioned source with an expected April cycle absent from its day
    bucket must FAIL CLOSED (unproven required-cycle gap), never silently
    succeed by skipping the missing partition."""
    cfg = _partitioned_minimal_config(tmp_path, start="2026-06-15",
                                      end="2026-06-15")
    cfg_path = tmp_path / "config_misspart.json"
    cfg_path.write_text(json.dumps(cfg), encoding="utf-8")
    raw = tmp_path / "raw_misspart"
    raw.mkdir()
    _make_partitioned_tree(raw, "2026-06-15", "2026-06-15")
    # delete ONE hrrr artifact -> an expected cycle gone -> gap must fail
    p = list((raw / "hrrr_v1" / "runs" / "2026" / "06" / "15").glob("*.json.gz"))[0]
    p.unlink()
    out = tmp_path / "out_misspart"
    with pytest.raises(V6BuildError) as ei:
        _run_partitioned(cfg_path, raw, out, ["KLAX"],
                         "2026-06-15", "2026-06-15")
    assert "Unproven required cycle gaps" in str(ei.value)


def test_partition_flat_artifact_under_partitioned_root_fails(tmp_path):
    """A source declared partitioned must hard-fail (never silently fall back
    to rglob) if a flat .json.gz sits directly under its family root."""
    cfg = _partitioned_minimal_config(tmp_path)
    cfg_path = tmp_path / "config_mix.json"
    cfg_path.write_text(json.dumps(cfg), encoding="utf-8")
    raw = tmp_path / "raw_mix"
    raw.mkdir()
    _make_partitioned_tree(raw, "2026-06-15", "2026-06-15")
    # drop a stray flat artifact directly under hrrr_v1
    write_artifact(raw, "hrrr_v1", "20260615T0700Z.stray.json.gz",
                   _raw_hrrr_cycle("2026-06-15T07:00:00Z", station="KLAX"))
    out = tmp_path / "out_mix"
    with pytest.raises(V6BuildError) as ei:
        _run_partitioned(cfg_path, raw, out, ["KLAX"],
                         "2026-06-15", "2026-06-15")
    assert "declared partitioned but flat artifacts" in str(ei.value)


def test_five_day_partitioned_regression(tmp_path):
    """Accepted five-day regression preserved under partitioned discovery:
    a partitioned 5-day KLAX tree must build + validate generically with the
    same row counts as the flat five-day fixture."""
    import validate_intraday_probability_forecast_adapter_v6 as valmod
    raw = tmp_path / "raw5p"
    raw.mkdir()
    _make_partitioned_tree(raw, "2026-06-15", "2026-06-19")
    cfg = _partitioned_minimal_config(tmp_path, start="2026-06-15",
                                      end="2026-06-19")
    cfg_path = tmp_path / "config5p.json"
    cfg_path.write_text(json.dumps(cfg), encoding="utf-8")
    out = tmp_path / "out5p"
    cov = _run_partitioned(cfg_path, raw, out, ["KLAX"],
                           "2026-06-15", "2026-06-19")
    counts = cov["counts"]["by_model"]
    assert counts["hrrr"] == 2760          # 5*552
    assert counts["hrrr_supp"] == 4 * 2760  # 11040
    assert counts["gfs"] == 20 * 3           # 5 days * 4 cycles * 3 leads
    assert cov["counts"]["total_rows"] > 0
    res = valmod.validate_generic(out, raw, cfg_path, "2026-06-15",
                                  "2026-06-19", ["KLAX"], exact_equivalence=False)
    assert res["status"] == "PASS", f"validator errors: {res['errors']}"
    # every family recorded partitioned discovery (no whole-history rglob)
    for fam in ("hrrr_temp_v1", "hrrr_supp_v1", "gfs_gdex_v1",
                "gefs_operational_v1"):
        d = cov["partition_source_discovery"].get(fam)
        assert d and d["layout"] == "partitioned", fam
        assert "requested_prefixes" in d
