"""Rebind and rerun unchanged V5 protocols on the accepted LST panels."""
from __future__ import annotations

import argparse
import csv
import gzip
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.research import train_intraday_probability_model_v5_operator_residual as v5  # noqa: E402
from scripts.research import validate_intraday_probability_model_v5_operator_residual as vv5  # noqa: E402
from scripts.research import train_intraday_probability_model_v5_conditional_width as width  # noqa: E402
from scripts.research import validate_intraday_probability_model_v5_conditional_width as vwidth  # noqa: E402

REPORT = ROOT / 'reports/research/intraday_settlement_window_alignment_v1'
INDEX = REPORT / 'corrected_panels/INDEX.json'


def save(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(v5.canonical(obj))


def keys(path):
    with gzip.open(path, 'rt', newline='') as f:
        return [(r['station'], r['event_local_date'], r['decision_time_utc']) for r in csv.DictReader(f)]


def config_path(arm):
    return REPORT / 'model_configs' / (arm+'.json')


def prepare(arm, artifact_root):
    original = ROOT / ('configs/intraday_probability_model_v5_'+('operator_residual' if arm == 'location' else 'conditional_width')+'.json')
    cfg = json.loads(original.read_bytes())
    cfg['model_id'] += '_settlement_lst_v1'
    cfg['claim_scope'] = 'retrospective_settlement_window_repair_exposed_dates_no_guaranteed_floor_or_promotion'
    cfg['outputs']['directory'] = (REPORT / ('v5_'+arm)).relative_to(ROOT).as_posix()
    cfg['settlement_repair'] = {'contract_path': (REPORT/'RERUN_CONTRACT.md').relative_to(ROOT).as_posix(),
        'contract_sha256': v5.digest(REPORT/'RERUN_CONTRACT.md'), 'original_config_sha256': v5.digest(original),
        'change': 'parent data bindings and output identifiers only'}
    if arm == 'location':
        index = json.loads(INDEX.read_bytes())
        assert index['verdict'] == 'PASS' and len(index['stations']) == 8
        cfg['training_view_index'] = {'path': INDEX.relative_to(ROOT).as_posix(), 'sha256': v5.digest(INDEX)}
        for station, contract in cfg['stations'].items():
            new = index['stations'][station]['artifacts']
            old_path = ROOT / contract['path']
            if not old_path.is_file():
                old_path = artifact_root / contract['path']
            assert v5.digest(old_path) == contract['sha256']
            assert keys(old_path) == keys(ROOT / new['view']['path']), 'training sample changed'
            contract.update(new['view'])
            for name in ['manifest', 'validation']:
                contract[name+'_path'] = new['view_'+name]['path']
                contract[name+'_sha256'] = new['view_'+name]['sha256']
    else:
        parent_cfg_path = config_path('location')
        pcfg = json.loads(parent_cfg_path.read_bytes())
        directory = ROOT / pcfg['outputs']['directory']
        parent = cfg['parent_v5']
        for name in ['config', 'manifest', 'folds', 'predictions']:
            p = parent_cfg_path if name == 'config' else directory / pcfg['outputs'][name]
            parent[name+'_path'] = p.relative_to(ROOT).as_posix()
            parent[name+'_sha256'] = v5.digest(p)
            if name == 'predictions':
                parent[name+'_bytes'] = p.stat().st_size
    save(config_path(arm), cfg)
    print('Prepared', config_path(arm))


def run(arm):
    p = config_path(arm)
    cfg = json.loads(p.read_bytes())
    output = ROOT / cfg['outputs']['directory']
    if (output / cfg['outputs']['manifest']).exists():
        raise RuntimeError('result already exists; explicitly audit before rerunning')
    manifest = (v5 if arm == 'location' else width).run(cfg, p)
    validation = vv5.validate(cfg, p) if arm == 'location' else vwidth.run(cfg, p)
    save(output / cfg['outputs']['validation'], validation)
    assert validation['verdict'] == 'PASS'
    if arm == 'location':
        old = json.loads((ROOT / 'reports/research/intraday_probability_model_v5_operator_residual/folds.json').read_bytes())
        new = json.loads((output / cfg['outputs']['folds']).read_bytes())
        fields = ['station', 'fold_id', 'train_dates', 'calibration_dates', 'embargo_dates', 'test_dates']
        assert [{k:r[k] for k in fields} for r in old] == [{k:r[k] for k in fields} for r in new], 'fold dates changed'
    print(json.dumps({'arm': arm, 'model_verdict': manifest['verdict'], 'validation': validation['verdict']}))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage', choices=['prepare', 'run'])
    parser.add_argument('arm', choices=['location', 'width'])
    parser.add_argument('--artifact-root', type=Path, default=ROOT.parent)
    args = parser.parse_args()
    prepare(args.arm, args.artifact_root.resolve()) if args.stage == 'prepare' else run(args.arm)
