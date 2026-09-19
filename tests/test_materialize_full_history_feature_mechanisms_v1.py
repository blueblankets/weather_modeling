from datetime import datetime,timezone,timedelta
from scripts.research import materialize_full_history_feature_mechanisms_v1 as M
def D(s):return datetime.fromisoformat(s).replace(tzinfo=timezone.utc)
def test_cycle_availability_and_staleness():
 c={"a":{"cycle":D("2026-01-01T00:00:00"),"avail":D("2026-01-01T00:45:00")},"b":{"cycle":D("2026-01-01T01:00:00"),"avail":D("2026-01-01T01:45:00")}}
 assert M.select_cycle(c,D("2026-01-01T01:30:00"),6)["cycle"]==D("2026-01-01T00:00:00")
 assert M.select_cycle(c,D("2026-01-01T08:00:00"),6) is None
def test_obs_asof_availability_and_tolerance():
 rows=[(D("2026-01-01T10:00:00"),D("2026-01-01T10:15:00"),50),(D("2026-01-01T10:05:00"),D("2026-01-01T10:20:00"),51)]
 assert M.obs_asof(rows,D("2026-01-01T10:05:00"),D("2026-01-01T10:17:00"))[2]==50
 assert M.obs_asof(rows,D("2026-01-01T10:10:01"),D("2026-01-01T10:17:00"),timedelta(minutes=5)) is None
def test_fixed_lst_bounds():
 a,b=M.day_bounds("2026-06-01",-480)
 assert a==D("2026-06-01T08:00:00") and b==D("2026-06-02T08:00:00")
def test_month_neighbors_cover_utc_boundary():
 assert M.previous_month("2026-01")=="2025-12"
 assert M.next_month("2026-12")=="2027-01"
def test_month_loader_reuses_adjacent_parses(tmp_path,monkeypatch):
 prep=tmp_path; (prep/"forecast_cycle_month_cache").mkdir(); (prep/"observation_event_month_cache").mkdir()
 calls=[]
 monkeypatch.setattr(M,"sha",lambda p:"ok")
 monkeypatch.setattr(M,"load_forecast",lambda p:(calls.append(("f",p.name)) or {"hrrr":{},"gfs":{}}))
 monkeypatch.setattr(M,"load_obs",lambda p:(calls.append(("o",p.name)) or {}))
 fcm={"shards":{m:{"sha256":"ok"} for m in ["2025-12","2026-01","2026-02","2026-03"]}}
 ocm={"shards":{m:{"sha256":"ok"} for m in ["2026-01","2026-02"]}}
 for m in fcm["shards"]:(prep/"forecast_cycle_month_cache"/f"cycle_{m}.forecast-shard.gz").touch()
 for m in ocm["shards"]:(prep/"observation_event_month_cache"/f"event_{m}.obs-month.gz").touch()
 fc={}; oc={}; M.load_month_inputs(prep,"2026-01",fcm,ocm,fc,oc); M.load_month_inputs(prep,"2026-02",fcm,ocm,fc,oc)
 assert calls.count(("f","cycle_2026-01.forecast-shard.gz"))==1
 assert calls.count(("f","cycle_2026-02.forecast-shard.gz"))==1
 assert calls.count(("o","event_2026-01.obs-month.gz"))==1
 assert calls.count(("o","event_2026-02.obs-month.gz"))==1
def test_observation_qc_rejects_unconfirmed_spike():
 policy={"policy_id":"causal_isolated_spike_confirmation_v1","lookback_minutes":10,"confirmation_window_minutes":5,"minimum_prior_observations":3,"deviation_from_prior_median_f":5,"confirmation_tolerance_f":2}
 rows=[(D("2026-01-01T10:00:00"),D("2026-01-01T10:00:00"),50),(D("2026-01-01T10:02:00"),D("2026-01-01T10:02:00"),50),(D("2026-01-01T10:04:00"),D("2026-01-01T10:04:00"),51),(D("2026-01-01T10:06:00"),D("2026-01-01T10:06:00"),70)]
 assert M.apply_obs_quality(rows,policy)==rows[:3]
def test_feature_formulas_path_residual_and_5m_history():
 cfg={"forecast_max_staleness_hours":{"hrrr":6,"gfs":12},"observation_max_staleness_hours":3,"innovation_prior_min_minutes":15,"innovation_prior_max_minutes":60,"observation_history_asof_tolerance_minutes":5,"observation_history_target_minutes":[0,5,10,15,20],"mechanisms":{"A":["hrrr_path_peak_lead_minutes","hrrr_path_end_minus_peak_f","hrrr_path_next3h_change_f","hrrr_path_next3h_range_f"],"B":["hrrr_obs_residual_f","hrrr_obs_residual_innovation_f","gfs_obs_residual_f","gfs_obs_residual_innovation_f"],"C":["temp_delta_0_5m_f","temp_delta_5_10m_f","temp_delta_10_15m_f","temp_delta_15_20m_f","obs_5m_history_complete"]}}
 cycle={"cycle":D("2026-01-01T14:00:00"),"avail":D("2026-01-01T14:30:00"),"series":[(D("2026-01-01T14:00:00"),60),(D("2026-01-01T15:00:00"),62),(D("2026-01-01T16:00:00"),65),(D("2026-01-01T17:00:00"),64),(D("2026-01-01T18:00:00"),61)]}
 fc={"hrrr":{"x":cycle},"gfs":{"x":cycle}}
 obs=[]
 for minute,value in [(0,60),(5,61),(10,62),(15,63),(20,64)]:
  t=D("2026-01-01T14:40:00")-timedelta(minutes=20-minute); obs.append((t,t,value))
 rules={"KX":{"standard_utc_offset_minutes":0}}
 A,B,C,_=M.features_for(("KX","2026-01-01","2026-01-01T14:40:00Z"),fc,obs,rules,cfg,None)
 assert A["hrrr_path_peak_lead_minutes"]==80
 assert A["hrrr_path_end_minus_peak_f"]==-4
 assert B["hrrr_obs_residual_f"]==4
 assert B["hrrr_obs_residual_innovation_f"]==3
 assert C["obs_5m_history_complete"]==1 and C["temp_delta_0_5m_f"]==1
