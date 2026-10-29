import json
import tempfile
import unittest
import urllib.error
from collections import deque
from pathlib import Path

from scripts.research.collect_kalshi_weather_index_station_blend_feasibility_v1 import (
    CollectorError,
    CollectorLock,
    ObjectCorruptionError,
    WeatherIndexCollector,
    append_jsonl,
    sha256_bytes,
    validate_payload,
)

TEST_TEMP_ROOT = Path(__file__).resolve().parents[2] / ".tmp" / "weather-index-tests"
TEST_TEMP_ROOT.mkdir(parents=True, exist_ok=True)


def temporary_directory():
    return tempfile.TemporaryDirectory(dir=TEST_TEMP_ROOT)


def small_config():
    return {
        "experiment_id": "kalshi_weather_index_station_blend_feasibility_v1",
        "source_base_url": "https://example.invalid/trade-api/v2/live_data/weather",
        "cities": ["test-city"],
        "capture_start_utc": "2026-10-29T05:00:00Z",
        "capture_stop_utc": "2026-11-13T08:00:00Z",
        "poll_interval_seconds": 60,
        "overlap_seconds": 300,
        "calibration_interval_seconds": 86400,
        "max_stored_bytes": 10000,
        "max_response_bytes": 10000,
        "request_timeout_seconds": 1,
        "retry_attempts": 1,
        "retry_backoff_seconds": [],
    }


class WeatherIndexSourceValidationTests(unittest.TestCase):
    def test_preserves_unfamiliar_status_and_absent_timing_fields(self):
        summary = validate_payload(
            {
                "city": "test-city",
                "units": "fahrenheit",
                "config_version": "v1",
                "timeseries": [
                    {
                        "t": 123,
                        "status": "new-upstream-status",
                        "stations": [
                            {
                                "station_id": "KAAA1M",
                                "code": "KAAA",
                                "received_at_ms": 456,
                            }
                        ],
                    }
                ],
            },
            "test-city",
            "index",
        )
        self.assertEqual(summary["status_counts"], {"new-upstream-status": 1})
        self.assertEqual(summary["station_ids"], ["KAAA1M"])
        self.assertEqual(summary["station_code_values"], ["KAAA"])
        self.assertEqual(
            summary["station_non_null_counts"],
            {"code": 1, "received_at_ms": 1, "station_id": 1},
        )
        self.assertEqual(summary["point_non_null_counts"], {"stations": 1})
        self.assertNotIn("obs_time_ms", summary["station_non_null_counts"])
        self.assertNotIn("receipt_basis", summary["point_non_null_counts"])

    def test_calibration_summary_keeps_config_and_station_identity(self):
        summary = validate_payload(
            {
                "city": "test-city",
                "units": "celsius",
                "calibrations": [
                    {
                        "config_version": "v1",
                        "effective_at_ms": 10,
                        "published_at_ms": 20,
                        "stations": [{"station_id": "KAAA1M", "weight": 0.2}],
                    }
                ],
            },
            "test-city",
            "calibration",
        )
        self.assertEqual(summary["calibration_count"], 1)
        self.assertEqual(summary["config_versions"], ["v1"])
        self.assertEqual(summary["station_ids"], ["KAAA1M"])

    def test_rejects_wrong_city_and_malformed_points(self):
        with self.assertRaises(ValueError):
            validate_payload({"city": "other", "timeseries": []}, "test-city", "index")
        with self.assertRaises(ValueError):
            validate_payload(
                {"city": "test-city", "timeseries": [{"status": "normal"}]},
                "test-city",
                "index",
            )


class WeatherIndexPersistenceTests(unittest.TestCase):
    def make_collector(self, root):
        return WeatherIndexCollector(small_config(), "a" * 64, Path(root))

    def test_content_addressed_write_is_idempotent_and_detects_corruption(self):
        with temporary_directory() as temp_dir:
            collector = self.make_collector(temp_dir)
            raw = b'{"city":"test-city","timeseries":[]}'
            digest, relative, created = collector._store_raw("index", "test-city", raw)
            self.assertTrue(created)
            self.assertEqual(digest, sha256_bytes(raw))
            self.assertEqual(collector._store_raw("index", "test-city", raw), (digest, relative, False))
            path = Path(temp_dir) / relative
            path.write_bytes(b"corrupt")
            with self.assertRaises(ObjectCorruptionError):
                collector._store_raw("index", "test-city", raw)

    def test_resume_reconstructs_verified_objects_from_append_only_ledger(self):
        with temporary_directory() as temp_dir:
            root = Path(temp_dir)
            collector = self.make_collector(root)
            raw = b'{"city":"test-city","timeseries":[]}'
            digest, relative, _ = collector._store_raw("index", "test-city", raw)
            append_jsonl(
                root / "events.jsonl",
                {
                    "event_type": "request_attempt",
                    "kind": "index",
                    "city": "test-city",
                    "status": "accepted",
                    "raw_object_path": relative,
                    "sha256": digest,
                    "bytes": len(raw),
                },
            )
            append_jsonl(root / "events.jsonl", {"event_type": "cycle_summary", "cycle": 7})
            resumed = self.make_collector(root)
            resumed._read_existing_ledger()
            self.assertEqual(resumed.known_object_sizes, {relative: len(raw)})
            self.assertEqual(resumed.cycle_count, 7)

    def test_resume_finishes_a_prepared_object_after_interruption(self):
        with temporary_directory() as temp_dir:
            root = Path(temp_dir)
            collector = self.make_collector(root)
            payload = {
                "city": "test-city",
                "timeseries": [{"t": 123, "status": "normal", "v": 70.0}],
            }
            raw = json.dumps(payload).encode("utf-8")
            digest, relative, _ = collector._store_raw("index", "test-city", raw)
            summary = validate_payload(payload, "test-city", "index")
            append_jsonl(
                root / "events.jsonl",
                {
                    "event_type": "object_prepare",
                    "transaction_id": "txn-recover",
                    "kind": "index",
                    "city": "test-city",
                    "cycle": 4,
                    "status": "prepared",
                    "response_received_at_utc": "2026-10-29T05:00:00Z",
                    "raw_object_path": relative,
                    "sha256": digest,
                    "bytes": len(raw),
                    "summary": summary,
                },
            )
            resumed = self.make_collector(root)
            resumed._read_existing_ledger()
            records = [
                json.loads(line)
                for line in (root / "events.jsonl").read_text().splitlines()
            ]
            recovered = records[-1]
            self.assertEqual(recovered["status"], "accepted")
            self.assertTrue(recovered["recovered_after_restart"])
            self.assertEqual(recovered["transaction_id"], "txn-recover")
            self.assertEqual(resumed.cycle_count, 4)
            self.assertEqual(resumed.known_object_sizes, {relative: len(raw)})

    def test_resume_records_missing_prepared_object_without_accepting_it(self):
        with temporary_directory() as temp_dir:
            root = Path(temp_dir)
            append_jsonl(
                root / "events.jsonl",
                {
                    "event_type": "object_prepare",
                    "transaction_id": "txn-missing",
                    "kind": "index",
                    "city": "test-city",
                    "cycle": 4,
                    "status": "prepared",
                    "response_received_at_utc": "2026-10-29T05:00:00Z",
                    "raw_object_path": "objects/index/test-city/aa/missing.json",
                    "sha256": "a" * 64,
                    "bytes": 12,
                    "summary": {},
                },
            )
            resumed = self.make_collector(root)
            resumed._read_existing_ledger()
            records = [
                json.loads(line)
                for line in (root / "events.jsonl").read_text().splitlines()
            ]
            self.assertEqual(records[-1]["status"], "missing")
            self.assertEqual(records[-1]["error_class"], "prepared_object_missing")
            self.assertEqual(resumed.known_object_sizes, {})

    def test_resume_quarantines_only_a_torn_final_ledger_record(self):
        with temporary_directory() as temp_dir:
            root = Path(temp_dir)
            ledger = root / "events.jsonl"
            append_jsonl(ledger, {"event_type": "cycle_summary", "cycle": 2})
            with ledger.open("ab") as handle:
                handle.write(b'{"event_type":"partial"')
            resumed = self.make_collector(root)
            resumed._read_existing_ledger()
            records = [json.loads(line) for line in ledger.read_text().splitlines()]
            self.assertEqual(records[0]["cycle"], 2)
            self.assertEqual(records[1]["event_type"], "ledger_recovery")
            quarantine = root / records[1]["quarantined_tail"]
            self.assertEqual(quarantine.read_bytes(), b'{"event_type":"partial"')

    def test_storage_cap_fails_closed(self):
        with temporary_directory() as temp_dir:
            config = small_config()
            config["max_stored_bytes"] = 2
            collector = WeatherIndexCollector(config, "b" * 64, Path(temp_dir))
            with self.assertRaises(CollectorError):
                collector._store_raw("index", "test-city", b"larger than cap")

    def test_second_collector_cannot_acquire_live_lock(self):
        with temporary_directory() as temp_dir:
            lock_path = Path(temp_dir) / ".collector.lock"
            with CollectorLock(lock_path):
                with self.assertRaises(CollectorError):
                    CollectorLock(lock_path).__enter__()

    def test_retryable_request_failure_is_ledgered_before_success(self):
        class FakeResponse:
            status = 200
            headers = {"Content-Type": "application/json"}

            def __init__(self, body):
                self.body = body

            def __enter__(self):
                return self

            def __exit__(self, *_):
                return None

            def read(self, _limit):
                return self.body

        payload = {
            "city": "test-city",
            "units": "fahrenheit",
            "config_version": "test-v1",
            "timeseries": [{"t": 123, "status": "normal", "v": 70.0}],
        }
        responses = deque(
            [
                urllib.error.URLError("temporary network issue"),
                FakeResponse(json.dumps(payload).encode("utf-8")),
            ]
        )

        def fake_opener(*_args, **_kwargs):
            response = responses.popleft()
            if isinstance(response, BaseException):
                raise response
            return response

        with temporary_directory() as temp_dir:
            config = small_config()
            config["retry_attempts"] = 2
            config["retry_backoff_seconds"] = [0]
            collector = WeatherIndexCollector(
                config,
                "c" * 64,
                Path(temp_dir),
                opener=fake_opener,
                sleeper=lambda _seconds: None,
            )
            event = collector._attempt("test-city", "index", cycle=1)
            ledger = [
                json.loads(line)
                for line in (Path(temp_dir) / "events.jsonl").read_text().splitlines()
            ]
        self.assertEqual(event["status"], "accepted", event)
        request_events = [
            record for record in ledger if record["event_type"] == "request_attempt"
        ]
        self.assertEqual(
            [record["status"] for record in request_events], ["retryable", "accepted"]
        )
        self.assertEqual(request_events[-1]["summary"]["point_count"], 1)


if __name__ == "__main__":
    unittest.main()
