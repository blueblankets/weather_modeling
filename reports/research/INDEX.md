# Research Evidence Index

Status: **CANONICAL LOCATOR**
As of: **2026-10-28**

This is a curated index of evidence that currently affects project decisions.
It is not a complete listing of every historical report. A report's verdict is
limited to its declared station, date, decision-time, target, and source scope.

| Evidence | Scope | Current interpretation | Integration state |
|---|---|---|---|
| `intraday_probability_forecast_adapter_v6/` | 96-month canonical forecast adapter | Full-history adapter complete and reusable | main |
| `intraday_probability_model_v5_operator_residual/` | eight-station mixed-intraday weather model | Current retrospective location comparator; not production | main |
| `intraday_probability_model_v5_conditional_width/` | frozen V5 location plus conditional scale | Development improvement; requires corrected/fresh confirmation | main |
| `intraday_kalshi_settlement_rule_audit_v1/` | captured station/series rules and payouts | Exact settlement sources/rules are station/version specific | main |
| `asos_daily_high_operator_audit_v1/` | official NWS/NCEI documentation for ASOS daily climate highs | General operator is the minute-updated rolling five-minute maximum over 00:00–23:59 LST; station archive/CLI parity and payout revision binding remain open | branch `codex/aviation-neighbor-metar-v1` |
| `nbm_native_feature_identity_repair_v1/` | KATL/KDEN/KLAX NBM development screen | Global acceptance failed; KDEN exploratory only | generated result not fully integrated |
| `weather_feature_priority_audit_v1/` | feature availability and prioritization | Residual-state families are hypotheses; seasonality not identified from half-year support | branch `a438e80` |
| `intraday_settlement_running_lower_bound_v1/` | V5 held-out decisions and exact-payout subset | Raw running max invalid as hard floor; reconstructed candidates soft-feature only | branch `f6de1e2` |
| `intraday_probability_residual_innovation_v2/` | exact 05:00, July-August 2026 | Universal HRRR residual not promoted; station diagnostics exploratory | branch `8b192fb` |
| `intraday_settlement_window_alignment_v1/` | eight-station observation/forecast/label window semantics and corrected V5 reruns | Fixed-LST membership accepted; main V5 gates pass with small score changes; NBM and Innovation V2 remain source-limited | main |
| `additional_forecast_collection_v1/` | free archived additional forecast sources | LAV adapter/plan active; live overnight-readiness evidence pending | branch `1c45151` |
| `aviation_neighbor_metar_v1/` | eight C1+B targets and 63 frozen neighboring stations | AWC-only history overlaps 0/42,657 parent keys. GHCNh confirms exact ICAO source IDs for 61/71 graph IDs; eight 2026 files are unavailable, one lacks target variables, and K1YT is unmatched. Exact ICAO FM15/FM16 source-223 QC-1 rows provide a documented archive-presence candidate pending owner freeze. Capture output advanced through cycle 5977428 at 23:01:07Z; the 24-hour session is incomplete and process liveness is unverified. The ledger has 367 pre-manifest and 374 post-manifest rows across 65 stations and all targets, with no post-manifest timestamp mismatches. The 5977425-to-5977427 numeric ID gap is consistent with five-minute epoch bucketing; two earlier polling gaps remain unresolved. Cycle 5977428 recovered an HTTP 504 with a successful same-group retry; this does not demonstrate resume. MADIS first-ingest documentation does not establish historical as-of availability: v4.7 notes describe receipt-time filtering as real-time only, and archive access requires a registered account. No score or market result; see `GHCNH_SOURCE_AUDIT.md`, `MADIS_ARCHIVE_FEASIBILITY.md`, and `AWC_CAPTURE_LINEAGE_AUDIT_20261028.md`. | owner branch `codex/aviation-neighbor-metar-v1-repo`; audit branch `codex/aviation-neighbor-metar-v1` |
| `legacy_openmeteo_validity_v2/` | legacy rolling-ridge input construction | Causal benchmark hard drop due post-decision full-day maxima | completed branch history; integration pending |
| `weather_vs_kalshi_authoritative_benchmark_v1/` | corrected C1/Kalshi informational RPS on 31,412 decisions and 840 station-dates | C1 RPS 0.08820 is authoritative; one-degree-shifted mapping prohibited | main |
| `prospective_paired_weather_market_confirmation_v1/` | live quote and frozen-shadow-input feasibility for eight weather-market stations | 48/48 public orderbooks returned for 2026-10-29, but no paired forecast keys or bound labels; old C1+B V1 75-date/90-day gate cannot be met from the next unmissed decision date; NO-GO for scoring | branch `codex/prospective-paired-weather-market-confirmation-v1` |

## Index update rule

Add an entry when an experiment changes `PROJECT_STATUS.md`, `DECISIONS.md`, or
`NEXT_ACTIONS.md`. Keep detailed methods, metrics, hashes, and limitations in
the experiment directory. Never replace a negative report merely because a new
experiment supersedes its decision.
