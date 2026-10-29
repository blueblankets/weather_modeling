from datetime import date, timedelta
import math

from scripts.research.evaluate_causal_market_prior_exact_minute_v1 import (
    Decision,
    Scored,
    date_blocks,
    fit_lambda,
    linear_pool,
    paired_date_bootstrap,
    rps,
    weighted_mean,
)


def make_row(day: int, station: str = "KATL", market=(0.1,0.2,0.2,0.2,0.2,0.1), c1=(0.2,0.2,0.2,0.2,0.1,0.1), winner=2):
    return Decision(station, date(2026,1,1)+timedelta(days=day), f"t{day}", day, "08:00-10:00", winner, "interior", tuple(market), tuple(c1))


def test_linear_pool_endpoints_and_normalization():
    market=(0.1,0.2,0.2,0.2,0.2,0.1); c1=(0.2,0.2,0.2,0.2,0.1,0.1)
    assert linear_pool(market,c1,0.0)==market
    assert linear_pool(market,c1,1.0)==c1
    middle=linear_pool(market,c1,0.5)
    assert math.isclose(sum(middle),1.0)
    assert math.isclose(middle[0],0.15)


def test_rps_is_zero_for_correct_certain_bracket():
    assert rps((1,0,0,0,0,0),0)==0.0
    assert rps((0,0,0,0,0,1),5)==0.0
    assert rps((1,0,0,0,0,0),5)==1.0


def test_weighting_gives_each_station_equal_weight():
    rows=[(make_row(0,"KATL"),1.0),(make_row(1,"KATL"),1.0),(make_row(0,"KSEA"),3.0)]
    assert weighted_mean(rows)==2.0


def test_forward_date_blocks_cover_sorted_dates_once():
    rows=[make_row(i) for i in range(12)]
    warmup,blocks=date_blocks(rows)
    test_dates=[day for block in blocks for day in block]
    assert len(warmup)==6
    assert len(blocks)==5
    assert test_dates==sorted(set(test_dates))
    assert set(warmup).isdisjoint(test_dates)
    assert set(warmup+test_dates)=={row.event_date for row in rows}


def test_lambda_ties_choose_market_only():
    distribution=(0.1,0.2,0.2,0.2,0.2,0.1)
    rows=[make_row(i,market=distribution,c1=distribution,winner=i%6) for i in range(10)]
    chosen,_=fit_lambda(rows)
    assert chosen==0.0


def test_paired_date_bootstrap_is_seeded_and_paired():
    rows=[]
    for day in range(12):
        for station in ("KATL","KSEA"):
            row=make_row(day,station=station)
            candidate=linear_pool(row.market,row.c1,0.0)
            rows.append(Scored(row,1,0.0,candidate))
    first=paired_date_bootstrap(rows,replicates=200,seed=7)
    second=paired_date_bootstrap(rows,replicates=200,seed=7)
    assert first==second
    assert first["point_difference"]==0.0
    assert first["ci95"]==[0.0,0.0]