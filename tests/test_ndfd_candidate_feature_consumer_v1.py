from __future__ import annotations

import json

import pytest

from scripts.research import ndfd_candidate_feature_consumer_v1 as consumer
from scripts.research import ndfd_edited_maxt_c1b_v1 as ndfd


def chain_entry(sequence: int, previous: str | None, entry_type: str = "POLL") -> dict:
    entry = {
        "sequence": sequence,
        "previous_hash": previous,
        "entry_type": entry_type,
        "at": f"record-{sequence}",
    }
    entry["entry_hash"] = ndfd.entry_hash(entry)
    return entry


def test_source_chain_incremental_reader_verifies_hashes_and_cursor(tmp_path) -> None:
    first = chain_entry(0, None)
    second = chain_entry(1, first["entry_hash"], "OBJECT_READY")
    path = tmp_path / "source.jsonl"
    path.write_bytes(ndfd.canonical_bytes(first))

    delta, offset, sequence, tail = consumer.read_delta(
        path,
        offset=path.stat().st_size,
        expected_sequence=1,
        previous_hash=first["entry_hash"],
    )
    assert delta == []
    assert (offset, sequence, tail) == (path.stat().st_size, 0, first["entry_hash"])

    old_size = path.stat().st_size
    with path.open("ab") as stream:
        stream.write(ndfd.canonical_bytes(second))
    delta, offset, sequence, tail = consumer.read_delta(
        path,
        offset=old_size,
        expected_sequence=1,
        previous_hash=first["entry_hash"],
    )
    assert [row["entry_type"] for row in delta] == ["OBJECT_READY"]
    assert (sequence, tail) == (1, second["entry_hash"])
    assert offset == path.stat().st_size


def test_source_chain_rejects_incomplete_and_tampered_records() -> None:
    valid = chain_entry(0, None)
    encoded = ndfd.canonical_bytes(valid)

    with pytest.raises(consumer.IncompleteLedgerTail):
        consumer.verify_chain_bytes(encoded[:-1])

    tampered = json.loads(encoded)
    tampered["at"] = "changed"
    with pytest.raises(RuntimeError, match="ledger hash failure"):
        consumer.verify_chain_bytes(ndfd.canonical_bytes(tampered))


def test_feature_batch_identity_and_atomic_write_are_idempotent(tmp_path) -> None:
    identity = consumer.batch_identity("wmo/maxt/key", "a" * 64, "c" * 64)
    assert identity == consumer.batch_identity("wmo/maxt/key", "a" * 64, "c" * 64)
    assert identity != consumer.batch_identity("wmo/maxt/key", "b" * 64, "c" * 64)
    assert identity != consumer.batch_identity("wmo/maxt/key", "a" * 64, "d" * 64)

    path = tmp_path / "feature.jsonl"
    payload = b'{"row":1}\n'
    digest = consumer.atomic_write_bytes(path, payload)
    assert consumer.atomic_write_bytes(path, payload) == digest
    with pytest.raises(FileExistsError, match="refusing overwrite"):
        consumer.atomic_write_bytes(path, b'{"row":2}\n')


def test_consumer_bootstraps_without_backdating_and_resumes_new_ready_entry(tmp_path, monkeypatch) -> None:
    existing = chain_entry(0, None, "OBJECT_READY")
    source_path = tmp_path / "source.jsonl"
    source_path.write_bytes(ndfd.canonical_bytes(existing))
    state_root = tmp_path / "consumer_state"
    worker = consumer.NdfdFeatureConsumer(state_root=state_root)
    worker.source_ledger_path = source_path

    assert worker.run(once=True) == 0
    ledger = ndfd.HashChainLedger(worker.consumer_ledger_path)
    assert ledger.entries[0]["entry_type"] == "BOOTSTRAP"
    assert ledger.entries[0]["prestart_ready_objects_excluded"] == 1
    assert ledger.entries[0]["source_ledger_last_sequence"] == 0
    assert not any(row.get("entry_type") == "FEATURE_BATCH_ACCEPTED" for row in ledger.entries)

    ready = {
        "sequence": 1,
        "previous_hash": existing["entry_hash"],
        "entry_type": "OBJECT_READY",
        "key": "wmo/maxt/2026/10/31/YGUZ98_KWBN_202610310506",
        "sha256": "a" * 64,
        "size": 100,
        "source_receipt_utc": "2026-10-31T05:17:27.972Z",
    }
    ready["entry_hash"] = ndfd.entry_hash(ready)
    with source_path.open("ab") as stream:
        stream.write(ndfd.canonical_bytes(ready))

    def fake_materialize(entry, **_kwargs):
        return [{
            "source_object_key": entry["key"],
            "source_object_sha256": entry["sha256"],
            "source_object_bytes": entry["size"],
            "successful_get_receipt_utc": entry["source_receipt_utc"],
            "source_parser_completed_utc": "2026-10-31T05:17:28.400Z",
            "source_ledger_entry_timestamp_preappend_utc": "2026-10-31T05:17:28.410Z",
            "station": "KATL",
            "band": 1,
        }]

    monkeypatch.setattr(consumer, "materialize_feature_records", fake_materialize)
    assert worker.run(once=True) == 0
    ledger = ndfd.HashChainLedger(worker.consumer_ledger_path)
    accepted = [row for row in ledger.entries if row.get("entry_type") == "FEATURE_BATCH_ACCEPTED"]
    assert len(accepted) == 1
    assert accepted[0]["source_object_key"] == ready["key"]
    assert accepted[0]["feature_row_count"] == 1
    assert accepted[0]["feature_ready_utc"] >= accepted[0]["source_get_receipt_utc"]
    assert any(row.get("entry_type") == "SOURCE_CURSOR" for row in ledger.entries)

    entry_count = len(ledger.entries)
    assert worker.run(once=True) == 0
    assert len(ndfd.HashChainLedger(worker.consumer_ledger_path).entries) == entry_count


def test_materializer_preserves_stage_clocks_and_accepts_only_complete_schema(monkeypatch) -> None:
    key = "YGUZ98_KWBN_202610290016"
    digest = "a" * 64
    receipt = "2026-10-29T00:30:00Z"
    entry = {
        "entry_type": "OBJECT_READY",
        "sequence": 1,
        "key": key,
        "sha256": digest,
        "source_receipt_utc": receipt,
        "parsed": {"bands": [{"band": 1}]},
    }
    monkeypatch.setattr(
        consumer.timing,
        "object_clock_map",
        lambda _entries: {
            key: {
                "sha256": digest,
                "get_receipt_utc": receipt,
                "parser_completed_utc": "2026-10-29T00:30:00.400Z",
                "ledger_recorded_utc": "2026-10-29T00:30:00.410Z",
            }
        },
    )
    monkeypatch.setattr(
        consumer.alignment,
        "materialize_rows",
        lambda *_args, **_kwargs: [
            {
                "source_object_key": key,
                "source_object_sha256": digest,
                "successful_get_receipt_utc": "2026-10-29T00:30:00.000Z",
                "source_object_bytes": 100,
                "station": station,
                "band": 1,
            }
            for station in ("KATL", "KDEN")
        ],
    )

    rows = consumer.materialize_feature_records(
        entry,
        config={"stations": {"KATL": {}, "KDEN": {}}},
        config_sha256="c" * 64,
    )

    assert len(rows) == 2
    assert {row["station"] for row in rows} == {"KATL", "KDEN"}
    assert all(row["feature_schema_id"] == consumer.FEATURE_SCHEMA for row in rows)
    assert all(row["source_parser_completed_utc"] == "2026-10-29T00:30:00.400Z" for row in rows)
    assert all(row["successful_get_receipt_utc"] == receipt.replace("Z", ".000Z") for row in rows)
