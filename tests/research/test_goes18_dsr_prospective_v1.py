from __future__ import annotations

import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import scripts.research.collect_goes18_dsr_prospective_v1 as collector
from scripts.research.audit_goes18_dsr_window_ranges_v1 import HTTPRangeFile, RangeReadError
from scripts.research.collect_goes18_dsr_prospective_v1 import (
    BudgetExceeded,
    CollectorError,
    Ledger,
    TransientPersistenceError,
    TransferBudget,
    atomic_write_bytes,
    list_objects_for_prefix,
    make_range_opener,
    parse_object_key,
    reopen_local_budget_replace_failures,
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

    def test_transient_replace_lock_is_bounded_and_retried(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            target = Path(temporary) / "state.json"
            real_replace = collector.os.replace
            calls = 0

            def fail_twice_then_replace(source, destination):
                nonlocal calls
                calls += 1
                if calls < 3:
                    raise PermissionError(13, "temporarily locked")
                return real_replace(source, destination)

            with mock.patch.object(collector.os, "replace", side_effect=fail_twice_then_replace):
                with mock.patch.object(collector.time, "sleep") as sleep:
                    atomic_write_bytes(target, b"durable")

            self.assertEqual(calls, 3)
            self.assertEqual(sleep.call_count, 2)
            self.assertEqual(target.read_bytes(), b"durable")
            self.assertEqual(list(Path(temporary).glob("state.json.tmp.*")), [])

    def test_persistent_replace_lock_fails_closed_and_cleans_temp_file(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            target = Path(temporary) / "state.json"
            target.write_bytes(b"previous")
            with mock.patch.object(
                collector.os,
                "replace",
                side_effect=PermissionError(13, "temporarily locked"),
            ) as replace:
                with mock.patch.object(collector.time, "sleep") as sleep:
                    with self.assertRaises(TransientPersistenceError):
                        atomic_write_bytes(target, b"new")
            self.assertEqual(replace.call_count, 5)
            self.assertEqual(sleep.call_count, 4)
            self.assertEqual(target.read_bytes(), b"previous")
            self.assertEqual(list(Path(temporary).glob("state.json.tmp.*")), [])

    def test_reservation_journal_rebuilds_snapshot_after_replace_failure(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            run_dir = Path(temporary)
            ledger = Ledger(run_dir)
            budget = TransferBudget(run_dir, 10, ledger)
            write_json = collector.atomic_write_json

            def fail_snapshot(path, value):
                if Path(path) == budget.path and int(value["reserved_bytes"]) == 7:
                    raise TransientPersistenceError("simulated transient replace lock")
                return write_json(path, value)

            with mock.patch.object(collector, "atomic_write_json", side_effect=fail_snapshot):
                with self.assertRaises(TransientPersistenceError):
                    budget.reserve(7, {"category": "unit_test"})

            self.assertEqual(budget.reserved_bytes, 7)
            self.assertEqual(
                sum(event["expected_bytes"] for event in ledger.events if event["event"] == "transfer_reserved"),
                7,
            )
            self.assertFalse(any(event["event"] == "range_response" for event in ledger.events))

            resumed_ledger = Ledger(run_dir)
            resumed = TransferBudget(run_dir, 10, resumed_ledger)
            self.assertEqual(resumed.reserved_bytes, 7)
            self.assertEqual(resumed.remaining_bytes, 3)

    def test_failed_reservation_journal_does_not_advance_budget(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            run_dir = Path(temporary)
            ledger = Ledger(run_dir)
            budget = TransferBudget(run_dir, 10, ledger)
            with mock.patch.object(ledger, "append", side_effect=OSError("ledger unavailable")):
                with self.assertRaises(OSError):
                    budget.reserve(7, {"category": "unit_test"})
            self.assertEqual(budget.reserved_bytes, 0)
            self.assertEqual(budget.remaining_bytes, 10)

    def test_daylight_preflight_cap_limits_reserved_response_bytes(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            run_dir = Path(temporary)
            ledger = Ledger(run_dir)
            initial = TransferBudget(run_dir, 200_000_000, ledger)
            collector.start_daylight_preflight(ledger, initial)
            budget = TransferBudget(run_dir, 200_000_000, ledger)
            budget.reserve(
                collector.DAYLIGHT_PREFLIGHT_CAP_BYTES,
                {"category": "list_xml_chunk"},
            )
            budget.reserve(
                collector.DAYLIGHT_PREFLIGHT_CAP_BYTES,
                {"category": "dsr_range_payload"},
            )
            with self.assertRaises(BudgetExceeded):
                budget.reserve(1, {"category": "dsr_range_payload"})
            self.assertEqual(
                budget.reserved_bytes,
                2 * collector.DAYLIGHT_PREFLIGHT_CAP_BYTES,
            )

    def test_daylight_geometry_selects_shared_strict_good_window(self) -> None:
        reference, _ = collector.load_reference()
        shared_window_key = (
            "ABI-L2-DSRF/2026/308/18/"
            "OR_ABI-L2-DSRF-M6_G18_s20263081840210_e20263081849518_c20263081855533.nc"
        )
        outside_window_key = (
            "ABI-L2-DSRF/2026/309/06/"
            "OR_ABI-L2-DSRF-M6_G18_s20263090600210_e20263090609518_c20263090615533.nc"
        )
        self.assertEqual(
            collector.daylight_scan_tier(shared_window_key, reference), "strict_good"
        )
        self.assertIsNone(collector.daylight_scan_tier(outside_window_key, reference))

    def test_preflight_stops_at_first_twelve_post_arm_geometry_scans(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            run_dir = Path(temporary)
            ledger = Ledger(run_dir)
            budget = TransferBudget(run_dir, 100_000_000, ledger)
            preflight = collector.start_daylight_preflight(ledger, budget)
            sample_times = [(308, 18 * 60 + 10 * index) for index in range(3)]
            sample_times.extend(
                (308, 18 * 60 + 40 + 10 * index) for index in range(10)
            )
            sample_times.extend((309, 18 * 60 + 40 + 10 * index) for index in range(2))
            for day_of_year, minute_of_day in sample_times:
                hour, minute = divmod(minute_of_day, 60)
                start_digits = f"2026{day_of_year:03d}{hour:02d}{minute:02d}210"
                end_minute = minute + 9
                end_hour = hour + end_minute // 60
                end_minute %= 60
                end_digits = f"2026{day_of_year:03d}{end_hour:02d}{end_minute:02d}518"
                creation_hour = end_hour
                creation_minute = end_minute + 6
                creation_hour += creation_minute // 60
                creation_minute %= 60
                creation_digits = f"2026{day_of_year:03d}{creation_hour:02d}{creation_minute:02d}533"
                key = (
                    f"ABI-L2-DSRF/2026/{day_of_year:03d}/{hour:02d}/"
                    f"OR_ABI-L2-DSRF-M6_G18_s{start_digits}_e{end_digits}_c{creation_digits}.nc"
                )
                ledger.append(
                    {
                        "event": "object_accepted",
                        "object_key": key,
                        "time_utc": preflight["time_utc"],
                    }
                )

            sample = collector.record_daylight_preflight_sample_if_ready(
                ledger, collector.load_reference()[0]
            )
            self.assertIsNotNone(sample)
            self.assertEqual(sample["scan_count"], 12)
            self.assertEqual(sample["sza_edge_scan_count"], 3)
            self.assertEqual(len(sample["strict_good_sample_object_keys"]), 12)
            self.assertEqual(len(sample["sza_edge_sample_object_keys"]), 3)
            self.assertEqual(
                collector.record_daylight_preflight_sample_if_ready(
                    ledger, collector.load_reference()[0]
                ),
                sample,
            )

    def test_preflight_queue_keeps_only_sample_strata_and_registered_retries(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            run_dir = Path(temporary)
            ledger = Ledger(run_dir)
            budget = TransferBudget(run_dir, 100_000_000, ledger)
            preflight = collector.start_daylight_preflight(ledger, budget)
            recovery_key = sorted(collector.LOCAL_BUDGET_REPLACE_RECOVERY_KEYS)[0]
            sample_keys = [
                (
                    "ABI-L2-DSRF/2026/308/18/"
                    "OR_ABI-L2-DSRF-M6_G18_s20263081840210_e20263081849518_c20263081855533.nc"
                ),
                (
                    "ABI-L2-DSRF/2026/308/18/"
                    "OR_ABI-L2-DSRF-M6_G18_s20263081810210_e20263081819518_c20263081825533.nc"
                ),
                (
                    "ABI-L2-DSRF/2026/309/06/"
                    "OR_ABI-L2-DSRF-M6_G18_s20263090600210_e20263090609518_c20263090615533.nc"
                ),
            ]
            for key in [recovery_key, *sample_keys]:
                ledger.append(
                    {
                        "event": "object_discovered",
                        "object_key": key,
                        "time_utc": preflight["time_utc"],
                        "first_listed_utc": preflight["time_utc"],
                        "listing": {"key": key, "etag": "e", "size_bytes": 100},
                    }
                )
            ledger.append(
                {
                    "event": "budget_state_recovery_reopened",
                    "object_key": recovery_key,
                    "time_utc": preflight["time_utc"],
                }
            )
            ledger.append(
                {
                    "event": "object_state",
                    "object_key": recovery_key,
                    "state": "retryable",
                    "time_utc": preflight["time_utc"],
                }
            )
            records, _ = collector.object_states(ledger)
            records = collector.constrain_daylight_preflight_queue(
                ledger,
                records,
                collector.load_reference()[0],
                preflight_start_utc=preflight["time_utc"],
            )
            self.assertEqual(records[recovery_key]["state"], "retryable")
            self.assertEqual(records[sample_keys[0]]["state"], "queued")
            self.assertEqual(records[sample_keys[1]]["state"], "queued")
            self.assertEqual(records[sample_keys[2]]["state"], "stale")

    def test_failed_daylight_preflight_blocks_later_source_reservations(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            run_dir = Path(temporary)
            ledger = Ledger(run_dir)
            initial = TransferBudget(run_dir, 100_000_000, ledger)
            collector.start_daylight_preflight(ledger, initial)
            audit = run_dir / "audit.md"
            audit.write_text("qualification failed", encoding="utf-8")
            collector.close_daylight_preflight(
                ledger,
                outcome="failed",
                audit_artifact=audit,
            )
            budget = TransferBudget(run_dir, 100_000_000, ledger)
            with self.assertRaises(CollectorError):
                budget.reserve(1, {"category": "unit_test"})

    def test_recovery_reopens_only_registered_budget_write_failures(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            run_dir = Path(temporary)
            ledger = Ledger(run_dir)
            matching_error = (
                "PermissionError: [WinError 5] Access is denied: "
                "'C:\\capture\\budget_state.json.tmp.1.abc' -> "
                "'C:\\capture\\budget_state.json'"
            )
            for key in sorted(collector.LOCAL_BUDGET_REPLACE_RECOVERY_KEYS):
                ledger.append(
                    {
                        "event": "object_discovered",
                        "object_key": key,
                        "time_utc": "2026-10-31T05:00:00Z",
                        "first_listed_utc": "2026-10-31T04:00:00Z",
                        "listing": {"key": key, "etag": "e", "size_bytes": 100},
                    }
                )
                ledger.append(
                    {"event": "object_attempt_started", "object_key": key, "attempt": 1}
                )
                ledger.append(
                    {
                        "event": "object_state",
                        "object_key": key,
                        "state": "terminal",
                        "error": matching_error,
                        "time_utc": "2026-10-31T05:00:01Z",
                    }
                )

            unrelated = "unrelated-terminal"
            ledger.append(
                {
                    "event": "object_discovered",
                    "object_key": unrelated,
                    "time_utc": "2026-10-31T05:00:00Z",
                    "first_listed_utc": "2026-10-31T04:00:00Z",
                    "listing": {"key": unrelated, "etag": "e", "size_bytes": 100},
                }
            )
            ledger.append(
                {
                    "event": "object_state",
                    "object_key": unrelated,
                    "state": "terminal",
                    "error": "invalid source metadata",
                    "time_utc": "2026-10-31T05:00:02Z",
                }
            )

            reopened = reopen_local_budget_replace_failures(run_dir, ledger)
            self.assertEqual(set(reopened), collector.LOCAL_BUDGET_REPLACE_RECOVERY_KEYS)
            states, _ = collector.object_states(ledger)
            self.assertTrue(all(states[key]["state"] == "retryable" for key in reopened))
            self.assertEqual(states[unrelated]["state"], "terminal")
            self.assertEqual(reopen_local_budget_replace_failures(run_dir, ledger), [])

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
