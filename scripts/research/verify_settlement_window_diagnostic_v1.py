"""Independent inventory of the resumed diagnostic; does not fit models."""
from __future__ import annotations

import csv
import gzip
import hashlib
import json
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ARTIFACT_ROOT = ROOT.parent
OUT = ROOT / 'reports/research/intraday_settlement_window_alignment_v1'


def sha(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def locate(name):
    path = Path(name)
    if path.is_absolute():
        return path
    return ROOT / path if (ROOT / path).is_file() else ARTIFACT_ROOT / path


def run():
    identities = {}

    def verify(name, expected=None, size=None):
        p = locate(name)
        actual = sha(p)
        if expected is not None:
            assert actual == expected, (name, actual, expected)
        if size is not None:
            assert p.stat().st_size == size, name
        identities[str(p)] = {'bytes': p.stat().st_size, 'sha256': actual}
        return p

    summary = json.loads((OUT / 'summary.json').read_bytes())
    rules = json.loads(verify('configs/intraday_settlement_window_rules_v1.json', summary['rules_sha256']).read_bytes())
    index = json.loads(verify('reports/research/intraday_probability_observation_qc_v1/PANEL_REBUILD_INDEX_V1.json', summary['panel_index_sha256']).read_bytes())
    diagnostic = list(csv.DictReader((OUT / 'changed_rows_diagnostic.csv').open(newline='')))
    keys = {(r['station'], r['event_local_date'], r['decision_time_utc']) for r in diagnostic}
    assert len(keys) == len(diagnostic) == summary['changed_decision_rows']
    assert len({k[:2] for k in keys}) == summary['changed_station_dates']
    assert all(set(r['changed_features'].split('|')) - {'deterministic_max_exceeded', 'gefs_raw_prob_ge_threshold', 'gefs_weighted_prob_ge_threshold'} for r in diagnostic)
    # Every listed changed state has a threshold-invariant change, so all its
    # materialized rows change. This does not prove no other state was missed.
    panel_rows = decisions = changed_materialized = source_lst_rows = 0
    per_station = {}
    kbos = []
    for station, contract in sorted(index['stations'].items()):
        cfg = json.loads(verify(contract['derived_panel_config_path'], contract['derived_panel_config_sha256']).read_bytes())
        for role, source in cfg['inputs'].items():
            verify(source['path'], source['sha256'], source['bytes'])
            if 'manifest_path' in source:
                verify(source['manifest_path'], source['manifest_sha256'])
        for stem in ['manifest', 'validation']:
            verify(contract[stem+'_path'], contract[stem+'_sha256'])
        path = verify(contract['panel_path'], contract['panel_sha256'], contract['panel_bytes'])
        groups = Counter()
        thresholds = {}
        with gzip.open(path, 'rt', newline='') as f:
            for row in csv.DictReader(f):
                key = (station, row['event_local_date'], row['decision_time_utc'])
                groups[key] += 1
                thresholds.setdefault(key, set()).add(float(row['threshold_f']))
                changed_materialized += int(key in keys)
        assert all(n == 3 for n in groups.values())
        assert all(values == set(cfg['materialized_thresholds_f']) for values in thresholds.values())
        panel_rows += sum(groups.values())
        decisions += len(groups)
        zone = timezone(timedelta(minutes=rules['rules'][station]['standard_utc_offset_minutes']))
        with gzip.open(locate(cfg['inputs']['observations']['path']), 'rt', newline='') as f:
            for row in csv.DictReader(f):
                ts = datetime.fromisoformat(row['observation_time_utc'].replace('Z', '+00:00'))
                expected = ts.astimezone(zone).date().isoformat()
                recorded = row.get('local_standard_time', '')
                if recorded:
                    assert recorded[:10] == expected, (station, ts, recorded)
                    source_lst_rows += 1
                if station == 'KBOS' and ts == datetime(2026, 5, 18, 4, 24, tzinfo=timezone.utc):
                    assert expected == '2026-05-17'
                    kbos.append(row)
        station_rows = [r for r in diagnostic if r['station'] == station]
        per_station[station] = {'changed_decisions': len(station_rows), 'changed_dates': len({r['event_local_date'] for r in station_rows})}
        assert len(station_rows) == summary['station_summaries'][station]['changed_decision_rows']
        print(station, 'input identities and diagnostic counts verified', flush=True)
    assert kbos, 'Known KBOS observation not found'
    assert per_station['KPHX']['changed_decisions'] == 0
    assert panel_rows == summary['panel_materialized_rows']
    assert decisions == summary['panel_decision_rows']
    assert changed_materialized == summary['changed_materialized_rows_if_decision_state_is_repeated']
    model = json.loads(locate('configs/intraday_probability_model_v5_conditional_width.json').read_bytes())
    # All parent prediction/payout pins are verified separately from weather sources.
    parent = model['parent_v5']
    verify(parent['predictions_path'], parent['predictions_sha256'], parent['predictions_bytes'])
    v5 = json.loads(locate('configs/intraday_probability_model_v5_operator_residual.json').read_bytes())
    payout = v5['sealed_market_payout_diagnostic']
    verify(payout['data_path'], payout['data_sha256'])
    for name in ['summary.json', 'affected_rows_by_source.csv', 'changed_rows_diagnostic.csv']:
        verify(str(OUT / name))
    result = {'verdict': 'PASS_DIAGNOSTIC_INVENTORY_FULL_REBUILD_STILL_REQUIRED', 'panel_rows': panel_rows, 'decisions': decisions, 'changed_decisions': len(keys), 'changed_materialized_rows': changed_materialized, 'changed_station_dates': len({k[:2] for k in keys}), 'captured_lst_rows_checked': source_lst_rows, 'kbos_displaced_observation': kbos, 'stations': per_station, 'identities': identities, 'limitations': ['Original diagnostic only inspected first threshold: full production rebuild must test all thresholds.', 'Original causal_availability_changed=false was unconditional: production comparison must prove invariant fields.', 'No model evaluation in this stage.']}
    (OUT / 'independent_inventory.json').write_text(json.dumps(result, indent=2, sort_keys=True)+'\n', newline='\n')
    return result


if __name__ == '__main__':
    result = run()
    print(result['verdict'])
