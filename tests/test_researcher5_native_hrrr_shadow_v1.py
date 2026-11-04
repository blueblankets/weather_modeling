"""Pure synthetic #21 event+HRRR-A compatibility, no genuine new forecast."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts/research'))
import verify_researcher5_native_hrrr_shadow_v1 as b
import score_researcher5_hrrr_path_shadow_v1 as old


def fixture(tmp_path: Path):
    transfer,_=old.load_transfer()
    (tmp_path/'sources').mkdir()
    (tmp_path/'scripts').mkdir()
    (tmp_path/'events').mkdir()
    hrrr=tmp_path/'sources/hrrr.txt'
    hrrr.write_text('LOCAL SYNTHETIC FORECAST FIXTURE\n')
    code=tmp_path/'scripts/builder.py'
    code.write_text('NO REAL SOURCE OR COLLECTION\n')
    a_code=tmp_path/'scripts/path.py'
    a_code.write_text('NO REAL A PATH DERIVATION\n')
    base={name:0.0 for name in transfer['B_feature_order']}
    base['is_missing_hrrr']=0
    inputs={"max_temp_so_far_f":74.0,"consensus_remaining_max_f":77.0,**base}
    receipts=[{
        'source_id':'forecast_hrrr_synth', 'source_kind':'forecast',
        'source_key':'HRRR_SYNTHETIC', 'artifact_path':'sources/hrrr.txt',
        'artifact_bytes':hrrr.stat().st_size,
        'artifact_sha256':b.file_sha(hrrr),
        'local_receipt_time_utc':'2026-11-06T16:15:00Z',
        'forecast_cycle_time_utc':'2026-11-06T16:00:00Z',
    }]
    lineage={name:['$event'] for name in inputs}
    lineage['hrrr_minus_operator_base_f']=['forecast_hrrr_synth']
    event={
        'schema_version':1, 'model_id':'full_history_c1_b_shadow_v1',
        'station':'KPHX','event_local_date':'2026-11-06',
        'decision_time_utc':'2026-11-06T20:00:00Z',
        'feature_builder':{'builder_id':'SYNTHETIC_NATIVE_21_NOT_CERTIFIED',
                           'artifact_path':'scripts/builder.py',
                           'artifact_bytes':code.stat().st_size,
                           'artifact_sha256':b.file_sha(code)},
        'source_receipts':receipts,
        'model_input':inputs,
        'feature_lineage':lineage,
    }
    event['event_id']=b.digest(b.canonical(event))
    event_path=tmp_path/f"events/{event['event_id']}.json"
    event_path.write_bytes(b.canonical(event))
    manifest={
        'schema_version':1,'status':'SHADOW_EVENT_ACCEPTED',
        'event_id':event['event_id'],
        'event_json_path':f"events/{event['event_id']}.json",
        'event_json_sha256':b.file_sha(event_path),
        'decision_key':{'station':'KPHX','event_local_date':'2026-11-06',
                        'decision_time_utc':'2026-11-06T20:00:00Z'},
        'source_receipts':receipts,
    }
    manifest_path=tmp_path/'native_ACCEPTED_MANIFEST.json'
    manifest_path.write_bytes(b.canonical(manifest))
    a={
        'schema_version':1,'event_id':event['event_id'],'station':'KPHX',
        'source_id':'forecast_hrrr_synth',
        'source_cycle_utc':'2026-11-06T16:00:00Z',
        'source_artifact_sha256':b.file_sha(hrrr),
        'feature_ready_utc':'2026-11-06T16:35:00Z',
        'extractor':{'builder_id':'SYNTHETIC_A_EXTRACTOR',
                     'artifact_path':'scripts/path.py',
                     'artifact_bytes':a_code.stat().st_size,
                     'artifact_sha256':b.file_sha(a_code)},
        'values':dict(zip(transfer['A_feature_order'],[180.,-2.,3.,3.])),
        'missing_reason':None,
    }
    a_path=tmp_path/'synthetic_A_proof.json'
    a_path.write_bytes(b.canonical(a))
    return manifest_path,a_path,tmp_path


def test_read_only_native_declared_event_adapts_without_invented_timestamp_fields(tmp_path):
    manifest,a,root=fixture(tmp_path)
    r=b.score_only(manifest,a,root)
    assert r['status']=='DECLARED_NATIVE_ACCEPTED_SOURCE_CONSISTENT_RESEARCH_ONLY_NO_CONFIRMATION'
    assert r['A_gate_active'] is True
    assert r['candidate_scale_f']==r['b_scale_f']
    assert r['candidate_location_f']>=74
    assert r['original_51_OOF_test_model_identical_to_this_transfer'] is False
    assert r['native_21_parser_or_feature_ready_times_invented'] is False
    assert r['eligible_as_fresh_independent_model_confirmation'] is False
    assert len(r['candidate_survival_40_to_110'].split('|'))==71


def test_reject_tampered_original_event_id_sha_and_wrong_A_raw_cycle_or_lineage(tmp_path):
    m,a,root=fixture(tmp_path)
    manifest=b.strict_json(m)
    manifest['event_json_sha256']='0'*64
    m.write_bytes(b.canonical(manifest))
    with pytest.raises(RuntimeError,match='bind original event bytes'):
        b.score_only(m,a,root)
    manifest['event_json_sha256']=b.file_sha(root/manifest['event_json_path'])
    m.write_bytes(b.canonical(manifest))
    ap=b.strict_json(a)
    ap['source_artifact_sha256']='0'*64
    a.write_bytes(b.canonical(ap))
    with pytest.raises(RuntimeError,match='cycle or raw source bytes'):
        b.score_only(m,a,root)
    ap['source_artifact_sha256']=b.file_sha(root/'sources/hrrr.txt')
    ap['source_cycle_utc']='2026-11-06T15:00:00Z'
    a.write_bytes(b.canonical(ap))
    with pytest.raises(RuntimeError,match='cycle or raw source bytes'):
        b.score_only(m,a,root)
    ap['source_cycle_utc']='2026-11-06T16:00:00Z'
    ap['source_id']='UNKNOWN_SOURCE'
    a.write_bytes(b.canonical(ap))
    with pytest.raises(RuntimeError,match='original B HRRR feature lineage'):
        b.score_only(m,a,root)


def test_reject_partial_A_and_late_A_ready_and_source_receipt(tmp_path):
    m,a,root=fixture(tmp_path)
    p=b.strict_json(a)
    p['values']['hrrr_path_peak_lead_minutes']=None
    a.write_bytes(b.canonical(p))
    with pytest.raises(RuntimeError,match='partial A'):
        b.score_only(m,a,root)
    p['values']['hrrr_path_peak_lead_minutes']=180.
    p['feature_ready_utc']='2026-11-06T20:01:00Z'
    a.write_bytes(b.canonical(p))
    with pytest.raises(RuntimeError,match='after decision'):
        b.score_only(m,a,root)
    p['feature_ready_utc']='2026-11-06T16:10:00Z'
    a.write_bytes(b.canonical(p))
    with pytest.raises(RuntimeError,match='before source receipt'):
        b.score_only(m,a,root)


def test_explicit_A_missing_with_hrrr_source_is_exact_frozen_B(tmp_path):
    m,a,root=fixture(tmp_path)
    p=b.strict_json(a)
    p['values']={k:None for k in p['values']}
    p['feature_ready_utc']=None
    p['missing_reason']='path_not_ready'
    a.write_bytes(b.canonical(p))
    r=b.score_only(m,a,root)
    assert r['A_gate_active'] is False
    assert r['A_center_adjustment_f']==0
    assert r['candidate_location_f']==r['b_location_f']
    assert r['candidate_survival_40_to_110']==r['b_survival_40_to_110']


def test_refuse_missing_or_reordered_frozen_29_feature_order_and_source_lineage(tmp_path):
    m,a,root=fixture(tmp_path)
    manifest=b.strict_json(m)
    path=root/manifest['event_json_path']
    event=b.strict_json(path)
    event['model_input'].pop('hrrr_minus_operator_base_f')
    event['event_id']=b.digest(b.canonical({k:v for k,v in event.items() if k!='event_id'}))
    newpath=root/f"events/{event['event_id']}.json"
    newpath.write_bytes(b.canonical(event))
    manifest.update({'event_id':event['event_id'],'event_json_path':f"events/{event['event_id']}.json",
                     'event_json_sha256':b.file_sha(newpath)})
    m.write_bytes(b.canonical(manifest))
    with pytest.raises(RuntimeError,match='model-space or lineage columns'):
        b.score_only(m,a,root)
