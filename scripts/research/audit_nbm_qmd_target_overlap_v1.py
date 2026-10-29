"""Audit QMD 0-18h coverage against fixed-LST targets using GRIB metadata only."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

EXPERIMENT = "nbm_post_rrfs_transition_source_feasibility_v1"
RULES = Path("configs/intraday_settlement_window_rules_v1.json")
REPORT = Path("reports/research") / EXPERIMENT
OUTPUT = REPORT / "QMD_TARGET_OVERLAP_AUDIT.json"


def parse_utc(value: str) -> datetime:
    value = value[:-1] + "+00:00" if value.endswith("Z") else value
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        raise ValueError("UTC timestamps must include a timezone")
    return parsed.astimezone(timezone.utc)


def read_exact(stream, size: int) -> bytes:
    chunks = []
    remaining = size
    while remaining:
        chunk = stream.read(remaining)
        if not chunk:
            raise ValueError("truncated GRIB message header")
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def read_pdt410_header(message_path: Path) -> dict:
    """Read only GRIB sections 0-4; never read sections 5-7."""
    with message_path.open("rb", buffering=0) as stream:
        indicator = read_exact(stream, 16)
        if indicator[:4] != b"GRIB" or indicator[7] != 2:
            raise ValueError("expected a GRIB2 message")
        message_length = int.from_bytes(indicator[8:16], "big")
        sections = {}
        prefix_parts = [indicator]
        section_numbers = []
        while True:
            header = read_exact(stream, 5)
            length = int.from_bytes(header[:4], "big")
            number = header[4]
            if length < 5 or number < 1 or number > 4:
                raise ValueError("invalid or unexpected section before product metadata")
            section = header + read_exact(stream, length - 5)
            sections[number] = section
            prefix_parts.append(section)
            section_numbers.append(number)
            if number == 4:
                break
        prefix_end_offset = stream.tell()
        if 1 not in sections:
            raise ValueError("GRIB2 Section 1 reference time is missing")
        product = sections[4]

    def field(section: bytes, octet: int, size: int = 1) -> int:
        start = octet - 1
        value = section[start:start + size]
        if len(value) != size:
            raise ValueError("truncated GRIB2 product definition")
        return int.from_bytes(value, "big")

    identification = sections[1]
    year = field(identification, 13, 2)
    reference = datetime(
        year,
        field(identification, 15),
        field(identification, 16),
        field(identification, 17),
        field(identification, 18),
        field(identification, 19),
        tzinfo=timezone.utc,
    )

    template = field(product, 8, 2)
    if template != 10:
        raise ValueError(f"expected percentile interval template 4.10, got {template}")
    percentile = field(product, 35)
    forecast_unit = field(product, 18)
    forecast_value = field(product, 19, 4)
    if forecast_unit != 1:
        raise ValueError(f"unsupported forecast-time unit code: {forecast_unit}")
    interval_start = reference + timedelta(hours=forecast_value)

    end_time = datetime(
        field(product, 36, 2),
        field(product, 38),
        field(product, 39),
        field(product, 40),
        field(product, 41),
        field(product, 42),
        tzinfo=timezone.utc,
    )
    time_range_count = field(product, 43)
    if time_range_count != 1:
        raise ValueError(f"expected one statistical time range, got {time_range_count}")
    statistical_process = field(product, 48)
    increment_type = field(product, 49)
    range_unit = field(product, 50)
    range_length = field(product, 51, 4)
    increment_unit = field(product, 55)
    increment = field(product, 56, 4)
    if range_unit != 1 or increment_unit != 1:
        raise ValueError("unsupported time-range or increment unit code")
    if statistical_process != 2:
        raise ValueError(f"expected maximum processing code 2, got {statistical_process}")
    duration = (end_time - interval_start).total_seconds() / 3600
    if duration != range_length:
        raise ValueError("encoded overall interval and time-range length disagree")

    prefix = b"".join(prefix_parts)
    return {
        "message_length_bytes": message_length,
        "product_definition_template_number": template,
        "product_definition_template": "percentile forecast over an interval",
        "percentile_value": percentile,
        "reference_time_utc": reference.isoformat().replace("+00:00", "Z"),
        "forecast_time_unit_code": forecast_unit,
        "forecast_time_value": forecast_value,
        "interval_start_utc": interval_start.isoformat().replace("+00:00", "Z"),
        "interval_end_utc": end_time.isoformat().replace("+00:00", "Z"),
        "number_of_time_ranges": time_range_count,
        "statistical_processing_code": statistical_process,
        "statistical_processing": "maximum",
        "time_increment_type_code": increment_type,
        "time_range_unit_code": range_unit,
        "time_range_length": range_length,
        "time_increment_unit_code": increment_unit,
        "time_increment": increment,
        "continuous_or_near_continuous_statistic": increment == 0,
        "nominal_interval_duration_hours": duration,
        "section_numbers_read": [0, *section_numbers],
        "section4_end_offset_bytes": prefix_end_offset,
        "section_prefix_sha256": hashlib.sha256(prefix).hexdigest(),
        "section5_data_representation_read": False,
        "section6_bitmap_read": False,
        "section7_forecast_values_read": False,
    }

def interval_relationship(
    target_start: datetime,
    target_end: datetime,
    source_start: datetime,
    source_end: datetime,
) -> dict:
    if target_end <= target_start or source_end <= source_start:
        raise ValueError("interval ends must be after starts")
    overlap_start, overlap_end = max(target_start, source_start), min(target_end, source_end)
    overlap = max(0.0, (overlap_end - overlap_start).total_seconds() / 3600)
    before = max(0.0, (min(target_end, source_start) - target_start).total_seconds() / 3600)
    after = max(0.0, (target_end - max(target_start, source_end)).total_seconds() / 3600)
    source_before = max(0.0, (min(target_start, source_end) - source_start).total_seconds() / 3600)
    source_after = max(0.0, (source_end - max(target_end, source_start)).total_seconds() / 3600)
    stamp = lambda value: value.isoformat().replace("+00:00", "Z")
    return {
        "nominal_overlap_hours": overlap,
        "nominal_target_uncovered_before_source_hours": before,
        "nominal_target_uncovered_after_source_hours": after,
        "nominal_source_overhang_before_target_hours": source_before,
        "nominal_source_overhang_after_target_hours": source_after,
        "full_target_interval_covered": source_start <= target_start and source_end >= target_end,
        "exact_target_interval_match": source_start == target_start and source_end == target_end,
        "overlap_start_utc": stamp(overlap_start) if overlap else None,
        "overlap_end_utc": stamp(overlap_end) if overlap else None,
    }


def build_audit(root: Path) -> dict:
    rules_path = root / RULES
    smoke_path = root / REPORT / "SOURCE_SMOKE.json"
    quantile_path = root / REPORT / "QMD_QUANTILE_INDEX_AUDIT.json"
    rules_bytes = rules_path.read_bytes()
    smoke_bytes = smoke_path.read_bytes()
    quantile_bytes = quantile_path.read_bytes()
    rules, smoke = json.loads(rules_bytes), json.loads(smoke_bytes)
    quantile = json.loads(quantile_bytes)
    if rules["window_operator"] != "fixed_local_standard_time":
        raise ValueError("unexpected settlement-window operator")
    if rules["interval_convention"] != "[event_date 00:00 LST, next_event_date 00:00 LST)":
        raise ValueError("unexpected settlement-window convention")

    qmd = next(
        row for row in smoke["objects"]
        if row.get("product") == "qmd" and row.get("lead_hours") == 18
    )
    message_path = root / REPORT / qmd["range_local_path"]
    message = read_pdt410_header(message_path)
    source_start = parse_utc(message["interval_start_utc"])
    source_end = parse_utc(message["interval_end_utc"])
    expected_percentile = int(
        re.search(r":(\d+)% level$", qmd["indexed_field"]).group(1)
    )
    if message["reference_time_utc"] != smoke["source_cycle_utc"]:
        raise ValueError("GRIB reference time differs from source-smoke cycle")
    if message["percentile_value"] != expected_percentile:
        raise ValueError("GRIB percentile differs from indexed message identity")
    if message["interval_end_utc"] != smoke["valid_time_utc"]:
        raise ValueError("GRIB valid time differs from source-smoke identity")
    if message["nominal_interval_duration_hours"] != int(qmd["lead_hours"]):
        raise ValueError("GRIB interval duration differs from QMD lead")
    if message["forecast_time_value"] != 0:
        raise ValueError("expected the QMD period to begin at reference time")
    if message["message_length_bytes"] != int(qmd["message_bytes"]):
        raise ValueError("GRIB message length differs from indexed range size")
    if message["section4_end_offset_bytes"] > int(qmd["message_bytes"]):
        raise ValueError("GRIB header extends beyond the indexed message range")

    index_path = root / REPORT / qmd["index_local_path"]
    index_hash = hashlib.sha256(index_path.read_bytes()).hexdigest()
    if index_hash.lower() != qmd["index_local_sha256"].lower():
        raise ValueError("pinned QMD index hash mismatch")
    if index_hash.lower() != quantile["index"]["sha256"].lower():
        raise ValueError("quantile audit is bound to a different QMD index")

    event_day = date.fromisoformat(smoke["source_cycle_utc"][:10])
    stations = {}
    for station, rule in sorted(rules["rules"].items()):
        offset = int(rule["standard_utc_offset_minutes"])
        target_start = datetime.combine(event_day, time.min, timezone.utc) - timedelta(minutes=offset)
        target_end = target_start + timedelta(hours=24)
        stations[station] = {
            "series_ticker": rule["series_ticker"],
            "civil_timezone": rule["civil_timezone"],
            "standard_utc_offset_minutes": offset,
            "settlement_window_semantics_status": rule["window_semantics_status"],
            "revision_policy_status": rule["revision_policy_status"],
            "event_date_start_utc": target_start.isoformat().replace("+00:00", "Z"),
            "next_event_date_start_utc": target_end.isoformat().replace("+00:00", "Z"),
            **interval_relationship(target_start, target_end, source_start, source_end),
        }

    digest = lambda value: hashlib.sha256(value).hexdigest()
    return {
        "schema_version": 2,
        "experiment_id": EXPERIMENT,
        "board_task_id": 23,
        "researcher": "Researcher 3",
        "audit_type": "GRIB-header-only interval metadata and fixed-LST overlap",
        "source_regime": "pre_transition_metadata_only",
        "event_date": event_day.isoformat(),
        "source_field": "TMP:2 m above ground:0-18 hour max fcst",
        "source_cycle_utc": smoke["source_cycle_utc"],
        "source_valid_time_utc": smoke["valid_time_utc"],
        "qmd_message_identity": {
            "path": (REPORT / qmd["range_local_path"]).as_posix(),
            "sha256_from_source_smoke": qmd["range_sha256"].lower(),
            "message_bytes_from_source_smoke": int(qmd["message_bytes"]),
            "pdt410_metadata": message,
        },
        "source_nominal_interval": {
            "start_utc": source_start.isoformat().replace("+00:00", "Z"),
            "end_utc": source_end.isoformat().replace("+00:00", "Z"),
            "duration_hours": message["nominal_interval_duration_hours"],
            "clock_interval_convention": "[start, end) for overlap arithmetic only",
            "GRIB_interval_boundaries_encoded": True,
            "exact_endpoint_inclusion_equivalent_to_settlement_proven": False,
        },
        "inputs": {
            "settlement_rules_path": RULES.as_posix(),
            "settlement_rules_sha256": digest(rules_bytes),
            "source_smoke_path": smoke_path.relative_to(root).as_posix(),
            "source_smoke_sha256": digest(smoke_bytes),
            "qmd_index_path": index_path.relative_to(root).as_posix(),
            "qmd_index_sha256": index_hash,
            "quantile_audit_path": quantile_path.relative_to(root).as_posix(),
            "quantile_audit_sha256": digest(quantile_bytes),
        },
        "station_windows": stations,
        "forecast_grid_values_read": False,
        "targets_or_labels_read": False,
        "market_data_or_quotes_read": False,
        "predictions_or_scores_produced": False,
        "post_transition_lineage_established": False,
        "first_public_or_local_accepted_receipt_established": False,
        "full_fixed_lst_24_hour_target_covered": False,
        "interpretation_limitations": [
            "GRIB Sections 0-4 encode the message and overall statistical interval; exact endpoint-instant inclusion is not proven equivalent to settlement.",
            "The 0-18h maximum is not interchangeable with the full 24h fixed-LST daily-high target.",
            "No post-transition lineage, accepted receipt, representativeness, forecast skill, or market value is established.",
            "Any event-time feature requires a causal accepted-input receipt and a separate predeclared evaluation."
        ],
    }

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args()
    root = args.root.resolve()
    result = build_audit(root)
    output = args.output.resolve() if args.output else root / OUTPUT
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({
        "pdt410": result["qmd_message_identity"]["pdt410_metadata"],
        "overlap_hours_by_station": {
            station: row["nominal_overlap_hours"]
            for station, row in result["station_windows"].items()
        },
        "forecast_values_read": result["forecast_grid_values_read"],
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
