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
| `researcher6_c1b_reliability_blend_v1/` | frozen C1/B, 42,657 OOF decisions across eight stations, 28 folds | Preregistered past-fold reliability blend failed: CRPS +0.00006161°F vs B, CI includes zero; no new feature or edge | branch `codex/researcher6-c1b-reliability-blend-v1`; not integrated |
| `researcher6_abc_stacking_v1/` | A/B/C frozen OOF distributions, identical 42,657 decisions and 28 folds | Tiny pooled gain −0.000298°F vs B fails practical/CI gates; KLAX exploratory benefit, KDEN regression; no edge or model adoption | branch `codex/researcher6-abc-stacking-v1`; not integrated |
| `researcher6_r5_clean_source_audit_v1/` | independent code/data/score replay of R5 nonlinear C1+B model on 42,657 exposed 2026 decisions | **Reproducibility PASS**: all 28 folds, 42,657 rows and −0.016888°F CRPS gain replicated from clean Git/data; SHA-pinned CRLF fix verified on fresh checkout. **Preregistration compliance FAIL**: in-sample, not declared out-of-sample, residual training. No fresh confirmation or market edge | branch `codex/researcher6-r5-clean-source-audit-v1`; independent audit, not integrated |
| `researcher6_prequential_residual_v1/` | task #48 new genuine past-only OOF residual booster on frozen 29-feature B; 42,657 paired decisions, 28 folds, 814 station-dates | **Development advance criteria PASS**: B 0.91372024→0.90175849°F CRPS, delta −0.01196175°F (1.31%), date bootstrap CI entirely negative, 6/8 stations better, station/tail gates pass. Saved-score audit exact; no source-certified future dates, candidate shadow disabled, not deployed | branch `codex/researcher6-prequential-residual-v1`; request independent promotion audit and fresh confirmation |
| `researcher6_asymmetric_logistic_v1/` | task #55 new median-preserving asymmetric logistic upper/lower temperature tail calibration on frozen B (three time bands, same 28 original folds, 42,657 keys) | **Development advance criteria PASS**: B 0.913720→0.890793°F CRPS (−2.51%), paired date CI wholly negative, all 8 station aggregate means improve, saved-row reconstruction exact. **90% coverage regresses 88.97→87.68%**, adverse folds exist. Secondary fixed #48+skew 0.883676°F is exploratory; no fresh confirmation/production/market edge | branch `codex/researcher6-asymmetric-logistic-v1`; separate independent review and prospective event/settlement gates pending |
| `researcher6_split_tail_coverage_v1/` | task #60 new 20/10 chronological calibration split for signed skew then separate lower/upper tail inflation; original B unchanged, all 42,657 keys, 84 station/fold/bands | **NO_ADVANCE**: B 0.913720→0.897810°F CRPS (−1.74%), restores nominal-90 interval coverage from #55 87.68% to 92.81%, but 10 adverse folds (registered max4), worst KBOS4 +0.08634°F; #55 remains better CRPS 0.890793°F. 18 bands have unsatisfied side targets and 6 fall back to B. No new weather data, prospective shadow disabled | branch `codex/researcher6-split-tail-coverage-v1`; negative risk/coverage calibration development evidence, no deployment |
| `researcher6_risk_robust_skew_v1/` | task #61 original B fixed center/scale, 3×10-date worst-block risk plus original-B calibration coverage guard, seven skew choices, 42,657 full original test keys | **NO_ADVANCE**: CRPS B 0.913720→0.896602°F (−1.87%) vs #55 0.890793°F; 90% coverage B 88.97%, #55 87.68%, new 88.65%. Eight adverse folds (registered max four) and KSEA station coverage loss >2.5pp vs B; all 42,657 saved scores, lower/upper tails and 28-fold chronology independently recompute exactly. No source-certified fresh data, shadow disabled. | branch `codex/researcher6-risk-robust-skew-v1`; negative exposed historical experiment |
| `researcher6_fixed_lower_tail_v1/` | task #65 fixed no-fit lower-side 1.20× scale only for original #55 negative signed skew, unchanged upper side and all #55 e≥0/B-fallback decisions; exact 42,657 B/#55/#48/#60/#61 original keys | **NO_ADVANCE**: B 0.913720→0.893593°F (2.20% lower CRPS), but #55 0.890793°F is better; coverage restored 87.68% (#55) → 89.58% and lower misses fall 9.03% → 7.13%, while upper miss remains exactly 3.29%. Five adverse B folds vs registered max four and relative #55 CRPS loss +0.002801°F. Exact no-refit saved CRPS/tail audit and synthetic-only disabled shadow; no new weather data or fresh confirmation. | branch `codex/researcher6-fixed-lower-tail-v1`; preserve historical negatives and B operational |

## Index update rule

Add an entry when an experiment changes `PROJECT_STATUS.md`, `DECISIONS.md`, or
`NEXT_ACTIONS.md`. Keep detailed methods, metrics, hashes, and limitations in
the experiment directory. Never replace a negative report merely because a new
experiment supersedes its decision.
