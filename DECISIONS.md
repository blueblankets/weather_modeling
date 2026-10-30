# Project Decisions

Status: **CANONICAL DECISION REGISTER**
Last reviewed: **2026-10-30**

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
| D013 | For the NDFD `YGUZ98_KWBN` archive inventory, group issue dates by the exact 12-digit key timestamp; do not substitute the S3 folder date or `LastModified`. This is source-specific and does not establish first-public availability. | Accepted for NDFD source inventory 2026-10-29 | 108,094 exact keys cover all 2,267 requested embedded issue dates; 23 keys are filed one or two days after the embedded date. The sample key matches its WMO header. See `data/derived/ndfd_edited_maxt_c1b_v1/archive_key_coverage_asof_20261029.json` and `reports/research/ndfd_edited_maxt_c1b_v1/SOURCE_FEASIBILITY.md`; first-public timing and historical header validation remain open. |
| D014 | The tested settlement-aware discrete head V1 is rejected; do not proceed to its planned center-change stage or repeat the same head on exposed evidence. C1 remains the comparator. | Audited branch-only REJECT; integration pending safe handoff | Existing branch `codex/settlement-aware-discrete-head-v1` at `333b7c229b4b381e850e6809460056673c6d649b`; `FINAL_AUDIT.json` SHA-256 `fe6f7a43442e63427ddd0daf01f6b9b01efd45f61ddf12531c10866482b60617`. Audit checks pass, but KMSY candidate-minus-C1 RPS is +0.01459 (95% CI +0.00992 to +0.01895) and tail RPS worsens +0.01195. Preserve the clean two-commit-ahead tree and its 48.7 MB prediction artifact for owner/data-safety handoff; do not copy or cherry-pick it. |
| D015 | For NDFD `YGUZ98_KWBN` MaxT, derive each valid interval from that object's GRIB start and end metadata; do not assume every band is a 12-hour or full fixed-LST daily maximum, and do not use it as a settlement-safe hard floor. | Accepted for the audited Oct 29–30, 2026 capture only | The 52-object interval audit finds band-1 durations of 2.5–12 hours across issue cycles, while bands 2–3 are 12 hours in this sample. In the bounded Oct 29 selector, only 132/456 decision rows select a 12-hour band-1 interval; the remaining 324 span 2.5–9.5 hours. See `ASOF_DECISION_FEATURE_AVAILABILITY.md` and the alignment artifact `interval_alignment_asof_20261030T041404Z.jsonl` (SHA-256 `e554c4c92b01e318369ca08bf4988ef4c0c1d3bfe568edbd0a6b694d83ccc352`); full parser audit passed for 52 objects / 162,354,454 bytes. Source-specific, not a project-wide model rule. |

## Reversal procedure

A decision may be reversed only by a new entry that names the superseded ID,
links an audited evidence artifact, states what new information changed the
conclusion, and updates `PROJECT_STATUS.md` and `NEXT_ACTIONS.md`.
