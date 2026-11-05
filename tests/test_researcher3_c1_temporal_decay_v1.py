import sys
from datetime import datetime, timezone
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "research"))
import score_researcher3_c1_temporal_decay_v1 as experiment


class RecencyWeightTests(unittest.TestCase):
    def test_recent_date_gets_twice_old_date_weight_at_one_half_life(self):
        dates = ["2025-01-01", "2025-01-01", "2025-12-31"]
        available = ["2025-01-01T00:00:00Z", "2025-01-01T00:00:00Z", "2025-12-31T00:00:00Z"]
        cutoff = datetime(2026, 1, 1, tzinfo=timezone.utc)
        weights = experiment.recency_weights(dates, available, cutoff, 365.0)
        masses = {}
        for date, weight in zip(dates, weights):
            masses[date] = masses.get(date, 0.0) + float(weight)
        self.assertAlmostEqual(sum(masses.values()), 2.0, places=12)
        self.assertAlmostEqual(masses["2025-12-31"] / masses["2025-01-01"], 2.0, delta=0.01)

    def test_rejects_labels_after_fit_cutoff(self):
        with self.assertRaises(ValueError):
            experiment.recency_weights(
                ["2025-01-02"], ["2025-01-03T00:00:00Z"],
                datetime(2025, 1, 2, tzinfo=timezone.utc), 365.0
            )

    def test_equal_date_rows_have_equal_weights_and_total_mass_is_normalized(self):
        dates = ["2025-12-31", "2025-12-31", "2025-12-31", "2025-12-30"]
        available = ["2025-12-31T00:00:00Z"] * 3 + ["2025-12-30T00:00:00Z"]
        cutoff = datetime(2026, 1, 1, tzinfo=timezone.utc)
        weights = experiment.recency_weights(dates, available, cutoff, 365.0)
        self.assertAlmostEqual(float(weights.sum()), 2.0, places=12)
        self.assertAlmostEqual(float(weights[0]), float(weights[1]), places=12)
        self.assertAlmostEqual(float(weights[1]), float(weights[2]), places=12)
        self.assertGreater(float(weights[:3].sum()), float(weights[3]))


if __name__ == "__main__":
    unittest.main()