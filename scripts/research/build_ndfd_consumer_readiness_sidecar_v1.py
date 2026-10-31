"""Make the unmeasured downstream-consumer clock explicit for NDFD rows.

This source-only handoff binds GET and parser timestamps to an existing parser
lineage sidecar. It does not claim that a C1+B feature consumer accepted the
row. Event eligibility must fail closed until that consumer records a ready
time after validation and durable output append.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
DERIVED_ROOT = (ROOT / "data" / "derived" / "ndfd_edited_maxt_c1b_v1").resolve()
VERSION = "ndfd_downstream_consumer_readiness_sidecar_v1"

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.research import build_ndfd_parser_acceptance_sidecar_v1 as parser_sidecar
from scripts.research import ndfd_edited_maxt_c1b_v1 as ndfd


def add_unmeasured_consumer_state(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Preserve source lineage and fail closed on missing consumer acceptance."""
    output: list[dict[str, Any]] = []
    for source_row in rows:
        row = dict(source_row)
        required = (
            "source_object_key",
            "source_object_sha256",
            "station",
            "band",
            "successful_get_receipt_utc",
            "source_parser_completed_utc",
            "source_ledger_entry_timestamp_preappend_utc",
        )
        if any(row.get(key) is None for key in required):
            raise ValueError("parser lineage row is missing a source identity or stage timestamp")
        if row.get("availability_basis") != "successful_get_response_receipt":
            raise ValueError("parser lineage row has no successful local GET receipt")

        get_time = ndfd.parse_utc(row["successful_get_receipt_utc"])
        parser_time = ndfd.parse_utc(row["source_parser_completed_utc"])
        ledger_time = ndfd.parse_utc(row["source_ledger_entry_timestamp_preappend_utc"])
        if parser_time < get_time:
            raise ValueError("parser completion precedes successful GET receipt")
        if ledger_time < parser_time:
            raise ValueError("pre-append ledger timestamp precedes parser completion")

        row["downstream_consumer_feature_ready_utc"] = None
        row["downstream_consumer_acceptance_status"] = "unmeasured_by_source_capture"
        output.append(row)
    return output


def build_records(
    parser_records: list[dict[str, Any]],
    *,
    parser_sidecar_path: Path,
    parser_sidecar_sha256: str,
    output_path: Path,
    stamp: str,
) -> list[dict[str, Any]]:
    if not re.fullmatch(r"\d{8}T\d{4}Z", stamp):
        raise ValueError("stamp must use YYYYMMDDTHHMMZ")
    if not parser_records or parser_records[0].get("record_type") != "manifest":
        raise ValueError("parser lineage sidecar is missing its manifest")
    source_manifest = parser_records[0]
    if source_manifest.get("status") != "PASS":
        raise ValueError("parser lineage sidecar is not a passing artifact")
    if source_manifest.get("labels_or_market_data_read") is not False:
        raise ValueError("parser lineage sidecar does not prove source-only scope")
    if source_manifest.get("forecast_or_trading_scores_created") is not False:
        raise ValueError("parser lineage sidecar does not prove no-score scope")

    source_rows = parser_records[1:]
    rows = add_unmeasured_consumer_state(source_rows)
    if len(rows) != source_manifest.get("source_alignment_rows"):
        raise ValueError("parser lineage row count differs from its manifest")

    manifest = {
        "record_type": "manifest",
        "schema_version": 1,
        "sidecar_id": VERSION,
        "artifact_stamp": stamp,
        "status": "PASS",
        "source_parser_sidecar_path": parser_sidecar_path.resolve().relative_to(ROOT).as_posix(),
        "source_parser_sidecar_sha256": parser_sidecar_sha256,
        "source_alignment_sha256": source_manifest["source_alignment_sha256"],
        "source_ledger_prefix_tail_sha256": source_manifest["source_ledger_prefix_tail_sha256"],
        "source_object_count": source_manifest["source_object_count"],
        "source_alignment_rows": len(rows),
        "downstream_consumer_feature_ready_rows": 0,
        "downstream_consumer_acceptance_unmeasured_rows": len(rows),
        "timestamp_semantics": {
            "successful_get_receipt_utc": "Local successful GET response receipt; source-level receipt only.",
            "source_parser_completed_utc": "Parser validation and station-band extraction completion; upstream of a model feature consumer.",
            "source_ledger_entry_timestamp_preappend_utc": "Assigned before ledger append/fsync; not proof of durable consumer acceptance.",
            "downstream_consumer_feature_ready_utc": "Null until the downstream feature consumer validates the output schema and durably appends its accepted feature row.",
            "event_eligibility_rule": "For every required input, require downstream_consumer_feature_ready_utc <= decision_time_utc; a null ready time fails closed.",
            "downstream_feature_consumer_acceptance_measured": False,
            "source_availability_rule_changed": False,
        },
        "labels_or_market_data_read": False,
        "forecast_or_trading_scores_created": False,
        "output_path": output_path.resolve().relative_to(ROOT).as_posix(),
        "audit_completed_utc": ndfd.iso_utc(datetime.now(timezone.utc)),
    }
    return [manifest, *rows]


def run(*, parser_sidecar_path: Path, output_path: Path, stamp: str) -> dict[str, Any]:
    parser_sidecar_path = parser_sidecar_path.resolve()
    output_path = output_path.resolve()
    if not parser_sidecar_path.is_file():
        raise FileNotFoundError(parser_sidecar_path)
    records = [
        json.loads(line)
        for line in parser_sidecar_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    digest = hashlib.sha256(parser_sidecar_path.read_bytes()).hexdigest()
    output_records = build_records(
        records,
        parser_sidecar_path=parser_sidecar_path,
        parser_sidecar_sha256=digest,
        output_path=output_path,
        stamp=stamp,
    )
    output_digest = parser_sidecar.atomic_write_jsonl(output_path, output_records)
    return {**output_records[0], "output_sha256": output_digest}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--parser-sidecar", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--stamp", required=True)
    args = parser.parse_args()
    parser_sidecar_path = args.parser_sidecar if args.parser_sidecar.is_absolute() else ROOT / args.parser_sidecar
    output_path = args.output if args.output.is_absolute() else ROOT / args.output
    print(json.dumps(run(parser_sidecar_path=parser_sidecar_path, output_path=output_path, stamp=args.stamp), indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
