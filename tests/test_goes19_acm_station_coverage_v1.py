from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import numpy as np

from scripts.research.audit_goes19_acm_station_coverage_v1 import (
    CoverageAuditError,
    accepted_records,
    audit_capture,
    quality_counts,
    window_bounds,
)


class StationCoverageAuditTests(unittest.TestCase):
    def test_quality_counts_require_good_dqf_valid_acm_and_nonfill_probability(self) -> None:
        acm = np.array([[0, 1], [2, 255]], dtype=np.uint8)
        probability = np.array([[0, 32768], [65534, 65535]], dtype=np.uint16)
        dqf = np.array([[0, 0], [6, 0]], dtype=np.uint8)

        result = quality_counts(acm, probability, dqf, probability_scale=1.0 / 65535.0)

        self.assertEqual(result["expected_pixels"], 4)
        self.assertEqual(result["dqf_good_pixels"], 3)
        self.assertEqual(result["acm_valid_pixels"], 3)
        self.assertEqual(result["cloud_probability_nonfill_pixels"], 3)
        self.assertEqual(result["joint_good_pixels"], 2)
        self.assertEqual(result["acm_class_counts_among_joint_good"], {"0": 1, "1": 1, "2": 0, "3": 0})
        self.assertEqual(result["dqf_value_counts"], {"0": 3, "6": 1})
        self.assertAlmostEqual(result["cloud_probability_mean"], 0.25, places=3)
        self.assertGreaterEqual(result["cloud_probability_min"], 0.0)
        self.assertLessEqual(result["cloud_probability_max"], 1.0)

    def test_quality_counts_reject_different_crop_shapes(self) -> None:
        with self.assertRaisesRegex(CoverageAuditError, "station_crop_shapes_differ"):
            quality_counts(np.zeros((2, 2)), np.zeros((2, 1)), np.zeros((2, 2)))

    def test_centered_window_is_five_pixels_and_half_open(self) -> None:
        self.assertEqual(window_bounds(260, 1500), (258, 263))

    def test_larger_odd_windows_have_expected_bounds(self) -> None:
        self.assertEqual(window_bounds(260, 1500, radius=5), (255, 266))
        self.assertEqual(window_bounds(260, 1500, radius=10), (250, 271))

    def test_window_fails_closed_at_grid_edge(self) -> None:
        with self.assertRaisesRegex(CoverageAuditError, "station_window_outside_source_grid"):
            window_bounds(1, 100)

    def test_multiscale_audit_rejects_even_widths(self) -> None:
        with self.assertRaisesRegex(CoverageAuditError, "window_sizes_must_be_positive_odd_integers"):
            audit_capture(Path("missing"), Path("missing"), (5, 6))

    def test_accepted_records_ignore_unterminated_concurrent_tail(self) -> None:
        accepted = {
            "event_type": "accepted",
            "status": "accepted",
            "source_key": "key-a",
            "sha256": "a" * 64,
            "size_bytes": 10,
            "scan_start_utc": "2026-10-29T00:00:00Z",
        }
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as directory:
            path = Path(directory) / "ledger.jsonl"
            path.write_text(json.dumps(accepted) + "\n{" , encoding="utf-8")

            records, ignored_tail = accepted_records(path)

        self.assertTrue(ignored_tail)
        self.assertEqual([record["source_key"] for record in records], ["key-a"])

    def test_conflicting_duplicate_source_identity_fails(self) -> None:
        first = {
            "event_type": "accepted",
            "status": "accepted",
            "source_key": "key-a",
            "sha256": "a" * 64,
            "size_bytes": 10,
            "scan_start_utc": "2026-10-29T00:00:00Z",
        }
        second = {**first, "sha256": "b" * 64}
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as directory:
            path = Path(directory) / "ledger.jsonl"
            path.write_text("\n".join(json.dumps(item) for item in (first, second)) + "\n", encoding="utf-8")

            with self.assertRaisesRegex(CoverageAuditError, "conflicting_accepted_source_identity"):
                accepted_records(path)


if __name__ == "__main__":
    unittest.main()
