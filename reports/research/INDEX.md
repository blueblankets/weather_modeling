# Research Evidence Index

Status: **CANONICAL LOCATOR**
As of: **2026-10-30**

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
| `ndfd_edited_maxt_c1b_v1/` | NDFD forecaster-edited Daytime Maximum source; frozen C1+B eight-station targets | Source/parser feasibility; historical inventory covers 2,267/2,267 embedded issue dates (2020-04-16 to 2026-06-30), 108,094 exact keys / 345.55 GB, with 23 folder-date offsets. Full parser/capture-timing audit `capture_audit_asof_20261030T045300Z.json` passed for 53 objects (165.47 MB) on a 171-entry ledger through poll 169; all objects were reparsed, tail `4d5496107bc2c4c25d538fbffe8587577d8e32e25adfe8ba7406d628e3252fa0`. Poll 171 added no object; hash-only audit `capture_audit_asof_20261030T045740Z.json` verified 53 objects on the 172-entry ledger (tail `927b875ae0fbbdc0cf743c973b11c6e1dcb9ba0cde458b1b973ed0f1ffdc6dc7`). PID 5548 was responding at 04:57:28Z; no restart or lock change. Five Oct 29 Modern Standby gaps remain. The 1,272-row Oct 29–Nov 1 alignment maps all intervals unambiguously; 22/1,072 comparable values changed across six of 52 transitions, with one transition lacking comparable intervals. Band-1 duration ranges from 2.5 to 12 hours; bands 2–3 are 12 hours in this sample. Nineteen of 53 GET receipts preceded GRIB reference time by 1.16–18.87 minutes; local receipt remains the cutoff. The Oct 30 audit found 424/424 receipts before interval start, none during or after. For Oct 29, strict local-receipt gating selected an issue for all 456/456 grid decisions (10 issue objects, nine switches per station); only 132 decisions selected a 12-hour interval (the others span 2.5–9.5 hours), with phase before/during/at-or-after decision in 44/378/34 rows. Metadata manifest `prospective_event_source_metadata_asof_20261030T045740Z.json` records 404 for all eight Oct 31 tickers at 04:57:40Z–04:57:43Z; the earlier local DNS failure returned no Kalshi response. No prices, payouts, or outcomes were requested. Exact settlement/source-version gates remain open; no score. See `ASOF_DECISION_FEATURE_AVAILABILITY.md`, `INTERVAL_ALIGNMENT_AUDIT.md`, and `SOURCE_FEASIBILITY.md` | branch `codex/ndfd-edited-maxt-c1b-v1` |
| `ndfd_edited_maxt_c1b_v1/capture_audit_asof_20261030T050846Z.json` | Hash-only integrity of prospective NDFD capture at 05:08Z | **PASS** — 53 objects / 165,465,565 bytes on the 174-entry ledger; one UTC date finalized, five Oct 29 missed-as-of keys; source-only, no score | branch `codex/ndfd-edited-maxt-c1b-v1` |
| `ndfd_edited_maxt_c1b_v1/` | Poll 174 capture, 54-object parser recheck, cycle-clock and fixed-LST alignment | **PASS** — 54 objects / 168.57 MB; 1,296 unambiguous rows across Oct 29–Nov 1; local receipt precedes GRIB reference time for the latest issue; source-only, no score | branch `codex/ndfd-edited-maxt-c1b-v1` |
| `ndfd_edited_maxt_c1b_v1/` | Post-gap and subsequent poll refresh, 72-object full reparse, current alignment, and Oct 31 metadata-only retry | **PASS** — 72 objects / 224.61 MB on 199 ledger entries after two empty polls; three poll-177 receipts preserve their post-gap times; the next nine objects were received at 14:21Z; 1,728 unambiguous rows; shell metadata retry failed local DNS, but browser-rendered metadata named TWC for all eight Oct 31 events; raw bodies and exact rules remain uncaptured; source-only, no score | branch `codex/ndfd-edited-maxt-c1b-v1` |
| `settlement_aware_discrete_head_v1/` | Corrected C1, 31,412 decisions / 840 station-dates | **REJECT** — pooled RPS improved, but KMSY and tail safeguards failed; no center stage followed | local branch `codex/settlement-aware-discrete-head-v1` at `333b7c2`, clean and two commits ahead; report and 48.7 MB predictions artifact await safe owner handoff |
| `ndfd_edited_maxt_c1b_v1/CONTRACT_OUTCOME_TARGET_DESIGN.md` | Proposed distinction between weather-source accuracy and exact Kalshi contract-outcome targets; official historical-market cutoff and candlestick quote limits reviewed | Unadopted design question; current source-only/no-score and #24 lineage gates unchanged; candles lack quoted depth and do not prove fills | branch `codex/ndfd-edited-maxt-c1b-v1` |
| `legacy_openmeteo_validity_v2/` | legacy rolling-ridge input construction | Causal benchmark hard drop due post-decision full-day maxima | completed branch history; integration pending |
| `weather_vs_kalshi_authoritative_benchmark_v1/` | corrected C1/Kalshi informational RPS on 31,412 decisions and 840 station-dates | C1 RPS 0.08820 is authoritative; one-degree-shifted mapping prohibited | main |

## Index update rule

Add an entry when an experiment changes `PROJECT_STATUS.md`, `DECISIONS.md`, or
`NEXT_ACTIONS.md`. Keep detailed methods, metrics, hashes, and limitations in
the experiment directory. Never replace a negative report merely because a new
experiment supersedes its decision.
