from __future__ import annotations

import math

import pytest

from scripts.research.audit_goes18_dsr_center_mapping_from_receipt_v1 import (
    GeometryAuditError,
    _make_forward_projection,
    axis_from_packed_index,
)


def test_packed_axis_reconstruction_uses_scale_and_offset() -> None:
    values = axis_from_packed_index(4, 0.25, -0.5)
    assert values.tolist() == [-0.5, -0.25, 0.0, 0.25]


@pytest.mark.parametrize("size,scale,offset", [(0, 1.0, 0.0), (2, math.inf, 0.0), (2, 1.0, math.nan)])
def test_invalid_packed_axis_metadata_fails_closed(size: int, scale: float, offset: float) -> None:
    with pytest.raises(GeometryAuditError):
        axis_from_packed_index(size, scale, offset)


def test_forward_projection_places_geostationary_subpoint_at_origin() -> None:
    height, forward = _make_forward_projection(
        {
            "perspective_point_height": 35_786_023.0,
            "longitude_of_projection_origin": -137.0,
            "sweep_angle_axis": "x",
            "semi_major_axis": 6_378_137.0,
            "semi_minor_axis": 6_356_752.31414,
        }
    )
    x, y = forward.transform(-137.0, 0.0)
    assert height > 0
    assert x == pytest.approx(0.0, abs=1e-6)
    assert y == pytest.approx(0.0, abs=1e-6)
