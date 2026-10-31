"""Bind NDFD parser-completion timestamps to an existing interval alignment.

This source-only sidecar preserves the GET-receipt rule in the parent
alignment. Parser completion is useful lineage for an event-driven consumer,
but is not proof that a downstream feature consumer accepted the data.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.research import audit_ndfd_parser_acceptance_timing_v1 as timing
from scripts.research import ndfd_edited_maxt_c1b_v1 as ndfd

UTC = timezone.utc
DERIVED_ROOT = (ROOT / "data" / "derived" / "ndfd_edited_maxt_c1b_v1").resolve()
VERSION = "ndfd_parser_acceptance_alignment_sidecar_v1"


def enrich_alignment_rows(
    rows: list[dict[str, Any]],
    clocks: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    """Add hash-bound parser and pre-append timestamps without changing eligibility."""
    enriched: list[dict[str, Any]] = []
    for source_row in rows:
        row = dict(source_row)
        key = row["source_object_key"]
        digest = row["source_object_sha256"]
        clock = clocks.get(key)
        if clock is None or clock["sha256"] != digest:
            raise ValueError(f"alignment object identity is not bound to ledger: {key}")
        if row.get("availability_basis") != "successful_get_response_receipt":
            raise ValueError(f"alignment row has no successful local receipt: {key}")
        if timing.parse_utc(row["successful_get_receipt_utc"]) != timing.parse_utc(clock["get_receipt_utc"]):
            raise ValueError(f"alignment receipt differs from ledger: {key}")
        row["source_parser_completed_utc"] = clock["parser_completed_utc"]
        row["source_ledger_entry_timestamp_preappend_utc"] = clock["ledger_recorded_utc"]
        row["source_get_to_parser_completion_seconds"] = clock["get_to_parse_seconds"]
        enriched.append(row)
    return enriched


def atomic_write_jsonl(path: Path, records: list[dict[str, Any]]) -> str:
    path = path.resolve()
    if not path.is_relative_to(DERIVED_ROOT) or path == DERIVED_ROOT:
        raise ValueError(f"output must stay within {DERIVED_ROOT}")
    if path.exists():
        raise FileExistsError(f"refusing to overwrite {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    encoded = ("\n".join(
        json.dumps(record, sort_keys=True, separators=(",", ":")) for record in records
    ) + "\n").encode("utf-8")
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(encoded)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    return hashlib.sha256(encoded).hexdigest()


def run(
    *,
    config_path: Path,
    alignment_path: Path,
    output_path: Path,
    stamp: str,
) -> dict[str, Any]:
    if not re.fullmatch(r"\d{8}T\d{4}Z", stamp):
        raise ValueError("stamp must use YYYYMMDDTHHMMZ")
    config_path = config_path if config_path.is_absolute() else ROOT / config_path
    alignment_path = alignment_path if alignment_path.is_absolute() else ROOT / alignment_path
    output_path = output_path if output_path.is_absolute() else ROOT / output_path
    config = ndfd.load_config(config_path)
    config_sha256 = hashlib.sha256(config_path.read_bytes()).hexdigest()
    alignment_records = timing.read_jsonl(alignment_path)
    alignment_manifest, alignment_rows = alignment_records[0], alignment_records[1:]
    if alignment_manifest.get("source_config_sha256") != config_sha256:
        raise ValueError("alignment config hash differs from requested config")
    if alignment_manifest.get("labels_or_market_data_read") is not False:
        raise ValueError("alignment manifest does not prove source-only scope")
    if alignment_manifest.get("forecast_or_trading_scores_created") is not False:
        raise ValueError("alignment manifest does not prove no-score scope")

    ledger_path = ndfd.resolve_path(config, "ledger_path")
    ledger = ndfd.HashChainLedger(ledger_path)
    prefix_tail = alignment_manifest.get("source_ledger_tail_sha256")
    prefix_end = next(
        (index + 1 for index, entry in enumerate(ledger.entries)
         if entry.get("entry_hash") == prefix_tail),
        None,
    )
    if prefix_end is None:
        raise ValueError("alignment ledger tail is not a prefix of the current hash chain")
    prefix_entries = ledger.entries[:prefix_end]
    objects = timing.latest_objects(prefix_entries)
    clocks = timing.object_clock_map(objects)
    aligned_hashes: dict[str, str] = {}
    for row in alignment_rows:
        key = row["source_object_key"]
        digest = row["source_object_sha256"]
        if key in aligned_hashes and aligned_hashes[key] != digest:
            raise ValueError(f"alignment has conflicting object hashes: {key}")
        aligned_hashes[key] = digest
    if set(aligned_hashes) != set(clocks):
        raise ValueError("alignment object set differs from its declared ledger prefix")
    if {entry["key"]: entry["sha256"] for entry in objects} != aligned_hashes:
        raise ValueError("alignment object identities differ from their ledger prefix")

    enriched = enrich_alignment_rows(alignment_rows, clocks)
    alignment_sha256 = hashlib.sha256(alignment_path.read_bytes()).hexdigest()
    payload = {
        "record_type": "manifest",
        "schema_version": 1,
        "sidecar_id": VERSION,
        "artifact_stamp": stamp,
        "status": "PASS",
        "source_config_path": config_path.relative_to(ROOT).as_posix(),
        "source_config_sha256": config_sha256,
        "source_alignment_path": alignment_path.relative_to(ROOT).as_posix(),
        "source_alignment_sha256": alignment_sha256,
        "source_ledger_path": ledger_path.relative_to(ROOT).as_posix(),
        "source_ledger_prefix_tail_sha256": prefix_tail,
        "source_ledger_prefix_entry_count": prefix_end,
        "source_object_count": len(objects),
        "source_alignment_rows": len(enriched),
        "timestamp_semantics": {
            "source_parser_completed_utc": "The collector parser returned after validating and extracting the GRIB station-band values.",
            "source_ledger_entry_timestamp_preappend_utc": "The ledger timestamp is assigned before append/fsync and is not a consumer-ready timestamp.",
            "downstream_feature_consumer_acceptance_measured": False,
            "eligibility_rule_changed": False,
        },
        "labels_or_market_data_read": False,
        "forecast_or_trading_scores_created": False,
        "output_path": output_path.relative_to(ROOT).as_posix(),
        "audit_completed_utc": ndfd.iso_utc(datetime.now(UTC)),
    }
    output_sha256 = atomic_write_jsonl(output_path, [payload, *enriched])
    payload["output_sha256"] = output_sha256
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=ndfd.DEFAULT_CONFIG)
    parser.add_argument("--alignment", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--stamp", required=True)
    args = parser.parse_args()
    result = run(
        config_path=args.config,
        alignment_path=args.alignment,
        output_path=args.output,
        stamp=args.stamp,
    )
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
