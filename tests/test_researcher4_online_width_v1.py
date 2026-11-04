"""Causal selection, missing-history fallback and local clock boundaries."""
import importlib.util
import math
import pathlib
import unittest

import numpy as np

PATH = pathlib.Path(__file__).resolve().parents[1]/"scripts/research/score_researcher4_online_width_v1.py"
SPEC = importlib.util.spec_from_file_location("r4_width",PATH)
MOD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MOD)
CFG = {"scale_multipliers": [0.8,1.0,1.2], "min_global_station_dates": 3,
       "min_station_dates_in_global_pool": 1, "min_station_dates_for_local": 2,
       "station_shrinkage_pseudo_dates": 3, "log_multiplier_quadratic_penalty_f": 0.0}


class WidthTests(unittest.TestCase):
    def test_time_bands_and_grid_rejection(self):
        self.assertEqual([MOD.band(t) for t in ("05:00","09:45","10:00","14:45","15:00","19:00")],[0,0,1,1,2,2])
        for t in ("04:45","19:15","12:07"):
            with self.assertRaises(ValueError): MOD.band(t)

    def test_strict_cutoff_rejects_current_and_future_dates(self):
        # A deliberately corrupted same-day future score must NEVER change
        # selection or diagnostics on the earlier fold.
        prior = [{"station":s,"date":"2026-02-01","band":1,"mean":np.array([1.0,2.0,3.0])}
                 for s in ("KATL","KAUS","KBOS")]
        initial = MOD.choose_multiplier(prior,"KATL",1,"2026-02-02",CFG)
        future = [{"station":s,"date":d,"band":1,"mean":np.array([-9999.0,9999.0,9999.0])}
                  for s in ("KATL","KAUS") for d in ("2026-02-02","2026-03-01")]
        self.assertEqual(MOD.choose_multiplier(prior+future,"KATL",1,"2026-02-02",CFG),initial)

    def test_no_support_uses_baseline(self):
        idx,details = MOD.choose_multiplier([],"KSEA",2,"2026-05-01",CFG)
        self.assertEqual(idx,CFG["scale_multipliers"].index(1.0))
        self.assertEqual(details["multiplier"],1.0)

    def test_logistic_central_ninety_percent_interval(self):
        # The 5th and 95th logistic quantiles are +/-ln(19) times scale.
        # +/-ln(9) instead covers only 80% and must not be labeled 90%.
        edge=1/(1+math.exp(-math.log(19)))
        self.assertAlmostEqual(edge,0.95,places=12)
        self.assertNotAlmostEqual(1/(1+math.exp(-math.log(9))),0.95,places=3)


if __name__ == "__main__":unittest.main()
