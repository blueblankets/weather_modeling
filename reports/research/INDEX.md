# Research Evidence Index

Status: **CANONICAL LOCATOR**
As of: **2026-11-03**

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
| `rrfs_operational_temperature_feasibility_v1/` | NCEP RRFSv1 deterministic near-surface temperature | Pre-implementation parallel evidence includes the complete 2026-10-29 00Z f01-f32 native TMAX cycle: all fields decoded, finite grids/eight-station checks passed, and every NOMADS/S3 payload pair byte-identical (53,474,931 bytes per endpoint). NCO confirms RRFS/REFS became operational at 12Z on 2026-11-03. A bounded post-transition NOMADS 12Z/f01 TMAX field from the observed `/prod/rrfs.YYYYMMDD/CC/` layout passes index, decode, finite-grid, and eight-station identity checks. Its local receipt was about 12h32 after valid time; this does not establish timely accepted-input availability, first-public time, repeated feed behavior, or model value. No score. Production manifest: `TMAX_CYCLE_AUDIT_20261103T12Z_prod_f001.json` (SHA-256 `f9ab2bd418de6d17fc5214b728098ec84a0c7ba443354289f0970abf663935c6`). Prior extended parallel manifests: `TMAX_CYCLE_AUDIT_20261029T00Z_para_f019-f020-f021-f022-f023-f024-f025-f026-f027-f028.json` (SHA-256 `546410a209aaff409589cbeaf8e309e5bf9637d080638d6a25c901f824178484`) and `TMAX_CYCLE_AUDIT_20261029T00Z_para_f029-f030-f031-f032.json` (SHA-256 `3f4284632658db28d6a958b47bd75267e0c327933eddca5ae9dc8895a729c9ba`) | active branch `codex/rrfs-operational-temperature-feasibility-v1` |
| `legacy_openmeteo_validity_v2/` | legacy rolling-ridge input construction | Causal benchmark hard drop due post-decision full-day maxima | completed branch history; integration pending |
| `weather_vs_kalshi_authoritative_benchmark_v1/` | corrected C1/Kalshi informational RPS on 31,412 decisions and 840 station-dates | C1 RPS 0.08820 is authoritative; one-degree-shifted mapping prohibited | main |

## Index update rule

Add an entry when an experiment changes `PROJECT_STATUS.md`, `DECISIONS.md`, or
`NEXT_ACTIONS.md`. Keep detailed methods, metrics, hashes, and limitations in
the experiment directory. Never replace a negative report merely because a new
experiment supersedes its decision.
