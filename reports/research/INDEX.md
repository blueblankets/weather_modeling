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
| `ndfd_edited_maxt_c1b_v1/` | NDFD forecaster-edited Daytime Maximum source; frozen C1+B eight-station targets | Source/parser feasibility pass; historical inventory covers 2,267/2,267 embedded issue dates (2020-04-16 to 2026-06-30), 108,094 exact forecast keys / 345.55 GB, with 23 folder-date offsets. Prospective capture has 49 objects (153.03 MB) and 144 ledger entries; full parser reparse verified all 49 objects after the 02:55:53Z receipt. Five Oct 29 keys missed during Modern Standby remain explicit gaps. Snapshot `interval_alignment_asof_20261030T025724Z.jsonl` (SHA-256 `5b4383b4a8be582c856170281fbd213b0939d9ff84fb59269d3e4a91fab6ac04`) maps 1,176 rows across Oct 29–Nov 1 (344/392/392/48). Across 48 transitions, 22/976 comparable values changed in six transitions; the latest issue added no changes among 24 overlapping cells. For Oct 30, all 392 captured station-band rows were received before interval start. In the first 49 objects, 15 GET receipts preceded GRIB reference time by 1.16–16.75 minutes; local receipt remains the as-of cutoff. The raw-data estimate is 11.24 GB at the historical median rate and 12.16 GB conservatively, below the 20 GB cap. Exact event rules, settlement-source/revision binding, and authorized TWC access remain open. No predictive score. Latest full audit `capture_audit_asof_20261030T025724Z.json` SHA-256 `3f042f426b36c2a728a06df054035a60b8e3b09f89a4b89d6faa984f9ceb2f72`; cycle-clock audit `grib_cycle_clock_audit_asof_20261030T025724Z.json` SHA-256 `a88c5950ca3cb1eb3b92f0fe1605374d097b323885403764b1a03ce2b563aca5`; timing artifact `receipt_interval_timing_asof_20261030T025724Z.json` SHA-256 `0a0135c4450aa8731f27c42bf4d2ea2d06f86899702a07640cfd0c276bf1162e`. See `INTERVAL_ALIGNMENT_AUDIT.md` and `SOURCE_FEASIBILITY.md` | branch `codex/ndfd-edited-maxt-c1b-v1` |
| `ndfd_edited_maxt_c1b_v1/CONTRACT_OUTCOME_TARGET_DESIGN.md` | Proposed distinction between weather-source accuracy and exact Kalshi contract-outcome probability targets for a future NDFD test | Unadopted design question; current source-only/no-score and #24 lineage gates unchanged | branch `codex/ndfd-edited-maxt-c1b-v1` |
| `legacy_openmeteo_validity_v2/` | legacy rolling-ridge input construction | Causal benchmark hard drop due post-decision full-day maxima | completed branch history; integration pending |
| `weather_vs_kalshi_authoritative_benchmark_v1/` | corrected C1/Kalshi informational RPS on 31,412 decisions and 840 station-dates | C1 RPS 0.08820 is authoritative; one-degree-shifted mapping prohibited | main |

## Index update rule

Add an entry when an experiment changes `PROJECT_STATUS.md`, `DECISIONS.md`, or
`NEXT_ACTIONS.md`. Keep detailed methods, metrics, hashes, and limitations in
the experiment directory. Never replace a negative report merely because a new
experiment supersedes its decision.
