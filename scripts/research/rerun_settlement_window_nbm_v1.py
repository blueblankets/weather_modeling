"""Rerun retained NBM source selection with fixed-LST valid-hour membership.

The original policy and source certificates remain immutable. This derived
schedule keeps original decisions and cycles; absent displaced hours fail closed.
"""
from __future__ import annotations

import copy
import json
import sys
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.research import evaluate_nbm_native_feature as nbm  # noqa: E402
from scripts.research import settlement_window as window  # noqa: E402
from scripts.research.rebuild_settlement_window_panels_v1 import write_json  # noqa: E402

PARENT = ROOT.parent
REPORT = ROOT / 'reports/research/intraday_settlement_window_alignment_v1/nbm_corrected'
SOURCE = PARENT / 'data/external/google_cloud/kalshi-weather-research-noaa-native-20260712/nbm-native-feature-v1/attempts/20260730T072608Z-nbm-native-feature-v1-1/results'


def run():
    policy_path = ROOT / 'configs/nbm_native_feature_v1.json'
    policy = json.loads(policy_path.read_bytes())
    schedule, locks = nbm.verify_policy(policy, policy_path)
    forecasts, forecast_hashes = nbm.load_forecasts(SOURCE/'data/nbm-native-feature-v1.merged.jsonl', SOURCE/'data/comparators')
    targets, target_hashes = nbm.load_targets(SOURCE/'data/ncei-lcd/ncei_lcd_daily_max_targets.jsonl')
    nbm.validate_input_lineage(forecasts, targets, policy=policy, policy_path=policy_path)
    recheck = PARENT / 'reports/research/nbm_native_feature_identity_repair_v1/source-recheck-manifest.rebound.json'
    recheck_sha = nbm.validate_source_recheck_manifest(recheck, policy_path=policy_path, forecast_hashes=forecast_hashes)
    corrected = copy.deepcopy(schedule)
    changed_slots = 0
    for original, row in zip(schedule, corrected, strict=True):
        cfg = {'station': row['station'], 'timezone': nbm.FROZEN_STATIONS[row['station']]['timezone'],
               'settlement_window': {'rules_path': 'configs/intraday_settlement_window_rules_v1.json',
                   'rules_sha256': '0d009c36e645d915f0e9e9d96787b138c36f7ec7f1108d39e5cdc66120e056bb'}}
        start, end = window.settlement_day_bounds(row['target_date'], cfg)
        hours = [nbm.iso_utc(start+timedelta(hours=h)) for h in range(24)]
        for model in nbm.MODELS:
            changed_slots += int(original['models'][model]['expected_valid_times_utc'] != hours)
            row['models'][model]['expected_valid_times_utc'] = hours
            assert row['models'][model]['cycle_utc'] == original['models'][model]['cycle_utc']
        assert row['decision_time_utc'] == original['decision_time_utc']
    REPORT.mkdir(parents=True, exist_ok=True)
    write_json(REPORT/'CORRECTED_SCHEDULE.json', corrected)
    paired, exclusions, audit = nbm.assemble_rows(corrected, forecasts, targets, policy)
    # The existing sampler collected only civil-day hours. Missing new hours
    # must not be replaced. If any DST trajectory is complete, the separate
    # label-availability clock also needs a versioned implementation.
    for row in paired.to_dict('records'):
        cfg = {'station': row['station'], 'timezone': nbm.FROZEN_STATIONS[row['station']]['timezone'],
               'settlement_window': {'rules_path': 'configs/intraday_settlement_window_rules_v1.json',
                   'rules_sha256': '0d009c36e645d915f0e9e9d96787b138c36f7ec7f1108d39e5cdc66120e056bb'}}
        assert window.settlement_day_bounds(row['target_date'], cfg)[1] == nbm.target_day_end_utc(row['target_date'], cfg['timezone']), 'retained DST rows require corrected label clock before scoring'
    ridge, ridge_audit = nbm.walk_forward_ridge(paired)
    fixed_score = nbm.score_fixed_screen(paired, audit)
    ridge_score = nbm.score_rolling_ridge(ridge, audit, ridge_audit)
    paired.to_csv(REPORT/'paired_rows.csv', index=False, lineterminator='\n')
    exclusions.to_csv(REPORT/'exclusions.csv', index=False, lineterminator='\n')
    ridge.to_csv(REPORT/'rolling_ridge_rows.csv', index=False, lineterminator='\n')
    result = {'verdict': 'NO_GO_CORRECTED_SETTLEMENT_WINDOW_SOURCE_COVERAGE',
        'claim_scope': 'supersedes civil-window result; no newly confirmed feature gain',
        'changed_station_date_model_windows': changed_slots, 'audit': audit, 'ridge_audit': ridge_audit,
        'fixed_screen': fixed_score, 'rolling_ridge_screen': ridge_score,
        'causal_cycle_selection_changed': False, 'raw_sources_recollected': False,
        'input_hashes': {**forecast_hashes, **target_hashes, str(recheck): recheck_sha}, 'original_lock_hashes': locks,
        'rerun_program_sha256': nbm.file_sha256(Path(__file__)),
        'outputs_sha256': {p.name: nbm.file_sha256(p) for p in REPORT.iterdir() if p.is_file()}}
    write_json(REPORT/'summary.json', result)
    print(json.dumps({'verdict': result['verdict'], 'complete_dates': audit['complete_dates'], 'ridge_rows': len(ridge)}))


if __name__ == '__main__':
    run()
