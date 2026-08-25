"""Reconstruct the bounded integration-smoke evidence extracts.

Both outputs are deterministic derivations from independently verified
sources; nothing here invents evidence.

1. ``hrrr_supp_v1/terminal_records.jsonl`` (raw-root gap extract): the exact
   terminal-ledger rows for the two accepted HRRR gap cycles, extracted
   verbatim from the reviewed full-history ledger after verifying its locked
   SHA-256.

2. ``gcs_transfer_manifest_partial.json``: an inventory of every forecast run
   artifact staged in the integration-smoke raw root, with each record bound
   to its local compressed SHA-256 and exact GCS URI. The independent V5
   validator re-checks every record against the staged files, so any drift
   fails closed.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

LEDGER_SHA256 = "70f12da4b9bf7353e1f8cee8ba89e1b86b54b5590203fb51a413cff89d474405"
GAP_CYCLES = ("2026-06-17T23:00:00Z", "2026-06-19T23:00:00Z")

FAMILY_CHECKPOINT_ROOTS = {
    "hrrr_v1": (
        "gs://kalshi-weather-research-noaa-native-20260712/"
        "intraday-data-foundation-v1/hrrr-zarr-every-cycle-v1/checkpoints/"
        "be3897fb5554cab1f31b0c8e35abc31fe2ef076eb9b7aa0626d08d149746bcc7-"
        "34452665627672a201486e87206c6a3ddbf8b9be568eab4efb27b5f645837d4f/hrrr_zarr/runs"
    ),
    "gfs_v1": (
        "gs://kalshi-weather-research-noaa-native-20260712/"
        "intraday-data-foundation-v1/gfs-gdex-every-cycle-v1/checkpoints/"
        "da3a7bf6d851393939412e1a90b16bc33fa466c1d451b9789bf0b48218d81eb9-"
        "3eb7638563f288fc6f593ba727b7400cb0e70abc8916ee0c58fe96154758073c/gfs_gdex/runs"
    ),
    "gefs_v1": (
        "gs://kalshi-weather-research-noaa-native-20260712/"
        "intraday-data-foundation-v1/gefs-operational-every-cycle-v1/checkpoints/"
        "09d1976437f3f64e59b6f3f25c4385bbab00ee930d2294bcf8f4ae7dd0f40de0-"
        "3eb7638563f288fc6f593ba727b7400cb0e70abc8916ee0c58fe96154758073c/gefs_operational/runs"
    ),
}
FAMILY_LOCAL_DIRS = {
    "hrrr_v1": "hrrr_v1",
    "gfs_v1": "gfs_v1",
    "gefs_v1": "gefs_v1",
}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def canonical(value) -> bytes:
    return (
        json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
        + "\n"
    ).encode("ascii")


def extract_gap_rows(ledger_path: Path, raw_root: Path) -> int:
    if sha256_file(ledger_path) != LEDGER_SHA256:
        raise SystemExit(
            "FAIL CLOSED: full-history ledger hash does not match the reviewed lock"
        )
    rows = {}
    with ledger_path.open(encoding="utf-8") as handle:
        for line in handle:
            row = json.loads(line)
            if row.get("model_cycle_utc") in GAP_CYCLES:
                rows.setdefault(row["model_cycle_utc"], row)
    missing = [c for c in GAP_CYCLES if c not in rows]
    if missing:
        raise SystemExit(f"FAIL CLOSED: gap cycles absent from ledger: {missing}")
    for cycle in GAP_CYCLES:
        row = rows[cycle]
        if row.get("status") != "source_not_listed" or "404" not in str(
            row.get("missing_reason", "")
        ):
            raise SystemExit(f"FAIL CLOSED: unexpected gap-row semantics for {cycle}")
    destination = raw_root / "hrrr_supp_v1" / "terminal_records.jsonl"
    destination.parent.mkdir(parents=True, exist_ok=True)
    payload = b"".join(canonical(rows[c]) for c in GAP_CYCLES)
    destination.write_bytes(payload)
    print(
        json.dumps(
            {
                "status": "ok",
                "artifact": str(destination.relative_to(ROOT)).replace("\\", "/"),
                "bytes": len(payload),
                "sha256": hashlib.sha256(payload).hexdigest(),
            },
            sort_keys=True,
        )
    )
    return 0


def build_partial_manifest(raw_root: Path) -> int:
    records = []
    for family, rel_dir in FAMILY_LOCAL_DIRS.items():
        directory = raw_root / rel_dir
        if not directory.is_dir():
            raise SystemExit(f"FAIL CLOSED: raw family dir absent: {directory}")
        for path in sorted(directory.glob("*.json.gz")):
            stem = path.name[: -len(".json.gz")]
            stamp = stem.partition(".")[0]
            cycle = (
                f"{stamp[0:4]}-{stamp[4:6]}-{stamp[6:8]}T{stamp[9:11]}:{stamp[11:13]}:00Z"
            )
            day = f"{stamp[0:4]}/{stamp[4:6]}/{stamp[6:8]}"
            records.append(
                {
                    "source_family_key": family,
                    "model_cycle": cycle,
                    "local_relative_path": str(path.relative_to(ROOT)).replace(
                        "\\", "/"
                    ),
                    "local_compressed_sha256": sha256_file(path),
                    "local_plain_sha256": hashlib.sha256(
                        gzip.decompress(path.read_bytes())
                    ).hexdigest(),
                    "exact_gs_uri": f"{FAMILY_CHECKPOINT_ROOTS[family]}/{day}/{path.name}",
                }
            )
    if not records:
        raise SystemExit("FAIL CLOSED: no staged run artifacts found")
    summary = {}
    for record in records:
        summary.setdefault(record["source_family_key"], []).append(record["model_cycle"])
    document = {
        "schema_version": 1,
        "component": "intraday_probability_source_adapter_v4_integration_smoke",
        "observation_window_utc": {
            "start_inclusive": "2026-06-15T07:00:00Z",
            "end_exclusive": "2026-06-20T07:00:00Z",
        },
        "summary": {
            key: {"cycle_count": len(cycles), "cycles": sorted(cycles)}
            for key, cycles in summary.items()
        },
        "records": records,
    }
    destination = raw_root / "gcs_transfer_manifest_partial.json"
    destination.write_bytes(canonical(document))
    print(
        json.dumps(
            {
                "status": "ok",
                "artifact": str(destination.relative_to(ROOT)).replace("\\", "/"),
                "records": len(records),
                "bytes": destination.stat().st_size,
                "sha256": sha256_file(destination),
            },
            sort_keys=True,
        )
    )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--ledger",
        type=Path,
        default=ROOT / "data/raw/evidence_recovery_staging/hrrr_supp_v1/terminal_records.jsonl",
    )
    parser.add_argument(
        "--raw-root",
        type=Path,
        default=ROOT / "data/raw/intraday_probability_source_adapter_v4/integration_smoke",
    )
    args = parser.parse_args()
    extract_gap_rows(args.ledger.resolve(), args.raw_root.resolve())
    build_partial_manifest(args.raw_root.resolve())
    return 0


if __name__ == "__main__":
    sys.exit(main())
