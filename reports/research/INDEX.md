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
| `researcher5_nonlinear_c1b_v1/` | eight stations, 42,657 exposed 2026 B OOF decisions; source and nonlinear shadow follow-up | Independent #46 replay confirms −0.016888°F CRPS for the implemented model but preregistration compliance FAIL: booster residuals in-sample despite registered out-of-sample mechanism. **REJECT as registered promotion candidate**, retain shadow research control; source receipts, exact settlement and 75 new dates unavailable (`INSUFFICIENT_COVERAGE`) | `codex/researcher5-nonlinear-c1b-v1` (task #42), not integrated |
| `researcher5_hrrr_path_gate_v1/` | preregistered physically gated HRRR issued-forecast future-path correction on B; all 28 folds, 42,657 exact previously exposed B keys, 8 stations | Frozen B CRPS 0.91372024°F → candidate 0.89777153°F, −0.015949°F (1.75%); 6/8 station improvements, original numeric/tail gates PASS but 11 folds regress. Seven-date-block CI remains negative. **Development-only ADVANCE_FRESH_CONFIRMATION_ONLY**, 0 fresh source-certified dates, no operational promotion or trading claim; explicit post-score shadow transfer only | `codex/researcher5-hrrr-path-gate-v1` (#51), not integrated |
| `researcher5_hrrr_signed_geometry_v1/` | new precommitted interaction of issued HRRR signed path and remaining-high displacement from GFS/GEFS on original B cal/test key universe | **REJECT #56**. Paired CRPS −0.002506°F (95% CI [−0.004850,−0.000374]°F) misses required −0.010°F, 5/8 station gains, KSEA safety failure, seven-date block CI crosses zero. Independent 62,472-key label-free cycle/source reconstruction passed on pinned historical caches; no actual receipt or settlement certification | `codex/researcher5-hrrr-signed-geometry-v1` (#56), not integrated |
| `researcher5_nwp_ensemble_dress_v1/` | no-fit equal-weight mean-centered within-row issued NWP forecast mixture with unchanged frozen B logistic component scale on original 42,657 B keys | **REJECT #63**. B CRPS 0.913720°F vs mixed 0.929792°F; candidate-minus-B **+0.016072°F** (95% date CI [+0.011685,+0.020476]°F), 0/8 station improvements, 24/28 regressing folds, Brier 65/75/85/95 all regress. Serial-date block CI likewise favors frozen B; no fresh data or promotion | `codex/researcher5-nwp-ensemble-dress-v1` (#63), not integrated |
| `researcher5_hrrr_calibration_split_v1/` | New preregistered chronological earlier-T head fit plus last-ten-V date activation rule on original #51 issued-HRRR path, all 28 accepted frozen B folds and 42,657 exact keys | **REJECT #64**: B CRPS 0.913720→#64 0.904999°F, delta **−0.008721°F** (95% station/date CI [−0.011050,−0.006403]°F); 6/8 station improvements, 9/28 active folds, only one adverse fold, original station/tail and added fold risk guards pass but practical −0.010°F fails. 37,139 exact B fallback rows; no new source-certified events, market evidence or promotion | `codex/researcher5-hrrr-calibration-split-v1` (#64), not integrated |
| `researcher5_hrrr_cloud_moist_path_v1/` | #68 preregistered same-issued-cycle *HRRR_supp* future cloud-cover evolution and dewpoint-depression change with the original B 28-fold/42,657 historical test set; 62,472 original source keys | **REJECT #68:** B 0.913720→0.904740°F, −0.008980°F (95% date CI [−0.011149,−0.006894]°F) misses practical −0.010°F, KDEN/KSEA worsen, 9 adverse folds; historical issue only assumed, source/settlement uncertified, exact B unchanged | `codex/researcher5-hrrr-cloud-moist-path-v1` at `dbc233c`, separate branch not integrated |
| `researcher5_hrrr_thermal_curvature_v1/` | #71 **independently preregistered before #68 scored outcome**: new hourly *issued HRRR temperature* heat-rate/plateau changes under original physical gate, all 28 B test folds/42,657 keys, 62,472 hashed source rows | **REJECT #71:** B 0.913720→0.906307°F, −0.007413°F (95% station/date CI [−0.009224,−0.005700]), misses practical −0.010°F, KDEN/KSEA point regress and 9 folds worsen. 30,053 exact B fallback. Complete saved no-fit output audit PASS, but a partial score invocation was interrupted before saved outputs and unchanged scorer was rerun: strict one-attempt caveat. Historical source first receipts and settlement unverified, no independent confirmation or promotion | `codex/researcher5-hrrr-thermal-curvature-v1` (#71), not integrated |

## Index update rule

Add an entry when an experiment changes `PROJECT_STATUS.md`, `DECISIONS.md`, or
`NEXT_ACTIONS.md`. Keep detailed methods, metrics, hashes, and limitations in
the experiment directory. Never replace a negative report merely because a new
experiment supersedes its decision.
