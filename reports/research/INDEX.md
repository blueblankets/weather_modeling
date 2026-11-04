# Research Evidence Index

Status: **CANONICAL LOCATOR**
As of: **2026-11-04**

This is a curated index of evidence that currently affects project decisions.
It is not a complete listing of every historical report. A report's verdict is
limited to its declared station, date, decision-time, target, and source scope.

| Evidence | Scope | Current interpretation | Integration state |
|---|---|---|---|
| `intraday_probability_forecast_adapter_v6/` | 96-month canonical forecast adapter | Full-history adapter complete and reusable | main |
| `intraday_probability_model_v5_operator_residual/` | eight-station mixed-intraday weather model | Current retrospective location comparator; not production | main |
| `intraday_probability_model_v5_conditional_width/` | frozen V5 location plus conditional scale | Development improvement; requires corrected/fresh confirmation | main |
| `intraday_kalshi_settlement_rule_audit_v1/` | captured station/series rules and payouts | Exact settlement sources/rules are station/version specific | main |
| `nbm_native_feature_identity_repair_v1/` | KATL/KDEN/KLAX NBM development screen | Global acceptance failed; KDEN exploratory only | generated result not fully integrated |
| `weather_feature_priority_audit_v1/` | feature availability and prioritization | Residual-state families are hypotheses; seasonality not identified from half-year support | branch `a438e80` |
| `intraday_settlement_running_lower_bound_v1/` | V5 held-out decisions and exact-payout subset | Raw running max invalid as hard floor; reconstructed candidates soft-feature only | branch `f6de1e2` |
| `intraday_probability_residual_innovation_v2/` | exact 05:00, July-August 2026 | Universal HRRR residual not promoted; station diagnostics exploratory | branch `8b192fb` |
| `intraday_settlement_window_alignment_v1/` | eight-station observation/forecast/label window semantics and corrected V5 reruns | Fixed-LST membership accepted; main V5 gates pass with small score changes; NBM and Innovation V2 remain source-limited | main |
| `additional_forecast_collection_v1/` | free archived additional forecast sources | LAV adapter/plan active; live overnight-readiness evidence pending | branch `1c45151` |
| `rrfs_operational_temperature_feasibility_v1/` | NCEP RRFSv1 deterministic near-surface temperature | Pre-implementation parallel evidence includes the complete 2026-10-29 00Z f01-f32 native TMAX cycle: all fields decoded, finite grids/eight-station checks passed, and every NOMADS/S3 payload pair byte-identical (53,474,931 bytes per endpoint). NCO confirms RRFS/REFS became operational at 12Z on 2026-11-03. Three post-transition production cycles from the observed `/prod/rrfs.YYYYMMDD/CC/` layout pass identity/decode/grid checks. The Nov 4 00Z f06-f32 cycle spans the complete fixed-LST target windows for all eight stations and was locally retrieved at 02:54-02:57Z before the earliest target interval; this is one research-side capture, not first-public or accepted-input timing. The Nov 3 12Z/f01 sample was locally received about 12h32 after valid time. The Nov 4 00Z post-transition operational-S3/NOMADS f006 field is byte-identical (1,628,963 bytes; SHA-256 24100c63302eefee59bdc3002bb32725ff9340be77df8db3db1c8804bf2112c4); its audit manifest is `TMAX_CYCLE_AUDIT_20261104T00Z_prod_f006.json` (SHA-256 4d938ca7e431aec46fab8fc42bcc66238ad8427347bb5ec2cca7937842c6e61f). This does not establish timely S3 access. The Nov 4 06Z/f006 field was retrieved from S3 and NOMADS at 10:10Z, about 50 minutes before its 11–12Z valid interval; each payload was 1,651,747 bytes with SHA-256 `b5cea7f581bef2e7ed08ffd01f9bf8a19cab96e66d1764b539b4ec157cbd5942`. Its manifest is `TMAX_CYCLE_AUDIT_20261104T06Z_prod_f006.json` (SHA-256 `b17ab8fbdd68bb9943ea59f2056d3fc76552419406aef87a0bed5d170557f188`). A second lead from that same 06Z cycle, f007, was retrieved at 10:51Z about 69 minutes before its 12–13Z interval; each payload was 1,649,323 bytes with SHA-256 `da4036153289d4b6aad25824803120a18c419ab70760acd6b1d5470e2b7634b6`. Its manifest is `TMAX_CYCLE_AUDIT_20261104T06Z_prod_f007.json` (SHA-256 `36818bd6a1902dcfa598e6422d1e38e3a4ed2130de095cf6fd36a0f63136374c`). These are research-side receipts from one cycle, not first-public or accepted-input timing. No score or model-value result. Production target-window manifest: `TMAX_CYCLE_AUDIT_20261104T00Z_prod_f006-f007-f008-f009-f010-f011-f012-f013-f014-f015-f016-f017-f018-f019-f020-f021-f022-f023-f024-f025-f026-f027-f028-f029-f030-f031-f032.json` (SHA-256 `688083648564f1f9ece04cc9c24421ae8a32da43e0f1dc858bb23b32da0c0fd8`). Earlier post-transition manifest: `TMAX_CYCLE_AUDIT_20261103T12Z_prod_f001.json` (SHA-256 `f9ab2bd418de6d17fc5214b728098ec84a0c7ba443354289f0970abf663935c6`). Prior extended parallel manifests: `TMAX_CYCLE_AUDIT_20261029T00Z_para_f019-f020-f021-f022-f023-f024-f025-f026-f027-f028.json` (SHA-256 `546410a209aaff409589cbeaf8e309e5bf9637d080638d6a25c901f824178484`) and `TMAX_CYCLE_AUDIT_20261029T00Z_para_f029-f030-f031-f032.json` (SHA-256 `3f4284632658db28d6a958b47bd75267e0c327933eddca5ae9dc8895a729c9ba`) | active branch `codex/rrfs-operational-temperature-feasibility-v1` |
| `legacy_openmeteo_validity_v2/` | legacy rolling-ridge input construction | Causal benchmark hard drop due post-decision full-day maxima | completed branch history; integration pending |
| `weather_vs_kalshi_authoritative_benchmark_v1/` | corrected C1/Kalshi informational RPS on 31,412 decisions and 840 station-dates | C1 RPS 0.08820 is authoritative; one-degree-shifted mapping prohibited | main |

| `rrfs_operational_temperature_feasibility_v1/SOURCE_AVAILABILITY_PREDECLARATION_20261104T18Z.json`, `OBSERVER_STOP_HANDOFF_20261104T1856Z.md` | 2026-11-04 18Z operational RRFS f006/f007 TMAX index availability | Early stop at 18:56Z per direction relayed in board #1531, before 21:00Z cutoff. Partial 24-record ledger SHA-256 `76cf5b7deed263eea31afb92dd0e296be02e28631d781432f16952387101c8a1`; no target index. Last S3 404s were at 18:32/18:34Z, followed by DNS failures through 18:51Z. Incomplete observation; no continuous-absence, first-public, or consumer-acceptance claim. Recovery note: `OBSERVER_RECOVERY_20261104T18Z.md`. | active branch `codex/rrfs-operational-temperature-feasibility-v1` |

## Index update rule

Add an entry when an experiment changes `PROJECT_STATUS.md`, `DECISIONS.md`, or
`NEXT_ACTIONS.md`. Keep detailed methods, metrics, hashes, and limitations in
the experiment directory. Never replace a negative report merely because a new
experiment supersedes its decision.
