"""Collect the minimal native forecast slice for residual-innovation V2.

No labels are read here.  The collector plans requests from exact-05 local
decisions and already-normalized Page-2 observations, then stores immutable
per-request JSON cache records.  It deliberately uses native hourly HRRR/GFS
for time alignment while preserving the parent's 3-hour GFS and 3-hour GEFS
lead lattices for the fixed C0 feature surface.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import math
import os
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any, Callable
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]
RESEARCH = ROOT / "scripts/research"
if str(RESEARCH) not in sys.path:
    sys.path.insert(0, str(RESEARCH))

import collect_gefs_operational_every_cycle_v1 as gefs  # noqa: E402
import collect_gfs_aws_range_retry_v2 as gfs  # noqa: E402
import collect_hrrr_grib_range_retry_v3 as hrrr  # noqa: E402
import collect_hrrr_zarr_every_cycle_v1 as hrrr_base  # noqa: E402
import build_intraday_probability_panel_v2 as panel  # noqa: E402


DEFAULT_CONFIG = ROOT / "configs/intraday_probability_residual_innovation_v2.json"
GFS_CONFIG = ROOT / "configs/gfs_gdex_every_cycle_v1.json"
GEFS_CONFIG = ROOT / "configs/gefs_operational_every_cycle_v1.json"
HRRR_CONFIG = ROOT / "configs/hrrr_zarr_every_cycle_v1.json"
GRID_MAP = ROOT / "configs/hrrr_zarr_grid_map_v1.json"
STATION_CATALOG = ROOT / "configs/geographic_rich_native_transfer_v1.json"


class V2SourceError(RuntimeError):
    pass


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def parse_utc(text: str) -> datetime:
    value = datetime.fromisoformat(text.replace("Z", "+00:00"))
    if value.tzinfo is None:
        raise V2SourceError("timestamp is not timezone-aware")
    return value.astimezone(timezone.utc)


def utc_text(value: datetime) -> str:
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def floor_cycle(value: datetime, cadence_hours: int) -> datetime:
    value = value.astimezone(timezone.utc).replace(minute=0, second=0, microsecond=0)
    return value.replace(hour=(value.hour // cadence_hours) * cadence_hours)


def selected_cycle(decision: datetime, delay_minutes: int, cadence_hours: int) -> datetime:
    return floor_cycle(decision - timedelta(minutes=delay_minutes), cadence_hours)


def event_bounds(day: str, timezone_name: str) -> tuple[datetime, datetime]:
    tz = ZoneInfo(timezone_name)
    local = date.fromisoformat(day)
    start = datetime.combine(local, time.min, tzinfo=tz).astimezone(timezone.utc)
    end = datetime.combine(local + timedelta(days=1), time.min, tzinfo=tz).astimezone(timezone.utc)
    return start, end


def load_observation_state(config: dict[str, Any], station: str) -> dict[str, dict[str, Any]]:
    tz_name = config["stations"][station]
    start = date.fromisoformat(config["confirmation"]["local_date_start"])
    end = date.fromisoformat(config["confirmation"]["local_date_end"])
    expected = {
        (start + timedelta(days=i)).isoformat() for i in range((end - start).days + 1)
    }
    path = (
        ROOT
        / "data/processed/intraday_probability_residual_innovation_v2/observations"
        / f"observation_records_{station}_2026-07_2026-08.csv.gz"
    )
    if not path.is_file():
        raise V2SourceError(f"missing normalized observation file: {path}")
    manifest_path = (
        ROOT / config["report_root"] / "fresh_observations"
        / f"{station}_PAGE2_NORMALIZATION.json"
    )
    if not manifest_path.is_file():
        raise V2SourceError(f"missing observation normalization manifest: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    expected_output = manifest.get("output", {})
    if (
        manifest.get("verdict") != "PASS"
        or manifest.get("station") != station
        or manifest.get("product") != "page2"
        or manifest.get("history_start_month") != "2026-07"
        or manifest.get("history_end_month") != "2026-08"
        or manifest.get("availability_policy", {}).get("certified") is not False
        or manifest.get("availability_policy", {}).get("method") != "historical_archive_assumed_delay"
        or expected_output.get("relative_path") != path.relative_to(ROOT).as_posix()
        or expected_output.get("sha256") != sha256(path)
        or manifest.get("terminal_ledger_sha256")
        != "c35760a225c5396f3e5faae8c6885c1a6530dc29b7badcc9c34bfa3b6235de2d"
    ):
        raise V2SourceError(f"{station} Page2 observation identity/policy mismatch")
    station_config = {
        "station": station,
        "timezone": tz_name,
    }
    by_date, _ = panel.load_observations(path, station_config, expected)
    # Same frozen QC policy used by the observation-QC V5 panels.
    qc_policy = {
        "policy_id": "causal_isolated_spike_confirmation_v1",
        "lookback_minutes": 10,
        "confirmation_window_minutes": 5,
        "minimum_prior_observations": 3,
        "deviation_from_prior_median_f": 5.0,
        "confirmation_tolerance_f": 2.0,
    }
    result: dict[str, dict[str, Any]] = {}
    tz = ZoneInfo(tz_name)
    for day in sorted(expected):
        decision = datetime.combine(date.fromisoformat(day), time(5, 0), tzinfo=tz).astimezone(timezone.utc)
        day_start, _ = event_bounds(day, tz_name)
        available = [
            row
            for row in by_date.get(day, [])
            if day_start <= row["_observed"] <= decision and row["_available"] <= decision
        ]
        accepted, rejected = panel.apply_observation_quality_policy(available, qc_policy)
        fresh = [
            row for row in accepted
            if (decision - row["_observed"]).total_seconds() <= 3 * 3600
        ]
        if not fresh:
            continue
        current = fresh[-1]
        pairs = [(row["_observed"], row["_value"]) for row in accepted]
        maximum = max(value for _, value in pairs)
        max_time = max(ts for ts, value in pairs if value == maximum)
        result[day] = {
            "station": station,
            "event_local_date": day,
            "decision_time_utc": utc_text(decision),
            "observation_time_utc": utc_text(current["_observed"]),
            "observation_temp_f": float(current["_value"]),
            "max_temp_so_far_f": float(maximum),
            "mins_since_max_temp": (decision - max_time).total_seconds() / 60.0,
            "near_max_count_1f": sum(abs(value - maximum) <= 1.0 for _, value in pairs),
            "temp_slope_30m": panel._slope(pairs, decision, 1800),
            "temp_slope_60m": panel._slope(pairs, decision, 3600),
            "qc_rejected_count": len(rejected),
            "source_product": current.get("source_product", "page2"),
            "source_artifact_sha256": current.get("source_artifact_sha256", ""),
        }
    return result


def _hrrr_select(index_payload: bytes, cycle: datetime, forecast_hour: int, variable: str):
    """HRRR indexed-field selector that additionally supports f00 analysis."""
    text = index_payload.decode("ascii")
    parsed = []
    for raw in text.splitlines():
        fields = raw.strip().split(":")
        if len(fields) < 6:
            continue
        try:
            offset = int(fields[1])
        except ValueError:
            continue
        parsed.append((raw.strip(), offset, fields))
    name, level = hrrr.FIELD_SPECS[variable]
    positions = [
        pos for pos, (_, _, fields) in enumerate(parsed)
        if fields[3].strip() == name and fields[4].strip() == level
    ]
    if len(positions) != 1 or positions[0] + 1 >= len(parsed):
        raise V2SourceError(f"HRRR {variable} candidate count {len(positions)}")
    pos = positions[0]
    line, start, fields = parsed[pos]
    steps = {item.strip() for item in fields[5:]}
    expected = "anl" if forecast_hour == 0 else f"{forecast_hour} hour fcst"
    if fields[2].strip() != f"d={cycle:%Y%m%d%H}" or expected not in steps:
        raise V2SourceError(f"HRRR index identity mismatch {cycle} f{forecast_hour:02d} {variable}")
    return gefs.IndexRecord(line=line, start=start, end=parsed[pos + 1][1] - 1)


def hrrr_request(
    hrrr_config: dict[str, Any], grid_map: dict[str, Any], cycle: datetime,
    forecast_hour: int, variables: list[str]
) -> dict[str, Any]:
    url = hrrr.source_url(cycle, forecast_hour)
    index = gefs.fetch_index(hrrr_config, f"{url}.idx")
    values: dict[str, Any] = {}
    lineage = []
    for variable in variables:
        selected = _hrrr_select(index.payload, cycle, forecast_hour, variable)
        grib = gefs.fetch_range(hrrr_config, url, selected)
        decoded, embedded = hrrr.decode_field(
            grib.payload, variable, grid_map, cycle, forecast_hour
        )
        # Native TMP/DPT are Kelvin; winds m/s and cloud cover percent.
        if variable in {"temperature_2m", "dewpoint_2m"}:
            decoded = {
                station: (float(value) - 273.15) * 9.0 / 5.0 + 32.0
                for station, value in decoded.items()
            }
        else:
            decoded = {station: float(value) for station, value in decoded.items()}
        values[variable] = decoded
        lineage.append({
            "variable": variable,
            "index_url": index.url,
            "index_payload_sha256": index.payload_sha256,
            "selected_index_record": selected.line,
            "grib_url": grib.url,
            "grib_etag": grib.etag,
            "grib_byte_range": grib.byte_range,
            "grib_payload_sha256": grib.payload_sha256,
            "embedded": embedded,
        })
    return {
        "model": "hrrr",
        "cycle_utc": utc_text(cycle),
        "forecast_hour": forecast_hour,
        "valid_time_utc": utc_text(cycle + timedelta(hours=forecast_hour)),
        "values": values,
        "lineage": lineage,
    }


def gfs_request(
    gfs_config: dict[str, Any], stations: dict[str, Any], cycle: datetime, forecast_hour: int
) -> dict[str, Any]:
    lead = gfs.collect_lead(gfs_config, stations, cycle, forecast_hour)
    return {
        "model": "gfs",
        "cycle_utc": utc_text(cycle),
        "forecast_hour": forecast_hour,
        "valid_time_utc": lead["forecast_valid_time_utc"],
        "values": {
            station: float(row["temperature_2m_f"])
            for station, row in lead["station_values"].items()
        },
        "lineage": lead["source_lineage"],
    }


def gefs_request(
    gefs_config: dict[str, Any], stations: dict[str, Any], cycle: datetime,
    member: str, forecast_hour: int
) -> dict[str, Any]:
    generation = gefs.generation_for(gefs_config, cycle)
    lead = gefs.collect_slice(gefs_config, generation, stations, cycle, member, forecast_hour)
    return {
        "model": "gefs",
        "cycle_utc": utc_text(cycle),
        "member": member,
        "forecast_hour": forecast_hour,
        "valid_time_utc": lead["forecast_valid_time_utc"],
        "values": {
            station: float(row["temperature_2m_f"])
            for station, row in lead["station_values"].items()
        },
        "lineage": lead["source_lineage"],
    }


def canonical_bytes(value: Any) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")


def cache_path(root: Path, key: str) -> Path:
    digest = hashlib.sha256(key.encode("ascii")).hexdigest()
    return root / digest[:2] / f"{digest}.json.gz"


def cache_get_or_fetch(root: Path, key: str, function: Callable[[], dict[str, Any]]) -> dict[str, Any]:
    path = cache_path(root, key)
    if path.is_file():
        with gzip.open(path, "rt", encoding="ascii") as handle:
            record = json.load(handle)
        if record.get("request_key") != key or record.get("status") != "ok":
            raise V2SourceError(f"invalid cache record {path}")
        return record["payload"]
    payload = function()
    record = {"request_key": key, "status": "ok", "payload": payload}
    body = canonical_bytes(record)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + f".{os.getpid()}.tmp")
    with temporary.open("wb") as raw:
        with gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as compressed:
            compressed.write(body)
    os.replace(temporary, path)
    return payload


def plan(config: dict[str, Any], states: dict[str, dict[str, dict[str, Any]]]) -> dict[str, Any]:
    requests: dict[str, dict[str, Any]] = {}
    rows = []
    inclusion_ledger = []
    for station in sorted(config["stations"]):
        tz_name = config["stations"][station]
        universe_start = date.fromisoformat(config["confirmation"]["local_date_start"])
        universe_end = date.fromisoformat(config["confirmation"]["local_date_end"])
        for offset in range((universe_end - universe_start).days + 1):
            day = (universe_start + timedelta(days=offset)).isoformat()
            inclusion_ledger.append({
                "station": station,
                "event_local_date": day,
                "included_for_source_collection": day in states[station],
                "exclusion_reason": None if day in states[station] else "no_causal_page2_observation_at_exact05",
            })
        for day, obs in sorted(states[station].items()):
            decision = parse_utc(obs["decision_time_utc"])
            observed = parse_utc(obs["observation_time_utc"])
            _, day_end = event_bounds(day, tz_name)
            hc = selected_cycle(decision, int(config["availability_delay_minutes"]["hrrr"]), 1)
            gc = selected_cycle(decision, int(config["availability_delay_minutes"]["gfs"]), 6)
            ec = selected_cycle(decision, int(config["availability_delay_minutes"]["gefs"]), 6)

            h_future = [
                hour for hour in range(1, 20)
                if decision < hc + timedelta(hours=hour) < day_end
            ]
            # Normal HRRR cycles only retain 18 forecast hours; extended synoptic
            # cycles can provide f19 and are included when relevant.
            if hc.hour not in {0, 6, 12, 18}:
                h_future = [hour for hour in h_future if hour <= 18]
            h_align_hours = sorted({
                int(math.floor((observed - hc).total_seconds() / 3600.0)),
                int(math.ceil((observed - hc).total_seconds() / 3600.0)),
            })
            h_align_hours = [hour for hour in h_align_hours if 0 <= hour <= 19]
            for hour in sorted(set(h_future) | {1} | set(h_align_hours)):
                variables = ["temperature_2m"]
                if hour == 1:
                    variables += ["dewpoint_2m", "u_wind_10m", "v_wind_10m", "total_cloud_cover"]
                key = f"hrrr|{utc_text(hc)}|{hour}|{','.join(variables)}"
                requests[key] = {"kind": "hrrr", "cycle": hc, "hour": hour, "variables": variables}

            g_parent_hours = [
                hour for hour in range(0, 49, 3)
                if decision < gc + timedelta(hours=hour) < day_end
            ]
            gobs = (observed - gc).total_seconds() / 3600.0
            g_align_hours = sorted({int(math.floor(gobs)), int(math.ceil(gobs))})
            g_align_hours = [hour for hour in g_align_hours if 0 <= hour <= 120]
            for hour in sorted(set(g_parent_hours) | set(g_align_hours)):
                key = f"gfs|{utc_text(gc)}|{hour}"
                requests[key] = {"kind": "gfs", "cycle": gc, "hour": hour}

            e_hours = [
                hour for hour in range(0, 49, 3)
                if decision < ec + timedelta(hours=hour) < day_end
            ]
            for member in ["c00", *[f"p{i:02d}" for i in range(1, 31)]]:
                for hour in e_hours:
                    key = f"gefs|{utc_text(ec)}|{member}|{hour}"
                    requests[key] = {"kind": "gefs", "cycle": ec, "member": member, "hour": hour}
            rows.append({
                **obs,
                "timezone": tz_name,
                "hrrr_cycle_utc": utc_text(hc),
                "gfs_cycle_utc": utc_text(gc),
                "gefs_cycle_utc": utc_text(ec),
                "hrrr_future_hours": h_future,
                "hrrr_alignment_hours": h_align_hours,
                "gfs_parent_hours": g_parent_hours,
                "gfs_alignment_hours": g_align_hours,
                "gefs_future_hours": e_hours,
            })
    if len(inclusion_ledger) != int(config["confirmation"]["station_date_universe"]):
        raise V2SourceError("fresh station-date universe size changed")
    return {"requests": requests, "rows": rows, "inclusion_ledger": inclusion_ledger}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--workers", type=int, default=24)
    parser.add_argument("--plan-only", action="store_true")
    args = parser.parse_args()
    config = json.loads(args.config.read_text(encoding="utf-8"))
    if config.get("status") != "FROZEN_BEFORE_FRESH_LABEL_COLLECTION_OR_SCORING":
        raise V2SourceError("experiment config is not frozen")
    states = {station: load_observation_state(config, station) for station in config["stations"]}
    planned = plan(config, states)
    raw_root = ROOT / config["fresh_source_root"] / "native_forecast_cache"
    report_root = ROOT / config["report_root"]
    report_root.mkdir(parents=True, exist_ok=True)
    plan_payload = {
        "schema_version": 1,
        "experiment_id": config["experiment_id"],
        "fresh_labels_read": False,
        "row_count": len(planned["rows"]),
        "station_date_universe": len(planned["inclusion_ledger"]),
        "inclusion_ledger": planned["inclusion_ledger"],
        "station_row_counts": {
            station: sum(row["station"] == station for row in planned["rows"])
            for station in sorted(config["stations"])
        },
        "request_count": len(planned["requests"]),
        "request_counts": {
            kind: sum(request["kind"] == kind for request in planned["requests"].values())
            for kind in ("hrrr", "gfs", "gefs")
        },
    }
    (report_root / "FRESH_SOURCE_PLAN.json").write_bytes(canonical_bytes(plan_payload))
    if args.plan_only:
        print(json.dumps(plan_payload, indent=2, sort_keys=True))
        return 0

    station_doc = json.loads(STATION_CATALOG.read_text(encoding="utf-8"))["stations"]
    selected_stations = {station: station_doc[station] for station in config["stations"]}
    full_grid = json.loads(GRID_MAP.read_text(encoding="utf-8"))
    selected_grid = dict(full_grid)
    selected_grid["stations"] = {
        station: full_grid["stations"][station] for station in config["stations"]
    }
    hcfg = json.loads(HRRR_CONFIG.read_text(encoding="utf-8"))
    gcfg = json.loads(GFS_CONFIG.read_text(encoding="utf-8"))
    ecfg = json.loads(GEFS_CONFIG.read_text(encoding="utf-8"))
    # The source layout/member definition remains GEFS v12 after the original
    # historical collection horizon; extend only its declared authorization end.
    ecfg["history_end_utc"] = "2026-12-31T18:00:00Z"
    ecfg["generations"][-1]["end_utc"] = "2026-12-31T18:00:00Z"

    request_items = list(planned["requests"].items())
    failures = []

    def run_one(item: tuple[str, dict[str, Any]]) -> str:
        key, request = item
        kind = request["kind"]
        if kind == "hrrr":
            fetch = lambda: hrrr_request(
                hcfg, selected_grid, request["cycle"], request["hour"], request["variables"]
            )
        elif kind == "gfs":
            fetch = lambda: gfs_request(gcfg, selected_stations, request["cycle"], request["hour"])
        else:
            fetch = lambda: gefs_request(
                ecfg, selected_stations, request["cycle"], request["member"], request["hour"]
            )
        cache_get_or_fetch(raw_root / kind, key, fetch)
        return key

    completed = 0
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as executor:
        futures = {executor.submit(run_one, item): item[0] for item in request_items}
        for future in as_completed(futures):
            key = futures[future]
            try:
                future.result()
            except Exception as exc:  # retain all successful immutable cache rows
                failures.append({"request_key": key, "error": f"{type(exc).__name__}:{exc}"})
            completed += 1
            if completed == 1 or completed % 500 == 0:
                print(json.dumps({"completed": completed, "total": len(request_items), "failures": len(failures)}), flush=True)

    result = dict(plan_payload)
    result.update({
        "cache_root": raw_root.relative_to(ROOT).as_posix(),
        "completed_request_count": completed - len(failures),
        "failure_count": len(failures),
        "failures": failures,
        "verdict": "PASS" if not failures else "FAIL",
    })
    (report_root / "FRESH_SOURCE_COLLECTION.json").write_bytes(canonical_bytes(result))
    print(json.dumps({"verdict": result["verdict"], "requests": len(request_items), "failures": len(failures)}))
    return 0 if not failures else 2


if __name__ == "__main__":
    raise SystemExit(main())
