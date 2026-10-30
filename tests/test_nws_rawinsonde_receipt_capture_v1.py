from __future__ import annotations

import datetime as dt
import email.utils
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from urllib.error import HTTPError


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "research"))
import capture_nws_rawinsonde_receipts_v1 as capture  # noqa: E402


class ReceiptCaptureTests(unittest.TestCase):
    def test_lock_rejects_a_second_collector(self) -> None:
        with tempfile.TemporaryDirectory(dir=ROOT) as temp:
            lock_path = Path(temp) / ".collector.lock"
            with capture.exclusive_run_lock(lock_path):
                with self.assertRaisesRegex(RuntimeError, "another collector"):
                    with capture.exclusive_run_lock(lock_path):
                        self.fail("second lock unexpectedly acquired")

    def test_resume_progress_merges_state_and_ledger_and_reports_corrupt_tail(self) -> None:
        with tempfile.TemporaryDirectory(dir=ROOT) as temp:
            root = Path(temp)
            (root / "state.json").write_text(
                json.dumps({"seen_snapshot_names": ["sn.state.txt"], "terminal_snapshot_names": []}),
                encoding="utf-8",
            )
            ledger = root / "snapshot_receipts.jsonl"
            ledger.write_bytes(
                b'{"snapshot_name":"sn.ledger.txt","status":"accepted"}\n'
                b'{"snapshot_name":"sn.missing.txt","status":"missing"}\n'
                b'{partial corrupt tail'
            )
            seen, terminal, issues = capture.load_progress(root)
            self.assertEqual(seen, {"sn.state.txt", "sn.ledger.txt"})
            self.assertEqual(terminal, {"sn.missing.txt"})
            self.assertEqual(len(issues), 1)
            self.assertEqual(issues[0]["line_number"], 3)

            capture.append_jsonl(ledger, {"snapshot_name": "sn.new.txt", "status": "accepted"})
            records, after_issues = capture.read_jsonl(ledger)
            self.assertEqual([row["snapshot_name"] for row in records], ["sn.ledger.txt", "sn.missing.txt", "sn.new.txt"])
            self.assertEqual(len(after_issues), 1)

    def test_transient_request_retries_and_404_is_missing(self) -> None:
        metadata = {"url": "https://example.invalid", "body_bytes": 2}
        with mock.patch.object(capture, "request_bytes", side_effect=[TimeoutError("temporary"), (b"ok", metadata)]):
            with mock.patch.object(capture.time, "sleep") as sleep:
                body, result = capture.request_with_retry("https://example.invalid")
        self.assertEqual(body, b"ok")
        self.assertEqual(result["request_attempts"], 2)
        sleep.assert_called_once_with(0.5)

        missing = HTTPError("https://example.invalid", 404, "not found", {}, None)
        with mock.patch.object(capture, "request_bytes", side_effect=missing):
            with self.assertRaises(capture.MissingSnapshot):
                capture.request_with_retry("https://example.invalid")

    def test_snapshot_integrity_mismatch_is_terminal(self) -> None:
        with self.assertRaises(capture.TerminalSnapshotFailure):
            capture.validate_snapshot_body(b"snapshot", {"body_bytes": 7, "sha256": hashlib.sha256(b"snapshot").hexdigest()})
        with self.assertRaises(capture.TerminalSnapshotFailure):
            capture.validate_snapshot_body(b"snapshot", {"body_bytes": 8, "sha256": "0" * 64})

    def test_live_shaped_resume_after_interrupt_skips_durable_snapshot(self) -> None:
        with tempfile.TemporaryDirectory(dir=ROOT) as temp:
            output_dir = Path(temp) / "capture"
            now = dt.datetime.now(dt.timezone.utc).replace(second=0, microsecond=0)
            listing = f" 12 {now.strftime('%b %d %H:%M')} sn.1234.txt\n".encode("ascii")
            http_date = email.utils.format_datetime(now, usegmt=True)
            calls: list[str] = []

            def fake_request(url: str):
                calls.append(url)
                body = listing if url == capture.INDEX_URL else b"TTAA 29121 72215\n"
                metadata = {
                    "url": url,
                    "http_status": 200,
                    "http_date": http_date,
                    "last_modified": http_date,
                    "content_type": "text/plain",
                    "body_bytes": len(body),
                    "sha256": hashlib.sha256(body).hexdigest(),
                    "get_started_utc": now.isoformat().replace("+00:00", "Z"),
                    "body_received_utc": now.isoformat().replace("+00:00", "Z"),
                }
                return body, metadata

            first_argv = [
                "capture", "--duration-hours", "1", "--interval-seconds", "30", "--output-dir", str(output_dir)
            ]
            with mock.patch.object(sys, "argv", first_argv), mock.patch.object(capture, "request_bytes", side_effect=fake_request):
                with mock.patch.object(capture.time, "monotonic", side_effect=[100.0, 101.0, 102.0]):
                    with mock.patch.object(capture.time, "sleep", side_effect=KeyboardInterrupt):
                        self.assertEqual(capture.main(), 130)

            complete = json.loads((output_dir / "complete.json").read_text(encoding="utf-8"))
            self.assertEqual(complete["status"], "interrupted")
            first_receipts, issues = capture.read_jsonl(output_dir / "snapshot_receipts.jsonl")
            self.assertFalse(issues)
            self.assertEqual(len(first_receipts), 1)
            self.assertEqual(first_receipts[0]["matching_report_headers"][0]["wmo"], "72215")

            calls.clear()
            resume_argv = [
                "capture", "--resume", "--interval-seconds", "30", "--output-dir", str(output_dir)
            ]
            with mock.patch.object(sys, "argv", resume_argv), mock.patch.object(capture, "request_bytes", side_effect=fake_request):
                with mock.patch.object(capture.time, "monotonic", side_effect=[200.0, 201.0, 202.0]):
                    with mock.patch.object(capture.time, "sleep", side_effect=KeyboardInterrupt):
                        self.assertEqual(capture.main(), 130)

            self.assertEqual(calls, [capture.INDEX_URL])
            final_receipts, issues = capture.read_jsonl(output_dir / "snapshot_receipts.jsonl")
            self.assertFalse(issues)
            self.assertEqual(len(final_receipts), 1)
            sessions, issues = capture.read_jsonl(output_dir / "session_receipts.jsonl")
            self.assertFalse(issues)
            self.assertEqual([row.get("event", row.get("status")) for row in sessions], ["started", "stopped", "started", "stopped"])


if __name__ == "__main__":
    unittest.main()
