"""Materialize NDFD MaxT intervals against fixed-LST event dates.

This is a source-alignment utility only. It does not read settlement labels,
Kalshi prices, or model scores. A GRIB interval is mapped to a fixed-LST date
only when its interior lies within one event day and its right endpoint is not
exactly at local-standard midnight. Ambiguous and multi-date intervals remain
explicit rather than being assigned to a settlement day by guesswork.
"""

from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
import math
import os
import sys
import tempfile
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.research import ndfd_edited_maxt_c1b_v1 as ndfd

DEFAULT_CONFIG = ROOT / "configs" / "ndfd_edited_maxt_c1b_v1.json"
DERIVED_ROOT = (ROOT / "data" / "derived" / "ndfd_edited_maxt_c1b_v1").resolve()
MATERIALIZER_VERSION = "ndfd_interval_alignment_v1"
BAND_IDENTITY_FIELDS = (
    "band",
    "element",
    "unit",
    "forecast_reference_time_utc",
    "forecast_seconds",
    "valid_time_utc",
)


def map_interval_to_lstd(
    start_utc: str | datetime,
    end_utc: str | datetime,
    timezone_name: str,
) -> dict[str, Any]:
    """Map a GRIB interval's interior to fixed-LST date candidates.

    The date candidates describe positive-duration overlap. An exact local
    midnight right endpoint is flagged as ambiguous because the source's
    interval-end inclusion convention must not be guessed at the settlement
    boundary.
    """
    def as_utc(value: str | datetime) -> datetime:
        if isinstance(value, str):
            return ndfd.parse_utc(value)
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("forecast interval timestamps must be timezone-aware")
        return value.astimezone(ndfd.UTC)

    start = as_utc(start_utc)
    end = as_utc(end_utc)
    if end <= start:
        raise ValueError("forecast interval end must be later than its start")

    offset = ndfd.fixed_lstd_utc_offset(timezone_name, start.year)
    start_local = (start + offset).replace(tzinfo=None)
    end_local = (end + offset).replace(tzinfo=None)
    if end_local <= start_local:
        raise ValueError("fixed-LST forecast interval is not positive")

    touched: list[date] = []
    day = start_local.date()
    last_date = end_local.date()
    while day <= last_date:
        day_start = datetime.combine(day, time.min)
        day_end = day_start + timedelta(days=1)
        if start_local < day_end and end_local > day_start:
            touched.append(day)
        day += timedelta(days=1)

    right_boundary_at_midnight = end_local.time() == time.min
    mapped_date = touched[0] if len(touched) == 1 and not right_boundary_at_midnight else None
    return {
        "fixed_lstd_utc_offset_seconds": int(offset.total_seconds()),
        "interval_start_lstd": start_local.isoformat(timespec="seconds"),
        "interval_end_lstd": end_local.isoformat(timespec="seconds"),
        "interval_duration_seconds": int((end - start).total_seconds()),
        "fraction_of_one_settlement_day": round((end - start).total_seconds() / 86400.0, 9),
        "event_dates_with_positive_overlap": [d.isoformat() for d in touched],
        "event_date_if_unambiguous": mapped_date.isoformat() if mapped_date else None,
        "right_boundary_at_lstd_midnight": right_boundary_at_midnight,
        "alignment_status": (
            "right_boundary_at_lstd_midnight"
            if right_boundary_at_midnight
            else "multiple_event_dates"
            if len(touched) > 1
            else "single_event_date_partial_or_full_interval"
            if len(touched) == 1
            else "no_positive_overlap"
        ),
    }


def interval_from_band(band: dict[str, Any]) -> tuple[datetime, datetime]:
    """Reconstruct the GRIB interval start from reference time plus lead."""
    reference = band.get("forecast_reference_time_utc")
    forecast_seconds = band.get("forecast_seconds")
    valid_time = band.get("valid_time_utc")
    if reference is None or forecast_seconds is None or valid_time is None:
        raise ValueError(f"band {band.get('band')} lacks GRIB interval timing metadata")
    start = ndfd.parse_utc(reference) + timedelta(seconds=int(forecast_seconds))
    end = ndfd.parse_utc(valid_time)
    if end <= start:
        raise ValueError(f"band {band.get('band')} has a non-positive GRIB interval")
    return start, end


def materialize_rows(
    config: dict[str, Any],
    entries: list[dict[str, Any]],
    repo_root: Path = ROOT,
    config_sha256: str | None = None,
    *,
    verify_raw_hashes: bool = True,
) -> list[dict[str, Any]]:
    """Build deterministic one-row-per-object/band/station source records."""
    repo_root = repo_root.resolve()
    stations = set(config["stations"])
    timezones = config["station_timezones"]
    if set(timezones) != stations:
        raise ValueError("station timezone keys do not match configured NDFD targets")

    latest_by_key: dict[str, dict[str, Any]] = {}
    for entry in entries:
        if entry.get("entry_type") in {"OBJECT_READY", "OBJECT_REPAIRED"}:
            key = entry.get("key")
            if not key:
                raise ValueError("ready NDFD ledger entry has no object key")
            latest_by_key[key] = entry

    rows: list[dict[str, Any]] = []
    for key in sorted(latest_by_key):
        entry = latest_by_key[key]
        raw_relative = Path(entry["raw_path"])
        raw_path = (repo_root / raw_relative).resolve()
        if not raw_path.is_relative_to(repo_root):
            raise ValueError(f"raw object path escapes repository root: {entry['raw_path']}")
        if not raw_path.is_file():
            raise ValueError(f"captured NDFD object is missing: {entry['raw_path']}")
        if raw_path.stat().st_size != int(entry["bytes"]):
            raise ValueError(f"captured NDFD object byte count changed: {key}")
        if verify_raw_hashes and ndfd.hash_file(raw_path) != entry["sha256"]:
            raise ValueError(f"captured NDFD object hash changed: {key}")

        parsed = entry.get("parsed")
        if not isinstance(parsed, dict):
            raise ValueError(f"captured NDFD parser payload missing: {key}")
        bands = parsed.get("bands")
        station_values = parsed.get("station_values")
        cells = parsed.get("grid", {}).get("cells", {})
        if not isinstance(bands, list) or not isinstance(station_values, dict):
            raise ValueError(f"captured NDFD parser payload malformed: {key}")
        if set(station_values) != stations:
            raise ValueError(f"captured NDFD station set changed: {key}")

        bands_by_id = {int(b["band"]): b for b in bands}
        if len(bands_by_id) != len(bands):
            raise ValueError(f"duplicate NDFD band identity: {key}")
        for station in sorted(stations):
            values = station_values[station]
            values_by_id = {int(v["band"]): v for v in values}
            if len(values_by_id) != len(values) or set(values_by_id) != set(bands_by_id):
                raise ValueError(f"NDFD station/band coverage mismatch at {station}: {key}")
            if station not in cells:
                raise ValueError(f"NDFD grid-cell identity missing at {station}: {key}")

            for band_id in sorted(bands_by_id):
                band = bands_by_id[band_id]
                value = values_by_id[band_id]
                for field in BAND_IDENTITY_FIELDS:
                    if value.get(field) != band.get(field):
                        raise ValueError(f"NDFD band metadata mismatch for {key} band {band_id}: {field}")
                if band.get("element") not in {"MaxT", "TMAX"}:
                    raise ValueError(f"unexpected NDFD element at {key} band {band_id}")
                start, end = interval_from_band(band)
                alignment = map_interval_to_lstd(start, end, timezones[station])
                receipt_value = entry.get("source_receipt_utc")
                receipt = (
                    ndfd.iso_utc(ndfd.parse_utc(str(receipt_value)))
                    if receipt_value is not None
                    else None
                )
                rows.append({
                    "schema_version": 1,
                    "materializer_version": MATERIALIZER_VERSION,
                    "config_sha256": config_sha256,
                    "source_object_key": key,
                    "source_object_sha256": entry["sha256"],
                    "source_object_bytes": int(entry["bytes"]),
                    "archive_last_modified_utc": entry.get("bucket_object_modified_utc"),
                    "successful_get_receipt_utc": receipt,
                    "availability_basis": "successful_get_response_receipt" if receipt else "unknown_no_local_receipt",
                    "wmo_issue_time_utc": parsed.get("wmo", {}).get("issue_time_utc"),
                    "parser_version": parsed.get("parser_version"),
                    "grid_id_sha256": parsed.get("grid", {}).get("grid_id_sha256"),
                    "station": station,
                    "grid_cell": cells[station],
                    "band": band_id,
                    "element": band["element"],
                    "unit": band.get("unit"),
                    "max_temperature_c": value.get("max_temperature_c"),
                    "max_temperature_f": value.get("max_temperature_f"),
                    "forecast_reference_time_utc": band["forecast_reference_time_utc"],
                    "forecast_seconds": int(band["forecast_seconds"]),
                    "interval_start_utc": ndfd.iso_utc(start),
                    "interval_end_utc": ndfd.iso_utc(end),
                    **alignment,
                })
    return rows


def captured_update_summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Describe value changes between locally observed, comparable objects.

    This is a content-volatility diagnostic, not a forecast-skill measure.
    Objects are ordered by successful local GET receipt; S3 LastModified is
    never used to order or qualify a snapshot.
    """
    by_object: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        if row.get("successful_get_receipt_utc") is not None:
            by_object.setdefault(row["source_object_key"], []).append(row)

    objects: list[tuple[str, str, str | None, dict[tuple[str, int, str, str], float | None]]] = []
    for key, object_rows in by_object.items():
        receipt_values = {row["successful_get_receipt_utc"] for row in object_rows}
        issue_values = {row.get("wmo_issue_time_utc") for row in object_rows}
        if len(receipt_values) != 1 or len(issue_values) != 1:
            raise ValueError(f"inconsistent issue/receipt identity within captured object: {key}")
        measurements: dict[tuple[str, int, str, str], float | None] = {}
        for row in object_rows:
            identity = (
                row["station"],
                int(row["band"]),
                row["interval_start_utc"],
                row["interval_end_utc"],
            )
            if identity in measurements:
                raise ValueError(f"duplicate station/band interval row in captured object: {key}")
            value = row.get("max_temperature_f")
            measurements[identity] = None if value is None else float(value)
        objects.append((next(iter(receipt_values)), key, next(iter(issue_values)), measurements))

    objects.sort(key=lambda item: (item[0], item[2] or "", item[1]))
    transition_count = max(len(objects) - 1, 0)
    total_compared = 0
    total_changed = 0
    changed_transition_count = 0
    no_comparable_transition_count = 0
    last_transition_with_value_change: dict[str, Any] | None = None
    by_band: dict[int, dict[str, int]] = {}
    for previous, current in zip(objects, objects[1:]):
        prev_receipt, prev_key, prev_issue, prev_values = previous
        curr_receipt, curr_key, curr_issue, curr_values = current
        common = sorted(set(prev_values) & set(curr_values))
        compared = 0
        changed = 0
        band_stats: dict[int, dict[str, int]] = {}
        max_abs_delta: float | None = None
        changed_cells: list[dict[str, Any]] = []
        for identity in common:
            left = prev_values[identity]
            right = curr_values[identity]
            if left is None or right is None:
                continue
            compared += 1
            band_id = identity[1]
            band_stats.setdefault(band_id, {"compared_cells": 0, "changed_cells": 0})
            by_band.setdefault(band_id, {"compared_cells": 0, "changed_cells": 0})
            band_stats[band_id]["compared_cells"] += 1
            by_band[band_id]["compared_cells"] += 1
            delta = abs(right - left)
            max_abs_delta = delta if max_abs_delta is None else max(max_abs_delta, delta)
            if not math.isclose(left, right, rel_tol=0.0, abs_tol=1e-9):
                changed += 1
                band_stats[band_id]["changed_cells"] += 1
                by_band[band_id]["changed_cells"] += 1
                changed_cells.append({
                    "station": identity[0],
                    "band": band_id,
                    "interval_start_utc": identity[2],
                    "interval_end_utc": identity[3],
                    "absolute_change_f": round(delta, 6),
                })
        for band_id, stats in band_stats.items():
            if stats["changed_cells"]:
                stats["transitions_with_change"] = 1
            else:
                stats["transitions_with_change"] = 0
            by_band[band_id]["transitions_with_change"] = (
                by_band[band_id].get("transitions_with_change", 0)
                + stats["transitions_with_change"]
            )
        total_compared += compared
        total_changed += changed
        changed_transition_count += int(changed > 0)
        no_comparable_transition_count += int(compared == 0)
        if changed:
            last_transition_with_value_change = {
                "previous_object_key": prev_key,
                "current_object_key": curr_key,
                "previous_issue_time_utc": prev_issue,
                "current_issue_time_utc": curr_issue,
                "previous_local_receipt_utc": prev_receipt,
                "current_local_receipt_utc": curr_receipt,
                "common_station_band_intervals": len(common),
                "compared_station_band_values": compared,
                "changed_station_band_values": changed,
                "max_absolute_change_f": None if max_abs_delta is None else round(max_abs_delta, 6),
                "changed_cells": changed_cells,
            }

    return {
        "locally_received_object_count": len(objects),
        "adjacent_object_transition_count": transition_count,
        "comparable_station_band_values": total_compared,
        "changed_station_band_values": total_changed,
        "transitions_with_any_value_change": changed_transition_count,
        "transitions_without_comparable_values": no_comparable_transition_count,
        "by_band": {str(k): v for k, v in sorted(by_band.items())},
        "last_transition_with_value_change": last_transition_with_value_change,
        "interpretation": (
            "source-content changes only; not forecast skill, causal issue-time availability, "
            "or settlement evidence"
        ),
    }


def load_snapshot(
    config_path: Path,
    repo_root: Path = ROOT,
) -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, Any]]:
    repo_root = repo_root.resolve()
    config_path = config_path if config_path.is_absolute() else repo_root / config_path
    config_path = config_path.resolve()
    if not config_path.is_file():
        raise FileNotFoundError(config_path)
    config_bytes = config_path.read_bytes()
    config = json.loads(config_bytes)
    ledger_path = Path(config["collection"]["ledger_path"])
    if not ledger_path.is_absolute():
        ledger_path = repo_root / ledger_path
    ledger_path = ledger_path.resolve()
    if not ledger_path.is_file():
        raise FileNotFoundError(ledger_path)
    ledger = ndfd.HashChainLedger(ledger_path)
    config_hash = hashlib.sha256(config_bytes).hexdigest()
    rows = materialize_rows(config, ledger.entries, repo_root, config_hash)
    ready_keys = {
        e.get("key") for e in ledger.entries
        if e.get("entry_type") in {"OBJECT_READY", "OBJECT_REPAIRED"}
    }
    unique_event_dates = sorted({
        event_date
        for row in rows
        for event_date in row["event_dates_with_positive_overlap"]
    })
    duration_counts = Counter(str(row["interval_duration_seconds"]) for row in rows)
    event_date_counts = Counter(
        row["event_date_if_unambiguous"]
        for row in rows
        if row["event_date_if_unambiguous"] is not None
    )
    station_counts = Counter(row["station"] for row in rows)
    summary = {
        "status": "PASS",
        "materializer_version": MATERIALIZER_VERSION,
        "config_path": config_path.as_posix(),
        "config_sha256": config_hash,
        "ledger_path": ledger_path.as_posix(),
        "ledger_entries": len(ledger.entries),
        "ledger_tail_sha256": ledger.entries[-1]["entry_hash"] if ledger.entries else None,
        "unique_ready_object_keys": len(ready_keys),
        "raw_object_hashes_verified": len(ready_keys),
        "normalized_station_band_rows": len(rows),
        "interval_duration_seconds_counts": dict(sorted(duration_counts.items())),
        "unique_event_dates_with_positive_overlap": unique_event_dates,
        "rows_by_unambiguous_event_date": dict(sorted(event_date_counts.items())),
        "rows_by_station": dict(sorted(station_counts.items())),
        "rows_without_local_receipt": sum(row["successful_get_receipt_utc"] is None for row in rows),
        "rows_spanning_multiple_event_dates": sum(len(row["event_dates_with_positive_overlap"]) > 1 for row in rows),
        "rows_ending_at_lstd_midnight": sum(row["right_boundary_at_lstd_midnight"] for row in rows),
        "rows_with_unambiguous_event_date": sum(row["event_date_if_unambiguous"] is not None for row in rows),
        "labels_or_market_data_read": False,
        "forecast_or_trading_scores_created": False,
        "captured_update_summary": captured_update_summary(rows),
    }
    return config, rows, summary


def _write_jsonl_atomic(path: Path, manifest: dict[str, Any], rows: list[dict[str, Any]]) -> str:
    path = path.resolve()
    if path == DERIVED_ROOT or not path.is_relative_to(DERIVED_ROOT):
        raise ValueError(f"derived output must stay under {DERIVED_ROOT}")
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = "\n".join(json.dumps(row, sort_keys=True, separators=(",", ":")) for row in [manifest, *rows]) + "\n"
    encoded = payload.encode("utf-8")
    digest = hashlib.sha256(encoded).hexdigest()
    if path.is_file() and path.read_bytes() == encoded:
        return digest
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(encoded)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    except Exception:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise
    return digest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--output", type=Path, help="optional JSONL output under data/derived/ndfd_edited_maxt_c1b_v1/")
    args = parser.parse_args(argv)
    try:
        _, rows, summary = load_snapshot(args.config)
        if args.output:
            output = args.output if args.output.is_absolute() else ROOT / args.output
            manifest = {
                "record_type": "manifest",
                "schema_version": 1,
                "materializer_version": MATERIALIZER_VERSION,
                "source_config_sha256": summary["config_sha256"],
                "source_ledger_tail_sha256": summary["ledger_tail_sha256"],
                "source_ledger_entries": summary["ledger_entries"],
                "source_ready_object_count": summary["unique_ready_object_keys"],
                "source_receipt_rule": "successful local GET response receipt only; never S3 LastModified",
                "settlement_alignment": (
                    "fixed LST interval dates; ambiguous boundary/multi-date intervals remain unassigned"
                ),
                "labels_or_market_data_read": False,
                "forecast_or_trading_scores_created": False,
            }
            summary["output_path"] = output.resolve().as_posix()
            summary["output_sha256"] = _write_jsonl_atomic(output, manifest, rows)
            summary["output_rows_including_manifest"] = len(rows) + 1
        print(json.dumps(summary, indent=2, sort_keys=True))
        return 0
    except Exception as exc:
        parser.error(str(exc))
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
