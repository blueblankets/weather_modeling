"""Reconstruct the bounded integration-smoke evidence extracts.

Both outputs are deterministic derivations from independently verified
sources; nothing here invents evidence.

1. ``hrrr_supp_v1/terminal_records.jsonl`` (raw-root gap extract): the exact
   terminal-ledger rows for the two accepted HRRR gap cycles, extracted
   verbatim from the reviewed full-history ledger after verifying its locked
   SHA-256.

2. ``gcs_transfer_manifest_partial.json``: an inventory of every forecast run
   artifact staged in the integration-smoke raw root. Every local compressed
   and decompressed byte stream is matched to a row in a generation-locked
   full-history terminal ledger. This prevents a mutable GCS object from being
   silently substituted for the reviewed input.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

LEDGER_SHA256 = "70f12da4b9bf7353e1f8cee8ba89e1b86b54b5590203fb51a413cff89d474405"
GAP_CYCLES = ("2026-06-17T23:00:00Z", "2026-06-19T23:00:00Z")

DEFAULT_ACCEPTANCE = ROOT / "configs/intraday_probability_source_adapter_acceptance_v5.json"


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


def expected_cycles(spec: dict) -> list[str]:
    def parse(value: str) -> datetime:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(
            timezone.utc
        )

    current = parse(spec["start_utc"])
    end = parse(spec["end_utc"])
    cadence = timedelta(hours=int(spec["cadence_hours"]))
    result = []
    while current <= end:
        result.append(current.strftime("%Y-%m-%dT%H:%M:%SZ"))
        current += cadence
    return result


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


def load_locked_ledgers(config: dict) -> dict[str, dict]:
    provenance = config["partial_transfer_provenance"]
    lock_path = ROOT / provenance["evidence_lock"]
    lock = json.loads(lock_path.read_text(encoding="utf-8"))
    if hashlib.sha256(canonical(lock)).hexdigest() != provenance[
        "evidence_lock_canonical_sha256"
    ]:
        raise SystemExit("FAIL CLOSED: reviewed evidence lock hash mismatch")

    terminal_locks = {
        row["family"]: row for row in lock["objects"] if row["role"] == "terminal"
    }
    evidence_root = ROOT / provenance["evidence_root"]
    result = {}
    for local_family, locked_family in provenance["family_bindings"].items():
        lock_row = terminal_locks.get(locked_family)
        if lock_row is None:
            raise SystemExit(f"FAIL CLOSED: no terminal lock for {locked_family}")
        ledger_path = evidence_root / locked_family / "terminal_records.jsonl"
        if sha256_file(ledger_path) != lock_row["content_sha256"]:
            raise SystemExit(f"FAIL CLOSED: terminal ledger drift for {locked_family}")
        ledger_rows = {}
        with ledger_path.open(encoding="utf-8") as handle:
            for line in handle:
                row = json.loads(line)
                cycle = row.get("model_cycle_utc", "")
                ledger_rows.setdefault(cycle, []).append(row)
        result[local_family] = {
            "locked_family": locked_family,
            "lock": lock_row,
            "rows": ledger_rows,
        }
    return result


def build_partial_manifest(raw_root: Path, acceptance_path: Path) -> int:
    config = json.loads(acceptance_path.read_text(encoding="utf-8"))
    ledgers = load_locked_ledgers(config)
    records = []
    for family, spec in config["source_families"].items():
        directory = raw_root / spec["subdir"]
        if not directory.is_dir():
            raise SystemExit(f"FAIL CLOSED: raw family dir absent: {directory}")
        binding = ledgers[family]
        lock_row = binding["lock"]
        runs_root = lock_row["object_uri"].removesuffix("/terminal_records.jsonl")
        for path in sorted(directory.rglob("*.json.gz")):
            compressed_sha = sha256_file(path)
            plain_sha = hashlib.sha256(gzip.decompress(path.read_bytes())).hexdigest()
            try:
                payload = json.loads(gzip.decompress(path.read_bytes()))
                cycle = payload["model_cycle_utc"]
            except Exception as exc:
                raise SystemExit(f"FAIL CLOSED: unreadable run payload {path}: {exc}")
            matching_rows = [
                row
                for row in binding["rows"].get(cycle, [])
                if row.get("status") == "ok"
                and row.get("run_record_sha256") == plain_sha
                and row.get("stored_object_sha256") == compressed_sha
            ]
            identities = {
                (
                    row.get("run_record_sha256"),
                    row.get("stored_object_sha256"),
                    row.get("stored_object_path"),
                )
                for row in matching_rows
            }
            if len(identities) != 1:
                raise SystemExit(
                    f"FAIL CLOSED: no unique byte-matched ledger identity for {family} {cycle}"
                )
            ledger_row = matching_rows[0]
            stored_path = str(ledger_row.get("stored_object_path", ""))
            if not stored_path.startswith("runs/") or Path(stored_path).name != path.name:
                raise SystemExit(f"FAIL CLOSED: stored-object path mismatch for {path}")
            records.append(
                {
                    "source_family_key": family,
                    "model_cycle": cycle,
                    "station": config["target_station"],
                    "local_relative_path": str(path.relative_to(ROOT)).replace(
                        "\\", "/"
                    ),
                    "local_size_bytes": path.stat().st_size,
                    "local_compressed_sha256": compressed_sha,
                    "local_plain_sha256": plain_sha,
                    "exact_gs_uri": f"{runs_root}/{stored_path}",
                    "gcs_generation": "immutable_checkpoint",
                    "gcs_size_bytes": int(ledger_row["stored_object_bytes"]),
                    "ledger_family": binding["locked_family"],
                    "ledger_generation": lock_row["generation"],
                    "ledger_content_sha256": lock_row["content_sha256"],
                    "run_record_sha256": ledger_row["run_record_sha256"],
                    "stored_object_path": stored_path,
                    "stored_object_sha256": ledger_row["stored_object_sha256"],
                }
            )
    if not records:
        raise SystemExit("FAIL CLOSED: no staged run artifacts found")
    found_by_family = {}
    for record in records:
        found_by_family.setdefault(record["source_family_key"], []).append(
            record["model_cycle"]
        )
    summary = {}
    for family, spec in config["source_families"].items():
        expected = expected_cycles(spec)
        found = sorted(found_by_family.get(family, []))
        missing = sorted(set(expected) - set(found))
        if set(found) - set(expected):
            raise SystemExit(f"FAIL CLOSED: out-of-window cycles for {family}")
        if missing != sorted(spec.get("allowed_source_gaps_utc", [])):
            raise SystemExit(f"FAIL CLOSED: local cycle gaps differ from acceptance for {family}")
        summary[family] = {
            "expected_cycles": len(expected),
            "found_objects_count": len(found),
            "missing_cycles_count": len(missing),
            "missing_cycles": missing,
            "cycles": found,
        }
    document = {
        "schema_version": 4,
        "component": "intraday_probability_source_adapter_v4_integration_smoke",
        "target_station": config["target_station"],
        "identity_contract": config["partial_transfer_provenance"][
            "identity_contract"
        ],
        "evidence_lock_canonical_sha256": config["partial_transfer_provenance"][
            "evidence_lock_canonical_sha256"
        ],
        "observation_window": {
            "start_inclusive_utc": config["observation_window"][
                "start_inclusive_utc"
            ],
            "end_exclusive_utc": config["observation_window"][
                "end_exclusive_utc"
            ],
        },
        "summary": summary,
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
        default=(
            ROOT
            / "reports/research/intraday_probability_forecast_adapter_v6/"
            "full_history_launch_evidence_20260816/hrrr_supp_v1/terminal_records.jsonl"
        ),
    )
    parser.add_argument(
        "--raw-root",
        type=Path,
        default=ROOT / "data/raw/intraday_probability_source_adapter_v4/integration_smoke",
    )
    parser.add_argument("--acceptance-config", type=Path, default=DEFAULT_ACCEPTANCE)
    args = parser.parse_args()
    extract_gap_rows(args.ledger.resolve(), args.raw_root.resolve())
    build_partial_manifest(args.raw_root.resolve(), args.acceptance_config.resolve())
    return 0


if __name__ == "__main__":
    sys.exit(main())
