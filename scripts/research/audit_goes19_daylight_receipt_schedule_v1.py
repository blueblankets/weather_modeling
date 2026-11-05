"""Read-only receipt-coverage audit for saved GOES-19 CSM scans.

This is a source-availability diagnostic on a bounded legacy 05:00-19:00
civil-local schedule. It does not collect data, establish feature-ready time,
score a model, or make a trading claim.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from statistics import median
from typing import Any
from zoneinfo import ZoneInfo


HERE = Path(__file__).resolve().parents[2]
DEFAULT_DYNAMICS = (
    HERE
    / "reports/research/goes19_acm_cloud_transition_feasibility_v1"
    / "CAPTURE_CLOUD_PROBABILITY_DYNAMICS_MULTI_20261030T1554Z.json"
)
DEFAULT_RULES = HERE / "configs/intraday_settlement_window_rules_v1.json"
DEFAULT_GEOMETRY = (
    HERE
    / "reports/research/goes19_acm_cloud_transition_feasibility_v1"
    / "STATION_PIXEL_SMOKE.json"
)


def read_json(path: Path) -> tuple[dict[str, Any], bytes]:
    payload = path.read_bytes()
    return json.loads(payload), payload


def parse_utc(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(
        timezone.utc
    )


def solar_elevation_deg(lat: float, lon: float, dt_utc: datetime) -> float:
    """Use the repository's existing approximate solar-elevation formula."""
    day_of_year = dt_utc.timetuple().tm_yday
    declination = 23.45 * math.sin(math.radians((360.0 / 365.0) * (day_of_year - 81)))
    local_solar_time = (
        dt_utc.hour + dt_utc.minute / 60.0 + lon / 15.0
    )
    hour_angle = math.radians(15.0 * (local_solar_time - 12.0))
    lat_rad = math.radians(lat)
    dec_rad = math.radians(declination)
    sin_elevation = (
        math.sin(lat_rad) * math.sin(dec_rad)
        + math.cos(lat_rad) * math.cos(dec_rad) * math.cos(hour_angle)
    )
    clipped = max(-1.0, min(1.0, sin_elevation))
    return round(math.degrees(math.asin(clipped)), 2)


def decision_times(event_date: date, tz_name: str) -> list[datetime]:
    tz = ZoneInfo(tz_name)
    start = datetime.combine(event_date, time(5, 0), tz)
    end = datetime.combine(event_date, time(19, 0), tz)
    result: list[datetime] = []
    current = start
    while current <= end:
        result.append(current.astimezone(timezone.utc))
        current += timedelta(minutes=15)
    return result


def percentile(values: list[float], p: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = max(0, math.ceil(p * len(ordered)) - 1)
    return round(ordered[index], 3)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dynamics", type=Path, default=DEFAULT_DYNAMICS)
    parser.add_argument("--rules", type=Path, default=DEFAULT_RULES)
    parser.add_argument("--geometry", type=Path, default=DEFAULT_GEOMETRY)
    parser.add_argument(
        "--dates",
        nargs="+",
        default=["2026-10-29", "2026-10-30"],
        help="bounded civil-local dates represented in the saved capture",
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    dynamics, dynamics_bytes = read_json(args.dynamics)
    rules, rules_bytes = read_json(args.rules)
    geometry, geometry_bytes = read_json(args.geometry)

    if not dynamics.get("all_objects_verified"):
        raise SystemExit("source snapshot does not certify all object hashes")
    if dynamics.get("accepted_objects_in_ledger") != len(dynamics.get("objects", [])):
        raise SystemExit("source object count does not match the audit snapshot")

    station_rules = rules["rules"]
    station_geometry = {
        row["station"]: row for row in geometry["stations"]
    }
    scans: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in dynamics["objects"]:
        scan_start = parse_utc(item["scan_start_utc"])
        scan_end = parse_utc(item["scan_end_utc"])
        receipt = parse_utc(item["retrieved_at_utc"])
        for station_row in item["stations"]:
            station = station_row["station"]
            window = station_row["windows"]["5"]
            quality_ok = (
                window["joint_good_pixels"] == 25
                and window["dqf_good_pixels"] == 25
                and window["acm_valid_pixels"] == 25
                and window["cloud_probability_nonfill_pixels"] == 25
            )
            scans[station].append(
                {
                    "scan_start": scan_start,
                    "scan_end": scan_end,
                    "receipt": receipt,
                    "mean_probability": window["cloud_probability_mean"],
                    "quality_ok": quality_ok,
                }
            )

    station_pairs: dict[str, list[dict[str, Any]]] = {}
    for station, station_scans in scans.items():
        station_scans.sort(key=lambda row: row["scan_start"])
        by_start = {row["scan_start"]: row for row in station_scans}
        pairs: list[dict[str, Any]] = []
        for current in station_scans:
            previous_start = current["scan_start"] - timedelta(minutes=15)
            previous = by_start.get(previous_start)
            if previous is None or not (previous["quality_ok"] and current["quality_ok"]):
                continue
            pairs.append(
                {
                    "current_start": current["scan_start"],
                    "current_end": current["scan_end"],
                    "available_at": max(previous["receipt"], current["receipt"]),
                    "change": current["mean_probability"]
                    - previous["mean_probability"],
                }
            )
        station_pairs[station] = pairs

    station_date_rows: list[dict[str, Any]] = []
    for station, rule in station_rules.items():
        geometry_row = station_geometry[station]
        lat = float(geometry_row["latitude"])
        lon = float(geometry_row["longitude"])
        pairs = station_pairs.get(station, [])
        for date_text in args.dates:
            event_date = date.fromisoformat(date_text)
            decisions = decision_times(event_date, rule["civil_timezone"])
            daylight = 0
            receipt_available = 0
            age_minutes: list[float] = []
            daylit_with_pair: list[dict[str, Any]] = []
            for decision in decisions:
                elevation = solar_elevation_deg(lat, lon, decision)
                if elevation <= 0:
                    continue
                daylight += 1
                eligible = [
                    pair
                    for pair in pairs
                    if pair["current_end"] <= decision
                    and pair["available_at"] <= decision
                ]
                if not eligible:
                    continue
                latest = max(eligible, key=lambda pair: pair["current_start"])
                age = (decision - latest["current_end"]).total_seconds() / 60.0
                age_minutes.append(age)
                receipt_available += 1
                daylit_with_pair.append(
                    {
                        "decision_utc": decision.isoformat().replace("+00:00", "Z"),
                        "solar_elevation_deg": elevation,
                        "latest_pair_scan_start_utc": latest["current_start"]
                        .isoformat()
                        .replace("+00:00", "Z"),
                        "pair_receipt_available_at_utc": latest["available_at"]
                        .isoformat()
                        .replace("+00:00", "Z"),
                        "scan_age_minutes": round(age, 3),
                    }
                )
            station_date_rows.append(
                {
                    "station": station,
                    "event_date_civil": date_text,
                    "timezone": rule["civil_timezone"],
                    "decision_count": len(decisions),
                    "daylight_decision_count_solar_elevation_gt_0": daylight,
                    "daylight_decisions_with_receipt_available_15m_pair": receipt_available,
                    "receipt_coverage_fraction_of_daylight_decisions": (
                        round(receipt_available / daylight, 6) if daylight else None
                    ),
                    "receipt_available_pair_age_minutes": {
                        "min": round(min(age_minutes), 3) if age_minutes else None,
                        "median": round(median(age_minutes), 3) if age_minutes else None,
                        "p90_nearest_rank": percentile(age_minutes, 0.90),
                        "max": round(max(age_minutes), 3) if age_minutes else None,
                        "count_le_10m": sum(age <= 10.0 for age in age_minutes),
                        "count_le_15m": sum(age <= 15.0 for age in age_minutes),
                        "count_le_30m": sum(age <= 30.0 for age in age_minutes),
                    },
                    "daylight_decisions_with_pair": daylit_with_pair,
                }
            )

    totals = {
        "station_date_keys": len(station_date_rows),
        "decision_keys": sum(row["decision_count"] for row in station_date_rows),
        "daylight_decision_keys": sum(
            row["daylight_decision_count_solar_elevation_gt_0"]
            for row in station_date_rows
        ),
        "daylight_keys_with_receipt_available_pair": sum(
            row["daylight_decisions_with_receipt_available_15m_pair"]
            for row in station_date_rows
        ),
        "daylight_keys_with_pair_age_le_10m": sum(
            row["receipt_available_pair_age_minutes"]["count_le_10m"]
            for row in station_date_rows
        ),
        "daylight_keys_with_pair_age_le_15m": sum(
            row["receipt_available_pair_age_minutes"]["count_le_15m"]
            for row in station_date_rows
        ),
        "daylight_keys_with_pair_age_le_30m": sum(
            row["receipt_available_pair_age_minutes"]["count_le_30m"]
            for row in station_date_rows
        ),
    }
    daylight_total = totals["daylight_decision_keys"]
    for key in (
        "daylight_keys_with_receipt_available_pair",
        "daylight_keys_with_pair_age_le_10m",
        "daylight_keys_with_pair_age_le_15m",
        "daylight_keys_with_pair_age_le_30m",
    ):
        totals[key + "_fraction"] = (
            round(totals[key] / daylight_total, 6) if daylight_total else None
        )

    result = {
        "schema_version": 1,
        "audit_id": "goes19_daylight_receipt_schedule_v1",
        "source_snapshot_audited_at_utc": dynamics["audited_at_utc"],
        "source_object_count": dynamics["accepted_objects_in_ledger"],
        "source_objects_verified": dynamics["all_objects_verified"],
        "source_scan_start_min_utc": dynamics["scan_start_min_utc"],
        "source_scan_start_max_utc": dynamics["scan_start_max_utc"],
        "source_dynamics_sha256": hashlib.sha256(dynamics_bytes).hexdigest(),
        "rules_sha256": hashlib.sha256(rules_bytes).hexdigest(),
        "geometry_sha256": hashlib.sha256(geometry_bytes).hexdigest(),
        "decision_schedule": {
            "type": "bounded diagnostic using existing V5 grid",
            "civil_start": "05:00",
            "civil_end_inclusive": "19:00",
            "step_minutes": 15,
            "points_per_complete_day": 57,
            "dates": args.dates,
            "solar_daylight_rule": "existing repository solar-elevation approximation > 0 degrees at decision time",
        },
        "pair_definition": {
            "diagnostic_window": "5x5 airport crop; not a selected model feature",
            "pair_spacing": "exactly 15 minutes between scan starts",
            "quality_rule": "all 25 pixels jointly good in both scans",
            "receipt_rule": "max of both actual full-GET local receipt timestamps <= decision; both scan ends <= decision",
            "feature_ready_time": "not recorded by the collector; receipt-eligible pairs are an upper bound only",
        },
        "totals": totals,
        "station_date_results": station_date_rows,
        "interpretation": (
            "This audits only whether a quality-good diagnostic raw scan pair had been locally received "
            "by a legacy-grid daylight decision. It does not certify feature parse/consumer readiness, "
            "representative station-date coverage, settlement alignment, model skill, or market value. "
            "Age thresholds are descriptive sensitivity bins, not adopted gates."
        ),
        "model_score_created": False,
        "new_data_collected": False,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(json.dumps({"output": str(args.output), "totals": totals}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
