from __future__ import annotations

import hashlib
import json
from pathlib import Path

from scripts.research.audit_goes18_capture_poll_continuity_v1 import (
    distribution,
    poll_groups,
    read_ledger,
)


def _listing(timestamp: str) -> dict[str, str]:
    return {
        "event_type": "listing",
        "status": "accepted",
        "recorded_at_utc": timestamp,
    }


def test_poll_groups_join_prefix_records_but_separate_distinct_polls() -> None:
    rows = [
        _listing("2026-10-30T03:51:04.400Z"),
        _listing("2026-10-30T03:51:04.900Z"),
        _listing("2026-10-30T03:52:05.100Z"),
    ]

    groups = poll_groups(rows, group_seconds=5.0)

    assert [len(group) for group in groups] == [2, 1]


def test_distribution_uses_median_and_nearest_rank_p90() -> None:
    result = distribution([1.0, 2.0, 3.0, 4.0])

    assert result == {
        "count": 4,
        "min_seconds": 1.0,
        "median_seconds": 2.5,
        "p90_nearest_rank_seconds": 4.0,
        "max_seconds": 4.0,
    }


def test_ledger_reader_ignores_unterminated_tail_and_hashes_snapshot(tmp_path: Path) -> None:
    complete = json.dumps(_listing("2026-10-30T03:51:04.400Z")).encode("utf-8") + b"\n"
    raw = complete + b'{"event_type":"listing"'
    ledger_path = tmp_path / "capture_ledger.jsonl"
    ledger_path.write_bytes(raw)

    records, digest, ignored_tail = read_ledger(ledger_path)

    assert len(records) == 1
    assert digest == hashlib.sha256(raw).hexdigest()
    assert ignored_tail is True
