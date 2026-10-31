from __future__ import annotations

import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from scripts.research.audit_goes18_dsr_window_ranges_v1 import HTTPRangeFile, RangeReadError
from scripts.research.collect_goes18_dsr_prospective_v1 import (
    BudgetExceeded,
    CollectorError,
    Ledger,
    TransferBudget,
    list_objects_for_prefix,
    make_range_opener,
    parse_object_key,
    scalar_attribute,
    single_instance_lock,
    verify_receipt,
    with_receipt_hash,
)


SAMPLE_KEY = (
    "ABI-L2-DSRF/2026/303/18/"
    "OR_ABI-L2-DSRF-M6_G18_s20263031800211_e20263031809520_c20263031815439.nc"
)


class FakeResponse:
    def __init__(self, status: int, headers: dict[str, str], body: bytes = b"") -> None:
        self.status = status
        self.headers = headers
        self.body = body
        self.bytes_read = 0
        self.closed = False

    def __enter__(self) -> "FakeResponse":
        return self

    def __exit__(self, exc_type, exc, traceback) -> None:
        self.close()

    def read(self, size: int = -1) -> bytes:
        if size is None or size < 0:
            size = len(self.body) - self.bytes_read
        result = self.body[self.bytes_read : self.bytes_read + size]
        self.bytes_read += len(result)
        return result

    def close(self) -> None:
        self.closed = True


class FakeRangeEndpoint:
    def __init__(self, *, ignore_range: bool = False) -> None:
        self.data = b"abcdefghij"
        self.ignore_range = ignore_range
        self.responses: list[FakeResponse] = []

    def __call__(self, request, timeout=60) -> FakeResponse:
        if request.get_method() == "HEAD":
            response = FakeResponse(
                200,
                {
                    "Content-Length": str(len(self.data)),
                    "ETag": '"test-etag"',
                    "Accept-Ranges": "bytes",
                },
            )
        elif self.ignore_range:
            response = FakeResponse(
                200,
                {"Content-Length": str(len(self.data)), "ETag": '"test-etag"'},
                self.data,
            )
        else:
            range_value = request.get_header("Range")
            start, end = (
                int(value)
                for value in range_value.removeprefix("bytes=").split("-")
            )
            body = self.data[start : end + 1]
            response = FakeResponse(
                206,
                {
                    "Content-Length": str(len(body)),
                    "Content-Range": f"bytes {start}-{end}/{len(self.data)}",
                    "ETag": '"test-etag"',
                },
                body,
            )
        self.responses.append(response)
        return response


class FakeListEndpoint:
    def __init__(self) -> None:
        self.body = (
            b'<ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/">'
            b"<IsTruncated>false</IsTruncated></ListBucketResult>"
        )
        self.response = FakeResponse(
            200,
            {"Transfer-Encoding": "chunked", "ETag": '"listing-etag"'},
            self.body,
        )

    def __call__(self, request, timeout=60) -> FakeResponse:
        return self.response


class ProspectiveCollectorTests(unittest.TestCase):
    def test_parses_scan_timestamps_and_path(self) -> None:
        scan = parse_object_key(SAMPLE_KEY)
        self.assertEqual(scan["scan_start_utc"], "2026-10-30T18:00:21.100000Z")
        self.assertEqual(scan["scan_end_utc"], "2026-10-30T18:09:52Z")
        self.assertEqual(scan["creation_time_utc"], "2026-10-30T18:15:43.900000Z")

    def test_rejects_non_goes18_m6_object(self) -> None:
        with self.assertRaises(CollectorError):
            parse_object_key(SAMPLE_KEY.replace("M6_G18", "M6_G19"))

    def test_scalar_attribute_accepts_singleton_array_and_rejects_vector(self) -> None:
        self.assertEqual(scalar_attribute([2.5], name="scale"), 2.5)
        with self.assertRaises(CollectorError):
            scalar_attribute([2.5, 3.5], name="scale")

    def test_budget_is_persisted_and_hard_capped(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            run_dir = Path(temporary)
            ledger = Ledger(run_dir)
            budget = TransferBudget(run_dir, 10, ledger)
            budget.reserve(7, {"category": "unit_test"})
            self.assertEqual(budget.remaining_bytes, 3)
            with self.assertRaises(BudgetExceeded):
                budget.reserve(4, {"category": "unit_test"})

            resumed = TransferBudget(run_dir, 10, Ledger(run_dir))
            self.assertEqual(resumed.reserved_bytes, 7)
            self.assertEqual(resumed.remaining_bytes, 3)

    def test_single_instance_lock_rejects_a_second_process(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            run_dir = Path(temporary)
            ready_path = run_dir / "lock-held"
            child_code = "\n".join(
                (
                    "import sys, time",
                    "from pathlib import Path",
                    "from scripts.research.collect_goes18_dsr_prospective_v1 import single_instance_lock",
                    "run_dir = Path(sys.argv[1])",
                    "with single_instance_lock(run_dir):",
                    "    (run_dir / 'lock-held').write_text('ready')",
                    "    while not (run_dir / 'release-lock').exists():",
                    "        time.sleep(0.025)",
                )
            )
            repo_root = Path(__file__).resolve().parents[2]
            process = subprocess.Popen(
                [sys.executable, "-c", child_code, str(run_dir)],
                cwd=repo_root,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            try:
                deadline = time.monotonic() + 5
                while time.monotonic() < deadline and not ready_path.exists():
                    if process.poll() is not None:
                        self.fail(f"lock holder exited early with {process.returncode}")
                    time.sleep(0.025)
                self.assertTrue(ready_path.exists(), "lock holder did not acquire the run lock")
                with self.assertRaises(CollectorError):
                    with single_instance_lock(run_dir):
                        self.fail("a second collector acquired the same run lock")
            finally:
                (run_dir / "release-lock").write_text("release")
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.terminate()
                    process.wait(timeout=5)

    def test_chunked_s3_listing_is_read_with_durable_bounded_reservations(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            run_dir = Path(temporary)
            ledger = Ledger(run_dir)
            budget = TransferBudget(run_dir, 100_000, ledger)
            endpoint = FakeListEndpoint()
            result = list_objects_for_prefix(
                "ABI-L2-DSRF/2026/304/",
                poll_id="poll-test",
                budget=budget,
                ledger=ledger,
                urlopen_fn=endpoint,
            )
            self.assertEqual(result, [])
            self.assertEqual(endpoint.response.bytes_read, len(endpoint.body))
            self.assertGreaterEqual(budget.reserved_bytes, len(endpoint.body))
            response_event = next(
                event for event in ledger.events if event.get("event") == "list_response"
            )
            self.assertIsNone(response_event["content_length"])
            self.assertEqual(response_event["bytes_received"], len(endpoint.body))

    def test_torn_final_ledger_line_is_preserved_and_recovered(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            run_dir = Path(temporary)
            ledger = Ledger(run_dir)
            ledger.append({"event": "checkpoint", "sequence": 1})
            with ledger.path.open("ab") as handle:
                handle.write(b'{"event":"partial')
                handle.flush()

            recovered = Ledger(run_dir)
            recovered.append({"event": "checkpoint", "sequence": 2})
            self.assertTrue(recovered.path.name.endswith("000002.jsonl"))
            self.assertEqual(
                [event["event"] for event in recovered.events],
                ["checkpoint", "ledger_recovery", "checkpoint"],
            )

    def test_receipt_digest_rejects_modified_content(self) -> None:
        receipt = with_receipt_hash({"object_key": SAMPLE_KEY, "value": 3})
        self.assertTrue(verify_receipt(receipt))
        receipt["value"] = 4
        self.assertFalse(verify_receipt(receipt))

    def test_range_response_is_capped_and_receipted(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            run_dir = Path(temporary)
            ledger = Ledger(run_dir)
            budget = TransferBudget(run_dir, 10, ledger)
            endpoint = FakeRangeEndpoint()
            opener = make_range_opener(
                object_key=SAMPLE_KEY,
                object_url="https://example.test/object",
                object_etag="test-etag",
                attempt=1,
                budget=budget,
                ledger=ledger,
                urlopen_fn=endpoint,
            )
            remote = HTTPRangeFile(
                "https://example.test/object",
                block_size=4,
                byte_cap=10,
                urlopen_fn=opener,
            )
            opener.expected_etag["value"] = remote.etag_header
            opener.expected_size["value"] = remote.size
            self.assertEqual(remote.read(5), b"abcde")
            self.assertEqual(budget.reserved_bytes, 8)
            results = [event for event in ledger.events if event["event"] == "range_response"]
            self.assertEqual([item["bytes_received"] for item in results], [4, 4])
            self.assertTrue(all(item["sha256"] for item in results))

    def test_range_reader_rejects_full_body_without_consuming_it(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            run_dir = Path(temporary)
            ledger = Ledger(run_dir)
            budget = TransferBudget(run_dir, 20, ledger)
            endpoint = FakeRangeEndpoint(ignore_range=True)
            opener = make_range_opener(
                object_key=SAMPLE_KEY,
                object_url="https://example.test/object",
                object_etag="test-etag",
                attempt=1,
                budget=budget,
                ledger=ledger,
                urlopen_fn=endpoint,
            )
            remote = HTTPRangeFile(
                "https://example.test/object",
                block_size=4,
                byte_cap=20,
                urlopen_fn=opener,
            )
            opener.expected_etag["value"] = remote.etag_header
            opener.expected_size["value"] = remote.size
            with self.assertRaises(RangeReadError):
                remote.read(1)
            range_response = endpoint.responses[-1]
            self.assertEqual(range_response.bytes_read, 0)
            self.assertEqual(budget.reserved_bytes, 4)
            self.assertTrue(
                any(event.get("event") == "range_response_error" for event in ledger.events)
            )


if __name__ == "__main__":
    unittest.main()
