import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "research"))
from audit_nbm_qmd_quantile_index_v1 import EXPECTED_PERCENTILES, build_audit, inspect_index  # noqa: E402


class NbmQmdQuantileIndexAuditTests(unittest.TestCase):
    def test_exact_field_filter_and_message_classification(self):
        text = "\n".join([
            "1:100:d=2026102812:TMP:2 m above ground:0-18 hour max fcst:50% level",
            "2:200:d=2026102812:TMP:2 m above ground:0-18 hour max fcst:prob <255.372:prob fcst 255/255",
            "3:300:d=2026102812:TMP:2 m above ground:0-12 hour max fcst:50% level",
            "4:400:d=2026102812:TMP:2 m above ground:18 hour fcst:50% level",
        ])
        result = inspect_index(text)
        self.assertEqual(result["quantile_percentile_levels"], [50])
        self.assertEqual(result["threshold_probability_message_count"], 1)
        self.assertEqual(result["matching_message_count"], 2)

    def test_pinned_pretransition_qmd_index_has_complete_ladder(self):
        result = build_audit(ROOT)
        self.assertEqual(result["quantile_percentile_levels"], EXPECTED_PERCENTILES)
        self.assertEqual(result["quantile_level_count"], 21)
        self.assertEqual(result["threshold_probability_message_count"], 8)
        self.assertTrue(result["expected_0_to_100_by_5_ladder"])
        self.assertFalse(result["forecast_grid_values_read"])
        self.assertFalse(result["transition_lineage_established"])
        self.assertFalse(result["full_fixed_lst_24_hour_target_covered"])


if __name__ == "__main__":
    unittest.main()
