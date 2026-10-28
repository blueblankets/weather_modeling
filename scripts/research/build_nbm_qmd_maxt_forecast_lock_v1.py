"""Build a no-label/no-market NBP forecast file and immutable pre-score lock."""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import math
import os
import subprocess
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from collect_nbm_nbp_maxt_v1 import (
    PARSER_VERSION,
    QUANTILES,
    CollectionError,
    parse_station_quantiles,
    sha256_file,
    utc_iso,
)


ROOT = Path(__file__).resolve().parents[2]
BENCHMARK_FIELDS = ("station", "event_local_date", "decision_epoch", "c1_location_f", "c1_scale_f")
OUTPUT_FIELDS = (
    "station", "event_local_date", "decision_epoch", "c1_location_f", "c1_scale_f",
    "TXNP1", "TXNP2", "TXNP5", "TXNP7", "TXNP9", "source_url",
    "source_last_modified", "source_etag", "source_raw_sha256",
)


def atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=path.name + ".", suffix=".partial", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_name, path)
    finally:
        if os.path.exists(temp_name):
            os.unlink(temp_name)


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _git_identity() -> tuple[str, bool]:
    commit = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, check=True, capture_output=True, text=True
    ).stdout.strip()
    status = subprocess.run(
        ["git", "status", "--porcelain"], cwd=ROOT, check=True, capture_output=True, text=True
    ).stdout
    return commit, bool(status.strip())


def _read_baseline(path: Path, expected_sha256: str, keys: set[tuple[str, str, int]]) -> dict[tuple[str, str, int], tuple[float, float]]:
    if sha256_file(path) != expected_sha256:
        raise CollectionError("baseline benchmark artifact SHA-256 mismatch")
    baseline: dict[tuple[str, str, int], tuple[float, float]] = {}
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if not set(BENCHMARK_FIELDS).issubset(reader.fieldnames or []):
            raise CollectionError("baseline source lacks key/C1 fields")
        for raw in reader:
            key = (raw["station"], raw["event_local_date"], int(raw["decision_epoch"]))
            if key not in keys:
                continue
            if key in baseline:
                raise CollectionError(f"duplicate baseline key: {key}")
            location, scale = float(raw["c1_location_f"]), float(raw["c1_scale_f"])
            if not math.isfinite(location) or not math.isfinite(scale) or scale <= 0:
                raise CollectionError(f"invalid C1 location/scale for {key}")
            baseline[key] = (location, scale)
    if set(baseline) != keys:
        raise CollectionError(f"baseline key coverage mismatch: {len(baseline)} / {len(keys)}")
    return baseline


def _verified_raw(raw_path: Path, entry: dict[str, Any], stations: list[str], event_date: str) -> dict[str, dict[str, float]]:
    import gzip

    digest = hashlib.sha256()
    content = bytearray()
    try:
        with gzip.open(raw_path, "rb") as handle:
            while True:
                chunk = handle.read(1024 * 1024)
                if not chunk:
                    break
                digest.update(chunk)
                content.extend(chunk)
    except (OSError, EOFError) as exc:
        raise CollectionError(f"cannot verify stored NBP source: {raw_path}") from exc
    if sha256_file(raw_path) != entry["compressed_sha256"] or digest.hexdigest() != entry["raw_sha256"]:
        raise CollectionError(f"source hash mismatch for {event_date}")
    parsed = parse_station_quantiles(
        bytes(content), issue_date=event_date, stations=stations, fhr=int(entry["fhr"])
    )
    if parsed != entry["stations"]:
        raise CollectionError(f"manifest quantiles do not match reparsed source for {event_date}")
    return parsed


def build_forecast_lock(
    *, config_path: Path, keys_path: Path, source_root: Path, benchmark_path: Path, report_dir: Path
) -> dict[str, Any]:
    config_bytes = config_path.read_bytes()
    config = json.loads(config_bytes)
    config_hash = hashlib.sha256(config_bytes).hexdigest()
    key_hash = sha256_file(keys_path)
    if key_hash != config["scope"]["key_file_sha256"]:
        raise CollectionError("evaluation key hash differs from frozen configuration")
    key_payload = _load_json(keys_path)
    keys: set[tuple[str, str, int]] = set()
    grouped: dict[str, list[dict[str, Any]]] = {}
    for row in key_payload["rows"]:
        key = (row["station"], row["event_local_date"], int(row["decision_epoch"]))
        if key in keys:
            raise CollectionError(f"duplicate evaluation key: {key}")
        keys.add(key)
        grouped.setdefault(row["event_local_date"], []).append(row)
    if len(keys) != int(config["scope"]["row_count"]):
        raise CollectionError("evaluation key count differs from frozen configuration")

    benchmark_hash = config["baseline"]["source_artifact_sha256"]
    baseline = _read_baseline(benchmark_path, benchmark_hash, keys)
    manifest_path = source_root / "manifest.json"
    manifest_hash = sha256_file(manifest_path)
    source_manifest = _load_json(manifest_path)
    if (
        source_manifest.get("experiment_id") != config["experiment_id"]
        or source_manifest.get("config_sha256") != config_hash
        or source_manifest.get("key_file_sha256") != key_hash
        or source_manifest.get("parser_version") != PARSER_VERSION
    ):
        raise CollectionError("source manifest does not match frozen experiment inputs")

    rows: list[dict[str, Any]] = []
    missing_keys: list[tuple[str, str, int]] = []
    for event_date in sorted(grouped):
        entry = source_manifest["objects"].get(event_date)
        if not entry or entry.get("http_status") != 200:
            missing_keys.extend(
                (row["station"], event_date, int(row["decision_epoch"])) for row in grouped[event_date]
            )
            continue
        available = datetime.fromisoformat(entry["last_modified"].replace("Z", "+00:00")) + timedelta(minutes=15)
        for key_row in grouped[event_date]:
            decision = datetime.fromtimestamp(int(key_row["decision_epoch"]), timezone.utc)
            if available > decision:
                raise CollectionError(f"source timing fails for {key_row['station']} {event_date}")
        stations = sorted({row["station"] for row in grouped[event_date]})
        raw_path = source_root / "raw" / f"{event_date.replace('-', '')}.txt.gz"
        parsed = _verified_raw(raw_path, entry, stations, event_date)
        for key_row in grouped[event_date]:
            key = (key_row["station"], event_date, int(key_row["decision_epoch"]))
            q_values = parsed[key_row["station"]]
            c1_location, c1_scale = baseline[key]
            rows.append({
                "station": key[0],
                "event_local_date": key[1],
                "decision_epoch": key[2],
                "c1_location_f": c1_location,
                "c1_scale_f": c1_scale,
                **{field: q_values[field] for field, _probability in QUANTILES},
                "source_url": entry["url"],
                "source_last_modified": entry["last_modified"],
                "source_etag": entry["etag"],
                "source_raw_sha256": entry["raw_sha256"],
            })
    rows.sort(key=lambda row: (row["event_local_date"], row["station"], row["decision_epoch"]))
    if len(rows) != len(keys) - len(missing_keys):
        raise CollectionError("forecast row count is inconsistent with source coverage")

    csv_path = report_dir / "candidate_forecasts.csv"
    lock_path = report_dir / "forecast_lock.json"
    if csv_path.exists() or lock_path.exists():
        raise CollectionError("refusing to overwrite an existing forecast lock")
    code_commit, dirty = _git_identity()
    if dirty:
        raise CollectionError("forecast lock requires a clean committed code checkout")
    from io import StringIO

    buffer = StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=OUTPUT_FIELDS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    csv_bytes = buffer.getvalue().encode("utf-8")
    atomic_write(csv_path, csv_bytes)
    lock = {
        "schema_version": 1,
        "experiment_id": config["experiment_id"],
        "status": "locked_pre_score",
        "generated_at": utc_iso(datetime.now(timezone.utc)),
        "code_commit": code_commit,
        "config_sha256": config_hash,
        "key_file_sha256": key_hash,
        "baseline_source_sha256": benchmark_hash,
        "source_manifest_sha256": manifest_hash,
        "forecast_file": csv_path.name,
        "forecast_file_sha256": hashlib.sha256(csv_bytes).hexdigest(),
        "frozen_key_count": len(keys),
        "forecast_row_count": len(rows),
        "missing_key_count": len(missing_keys),
        "missing_keys": [list(key) for key in sorted(missing_keys)],
        "market_or_outcome_columns_read": [],
        "market_prices_used_as_features": False,
        "sealed_data_used": False,
    }
    atomic_write(lock_path, (json.dumps(lock, indent=2, sort_keys=True) + "\n").encode("utf-8"))
    return {"forecast_file": str(csv_path), "forecast_sha256": lock["forecast_file_sha256"], "forecast_lock": str(lock_path), "forecast_rows": len(rows), "missing_keys": len(missing_keys)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("configs/nbm_qmd_maxt_distribution_v1.json"))
    parser.add_argument("--keys", type=Path, default=Path("reports/research/nbm_qmd_maxt_distribution_v1/evaluation_keys.json"))
    parser.add_argument("--source-root", type=Path, default=Path("data/external/nbm_qmd_maxt_distribution_v1/collection"))
    parser.add_argument("--benchmark", type=Path, required=True)
    parser.add_argument("--report-dir", type=Path, default=Path("reports/research/nbm_qmd_maxt_distribution_v1"))
    args = parser.parse_args()
    print(json.dumps(build_forecast_lock(config_path=args.config, keys_path=args.keys, source_root=args.source_root, benchmark_path=args.benchmark, report_dir=args.report_dir), sort_keys=True))


if __name__ == "__main__":
    main()
