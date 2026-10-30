"""Build source-only NDFD MaxT features under strict local-receipt as-of rules.

The output uses the existing civil-local 05:00--19:00, 15-minute grid only as a
bounded availability audit. It is not the canonical live decision schedule,
does not read outcomes or prices, and does not score forecasts.
"""

from __future__ import annotations

import argparse
from datetime import date, datetime, time, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import tempfile
from typing import Any
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = ROOT / "configs" / "ndfd_edited_maxt_c1b_v1.json"
DERIVED_ROOT = (ROOT / "data" / "derived" / "ndfd_edited_maxt_c1b_v1").resolve()
UTC = timezone.utc
VERSION = "ndfd_asof_decision_features_v1"
SCHEDULE_ID = "civil_local_05_19_inclusive_15m_availability_audit_v1"


def parse_utc(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"timestamp must include a timezone: {value}")
    return parsed.astimezone(UTC)


def decision_grid(event_date: str, timezone_name: str) -> list[tuple[str, str]]:
    """Return bounded 05:00--19:00 civil-local decision times for one date."""
    day = date.fromisoformat(event_date)
    zone = ZoneInfo(timezone_name)
    local_start = datetime.combine(day, time(5, 0), tzinfo=zone)
    result = []
    for step in range(57):
        local_time = local_start + timedelta(minutes=15 * step)
        result.append((local_time.isoformat(), local_time.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")))
    return result


def select_latest_available(
    source_rows: list[dict[str, Any]],
    *,
    station: str,
    event_date: str,
    decision_time_utc: str,
) -> dict[str, Any] | None:
    """Select the latest uniquely received eligible NDFD interval row.

    Receipt must be strictly earlier than decision time. `archive_last_modified_utc`
    is deliberately ignored because it is not first-availability evidence.
    """
    decision = parse_utc(decision_time_utc)
    eligible = []
    for row in source_rows:
        if row.get("station") != station:
            continue
        if row.get("event_date_if_unambiguous") != event_date:
            continue
        receipt_value = row.get("successful_get_receipt_utc")
        if not receipt_value or row.get("availability_basis") != "successful_get_response_receipt":
            continue
        if parse_utc(receipt_value) < decision:
            eligible.append(row)
    if not eligible:
        return None

    latest_receipt = max(parse_utc(row["successful_get_receipt_utc"]) for row in eligible)
    latest = [row for row in eligible if parse_utc(row["successful_get_receipt_utc"]) == latest_receipt]
    identities = {(row.get("source_object_key"), row.get("band"), row.get("source_object_sha256")) for row in latest}
    if len(identities) != 1:
        raise ValueError(
            f"ambiguous latest local receipt for {station} {event_date} at {decision_time_utc}"
        )
    return latest[0]


def feature_row(
    source_rows: list[dict[str, Any]],
    *,
    station: str,
    event_date: str,
    decision_local: str,
    decision_utc: str,
    capture_cutoff_utc: str,
) -> dict[str, Any]:
    cutoff = parse_utc(capture_cutoff_utc)
    decision = parse_utc(decision_utc)
    base: dict[str, Any] = {
        "schema_version": 1,
        "materializer_version": VERSION,
        "schedule_id": SCHEDULE_ID,
        "station": station,
        "event_date_fixed_lstd": event_date,
        "decision_time_local": decision_local,
        "decision_time_utc": decision_utc,
        "capture_cutoff_utc": capture_cutoff_utc,
        "feature_semantics": "NDFD MaxT over its encoded GRIB interval; not a full fixed-LST daily maximum",
        "source_available_at_decision": False,
        "source_status": None,
    }
    if decision > cutoff:
        base["source_status"] = "decision_after_capture_cutoff"
        return base

    selected = select_latest_available(
        source_rows,
        station=station,
        event_date=event_date,
        decision_time_utc=decision_utc,
    )
    if selected is None:
        base["source_status"] = "no_local_receipt_before_decision"
        return base

    receipt = parse_utc(selected["successful_get_receipt_utc"])
    interval_start = parse_utc(selected["interval_start_utc"])
    interval_end = parse_utc(selected["interval_end_utc"])
    base.update({
        "source_available_at_decision": True,
        "source_status": "selected_latest_local_receipt",
        "source_object_key": selected["source_object_key"],
        "source_object_sha256": selected["source_object_sha256"],
        "source_receipt_utc": selected["successful_get_receipt_utc"],
        "source_issue_time_utc": selected["wmo_issue_time_utc"],
        "forecast_reference_time_utc": selected["forecast_reference_time_utc"],
        "band": selected["band"],
        "max_temperature_f": selected["max_temperature_f"],
        "max_temperature_c": selected["max_temperature_c"],
        "forecast_seconds": selected["forecast_seconds"],
        "interval_start_utc": selected["interval_start_utc"],
        "interval_end_utc": selected["interval_end_utc"],
        "interval_duration_seconds": selected["interval_duration_seconds"],
        "interval_started_at_decision": decision >= interval_start,
        "interval_ended_at_decision": decision >= interval_end,
        "minutes_since_source_receipt": (decision - receipt).total_seconds() / 60.0,
        "minutes_from_interval_start": (decision - interval_start).total_seconds() / 60.0,
        "minutes_until_interval_end": (interval_end - decision).total_seconds() / 60.0,
    })
    return base


def read_alignment(path: Path, config_path: Path) -> tuple[dict[str, Any], list[dict[str, Any]], str]:
    lines = [line for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if not lines:
        raise ValueError("alignment snapshot is empty")
    manifest = json.loads(lines[0])
    if manifest.get("record_type") != "manifest":
        raise ValueError("alignment snapshot is missing its manifest")
    if manifest.get("labels_or_market_data_read") is not False:
        raise ValueError("alignment snapshot does not prove source-only scope")
    if manifest.get("forecast_or_trading_scores_created") is not False:
        raise ValueError("alignment snapshot does not prove no-score scope")
    config_sha256 = hashlib.sha256(config_path.read_bytes()).hexdigest()
    if manifest.get("source_config_sha256") != config_sha256:
        raise ValueError("alignment config identity does not match the requested config")
    rows = [json.loads(line) for line in lines[1:]]
    return manifest, rows, hashlib.sha256(path.read_bytes()).hexdigest()


def build_rows(
    source_rows: list[dict[str, Any]],
    *,
    station_timezones: dict[str, str],
    event_dates: list[str],
    capture_cutoff_utc: str,
) -> list[dict[str, Any]]:
    output = []
    for event_date in sorted(set(event_dates)):
        for station in sorted(station_timezones):
            for local_time, utc_time in decision_grid(event_date, station_timezones[station]):
                output.append(feature_row(
                    source_rows,
                    station=station,
                    event_date=event_date,
                    decision_local=local_time,
                    decision_utc=utc_time,
                    capture_cutoff_utc=capture_cutoff_utc,
                ))
    return output


def atomic_write_jsonl(path: Path, rows: list[dict[str, Any]]) -> str:
    path = path.resolve()
    if not path.is_relative_to(DERIVED_ROOT) or path == DERIVED_ROOT:
        raise ValueError(f"output must be within {DERIVED_ROOT}")
    path.parent.mkdir(parents=True, exist_ok=True)
    encoded = ("\n".join(json.dumps(row, sort_keys=True, separators=(",", ":")) for row in rows) + "\n").encode("utf-8")
    digest = hashlib.sha256(encoded).hexdigest()
    if path.exists():
        if path.read_bytes() == encoded:
            return digest
        raise FileExistsError(f"refusing to overwrite a different artifact: {path}")
    fd, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(encoded)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_name, path)
    except Exception:
        try:
            os.unlink(temp_name)
        except FileNotFoundError:
            pass
        raise
    return digest


def run(
    *,
    alignment_path: Path,
    config_path: Path,
    output_path: Path,
    capture_cutoff_utc: str,
    selected_dates: list[str] | None = None,
) -> dict[str, Any]:
    alignment_path = alignment_path.resolve()
    config_path = config_path.resolve()
    if not alignment_path.is_file() or not config_path.is_file():
        raise FileNotFoundError("alignment snapshot and config must exist")
    config = json.loads(config_path.read_text(encoding="utf-8"))
    alignment_manifest, source_rows, alignment_sha256 = read_alignment(alignment_path, config_path)
    available_dates = sorted({
        row["event_date_if_unambiguous"]
        for row in source_rows
        if row.get("event_date_if_unambiguous") is not None
    })
    event_dates = sorted(set(selected_dates)) if selected_dates else available_dates
    if not set(event_dates).issubset(set(available_dates)):
        raise ValueError("requested event date is absent from the alignment snapshot")
    output_rows = build_rows(
        source_rows,
        station_timezones=config["station_timezones"],
        event_dates=event_dates,
        capture_cutoff_utc=capture_cutoff_utc,
    )
    for row in output_rows:
        row["source_alignment_sha256"] = alignment_sha256
        row["source_alignment_ledger_tail_sha256"] = alignment_manifest["source_ledger_tail_sha256"]
    eligible = sum(row["source_available_at_decision"] for row in output_rows)
    manifest = {
        "record_type": "manifest",
        "schema_version": 1,
        "materializer_version": VERSION,
        "schedule_id": SCHEDULE_ID,
        "source_alignment_path": alignment_path.relative_to(ROOT).as_posix(),
        "source_alignment_sha256": alignment_sha256,
        "source_alignment_ledger_tail_sha256": alignment_manifest["source_ledger_tail_sha256"],
        "source_ready_object_count": alignment_manifest["source_ready_object_count"],
        "capture_cutoff_utc": parse_utc(capture_cutoff_utc).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
        "asof_rule": "successful local GET receipt strictly earlier than decision time; archive LastModified ignored",
        "feature_semantics": "NDFD MaxT over its encoded GRIB interval; not a full fixed-LST daily maximum",
        "event_dates_fixed_lstd": event_dates,
        "station_count": len(config["station_timezones"]),
        "decision_rows": len(output_rows),
        "source_available_decision_rows": eligible,
        "no_local_receipt_rows": sum(row["source_status"] == "no_local_receipt_before_decision" for row in output_rows),
        "after_capture_cutoff_rows": sum(row["source_status"] == "decision_after_capture_cutoff" for row in output_rows),
        "labels_or_market_data_read": False,
        "forecast_or_trading_scores_created": False,
    }
    digest = atomic_write_jsonl(output_path, [manifest, *output_rows])
    manifest["output_path"] = output_path.resolve().relative_to(ROOT).as_posix()
    manifest["output_sha256"] = digest
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--alignment", type=Path, required=True)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--capture-cutoff", required=True, help="UTC snapshot cutoff with timezone")
    parser.add_argument("--event-date", action="append", help="optional fixed-LST event date; repeatable")
    args = parser.parse_args()
    alignment = args.alignment if args.alignment.is_absolute() else ROOT / args.alignment
    config = args.config if args.config.is_absolute() else ROOT / args.config
    output = args.output if args.output.is_absolute() else ROOT / args.output
    result = run(
        alignment_path=alignment,
        config_path=config,
        output_path=output,
        capture_cutoff_utc=args.capture_cutoff,
        selected_dates=args.event_date,
    )
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
