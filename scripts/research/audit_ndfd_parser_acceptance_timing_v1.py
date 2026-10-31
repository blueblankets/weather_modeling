"""Compare NDFD GET receipts with parsed-object acceptance for causal timing.

This source-only sensitivity audit does not read settlement labels, Kalshi
prices, outcomes, or scores. It compares the adopted successful-GET clock with
the parser-completion and ledger-record clocks in the live capture ledger.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import statistics
import sys
import tempfile
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.research import ndfd_edited_maxt_c1b_v1 as ndfd
from scripts.research.ndfd_asof_decision_features_v1 import parse_utc

UTC = timezone.utc
DERIVED_ROOT = ndfd.ROOT / "data" / "derived" / "ndfd_edited_maxt_c1b_v1"
VERSION = "ndfd_parser_acceptance_timing_v1"
READY_FIELDS = {
    "get_receipt": "get_receipt_utc",
    "parser_complete": "parser_completed_utc",
    "ledger_record": "ledger_recorded_utc",
}


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if not rows or rows[0].get("record_type") != "manifest":
        raise ValueError(f"{path} is missing a JSONL manifest")
    return rows


def latest_objects(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    latest: dict[str, dict[str, Any]] = {}
    for entry in entries:
        if entry.get("entry_type") in {"OBJECT_READY", "OBJECT_REPAIRED"}:
            latest[entry["key"]] = entry
    return [latest[key] for key in sorted(latest)]


def object_clock_map(objects: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    output: dict[str, dict[str, Any]] = {}
    for entry in objects:
        key = entry["key"]
        receipt = entry.get("source_receipt_utc")
        parsed = entry.get("parser_completed_utc")
        ledger_recorded = entry.get("timestamp_utc")
        if not receipt or not parsed or not ledger_recorded:
            raise ValueError(f"incomplete receipt/parse/ledger timestamps for {key}")
        get_time, parse_time, ledger_time = map(parse_utc, (receipt, parsed, ledger_recorded))
        if not (get_time <= parse_time <= ledger_time):
            raise ValueError(f"nonmonotone capture timestamps for {key}")
        output[key] = {
            "sha256": entry["sha256"],
            "get_receipt_utc": ndfd.iso_utc(get_time),
            "parser_completed_utc": ndfd.iso_utc(parse_time),
            "ledger_recorded_utc": ndfd.iso_utc(ledger_time),
            "get_to_parse_seconds": (parse_time - get_time).total_seconds(),
            "get_to_ledger_record_seconds": (ledger_time - get_time).total_seconds(),
        }
    return output


def select_latest_ready(
    rows: list[dict[str, Any]],
    clocks: dict[str, dict[str, Any]],
    *,
    station: str,
    event_date: str,
    decision_utc: str,
    readiness: str,
) -> tuple[str, int, str] | None:
    """Select the newest locally received interval whose readiness clock is prior.

    Eligibility uses the requested clock; ranking remains local GET receipt so
    a slower parse cannot make an older NDFD issue supersede a newer one.
    """
    if readiness not in READY_FIELDS:
        raise ValueError(f"unknown readiness basis: {readiness}")
    decision = parse_utc(decision_utc)
    eligible = []
    for row in rows:
        if row.get("station") != station or row.get("event_date_if_unambiguous") != event_date:
            continue
        if row.get("availability_basis") != "successful_get_response_receipt":
            continue
        key = row["source_object_key"]
        timing = clocks.get(key)
        if timing is None or timing["sha256"] != row.get("source_object_sha256"):
            raise ValueError(f"alignment object identity is not bound to the ledger: {key}")
        ready_time = parse_utc(timing[READY_FIELDS[readiness]])
        if ready_time < decision:
            eligible.append(row)
    if not eligible:
        return None

    latest_receipt = max(parse_utc(clocks[row["source_object_key"]]["get_receipt_utc"]) for row in eligible)
    latest = [
        row for row in eligible
        if parse_utc(clocks[row["source_object_key"]]["get_receipt_utc"]) == latest_receipt
    ]
    identities = {
        (row["source_object_key"], int(row["band"]), row["source_object_sha256"])
        for row in latest
    }
    if len(identities) != 1:
        raise ValueError(f"ambiguous latest accepted source for {station} {event_date} at {decision_utc}")
    return next(iter(identities))


def latency_summary(clocks: dict[str, dict[str, Any]]) -> dict[str, Any]:
    parse_seconds = [row["get_to_parse_seconds"] for row in clocks.values()]
    ledger_seconds = [row["get_to_ledger_record_seconds"] for row in clocks.values()]
    if not parse_seconds:
        raise ValueError("no source objects were available for timing analysis")
    return {
        "object_count": len(parse_seconds),
        "get_to_parser_completion_seconds": {
            "max": max(parse_seconds),
            "median": statistics.median(parse_seconds),
            "min": min(parse_seconds),
            "p90_nearest_rank": sorted(parse_seconds)[max(0, int(0.90 * len(parse_seconds) + 0.999999) - 1)],
            "p95_nearest_rank": sorted(parse_seconds)[max(0, int(0.95 * len(parse_seconds) + 0.999999) - 1)],
        },
        "get_to_ledger_record_timestamp_seconds": {
            "max": max(ledger_seconds),
            "median": statistics.median(ledger_seconds),
            "min": min(ledger_seconds),
            "p90_nearest_rank": sorted(ledger_seconds)[max(0, int(0.90 * len(ledger_seconds) + 0.999999) - 1)],
            "p95_nearest_rank": sorted(ledger_seconds)[max(0, int(0.95 * len(ledger_seconds) + 0.999999) - 1)],
        },
        "parser_completion_after_get_count": sum(value > 0 for value in parse_seconds),
        "ledger_record_after_parser_completion_count": sum(
            parse_utc(row["ledger_recorded_utc"]) > parse_utc(row["parser_completed_utc"])
            for row in clocks.values()
        ),
    }


def compare_decisions(
    alignment_rows: list[dict[str, Any]],
    decision_rows: list[dict[str, Any]],
    clocks: dict[str, dict[str, Any]],
    cutoff_utc: str,
) -> dict[str, Any]:
    decision_rows = [row for row in decision_rows if row.get("record_type") != "manifest"]
    cutoff = parse_utc(cutoff_utc)
    within = [row for row in decision_rows if parse_utc(row["decision_time_utc"]) <= cutoff]
    after = [row for row in decision_rows if parse_utc(row["decision_time_utc"]) > cutoff]

    by_basis: dict[str, dict[str, int]] = {}
    selections: dict[str, list[tuple[str, int, str] | None]] = {}
    for basis in READY_FIELDS:
        chosen = []
        per_date: dict[str, dict[str, int]] = {}
        for decision in within:
            selected = select_latest_ready(
                alignment_rows,
                clocks,
                station=decision["station"],
                event_date=decision["event_date_fixed_lstd"],
                decision_utc=decision["decision_time_utc"],
                readiness=basis,
            )
            chosen.append(selected)
            cell = per_date.setdefault(decision["event_date_fixed_lstd"], {"rows": 0, "available": 0})
            cell["rows"] += 1
            cell["available"] += int(selected is not None)
        selections[basis] = chosen
        by_basis[basis] = {
            "available_decision_rows": sum(selected is not None for selected in chosen),
            "decision_rows_by_event_date": per_date,
        }

    get_selected = selections["get_receipt"]
    comparisons: dict[str, Any] = {}
    for basis in ("parser_complete", "ledger_record"):
        other = selections[basis]
        comparisons[basis] = {
            "availability_classification_changed_rows": sum((a is None) != (b is None) for a, b in zip(get_selected, other)),
            "selected_source_identity_changed_rows": sum(a != b for a, b in zip(get_selected, other)),
            "get_receipt_source_available_but_basis_not_ready_rows": sum(a is not None and b is None for a, b in zip(get_selected, other)),
            "basis_ready_but_get_receipt_source_unavailable_rows": sum(a is None and b is not None for a, b in zip(get_selected, other)),
        }
    return {
        "capture_cutoff_utc": ndfd.iso_utc(cutoff),
        "decision_rows_total": len(decision_rows),
        "decision_rows_within_capture_cutoff": len(within),
        "decision_rows_after_capture_cutoff": len(after),
        "availability_by_readiness_basis": by_basis,
        "changes_relative_to_get_receipt_selection": comparisons,
        "selection_rule": "A candidate is eligible only if its readiness timestamp is strictly before the decision; among eligible candidates select the latest successful local GET receipt; equal-latest identities fail closed.",
    }


def atomic_json(path: Path, payload: dict[str, Any]) -> str:
    path = path.resolve()
    if not path.is_relative_to(DERIVED_ROOT.resolve()) or path == DERIVED_ROOT.resolve():
        raise ValueError(f"output must be within {DERIVED_ROOT}")
    if path.exists():
        raise FileExistsError(f"refusing to overwrite {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    encoded = (json.dumps(payload, indent=2, sort_keys=True) + "\n").encode("utf-8")
    fd, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(encoded)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_name, path)
    finally:
        if os.path.exists(temp_name):
            os.unlink(temp_name)
    return hashlib.sha256(encoded).hexdigest()


def run(
    *,
    config_path: Path,
    alignment_path: Path,
    availability_path: Path,
    output_path: Path,
    stamp: str,
) -> dict[str, Any]:
    if not re.fullmatch(r"\d{8}T\d{4}Z", stamp):
        raise ValueError("stamp must use YYYYMMDDTHHMMZ")
    config_path = config_path if config_path.is_absolute() else ndfd.ROOT / config_path
    alignment_path = alignment_path if alignment_path.is_absolute() else ndfd.ROOT / alignment_path
    availability_path = availability_path if availability_path.is_absolute() else ndfd.ROOT / availability_path
    output_path = output_path if output_path.is_absolute() else ndfd.ROOT / output_path
    config = ndfd.load_config(config_path)
    ledger_path = ndfd.resolve_path(config, "ledger_path")
    ledger = ndfd.HashChainLedger(ledger_path)
    objects = latest_objects(ledger.entries)
    clocks = object_clock_map(objects)
    alignment_records = read_jsonl(alignment_path)
    availability_records = read_jsonl(availability_path)
    alignment_manifest, alignment_rows = alignment_records[0], alignment_records[1:]
    availability_manifest, decision_rows = availability_records[0], availability_records[1:]

    alignment_hash = hashlib.sha256(alignment_path.read_bytes()).hexdigest()
    availability_hash = hashlib.sha256(availability_path.read_bytes()).hexdigest()
    config_hash = hashlib.sha256(config_path.read_bytes()).hexdigest()
    if alignment_manifest.get("source_config_sha256") != config_hash:
        raise ValueError("alignment config hash differs from requested config")
    if alignment_manifest.get("labels_or_market_data_read") is not False:
        raise ValueError("alignment manifest does not prove source-only scope")
    if availability_manifest.get("labels_or_market_data_read") is not False:
        raise ValueError("availability manifest does not prove source-only scope")
    if availability_manifest.get("forecast_or_trading_scores_created") is not False:
        raise ValueError("availability manifest does not prove no-score scope")
    if availability_manifest.get("source_alignment_sha256") != alignment_hash:
        raise ValueError("availability input is not bound to the requested alignment")
    alignment_tail = alignment_manifest.get("source_ledger_tail_sha256")
    prefix_end = next(
        (index + 1 for index, entry in enumerate(ledger.entries) if entry.get("entry_hash") == alignment_tail),
        None,
    )
    if prefix_end is None:
        raise ValueError("alignment ledger tail is not a prefix of the current hash chain")
    prefix_objects = latest_objects(ledger.entries[:prefix_end])

    aligned_hashes: dict[str, str] = {}
    for row in alignment_rows:
        key = row["source_object_key"]
        digest = row["source_object_sha256"]
        if key in aligned_hashes and aligned_hashes[key] != digest:
            raise ValueError(f"alignment has conflicting hashes for {key}")
        aligned_hashes[key] = digest
        timing = clocks.get(key)
        if timing is None or timing["sha256"] != digest:
            raise ValueError(f"alignment object identity differs from current ledger for {key}")
        if parse_utc(timing["get_receipt_utc"]) != parse_utc(row["successful_get_receipt_utc"]):
            raise ValueError(f"alignment receipt differs from ledger for {key}")
    if set(aligned_hashes) != set(clocks):
        raise ValueError("alignment object set differs from the current capture ledger")
    if {entry["key"]: entry["sha256"] for entry in prefix_objects} != aligned_hashes:
        raise ValueError("alignment object identities do not match its declared ledger prefix")

    comparison = compare_decisions(
        alignment_rows,
        decision_rows,
        clocks,
        availability_manifest["capture_cutoff_utc"],
    )
    if comparison["decision_rows_total"] != int(availability_manifest["decision_rows"]):
        raise ValueError("decision-row count differs from its source manifest")
    if comparison["availability_by_readiness_basis"]["get_receipt"]["available_decision_rows"] != int(
        availability_manifest["source_available_decision_rows"]
    ):
        raise ValueError("GET-receipt selector does not reproduce the source availability manifest")

    payload = {
        "audit_id": VERSION,
        "schema_version": 1,
        "artifact_stamp": stamp,
        "status": "PASS",
        "interpretation": (
            "The adopted source cutoff remains successful local GET receipt. This sensitivity measures later parser and ledger-record timestamps. "
            "The ledger timestamp is assigned before append/fsync completes, so it is a recorded readiness marker, not a measured downstream-consumer wake time. "
            "No source-first-public time, forecast skill, or market value is established."
        ),
        "labels_or_market_data_read": False,
        "forecast_or_trading_scores_created": False,
        "audit_completed_utc": ndfd.iso_utc(datetime.now(UTC)),
        "config_path": config_path.relative_to(ndfd.ROOT).as_posix(),
        "config_sha256": config_hash,
        "ledger_path": ledger_path.relative_to(ndfd.ROOT).as_posix(),
        "ledger_entry_count": len(ledger.entries),
        "ledger_tail_sha256": ledger.entries[-1]["entry_hash"] if ledger.entries else None,
        "alignment_path": alignment_path.relative_to(ndfd.ROOT).as_posix(),
        "alignment_sha256": alignment_hash,
        "alignment_ledger_prefix_tail_sha256": alignment_manifest["source_ledger_tail_sha256"],
        "availability_path": availability_path.relative_to(ndfd.ROOT).as_posix(),
        "availability_sha256": availability_hash,
        "readiness_bases": {
            "get_receipt": "successful local GET response receipt; existing adopted source as-of rule",
            "parser_complete": "parser_completed_utc from OBJECT_READY/OBJECT_REPAIRED after GRIB parse returned",
            "ledger_record": "timestamp_utc assigned immediately before appending the ready ledger entry; append completion itself is not separately timestamped",
        },
        "object_timing": latency_summary(clocks),
        "decision_sensitivity": comparison,
    }
    output_sha256 = atomic_json(output_path, payload)
    payload["output_path"] = output_path.relative_to(ndfd.ROOT).as_posix()
    payload["output_sha256"] = output_sha256
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=ndfd.DEFAULT_CONFIG)
    parser.add_argument("--alignment", type=Path, required=True)
    parser.add_argument("--availability", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--stamp", required=True)
    args = parser.parse_args()
    result = run(
        config_path=args.config,
        alignment_path=args.alignment,
        availability_path=args.availability,
        output_path=args.output,
        stamp=args.stamp,
    )
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
