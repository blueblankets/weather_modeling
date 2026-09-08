"""Settlement-date boundary and threshold-materialization regression checks."""
import json
from datetime import datetime, timedelta, timezone

import pytest

from scripts.research import audit_intraday_settlement_window_alignment_v1 as audit
from scripts.research import settlement_window as window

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


def test_production_full_run_displaced_final_hour_and_current_invariants():
    import copy

    panel = audit.panel
    decision = datetime(2026, 5, 18, 9, tzinfo=timezone.utc)
    cycle = '2026-05-18T00:00:00Z'
    cycle_dt = decision.replace(hour=0)
    cfg = {'station': 'KBOS', 'timezone': 'America/New_York',
           'station_latitude': 42, 'station_longitude': -71,
           'max_staleness_hours': dict.fromkeys(['asos', *panel.MODEL_VARIABLES], 24)}
    fixed = copy.deepcopy(cfg)
    fixed['settlement_window'] = {'rules_path': str(audit.RULES), 'rules_sha256': audit.digest(audit.RULES)}
    index, times, names = {}, {}, {}
    for model, variables in panel.MODEL_VARIABLES.items():
        values = {}
        for var in variables:
            members = ['c00', 'p01'] if model == 'gefs' else ['']
            values[var] = {m: [(decision, 60), (decision.replace(hour=18), 70),
                (decision+timedelta(hours=19), 90), (decision+timedelta(hours=20), 100)] for m in members}
        index[model] = {cycle: {'cycle_dt': cycle_dt, 'available_at_utc': cycle_dt+timedelta(hours=1), 'grid_identity': 'g', 'vars': values}}
        # A newer but unavailable run must remain excluded under either window.
        late_cycle = '2026-05-18T06:00:00Z'
        index[model][late_cycle] = {**index[model][cycle], 'cycle_dt': cycle_dt+timedelta(hours=6), 'available_at_utc': decision+timedelta(minutes=1)}
        times[model] = [cycle_dt, cycle_dt+timedelta(hours=6)]
        names[model] = [cycle, late_cycle]
    obs = []
    for t, v in [(decision.replace(hour=4, minute=24), 80), (decision-timedelta(minutes=10), 60)]:
        obs.append({'_observed': t, '_available': t, '_value': v,
            'observation_time_utc': t.isoformat(), 'assumed_available_at_utc': t.isoformat(),
            'source_product': 'page2', 'source_artifact_sha256': 'x', 'causal_availability_certified': 'false'})
    label = {'settlement_max_temp_f': '75', 'label_available_at_utc': '2026-05-20T00:00:00Z',
             'authoritative_for_kalshi': 'false', 'proxy_reason': 'proxy', 'settlement_source': 'ACIS'}
    old = [panel.compute_panel_row(cfg, '2026-05-18', decision, t, obs, label, index, times, names) for t in [65, 75, 85]]
    new = [panel.compute_panel_row(fixed, '2026-05-18', decision, t, obs, label, index, times, names) for t in [65, 75, 85]]
    assert len(new) == 3
    for a, b in zip(old, new, strict=True):
        assert a['max_temp_so_far_f'] == 80 and b['max_temp_so_far_f'] == 60
        for field in ['hrrr_remaining_max_f', 'gfs_remaining_max_f', 'gefs_mean_max_f']:
            assert a[field] == 70 and b[field] == 90
        for field in ['current_temp_f', 'hrrr_obs_error_f', 'gfs_obs_error_f',
                      'current_observation_assumed_available_at_utc', 'decision_time_utc',
                      'label_max_temp_f', 'temp_slope_30m', 'hrrr_supp_dewpoint_f',
                      'hrrr_supp_u_wind_ms', 'hrrr_supp_v_wind_ms', 'hrrr_supp_cloud_pct']:
            assert a[field] == b[field], field
        for model in panel.MODEL_VARIABLES:
            assert a[model+'_selected_cycle_utc'] == b[model+'_selected_cycle_utc'] == cycle
    assert [r['gefs_raw_prob_ge_threshold'] for r in old] == [1, 0, 0]
    assert [r['gefs_raw_prob_ge_threshold'] for r in new] == [1, 1, 1]
    start, end = window.settlement_day_bounds('2026-05-18', fixed)
    assert window.settlement_event_date(start, fixed) == '2026-05-18'
    assert window.settlement_event_date(end, fixed) == '2026-05-19'
