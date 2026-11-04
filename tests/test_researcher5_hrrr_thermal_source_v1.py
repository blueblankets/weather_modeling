"""No-label issued hourly HRRR heating-rate curve checks before candidate fit."""
from __future__ import annotations

import sys
from datetime import datetime,timedelta,timezone
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts/research"))
import materialize_researcher5_hrrr_thermal_curvature_v1 as src


def dt(h,m=0):return datetime(2026,5,5,h,m,tzinfo=timezone.utc)


def sample():
    return {"cycle":dt(10),"avail":dt(10,45),
            "series":[(dt(10),62.),(dt(11),66.),(dt(12),69.),(dt(13),70.),(dt(14),71.)]}


def test_future_hourly_issued_temperature_increments_strict():
    features,reason,t0,t3=src.simple_forecast_features(sample(),dt(10,45),dt(19))
    assert not reason
    assert features==[4.,3.,1.]
    assert t0==dt(10) and t3==dt(13)


def test_missing_nonhourly_past_or_day_end_must_fallback():
    assert src.simple_forecast_features(sample(),dt(10,45),dt(13))[1]=="missing_3_forward_HRRR_temperature_hours"
    assert src.simple_forecast_features(sample(),dt(9),dt(19))[1]=="missing_model_issued_temperature_at_decision"
    broken=sample()
    broken["series"]=broken["series"][:2]+[(dt(12,30),69.),(dt(13),70.)]
    assert src.simple_forecast_features(broken,dt(10,45),dt(19))[1]=="nonconsecutive_issued_temperature_hour_spacing"
    assert src.simple_forecast_features(None,dt(10),dt(19))[1]=="no_assumed_issued_HRRR_cycle"
