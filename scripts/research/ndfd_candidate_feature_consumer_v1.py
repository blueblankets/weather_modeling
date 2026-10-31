"""Consume prospective NDFD updates into hash-bound candidate feature batches.

The consumer watches the already-running source ledger, never the network. Its
feature-ready clock is recorded only after a validated feature file is fsynced
and atomically finalized. This is an NDFD adapter clock, not proof that the
frozen 29-feature C1+B consumer or probability producer accepted the row.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import time
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.research import audit_ndfd_parser_acceptance_timing_v1 as timing
from scripts.research import ndfd_edited_maxt_c1b_v1 as ndfd
from scripts.research import ndfd_interval_alignment_v1 as alignment

DEFAULT_CONFIG = ROOT / "configs" / "ndfd_edited_maxt_c1b_v1.json"
RAW_ROOT = ROOT / "data" / "raw" / "ndfd_edited_maxt_c1b_v1"
DEFAULT_STATE_ROOT = RAW_ROOT / "consumer_state"
ADAPTER_VERSION = "ndfd_candidate_feature_consumer_v1"
FEATURE_SCHEMA = "ndfd_candidate_interval_max_v1"
READY_TYPES = {"OBJECT_READY", "OBJECT_REPAIRED"}


class IncompleteLedgerTail(RuntimeError):
    """The writer is partway through appending one source-ledger record."""


def verify_chain_bytes(
    raw: bytes,
    *,
    expected_sequence: int = 0,
    previous_hash: str | None = None,
) -> tuple[list[dict[str, Any]], int, str | None]:
    """Validate complete append-only ledger records and return their cursor."""
    if not raw:
        return [], expected_sequence - 1, previous_hash
    if not raw.endswith(b"\n"):
        raise IncompleteLedgerTail("ledger ends with an incomplete record")
    entries: list[dict[str, Any]] = []
    sequence = expected_sequence
    tail = previous_hash
    for line_number, line in enumerate(raw.splitlines(), 1):
        if not line:
            raise RuntimeError(f"blank ledger record at relative line {line_number}")
        entry = json.loads(line)
        if entry.get("sequence") != sequence or entry.get("previous_hash") != tail:
            raise RuntimeError(f"ledger chain order failure at relative line {line_number}")
        if entry.get("entry_hash") != ndfd.entry_hash(entry):
            raise RuntimeError(f"ledger hash failure at relative line {line_number}")
        entries.append(entry)
        sequence += 1
        tail = entry["entry_hash"]
    return entries, sequence - 1, tail


def read_snapshot(path: Path, retries: int = 5, retry_delay_seconds: float = 0.2) -> tuple[list[dict[str, Any]], int, str | None]:
    """Read a stable source-ledger prefix, retrying only an in-progress tail."""
    if not path.is_file():
        raise FileNotFoundError(f"source ledger is missing: {path}")
    last_error: Exception | None = None
    for attempt in range(retries):
        raw = path.read_bytes() if path.exists() else b""
        try:
            entries, last_sequence, tail = verify_chain_bytes(raw)
            return entries, len(raw), tail
        except IncompleteLedgerTail as exc:
            last_error = exc
            if attempt + 1 < retries:
                time.sleep(retry_delay_seconds)
    raise RuntimeError(f"could not read a complete source-ledger prefix: {last_error}")


def read_delta(
    path: Path,
    *,
    offset: int,
    expected_sequence: int,
    previous_hash: str | None,
) -> tuple[list[dict[str, Any]], int, int, str | None]:
    """Read and verify only bytes appended after a saved source-ledger cursor."""
    size = path.stat().st_size
    if size < offset:
        raise RuntimeError("source ledger shrank below the saved consumer cursor")
    if size == offset:
        return [], offset, expected_sequence - 1, previous_hash
    with path.open("rb") as stream:
        stream.seek(offset)
        raw = stream.read(size - offset)
    entries, last_sequence, tail = verify_chain_bytes(
        raw,
        expected_sequence=expected_sequence,
        previous_hash=previous_hash,
    )
    return entries, offset + len(raw), last_sequence, tail


def batch_identity(source_key: str, source_sha256: str, adapter_config_sha256: str) -> str:
    payload = (
        f"{ADAPTER_VERSION}\n{FEATURE_SCHEMA}\n{adapter_config_sha256}\n"
        f"{source_key}\n{source_sha256}"
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def atomic_write_bytes(path: Path, payload: bytes) -> str:
    """Write one immutable feature batch with verification and atomic finalize."""
    path = path.resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(payload).hexdigest()
    if path.exists():
        if path.read_bytes() != payload:
            raise FileExistsError(f"existing feature batch differs; refusing overwrite: {path}")
        return digest
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    except Exception:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise
    if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        raise RuntimeError(f"finalized feature batch hash mismatch: {path}")
    return digest


def materialize_feature_records(
    entry: dict[str, Any],
    *,
    config: dict[str, Any],
    config_sha256: str,
    repo_root: Path = ROOT,
) -> list[dict[str, Any]]:
    """Validate and materialize the station/band rows for one real source object."""
    if entry.get("entry_type") not in READY_TYPES:
        raise ValueError("source ledger entry is not an accepted ready object")
    source_key = entry.get("key")
    source_digest = entry.get("sha256")
    if not source_key or not isinstance(source_digest, str) or len(source_digest) != 64:
        raise ValueError("ready object lacks an immutable key or SHA-256")
    source_receipt = entry.get("source_receipt_utc")
    if not source_receipt:
        raise ValueError("ready object has no successful local GET receipt")

    clocks = timing.object_clock_map([entry])
    clock = clocks.get(source_key)
    if clock is None or clock.get("sha256") != source_digest:
        raise ValueError("source parser clock is not bound to the ready object")
    get_time = ndfd.parse_utc(source_receipt)
    if ndfd.parse_utc(clock["get_receipt_utc"]) != get_time:
        raise ValueError("parser timing GET receipt differs from ready-object ledger entry")
    parser_time = ndfd.parse_utc(clock["parser_completed_utc"])
    ledger_time = ndfd.parse_utc(clock["ledger_recorded_utc"])
    if parser_time < get_time or ledger_time < parser_time:
        raise ValueError("source GET, parser, and pre-append ledger clocks are inconsistent")

    rows = alignment.materialize_rows(
        config,
        [entry],
        repo_root=repo_root,
        config_sha256=config_sha256,
        verify_raw_hashes=True,
    )
    parsed = entry.get("parsed")
    if not isinstance(parsed, dict) or not isinstance(parsed.get("bands"), list) or not parsed["bands"]:
        raise ValueError("ready object has no parsed forecast bands")
    expected_rows = len(config["stations"]) * len(parsed["bands"])
    identities = {(row["station"], row["band"]) for row in rows}
    if len(rows) != expected_rows or len(identities) != expected_rows:
        raise ValueError(f"materialized row identity/coverage mismatch: {len(rows)} != {expected_rows}")
    for row in rows:
        if row["source_object_key"] != source_key or row["source_object_sha256"] != source_digest:
            raise ValueError("materialized row is not bound to its source object")
        if row.get("successful_get_receipt_utc") != ndfd.iso_utc(get_time):
            raise ValueError("materialized row GET receipt differs from its ledger entry")
        row["source_parser_completed_utc"] = clock["parser_completed_utc"]
        row["source_ledger_entry_timestamp_preappend_utc"] = clock["ledger_recorded_utc"]
        row["feature_schema_id"] = FEATURE_SCHEMA
    return rows


def encode_feature_batch(
    rows: list[dict[str, Any]],
    *,
    batch_id: str,
    adapter_config_sha256: str,
    source_ledger_entry_sequence: int,
) -> bytes:
    if not rows:
        raise ValueError("cannot accept an empty NDFD feature batch")
    first = rows[0]
    manifest = {
        "record_type": "feature_batch_manifest",
        "schema_version": 1,
        "adapter_version": ADAPTER_VERSION,
        "feature_schema_id": FEATURE_SCHEMA,
        "batch_id": batch_id,
        "source_object_key": first["source_object_key"],
        "source_object_sha256": first["source_object_sha256"],
        "source_object_bytes": first["source_object_bytes"],
        "source_ledger_entry_sequence": source_ledger_entry_sequence,
        "adapter_config_sha256": adapter_config_sha256,
        "feature_rows": len(rows),
        "timestamp_semantics": "Rows carry GET receipt and parser clocks; feature_ready_utc is recorded separately after this file is durable.",
        "labels_or_market_data_read": False,
        "forecast_or_trading_scores_created": False,
    }
    return ("\n".join(
        json.dumps(record, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        for record in [manifest, *rows]
    ) + "\n").encode("utf-8")


def last_cursor(entries: list[dict[str, Any]]) -> dict[str, Any] | None:
    for entry in reversed(entries):
        if entry.get("entry_type") in {"BOOTSTRAP", "SOURCE_CURSOR"}:
            return entry
    return None


class NdfdFeatureConsumer:
    def __init__(
        self,
        *,
        config_path: Path = DEFAULT_CONFIG,
        state_root: Path = DEFAULT_STATE_ROOT,
        repo_root: Path = ROOT,
    ):
        self.repo_root = repo_root.resolve()
        self.config_path = config_path.resolve()
        self.config = ndfd.load_config(self.config_path)
        self.config_sha256 = hashlib.sha256(self.config_path.read_bytes()).hexdigest()
        self.source_ledger_path = ndfd.resolve_path(self.config, "ledger_path", self.repo_root)
        self.state_root = state_root.resolve()
        self.feature_root = self.state_root / "features"
        self.consumer_ledger_path = self.state_root / "consumer_ledger.jsonl"
        self.lock_path = self.state_root / "consumer.lock"

    def _accepted_batches(self, ledger: ndfd.HashChainLedger) -> dict[str, dict[str, Any]]:
        return {
            entry["batch_id"]: entry
            for entry in ledger.entries
            if entry.get("entry_type") == "FEATURE_BATCH_ACCEPTED"
        }

    def _verify_saved_cursor(self, cursor: dict[str, Any]) -> tuple[int, int, str | None]:
        offset = int(cursor["source_ledger_offset"])
        expected_sequence = int(cursor["source_ledger_last_sequence"]) + 1
        previous_hash = cursor.get("source_ledger_tail_sha256")
        if offset < 0 or not self.source_ledger_path.is_file() or self.source_ledger_path.stat().st_size < offset:
            raise RuntimeError("source ledger is shorter than the saved consumer cursor")
        with self.source_ledger_path.open("rb") as stream:
            raw = stream.read(offset)
        _, sequence, tail = verify_chain_bytes(raw)
        if sequence != expected_sequence - 1 or tail != previous_hash:
            raise RuntimeError("source ledger prefix no longer matches the saved consumer cursor")
        return offset, expected_sequence, previous_hash

    def _bootstrap(self, ledger: ndfd.HashChainLedger) -> tuple[int, int, str | None]:
        source_entries, offset, tail = read_snapshot(self.source_ledger_path)
        last_sequence = len(source_entries) - 1
        prestart_objects = sum(entry.get("entry_type") in READY_TYPES for entry in source_entries)
        cursor_entry = ledger.append({
            "entry_type": "BOOTSTRAP",
            "source_ledger_offset": offset,
            "source_ledger_last_sequence": last_sequence,
            "source_ledger_tail_sha256": tail,
            "prestart_ready_objects_excluded": prestart_objects,
            "bootstrap_semantics": "No pre-start source object is assigned an earlier feature-ready time; only source-ledger entries appended after this cursor are consumed.",
        })
        print(json.dumps({
            "event": "bootstrap",
            "consumer_ledger_sequence": cursor_entry["sequence"],
            "prestart_ready_objects_excluded": prestart_objects,
            "source_ledger_last_sequence": last_sequence,
            "source_ledger_tail_sha256": tail,
        }, sort_keys=True), flush=True)
        return offset, last_sequence + 1, tail

    def _accept_object(
        self,
        entry: dict[str, Any],
        *,
        accepted: dict[str, dict[str, Any]],
        ledger: ndfd.HashChainLedger,
    ) -> None:
        key, digest = entry["key"], entry["sha256"]
        batch_id = batch_identity(key, digest, self.config_sha256)
        batch_path = self.feature_root / f"{batch_id}.jsonl"
        existing = accepted.get(batch_id)
        if existing is not None:
            if not batch_path.is_file() or ndfd.hash_file(batch_path) != existing.get("feature_batch_sha256"):
                raise RuntimeError(f"accepted NDFD feature batch is missing or changed: {batch_id}")
            return

        rows = materialize_feature_records(
            entry,
            config=self.config,
            config_sha256=self.config_sha256,
            repo_root=self.repo_root,
        )
        payload = encode_feature_batch(
            rows,
            batch_id=batch_id,
            adapter_config_sha256=self.config_sha256,
            source_ledger_entry_sequence=int(entry["sequence"]),
        )
        feature_digest = atomic_write_bytes(batch_path, payload)
        # This clock is assigned only after the feature bytes were fsynced,
        # atomically renamed, and re-hashed at the final path.
        ready_utc = ndfd.iso_utc(datetime.now(timezone.utc))
        acceptance = ledger.append({
            "entry_type": "FEATURE_BATCH_ACCEPTED",
            "adapter_version": ADAPTER_VERSION,
            "feature_schema_id": FEATURE_SCHEMA,
            "batch_id": batch_id,
            "source_object_key": key,
            "source_object_sha256": digest,
            "source_object_ledger_sequence": entry["sequence"],
            "source_get_receipt_utc": entry["source_receipt_utc"],
            "source_parser_completed_utc": rows[0]["source_parser_completed_utc"],
            "source_ledger_entry_timestamp_preappend_utc": rows[0]["source_ledger_entry_timestamp_preappend_utc"],
            "feature_batch_path": batch_path.relative_to(self.repo_root).as_posix(),
            "feature_batch_sha256": feature_digest,
            "feature_row_count": len(rows),
            "feature_ready_utc": ready_utc,
            "feature_ready_semantics": "Timestamp recorded after schema validation and durable atomic finalization of the hash-bound feature batch.",
        })
        accepted[batch_id] = acceptance
        print(json.dumps({
            "event": "feature_batch_accepted",
            "batch_id": batch_id,
            "source_object_key": key,
            "feature_rows": len(rows),
            "feature_ready_utc": ready_utc,
            "feature_batch_sha256": feature_digest,
        }, sort_keys=True), flush=True)

    def run(self, *, once: bool = False, poll_interval_seconds: float = 5.0) -> int:
        if poll_interval_seconds <= 0:
            raise ValueError("poll interval must be positive")
        self.state_root.mkdir(parents=True, exist_ok=True)
        with ndfd.ProcessLock(self.lock_path):
            ledger = ndfd.HashChainLedger(self.consumer_ledger_path)
            accepted = self._accepted_batches(ledger)
            cursor = last_cursor(ledger.entries)
            if cursor is None:
                offset, expected_sequence, previous_hash = self._bootstrap(ledger)
            else:
                offset, expected_sequence, previous_hash = self._verify_saved_cursor(cursor)

            while True:
                try:
                    entries, new_offset, last_sequence, tail = read_delta(
                        self.source_ledger_path,
                        offset=offset,
                        expected_sequence=expected_sequence,
                        previous_hash=previous_hash,
                    )
                except IncompleteLedgerTail as exc:
                    print(json.dumps({"event": "retry_incomplete_source_tail", "error": str(exc)}), flush=True)
                    entries, new_offset, last_sequence, tail = [], offset, expected_sequence - 1, previous_hash

                if entries:
                    for entry in entries:
                        if entry.get("entry_type") in READY_TYPES:
                            self._accept_object(entry, accepted=accepted, ledger=ledger)
                    checkpoint = ledger.append({
                        "entry_type": "SOURCE_CURSOR",
                        "source_ledger_offset": new_offset,
                        "source_ledger_last_sequence": last_sequence,
                        "source_ledger_tail_sha256": tail,
                    })
                    offset, expected_sequence, previous_hash = new_offset, last_sequence + 1, tail
                    print(json.dumps({
                        "event": "source_cursor_advanced",
                        "source_ledger_sequence": last_sequence,
                        "consumer_ledger_sequence": checkpoint["sequence"],
                        "source_ledger_tail_sha256": tail,
                    }, sort_keys=True), flush=True)

                if once:
                    return 0
                time.sleep(poll_interval_seconds)

    def smoke_latest_object(self) -> dict[str, Any]:
        """Accept one real captured object in an isolated, explicitly named smoke store."""
        self.state_root.mkdir(parents=True, exist_ok=True)
        if self.consumer_ledger_path.exists():
            raise FileExistsError(f"smoke state already exists; refusing to reuse it: {self.consumer_ledger_path}")
        source = ndfd.HashChainLedger(self.source_ledger_path)
        latest = next((
            entry for entry in reversed(source.entries)
            if entry.get("entry_type") in READY_TYPES
        ), None)
        if latest is None:
            raise RuntimeError("no ready source object is available for the real-record smoke")
        with ndfd.ProcessLock(self.lock_path):
            ledger = ndfd.HashChainLedger(self.consumer_ledger_path)
            self._accept_object(latest, accepted={}, ledger=ledger)
            return ledger.entries[-1]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["run", "once", "smoke-latest"])
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--state-root", type=Path)
    parser.add_argument("--poll-interval-seconds", type=float, default=5.0)
    args = parser.parse_args()
    config_path = args.config if args.config.is_absolute() else ROOT / args.config
    if args.command == "smoke-latest" and args.state_root is None:
        parser.error("smoke-latest requires a new isolated --state-root")
    state_root = args.state_root or DEFAULT_STATE_ROOT
    if not state_root.is_absolute():
        state_root = ROOT / state_root
    consumer = NdfdFeatureConsumer(config_path=config_path, state_root=state_root)
    if args.command == "smoke-latest":
        print(json.dumps(consumer.smoke_latest_object(), indent=2, sort_keys=True))
        return 0
    return consumer.run(once=args.command == "once", poll_interval_seconds=args.poll_interval_seconds)


if __name__ == "__main__":
    raise SystemExit(main())
