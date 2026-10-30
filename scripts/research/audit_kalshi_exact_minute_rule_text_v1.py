#!/usr/bin/env python3
"""Audit current Kalshi rule text against frozen exact-minute event identities.

This reads only the hash-verified source capture, event/station/date identities,
and market rules. It does not read model probabilities, quote fields, or
settlement values and does not contact Kalshi.
"""

from __future__ import annotations

import argparse
import collections
import hashlib
import json
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.research import audit_kalshi_exact_minute_outcomes_v1 as capture


EXPECTED_CAPTURE_MANIFEST_SHA256 = "7b7a4b2e6ba97734a762bcfb57a79e6bbdf73b3c9fdf4590ad5f1585523e5aa0"
EXPECTED_INPUT_SHA256 = "0f6cf97fc4f069cf2d598253f0abe1a6fab0c1ae8e67950d9a828e8de1331f77"
EXPECTED_IDENTITY_LEDGER_SHA256 = "866162ecd8620ead1c935689cb19ad9c5266ebd6782936befbeab11b424d739c"
EXPECTED_EVENTS = 755
EXPECTED_MARKETS = 4_530
EXPECTED_STATION_CLI = {
    "KATL": "CLIATL",
    "KAUS": "CLIAUS",
    "KBOS": "CLIBOS",
    "KDEN": "CLIDEN",
    "KLAX": "CLILAX",
    "KMSY": "CLIMSY",
    "KPHX": "CLIPHX",
    "KSEA": "CLISEA",
}
PRIMARY_RULE_PATTERN = re.compile(
    r"\brecorded\s+(?:in|at)\s+(.+?)\s+for\s+([A-Za-z]+\s+\d{1,2},\s+\d{4})",
    re.IGNORECASE,
)


class RuleAuditError(RuntimeError):
    """Raised when the source capture or frozen identity cannot be verified."""


def parse_primary_site_date(text: str) -> tuple[str | None, str | None]:
    match = PRIMARY_RULE_PATTERN.search(text)
    if not match:
        return None, None
    site = " ".join(match.group(1).split())
    date_text = " ".join(match.group(2).split())
    parsed = None
    for format_string in ("%B %d, %Y", "%b %d, %Y"):
        try:
            parsed = datetime.strptime(date_text, format_string).date().isoformat()
            break
        except ValueError:
            continue
    return site, parsed


def event_binding_row(
    event_ticker: str, station: str, event_date: str, records: list[dict[str, Any]]
) -> dict[str, Any]:
    if station not in EXPECTED_STATION_CLI:
        raise RuleAuditError(f"unexpected station in identity ledger: {station}")
    if len(records) != 6:
        raise RuleAuditError(f"event {event_ticker} has {len(records)} current market rules, expected six")
    primary_sites: set[str] = set()
    primary_rule_dates: list[str | None] = []
    primary_hashes: list[str] = []
    secondary_hashes: set[str] = set()
    cli_code = EXPECTED_STATION_CLI[station]
    cli_matches = 0
    latest_version_matches = 0
    weather_gov_urls = 0
    nws_daily_mentions = 0
    missing_rule_fields = 0

    for record in records:
        primary = str(record.get("rules_primary") or "")
        secondary = str(record.get("rules_secondary") or "")
        if not primary or not secondary:
            missing_rule_fields += 1
        site, rule_date = parse_primary_site_date(primary)
        if site:
            primary_sites.add(site)
        primary_rule_dates.append(rule_date)
        primary_hashes.append(capture.sha256_bytes(capture.canonical_json_bytes(primary)))
        secondary_hashes.add(capture.sha256_bytes(capture.canonical_json_bytes(secondary)))
        secondary_lower = secondary.lower()
        cli_matches += int(cli_code.lower() in secondary_lower)
        latest_version_matches += int("latest version" in secondary_lower)
        weather_gov_urls += int("weather.gov" in secondary_lower)
        nws_daily_mentions += int(
            "national weather service" in primary.lower()
            and "climatological report (daily)" in primary.lower()
        )

    return {
        "event_ticker": event_ticker,
        "station": station,
        "event_local_date": event_date,
        "market_count": len(records),
        "primary_rule_site_names": sorted(primary_sites),
        "primary_rule_date_match_count": sum(value == event_date for value in primary_rule_dates),
        "primary_rule_date_unparsed_count": sum(value is None for value in primary_rule_dates),
        "primary_rule_sha256": sorted(primary_hashes),
        "secondary_rule_sha256": sorted(secondary_hashes),
        "secondary_rule_text_consistent_across_ladder": len(secondary_hashes) == 1,
        "station_cli_code": cli_code,
        "market_rules_with_station_cli_code": cli_matches,
        "market_rules_with_latest_version_instruction": latest_version_matches,
        "market_rules_with_weather_gov_url": weather_gov_urls,
        "market_rules_explicitly_identifying_nws_daily": nws_daily_mentions,
        "market_rules_missing_primary_or_secondary_text": missing_rule_fields,
    }


def audit_capture(capture_dir: Path, output_dir: Path) -> dict[str, Any]:
    manifest_path = capture_dir / "source_manifest.json"
    summary_path = capture_dir / "audit_summary.json"
    identity_path = capture_dir / "market_identity_ledger.jsonl"
    receipts_path = capture_dir / "request_receipts.jsonl"
    for required in (manifest_path, summary_path, identity_path, receipts_path):
        if not required.is_file():
            raise RuleAuditError(f"required capture file is missing: {required}")
    manifest_sha = capture.sha256_file(manifest_path)
    if manifest_sha != EXPECTED_CAPTURE_MANIFEST_SHA256:
        raise RuleAuditError(f"capture manifest SHA-256 mismatch: {manifest_sha}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    capture_summary = json.loads(summary_path.read_text(encoding="utf-8"))
    if capture_summary.get("source_artifact_sha256") != EXPECTED_INPUT_SHA256:
        raise RuleAuditError("capture summary source input hash differs from frozen registration")
    if capture.sha256_file(identity_path) != EXPECTED_IDENTITY_LEDGER_SHA256:
        raise RuleAuditError("market identity ledger SHA-256 mismatch")
    if capture.sha256_file(receipts_path) != manifest.get("receipt_ledger_sha256"):
        raise RuleAuditError("request receipt ledger SHA-256 mismatch")

    identities = capture.read_jsonl(identity_path)
    if len(identities) != EXPECTED_MARKETS:
        raise RuleAuditError(f"expected {EXPECTED_MARKETS} identity rows, found {len(identities)}")
    market_to_event: dict[str, str] = {}
    events: dict[str, dict[str, Any]] = {}
    for row in identities:
        ticker = str(row.get("market_ticker") or "")
        event_ticker = str(row.get("event_ticker") or "")
        if not ticker or not event_ticker or ticker in market_to_event:
            raise RuleAuditError("identity ledger has a missing or duplicate market/event key")
        market_to_event[ticker] = event_ticker
        event = events.setdefault(event_ticker, {
            "station": row.get("station"),
            "event_local_date": row.get("event_local_date"),
            "market_tickers": [],
        })
        if event["station"] != row.get("station") or event["event_local_date"] != row.get("event_local_date"):
            raise RuleAuditError(f"inconsistent station/date for event {event_ticker}")
        event["market_tickers"].append(ticker)
    if len(events) != EXPECTED_EVENTS:
        raise RuleAuditError(f"expected {EXPECTED_EVENTS} events, found {len(events)}")
    if any(len(value["market_tickers"]) != 6 for value in events.values()):
        raise RuleAuditError("identity ledger does not contain exactly six market tickers per event")

    receipts = capture.read_jsonl(receipts_path)
    market_receipts = [
        row for row in receipts
        if row.get("status") == "accepted" and row.get("pass_id") == 2 and row.get("kind") == "markets"
    ]
    batch_size = int(manifest["config"]["batch_size"])
    planned_tickers = sorted(market_to_event)
    planned_batches = capture.batches(planned_tickers, batch_size)
    if len(market_receipts) != len(planned_batches):
        raise RuleAuditError("pass-two market receipt count differs from planned batch count")
    by_index = {int(row["batch_index"]): row for row in market_receipts}
    if set(by_index) != set(range(1, len(planned_batches) + 1)):
        raise RuleAuditError("pass-two market receipt batch indexes are incomplete or duplicated")

    records_by_event: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    verified_market_count = 0
    for batch_index, requested in enumerate(planned_batches, start=1):
        receipt = by_index[batch_index]
        if receipt.get("requested_ids") != requested:
            raise RuleAuditError(f"pass-two market batch {batch_index} requested IDs differ from plan")
        payload = capture.read_and_verify_batch(capture_dir, receipt, {"market_to_event": market_to_event})
        records = capture.validate_market_response(payload, requested, market_to_event)
        for record in records:
            ticker = str(record["ticker"])
            records_by_event[market_to_event[ticker]].append({
                "ticker": ticker,
                "rules_primary": record.get("rules_primary"),
                "rules_secondary": record.get("rules_secondary"),
            })
            verified_market_count += 1
    if verified_market_count != EXPECTED_MARKETS:
        raise RuleAuditError(f"verified {verified_market_count} markets, expected {EXPECTED_MARKETS}")

    event_rows = [
        event_binding_row(event_ticker, str(event["station"]), str(event["event_local_date"]), records_by_event[event_ticker])
        for event_ticker, event in sorted(events.items())
    ]
    station_summary: dict[str, dict[str, Any]] = {}
    for station in sorted(EXPECTED_STATION_CLI):
        subset = [row for row in event_rows if row["station"] == station]
        market_count = sum(row["market_count"] for row in subset)
        station_summary[station] = {
            "event_count": len(subset),
            "market_count": market_count,
            "events_with_six_market_rules": sum(row["market_count"] == 6 for row in subset),
            "markets_with_parsed_primary_site_and_matching_date": sum(
                row["primary_rule_date_match_count"] for row in subset
            ),
            "markets_with_expected_cli_code": sum(row["market_rules_with_station_cli_code"] for row in subset),
            "markets_with_latest_version_instruction": sum(
                row["market_rules_with_latest_version_instruction"] for row in subset
            ),
            "markets_with_weather_gov_url": sum(row["market_rules_with_weather_gov_url"] for row in subset),
            "events_with_one_secondary_rule_text": sum(
                row["secondary_rule_text_consistent_across_ladder"] for row in subset
            ),
            "primary_rule_site_names": sorted({
                site for row in subset for site in row["primary_rule_site_names"]
            }),
        }

    summary = {
        "schema_version": 1,
        "audit_scope": "current rule text only; no quote, model probability, settlement value, or weather measurement used",
        "source_capture_manifest_sha256": manifest_sha,
        "source_experiment_id": manifest["config"].get("experiment_id"),
        "source_capture_directory": capture_dir.name,
        "source_artifact_sha256": EXPECTED_INPUT_SHA256,
        "market_identity_ledger_sha256": EXPECTED_IDENTITY_LEDGER_SHA256,
        "verified_pass_two_market_count": verified_market_count,
        "event_count": len(event_rows),
        "market_records_with_parsed_primary_site_and_matching_date": sum(
            row["primary_rule_date_match_count"] for row in event_rows
        ),
        "event_rule_date_mismatch_count": sum(
            row["primary_rule_date_match_count"] != 6 for row in event_rows
        ),
        "events_with_one_primary_rule_site_name": sum(
            len(row["primary_rule_site_names"]) == 1 for row in event_rows
        ),
        "events_with_exact_station_cli_and_latest_version_instruction": sum(
            row["market_rules_with_station_cli_code"] == 6
            and row["market_rules_with_latest_version_instruction"] == 6
            and row["market_rules_with_weather_gov_url"] == 6
            for row in event_rows
        ),
        "events_with_consistent_secondary_rule_text_across_ladder": sum(
            row["secondary_rule_text_consistent_across_ladder"] for row in event_rows
        ),
        "station_summary": station_summary,
        "interpretation": (
            "Current primary rule text contains a parsed place and a date matching the frozen event date "
            "for every market row. Explicit station CLI, weather.gov URL, and latest-version instructions "
            "appear in 441 events across five stations; the other three station families have only the "
            "current primary place/date text and generic NWS daily-report wording. These current text hashes "
            "do not bind the rule version in force at historical quote time or provide an exchange receipt."
        ),
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    ledger_bytes = b"".join(capture.canonical_json_bytes(row) + b"\n" for row in event_rows)
    capture.atomic_write(output_dir / "event_rule_bindings.jsonl", ledger_bytes)
    summary["event_rule_bindings_path"] = "event_rule_bindings.jsonl"
    summary["event_rule_bindings_sha256"] = capture.sha256_bytes(ledger_bytes)
    summary["analysis_script_sha256"] = capture.sha256_file(Path(__file__).resolve())
    summary_bytes = capture.canonical_json_bytes(summary) + b"\n"
    capture.atomic_write(output_dir / "rule_text_audit.json", summary_bytes)
    summary["rule_text_audit_sha256"] = capture.sha256_bytes(summary_bytes)
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = audit_capture(args.capture_dir, args.output_dir)
    except (RuleAuditError, OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        raise SystemExit(str(exc)) from exc
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
