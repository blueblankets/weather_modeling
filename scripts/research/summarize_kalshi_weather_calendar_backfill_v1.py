"""Build compact tracked summaries from the raw Kalshi backfill receipts."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.research.kalshi_collection_integrity_v1 import verify_collection_terminal_ledger


SCHEMA_VERSION = 1


LEDGER_COLUMNS = [
    "station",
    "series_ticker",
    "event_date",
    "event_ticker",
    "terminal_status",
    "existing_archive_candles",
    "market_count",
    "candle_source",
    "enumeration_endpoint",
    "enumeration_http_status",
    "enumeration_response_sha256",
    "enumeration_source_page_sha256s",
    "settlement_resolved",
    "settlement_malformed",
    "settlement_scoring_basis",
    "result_counts",
    "expiration_values",
    "settlement_ts",
    "contract_count",
    "api_chunk_count",
    "api_candle_rows",
    "api_empty_chunks",
]


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def stable_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temporary.replace(path)


def read_terminals(collector_dir: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for path in sorted((collector_dir / "terminal").glob("KXHIGH*/*.json")):
        record = json.loads(path.read_text(encoding="utf-8"))
        key = (str(record["series_ticker"]), str(record["event_date"]))
        if key in seen:
            raise ValueError(f"duplicate terminal key {key}")
        seen.add(key)
        rows.append(record)
    return sorted(rows, key=lambda row: (str(row["event_date"]), str(row["series_ticker"])))


def compact_row(record: dict[str, Any]) -> dict[str, Any]:
    enumeration = record.get("enumeration") if isinstance(record.get("enumeration"), dict) else {}
    settlement = record.get("settlement") if isinstance(record.get("settlement"), dict) else {}
    contracts = record.get("contracts") if isinstance(record.get("contracts"), list) else []
    chunks = [
        chunk
        for contract in contracts
        for chunk in (contract.get("chunks") if isinstance(contract.get("chunks"), list) else [])
        if isinstance(chunk, dict)
    ]
    settlement_resolved = bool(settlement.get("resolved"))
    scoring_basis = settlement.get("scoring_basis") or ""
    if settlement and not settlement_resolved:
        scoring_basis = "unresolved_or_nonbinary"
    return {
        "station": record.get("station"),
        "series_ticker": record.get("series_ticker"),
        "event_date": record.get("event_date"),
        "event_ticker": record.get("event_ticker"),
        "terminal_status": record.get("terminal_status"),
        "existing_archive_candles": bool(record.get("existing_archive_candles")),
        "market_count": int(record.get("market_count") or 0),
        "candle_source": record.get("candle_source") or "",
        "enumeration_endpoint": enumeration.get("endpoint") or "",
        "enumeration_http_status": enumeration.get("status_code"),
        "enumeration_response_sha256": (
            enumeration.get("raw_response_sha256")
            or enumeration.get("enumeration_evidence_sha256")
            or ""
        ),
        "enumeration_source_page_sha256s": json.dumps(
            enumeration.get("source_page_sha256s", []), separators=(",", ":")
        ),
        "settlement_resolved": settlement_resolved,
        "settlement_malformed": bool(settlement.get("malformed")),
        "settlement_scoring_basis": scoring_basis,
        "result_counts": json.dumps(settlement.get("result_counts", {}), sort_keys=True, separators=(",", ":")),
        "expiration_values": json.dumps(settlement.get("expiration_values", []), separators=(",", ":")),
        "settlement_ts": json.dumps(settlement.get("settlement_ts", []), separators=(",", ":")),
        "contract_count": len(contracts),
        "api_chunk_count": len(chunks),
        "api_candle_rows": sum(int(chunk.get("candle_count") or 0) for chunk in chunks),
        "api_empty_chunks": sum(1 for chunk in chunks if chunk.get("status") == "ok_empty"),
    }


def run(collector_dir: Path, output_dir: Path) -> dict[str, Any]:
    collector_dir = collector_dir.resolve()
    output_dir = output_dir.resolve()
    manifest_path = collector_dir / "COLLECTION_MANIFEST.json"
    integrity = verify_collection_terminal_ledger(collector_dir)
    raw_manifest = integrity["manifest"]
    expected = int(raw_manifest["expected_target_count"])
    terminals = integrity["records"]
    if len(terminals) != expected:
        raise ValueError(f"terminal files {len(terminals)} != expected {expected}")
    compact = [compact_row(record) for record in terminals]

    output_dir.mkdir(parents=True, exist_ok=True)
    ledger_path = output_dir / "COLLECTION_LEDGER.csv"
    with ledger_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=LEDGER_COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(compact)

    status_counts = Counter(str(row["terminal_status"]) for row in compact)
    per_series: dict[str, dict[str, Any]] = {}
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in compact:
        grouped[str(row["series_ticker"])].append(row)
    for series, rows in sorted(grouped.items()):
        present = [row for row in rows if int(row["market_count"]) > 0]
        accepted = [row for row in rows if row["terminal_status"] == "accepted"]
        per_series[series] = {
            "station": rows[0]["station"],
            "targets": len(rows),
            "terminal_status_counts": dict(sorted(Counter(str(row["terminal_status"]) for row in rows).items())),
            "market_present_dates": len(present),
            "accepted_dates": len(accepted),
            "earliest_market_present_date": min((str(row["event_date"]) for row in present), default=None),
            "latest_market_present_date": max((str(row["event_date"]) for row in present), default=None),
            "earliest_accepted_date": min((str(row["event_date"]) for row in accepted), default=None),
            "latest_accepted_date": max((str(row["event_date"]) for row in accepted), default=None),
        }

    conflict_statuses = {
        status: count
        for status, count in sorted(status_counts.items())
        if status not in {"accepted", "genuine_no_market"}
    }
    summary = {
        "schema_version": SCHEMA_VERSION,
        "source_collection_manifest": {
            "path": str(manifest_path),
            "sha256": sha256_file(manifest_path),
            "collector_sha256": raw_manifest.get("collector_sha256"),
            "historical_cutoff": raw_manifest.get("historical_cutoff"),
            "terminal_ledger_integrity": {
                key: value
                for key, value in integrity.items()
                if key not in {"records", "manifest"}
            },
        },
        "start_date": raw_manifest.get("start_date"),
        "end_date": raw_manifest.get("end_date"),
        "expected_target_count": expected,
        "terminal_target_count": len(compact),
        "unexamined_or_retryable_count": 0,
        "terminal_status_counts": dict(sorted(status_counts.items())),
        "terminal_conflict_or_failure_counts": conflict_statuses,
        "accepted_target_count": int(status_counts.get("accepted", 0)),
        "genuine_no_market_target_count": int(status_counts.get("genuine_no_market", 0)),
        "market_present_target_count": sum(1 for row in compact if int(row["market_count"]) > 0),
        "api_candle_rows_acquired": sum(int(row["api_candle_rows"]) for row in compact),
        "api_chunk_count": sum(int(row["api_chunk_count"]) for row in compact),
        "ledger": {
            "path": str(ledger_path),
            "rows": len(compact),
            "bytes": ledger_path.stat().st_size,
            "sha256": sha256_file(ledger_path),
        },
        "series": per_series,
    }
    summary_path = output_dir / "COLLECTION_SUMMARY.json"
    stable_json(summary_path, summary)
    summary["summary_sha256"] = sha256_file(summary_path)
    return summary


def parse_args() -> argparse.Namespace:
    repo = Path(__file__).resolve().parents[2]
    workspace = repo.parents[1] if repo.parent.name == ".worktrees" else repo
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--collector-dir",
        type=Path,
        default=workspace / "data/external/kalshi_weather_calendar_backfill_v1",
    )
    parser.add_argument("--output-dir", type=Path, required=True)
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    print(json.dumps(run(args.collector_dir, args.output_dir), indent=2, sort_keys=True))
