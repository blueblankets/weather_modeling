"""Rebuild only versioned derived panels/views and audit every old/new row."""
from __future__ import annotations

import argparse
import csv
import gzip
import json
import subprocess
import sys
from collections import Counter
from itertools import zip_longest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.research import build_intraday_probability_panel_v2 as panel  # noqa: E402
from scripts.research import validate_intraday_probability_panel_v2 as panel_validator  # noqa: E402
from scripts.research import build_intraday_probability_training_view_v2 as view  # noqa: E402
from scripts.research import validate_intraday_probability_training_view_v2 as view_validator  # noqa: E402
from scripts.research import audit_intraday_settlement_window_alignment_v1 as audit  # noqa: E402
from scripts.research import settlement_window as window  # noqa: E402

REPORT = ROOT / 'reports/research/intraday_settlement_window_alignment_v1'
SURFACE = REPORT / 'corrected_panels'
DATA = ROOT / 'data/processed/intraday_settlement_window_alignment_v1'


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(panel.canonical_json_bytes(value))


def locate(name, artifact_root):
    path = Path(name)
    if path.is_absolute():
        return path
    return ROOT / path if (ROOT / path).is_file() else artifact_root / path


def compare(old_path, new_path, cfg, output):
    counts, time_counts = Counter(), Counter()
    changed_decisions, changed_dates, structural = set(), set(), set()
    materialized = total = 0
    invariant_fields = {'station', 'event_local_date', 'decision_time_utc', 'threshold_f',
        'current_temp_f', 'current_observation_time_utc', 'current_observation_assumed_available_at_utc',
        'current_observation_source_product', 'current_observation_source_artifact_sha256',
        'observation_causal_availability_certified', 'temp_slope_10m', 'temp_slope_30m',
        'temp_slope_60m', 'temp_acceleration_30m', 'hrrr_obs_error_f', 'gfs_obs_error_f',
        'hrrr_supp_dewpoint_f', 'hrrr_supp_u_wind_ms', 'hrrr_supp_v_wind_ms', 'hrrr_supp_cloud_pct',
        'label_max_temp_f', 'label_available_at_utc', 'label_available_by_decision',
        'label_authoritative_for_kalshi', 'y_ge_threshold'}
    invariant_fields.update(f'{model}_{suffix}' for model in panel.MODEL_VARIABLES
                            for suffix in ['selected_cycle_utc', 'selected_grid_identity_sha256'])
    with gzip.open(old_path, 'rt', newline='') as a, gzip.open(new_path, 'rt', newline='') as b, gzip.open(output, 'wt', newline='') as out:
        ar, br = csv.DictReader(a), csv.DictReader(b)
        assert ar.fieldnames == br.fieldnames == list(panel.PANEL_FIELDS), 'schema changed'
        writer = csv.DictWriter(out, fieldnames=['station', 'event_date', 'decision_time_utc', 'threshold_f', 'changed_features'], lineterminator='\n')
        writer.writeheader()
        previous_key = None
        for old, new in zip_longest(ar, br):
            assert old is not None and new is not None, 'coverage changed'
            key = (new['event_local_date'], new['decision_time_utc'], float(new['threshold_f']))
            assert previous_key is None or key > previous_key, 'duplicate or unordered row'
            previous_key = key
            total += 1
            fields = [f for f in new if not audit.same_number(old[f], new[f])]
            assert not (set(fields) & invariant_fields), (cfg['station'], key, set(fields) & invariant_fields)
            if window.settlement_day_bounds(key[0], cfg) != panel.event_day_bounds(key[0], cfg['timezone']):
                structural.add(key[:2])
            if fields:
                materialized += 1
                changed_decisions.add(key[:2])
                changed_dates.add(key[0])
                counts.update(fields)
                time_counts[audit.parse_utc(key[1]).astimezone(window.ZoneInfo(cfg['timezone'])).strftime('%H:%M')] += 1
                writer.writerow(dict(station=cfg['station'], event_date=key[0], decision_time_utc=key[1], threshold_f=new['threshold_f'], changed_features='|'.join(fields)))
    assert total == 51642
    if cfg['station'] == 'KPHX':
        assert not changed_decisions and not structural
    return {'verdict': 'PASS', 'panel_sha256': panel.file_sha256(new_path), 'rows': total,
        'decisions': total // 3, 'changed_materialized_rows': materialized,
        'changed_decisions': len(changed_decisions), 'changed_station_dates': len(changed_dates),
        'structurally_different_decisions': len(structural),
        'materialized_feature_changes': dict(counts), 'changed_rows_by_local_decision_time': dict(time_counts),
        'unchanged_fields_checked': sorted(invariant_fields), 'causal_availability_changed': False,
        'row_changes_path': panel.relative_path(output), 'row_changes_sha256': panel.file_sha256(output)}


def run(artifact_root, selected=None):
    original_index = json.loads(audit.PANEL_INDEX.read_bytes())
    assert panel.file_sha256(audit.PANEL_INDEX) == '0c34687cd6d50060c47c442934117d1fe617d422a17346bebdea6d44edc1f07b'
    training_index = json.loads((ROOT / 'reports/research/intraday_probability_training_view_observation_qc_v1/TRAINING_VIEW_REBUILD_INDEX_V1.json').read_bytes())
    outputs = {}
    for station, contract in sorted(original_index['stations'].items()):
        if selected and station not in selected:
            continue
        dest = SURFACE / station
        receipt = dest / 'REBUILD.json'
        if receipt.exists():
            existing = json.loads(receipt.read_bytes())
            assert existing['builder_sha256'] == panel.file_sha256(Path(panel.__file__))
            for item in existing['artifacts'].values():
                assert panel.file_sha256(ROOT / item['path']) == item['sha256']
            outputs[station] = existing
            print(station, 'verified existing completed surface', flush=True)
            continue
        source_cfg = ROOT / contract['derived_panel_config_path']
        assert panel.file_sha256(source_cfg) == contract['derived_panel_config_sha256']
        cfg = json.loads(source_cfg.read_bytes())
        cfg['panel_id'] += '_settlement_lst_v1'
        cfg['settlement_window'] = {'rules_path': panel.relative_path(audit.RULES), 'rules_sha256': panel.file_sha256(audit.RULES)}
        cfg['source_artifact_root'] = str(artifact_root)
        cfg['claim_scope'] = 'fixed_LST_window_repair_only_no_guaranteed_settlement_floor'
        for source in cfg['inputs'].values():
            for field in ['path', 'manifest_path']:
                source[field] = str(locate(source[field], artifact_root).resolve())
        panel_path = DATA / station / 'panel.csv.gz'
        manifest_path = dest / 'PANEL_BUILD.json'
        config_path = dest / 'PANEL_CONFIG.json'
        write_json(config_path, cfg)
        print(station, 'building fixed-LST panel', flush=True)
        manifest = panel.build_panel(cfg, panel_path, manifest_path)
        manifest['code_commit'] = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
        manifest['settlement_helper_sha256'] = panel.file_sha256(Path(window.__file__))
        write_json(manifest_path, manifest)
        comparison = compare(locate(contract['panel_path'], artifact_root), panel_path, cfg, dest / 'changes.csv.gz')
        write_json(dest / 'CHANGE_INVENTORY.json', comparison)
        print(station, 'validating panel', comparison['changed_decisions'], flush=True)
        validation = panel_validator.validate_panel(cfg, panel_path, manifest_path)
        validation_path = dest / 'PANEL_VALIDATION.json'
        write_json(validation_path, validation)
        old_view = training_index['stations'][station]
        base_view_cfg = ROOT / old_view['derived_training_config_path']
        assert panel.file_sha256(base_view_cfg) == old_view['derived_training_config_sha256']
        vcfg = json.loads(base_view_cfg.read_bytes())
        vcfg['training_view_id'] += '_settlement_lst_v1'
        vcfg['claim_scope'] = cfg['claim_scope']
        vcfg['panel_input'] = {'path': panel.relative_path(panel_path), 'bytes': panel_path.stat().st_size,
            'sha256': panel.file_sha256(panel_path), 'manifest_path': panel.relative_path(manifest_path),
            'manifest_sha256': panel.file_sha256(manifest_path), 'validation_path': panel.relative_path(validation_path),
            'validation_sha256': panel.file_sha256(validation_path)}
        view_path = DATA / station / 'training_view.csv.gz'
        view_manifest = dest / 'TRAINING_VIEW.json'
        view_validation = dest / 'TRAINING_VIEW_VALIDATION.json'
        vcfg['output'] = {'path': panel.relative_path(view_path), 'manifest_path': panel.relative_path(view_manifest)}
        write_json(dest / 'TRAINING_CONFIG.json', vcfg)
        vm = view.build(vcfg, view_path)
        write_json(view_manifest, vm)
        vv = view_validator.validate(vcfg, view_path, view_manifest)
        write_json(view_validation, vv)
        artifacts = {}
        for name, path in [('panel', panel_path), ('panel_manifest', manifest_path), ('panel_validation', validation_path),
            ('view', view_path), ('view_manifest', view_manifest), ('view_validation', view_validation),
            ('panel_config', config_path), ('training_config', dest/'TRAINING_CONFIG.json')]:
            artifacts[name] = {'path': panel.relative_path(path), 'bytes': path.stat().st_size, 'sha256': panel.file_sha256(path)}
        result = {'verdict': 'PASS', 'station': station, 'builder_sha256': panel.file_sha256(Path(panel.__file__)),
            'comparison': comparison, 'artifacts': artifacts,
            'retained_decision_groups': vv['retained_decision_groups']}
        write_json(receipt, result)
        outputs[station] = result
        print(station, 'complete', flush=True)
    write_json(SURFACE / 'INDEX.json', {'verdict': 'PASS' if len(outputs) == 8 else 'PARTIAL', 'stations': outputs})


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--artifact-root', type=Path, required=True)
    parser.add_argument('--station', action='append')
    args = parser.parse_args()
    run(args.artifact_root.resolve(), set(args.station) if args.station else None)
