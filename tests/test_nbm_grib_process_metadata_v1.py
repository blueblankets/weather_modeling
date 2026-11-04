import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "research"))
from audit_nbm_grib_process_metadata_v1 import PROCESS_KEYS, compare_metadata


class GribProcessMetadataTests(unittest.TestCase):
    def test_same_standard_process_fields_do_not_prove_version_or_contributors(self):
        sample = {key: "same" for key in PROCESS_KEYS}
        sample["localUsePresent"] = 0
        result = compare_metadata(sample, dict(sample))
        self.assertTrue(result["identical_checked_process_metadata"])
        self.assertFalse(result["process_id_is_version_or_contributor_proof"])
        self.assertEqual(result["local_grib_section2_state_pre"], "absent")
        self.assertEqual(result["local_grib_section2_state_post"], "absent")

    def test_process_difference_is_retained(self):
        pre = {key: "same" for key in PROCESS_KEYS}
        post = dict(pre)
        pre["generatingProcessIdentifier"] = 104
        post["generatingProcessIdentifier"] = 105
        result = compare_metadata(pre, post)
        self.assertFalse(result["identical_checked_process_metadata"])
        self.assertEqual(result["differences"]["generatingProcessIdentifier"], {
            "pre_transition": 104,
            "post_scheduled_transition": 105,
        })

    def test_missing_local_use_field_is_reported_as_unknown(self):
        pre = {key: "same" for key in PROCESS_KEYS if key != "localUsePresent"}
        post = dict(pre)
        result = compare_metadata(pre, post)
        self.assertEqual(result["local_grib_section2_state_pre"], "unknown")
        self.assertEqual(result["local_grib_section2_state_post"], "unknown")


if __name__ == "__main__":
    unittest.main()
