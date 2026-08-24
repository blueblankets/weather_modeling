"""V6 payload row builders with fail-closed per-artifact validation.

Every builder validates the payload against the configured source profile AND
the configured physical value ranges. Any violation raises ValueError, which
the orchestrator converts into a fail-closed abort (nonzero exit, no publish).
"""

import math
from datetime import timedelta

from .schema import (
    fmt_cycle,
    make_grid_identity_family,
    parse_iso_utc_strict,
)


def canonical_key(row):
    return (
        row["model"], row["member"], row["station"], row["cycle_utc"],
        row["forecast_hour"], row["valid_time_utc"], row["variable"],
        row["source_grid_identity_sha256"], row["grid_x"], row["grid_y"],
    )


# ---- value range enforcement -------------------------------------------------

def _check_range(cfg_src, canonical_var, value):
    """Enforce the configured physical range for a canonical variable.

    Config ranges are expressed per raw field under keys like range_degF /
    range_ms / range_pct in the variable_mapping. We locate the range whose
    unit marker matches the canonical variable and raise on violation.
    """
    mapping = cfg_src.get("variable_mapping", {}) or {}
    for raw_field, m in mapping.items():
        if m.get("canonical_variable") != canonical_var:
            continue
        lo = hi = None
        for k, v in m.items():
            if k.startswith("range_") and isinstance(v, list) and len(v) == 2:
                lo, hi = float(v[0]), float(v[1])
                break
        if lo is None or math.isnan(lo):
            # no configured range for this variable
            return
        if not (lo <= value <= hi):
            raise ValueError(
                f"{canonical_var} value {value} out of configured range "
                f"[{lo}, {hi}]"
            )
        return
    # Variable not in mapping (e.g. no mapping entry) -> no range to enforce.
    return


def _require_finite(cfg_src, canonical_var, value, context):
    value = float(value)
    if not math.isfinite(value):
        raise ValueError(f"{context}: non-finite {canonical_var} value {value}")
    _check_range(cfg_src, canonical_var, value)
    return value


def _common_row(cfg_src, model, station, cycle_utc, forecast_hour,
                valid_time_utc, variable, member, value, unit,
                grid_identity, grid_x, grid_y, grid_lat, grid_lon,
                cfg_hash, collector_hash, rel_path, artifact_sha):
    delay_mins = float(cfg_src["publication_delay_minutes"])
    cycle_dt = parse_iso_utc_strict(cycle_utc)
    assumed_avail = fmt_cycle(cycle_dt + timedelta(minutes=delay_mins))
    return {
        "model": model,
        "station": station,
        "cycle_utc": cycle_utc,
        "forecast_hour": int(forecast_hour),
        "valid_time_utc": valid_time_utc,
        "variable": variable,
        "member": member,
        "value": value,
        "unit": unit,
        "source_grid_identity_sha256": grid_identity,
        "grid_identity_basis": cfg_src["grid_identity_basis"],
        "grid_x": str(grid_x),
        "grid_y": str(grid_y),
        "grid_lat": str(grid_lat),
        "grid_lon": str(grid_lon),
        "source_config_canonical_sha256": cfg_hash,
        "availability_certified": "false",
        "availability_method": "configured_delay_assumption",
        "assumed_available_at_utc": assumed_avail,
        "certified_available_at_utc": "",
        "assumed_delay_minutes": str(int(delay_mins)),
        "source_collection_id": cfg_src["collection_id"],
        "source_artifact_path": rel_path,
        "source_artifact_sha256": artifact_sha,
        "collector_sha256": collector_hash,
    }


def _require_station(data, station):
    st_recs = [s for s in data.get("stations", []) if s.get("station") == station]
    if not st_recs:
        raise ValueError(
            f"Missing requested station {station} in payload cycle "
            f"{data.get('model_cycle_utc')}"
        )
    return st_recs[0]


def _validate_lead_valid_times(data, cycle_dt, context):
    payload_fh = data.get("forecast_hours", [])
    payload_vt = data.get("forecast_valid_times_utc", [])
    if len(payload_fh) != len(payload_vt):
        raise ValueError(
            f"{context}: forecast_hours({len(payload_fh)}) != "
            f"valid_times({len(payload_vt)})"
        )
    for i, f_hour in enumerate(payload_fh):
        valid_dt = cycle_dt + timedelta(hours=int(f_hour))
        expected_vt = parse_iso_utc_strict(payload_vt[i])
        if abs((valid_dt - expected_vt).total_seconds()) > 1.0:
            raise ValueError(
                f"{context}: valid-time mismatch lead {f_hour}: "
                f"computed={fmt_cycle(valid_dt)} payload={payload_vt[i]}"
            )
    return payload_fh, payload_vt


def build_hrrr_temp_rows(data, cfg_src, station, rel_path, artifact_sha,
                         collected):
    cycle_str = data.get("model_cycle_utc")
    cycle_dt = parse_iso_utc_strict(cycle_str)
    payload_fh, _ = _validate_lead_valid_times(data, cycle_dt, "hrrr_temp")
    st_obj = _require_station(data, station)
    temps = st_obj.get("temperature_2m_f", [])
    if len(payload_fh) != len(temps):
        raise ValueError(
            f"hrrr_temp {cycle_str}: forecast_hours({len(payload_fh)}) != "
            f"temps({len(temps)})"
        )
    cfg_hash = _required_hash(data, cfg_src, "config_canonical_sha256", "hrrr_temp")
    collector_hash = _required_hash(data, cfg_src, "collector_sha256", "hrrr_temp")
    grid_hash = _required_hash(data, cfg_src, "grid_map_canonical_sha256",
                               "hrrr_temp")
    rows = []
    for i, f_hour in enumerate(payload_fh):
        temp_f = _require_finite(cfg_src, "temperature_2m", temps[i],
                                 f"hrrr_temp {cycle_str} lead {f_hour}")
        valid_dt = cycle_dt + timedelta(hours=int(f_hour))
        rows.append(_common_row(
            cfg_src, "hrrr", station, fmt_cycle(cycle_dt), f_hour,
            fmt_cycle(valid_dt), "temperature_2m", "", round(temp_f, 2),
            "degF", grid_hash, st_obj.get("grid_x", ""),
            st_obj.get("grid_y", ""), st_obj.get("grid_lat", ""),
            st_obj.get("grid_lon", ""), cfg_hash, collector_hash,
            rel_path, artifact_sha))
    return rows


def build_hrrr_supp_rows(data, cfg_src, station, rel_path, artifact_sha,
                         collected):
    # Fail closed: temperature must never appear in supplemental payloads.
    declared_vars = set(data.get("source_variables", [])) | set(
        data.get("variable_names", []))
    forbidden = set(cfg_src.get("forbidden_variables", []))
    hit = declared_vars & forbidden
    if hit:
        raise ValueError(
            f"hrrr_supp {data.get('model_cycle_utc')}: temperature variable "
            f"present in supplemental payload: {sorted(hit)}"
        )
    cycle_str = data.get("model_cycle_utc")
    cycle_dt = parse_iso_utc_strict(cycle_str)
    payload_fh, _ = _validate_lead_valid_times(data, cycle_dt, "hrrr_supp")
    st_obj = _require_station(data, station)
    for key in st_obj.keys():
        if key in forbidden:
            raise ValueError(
                f"hrrr_supp {cycle_str}: temperature field {key!r} in station "
                f"supplemental record"
            )
    cfg_hash = _required_hash(data, cfg_src, "config_canonical_sha256", "hrrr_supp")
    collector_hash = _required_hash(data, cfg_src, "collector_sha256", "hrrr_supp")
    grid_hash = _required_hash(data, cfg_src, "grid_map_canonical_sha256",
                               "hrrr_supp")
    var_mapping = cfg_src.get("variable_mapping", {})
    rows = []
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
            val = _require_finite(cfg_src, canonical_var, values[i],
                                  f"hrrr_supp {cycle_str} {raw_field}")
            valid_dt = cycle_dt + timedelta(hours=int(f_hour))
            rows.append(_common_row(
                cfg_src, "hrrr_supp", station, fmt_cycle(cycle_dt), f_hour,
                fmt_cycle(valid_dt), canonical_var, "", round(float(val), rnd),
                unit, grid_hash, st_obj.get("grid_x", ""),
                st_obj.get("grid_y", ""), st_obj.get("grid_lat", ""),
                st_obj.get("grid_lon", ""), cfg_hash, collector_hash,
                rel_path, artifact_sha))
    return rows


def build_gfs_rows(data, cfg_src, station, rel_path, artifact_sha, collected):
    cycle_str = data.get("model_cycle_utc")
    cycle_dt = parse_iso_utc_strict(cycle_str)
    payload_fh, _ = _validate_lead_valid_times(data, cycle_dt, "gfs")
    st_obj = _require_station(data, station)
    temps = st_obj.get("temperature_2m_f", [])
    if len(payload_fh) != len(temps):
        raise ValueError(
            f"gfs {cycle_str}: forecast_hours({len(payload_fh)}) != "
            f"temps({len(temps)})"
        )
    cfg_hash = _required_hash(data, cfg_src, "config_canonical_sha256", "gfs")
    collector_hash = _required_hash(data, cfg_src, "collector_sha256", "gfs")
    grid_identity = make_grid_identity_family(data)
    grid_x_src = cfg_src.get("grid_x_from")
    grid_y_src = cfg_src.get("grid_y_from")
    grid_x = str(st_obj.get(grid_x_src, "")) if grid_x_src else ""
    grid_y = str(st_obj.get(grid_y_src, "")) if grid_y_src else ""
    rows = []
    for i, f_hour in enumerate(payload_fh):
        temp_f = _require_finite(cfg_src, "temperature_2m", temps[i],
                                 f"gfs {cycle_str} lead {f_hour}")
        valid_dt = cycle_dt + timedelta(hours=int(f_hour))
        rows.append(_common_row(
            cfg_src, "gfs", station, fmt_cycle(cycle_dt), f_hour,
            fmt_cycle(valid_dt), "temperature_2m", "", round(temp_f, 2),
            "degF", grid_identity, grid_x, grid_y, st_obj.get("grid_lat", ""),
            st_obj.get("grid_lon", ""), cfg_hash, collector_hash,
            rel_path, artifact_sha))
    return rows


def build_gefs_rows(data, cfg_src, station, rel_path, artifact_sha, collected):
    cycle_str = data.get("model_cycle_utc")
    cycle_dt = parse_iso_utc_strict(cycle_str)
    payload_fh, _ = _validate_lead_valid_times(data, cycle_dt, "gefs")
    st_obj = _require_station(data, station)
    cfg_hash = _required_hash(data, cfg_src, "config_canonical_sha256", "gefs")
    collector_hash = _required_hash(data, cfg_src, "collector_sha256", "gefs")
    grid_identity = make_grid_identity_family(data)
    member_field = cfg_src.get("member_array_field")
    mb_dict = st_obj.get(member_field, {})
    cycle_members = sorted(mb_dict.keys())
    if collected is not None:
        collected["gefs"]["cycles"].append(cycle_str)
        collected["gefs"]["per_cycle_members"][cycle_str] = cycle_members
        collected["gefs"]["members_seen"].update(cycle_members)
        collected["gefs"]["generations"].add(data.get("model_generation", ""))
    grid_x_src = cfg_src.get("grid_x_from")
    grid_y_src = cfg_src.get("grid_y_from")
    grid_x = str(st_obj.get(grid_x_src, "")) if grid_x_src else ""
    if grid_y_src and grid_y_src != "__none__":
        grid_y = str(st_obj.get(grid_y_src, ""))
    else:
        grid_y = ""
    rows = []
    for member_id in sorted(mb_dict.keys()):
        member_str = str(member_id)
        temps = mb_dict[member_id]
        if len(temps) != len(payload_fh):
            raise ValueError(
                f"gefs {cycle_str}: member {member_str} temps({len(temps)}) "
                f"!= forecast_hours({len(payload_fh)})"
            )
        for i, f_hour in enumerate(payload_fh):
            temp_f = _require_finite(cfg_src, "temperature_2m", temps[i],
                                     f"gefs {cycle_str} member {member_str}")
            valid_dt = cycle_dt + timedelta(hours=int(f_hour))
            rows.append(_common_row(
                cfg_src, "gefs", station, fmt_cycle(cycle_dt), f_hour,
                fmt_cycle(valid_dt), "temperature_2m", member_str,
                round(temp_f, 2), "degF", grid_identity, grid_x, grid_y,
                st_obj.get("grid_lat", ""), st_obj.get("grid_lon", ""),
                cfg_hash, collector_hash, rel_path, artifact_sha))
    return rows


def _required_hash(data, cfg_src, field, ctx):
    """Require a nonempty lineage hash on the payload and return it.

    Fail-closed: the hash must be present and nonempty. Matches the V4/raw
    collectors which record config/grid/collector hashes on every payload.
    """
    val = data.get(field, "")
    if not val or not isinstance(val, str) or len(val) < 16:
        raise ValueError(
            f"{ctx} {data.get('model_cycle_utc')}: missing or empty {field}"
        )
    return val
