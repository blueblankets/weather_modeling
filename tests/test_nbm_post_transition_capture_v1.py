import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "research"))
from audit_nbm_post_transition_capture_v1 import (  # noqa: E402
    indexed_p50_range,
    parse_cycle,
    source_urls,
    target_windows,
)


class NbmPostTransitionCaptureTests(unittest.TestCase):
    def setUp(self):
        self.cycle = datetime(2026, 11, 3, 12, tzinfo=timezone.utc)

    def test_source_urls_bind_operational_cycle_and_archive(self):
        urls = source_urls(self.cycle)
        suffix = "blend.20261103/12/qmd/blend.t12z.qmd.f018.co.grib2"
        self.assertTrue(urls["nomads"]["grib"].endswith("/blend/prod/" + suffix))
        self.assertTrue(urls["s3"]["grib"].endswith("/" + suffix))
        self.assertTrue(urls["nomads"]["index"].endswith(".grib2.idx"))
        self.assertEqual(set(urls), {"nomads", "s3"})

    def test_cycle_must_be_utc_synoptic_and_post_transition(self):
        self.assertEqual(parse_cycle("2026-11-03T12:00:00Z"), self.cycle)
        for invalid in (
            "2026-11-03T12:00:00",
            "2026-11-03T13:00:00Z",
            "2026-11-03T06:00:00Z",
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                parse_cycle(invalid)

    def test_exact_p50_range_uses_next_index_offset(self):
        index = b"\n".join([
            b"221:100:d=2026110312:TMP:2 m above ground:0-18 hour max fcst:45% level",
            b"222:200:d=2026110312:TMP:2 m above ground:0-18 hour max fcst:50% level",
            b"223:350:d=2026110312:TMP:2 m above ground:0-18 hour max fcst:55% level",
        ])
        result = indexed_p50_range(index, self.cycle, object_size=1000)
        self.assertEqual(result["message_number"], 222)
        self.assertEqual(result["start_byte"], 200)
        self.assertEqual(result["end_byte_inclusive"], 349)
        self.assertEqual(result["bytes"], 150)

    def test_rejects_wrong_cycle_or_missing_exact_p50(self):
        wrong_cycle = b"1:100:d=2026110318:TMP:2 m above ground:0-18 hour max fcst:50% level"
        with self.assertRaises(ValueError):
            indexed_p50_range(wrong_cycle, self.cycle, object_size=500)
        missing_p50 = b"1:100:d=2026110312:TMP:2 m above ground:0-18 hour max fcst:55% level"
        with self.assertRaises(ValueError):
            indexed_p50_range(missing_p50, self.cycle, object_size=500)

    def test_event_date_overlap_keeps_station_specific_fixed_lst_gaps(self):
        start = datetime(2026, 11, 3, 12, tzinfo=timezone.utc)
        end = datetime(2026, 11, 4, 6, tzinfo=timezone.utc)
        result = target_windows(ROOT, self.cycle, start, end)
        self.assertEqual(result["event_date"], "2026-11-03")
        self.assertEqual(result["station_windows"]["KATL"]["nominal_overlap_hours"], 17.0)
        self.assertEqual(result["station_windows"]["KATL"]["nominal_target_uncovered_before_source_hours"], 7.0)
        self.assertEqual(result["station_windows"]["KATL"]["nominal_source_overhang_after_target_hours"], 1.0)
        self.assertEqual(result["station_windows"]["KSEA"]["nominal_overlap_hours"], 18.0)
        self.assertEqual(result["station_windows"]["KSEA"]["nominal_target_uncovered_after_source_hours"], 2.0)


if __name__ == "__main__":
    unittest.main()
