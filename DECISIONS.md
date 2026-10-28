# Project Decisions

Status: **CANONICAL DECISION REGISTER**
Last reviewed: **2026-09-11**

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
| D013 | Retrospective AWC METAR receipt/report timestamps do not by themselves prove first availability to a live decision process; confirmation requires locally captured inputs available by decision time. | Accepted 2026-10-28 | Neighbor METAR V1 keeps source receipt time separate from local first capture. Historical NCEI/AWC observations without audited availability lineage may support development only, not fresh confirmation. |
| D014 | For `aviation_neighbor_metar_v1`, coordinate proximity alone is not an ICAO-to-GHCNh identity proof; accept a source mapping only when the observation source-station ID confirms the frozen ICAO or when a separately audited station identity does. Never substitute the nearest station for unmatched K1YT. | Accepted for this experiment 2026-10-28 | `reports/research/aviation_neighbor_metar_v1/GHCNH_SOURCE_AUDIT.md`; captured station-list SHA-256 `ff451fafc8f251560029e9ed31ebf0f4d12a2ddd492516c0b166c3744cad182a`; exact ICAO source identity found for 61/71 graph IDs. This is an experiment-scoped mapping rule, not a project-wide station policy. |
| D015 | For `aviation_neighbor_metar_v1`, MADIS public documentation does not prove historical first-ingest timestamps or an as-of archive query. Do not score retrospective MADIS records as point-in-time available unless an already-authorized sample demonstrates those semantics. | Accepted for this experiment 2026-10-28 | `reports/research/aviation_neighbor_metar_v1/MADIS_ARCHIVE_FEASIBILITY.md`; surface overview's first-ingest statement is unresolved against the v4.7 real-time receipt-filter documentation, public archive columns, and registered-user access requirement. This does not rule out an authorized archive capability or apply to other products. |
| D016 | For ASOS-based daily CLI highs, the documented measurement operator is the maximum of the minute-updated rolling five-minute average over 00:00–23:59 LST; raw one-minute values, rounded five-minute METAR temperatures, and the midnight-LST `4s` remark are not exact substitutes. | Accepted as general ASOS operator guidance 2026-10-28; station label binding remains open | `reports/research/asos_daily_high_operator_audit_v1/REPORT.md`; NWS documentation defines the operator and DSM day, while Page 2 first-availability, station-specific QC, later CLI revisions, and Kalshi payout semantics still need evidence. |

## Reversal procedure

A decision may be reversed only by a new entry that names the superseded ID,
links an audited evidence artifact, states what new information changed the
conclusion, and updates `PROJECT_STATUS.md` and `NEXT_ACTIONS.md`.
