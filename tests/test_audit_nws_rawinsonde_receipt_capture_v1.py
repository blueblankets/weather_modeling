from __future__ import annotations

import datetime as dt
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "research"))
import audit_nws_rawinsonde_receipt_capture_v1 as audit  # noqa: E402


def accepted_snapshot(name: str = "sn.0001.txt") -> dict[str, object]:
    started = "2026-10-30T02:00:00.000Z"
    received = "2026-10-30T02:00:01.000Z"
    body = b"header only"
    return {
        "snapshot_name": name,
        "status": "accepted",
        "url": "https://tgftp.nws.noaa.gov/snapshot",
        "body_bytes": len(body),
        "sha256": hashlib.sha256(body).hexdigest(),
        "get_started_utc": started,
        "body_received_utc": received,
        "index_time_utc": "2026-10-30T02:00:00Z",
        "matching_report_headers": [
            {"report_type": "TTAA", "time_group_yyggi": "29121", "wmo": "72215", "icao": "KFFC", "site_name": "Peachtree City"}
        ],
    }


class CaptureIntegrityAuditTests(unittest.TestCase):
    def make_capture(self, root: Path, snapshot: dict[str, object], state_names: list[str]) -> None:
        (root / "run.json").write_text(
            json.dumps({"schema_version": 2, "capture_id": "test", "profile_values_persisted": False}),
            encoding="utf-8",
        )
        (root / "snapshot_receipts.jsonl").write_text(json.dumps(snapshot) + "\n", encoding="utf-8")
        (root / "poll_receipts.jsonl").write_text("", encoding="utf-8")
        (root / "session_receipts.jsonl").write_text("", encoding="utf-8")
        (root / "state.json").write_text(
            json.dumps({"seen_snapshot_names": state_names, "terminal_snapshot_names": []}), encoding="utf-8"
        )
        (root / "complete.json").write_text(
            json.dumps({"status": "completed", "profile_values_persisted": False}), encoding="utf-8"
        )

    def test_consistent_metadata_only_capture_passes(self) -> None:
        with tempfile.TemporaryDirectory(dir=ROOT) as temp:
            root = Path(temp)
            self.make_capture(root, accepted_snapshot(), ["sn.0001.txt"])
            report = audit.audit_capture(root)
            self.assertEqual(report["status"], "pass")
            self.assertEqual(report["accepted_snapshot_count"], 1)
            self.assertEqual(report["errors"], [])

    def test_ledger_ahead_of_state_is_recoverable_warning(self) -> None:
        with tempfile.TemporaryDirectory(dir=ROOT) as temp:
            root = Path(temp)
            self.make_capture(root, accepted_snapshot(), [])
            report = audit.audit_capture(root)
            self.assertEqual(report["status"], "warn")
            self.assertTrue(any("trails 1 accepted" in warning for warning in report["warnings"]))

    def test_malformed_ledger_and_profile_values_fail_closed(self) -> None:
        with tempfile.TemporaryDirectory(dir=ROOT) as temp:
            root = Path(temp)
            snapshot = accepted_snapshot()
            snapshot["matching_report_headers"] = [{"report_type": "TTAA", "temperature": 83.0}]
            self.make_capture(root, snapshot, ["sn.0001.txt"])
            with (root / "poll_receipts.jsonl").open("a", encoding="utf-8") as stream:
                stream.write("{broken\n")
            report = audit.audit_capture(root)
            self.assertEqual(report["status"], "fail")
            self.assertTrue(any("malformed JSONL" in error for error in report["errors"]))
            self.assertTrue(any("disallowed profile field" in error for error in report["errors"]))


if __name__ == "__main__":
    unittest.main()
