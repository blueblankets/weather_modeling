from __future__ import annotations

import unittest

import numpy as np

from scripts.research.audit_goes19_station_view_geometry_v1 import (
    ViewGeometryAuditError,
    local_view_zenith_angle_degrees,
)


PROJECTION = {
    "semi_major_axis": 6378137.0,
    "semi_minor_axis": 6356752.31414,
    "perspective_point_height": 35786023.0,
    "longitude_of_projection_origin": -75.0,
}


class StationViewGeometryTests(unittest.TestCase):
    def test_satellite_subpoint_has_zero_view_zenith(self) -> None:
        angle = local_view_zenith_angle_degrees(0.0, -75.0, PROJECTION)
        self.assertTrue(np.isfinite(angle))
        self.assertAlmostEqual(float(angle), 0.0, places=6)

    def test_seattle_station_is_beyond_the_seventy_degree_quantitative_bound(self) -> None:
        angle = local_view_zenith_angle_degrees(47.4502, -122.3088, PROJECTION)
        self.assertGreater(float(angle), 70.0)
        self.assertLess(float(angle), 72.0)

    def test_atlanta_station_is_within_the_quantitative_bound(self) -> None:
        angle = local_view_zenith_angle_degrees(33.6407, -84.4277, PROJECTION)
        self.assertLess(float(angle), 70.0)

    def test_invalid_projection_fails_closed(self) -> None:
        invalid = {**PROJECTION, "perspective_point_height": 0.0}
        with self.assertRaisesRegex(
            ViewGeometryAuditError, "projection_ellipsoid_or_height_invalid"
        ):
            local_view_zenith_angle_degrees(0.0, -75.0, invalid)


if __name__ == "__main__":
    unittest.main()
