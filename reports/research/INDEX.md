# Research Evidence Index

Status: **CANONICAL LOCATOR**
As of: **2026-10-29**

This is a curated index of evidence that currently affects project decisions.
It is not a complete listing of every historical report. A report's verdict is
limited to its declared station, date, decision-time, target, and source scope.

| Evidence | Scope | Current interpretation | Integration state |
|---|---|---|---|
| kalshi_weather_index_station_blend_feasibility_v1/ | public minute city-index and detailed member-temperature capture for Boston, Puget Sound, and LA | 21:20Z integrity audit PASS through cycle 264: 807 index attempts, 793 verified responses, 785 unique objects / 1.24 MB, zero errors; all 2,062 returned city points remain incomplete with no scalar value, while 9,651 member rows contain temperature/source/code/receipt fields (`pending` code). Daytime cycle 236 confirms 28 member temperatures but no `obs_time_ms`/`primary_code`; source-receipt vs local-response lag spans -0.289 to 163.381s. The ledger has nine start gaps >90s, largest 5h20m18s; new gap of 458s separates cycles 259-260 (besides the prior 586s cycle 252-253 gap). CFTC canonical status mismatch and daily-high settlement gap remain. AWC row-level comparison is deferred because task #5 has no committed, hash-bound AWC pair for these rows; ignored local poll files are excluded. No model score. Artifacts: `DAYLIGHT_MEMBER_CAPTURE_CYCLE236.json`, `CAPTURE_INTEGRITY_PROGRESS_20261029T2037Z.json`, `CAPTURE_CADENCE_AUDIT_20261029T2039Z.json`, `CAPTURE_INTEGRITY_PROGRESS_20261029T2105Z.json`, `CAPTURE_CADENCE_AUDIT_20261029T2105Z.json`, `CAPTURE_INTEGRITY_PROGRESS_20261029T2120Z.json`, `CAPTURE_CADENCE_AUDIT_20261029T2120Z.json`, `AWC_OVERLAP_EVIDENCE_GATE_20261029T2051Z.json` | branch codex/kalshi-weather-index-feasibility-v1, bounded capture ongoing with explicit gaps |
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
| `legacy_openmeteo_validity_v2/` | legacy rolling-ridge input construction | Causal benchmark hard drop due post-decision full-day maxima | completed branch history; integration pending |
| `weather_vs_kalshi_authoritative_benchmark_v1/` | corrected C1/Kalshi informational RPS on 31,412 decisions and 840 station-dates | C1 RPS 0.08820 is authoritative; one-degree-shifted mapping prohibited | main |

## Index update rule

Add an entry when an experiment changes `PROJECT_STATUS.md`, `DECISIONS.md`, or
`NEXT_ACTIONS.md`. Keep detailed methods, metrics, hashes, and limitations in
the experiment directory. Never replace a negative report merely because a new
experiment supersedes its decision.
