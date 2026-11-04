from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import scripts.research.audit_goes18_dsr_daylight_preflight_v1 as audit
import scripts.research.collect_goes18_dsr_prospective_v1 as collector


class DaylightPreflightAuditTests(unittest.TestCase):
    def make_key(self, day: int, hour: int, minute: int) -> str:
        year = 2026
        start = datetime(year, 1, 1, tzinfo=timezone.utc) + timedelta(
            days=day - 1, hours=hour, minutes=minute, seconds=21
        )
        end = start + timedelta(minutes=9, seconds=30, milliseconds=800)
        created = end + timedelta(minutes=5, seconds=41, milliseconds=200)

        def digits(value: datetime, tenths: int) -> str:
            return (
                f"{value.year}{value.timetuple().tm_yday:03d}"
                f"{value.hour:02d}{value.minute:02d}{value.second:02d}{tenths}"
            )

        return (
            f"ABI-L2-DSRF/{year}/{start.timetuple().tm_yday:03d}/{start.hour:02d}/"
            f"OR_ABI-L2-DSRF-M6_G18_s{digits(start, 0)}"
            f"_e{digits(end, 8)}_c{digits(created, 3)}.nc"
        )

    def write_fixture(
        self,
        run_dir: Path,
        *,
        complete: bool = True,
        usable_stations: set[str] | None = None,
    ) -> tuple[list[str], list[str]]:
        usable = usable_stations or set(audit.STATIONS)
        strict_keys = [self.make_key(308, 18, 40 + index * 10) for index in range(12)]
        edge_keys = [self.make_key(308, 17, 30 + index * 10) for index in range(3)]
        sample_keys = strict_keys + edge_keys
        run_dir.mkdir(parents=True, exist_ok=True)
        (run_dir / "ledger").mkdir()
        (run_dir / "objects").mkdir()
        start_time = "2026-11-04T02:01:00Z"
        accepted_time = "2026-11-04T02:03:00Z"
        events = [
            {
                "event": "daylight_preflight_started",
                "preflight_id": collector.DAYLIGHT_PREFLIGHT_ID,
                "time_utc": start_time,
                "additional_dsr_range_reserved_byte_cap": collector.DAYLIGHT_PREFLIGHT_CAP_BYTES,
            }
        ]
        if complete:
            events.extend(
                [
                    {
                        "event": "transfer_reserved",
                        "time_utc": accepted_time,
                        "category": "dsr_range_payload",
                        "expected_bytes": 1_000_000,
                    },
                    {
                        "event": "daylight_preflight_sample_complete",
                        "preflight_id": collector.DAYLIGHT_PREFLIGHT_ID,
                        "time_utc": accepted_time,
                        "strict_good_sample_object_keys": strict_keys,
                        "sza_edge_sample_object_keys": edge_keys,
                        "scan_count": 12,
                        "sza_edge_scan_count": 3,
                    },
                ]
            )

        for key in sample_keys:
            scan = collector.parse_object_key(key)
            scan_end = collector.parse_utc(scan["scan_end_utc"])
            listed = scan_end + timedelta(seconds=100)
            retrieved = scan_end + timedelta(seconds=300)
            windows = {}
            for station in audit.STATIONS:
                raw_dsr_value = 100 if station in usable else 65535
                raw_dsr = [[raw_dsr_value for _ in range(5)] for _ in range(5)]
                raw_dqf = [[0 for _ in range(5)] for _ in range(5)]
                windows[station] = {
                    "raw_dsr_5x5": raw_dsr,
                    "raw_dqf_5x5": raw_dqf,
                    "dqf_zero_pixels": 25,
                    "fill_pixels": 0 if station in usable else 25,
                }
            receipt = collector.with_receipt_hash(
                {
                    "schema_version": 1,
                    "experiment_id": "goes18_dsr_prospective_capture_v1",
                    "object_key": key,
                    "scan": scan,
                    "s3_listing": {
                        "first_observed_listing_utc": listed.isoformat().replace("+00:00", "Z"),
                    },
                    "retrieval": {
                        "end_utc": retrieved.isoformat().replace("+00:00", "Z"),
                        "lag_from_scan_end_seconds": 300.0,
                    },
                    "source_metadata": {
                        "dsr_attributes": {
                            "_FillValue": 65535,
                            "scale_factor": 1.0,
                            "add_offset": 0.0,
                        }
                    },
                    "station_windows": windows,
                }
            )
            receipt_path = collector.receipt_path_for_key(run_dir, key)
            receipt_path.parent.mkdir(parents=True, exist_ok=True)
            receipt_path.write_text(json.dumps(receipt), encoding="utf-8")
            if complete:
                events.append(
                    {
                        "event": "object_accepted",
                        "object_key": key,
                        "time_utc": accepted_time,
                        "receipt_sha256": receipt["receipt_sha256"],
                    }
                )
        ledger = run_dir / "ledger" / "events_000001.jsonl"
        ledger.write_text(
            "".join(json.dumps(event) + "\n" for event in events),
            encoding="utf-8",
        )
        return strict_keys, edge_keys

    def patch_geometry(self, strict_keys: list[str], edge_keys: list[str]):
        edge_set = set(edge_keys)

        def tier(key, _reference):
            return "sza_edge" if key in edge_set else "strict_good"

        def zenith(at_utc, _latitude, _longitude):
            return 75.0 if at_utc.hour == 17 else 40.0

        return (
            mock.patch.object(audit, "daylight_scan_tier", side_effect=tier),
            mock.patch.object(collector, "solar_zenith_deg", side_effect=zenith),
        )

    def test_complete_source_sample_passes_frozen_quality_and_timing_gate(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            run_dir = Path(temporary) / "run"
            strict_keys, edge_keys = self.write_fixture(run_dir)
            tier_patch, geometry_patch = self.patch_geometry(strict_keys, edge_keys)
            with tier_patch, geometry_patch:
                result = audit.audit_preflight(run_dir)
            self.assertEqual(result["status"], "passed")
            self.assertEqual(result["checks"]["strict_receipts_within_600_seconds"], 12)
            self.assertEqual(result["checks"]["eligible_stations_passing"], 7)
            self.assertEqual(result["checks"]["additional_dsr_range_reserved_bytes"], 1_000_000)
            self.assertEqual(result["station_summary"]["KATL"]["strict_usable_scan_count"], 12)
            self.assertEqual(len(result["sza_edge_scans"]), 3)

    def test_insufficient_eligible_station_coverage_fails_gate(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            run_dir = Path(temporary) / "run"
            strict_keys, edge_keys = self.write_fixture(
                run_dir,
                usable_stations=set(audit.STATIONS) - {"KATL", "KAUS"},
            )
            tier_patch, geometry_patch = self.patch_geometry(strict_keys, edge_keys)
            with tier_patch, geometry_patch:
                result = audit.audit_preflight(run_dir)
            self.assertEqual(result["status"], "failed")
            self.assertFalse(result["checks"]["eligible_station_coverage"])
            self.assertEqual(result["checks"]["eligible_stations_passing"], 5)

    def test_missing_sample_returns_incomplete_without_qualification(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            run_dir = Path(temporary) / "run"
            self.write_fixture(run_dir, complete=False)
            result = audit.audit_preflight(run_dir)
            self.assertEqual(result["status"], "incomplete")
            self.assertEqual(result["sample_counts"], {"strict_good": 0, "sza_edge": 0})

    def test_modified_receipt_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            run_dir = Path(temporary) / "run"
            strict_keys, edge_keys = self.write_fixture(run_dir)
            first = collector.receipt_path_for_key(run_dir, strict_keys[0])
            receipt = json.loads(first.read_text(encoding="utf-8"))
            receipt["station_windows"]["KATL"]["raw_dsr_5x5"][0][0] = 200
            first.write_text(json.dumps(receipt), encoding="utf-8")
            tier_patch, geometry_patch = self.patch_geometry(strict_keys, edge_keys)
            with tier_patch, geometry_patch:
                with self.assertRaisesRegex(audit.AuditError, "integrity hash failed"):
                    audit.audit_preflight(run_dir)


if __name__ == "__main__":
    unittest.main()
