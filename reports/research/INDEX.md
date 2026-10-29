# Research Evidence Index

Status: **CANONICAL LOCATOR**
As of: **2026-10-29**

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
| `ndfd_edited_maxt_c1b_v1/` | NDFD forecaster-edited Daytime Maximum source; frozen C1+B eight-station targets | source/parser feasibility pass; historical inventory covers 2,267/2,267 embedded issue dates (2020-04-16–2026-06-30), 108,094 exact forecast keys / 345.55 GB, with 23 folder-date offsets; prospective receipt-timestamped capture has 35 objects (109.40 MB) and 86 ledger entries; the 17:28Z alignment snapshot reverified all 35 raw hashes and maps 840 rows to Oct 29–31; latest KATL same-day interval is 6.5h; 10/728 comparable adjacent values changed in two earlier transitions, with no new change in the latest issue. The last full listing audit at 17:00Z passed before that issue; the 17:28Z poll found one new key. Local receipts and issue time remain distinct, and archival metadata does not prove first availability. General Help says daily highs use final NWS CLI; Oct 29 rules and Oct 30 Kalshi metadata name TWC; the TWC portal describes airport METAR observations, while developer daily summaries are separate products. Exact event rules, point, daily operator, and outcome revisions remain required. Oct 29 is price-exposed and excluded from future holdouts; no predictive score. See `INTERVAL_ALIGNMENT_AUDIT.md` and `SOURCE_FEASIBILITY.md` | branch `codex/ndfd-edited-maxt-c1b-v1` |
| `legacy_openmeteo_validity_v2/` | legacy rolling-ridge input construction | Causal benchmark hard drop due post-decision full-day maxima | completed branch history; integration pending |
| `weather_vs_kalshi_authoritative_benchmark_v1/` | corrected C1/Kalshi informational RPS on 31,412 decisions and 840 station-dates | C1 RPS 0.08820 is authoritative; one-degree-shifted mapping prohibited | main |

## Index update rule

Add an entry when an experiment changes `PROJECT_STATUS.md`, `DECISIONS.md`, or
`NEXT_ACTIONS.md`. Keep detailed methods, metrics, hashes, and limitations in
the experiment directory. Never replace a negative report merely because a new
experiment supersedes its decision.
