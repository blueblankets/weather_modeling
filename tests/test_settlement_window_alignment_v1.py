"""Settlement-date boundary and threshold-materialization regression checks."""
import json
from datetime import datetime, timedelta, timezone

import pytest

from scripts.research import audit_intraday_settlement_window_alignment_v1 as audit

RULES = json.loads(audit.RULES.read_bytes())['rules']


@pytest.mark.parametrize('day', ['2026-03-08', '2026-07-01', '2026-11-01'])
def test_phoenix_control_and_dst_station_fixed_24_hours(day):
    assert audit.lst_day_bounds(day, RULES['KPHX']) == audit.panel.event_day_bounds(day, 'America/Phoenix')
    start, end = audit.lst_day_bounds(day, RULES['KBOS'])
    assert end - start == timedelta(hours=24)
    assert start.hour == end.hour == 5


def test_kbos_source_date_and_half_open_observation_boundaries():
    rule = RULES['KBOS']
    ts = datetime(2026, 5, 18, 4, 24, tzinfo=timezone.utc)
    assert audit.settlement_date(ts, rule) == '2026-05-17'
    start, end = audit.lst_day_bounds('2026-05-18', rule)
    observations = [
        {'_observed': t, '_available': t, '_value': v,
         'observation_time_utc': t.isoformat()}
        for t, v in [(start-timedelta(minutes=1), 99), (start, 70), (end, 100)]
    ]
    cfg = {'max_staleness_hours': dict.fromkeys(['asos', *audit.panel.MODEL_VARIABLES], 48)}
    rows = [audit.corrected_row(cfg, rule, '2026-05-18', end, threshold,
        observations, {}, {}, {}) for threshold in [65, 75, 85]]
    assert len(rows) == 3
    assert {row['max_temp_so_far_f'] for row in rows} == {70}
    assert [row['deterministic_max_exceeded'] for row in rows] == [1, 0, 0]
    assert len({('KBOS', '2026-05-18', end) for row in rows}) == 1
