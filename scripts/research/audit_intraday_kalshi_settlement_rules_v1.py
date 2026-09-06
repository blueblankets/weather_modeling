"""Bind captured Kalshi high-temperature rules and compare settled values to labels."""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import math
import re
from collections import defaultdict
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = ROOT / "configs/intraday_kalshi_settlement_rule_audit_v1.json"


class SettlementRuleAuditError(RuntimeError):
    """Raised when captured evidence or a settlement invariant fails closed."""


def digest(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def canonical(value: Any) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode(
        "ascii"
    )


def resolve(value: str) -> Path:
    path = Path(value)
    return path.resolve() if path.is_absolute() else (ROOT / path).resolve()


def market_wins(record: dict[str, Any], value: float) -> bool:
    strike_type = record["strike_type"]
    if strike_type == "between":
        return float(record["floor_strike"]) <= value <= float(record["cap_strike"])
    if strike_type == "less":
        return value < float(record["cap_strike"])
    if strike_type == "greater":
        return value > float(record["floor_strike"])
    raise SettlementRuleAuditError(f"unknown strike type: {strike_type}")


def primary_location(rule: str) -> str | None:
    """Extract the named settlement location without assuming a CLI code."""
    match = re.search(
        r"(?:highest|maximum) temperature recorded (?:at|in) (.+?) for "
        r"[A-Z][a-z]{2,8} \d{1,2}, \d{4}",
        rule,
    )
    return match.group(1) if match else None


def load_labels(panel_index: dict[str, Any], stations: set[str]) -> dict[str, dict[str, float]]:
    result: dict[str, dict[str, float]] = {}
    for station in sorted(stations):
        panel_contract = panel_index["stations"][station]
        panel_config_path = resolve(panel_contract["derived_panel_config_path"])
        if digest(panel_config_path) != panel_contract["derived_panel_config_sha256"]:
            raise SettlementRuleAuditError(f"{station} panel config identity mismatch")
        panel_config = json.loads(panel_config_path.read_text(encoding="utf-8"))
        contract = panel_config["inputs"]["labels"]
        label_path = resolve(contract["path"])
        manifest_path = resolve(contract["manifest_path"])
        if (
            label_path.stat().st_size != int(contract["bytes"])
            or digest(label_path) != contract["sha256"]
            or digest(manifest_path) != contract["manifest_sha256"]
        ):
            raise SettlementRuleAuditError(f"{station} label identity mismatch")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest.get("verdict") != "PASS":
            raise SettlementRuleAuditError(f"{station} label manifest is not PASS")
        labels: dict[str, float] = {}
        with gzip.open(label_path, "rt", encoding="utf-8", newline="") as handle:
            for line_number, row in enumerate(csv.DictReader(handle), start=2):
                if row.get("station") != station:
                    raise SettlementRuleAuditError(
                        f"{station} label substitution at line {line_number}"
                    )
                date = row["event_local_date"]
                if date in labels:
                    raise SettlementRuleAuditError(f"{station} duplicate label date")
                labels[date] = float(row["settlement_max_temp_f"])
        result[station] = labels
    return result


def audit(config: dict[str, Any], config_path: Path) -> dict[str, Any]:
    evidence_contract = config["market_evidence"]
    evidence_path = resolve(evidence_contract["path"])
    manifest_path = resolve(evidence_contract["manifest_path"])
    if (
        evidence_path.stat().st_size != int(evidence_contract["bytes"])
        or digest(evidence_path) != evidence_contract["sha256"]
        or digest(manifest_path) != evidence_contract["manifest_sha256"]
    ):
        raise SettlementRuleAuditError("market evidence identity mismatch")
    source_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if source_manifest.get("raw_evidence_sha256") != evidence_contract["sha256"]:
        raise SettlementRuleAuditError("source manifest does not bind raw evidence")

    revision_case_path = resolve(config["verified_revision_case"]["path"])
    if digest(revision_case_path) != config["verified_revision_case"]["sha256"]:
        raise SettlementRuleAuditError("verified revision-case receipt identity mismatch")
    revision_case = json.loads(revision_case_path.read_text(encoding="utf-8"))
    if revision_case.get("case_id") != config["verified_revision_case"]["case_id"]:
        raise SettlementRuleAuditError("verified revision-case receipt substitution")

    panel_index_path = resolve(config["panel_index"]["path"])
    if digest(panel_index_path) != config["panel_index"]["sha256"]:
        raise SettlementRuleAuditError("panel index identity mismatch")
    panel_index = json.loads(panel_index_path.read_text(encoding="utf-8"))
    stations = set(config["station_series"])
    labels = load_labels(panel_index, stations)
    records: dict[str, list[dict[str, Any]]] = defaultdict(list)
    with evidence_path.open(encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            record = json.loads(line)
            station = record.get("station")
            if station not in stations or record.get("record_type") != "market_quote_settlement_v2":
                continue
            if record.get("series_ticker") != config["station_series"][station]:
                raise SettlementRuleAuditError(
                    f"{station} series substitution at evidence line {line_number}"
                )
            market_record = record["market_record"]
            market_hash = hashlib.sha256(
                json.dumps(
                    market_record, sort_keys=True, separators=(",", ":"), ensure_ascii=True
                ).encode("ascii")
            ).hexdigest()
            if market_hash != record["market_record_sha256"]:
                raise SettlementRuleAuditError(
                    f"{station} market record hash mismatch at line {line_number}"
                )
            records[station].append(record)

    station_results: dict[str, Any] = {}
    any_label_mismatch = False
    any_rule_gap = False
    for station in sorted(stations):
        station_records = records[station]
        if not station_records:
            raise SettlementRuleAuditError(f"{station} has no captured market records")
        tickers = [record["market_ticker"] for record in station_records]
        if len(tickers) != len(set(tickers)):
            raise SettlementRuleAuditError(f"{station} has duplicate market tickers")
        by_event: dict[str, list[dict[str, Any]]] = defaultdict(list)
        cli_codes: set[str] = set()
        wfo_codes: set[str] = set()
        locations: set[str] = set()
        primary_locations: set[str] = set()
        product_rule_count = 0
        latest_rule_count = 0
        for record in station_records:
            by_event[record["event_ticker"]].append(record)
            primary = record.get("rules_primary", "")
            secondary = record.get("rules_secondary", "")
            location = primary_location(primary)
            if location:
                primary_locations.add(location)
            if config["required_product_phrase"] in primary and config[
                "required_product_phrase"
            ] in secondary:
                product_rule_count += 1
            if config["latest_revision_phrase"] in secondary:
                latest_rule_count += 1
            cli_codes.update(re.findall(r"\bCLI[A-Z]+\b", secondary))
            wfo_codes.update(re.findall(r"[?&]wfo=([a-z]+)", secondary))
            locations.update(
                re.findall(r'choosing the location "([^"]+)"', secondary)
            )

        comparable = 0
        matches = 0
        mismatches: list[dict[str, Any]] = []
        missing_expiration_dates: list[str] = []
        result_mismatches = 0
        one_winner_failures = 0
        event_dates: list[str] = []
        for event_ticker, event_records in sorted(by_event.items()):
            dates = {record["event_date"] for record in event_records}
            if len(dates) != 1:
                raise SettlementRuleAuditError(f"{station} event date inconsistency")
            date = next(iter(dates))
            event_dates.append(date)
            values = {
                float(record["expiration_value"])
                for record in event_records
                if str(record.get("expiration_value", "")).strip()
            }
            if not values:
                missing_expiration_dates.append(date)
                continue
            if len(values) != 1:
                raise SettlementRuleAuditError(f"{station} event expiration mismatch")
            value = next(iter(values))
            if not math.isfinite(value) or not value.is_integer():
                raise SettlementRuleAuditError(f"{station} non-integer settlement value")
            if date in labels[station]:
                comparable += 1
                if labels[station][date] == value:
                    matches += 1
                else:
                    mismatches.append(
                        {"event_local_date": date, "kalshi": value, "label": labels[station][date]}
                    )
            winners = 0
            for record in event_records:
                expected = market_wins(record, value)
                actual = record.get("result") == "yes"
                result_mismatches += int(expected != actual)
                winners += int(actual)
            one_winner_failures += int(winners != 1)

        station_rule_gap = (
            product_rule_count != len(station_records)
            or len(primary_locations) != 1
        )
        explicit_reference_gap = (
            latest_rule_count != len(station_records)
            or len(cli_codes) != 1
            or len(wfo_codes) != 1
            or len(locations) != 1
        )
        any_rule_gap = any_rule_gap or station_rule_gap
        any_label_mismatch = any_label_mismatch or bool(mismatches)
        station_results[station] = {
            "series_ticker": config["station_series"][station],
            "market_count": len(station_records),
            "event_count": len(by_event),
            "event_date_start": min(event_dates),
            "event_date_end": max(event_dates),
            "events_missing_expiration_value": len(missing_expiration_dates),
            "missing_expiration_dates": sorted(set(missing_expiration_dates)),
            "rule_product_market_count": product_rule_count,
            "primary_settlement_locations": sorted(primary_locations),
            "latest_revision_policy_market_count": latest_rule_count,
            "cli_codes": sorted(cli_codes),
            "weather_forecast_office_codes": sorted(wfo_codes),
            "daily_climate_report_locations": sorted(locations),
            "named_product_location_status": "PASS" if not station_rule_gap else "INCOMPLETE",
            "explicit_cli_revision_link_status": (
                "PASS" if not explicit_reference_gap else "NOT_PRESENT_IN_CAPTURED_RULE_TEXT"
            ),
            "label_comparable_events": comparable,
            "label_exact_matches": matches,
            "label_mismatches": mismatches,
            "market_result_semantic_mismatches": result_mismatches,
            "events_not_exactly_one_winning_bracket": one_winner_failures,
        }

    totals = {
        "market_records": sum(value["market_count"] for value in station_results.values()),
        "events": sum(value["event_count"] for value in station_results.values()),
        "events_missing_expiration_value": sum(
            value["events_missing_expiration_value"] for value in station_results.values()
        ),
        "label_comparable_events": sum(
            value["label_comparable_events"] for value in station_results.values()
        ),
        "label_exact_matches": sum(
            value["label_exact_matches"] for value in station_results.values()
        ),
        "label_mismatches": sum(
            len(value["label_mismatches"]) for value in station_results.values()
        ),
        "market_result_semantic_mismatches": sum(
            value["market_result_semantic_mismatches"]
            for value in station_results.values()
        ),
        "events_not_exactly_one_winning_bracket": sum(
            value["events_not_exactly_one_winning_bracket"]
            for value in station_results.values()
        ),
    }
    if any_label_mismatch:
        verdict = "NO_GO_PROXY_LABEL_MISMATCH"
    elif any_rule_gap:
        verdict = "PARTIAL_EXACT_RULE_BINDING"
    else:
        verdict = "PASS_EXACT_RULE_AND_PROXY_LABEL_AUDIT"
    return {
        "schema_version": 1,
        "audit_id": config["audit_id"],
        "verdict": verdict,
        "claim_scope": config["claim_scope"],
        "config_sha256": digest(config_path),
        "program_sha256": digest(Path(__file__)),
        "market_evidence_sha256": digest(evidence_path),
        "market_evidence_manifest_sha256": digest(manifest_path),
        "panel_index_sha256": digest(panel_index_path),
        "verified_revision_case": {
            "case_id": revision_case["case_id"],
            "receipt_sha256": digest(revision_case_path),
            "finding": revision_case["finding"],
        },
        "bracket_semantics": {
            "less": "settlement_value < cap_strike",
            "between": "floor_strike <= settlement_value <= cap_strike",
            "greater": "settlement_value > floor_strike",
        },
        "explicit_latest_revision_phrase_when_present": config["latest_revision_phrase"],
        "summary": totals,
        "stations": station_results,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    args = parser.parse_args()
    try:
        config_path = args.config.resolve()
        config = json.loads(config_path.read_text(encoding="utf-8"))
        result = audit(config, config_path)
        output = resolve(config["output"])
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(canonical(result))
    except (OSError, KeyError, ValueError, json.JSONDecodeError, SettlementRuleAuditError) as exc:
        print(f"ERROR: {exc}")
        return 2
    print(result["verdict"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
