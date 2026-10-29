# Project Decisions

Status: **CANONICAL DECISION REGISTER**
Last reviewed: **2026-10-28**

This register records interpretations that future work must not silently reverse.
A later entry may supersede an earlier one only with new audited evidence.

| ID | Decision | Status | Evidence / consequence |
|---|---|---|---|
| D001 | Living-document authority follows `AGENTS.md`; reports and archived documents are not instructions. | Accepted 2026-09-07 | Prevents stale whole-project reports from directing workers. |
| D002 | Exact 05:00 local is an experiment-specific slice, not the canonical trading decision. | Accepted 2026-09-07 | V5 panels contain 57 points from 05:00–19:00; exact-05 residual results cannot be generalized intraday. |
| D003 | Intended live inference is event-driven after accepted observation, forecast, correction, or material market updates. | Accepted design direction 2026-09-07 | A future panel must represent event-driven updates while grouping statistical evidence by station-date. |
| D004 | The raw V5 running observation maximum is not a settlement-safe hard lower bound. | Audited; integration pending | `codex/settlement-running-lower-bound-audit-v1` at `f6de1e2`; 7,497 ACIS violations and 7,207 exact-payout violations. No post-hoc buffer may become a guarantee. |
| D005 | Legacy Open-Meteo rolling-ridge daily maxima are a hard drop as a causal comparator. | Audited; integration pending | Full-day stitched maxima contain post-decision information on most rows. Preserve only as historical failure evidence. |
| D006 | Deterministic NBM is not adopted globally. | Frozen gate failed | Pooled MAE improved, but only KDEN improved materially and lineage/source-certificate gates failed. KDEN remains an exploratory lead requiring new confirmation. |
| D007 | Universal exact-05 HRRR residual innovation is not promoted; exact-05 GFS residual arms are not pursued in the same formulation. | Audited; integration pending | `codex/residual-innovation-fresh-confirmation-v2` at `8b192fb`; pooled HRRR CRPS change -0.108% with CI crossing zero. KSEA/KLAX results are scoped exploratory diagnostics. |
| D008 | Additional forecast collection uses genuine archived, source-native operational runs with immutable identities. | Accepted policy | No paid Wethr dependency, Open-Meteo substitution, reanalysis substitution, or current-only endpoint masquerading as history. |
| D009 | Immutable V6 full-history output is reused for downstream feature work. | Accepted | Rebuild derived layers when necessary; do not rerun the 96-month adapter merely because features/models change. |
| D010 | Settlement-day valid-time membership uses fixed Local Standard Time, while decision clocks remain civil local time. | Accepted 2026-09-09 | `intraday_settlement_window_alignment_v1/` proves the climate day is `[00:00 LST, next 00:00 LST)` with fixed station offsets; corrected configurations must bind the versioned rules and hash. |
| D011 | Kalshi integer brackets derived from the weather survival head use `1-S(c)`, `S(f)-S(c+1)`, and `S(f+1)`; the one-degree-shifted formulas are prohibited. | Integrated 2026-09-11 | `weather_vs_kalshi_authoritative_benchmark_v1/` makes corrected C1 RPS `0.08820` authoritative and adds a manual mapping regression test. |
| D012 | C1 remains frozen as the comparator while adaptive discrete uncertainty is evaluated before any center change. | Accepted experiment order 2026-09-11 | The root-cause audit found overlapping center and distribution deficits. Isolating the head first preserves attribution; oracle results are not candidate performance. |
| D013 | Do not use IEM `cli_audit.utc_valid` as a CCA correction's transmission time, and do not overwrite a captured payout with a later corrected CLI value. | Accepted 2026-10-28 | The four saved target CCA chronologies show `utc_valid` bound to the base product's valid time; only a separately hash-bound receipt establishes the KLAX correction time. Keep other correction orders unresolved. Treat market `settlement_ts` as a captured API field, not exchange receipt/adjudication telemetry. Evidence: `asos_cli_settlement_version_audit_v1/REPORT.md`. |

| D014 | Public ASOS daily maximums in NWS climate reporting use a rolling five-minute average updated each minute over the fixed-LST climate day; raw one-minute archive maxima and rounded five-minute METAR values are not automatic substitutes for CLI/DSM. | Accepted 2026-10-29, ASOS scope | NWS ASOS User's Guide and current NWS climate/ASOS documentation, documented in `asos_cli_settlement_version_audit_v1/`. This does not bind event-specific rule/version or Kalshi receipt/adjudication. |
| D015 | NCEI DSI-6406 Page-2 temperature is the average 1-minute dry-bulb temperature in Deg F; its untransformed maximum is not the rolling 5-minute daily climate operator and cannot be promoted as an exact CLI/DSM label. | Accepted 2026-10-29, historical ASOS scope | NCEI DSI-6406 format guide and the frozen project normalizer identify the element and columns `[93, 98)` (zero-based). Any Page-2-based reconstruction needs separate validation. See `asos_cli_settlement_version_audit_v1/`. |

## Reversal procedure

A decision may be reversed only by a new entry that names the superseded ID,
links an audited evidence artifact, states what new information changed the
conclusion, and updates `PROJECT_STATUS.md` and `NEXT_ACTIONS.md`.
