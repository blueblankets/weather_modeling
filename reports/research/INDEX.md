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
| `legacy_openmeteo_validity_v2/` | legacy rolling-ridge input construction | Causal benchmark hard drop due post-decision full-day maxima | completed branch history; integration pending |
| `weather_vs_kalshi_authoritative_benchmark_v1/` | corrected C1/Kalshi informational RPS on 31,412 decisions and 840 station-dates | C1 RPS 0.08820 is authoritative; one-degree-shifted mapping prohibited | main |
| `researcher2_r6_asymmetric_market_rps_v1/` | R6 #55 fixed asymmetric distribution, 31,412 benchmark decisions | Improves exposed C1 RPS but remains worse than normalized midpoint; open-tail RPS regresses | branch `codex/researcher2-r6-asymmetric-market-rps-v1` at `c7ff797`; independent audit pending |
| researcher2_gefs_shape_market_rps_v1/ | Frozen GEFS task #2 candidate, 31,412 benchmark decisions | Improves exposed C1 RPS but remains worse than midpoint; KLAX and open-tail RPS regress | branch codex/researcher2-gefs-shape-market-rps-v1 at 4cc261e; independent audit pending |
| `researcher2_observation_age_width_v1/` | #53 prequential distribution plus existing observation age, 42,657 weather keys and 31,412 market keys | No incremental weather-CRPS evidence; all-policy RPS improves versus C1 but does not beat midpoint, and the C1 contrast does not isolate age's contribution | branch `codex/researcher2-observation-age-width-v1`; exposed development only |
| `researcher2_prequential_bracket_rps_scale_v1/` | Past-only D011 scale calibration of #53 on 31,412 existing bracket keys | Small RPS improvement versus matched #53 policy is uncertain and below the practical gate; remains worse than midpoint, with open-tail regression | branch `codex/researcher2-prequential-bracket-rps-scale-v1`; exposed development only |
| `researcher2_prequential_asymmetric_bracket_scale_v1/` | Past-only D011 scale calibration of frozen R6 #55 on 31,412 existing bracket keys | Tiny, uncertain improvement versus matched #55 policy, below the practical gate; remains materially worse than midpoint | branch `codex/researcher2-prequential-asymmetric-bracket-scale-v1`; exposed development only |
| `researcher2_r6_market_weather_pool_v1/` | Past-only R6 #55 arithmetic-pool update to exact-time midpoint on 10,652 existing decisions | Full-population delta -0.000094 RPS; matched-only 9,890-row delta -0.000094 with 95% date-cluster CI [-0.000245, +0.000053]; both miss the practical gate; weather-only #55 remains +0.021965 RPS worse than midpoint | branch `codex/researcher2-r6-market-weather-pool-v1`; exposed development only; see AMENDMENT_002 |
| `researcher2_market_path_smoothing_v1/` | Past-only smoothing of exact-time midpoint PMFs using the prior same-ladder quote, 10,652 existing decisions | Full-population delta -0.0000047 RPS; 95% date-cluster CI [-0.0000194, +0.0000084]; only 3/8 station means improve; 8,089 eligible prior rows; misses the practical gate; no weather or executable edge | branch `codex/researcher2-market-path-smoothing-v1`; exposed development only |

| `researcher2_remaining_maximum_analog_v1/` | K=50 same-station/time/season analog distribution for remaining daily-high increments; 42,657 #53 decisions | Rejected: CRPS worsens +0.04806°F (station-date bootstrap 95% CI [+0.01745, +0.07881]); only 3/8 stations improve; central-90 coverage and p99 row CRPS degrade. Weather-only exposed ACIS-proxy evidence; no market beat tested. | branch `codex/researcher2-remaining-maximum-analog-v1`; do not retune on these dates |

## Index update rule

Add an entry when an experiment changes `PROJECT_STATUS.md`, `DECISIONS.md`, or
`NEXT_ACTIONS.md`. Keep detailed methods, metrics, hashes, and limitations in
the experiment directory. Never replace a negative report merely because a new
experiment supersedes its decision.
