from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "research"))
import build_nws_rawinsonde_receipt_manifest_v1 as manifest  # noqa: E402


def snapshot(name: str, body: bytes) -> dict[str, object]:
    return {
        "capture_id": "20261030T020624Z",
        "session_id": "session-1",
        "snapshot_name": name,
        "status": "accepted",
        "url": f"https://tgftp.nws.noaa.gov/{name}",
        "http_status": 200,
        "body_bytes": len(body),
        "sha256": hashlib.sha256(body).hexdigest(),
        "get_started_utc": "2026-10-30T02:00:00.000Z",
        "body_received_utc": "2026-10-30T02:00:01.000Z",
        "index_time_utc": "2026-10-30T02:00:00Z",
        "matching_report_headers": [],
    }


class ReceiptManifestTests(unittest.TestCase):
    def make_capture(self, root: Path) -> None:
        (root / "run.json").write_text(
            json.dumps({
                "schema_version": 1,
                "run_id": "20261030T020624Z",
                "planned_end_utc": "2026-10-30T03:00:00Z",
                "profile_values_persisted": False,
            }),
            encoding="utf-8",
        )
        (root / "complete.json").write_text(
            json.dumps({
                "status": "completed_with_retryable_failures",
                "capture_id": "20261030T020624Z",
                "planned_end_utc": "2026-10-30T03:00:00Z",
                "stopped_utc": "2026-10-30T03:00:01Z",
                "profile_values_persisted": False,
            }),
            encoding="utf-8",
        )
        (root / "state.json").write_text(
            json.dumps({
                "seen_snapshot_names": ["sn.0001.txt", "sn.0002.txt"],
                "terminal_snapshot_names": [],
            }),
            encoding="utf-8",
        )
        rows = [snapshot("sn.0002.txt", b"second"), snapshot("sn.0001.txt", b"first")]
        (root / "snapshot_receipts.jsonl").write_text(
            "".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8"
        )
        (root / "poll_receipts.jsonl").write_text(
            json.dumps({"poll_number": 1, "poll_started_utc": "2026-10-30T02:00:00Z", "status": "accepted"}) + "\n",
            encoding="utf-8",
        )
        (root / "session_receipts.jsonl").write_text(
            json.dumps({"session_id": "session-1", "event": "stopped", "stopped_utc": "2026-10-30T03:00:01Z"}) + "\n",
            encoding="utf-8",
        )

    def test_manifest_is_deterministic_sorted_and_metadata_only(self) -> None:
        with tempfile.TemporaryDirectory(dir=ROOT) as temp:
            root = Path(temp)
            self.make_capture(root)
            first = manifest.build_manifest(root)
            second = manifest.build_manifest(root)
            self.assertEqual(first, second)
            self.assertEqual([row["snapshot_name"] for row in first["snapshots"]], ["sn.0001.txt", "sn.0002.txt"])
            self.assertEqual(first["completion"]["status"], "completed_with_retryable_failures")
            self.assertTrue(first["completion"]["planned_window_met"])
            self.assertFalse(first["profile_values_persisted"])
            encoded = json.dumps(first, sort_keys=True)
            self.assertNotIn("temperature", encoded.lower())
            output = root / "source_manifest.json"
            manifest.write_manifest(root, output)
            first_bytes = output.read_bytes()
            manifest.write_manifest(root, output)
            self.assertEqual(output.read_bytes(), first_bytes)
            self.assertFalse(list(root.glob("source_manifest.json.*.tmp")))

    def test_manifest_refuses_incomplete_or_value_bearing_capture(self) -> None:
        with tempfile.TemporaryDirectory(dir=ROOT) as temp:
            root = Path(temp)
            self.make_capture(root)
            (root / "complete.json").unlink()
            with self.assertRaisesRegex(manifest.ManifestError, "audit must pass"):
                manifest.build_manifest(root)

            (root / "complete.json").write_text(
                json.dumps({"status": "completed", "profile_values_persisted": False}), encoding="utf-8"
            )
            rows = [snapshot("sn.0001.txt", b"first")]
            rows[0]["temperature"] = 80.0
            (root / "snapshot_receipts.jsonl").write_text(json.dumps(rows[0]) + "\n", encoding="utf-8")
            with self.assertRaisesRegex(manifest.ManifestError, "audit must pass"):
                manifest.build_manifest(root)

    def test_manifest_refuses_to_race_an_active_collector(self) -> None:
        with tempfile.TemporaryDirectory(dir=ROOT) as temp:
            root = Path(temp)
            self.make_capture(root)
            with manifest.exclusive_run_lock(root / ".collector.lock"):
                with self.assertRaisesRegex(RuntimeError, "another collector"):
                    manifest.build_manifest(root)


if __name__ == "__main__":
    unittest.main()
