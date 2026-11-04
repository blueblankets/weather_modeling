"""Synthetic no-label HRRR-supp future path unit checks."""
from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts/research'))
import materialize_researcher5_hrrr_cloud_moist_v1 as source


def dt(hour):return datetime(2026,4,5,hour,tzinfo=timezone.utc)


def cycle():
    time=[dt(13),dt(14),dt(15)]
    h={"cycle":dt(12),"avail":dt(12)+timedelta(minutes=45),
       "vars":{"temperature_2m":dict(zip(time,[72.,75.,78.]))}}
    s={"cycle":dt(12),"avail":dt(12)+timedelta(minutes=45),
       "vars":{"total_cloud_cover":dict(zip(time,[80.,50.,20.])),
               "dewpoint_2m":dict(zip(time,[60.,60.,58.]))}}
    return h,s


def test_cloud_burnoff_and_moisture_drying_are_signed_future_forecast_only():
    h,s=cycle()
    result,reason,first,last=source.forecast_features(h,s,dt(12),dt(18))
    assert reason=='' and first==dt(13) and last==dt(15)
    assert result==(-60.,-30.,8.)


def test_no_future_observations_cycle_mismatch_and_cloud_quality_fallback():
    h,s=cycle()
    s['cycle']=dt(11)
    assert source.forecast_features(h,s,dt(12),dt(18))[1]=='different_selected_HRRR_supp_cycle'
    s['cycle']=dt(12)
    s['vars']['total_cloud_cover'][dt(14)]=104.
    assert source.forecast_features(h,s,dt(12),dt(18))[1]=='invalid_cloud_cover_0_to_100'
    s['vars']['total_cloud_cover'][dt(14)]=50.
    assert source.forecast_features(h,s,dt(12),dt(14))[1]=='insufficient_issued_common_future_2h_span'
    assert source.forecast_features(h,None,dt(12),dt(18))[1]=='no_available_same_cycle_source'


def test_source_availability_is_strictly_prior_to_decision():
    h,s=cycle()
    opts={'2026-04-05T12:00:00Z':h}
    assert source.select_eligible(opts,dt(12),6) is None
    assert source.select_eligible(opts,dt(13),6) is h
    assert source.select_eligible(opts,dt(19),6) is None
