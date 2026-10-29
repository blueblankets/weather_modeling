#!/usr/bin/env python3
"""Capture IEM station-date CLI chronology for raw CCA products in scope.

The chronology endpoint is a derived discovery view. Responses are preserved
with hashes and are only used to disambiguate issue timestamps for raw CLI
products whose WMO header omits month/year.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_PLAN = (
    REPO_ROOT
    / "reports"
    / "research"
    / "asos_cli_settlement_version_audit_v1"
    / "COLLECTION_PLAN.json"
)
DEFAULT_AUDIT_CONFIG = REPO_ROOT / "configs" / "intraday_kalshi_settlement_rule_audit_v1.json"
EVENT_SUFFIX = re.compile(r"-(\d{2}[A-Z]{3}\d{2})$")


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + f".tmp.{os.getpid()}")
    with temp.open("wb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temp, path)


def stable_json(value: Any) -> bytes:
    return (json.dumps(value, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode(
        "utf-8"
    )


def event_date_from_ticker(ticker: str) -> str:
    match = EVENT_SUFFIX.search(ticker)
    if not match:
        raise ValueError(f"unexpected event ticker {ticker!r}")
    return datetime.strptime(match.group(1), "%y%b%d").date().isoformat()


def resolve_repo_or_shared(path_text: str) -> Path:
    candidate = Path(path_text)
    if candidate.is_absolute():
        return candidate.resolve()
    worktree_path = (REPO_ROOT / candidate).resolve()
    if worktree_path.exists():
        return worktree_path
    shared_repo_root = REPO_ROOT.parent.parent
    shared_path = (shared_repo_root / candidate).resolve()
    return shared_path if shared_path.exists() else worktree_path


def load_target_events(config: dict[str, Any]) -> set[tuple[str, str]]:
    contract = config["market_evidence"]
    path = resolve_repo_or_shared(contract["path"])
    raw_hash = hashlib.sha256()
    raw_bytes = 0
    events: set[tuple[str, str]] = set()
    with path.open("rb") as stream:
        for line in stream:
            raw_hash.update(line)
            raw_bytes += len(line)
            record = json.loads(line)
            if record.get("record_type") != "market_quote_settlement_v2":
                continue
            station = record.get("station")
            if station not in config["station_series"]:
                continue
            events.add((station, event_date_from_ticker(record["event_ticker"])))
    if raw_bytes != int(contract["bytes"]) or raw_hash.hexdigest() != contract["sha256"]:
        raise ValueError("market evidence file identity mismatch")
    return events


def fetch(url: str, timeout: int, attempts: int) -> tuple[bytes, dict[str, str]]:
    error: Exception | None = None
    for attempt in range(attempts):
        try:
            request = urllib.request.Request(
                url,
                headers={"User-Agent": "weather-market-research/ASOS-version-audit-v1"},
            )
            with urllib.request.urlopen(request, timeout=timeout) as response:
                body = response.read()
                return body, {key.lower(): value for key, value in response.headers.items()}
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            error = exc
            if attempt + 1 < attempts:
                time.sleep(2**attempt)
    raise RuntimeError(f"failed after {attempts} attempts: {error}")


def extract_cli_events(payload: dict[str, Any]) -> list[dict[str, Any]]:
    result = []
    for event in payload.get("high", {}).get("events", []):
        if event.get("source") != "CLI":
            continue
        link = event.get("link") or ""
        query = urllib.parse.parse_qs(urllib.parse.urlparse(link).query)
        ids = query.get("pid", [])
        result.append(
            {
                "source": event.get("source"),
                "value": event.get("value"),
                "chronology_valid_time_utc": event.get("utc_valid"),
                "description": event.get("description"),
                "link": link,
                "product_id": ids[0] if len(ids) == 1 else None,
                "product_id_parse_count": len(ids),
            }
        )
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", default=str(DEFAULT_PLAN))
    parser.add_argument("--audit-config", default=str(DEFAULT_AUDIT_CONFIG))
    parser.add_argument("--output")
    args = parser.parse_args()
    plan_path = Path(args.plan).resolve()
    plan_raw = plan_path.read_bytes()
    plan = json.loads(plan_raw)
    audit_config = json.loads(Path(args.audit_config).read_text(encoding="utf-8"))
    target_events = load_target_events(audit_config)
    storage_root = (
        Path(args.output).resolve()
        if args.output
        else (REPO_ROOT / plan["storage"]["path_from_repository_root"]).resolve()
    )
    collection_manifest_path = storage_root / plan["storage"]["manifest"]
    collection_manifest = json.loads(collection_manifest_path.read_text(encoding="utf-8"))
    chronology_dir = storage_root / "chronology"
    output_manifest_path = chronology_dir / "chronology_manifest.json"
    output_manifest = {"schema_version": 1, "events": []}
    if output_manifest_path.exists():
        output_manifest = json.loads(output_manifest_path.read_text(encoding="utf-8"))

    corrections: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for product in collection_manifest.get("products", []):
        if (
            product.get("requested_group") == "CLI"
            and product.get("correction_marker")
            and (product.get("station"), product.get("event_date")) in target_events
        ):
            corrections.setdefault((product["station"], product["event_date"]), []).append(product)

    known = {
        (record["station"], record["event_date"]): record
        for record in output_manifest.get("events", [])
    }
    last_request_start = 0.0
    endpoint = "https://mesonet.agron.iastate.edu/json/cli_audit.py"
    for station, date in sorted(corrections):
        known_record = known.get((station, date))
        reused_raw = False
        if known_record and (chronology_dir / known_record["raw_relative_path"]).is_file():
            current_path = chronology_dir / known_record["raw_relative_path"]
            prior_raw = current_path.read_bytes()
            if sha256(prior_raw) == known_record["raw_sha256"]:
                raw = prior_raw
                headers = {"content-type": known_record.get("http_content_type", "")}
                url = known_record["request_url"]
                requested_at = known_record["requested_at_utc"]
                raw_name = known_record["raw_relative_path"]
                reused_raw = True
        if not reused_raw:
            interval = 1.0
            delay = interval - (time.monotonic() - last_request_start)
            if last_request_start and delay > 0:
                time.sleep(delay)
            last_request_start = time.monotonic()
            url = endpoint + "?" + urllib.parse.urlencode({"station": station, "date": date})
            raw, headers = fetch(url, timeout=45, attempts=4)
            requested_at = datetime.now(timezone.utc).isoformat()
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            raw_name = f"{station}_{date}_{stamp}.json"
        payload = json.loads(raw)
        cli_rows = extract_cli_events(payload)
        correction_rows = corrections[(station, date)]
        for product in correction_rows:
            matched = [row for row in cli_rows if row["product_id"] == product["product_id_candidate"]]
            product["chronology_match_count"] = len(matched)
            product["chronology_valid_time_utc"] = (
                matched[0]["chronology_valid_time_utc"] if len(matched) == 1 else None
            )
        raw_path = chronology_dir / raw_name
        if not reused_raw:
            atomic_write(raw_path, raw)
        item = {
            "station": station,
            "event_date": date,
            "requested_at_utc": requested_at,
            "request_url": url,
            "raw_relative_path": raw_name,
            "raw_bytes": len(raw),
            "raw_sha256": sha256(raw),
            "http_content_type": headers.get("content-type"),
            "chronology_time_interpretation": (
                "IEM cli_audit utc_valid is a derived valid time associated with the archived product ID; "
                "for CCA entries it does not establish the later correction transmission time."
            ),
            "cli_events": cli_rows,
            "corrected_products": [
                {
                    "product_id_candidate": product["product_id_candidate"],
                    "raw_member_sha256": product["raw_member_sha256"],
                    "chronology_match_count": product["chronology_match_count"],
                    "chronology_valid_time_utc": product["chronology_valid_time_utc"],
                    "exact_correction_issue_timestamp_from_chronology": None,
                }
                for product in correction_rows
            ],
        }
        output_manifest["events"] = [
            record
            for record in output_manifest.get("events", [])
            if (record["station"], record["event_date"]) != (station, date)
        ] + [item]
        output_manifest["collection_plan_sha256"] = sha256(plan_raw)
        output_manifest["collection_manifest_plan_sha256"] = collection_manifest.get(
            "collection_plan_sha256"
        )
        output_manifest["updated_at_utc"] = datetime.now(timezone.utc).isoformat()
        atomic_write(output_manifest_path, stable_json(output_manifest))
        print(
            f"SAVED chronology {station} {date}: {len(cli_rows)} CLI entries, "
            f"{len(raw)} bytes, {sha256(raw)}"
        )
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(2)
