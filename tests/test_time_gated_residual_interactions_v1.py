"""Meaningful checks on the frozen clock/residual transformation."""
import importlib.util
import pathlib
import unittest

import numpy as np


PATH = pathlib.Path(__file__).resolve().parents[1]/"scripts/research/score_time_gated_residual_interactions_v1.py"
SPEC = importlib.util.spec_from_file_location("hour_interactions", PATH)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class TimeGateTests(unittest.TestCase):
    def test_start_and_end_of_local_decision_grid(self):
        data = np.zeros((2,29), dtype=float)
        for i, hour in enumerate((5,19)):
            angle = 2*np.pi*hour/24
            data[i,15], data[i,16] = np.sin(angle), np.cos(angle)
        data[:,25:29] = [2.,-4.,6.,-8.]
        out = MODULE.add_interactions(data)
        self.assertEqual(out.shape,(2,33))
        np.testing.assert_allclose(out[0,29:],0.,atol=1e-12)
        np.testing.assert_allclose(out[1,29:],[2.,-4.,6.,-8.],atol=1e-12)

    def test_missing_residual_and_future_clock_rejected(self):
        data = np.zeros((1,29), dtype=float)
        a = 2*np.pi*12/24
        data[0,15], data[0,16] = np.sin(a),np.cos(a)
        data[0,25] = np.nan
        out = MODULE.add_interactions(data)
        self.assertTrue(np.isnan(out[0,29]))
        a = 2*np.pi*20/24
        data[0,15], data[0,16] = np.sin(a),np.cos(a)
        with self.assertRaises(ValueError):
            MODULE.add_interactions(data)


if __name__ == "__main__": unittest.main()
