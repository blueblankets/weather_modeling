from __future__ import annotations

import datetime as dt
import hashlib
import importlib.util
import io
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "research" / "goes19_east_lstc_coverage_v1.py"
SPEC = importlib.util.spec_from_file_location("goes19_coverage", SCRIPT)
goes = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(goes)


class FakeResponse:
    def __init__(self, body: bytes, headers: dict[str, str]):
        self.body = io.BytesIO(body)
        self.headers = headers

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return None

    def read(self, size: int = -1) -> bytes:
        return self.body.read(size)


class Goes19CoverageTests(unittest.TestCase):
    def test_parses_fractional_scan_end(self):
        key = "ABI-L2-LSTC/2026/135/18/OR_ABI-L2-LSTC-M6_G19_s20261351801173_e20261351802347_c20261351805333.nc"
        self.assertEqual(goes.iso(goes.parse_scan_end(key)), "2026-05-15T18:02:34.700Z")

    def test_asof_scan_requires_scan_and_current_listing_time(self):
        decision = goes.utc("2026-05-15T18:20:00Z")
        candidates = [
            {"key": "old", "scan_end_utc": "2026-05-15T17:00:00Z", "last_modified_utc": "2026-05-15T17:01:00Z"},
            {"key": "eligible", "scan_end_utc": "2026-05-15T18:10:00Z", "last_modified_utc": "2026-05-15T18:11:00Z"},
            {"key": "late-listing", "scan_end_utc": "2026-05-15T18:15:00Z", "last_modified_utc": "2026-05-15T18:21:00Z"},
            {"key": "future-scan", "scan_end_utc": "2026-05-15T18:21:00Z", "last_modified_utc": "2026-05-15T18:22:00Z"},
        ]
        self.assertEqual(goes.choose_asof_scan(decision, candidates)["key"], "eligible")

    def test_nearest_air_excludes_unavailable_observation(self):
        scan = goes.utc("2026-05-15T18:10:00Z")
        decision = goes.utc("2026-05-15T18:20:00Z")
        records = [
            (goes.utc("2026-05-15T18:08:00Z"), goes.utc("2026-05-15T18:23:00Z"), 70.0, "assumed", "false"),
            (goes.utc("2026-05-15T18:04:00Z"), goes.utc("2026-05-15T18:19:00Z"), 69.0, "assumed", "false"),
        ]
        chosen = goes.nearest_air(([row[0] for row in records], records), scan, decision)
        self.assertEqual(chosen[2], 69.0)

    def test_coverage_gates_are_applied_per_split(self):
        rows = []
        for split, first_day in (("train", dt.date(2026, 2, 1)), ("test", dt.date(2026, 5, 1))):
            for station_index in range(8):
                station = f"K{station_index:03d}"
                for offset in range(20):
                    rows.append({
                        "station": station,
                        "event_local_date": (first_day + dt.timedelta(days=offset)).isoformat(),
                        "decision_time_utc": f"2026-05-01T{offset:02d}:00:00Z",
                        "split": split,
                        "feature_valid": "1" if station_index < 6 else "0",
                    })
        summary = goes.summarize_coverage(rows)
        self.assertTrue(summary["pass"])
        self.assertEqual(summary["by_split"]["train"]["stations_with_at_least_20_valid_station_dates"], 6)
        self.assertEqual(summary["by_split"]["test"]["valid_row_fraction"], 0.75)
        self.assertEqual(len(summary["by_split"]["train"]["station_date_rows"]), 160)
        self.assertEqual(len(summary["by_split"]["test"]["station_date_rows"]), 160)
        self.assertEqual(summary["by_split"]["test"]["station_date_rows"][0]["total_rows"], 1)

    def test_collector_skips_verified_file_and_repairs_corruption(self):
        body = b"small NetCDF placeholder"
        digest = hashlib.sha256(body).hexdigest()
        item = {"key": "ABI-L2-LSTC/2026/135/18/sample_G19.nc", "size_bytes": len(body), "etag": "frozen-etag"}
        with tempfile.TemporaryDirectory(dir=SCRIPT.parents[2]) as temporary:
            store = Path(temporary)
            ledger = store / "download_ledger.jsonl"
            calls = []

            def opener(_request, timeout):
                self.assertEqual(timeout, 120)
                calls.append(1)
                return FakeResponse(body, {"ETag": '"frozen-etag"', "Content-Length": str(len(body))})

            path = goes.download_one(item, store, ledger, opener=opener)
            self.assertEqual(path.read_bytes(), body)
            self.assertEqual(goes.digest(path), digest)
            goes.download_one(item, store, ledger, opener=opener)
            self.assertEqual(len(calls), 1)
            path.write_bytes(b"corrupt")
            repaired = goes.download_one(item, store, ledger, opener=opener)
            self.assertEqual(repaired.read_bytes(), body)
            self.assertEqual(len(calls), 2)
            states = [event["state"] for event in (goes.json.loads(line) for line in ledger.read_text().splitlines())]
            self.assertIn("integrity_failed_local", states)
            self.assertEqual(goes.latest_verified(ledger)[item["key"]]["sha256"], digest)


if __name__ == "__main__":
    unittest.main()
