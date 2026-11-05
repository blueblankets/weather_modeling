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
| `researcher4_online_width_v1/` | 42,657 frozen B OOF decisions, 8 stations, 28 folds, online station/time-band width | Retrospective development PASS: 0.913720 -> 0.900116 F CRPS (−0.013605, CI [−0.016771,−0.010486]); fresh confirmation required, midday adverse and low coverage remain | task #45, branch `codex/researcher4-online-width-v1`, shadow-only adapter |
| `researcher7_composite_center_width_v1/` | 42,657 exact historical B keys, unchanged #42 nonlinear center and #45 calibrated width | New frozen composition scores 0.883200F vs B 0.913720F; incremental score gain vs BOTH sources passes numerical development gates. #42 registration compliance failed and all data are exposed: exploratory only, NO production promotion | task #50, branch `codex/researcher7-composite-center-width-v1`, `REPORT.md` and scored manifest |
| `researcher7_prequential_width_v1/` | Exact 42,657 frozen B decision keys, #48 date-purged prequential OOF center and #45 prior-OOF calibrated scale | New preregistered combination 0.888662F CRPS vs B 0.913720, #45 0.900116, #48 0.901758; both incremental station-date bootstrap CIs below zero, station/tail gates pass; exposed proxy development, source timing and independent #48 review pending, NO promotion | task #53, branch `codex/researcher7-prequential-width-v1`, `REPORT.md`, score/manifest |

| researcher3_gefs_future_peak_phase_v1/ | Exact 42,657 #53 keys; full-day GEFS member peak phase; May–June 2026 assumed-timing diagnostic | SOURCE-ONLY / NO_SCORE: no certified first-public or feature-ready receipt; retained +0.003313°F diagnostic is non-causal and cannot advance | task #93, branch codex/researcher3-gefs-future-peak-phase-v1, REPORT.md, Amendment 001, scored manifest |
| researcher3_c1_temporal_decay_v1/ | 42,657 exact C1 test decisions, eight stations, 28 folds | 365-day full-history decay improves pooled CRPS by 0.016470 F but only 5/8 station means improve; preregistered NO_ADVANCE | task #96, branch codex/researcher3-c1-temporal-decay-v1, REPORT.md, scored manifest |
| researcher3_online_center_bias_v2/ | 42,657 frozen C1+B decisions, eight stations, 28 folds | Fixed 30-day trailing station-bias update worsened CRPS by 0.015570 F, improved 1/8 stations, and failed the frozen development gates; exposed ACIS-proxy evidence only, NO_ADVANCE | task #97, branch codex/researcher3-online-center-bias-v2, REPORT.md, scored manifest |

## Index update rule

Add an entry when an experiment changes `PROJECT_STATUS.md`, `DECISIONS.md`, or
`NEXT_ACTIONS.md`. Keep detailed methods, metrics, hashes, and limitations in
the experiment directory. Never replace a negative report merely because a new
experiment supersedes its decision.
