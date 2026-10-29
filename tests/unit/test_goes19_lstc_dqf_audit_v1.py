from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "research" / "goes19_lstc_dqf_audit_v1.py"
SPEC = importlib.util.spec_from_file_location("goes19_lstc_dqf_audit", SCRIPT)
audit = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(audit)


class FrozenLstcQualityRuleTests(unittest.TestCase):
    def test_only_high_quality_flag_passes(self):
        self.assertTrue(audit.frozen_quality_passes(30000, 0, 65535, 9200, 61200))
        for dqf in (1, 2, 3):
            with self.subTest(dqf=dqf):
                self.assertFalse(audit.frozen_quality_passes(30000, dqf, 65535, 9200, 61200))

    def test_fill_and_out_of_range_values_fail_even_with_dqf_zero(self):
        self.assertFalse(audit.frozen_quality_passes(65535, 0, 65535, 9200, 61200))
        self.assertFalse(audit.frozen_quality_passes(9199, 0, 65535, 9200, 61200))
        self.assertFalse(audit.frozen_quality_passes(61201, 0, 65535, 9200, 61200))


if __name__ == "__main__":
    unittest.main()
