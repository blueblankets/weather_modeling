import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "research"))
from audit_nbm_qmd_target_overlap_v1 import (  # noqa: E402
    build_audit,
    interval_relationship,
    parse_utc,
)


class NbmQmdTargetOverlapAuditTests(unittest.TestCase):
    def test_fixed_lst_station_overlap_matrix(self):
        result = build_audit(ROOT)
        expected = {
            "KATL": (17, 7, 0, 1), "KBOS": (17, 7, 0, 1),
            "KAUS": (18, 6, 0, 0), "KMSY": (18, 6, 0, 0),
            "KDEN": (18, 5, 1, 0), "KPHX": (18, 5, 1, 0),
            "KLAX": (18, 4, 2, 0), "KSEA": (18, 4, 2, 0),
        }
        for station, values in expected.items():
            row = result["station_windows"][station]
            observed = (
                row["nominal_overlap_hours"],
                row["nominal_target_uncovered_before_source_hours"],
                row["nominal_target_uncovered_after_source_hours"],
                row["nominal_source_overhang_after_target_hours"],
            )
            self.assertEqual(observed, values, station)
            self.assertFalse(row["full_target_interval_covered"])
            self.assertFalse(row["exact_target_interval_match"])
        self.assertFalse(result["forecast_grid_values_read"])
        self.assertFalse(result["targets_or_labels_read"])
        self.assertFalse(result["market_data_or_quotes_read"])
        self.assertFalse(result["predictions_or_scores_produced"])

    def test_pinned_message_pdt410_timing_header_only(self):
        result = build_audit(ROOT)
        header = result["qmd_message_identity"]["pdt410_metadata"]
        self.assertEqual(header["product_definition_template_number"], 10)
        self.assertEqual(header["percentile_value"], 50)
        self.assertEqual(header["reference_time_utc"], "2026-10-28T12:00:00Z")
        self.assertEqual(header["forecast_time_value"], 0)
        self.assertEqual(header["interval_start_utc"], "2026-10-28T12:00:00Z")
        self.assertEqual(header["interval_end_utc"], "2026-10-29T06:00:00Z")
        self.assertEqual(header["number_of_time_ranges"], 1)
        self.assertEqual(header["statistical_processing_code"], 2)
        self.assertEqual(header["statistical_processing"], "maximum")
        self.assertEqual(header["time_range_length"], 18)
        self.assertEqual(header["time_increment"], 0)
        self.assertTrue(header["continuous_or_near_continuous_statistic"])
        self.assertFalse(header["section5_data_representation_read"])
        self.assertFalse(header["section7_forecast_values_read"])

    def test_adjacent_half_open_intervals_do_not_overlap(self):
        start = datetime(2026, 10, 28, 5, tzinfo=timezone.utc)
        end = datetime(2026, 10, 29, 5, tzinfo=timezone.utc)
        result = interval_relationship(start, end, end, end.replace(day=30))
        self.assertEqual(result["nominal_overlap_hours"], 0)
        self.assertEqual(result["nominal_target_uncovered_before_source_hours"], 24)

    def test_utc_parser_rejects_naive_timestamp(self):
        self.assertEqual(parse_utc("2026-10-28T12:00:00Z").hour, 12)
        with self.assertRaises(ValueError):
            parse_utc("2026-10-28T12:00:00")

if __name__ == "__main__":
    unittest.main()
