"""Integrity audit and tracked source-manifest export for the NBP collection."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import shutil
import tempfile
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from collect_nbm_nbp_maxt_v1 import (
    PARSER_VERSION,
    CollectionError,
    parse_station_quantiles,
    sha256_file,
    source_url,
    utc_iso,
)


class CollectionAuditError(RuntimeError):
    """The collected data or its provenance failed an integrity check."""


def atomic_copy(source: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=destination.name + ".", suffix=".partial", dir=destination.parent)
    try:
        with os.fdopen(fd, "wb") as target, source.open("rb") as handle:
            shutil.copyfileobj(handle, target, length=1024 * 1024)
            target.flush()
            os.fsync(target.fileno())
        os.replace(temporary, destination)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def atomic_json(path: Path, value: Any) -> None:
    data = (json.dumps(value, indent=2, sort_keys=True) + "\n").encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=path.name + ".", suffix=".partial", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def audit_collection(*, config_path: Path, keys_path: Path, source_root: Path, report_dir: Path) -> dict[str, Any]:
    config_bytes = config_path.read_bytes()
    config = json.loads(config_bytes)
    config_hash = hashlib.sha256(config_bytes).hexdigest()
    key_hash = sha256_file(keys_path)
    if key_hash != config["scope"]["key_file_sha256"]:
        raise CollectionAuditError("evaluation key hash differs from registration")
    key_payload = json.loads(keys_path.read_text(encoding="utf-8"))
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    key_set = set()
    for row in key_payload["rows"]:
        identity = (row["station"], row["event_local_date"], int(row["decision_epoch"]))
        if identity in key_set:
            raise CollectionAuditError(f"duplicate frozen key: {identity}")
        key_set.add(identity)
        grouped[row["event_local_date"]].append(row)
    if len(key_set) != int(config["scope"]["row_count"]):
        raise CollectionAuditError("frozen key count mismatch")

    manifest_path = source_root / "manifest.json"
    quantile_path = source_root / "nbp_quantiles.csv"
    ledger_path = source_root / "ledger.jsonl"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if (
        manifest.get("experiment_id") != config["experiment_id"]
        or manifest.get("config_sha256") != config_hash
        or manifest.get("key_file_sha256") != key_hash
        or manifest.get("parser_version") != PARSER_VERSION
    ):
        raise CollectionAuditError("manifest identity does not match registered experiment")
    objects = manifest.get("objects")
    if not isinstance(objects, dict):
        raise CollectionAuditError("manifest object table is invalid")

    raw_bytes_total = 0
    compressed_bytes_total = 0
    available_keys: set[tuple[str, str, int]] = set()
    station_counts: dict[str, dict[str, int]] = defaultdict(lambda: {"frozen": 0, "available": 0})
    for row in key_payload["rows"]:
        station_counts[row["station"]]["frozen"] += 1
    object_checks = []
    for event_date in sorted(objects):
        entry = objects[event_date]
        if entry.get("event_local_date") != event_date or entry.get("url") != source_url(event_date):
            raise CollectionAuditError(f"source date/URL mismatch for {event_date}")
        if entry.get("http_status") != 200 or not entry.get("etag"):
            raise CollectionAuditError(f"source status or ETag missing for {event_date}")
        if int(entry.get("content_length", 0)) != int(entry.get("raw_bytes", -1)):
            raise CollectionAuditError(f"source byte count mismatch for {event_date}")
        if int(entry.get("fhr", -1)) != int(config["candidate"]["target_column_fhr"]):
            raise CollectionAuditError(f"forecast hour mismatch for {event_date}")
        expected_stations = sorted({row["station"] for row in grouped[event_date]})
        if sorted(entry.get("stations", {})) != expected_stations:
            raise CollectionAuditError(f"station coverage mismatch for source date {event_date}")
        raw_path = source_root / "raw" / f"{event_date.replace('-', '')}.txt.gz"
        if sha256_file(raw_path) != entry["compressed_sha256"]:
            raise CollectionAuditError(f"compressed SHA-256 mismatch for {event_date}")
        digest = hashlib.sha256()
        raw = bytearray()
        try:
            with gzip.open(raw_path, "rb") as handle:
                while True:
                    chunk = handle.read(1024 * 1024)
                    if not chunk:
                        break
                    digest.update(chunk)
                    raw.extend(chunk)
        except (OSError, EOFError) as exc:
            raise CollectionAuditError(f"cannot decompress source {event_date}") from exc
        if digest.hexdigest() != entry["raw_sha256"] or len(raw) != int(entry["raw_bytes"]):
            raise CollectionAuditError(f"raw SHA-256/length mismatch for {event_date}")
        reparsed = parse_station_quantiles(
            bytes(raw), issue_date=event_date, stations=expected_stations, fhr=int(entry["fhr"])
        )
        if reparsed != entry["stations"]:
            raise CollectionAuditError(f"parsed values differ from manifest for {event_date}")
        available = datetime.fromisoformat(entry["last_modified"].replace("Z", "+00:00")) + timedelta(minutes=15)
        for row in grouped[event_date]:
            decision = datetime.fromtimestamp(int(row["decision_epoch"]), timezone.utc)
            if available > decision:
                raise CollectionAuditError(f"accepted source fails timing for {row['station']} {event_date}")
            identity = (row["station"], event_date, int(row["decision_epoch"]))
            available_keys.add(identity)
            station_counts[row["station"]]["available"] += 1
        raw_bytes_total += len(raw)
        compressed_bytes_total += raw_path.stat().st_size
        object_checks.append({"event_local_date": event_date, "raw_sha256": digest.hexdigest(), "compressed_sha256": entry["compressed_sha256"], "raw_bytes": len(raw), "stations": len(expected_stations)})

    expected_dates = set(grouped)
    if not set(objects).issubset(expected_dates):
        raise CollectionAuditError("source manifest contains dates outside the frozen keyset")
    excluded_dates = sorted(expected_dates - set(objects))
    ledger_events = [json.loads(line) for line in ledger_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    terminal = [event for event in ledger_events if event.get("status") == "terminal_failure"]
    exclusions = []
    for event_date in excluded_dates:
        preflight = [event for event in ledger_events if event.get("event_local_date") == event_date and event.get("status") == "preflight"]
        if not preflight:
            raise CollectionAuditError(f"excluded date lacks preserved HTTP preflight metadata: {event_date}")
        latest = preflight[-1]
        affected = grouped[event_date]
        available = datetime.fromisoformat(latest["availability_after_margin"].replace("Z", "+00:00"))
        decision = min(datetime.fromtimestamp(int(row["decision_epoch"]), timezone.utc) for row in affected)
        if latest.get("http_status") != 200 or available <= max(datetime.fromtimestamp(int(row["decision_epoch"]), timezone.utc) for row in affected):
            raise CollectionAuditError(f"exclusion metadata does not establish a late source for {event_date}")
        exclusions.append({
            "event_local_date": event_date,
            "url": latest["url"],
            "http_status": latest["http_status"],
            "last_modified": latest["last_modified"],
            "etag": latest["etag"],
            "content_length": latest["content_length"],
            "available_after_15m_margin": latest["availability_after_margin"],
            "latest_decision_utc": utc_iso(max(datetime.fromtimestamp(int(row["decision_epoch"]), timezone.utc) for row in affected)),
            "minutes_late": (available - max(datetime.fromtimestamp(int(row["decision_epoch"]), timezone.utc) for row in affected)).total_seconds() / 60,
            "affected_keys": [{"station": row["station"], "decision_epoch": int(row["decision_epoch"])} for row in affected],
        })
    for event in terminal:
        if "archive source late" not in event.get("error", ""):
            raise CollectionAuditError(f"unexpected terminal collection failure: {event}")
    if set(available_keys) != {key for key in key_set if key[1] not in excluded_dates}:
        raise CollectionAuditError("available-key coverage differs from manifest dates")

    overall_coverage = len(available_keys) / len(key_set)
    station_coverage = {
        station: {**counts, "fraction": counts["available"] / counts["frozen"]}
        for station, counts in sorted(station_counts.items())
    }
    coverage_gate = config["advance_gate"]
    coverage_pass = overall_coverage >= coverage_gate["overall_min_coverage_fraction"] and all(
        values["fraction"] >= coverage_gate["per_station_min_coverage_fraction"]
        for values in station_coverage.values()
    )
    ledger_statuses: dict[str, int] = defaultdict(int)
    for event in ledger_events:
        ledger_statuses[event.get("status", "unknown")] += 1
    result = {
        "schema_version": 1,
        "experiment_id": config["experiment_id"],
        "audit_status": "PASS" if coverage_pass and len(objects) == len(expected_dates) - len(excluded_dates) else "INCOMPLETE",
        "config_sha256": config_hash,
        "key_file_sha256": key_hash,
        "source_manifest_sha256": sha256_file(manifest_path),
        "collector_quantiles_csv_sha256": sha256_file(quantile_path),
        "ledger_sha256": sha256_file(ledger_path),
        "frozen_key_count": len(key_set),
        "frozen_event_dates": len(expected_dates),
        "accepted_source_objects": len(objects),
        "excluded_source_dates": len(excluded_dates),
        "excluded_dates": excluded_dates,
        "available_key_count": len(available_keys),
        "overall_key_coverage_fraction": overall_coverage,
        "coverage_by_station": station_coverage,
        "coverage_gate_pass": coverage_pass,
        "raw_bytes_total": raw_bytes_total,
        "compressed_bytes_total": compressed_bytes_total,
        "terminal_failure_event_count": len(terminal),
        "ledger_status_counts": dict(sorted(ledger_statuses.items())),
        "object_checks": object_checks,
        "exposure": "visible development data; no outcomes or market fields read",
    }
    destinations = [
        report_dir / "source_manifest.json",
        report_dir / "nbp_quantiles.csv",
        report_dir / "collection_integrity.json",
        report_dir / "collection_exclusions.json",
    ]
    if any(path.exists() for path in destinations):
        raise CollectionAuditError("refusing to overwrite existing collection audit outputs")
    atomic_copy(manifest_path, destinations[0])
    atomic_copy(quantile_path, destinations[1])
    atomic_json(destinations[2], result)
    atomic_json(destinations[3], {"schema_version": 1, "excluded_objects": exclusions})
    result["tracked_source_manifest_sha256"] = sha256_file(destinations[0])
    result["tracked_quantiles_csv_sha256"] = sha256_file(destinations[1])
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("configs/nbm_qmd_maxt_distribution_v1.json"))
    parser.add_argument("--keys", type=Path, default=Path("reports/research/nbm_qmd_maxt_distribution_v1/evaluation_keys.json"))
    parser.add_argument("--source-root", type=Path, default=Path("data/external/nbm_qmd_maxt_distribution_v1/collection"))
    parser.add_argument("--report-dir", type=Path, default=Path("reports/research/nbm_qmd_maxt_distribution_v1"))
    args = parser.parse_args()
    print(json.dumps(audit_collection(config_path=args.config, keys_path=args.keys, source_root=args.source_root, report_dir=args.report_dir), sort_keys=True))


if __name__ == "__main__":
    main()
