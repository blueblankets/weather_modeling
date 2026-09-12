import json
from pathlib import Path

import pytest

from scripts.research.finalize_kalshi_calendar_coverage_expansion_v2 import (
    causal_coverage,
    sha256_file,
    verify_normalized_partitions,
)


def test_causal_coverage_uses_evaluable_decision_bucket_denominator():
    totals = {f"causal_6c_age_le_{m}m_buckets": 50 + m for m in (0, 1, 2, 5, 10, 15, 30, 60)}
    result = causal_coverage(
        {
            "settlement_evaluable": {
                "decision_buckets": 200,
                "causal_decision_bucket_totals": totals,
            }
        }
    )
    assert result["le_0m"]["decision_buckets"] == 50
    assert result["le_0m"]["percent"] == pytest.approx(25.0)
    assert result["le_60m"]["percent"] == pytest.approx(55.0)


def test_verify_normalized_partitions_rehashes_actual_bytes(tmp_path):
    partitions = []
    total_rows = 0
    for index in range(19):
        path = tmp_path / f"P{index:02d}.parquet"
        path.write_bytes(f"partition-{index}".encode())
        rows = index + 1
        total_rows += rows
        partitions.append(
            {
                "series_ticker": f"S{index:02d}",
                "normalized_path": str(path),
                "normalized_bytes": path.stat().st_size,
                "normalized_sha256": sha256_file(path),
                "row_count": rows,
            }
        )
    detail = tmp_path / "detail.parquet"
    detail.write_bytes(b"detail")
    manifest = {
        "normalized_partitions": partitions,
        "total_rows": total_rows,
        "decision_bucket_match_detail": {
            "path": str(detail),
            "rows": 123,
            "bytes": detail.stat().st_size,
            "sha256": sha256_file(detail),
        },
    }
    verified = verify_normalized_partitions(manifest)
    assert verified["partition_count"] == 19
    assert verified["total_rows"] == total_rows

    Path(partitions[0]["normalized_path"]).write_bytes(b"tampered")
    with pytest.raises(ValueError, match="normalized bytes|normalized SHA-256"):
        verify_normalized_partitions(manifest)
