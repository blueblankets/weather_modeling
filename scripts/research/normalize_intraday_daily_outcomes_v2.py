"""Normalize a hash-locked daily maximum table for Panel V2 pilot labels."""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
import json
import math
import os
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo


ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_CONFIG = ROOT / "configs/intraday_daily_outcome_normalization_v2_pilot.json"
DEFAULT_OUTPUT = (
    ROOT
    / "data/processed/intraday_probability_panel_v2_pilot"
    / "daily_labels_KLAX_2025-09-01_2026-06-30.csv.gz"
)
DEFAULT_MANIFEST = (
    ROOT
    / "reports/research/intraday_probability_full_history_panel_v2"
    / "DAILY_OUTCOME_NORMALIZATION_PILOT_V1.json"
)
CSV_FIELDS = (
    "station",
    "event_local_date",
    "settlement_max_temp_f",
    "label_available_at_utc",
    "authoritative_for_kalshi",
    "proxy_reason",
    "settlement_source",
    "source_collection_id",
    "source_artifact_path",
    "source_artifact_sha256",
)


class OutcomeNormalizationError(RuntimeError):
    """Raised when a daily outcome source or date contract fails closed."""


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def canonical_json_bytes(value: Any) -> bytes:
    return (
        json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
        + "\n"
    ).encode("ascii")


def inclusive_dates(start: date, end: date) -> list[str]:
    if end < start:
        raise OutcomeNormalizationError("event_date_end precedes event_date_start")
    return [
        (start + timedelta(days=offset)).isoformat()
        for offset in range((end - start).days + 1)
    ]


def resolve_config_path(value: str) -> Path:
    path = Path(value)
    return path.resolve() if path.is_absolute() else (ROOT / path).resolve()


def verify_source_package(
    config: dict[str, Any], source_path: Path
) -> dict[str, Any] | None:
    """Verify the optional package manifest and cloud-generation receipt."""
    contract = config.get("source_package")
    if contract is None:
        return None
    if not isinstance(contract, dict):
        raise OutcomeNormalizationError("source_package must be an object")

    manifest_path = resolve_config_path(str(contract["manifest_path"]))
    if not manifest_path.is_file():
        raise OutcomeNormalizationError(
            f"daily outcome package manifest not found: {manifest_path}"
        )
    if manifest_path.stat().st_size != int(contract["manifest_bytes"]):
        raise OutcomeNormalizationError("daily outcome package manifest size mismatch")
    manifest_sha = file_sha256(manifest_path)
    if manifest_sha != str(contract["manifest_sha256"]):
        raise OutcomeNormalizationError("daily outcome package manifest SHA-256 mismatch")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("dataset") != config["source_collection_id"]:
        raise OutcomeNormalizationError("daily outcome package dataset mismatch")
    if manifest.get("complete") is not True:
        raise OutcomeNormalizationError("daily outcome package is not complete")
    if manifest.get("date_start") != config["event_date_start"] or manifest.get(
        "date_end"
    ) != config["event_date_end"]:
        raise OutcomeNormalizationError("daily outcome package date surface mismatch")
    if int(manifest.get("expected_dates_per_station", -1)) != int(
        config["expected_date_count"]
    ):
        raise OutcomeNormalizationError("daily outcome package date count mismatch")

    station = str(config["station"])
    entry = manifest.get("csv_files", {}).get(station)
    if not isinstance(entry, dict):
        raise OutcomeNormalizationError(
            f"daily outcome package lacks station entry: {station}"
        )
    expected_source = (manifest_path.parent / str(entry.get("path", ""))).resolve()
    if expected_source != source_path.resolve():
        raise OutcomeNormalizationError("daily outcome package source path mismatch")
    if int(entry.get("length", -1)) != source_path.stat().st_size:
        raise OutcomeNormalizationError("daily outcome package station size mismatch")
    if str(entry.get("sha256", "")) != file_sha256(source_path):
        raise OutcomeNormalizationError("daily outcome package station SHA-256 mismatch")
    if int(entry.get("row_count", -1)) != int(config["expected_date_count"]):
        raise OutcomeNormalizationError("daily outcome package station row count mismatch")

    evidence = manifest.get("evidence")
    if not isinstance(evidence, dict):
        raise OutcomeNormalizationError("daily outcome package lacks evidence contract")
    evidence_path = (manifest_path.parent / str(evidence.get("path", ""))).resolve()
    if not evidence_path.is_file():
        raise OutcomeNormalizationError("daily outcome package evidence is absent")
    if evidence_path.stat().st_size != int(evidence.get("length", -1)):
        raise OutcomeNormalizationError("daily outcome package evidence size mismatch")
    if file_sha256(evidence_path) != str(evidence.get("sha256", "")):
        raise OutcomeNormalizationError("daily outcome package evidence SHA-256 mismatch")

    receipt_path = resolve_config_path(str(contract["cloud_receipt_path"]))
    if not receipt_path.is_file():
        raise OutcomeNormalizationError("daily outcome cloud receipt is absent")
    receipt_sha = file_sha256(receipt_path)
    if receipt_sha != str(contract["cloud_receipt_sha256"]):
        raise OutcomeNormalizationError("daily outcome cloud receipt SHA-256 mismatch")
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    receipt_manifest = receipt.get("manifest", {})
    if receipt_manifest.get("sha256") != manifest_sha:
        raise OutcomeNormalizationError("cloud receipt manifest SHA-256 mismatch")
    if receipt_manifest.get("versioned_gs_uri") != contract[
        "manifest_versioned_gs_uri"
    ]:
        raise OutcomeNormalizationError("cloud receipt manifest generation mismatch")
    receipt_entry = receipt.get("station_objects", {}).get(station)
    if not isinstance(receipt_entry, dict):
        raise OutcomeNormalizationError(f"cloud receipt lacks station entry: {station}")
    if int(receipt_entry.get("size_bytes", -1)) != source_path.stat().st_size:
        raise OutcomeNormalizationError("cloud receipt station size mismatch")
    if receipt_entry.get("sha256") != file_sha256(source_path):
        raise OutcomeNormalizationError("cloud receipt station SHA-256 mismatch")
    generation = str(receipt_entry.get("generation", ""))
    if not generation.isdigit():
        raise OutcomeNormalizationError("cloud receipt station generation is invalid")
    prefix = str(receipt.get("prefix", "")).strip("/")
    bucket = str(receipt.get("bucket", ""))
    source_versioned_gs_uri = (
        f"gs://{bucket}/{prefix}/{entry['path']}#{generation}"
    )
    return {
        "manifest_path": manifest_path,
        "manifest_bytes": manifest_path.stat().st_size,
        "manifest_sha256": manifest_sha,
        "manifest_versioned_gs_uri": str(contract["manifest_versioned_gs_uri"]),
        "evidence_path": evidence_path,
        "evidence_bytes": evidence_path.stat().st_size,
        "evidence_sha256": file_sha256(evidence_path),
        "cloud_receipt_path": receipt_path,
        "cloud_receipt_sha256": receipt_sha,
        "source_versioned_gs_uri": source_versioned_gs_uri,
        "collector_normalized_sha256": str(
            manifest.get("collector_normalized_sha256", "")
        ),
        "policy_normalized_sha256": str(manifest.get("policy_normalized_sha256", "")),
        "station_catalog_normalized_sha256": str(
            manifest.get("station_catalog_normalized_sha256", "")
        ),
    }


def write_deterministic_gzip_csv(path: Path, rows: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("wb") as raw:
        with gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as compressed:
            with io.TextIOWrapper(compressed, encoding="utf-8", newline="") as text:
                writer = csv.DictWriter(text, fieldnames=CSV_FIELDS, lineterminator="\n")
                writer.writeheader()
                writer.writerows(rows)
    os.replace(temporary, path)


def normalize(
    config: dict[str, Any], source_path: Path, output_path: Path
) -> dict[str, Any]:
    source_path = source_path.resolve()
    if not source_path.is_file():
        raise OutcomeNormalizationError(f"daily outcome source not found: {source_path}")
    if source_path.stat().st_size != int(config["accepted_source_bytes"]):
        raise OutcomeNormalizationError("daily outcome source size mismatch")
    source_sha = file_sha256(source_path)
    if source_sha != str(config["accepted_source_sha256"]):
        raise OutcomeNormalizationError("daily outcome source SHA-256 mismatch")
    package = verify_source_package(config, source_path)

    start = date.fromisoformat(str(config["event_date_start"]))
    end = date.fromisoformat(str(config["event_date_end"]))
    expected_dates = inclusive_dates(start, end)
    if len(expected_dates) != int(config["expected_date_count"]):
        raise OutcomeNormalizationError("configured expected_date_count is inconsistent")

    station = str(config["station"])
    values: dict[str, float] = {}
    with source_path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames != ["station", "date", "maxt"]:
            raise OutcomeNormalizationError(
                f"unexpected daily outcome columns: {reader.fieldnames}"
            )
        for line_number, row in enumerate(reader, start=2):
            if row["station"] != station:
                raise OutcomeNormalizationError(
                    f"station substitution at line {line_number}: {row['station']}"
                )
            day = row["date"]
            try:
                parsed_day = date.fromisoformat(day)
                value = float(row["maxt"])
            except ValueError as exc:
                raise OutcomeNormalizationError(
                    f"invalid daily outcome at line {line_number}"
                ) from exc
            if parsed_day.isoformat() != day or not math.isfinite(value):
                raise OutcomeNormalizationError(
                    f"noncanonical daily outcome at line {line_number}"
                )
            if not -100 <= value <= 150:
                raise OutcomeNormalizationError(
                    f"implausible daily outcome at line {line_number}: {value}"
                )
            if day in values:
                raise OutcomeNormalizationError(f"duplicate daily outcome date: {day}")
            values[day] = value

    observed_dates = sorted(values)
    if observed_dates != expected_dates:
        missing = sorted(set(expected_dates) - set(observed_dates))
        extra = sorted(set(observed_dates) - set(expected_dates))
        raise OutcomeNormalizationError(
            f"daily outcome date coverage mismatch: missing={missing} extra={extra}"
        )

    station_tz = ZoneInfo(str(config["timezone"]))
    delay = timedelta(
        hours=float(config["publication_delay_hours_after_local_day_end"])
    )
    output_rows: list[dict[str, str]] = []
    for day in expected_dates:
        parsed_day = date.fromisoformat(day)
        next_midnight = datetime.combine(
            parsed_day + timedelta(days=1), time.min, tzinfo=station_tz
        )
        available = next_midnight.astimezone(timezone.utc) + delay
        value = values[day]
        output_rows.append(
            {
                "station": station,
                "event_local_date": day,
                "settlement_max_temp_f": format(value, ".1f"),
                "label_available_at_utc": available.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "authoritative_for_kalshi": str(
                    bool(config["authoritative_for_kalshi"])
                ).lower(),
                "proxy_reason": str(config["proxy_reason"]),
                "settlement_source": str(config["settlement_source"]),
                "source_collection_id": str(config["source_collection_id"]),
                "source_artifact_path": (
                    source_path.relative_to(ROOT.resolve()).as_posix()
                    if source_path.is_relative_to(ROOT.resolve())
                    else source_path.name
                ),
                "source_artifact_sha256": source_sha,
            }
        )

    write_deterministic_gzip_csv(output_path, output_rows)
    result = {
        "schema_version": 1,
        "normalization_id": str(config["normalization_id"]),
        "verdict": "PASS",
        "station": station,
        "timezone": str(config["timezone"]),
        "event_date_start": expected_dates[0],
        "event_date_end": expected_dates[-1],
        "date_count": len(expected_dates),
        "source": {
            "bytes": source_path.stat().st_size,
            "sha256": source_sha,
            "collection_id": str(config["source_collection_id"]),
            "identity_evidence": str(config["identity_evidence"]),
        },
        "label_contract": {
            "authoritative_for_kalshi": bool(config["authoritative_for_kalshi"]),
            "proxy_reason": str(config["proxy_reason"]),
            "settlement_source": str(config["settlement_source"]),
            "publication_delay_hours_after_local_day_end": float(
                config["publication_delay_hours_after_local_day_end"]
            ),
        },
        "output": {
            "relative_path": (
                output_path.resolve().relative_to(ROOT.resolve()).as_posix()
                if output_path.resolve().is_relative_to(ROOT.resolve())
                else output_path.name
            ),
            "bytes": output_path.stat().st_size,
            "sha256": file_sha256(output_path),
            "deterministic_gzip_mtime": 0,
        },
    }
    if package is not None:
        result["source"]["package"] = {
            "manifest_path": (
                package["manifest_path"].relative_to(ROOT.resolve()).as_posix()
                if package["manifest_path"].is_relative_to(ROOT.resolve())
                else package["manifest_path"].name
            ),
            "manifest_bytes": package["manifest_bytes"],
            "manifest_sha256": package["manifest_sha256"],
            "manifest_versioned_gs_uri": package["manifest_versioned_gs_uri"],
            "evidence_path": (
                package["evidence_path"].relative_to(ROOT.resolve()).as_posix()
                if package["evidence_path"].is_relative_to(ROOT.resolve())
                else package["evidence_path"].name
            ),
            "evidence_bytes": package["evidence_bytes"],
            "evidence_sha256": package["evidence_sha256"],
            "cloud_receipt_path": (
                package["cloud_receipt_path"].relative_to(ROOT.resolve()).as_posix()
                if package["cloud_receipt_path"].is_relative_to(ROOT.resolve())
                else package["cloud_receipt_path"].name
            ),
            "cloud_receipt_sha256": package["cloud_receipt_sha256"],
            "source_versioned_gs_uri": package["source_versioned_gs_uri"],
            "collector_normalized_sha256": package["collector_normalized_sha256"],
            "policy_normalized_sha256": package["policy_normalized_sha256"],
            "station_catalog_normalized_sha256": package[
                "station_catalog_normalized_sha256"
            ],
        }
    return result


def write_manifest(path: Path, manifest: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_bytes(canonical_json_bytes(manifest))
    os.replace(temporary, path)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    config = json.loads(args.config.read_text(encoding="utf-8"))
    manifest = normalize(config, args.source, args.output)
    write_manifest(args.manifest, manifest)
    print(
        json.dumps(
            {
                "normalization_id": manifest["normalization_id"],
                "verdict": manifest["verdict"],
                "date_count": manifest["date_count"],
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
