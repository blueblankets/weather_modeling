from __future__ import annotations

import hashlib
import json
import unittest
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.research.watch_rrfs_tmax_index_availability_v1 import (
    observe_index,
    finalize_manifest,
    parse_utc,
    read_ledger,
    write_manifest,
)

UTC = timezone.utc
CYCLE = datetime(2026, 11, 4, 12, tzinfo=UTC)
REPO_ROOT = Path(__file__).resolve().parents[1]
INDEX = (
    "1:0:d=2026110412:TMP:2 m above ground:anl:\n"
    "2:100:d=2026110412:TMAX:2 m above ground:5-6 hour max fcst:\n"
    "3:200:d=2026110412:UGRD:10 m above ground:6 hour fcst:\n"
).encode("utf-8")


class TestRRFSIndexAvailability(unittest.TestCase):
    def test_explicit_utc_is_required(self):
        self.assertEqual(parse_utc("2026-11-04T12:00:00Z"), CYCLE)
        with self.assertRaises(ValueError):
            parse_utc("2026-11-04T12:00:00")

    def test_first_tmax_index_is_saved_and_hash_bound(self):
        with TemporaryDirectory(dir=REPO_ROOT) as temp:
            response = {
                "body": INDEX,
                "http_status": 200,
                "error": None,
                "response_sha256": hashlib.sha256(INDEX).hexdigest(),
                "response_bytes": len(INDEX),
                "headers": {"etag": '"sample"'},
                "request_started_utc": "2026-11-04T12:01:00Z",
                "request_completed_utc": "2026-11-04T12:01:01Z",
                "elapsed_ms": 1000.0,
                "oversize": False,
            }
            row = observe_index(
                response=response,
                cycle=CYCLE,
                lead=6,
                endpoint="nomads",
                url="https://example.invalid/rrfs.grib2",
                snapshot_dir=Path(temp),
            )
            self.assertEqual(row["availability_state"], "target_index_first_observed")
            self.assertEqual(row["target_range_start"], 100)
            self.assertEqual(row["target_range_end"], 199)
            snapshot = Path(temp) / "nomads_f006.idx"
            self.assertEqual(snapshot.read_bytes(), INDEX)
            self.assertEqual(hashlib.sha256(snapshot.read_bytes()).hexdigest(), row["response_sha256"])

    def test_404_is_observed_absence_not_first_public_evidence(self):
        body = b"not found"
        row = observe_index(
            response={
                "body": body,
                "http_status": 404,
                "error": None,
                "response_sha256": hashlib.sha256(body).hexdigest(),
                "response_bytes": len(body),
                "headers": {},
                "request_started_utc": "2026-11-04T11:59:00Z",
                "request_completed_utc": "2026-11-04T11:59:01Z",
                "elapsed_ms": 1000.0,
                "oversize": False,
            },
            cycle=CYCLE,
            lead=6,
            endpoint="nomads",
            url="https://example.invalid/rrfs.grib2",
            snapshot_dir=Path("."),
        )
        self.assertEqual(row["availability_state"], "not_found_at_observation")

    def test_403_is_terminal_and_never_treated_as_absence(self):
        body = b"forbidden"
        row = observe_index(
            response={
                "body": body,
                "http_status": 403,
                "error": None,
                "response_sha256": hashlib.sha256(body).hexdigest(),
                "response_bytes": len(body),
                "headers": {},
                "request_started_utc": "2026-11-04T11:59:00Z",
                "request_completed_utc": "2026-11-04T11:59:01Z",
                "elapsed_ms": 1000.0,
                "oversize": False,
            },
            cycle=CYCLE,
            lead=6,
            endpoint="nomads",
            url="https://example.invalid/rrfs.grib2",
            snapshot_dir=Path("."),
        )
        self.assertEqual(row["availability_state"], "access_denied_or_restricted")

    def test_truncated_progress_ledger_fails_closed(self):
        with TemporaryDirectory(dir=REPO_ROOT) as temp:
            ledger = Path(temp) / "availability.jsonl"
            ledger.write_bytes(b'{"record_type":"poll"}')
            with self.assertRaises(RuntimeError):
                read_ledger(ledger)

    def test_final_manifest_is_hash_bound_idempotent_and_immutable(self):
        with TemporaryDirectory(dir=REPO_ROOT) as temp:
            output_dir = Path(temp)
            ledger = output_dir / "availability.jsonl"
            ledger.write_bytes(b'{"record_type":"config"}\n')
            config = {"lead_hours": [6], "endpoints": {"s3": "https://example.invalid/"}}

            path = finalize_manifest(output_dir, ledger, config, [], "window_closed_missing_index")
            ledger_hash = hashlib.sha256(ledger.read_bytes()).hexdigest()
            self.assertEqual(path.name, f"manifest_{ledger_hash}.json")
            self.assertEqual(json.loads(path.read_text("utf-8"))["availability_ledger_sha256"], ledger_hash)
            original = path.read_bytes()

            write_manifest(path, json.loads(original.decode("utf-8")))
            self.assertEqual(path.read_bytes(), original)
            with self.assertRaises(RuntimeError):
                write_manifest(path, {"different": True})
            self.assertEqual(path.read_bytes(), original)


if __name__ == "__main__":
    unittest.main()
