from __future__ import annotations

import unittest
from datetime import datetime, timezone

from scripts.research.decode_hrrr_pblh_sample_v1 import (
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
