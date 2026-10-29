#!/usr/bin/env python3
"""Reconcile the frozen Kalshi payout events with archived NWS CLI versions."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
import zipfile
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "scripts" / "research"))
import collect_asos_cli_version_archive_v1 as collector  # noqa: E402

DEFAULT_PLAN = (
    REPO_ROOT
    / "reports"
    / "research"
    / "asos_cli_settlement_version_audit_v1"
    / "COLLECTION_PLAN.json"
)
DEFAULT_AUDIT_CONFIG = REPO_ROOT / "configs" / "intraday_kalshi_settlement_rule_audit_v1.json"
DEFAULT_CORRECTION_TIME_EVIDENCE = (
    REPO_ROOT
    / "reports"
    / "research"
    / "asos_cli_settlement_version_audit_v1"
    / "CORRECTION_ISSUANCE_EVIDENCE.json"
)
EVENT_SUFFIX = re.compile(r"-(\d{2}[A-Z]{3}\d{2})$")
CLI_CODE_RE = re.compile(r"\bCLI[A-Z]{3}\b")


def digest_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def digest_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def resolve_repo_or_shared(path_text: str) -> Path:
    path = Path(path_text)
    if path.is_absolute():
        return path.resolve()
    worktree_path = (REPO_ROOT / path).resolve()
    if worktree_path.exists():
        return worktree_path
    shared_root = REPO_ROOT.parent.parent
    shared_path = (shared_root / path).resolve()
    return shared_path if shared_path.exists() else worktree_path


def parse_event_date(ticker: str) -> str:
    match = EVENT_SUFFIX.search(ticker)
    if not match:
        raise ValueError(f"unrecognized event ticker suffix: {ticker}")
    return datetime.strptime(match.group(1), "%y%b%d").date().isoformat()


def parse_iso_utc(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)


def read_jsonl_events(audit_config: dict[str, Any]) -> tuple[dict[tuple[str, str], dict[str, Any]], dict[str, Any]]:
    contract = audit_config["market_evidence"]
    path = resolve_repo_or_shared(contract["path"])
    manifest_path = resolve_repo_or_shared(contract["manifest_path"])
    if path.stat().st_size != int(contract["bytes"]) or digest_file(path) != contract["sha256"]:
        raise ValueError("market evidence file size/SHA-256 mismatch")
    if digest_file(manifest_path) != contract["manifest_sha256"]:
        raise ValueError("market evidence manifest SHA-256 mismatch")
    market_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if market_manifest.get("raw_evidence_sha256") != contract["sha256"]:
        raise ValueError("market evidence manifest does not bind raw evidence")

    grouped: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    record_count = 0
    with path.open("rb") as stream:
        for line_number, raw_line in enumerate(stream, start=1):
            record = json.loads(raw_line)
            if record.get("record_type") != "market_quote_settlement_v2":
                continue
            station = record.get("station")
            if station not in audit_config["station_series"]:
                continue
            if record.get("series_ticker") != audit_config["station_series"][station]:
                raise ValueError(f"series mismatch at market evidence line {line_number}")
            market_record = record.get("market_record")
            if not isinstance(market_record, dict):
                raise ValueError(f"missing nested market record at line {line_number}")
            nested_hash = digest_bytes(
                json.dumps(
                    market_record,
                    sort_keys=True,
                    separators=(",", ":"),
                    ensure_ascii=True,
                ).encode("ascii")
            )
            if nested_hash != record.get("market_record_sha256"):
                raise ValueError(f"nested market record hash mismatch at line {line_number}")
            ticker = record["event_ticker"]
            date = parse_event_date(ticker)
            if record.get("event_date") and record["event_date"] != date:
                raise ValueError(f"event date/ticker mismatch at line {line_number}")
            if market_record.get("event_ticker") != ticker:
                raise ValueError(f"nested event ticker mismatch at line {line_number}")
            for key in ("settlement_ts", "expiration_value"):
                if key in market_record and market_record.get(key) != record.get(key):
                    raise ValueError(f"nested/top-level {key} mismatch at line {line_number}")
            grouped[(station, date)].append(record)
            record_count += 1

    events: dict[tuple[str, str], dict[str, Any]] = {}
    for key, records in grouped.items():
        station, date = key
        values = {
            str(record.get("expiration_value", "")).strip()
            for record in records
            if str(record.get("expiration_value", "")).strip()
        }
        if len(values) > 1:
            raise ValueError(f"payout value disagreement across contracts: {key}")
        settlement_timestamps = {
            str(record.get("settlement_ts", "")).strip()
            for record in records
            if str(record.get("settlement_ts", "")).strip()
        }
        if len(settlement_timestamps) > 1:
            raise ValueError(f"recorded settlement timestamp disagreement across contracts: {key}")
        primary_rules = sorted({record.get("rules_primary", "") for record in records})
        secondary_rules = sorted({record.get("rules_secondary", "") for record in records})
        secondary = "\n".join(secondary_rules)
        cli_codes = sorted(set(CLI_CODE_RE.findall(secondary)))
        values_present = sorted(values)
        payout = float(values_present[0]) if values_present else None
        if payout is not None and (not payout.is_integer()):
            raise ValueError(f"non-integer payout value for {key}: {payout}")
        settlement_ts = next(iter(settlement_timestamps), None)
        events[key] = {
            "station": station,
            "event_date": date,
            "event_ticker": records[0]["event_ticker"],
            "market_record_count": len(records),
            "market_tickers": sorted(
                {record.get("market_ticker") or record["market_record"].get("ticker", "") for record in records}
            ),
            "expiration_value_f": payout,
            "settlement_ts": settlement_ts,
            "primary_rules": primary_rules,
            "secondary_rules": secondary_rules,
            "explicit_cli_codes": cli_codes,
            "explicit_latest_revision_instruction": any(
                audit_config["latest_revision_phrase"] in rule for rule in secondary_rules
            ),
            "result_values": sorted({record.get("result", "") for record in records}),
        }
    metadata = {
        "market_evidence_path": str(path),
        "market_evidence_sha256": contract["sha256"],
        "market_evidence_bytes": int(contract["bytes"]),
        "market_evidence_manifest_sha256": contract["manifest_sha256"],
        "market_records": record_count,
    }
    return events, metadata


def load_verified_klax_correction(audit_config: dict[str, Any]) -> dict[str, Any]:
    reference = audit_config["verified_revision_case"]
    path = resolve_repo_or_shared(reference["path"])
    if digest_file(path) != reference["sha256"]:
        raise ValueError("pre-existing KLAX correction receipt hash mismatch")
    data = json.loads(path.read_text(encoding="utf-8"))
    for item in data.get("archived_products", []):
        if item.get("revision_marker") == "CORRECTED" or item.get("wmo_transmission_time_utc"):
            return {
                "product_id": item.get("archive_product_id"),
                "raw_member_sha256": item.get("raw_response_sha256"),
                "issue_timestamp_utc": item.get("wmo_transmission_time_utc"),
            }
    raise ValueError("the frozen KLAX correction receipt has no correction entry")


def load_chronology(archive_root: Path, plan_sha: str) -> dict[tuple[str, str], dict[str, Any]]:
    path = archive_root / "chronology" / "chronology_manifest.json"
    if not path.exists():
        return {}
    manifest = json.loads(path.read_text(encoding="utf-8"))
    if manifest.get("collection_plan_sha256") != plan_sha:
        raise ValueError("chronology manifest is not bound to the current collection plan")
    result = {}
    for item in manifest.get("events", []):
        raw_path = archive_root / "chronology" / item["raw_relative_path"]
        raw = raw_path.read_bytes()
        if digest_bytes(raw) != item["raw_sha256"]:
            raise ValueError(f"chronology response SHA-256 mismatch: {raw_path}")
        result[(item["station"], item["event_date"])] = item
    return result


def load_correction_time_evidence(
    path: Path,
) -> tuple[dict[tuple[str, str], dict[str, Any]], dict[str, Any]]:
    raw = path.read_bytes()
    data = json.loads(raw)
    records = data.get("records", [])
    result: dict[tuple[str, str], dict[str, Any]] = {}
    for record in records:
        key = (record["product_id"], record["raw_member_sha256"])
        if key in result:
            raise ValueError(f"duplicate correction-time evidence key: {key[0]}")
        if not record.get("source_url") or not record.get("wmo_header"):
            raise ValueError(f"correction-time evidence lacks source/header: {key[0]}")
        issue = parse_iso_utc(record.get("issue_timestamp_utc"))
        if issue is None:
            raise ValueError(f"correction-time evidence lacks exact timestamp: {key[0]}")
        if issue.strftime("%d%H%M") != record.get("wmo_transmission_ddhhmm_utc"):
            raise ValueError(f"correction-time evidence timestamp/header mismatch: {key[0]}")
        result[key] = record
    metadata = {
        "path": str(path),
        "sha256": digest_bytes(raw),
        "record_count": len(records),
        "source_urls": sorted({record["source_url"] for record in records}),
    }
    return result, metadata


def read_archive_products(
    plan: dict[str, Any],
    plan_sha: str,
    audit_config: dict[str, Any],
    events: dict[tuple[str, str], dict[str, Any]],
    archive_root: Path,
    correction_time_evidence: dict[tuple[str, str], dict[str, Any]],
) -> tuple[dict[tuple[str, str], list[dict[str, Any]]], dict[str, Any]]:
    manifest_path = archive_root / plan["storage"]["manifest"]
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("collection_plan_sha256") != plan_sha:
        raise ValueError("collection manifest plan hash mismatch")
    by_event: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    source_products: Counter[str] = Counter()
    manifest_member_keys: Counter[tuple[Any, ...]] = Counter()
    raw_member_keys: Counter[tuple[Any, ...]] = Counter()
    archived_members = 0
    total_archive_bytes = 0
    archive_hashes = {}
    malformed_products = []
    cli_wmo_timestamp_mismatches = 0
    cli_wmo_timestamp_anomalies = []
    used_correction_time_evidence: set[tuple[str, str]] = set()

    for item in manifest.get("products", []):
        archive_range = tuple(item.get("archive_range", []))
        manifest_member_keys[
            (
                item.get("station"),
                item.get("requested_group"),
                archive_range,
                item.get("archive_member_name"),
                item.get("raw_member_sha256"),
            )
        ] += 1
    exact_klax = load_verified_klax_correction(audit_config)

    for archive in manifest.get("archives", []):
        archive_path = archive_root / archive["archive_relative_path"]
        raw_archive = archive_path.read_bytes()
        if digest_bytes(raw_archive) != archive["archive_sha256"]:
            raise ValueError(f"archive SHA-256 mismatch: {archive_path}")
        total_archive_bytes += len(raw_archive)
        archive_hashes[archive_path.relative_to(archive_root).as_posix()] = archive[
            "archive_sha256"
        ]
        with zipfile.ZipFile(archive_path) as zf:
            bad_member = zf.testzip()
            if bad_member:
                raise ValueError(f"ZIP CRC failure at {archive_path}:{bad_member}")
            if len([info for info in zf.infolist() if not info.is_dir()]) != archive[
                "member_count"
            ]:
                raise ValueError(f"ZIP member-count mismatch: {archive_path}")
            station = archive["station"]
            group = archive["product_group"]
            source_products[group] += archive["member_count"]
            mapping = plan["station_map"][station]
            request_center = archive.get("request_center") or archive.get("wfo_center")
            if group == "DSM":
                request_center = mapping["dsm_center"]
            pil = archive["pil"]
            for info in zf.infolist():
                if info.is_dir():
                    continue
                body = zf.open(info).read()
                archived_members += 1
                raw_member_hash = digest_bytes(body)
                raw_member_keys[
                    (
                        station,
                        group,
                        (archive["start_utc"], archive["end_utc"]),
                        info.filename,
                        raw_member_hash,
                    )
                ] += 1
                parsed = collector.parse_member(
                    info, body, station, group, request_center, pil
                )
                if parsed["pil"] and parsed["pil"] != pil:
                    malformed_products.append(
                        {"station": station, "group": group, "member": info.filename, "reason": "PIL mismatch"}
                    )
                if group == "CLI":
                    if parsed["wmo_center"] != mapping["wfo_center"]:
                        malformed_products.append(
                            {
                                "station": station,
                                "group": group,
                                "member": info.filename,
                                "reason": "CLI WMO center mismatch",
                            }
                        )
                    if (
                        not parsed.get("correction_marker")
                        and parsed.get("archive_filename_timestamp")
                        and parsed.get("wmo_transmission_ddhhmm_utc")
                        != parsed["archive_filename_timestamp"][-6:]
                    ):
                        cli_wmo_timestamp_mismatches += 1
                        cli_wmo_timestamp_anomalies.append(
                            {
                                "station": station,
                                "group": group,
                                "member": info.filename,
                                "archive_identifier_timestamp": parsed.get(
                                    "archive_filename_timestamp"
                                ),
                                "wmo_header": parsed.get("wmo_header"),
                                "raw_member_sha256": raw_member_hash,
                            }
                        )
                    tokens = mapping["expected_location_tokens"]
                    excerpt = (parsed.get("location_text_excerpt") or "").upper()
                    if any(token not in excerpt for token in tokens):
                        malformed_products.append(
                            {
                                "station": station,
                                "group": group,
                                "member": info.filename,
                                "reason": "CLI location text mismatch",
                            }
                        )
                    event_key = (station, parsed.get("event_date"))
                    if event_key not in events:
                        continue
                    if parsed.get("correction_marker") and (
                        parsed.get("product_id_candidate") == exact_klax["product_id"]
                        and parsed.get("raw_member_sha256") == exact_klax["raw_member_sha256"]
                    ):
                        parsed["issue_timestamp_utc"] = exact_klax["issue_timestamp_utc"]
                        parsed["issue_timestamp_exact"] = True
                        parsed["issue_timestamp_method"] = "preexisting_hash_bound_KLAX_revision_receipt"
                    evidence_key = (
                        parsed.get("product_id_candidate") or "",
                        parsed.get("raw_member_sha256") or "",
                    )
                    correction_evidence = correction_time_evidence.get(evidence_key)
                    if correction_evidence:
                        if not parsed.get("correction_marker"):
                            raise ValueError(
                                f"correction-time evidence points to a non-CCA product: {evidence_key[0]}"
                            )
                        if (
                            parsed.get("station") != correction_evidence["station"]
                            or parsed.get("event_date") != correction_evidence["event_date"]
                        ):
                            raise ValueError(
                                f"correction-time evidence station/date mismatch: {evidence_key[0]}"
                            )
                        if parsed.get("wmo_header") != correction_evidence["wmo_header"]:
                            raise ValueError(f"correction-time evidence WMO header mismatch: {evidence_key[0]}")
                        used_correction_time_evidence.add(evidence_key)
                        parsed["issue_timestamp_utc"] = correction_evidence["issue_timestamp_utc"]
                        parsed["issue_timestamp_exact"] = True
                        parsed["issue_timestamp_method"] = "hash_bound_NWS_product_WMO_header"
                        parsed["issue_time_evidence_source_url"] = correction_evidence["source_url"]
                        parsed["issue_time_evidence_id"] = correction_evidence["evidence_id"]
                        parsed["body_issuance_timestamp_utc"] = correction_evidence.get(
                            "body_issuance_timestamp_utc"
                        )
                    parsed["issue_time_resolution"] = (
                        "exact"
                        if parsed.get("issue_timestamp_exact")
                        else (
                            "unresolved_correction_date"
                            if parsed.get("correction_marker")
                            else "unresolved_product_timestamp"
                        )
                    )
                    by_event[event_key].append(parsed)

    if raw_member_keys != manifest_member_keys:
        raise ValueError("ZIP members do not exactly match the collection manifest hashes/identities")
    unused_correction_evidence = set(correction_time_evidence) - used_correction_time_evidence
    if unused_correction_evidence:
        raise ValueError(
            "correction-time evidence did not match an archived CCA member: "
            + ", ".join(sorted(product_id for product_id, _ in unused_correction_evidence))
        )

    for key, products in by_event.items():
        identities = [
            (
                product.get("product_id_candidate"),
                product.get("raw_member_sha256"),
            )
            for product in products
        ]
        if len(identities) != len(set(identities)):
            malformed_products.append(
                {"station": key[0], "event_date": key[1], "reason": "duplicate CLI identity/hash"}
            )
    metadata = {
        "collection_plan_sha256": plan_sha,
        "collection_manifest_path": str(manifest_path),
        "collection_manifest_sha256": digest_file(manifest_path),
        "archive_count": len(manifest.get("archives", [])),
        "archived_member_count": archived_members,
        "current_archive_bytes": total_archive_bytes,
        "archive_sha256_by_path": archive_hashes,
        "products_by_group": dict(source_products),
        "manifest_member_hash_match": True,
        "noncorrection_cli_wmo_timestamp_mismatches": cli_wmo_timestamp_mismatches,
        "cli_wmo_timestamp_anomalies": cli_wmo_timestamp_anomalies,
        "parsed_target_event_days": len(by_event),
        "malformed_products": malformed_products,
    }
    return by_event, metadata


def classify_event(
    event: dict[str, Any],
    products: list[dict[str, Any]],
    chronology: dict[tuple[str, str], dict[str, Any]],
    audit_config: dict[str, Any],
) -> dict[str, Any]:
    station = event["station"]
    date = event["event_date"]
    settlement = parse_iso_utc(event.get("settlement_ts"))
    sorted_products = sorted(
        products,
        key=lambda p: (
            p.get("issue_timestamp_utc") or "9999",
            p.get("product_id_candidate") or "",
            p.get("raw_member_sha256") or "",
        ),
    )
    full_day = [
        product
        for product in sorted_products
        if product.get("daily_high_f") is not None
        and product.get("issue_timestamp_exact")
        and not product.get("is_preliminary_cli")
        and not product.get("correction_marker")
    ]
    first_full = full_day[0] if full_day else None
    first_payout_match = None
    if first_full and event.get("expiration_value_f") is not None:
        first_payout_match = first_full["daily_high_f"] == event["expiration_value_f"]

    exact_asof = []
    if settlement:
        for product in sorted_products:
            issue = parse_iso_utc(product.get("issue_timestamp_utc"))
            if product.get("daily_high_f") is not None and issue and issue <= settlement:
                exact_asof.append(product)
    latest = max(
        exact_asof,
        key=lambda p: (p["issue_timestamp_utc"], p.get("product_id_candidate") or ""),
        default=None,
    )
    unknown_corrections = [
        product
        for product in sorted_products
        if product.get("correction_marker") and not product.get("issue_timestamp_exact")
    ]
    latest_status = (
        "missing_settlement_timestamp"
        if settlement is None
        else (
            "unresolved_unknown_correction_issue_time"
            if unknown_corrections
            else ("resolved_from_exact_product_timestamps" if latest else "no_cli_issued_before_settlement")
        )
    )
    if latest and event.get("expiration_value_f") is not None:
        latest_match: bool | None = latest["daily_high_f"] == event["expiration_value_f"]
    else:
        latest_match = None
    postsettlement = []
    for product in sorted_products:
        issue = parse_iso_utc(product.get("issue_timestamp_utc"))
        if product.get("correction_marker"):
            product_id = product.get("product_id_candidate") or ""
            base_product_id = product_id.rsplit("-", 1)[0] if product_id else ""
            same_key_originals = [
                candidate
                for candidate in sorted_products
                if candidate.get("product_id_candidate") == base_product_id
                and not candidate.get("correction_marker")
            ]
            same_key_original = same_key_originals[0] if len(same_key_originals) == 1 else None
            correction_value_changed = (
                product.get("daily_high_f") != same_key_original.get("daily_high_f")
                if same_key_original and product.get("daily_high_f") is not None
                else None
            )
            if settlement and issue:
                relation = "post_settlement" if issue > settlement else "pre_or_at_settlement"
            else:
                relation = "unknown"
            postsettlement.append({
                "product_id": product_id,
                "raw_member_sha256": product.get("raw_member_sha256"),
                "value_f": product.get("daily_high_f"),
                "same_key_original_value_f": (
                    same_key_original.get("daily_high_f") if same_key_original else None
                ),
                "same_key_value_changed": correction_value_changed,
                "issue_timestamp_utc": product.get("issue_timestamp_utc"),
                "issue_time_resolution": product.get("issue_time_resolution"),
                "issue_timestamp_method": product.get("issue_timestamp_method"),
                "issue_time_evidence_id": product.get("issue_time_evidence_id"),
                "issue_time_evidence_source_url": product.get("issue_time_evidence_source_url"),
                "body_issuance_timestamp_utc": product.get("body_issuance_timestamp_utc"),
                "settlement_relation": relation,
            })

    chronology_event = chronology.get((station, date))
    chronology_ids = {}
    if chronology_event:
        for row in chronology_event.get("corrected_products", []):
            chronology_ids[row["product_id_candidate"]] = {
                "match_count": row.get("chronology_match_count"),
                "valid_time_utc": row.get("chronology_valid_time_utc"),
                "exact_issue_time": row.get("exact_correction_issue_timestamp_from_chronology"),
            }
    for correction in postsettlement:
        if correction["product_id"] in chronology_ids:
            correction["chronology_reference"] = chronology_ids[correction["product_id"]]

    explicit_cli_codes = event["explicit_cli_codes"]
    return {
        **event,
        "cli_product_count": len(products),
        "cli_versions": sorted_products,
        "first_full_day_cli_id": first_full.get("product_id_candidate") if first_full else None,
        "first_full_day_cli_sha256": first_full.get("raw_member_sha256") if first_full else None,
        "first_full_day_issue_timestamp_utc": first_full.get("issue_timestamp_utc") if first_full else None,
        "first_full_day_high_f": first_full.get("daily_high_f") if first_full else None,
        "first_full_day_agrees_with_payout": first_payout_match,
        "latest_cli_at_settlement_id": latest.get("product_id_candidate") if latest else None,
        "latest_cli_at_settlement_issue_timestamp_utc": latest.get("issue_timestamp_utc") if latest else None,
        "latest_cli_at_settlement_high_f": latest.get("daily_high_f") if latest else None,
        "latest_cli_at_settlement_agrees_with_payout": latest_match,
        "latest_cli_at_settlement_status": latest_status,
        "unknown_correction_count": len(unknown_corrections),
        "correction_versions": postsettlement,
        "explicit_cli_code_count": len(explicit_cli_codes),
        "explicit_latest_revision_instruction": event["explicit_latest_revision_instruction"],
        "certified_climate_record_status": "not_available_in_frozen_input_set",
        "station_source_binding_status": (
            "rule_explicit_cli_reference"
            if len(explicit_cli_codes) == 1
            else "rule_does_not_bind_exact_cli_product_code"
        ),
    }


def station_summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    payout_rows = [row for row in rows if row["expiration_value_f"] is not None]
    first_evaluable = [
        row for row in payout_rows if row["first_full_day_agrees_with_payout"] is not None
    ]
    latest_evaluable = [
        row
        for row in payout_rows
        if row["latest_cli_at_settlement_agrees_with_payout"] is not None
    ]
    latest_time_resolved = [
        row
        for row in payout_rows
        if row["latest_cli_at_settlement_status"] == "resolved_from_exact_product_timestamps"
        and row["latest_cli_at_settlement_agrees_with_payout"] is not None
    ]
    corrections = [correction for row in rows for correction in row["correction_versions"]]
    return {
        "events": len(rows),
        "events_with_payout": len(payout_rows),
        "events_without_payout": len(rows) - len(payout_rows),
        "events_with_exact_first_full_day_cli": len(first_evaluable),
        "first_full_day_exact_matches": sum(
            row["first_full_day_agrees_with_payout"] is True for row in first_evaluable
        ),
        "first_full_day_mismatches": sum(
            row["first_full_day_agrees_with_payout"] is False for row in first_evaluable
        ),
        "events_with_latest_cli_candidate_at_settlement": len(latest_evaluable),
        "latest_cli_candidate_exact_matches": sum(
            row["latest_cli_at_settlement_agrees_with_payout"] is True
            for row in latest_evaluable
        ),
        "latest_cli_candidate_mismatches": sum(
            row["latest_cli_at_settlement_agrees_with_payout"] is False
            for row in latest_evaluable
        ),
        "latest_cli_timestamp_resolved_events": len(latest_time_resolved),
        "latest_cli_timestamp_resolved_matches": sum(
            row["latest_cli_at_settlement_agrees_with_payout"] is True
            for row in latest_time_resolved
        ),
        "latest_cli_timestamp_resolved_mismatches": sum(
            row["latest_cli_at_settlement_agrees_with_payout"] is False
            for row in latest_time_resolved
        ),
        "events_latest_time_unresolved": sum(
            row["latest_cli_at_settlement_status"] == "unresolved_unknown_correction_issue_time"
            for row in rows
        ),
        "cli_correction_products": len(corrections),
        "corrections_exactly_post_settlement": sum(
            item["settlement_relation"] == "post_settlement" for item in corrections
        ),
        "corrections_exactly_pre_or_at_settlement": sum(
            item["settlement_relation"] == "pre_or_at_settlement" for item in corrections
        ),
        "corrections_with_unknown_settlement_order": sum(
            item["settlement_relation"] == "unknown" for item in corrections
        ),
        "corrections_with_same_key_original": sum(
            item["same_key_original_value_f"] is not None for item in corrections
        ),
        "same_key_value_changing_corrections": sum(
            item["same_key_value_changed"] is True for item in corrections
        ),
        "same_key_value_changing_corrections_post_settlement_exact": sum(
            item["same_key_value_changed"] is True
            and item["settlement_relation"] == "post_settlement"
            for item in corrections
        ),
        "same_key_value_changing_corrections_order_unknown": sum(
            item["same_key_value_changed"] is True
            and item["settlement_relation"] == "unknown"
            for item in corrections
        ),
        "distinct_explicit_cli_rule_codes": sorted(
            {code for row in rows for code in row["explicit_cli_codes"]}
        ),
        "events_with_explicit_latest_revision_instruction": sum(
            row["explicit_latest_revision_instruction"] for row in rows
        ),
        "events_missing_explicit_cli_code": sum(
            not row["explicit_cli_codes"] for row in rows
        ),
    }


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    fields = [
        "station",
        "event_date",
        "event_ticker",
        "market_record_count",
        "settlement_ts",
        "expiration_value_f",
        "explicit_cli_codes",
        "explicit_latest_revision_instruction",
        "station_source_binding_status",
        "first_full_day_cli_id",
        "first_full_day_issue_timestamp_utc",
        "first_full_day_high_f",
        "first_full_day_agrees_with_payout",
        "latest_cli_at_settlement_id",
        "latest_cli_at_settlement_issue_timestamp_utc",
        "latest_cli_at_settlement_high_f",
        "latest_cli_at_settlement_agrees_with_payout",
        "latest_cli_at_settlement_status",
        "unknown_correction_count",
        "correction_versions",
        "certified_climate_record_status",
        "primary_rules",
        "secondary_rules",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            output = {key: row.get(key) for key in fields}
            output["explicit_cli_codes"] = json.dumps(row["explicit_cli_codes"])
            output["correction_versions"] = json.dumps(row["correction_versions"], sort_keys=True)
            output["primary_rules"] = json.dumps(row["primary_rules"], ensure_ascii=False)
            output["secondary_rules"] = json.dumps(row["secondary_rules"], ensure_ascii=False)
            writer.writerow(output)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", default=str(DEFAULT_PLAN))
    parser.add_argument("--audit-config", default=str(DEFAULT_AUDIT_CONFIG))
    parser.add_argument(
        "--correction-time-evidence", default=str(DEFAULT_CORRECTION_TIME_EVIDENCE)
    )
    parser.add_argument("--output-dir")
    args = parser.parse_args()
    plan_path = Path(args.plan).resolve()
    plan_raw = plan_path.read_bytes()
    plan = json.loads(plan_raw)
    plan_sha = digest_bytes(plan_raw)
    audit_config = json.loads(Path(args.audit_config).read_text(encoding="utf-8"))
    correction_time_evidence, correction_time_evidence_meta = (
        load_correction_time_evidence(Path(args.correction_time_evidence).resolve())
    )
    events, market_meta = read_jsonl_events(audit_config)
    archive_root = (
        Path(args.output_dir).resolve()
        if args.output_dir
        else (REPO_ROOT / plan["storage"]["path_from_repository_root"]).resolve()
    )
    products, archive_meta = read_archive_products(
        plan, plan_sha, audit_config, events, archive_root, correction_time_evidence
    )
    chronology = load_chronology(archive_root, plan_sha)
    rows = []
    no_cli_event = []
    for key, event in sorted(events.items()):
        versions = products.get(key, [])
        if not versions:
            no_cli_event.append({"station": key[0], "event_date": key[1]})
        rows.append(classify_event(event, versions, chronology, audit_config))

    if len(events) != int(plan["event_population"]["events"]):
        raise ValueError(f"expected {plan['event_population']['events']} events, found {len(events)}")
    station_rows = defaultdict(list)
    for row in rows:
        station_rows[row["station"]].append(row)
    by_station = {
        station: station_summary(station_rows[station]) for station in sorted(station_rows)
    }
    missing_payouts = sum(row["expiration_value_f"] is None for row in rows)
    outcomes = {
        "events": len(rows),
        "market_records": market_meta["market_records"],
        "events_with_payout": len(rows) - missing_payouts,
        "events_without_payout": missing_payouts,
        "events_with_any_cli": len(rows) - len(no_cli_event),
        "events_without_any_cli": len(no_cli_event),
        "events_first_full_day_matches": sum(
            row["first_full_day_agrees_with_payout"] is True for row in rows
        ),
        "events_first_full_day_mismatches": sum(
            row["first_full_day_agrees_with_payout"] is False for row in rows
        ),
        "events_latest_candidate_matches": sum(
            row["latest_cli_at_settlement_agrees_with_payout"] is True for row in rows
        ),
        "events_latest_candidate_mismatches": sum(
            row["latest_cli_at_settlement_agrees_with_payout"] is False for row in rows
        ),
        "events_latest_timestamp_resolved": sum(
            row["latest_cli_at_settlement_status"] == "resolved_from_exact_product_timestamps"
            and row["expiration_value_f"] is not None
            for row in rows
        ),
        "events_latest_timestamp_resolved_matches": sum(
            row["latest_cli_at_settlement_status"] == "resolved_from_exact_product_timestamps"
            and row["latest_cli_at_settlement_agrees_with_payout"] is True
            for row in rows
        ),
        "events_latest_timestamp_resolved_mismatches": sum(
            row["latest_cli_at_settlement_status"] == "resolved_from_exact_product_timestamps"
            and row["latest_cli_at_settlement_agrees_with_payout"] is False
            for row in rows
        ),
        "events_latest_timestamp_unresolved": sum(
            row["latest_cli_at_settlement_status"]
            in ("unresolved_unknown_correction_issue_time", "missing_settlement_timestamp")
            for row in rows
        ),
        "cli_corrections_in_event_population": sum(
            len(row["correction_versions"]) for row in rows
        ),
        "cli_corrections_post_settlement_exact": sum(
            correction["settlement_relation"] == "post_settlement"
            for row in rows
            for correction in row["correction_versions"]
        ),
        "cli_corrections_pre_or_at_settlement_exact": sum(
            correction["settlement_relation"] == "pre_or_at_settlement"
            for row in rows
            for correction in row["correction_versions"]
        ),
        "cli_corrections_settlement_order_unknown": sum(
            correction["settlement_relation"] == "unknown"
            for row in rows
            for correction in row["correction_versions"]
        ),
        "same_key_value_changing_corrections": sum(
            correction["same_key_value_changed"] is True
            for row in rows
            for correction in row["correction_versions"]
        ),
        "same_key_value_changing_corrections_post_settlement_exact": sum(
            correction["same_key_value_changed"] is True
            and correction["settlement_relation"] == "post_settlement"
            for row in rows
            for correction in row["correction_versions"]
        ),
        "same_key_value_changing_corrections_order_unknown": sum(
            correction["same_key_value_changed"] is True
            and correction["settlement_relation"] == "unknown"
            for row in rows
            for correction in row["correction_versions"]
        ),
        "verdict": "PARTIAL_NO_GO_LABEL_VERSION_PATHWAY_NOT_FULLY_BOUND",
    }
    output_dir = (
        Path(args.output_dir).resolve() / "derived"
        if args.output_dir
        else REPO_ROOT
        / "reports"
        / "research"
        / "asos_cli_settlement_version_audit_v1"
    )
    output_dir.mkdir(parents=True, exist_ok=True)
    write_csv(output_dir / "EVENT_RECONCILIATION.csv", rows)
    result = {
        "schema_version": 1,
        "experiment_id": plan["experiment_id"],
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "scope": "source/version reconciliation only; no model score, market edge, or trade simulation",
        "plan_sha256": plan_sha,
        "market_evidence": market_meta,
        "archive_evidence": archive_meta,
        "correction_issue_time_evidence": correction_time_evidence_meta,
        "chronology_events": len(chronology),
        "summary": outcomes,
        "by_station": by_station,
        "events_without_cli": no_cli_event,
        "event_rows": rows,
        "limitations": [
            "Kalshi settlement_ts is the recorded API field, not independently verified exchange adjudication or receipt telemetry.",
            "IEM cli_audit utc_valid is not treated as the transmission time of a later CCA correction.",
            "Kalshi settlement_ts is not exchange-side receipt or adjudication telemetry; matching a public product transmission time does not prove which version Kalshi received or consulted.",
            "No exact-station NCEI certified climate rows were available in the frozen inputs; this audit does not substitute ACIS, DSM, or CF6 for them.",
            "The archive is an IEM copy and may be incomplete; no archive absence is evidence of Kalshi receipt or non-receipt.",
        ],
    }
    result_path = output_dir / "RESULTS.json"
    result_path.write_text(
        json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({"summary": outcomes, "by_station": by_station, "output_dir": str(output_dir)}, indent=2))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(2)
