from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/research"))

import collect_hrrr_grib_mirror_retry_v4 as mirror  # noqa: E402


def test_gcs_url_preserves_exact_cycle_and_forecast_lead():
    cycle = datetime(2026, 1, 14, 18, tzinfo=timezone.utc)
    assert mirror.source_url(cycle, 45) == (
        "https://storage.googleapis.com/high-resolution-rapid-refresh/"
        "hrrr.20260114/conus/hrrr.t18z.wrfsfcf45.grib2"
    )


def test_forecast_hours_requires_each_aws_hole_on_gcs(monkeypatch):
    cycle = datetime(2026, 1, 14, 18, tzinfo=timezone.utc)
    config = {
        "source": {"allowed_forecast_lengths": [18, 36, 48]},
        "network": {"request_timeout_seconds": 5},
    }
    monkeypatch.setattr(
        mirror, "_aws_hours", lambda *_: set(range(49)) - {45}
    )
    fetched = []

    def fake_fetch(_config, url):
        fetched.append(url)
        return SimpleNamespace(url=url)

    monkeypatch.setattr(mirror.transport, "fetch_index", fake_fetch)
    assert mirror.forecast_hours(config, cycle) == list(range(1, 49))
    assert fetched == [f"{mirror.source_url(cycle, 45)}.idx"]


def test_collect_lead_uses_gcs_only_after_exact_aws_failure(monkeypatch):
    calls = []

    def fake_from(base, *args):
        calls.append(base)
        if base == mirror.aws.AWS_BASE:
            raise mirror.temp_base.CollectionFailure(
                "source_not_listed", "exact_aws_object_missing"
            )
        return {"forecast_hour": 12, "values": {}, "lineage": []}

    monkeypatch.setattr(mirror, "_collect_lead_from", fake_from)
    result = mirror.collect_lead({}, {}, object(), 12, ["temperature_2m"])
    assert result["forecast_hour"] == 12
    assert calls == [mirror.aws.AWS_BASE, mirror.GCS_BASE]
