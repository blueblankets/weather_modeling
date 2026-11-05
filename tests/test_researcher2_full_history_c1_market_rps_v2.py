import unittest
import numpy as np
from scripts.research.evaluate_researcher2_full_history_c1_market_rps_v2 import (
    arm_probs, bracket_probs, rps,
)

class FullHistoryMarketRpsTests(unittest.TestCase):
    def setUp(self):
        self.row = {
            "contract_strike_types": "less|between|between|between|between|greater",
            "contract_floor_strikes": "None|65|70|75|80|84",
            "contract_cap_strikes": "65|69|74|79|84|None",
        }

    def test_d011_probability_vector_is_normalized(self):
        p = bracket_probs(74.5, 3.0, self.row)
        self.assertEqual(len(p), 6)
        self.assertTrue(np.all(np.asarray(p) >= 0))
        self.assertAlmostEqual(sum(p), 1.0, places=10)

    def test_inclusive_bracket_mapping(self):
        p = bracket_probs(74.5, 3.0, self.row)
        s = lambda k: 1 / (1 + np.exp(-((74.5 - k) / 3.0)))
        self.assertAlmostEqual(p[0], 1 - s(65))
        self.assertAlmostEqual(p[1], s(65) - s(70))
        self.assertAlmostEqual(p[5], s(85))

    def test_unmatched_arm_uses_exact_c1_fallback(self):
        row = dict(self.row, full_location_f=np.nan, full_scale_f=np.nan,
                   short_location_f=np.nan, short_scale_f=np.nan)
        fallback = [0.03, 0.12, 0.25, 0.30, 0.20, 0.10]
        self.assertEqual(arm_probs(row, "full", fallback), fallback)
        self.assertEqual(arm_probs(row, "short", fallback), fallback)

    def test_rps_zero_for_certain_winner(self):
        self.assertEqual(rps([0, 0, 1, 0, 0, 0], 2), 0.0)

    def test_rps_rejects_out_of_range_winner(self):
        with self.assertRaises(ValueError):
            rps([1/6] * 6, 6)

if __name__ == "__main__":
    unittest.main()
