from __future__ import annotations

import unittest
from datetime import datetime, timezone

from scripts.research.decode_hrrr_pblh_sample_v1 import (
    DATA_ROOT,
    build_capture_sample,
    derive_cycle_and_lead,
    resolve_raw_sample_path,
    validate_grib_metadata,
    validate_station_point,
)


def sample_record() -> dict:
    return {
        "grib_object_url": (
            "https://noaa-hrrr-bdp-pds.s3.amazonaws.com/"
            "hrrr.20180720/conus/hrrr.t03z.wrfsfcf01.grib2"
        ),
        "model_cycle": "03Z",
        "forecast_hour": 1,
        "grib_metadata": {
            "dataDate": 20180720,
            "dataTime": 300,
            "forecastTime": 1,
            "shortName": "blh",
            "name": "Boundary layer height",
            "units": "m",
            "typeOfLevel": "surface",
            "level": 0,
            "stepType": "instant",
            "gridType": "lambert",
            "Ni": 1799,
            "Nj": 1059,
            "numberOfPoints": 1_905_141,
        },
    }


def expected_metadata() -> dict:
    return {
        "shortName": "blh",
        "name": "Boundary layer height",
        "units": "m",
        "typeOfLevel": "surface",
        "level": 0,
        "stepType": "instant",
        "gridType": "lambert",
        "Ni": 1799,
        "Nj": 1059,
        "numberOfPoints": 1_905_141,
        "dataDate": 20180720,
        "dataTime": 300,
        "forecastTime": 1,
        "endStep": 1,
        "validityDate": 20180720,
        "validityTime": 400,
    }


def capture_record() -> dict:
    url = sample_record()["grib_object_url"]
    return {
        "schema_version": 1,
        "status": "accepted",
        "field": "HPBL:surface:1 hour fcst",
        "payload_grib_framing_valid": True,
        "field_url": url,
        "index_url": f"{url}.idx",
        "cycle_utc": "2018-07-20T03:00:00.000Z",
        "valid_time_utc": "2018-07-20T04:00:00.000Z",
        "hpbl_index_line": "134:95906775:d=2018072003:HPBL:surface:1 hour fcst:",
        "range_start": 95_906_775,
        "range_end_inclusive": 98_908_716,
        "range_bytes": 3_001_942,
        "collector_sha256": "a" * 64,
        "index_sha256": "b" * 64,
        "ledger_sha256": "c" * 64,
        "payload_sha256": "d" * 64,
        "run_manifest_sha256": "e" * 64,
        "payload_path_outside_git": str(DATA_ROOT / "live_capture_test" / "hpbl.grib2"),
    }


class HrrrPblhSampleDecoderTests(unittest.TestCase):
    def test_cycle_and_lead_are_bound_to_archive_url(self) -> None:
        cycle, lead = derive_cycle_and_lead(sample_record())
        self.assertEqual(cycle, datetime(2018, 7, 20, 3, tzinfo=timezone.utc))
        self.assertEqual(lead, 1)

    def test_raw_sample_path_cannot_escape_bound_directory(self) -> None:
        sample = sample_record()
        sample["range_path"] = "reports/research/outside.grib2"
        with self.assertRaisesRegex(ValueError, "escapes"):
            resolve_raw_sample_path(sample)

    def test_live_receipt_binds_cycle_lead_and_range(self) -> None:
        sample, payload_path, cycle, valid_time = build_capture_sample(capture_record())
        self.assertEqual(cycle, datetime(2018, 7, 20, 3, tzinfo=timezone.utc))
        self.assertEqual(valid_time, datetime(2018, 7, 20, 4, tzinfo=timezone.utc))
        self.assertEqual(sample["forecast_hour"], 1)
        self.assertEqual(sample["range_bytes"], 3_001_942)
        self.assertEqual(payload_path.parent.name, "live_capture_test")

    def test_live_receipt_valid_time_mismatch_fails_closed(self) -> None:
        receipt = capture_record()
        receipt["valid_time_utc"] = "2018-07-20T05:00:00.000Z"
        with self.assertRaisesRegex(ValueError, "valid time"):
            build_capture_sample(receipt)

    def test_live_receipt_index_line_mismatch_fails_closed(self) -> None:
        receipt = capture_record()
        receipt["hpbl_index_line"] = "134:95906775:d=2018072103:HPBL:surface:1 hour fcst:"
        with self.assertRaisesRegex(ValueError, "index line"):
            build_capture_sample(receipt)

    def test_live_payload_path_cannot_escape_data_directory(self) -> None:
        receipt = capture_record()
        receipt["payload_path_outside_git"] = str(DATA_ROOT.parent / "outside.grib2")
        with self.assertRaisesRegex(ValueError, "escapes"):
            build_capture_sample(receipt)

    def test_cycle_metadata_mismatch_fails_closed(self) -> None:
        actual = expected_metadata()
        actual["dataTime"] = 400
        with self.assertRaisesRegex(ValueError, "dataTime mismatch"):
            validate_grib_metadata(sample_record(), actual)

    def test_wrong_field_identity_fails_closed(self) -> None:
        actual = expected_metadata()
        actual["units"] = "K"
        with self.assertRaisesRegex(ValueError, "units mismatch"):
            validate_grib_metadata(sample_record(), actual)

    def test_station_grid_and_value_reproduce_manifest(self) -> None:
        validate_station_point(
            "KDEN",
            {"grid_lat": 39.84692843, "grid_lon": -104.67983844, "value_m": 31.137482},
            {
                "matches_existing_hrrr_grid_map": True,
                "grid_lat": 39.84692843,
                "grid_lon": -104.67983844,
                "value_m": 31.137482,
            },
            {"grid_lat": 39.846928, "grid_lon": -104.679838},
        )

    def test_station_value_mismatch_fails_closed(self) -> None:
        with self.assertRaisesRegex(ValueError, "value differs"):
            validate_station_point(
                "KDEN",
                {"grid_lat": 39.84692843, "grid_lon": -104.67983844, "value_m": 32.0},
                {
                    "matches_existing_hrrr_grid_map": True,
                    "grid_lat": 39.84692843,
                    "grid_lon": -104.67983844,
                    "value_m": 31.137482,
                },
                {"grid_lat": 39.846928, "grid_lon": -104.679838},
            )


if __name__ == "__main__":
    unittest.main()
