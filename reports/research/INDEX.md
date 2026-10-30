# Research Evidence Index

Status: **CANONICAL LOCATOR**
As of: **2026-09-11**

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
| `legacy_openmeteo_validity_v2/` | legacy rolling-ridge input construction | Causal benchmark hard drop due post-decision full-day maxima | completed branch history; integration pending |
| `weather_vs_kalshi_authoritative_benchmark_v1/` | corrected C1/Kalshi informational RPS on 31,412 decisions and 840 station-dates | C1 RPS 0.08820 is authoritative; one-degree-shifted mapping prohibited | main |
| goes19_acm_cloud_transition_feasibility_v1/ | GOES-19 CSM source feasibility and receipt-time capture | 03:13Z integrity verified 237 objects / 1,140,787,713 bytes; all size/SHA checks passed, zero unresolved. 03:14Z station audit found 100% DQF/class/nonfill pixels at all eight stations in diagnostic 5x5, 11x11, and 21x21 windows. Poll audit found nine gaps >90s; among 79 nominal-poll scans, scan-end-to-listing lag median 78.238s, p90 102.198s, max 121.221s. NOAA OSPO PUG v3.0 defines quantitative CSM performance only through LZA 70 degrees. A 03:24Z fixed-grid audit found all tested windows at seven stations within that bound, but every KSEA window outside it (70.064-71.844 degrees) despite DQF=0; KSEA is qualitative-only for this GOES-19 source. This blocks a quantitative all-station gate unless a separate source/stratum is predeclared. Local receipt times do not prove first-public availability. No feature or score; #12 exact settlement gate and #21 producer handoff remain open. Artifacts: CAPTURE_INTEGRITY_PROGRESS_20261030T0312Z.json, CAPTURE_CLOUD_PROBABILITY_DYNAMICS_20261030T0312Z.json, CAPTURE_POLL_CONTINUITY_20261030T0312Z.json, STATION_VIEW_GEOMETRY_20261030T0324Z.json | task #16, branch codex/goes19-acm-cloud-transition-feasibility-v1 |

## Index update rule

Add an entry when an experiment changes `PROJECT_STATUS.md`, `DECISIONS.md`, or
`NEXT_ACTIONS.md`. Keep detailed methods, metrics, hashes, and limitations in
the experiment directory. Never replace a negative report merely because a new
experiment supersedes its decision.
