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
| `additional_forecast_collection_v1/` | free archived additional forecast sources | LAV adapter/plan preserved; no collection run in Researcher 1's current user-directed scope | branch `1c45151` |
| `legacy_openmeteo_validity_v2/` | legacy rolling-ridge input construction | Causal benchmark hard drop due post-decision full-day maxima | completed branch history; integration pending |
| `weather_vs_kalshi_authoritative_benchmark_v1/` | corrected C1/Kalshi informational RPS on 31,412 decisions and 840 station-dates | C1 RPS 0.08820 is authoritative; one-degree-shifted mapping prohibited | main |
| `settlement_aware_discrete_head_v1/` | adaptive integer settlement head on frozen C1 rows | Pooled bracket RPS improved to 0.08292, but KMSY regressed +0.01459 (95% CI +0.00992 to +0.01895) and tail RPS +0.01195; independently reconstructed and rejected | branch `codex/settlement-aware-discrete-head-v1` at `333b7c2` |
| `settlement_distribution_representation_v2/` | bounded soft-prior successor on the same corrected C1 rows | Pooled RPS improved to 0.07852, but KMSY regressed +0.00690 (95% CI +0.00302 to +0.01086) and tail RPS +0.00475 exceeded the +0.001 limit; independent audit passed, candidate rejected | branch `codex/settlement-distribution-representation-v2` at `775863a` |
| `c1b_seasonal_residual_modulation_v2/` | eight stations, monthly 2023-01–2024-10, full eligible local grid | Retrospective CRPS improved 0.00583°F, but the frozen effect-size and station gates failed; no promotion or Kalshi-edge claim | branch `f926733`, task #58 |
| `r1_c1_fallback_policy_v1/` | saved #53 versus full-history C1 on 42,657 identical decisions | Supplementary weather-CRPS delta -0.03909°F (95% CI -0.04635 to -0.03194); same saved candidate/policy as R2 market-RPS screen, so not independent advancement; no Kalshi-edge claim | branch `codex/c1b-seasonal-residual-modulation-v2`, task #66 |
| `researcher2_r7_market_rps_fallback_v1/` | #53 plus exact C1 fallback on 31,412 market-matched decisions | RPS improves C1 by 0.004959 but remains 0.026705 worse than midpoint; tail outcomes regress 0.004348; exposed development only | branch `codex/researcher2-r7-market-rps-fallback-v1` at `04bdfda` |
| `researcher7_prequential_width_skew_v1/` | #48 center + #45 width + #55 skew on 42,657 exposed decisions | CRPS reached 0.873262°F, but central-90 coverage safeguard failed by 0.0728 percentage points; candidate rejected | branch `codex/researcher7-prequential-width-skew-v1` at `7955c0e`, task #59 |
| `researcher2_r6_asymmetric_market_rps_v1/` | #55 plus exact C1 fallback on 31,412 market-matched decisions | RPS improves C1 by 0.005280 but remains 0.026384 worse than midpoint; open-tail outcomes regress 0.015346; exposed development only | branch `codex/researcher2-r6-asymmetric-market-rps-v1` at `c7ff797`, task #67 |
| `researcher5_hrrr_cloud_moist_path_v1/` | Same-cycle HRRR cloud/dewpoint path on 42,657 exposed C1+B decisions | CRPS delta -0.00898°F missed the frozen -0.010°F practical gate; historical availability remained assumed | branch `codex/researcher5-hrrr-cloud-moist-path-v1` at `dbc233c`, task #68 |
| `r1_hrrr_cycle_revision_center_v1/` | Existing-data one-hour HRRR cycle revision correction on 42,657 family-B decisions | NO_ADVANCE: CRPS worsened `0.0000366°F`, interval crossed zero, only 4/8 stations improved; no market screen | branch `codex/r1-r7-composite-market-rps-v1`, task #73 |
| `researcher6_physical_max_censor_v1/` | Training-free raw running-maximum censor of #55 distribution on 42,657 decisions | Rejected: 15.51% ACIS label/source conflicts and CRPS worsened +0.04833°F; exact operator remains unresolved | branch `codex/researcher6-physical-max-censor-v1` at `d6c48d9`, task #70 |
| `researcher5_hrrr_thermal_curvature_v1/` | Hourly issued-HRRR thermal-curvature correction on 42,657 exposed decisions | **REJECTED**: CRPS gain `0.007413°F` misses the frozen `0.010°F` practical gate; KDEN/KSEA point effects adverse and nine folds regress; source receipt/settlement timing remain uncertified | branch `codex/researcher5-hrrr-thermal-curvature-v1` at `6b441bf`, task #71 |
| `r1_r6_operator_aware_market_rps_v1/` | Conditional one-score market-RPS screen of R6 #72 on existing 31,412-row market panel | Predeclared; scorer amendment fixes a preflight-only undefined-name defect before outcome access; no score unless #72 passes its frozen weather gates and key-only preflight; informational only | branch `codex/r1-r6-operator-aware-market-rps-v1`, task #89; see `AMENDMENT_001_PREFLIGHT_NAMEERROR_FIX.md` |
| `r1_r7_composite_market_rps_v1/` | Conditional RPS screen of frozen task #59 on 31,412 existing market decisions | NO_SCORE because #59 failed its original weather gate; task #69 did not load market rows or produce an RPS result | branch `codex/r1-r7-composite-market-rps-v1` at `f8410aa`, task #69 |
| `r1_online_width_market_rps_v1/` | Key-only coverage preflight for frozen #45 online-width output against the 31,412-row market panel | NO_SCORE: only 29,979 market keys covered; 1,433 KLAX keys missing. No market outcomes or RPS values used | branch `codex/r1-r7-composite-market-rps-v1`, task #77 |
| `r1_online_width_c1_fallback_market_rps_v1/` | Full-panel screen of saved #45 width with C1 fallback on the exact 1,433 missing KLAX keys | NO_ADVANCE: candidate improved B+C1 fallback by 0.000823 RPS but missed the 0.001 practical gate and remained 0.031171 worse than midpoint; zero of eight station gains vs midpoint; tails regressed | branch `codex/r1-r7-composite-market-rps-v1`, task #78 |
| `r1_r5_hrrr_path_market_rps_v1/` | Saved #51 HRRR path candidate plus exact C1 fallback on the 31,412-row panel | NO_ADVANCE: candidate improves matched B by 0.001674 RPS but remains 0.030320 worse than midpoint, loses at all stations, and fails the open-tail market gate; exposed development only | branch `codex/r1-r7-composite-market-rps-v1`, task #79 |
| `r1_exact_time_midpoint_temperature_v1/` | Global past-only temperature scaling of six-category exact-time midpoint PMFs on 2,416 held-forward decisions | NO_ADVANCE: candidate-minus-market RPS `-0.000334` (95% CI `[-0.000710, +0.000055]`), below the practical effect gate and not significant; execution-budget deviation recorded, exposed ACIS-proxy development only | branch `codex/r1-r7-composite-market-rps-v1`, task #82 |
| `r1_r7_prequential_market_weather_pool_v1/` | Past-only R7 #53 arithmetic pool with exact-time midpoint on 10,652 rows; 762 midpoint fallbacks | NO_ADVANCE: all-row RPS delta `-0.000101` (95% CI `[-0.000244, +0.000038]`), missing practical and interval gates; #53-only fallback policy is `+0.022503` worse than midpoint; exposed, correlated development only | branch `codex/r1-r7-weather-market-pool-v1` at `5ae388b`, task #85 |

| `r1_r7_disagreement_overlay_v1/` | Frozen past-only high-disagreement #53 overlay on the exact-time midpoint panel | REJECTED: all-row RPS worsened `+0.003982` (95% CI `[+0.002216, +0.005912]`), matched-only worsened `+0.004203`, and zero of eight stations improved; exposed correlated proxy development only | branch `codex/r1-r7-disagreement-overlay-v1` at `400c214`, task #86 |
| `r1_r7_station_aware_pool_v1/` | Fixed continuous partial-pooling of station-specific #53 weather weights against the exact-time midpoint | INCONCLUSIVE / NO ADVANCE: all-row RPS delta `-0.000029` (95% CI `[-0.000167, +0.000106]`), practical gate missed and only 3/8 stations improved; #53-only fallback policy remains `+0.022503` worse; exposed correlated development only | branch `codex/r1-r7-station-aware-pool-v1` at `9d9d8a5`, task #88 |

## Index update rule

Add an entry when an experiment changes `PROJECT_STATUS.md`, `DECISIONS.md`, or
`NEXT_ACTIONS.md`. Keep detailed methods, metrics, hashes, and limitations in
the experiment directory. Never replace a negative report merely because a new
experiment supersedes its decision.
