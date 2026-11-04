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
| D013 | Parallel experiment owners can complete their full research cycle on isolated `codex/...` branches, but cannot self-promote; confirmation requires an independent audit and genuinely inaccessible sealed/future evidence. | Proposed governance on isolated branch 2026-10-28; **not merged** | `WORKFLOW.md` defines a shared SQLite board, precommitted registry, protection checks, evaluator-only rotation, and a mock-only integration surface. A local mock is not a secure holdout. |
| D014 | Keep the fixed C1+B width as the accepted comparator until independently confirmed prospective evidence justifies a new uncertainty calibration. | Branch-only development interpretation, 2026-11-04; not adopted | Task #45's preregistered online station/time-band width passed exposed OOF weather CRPS, but midday worsened and exact label/source/market gates remain open. Preserve `researcher4_online_width_v1/REPORT.md` and the opt-in shadow-only adapter without treating the gain as production skill. |
| D015 | Do not promote a composition of an upstream component that fails its own registered training protocol solely because the combined historical CRPS improves. | Branch-only experimental interpretation, 2026-11-04; no model promotion | Task #50's predeclared no-fit #42-center/#45-width logistic composition scores 0.883200F versus B 0.913720F on exposed data, passing incremental numerical gates. Independent #46 found that #42 used in-sample versus registered OOF ridge residual targets and #42 is rejected; exact future label/source/market confirmation remains absent. See `researcher7_composite_center_width_v1/REPORT.md`. |
| D016 | Preserve the time-purged prequential nonlinear center plus chronological width combination as a distinct stronger-mechanism research candidate, pending independent source and future outcome gates. | Branch-only development outcome 2026-11-04; no deployment decision | Task #53 at `codex/researcher7-prequential-width-v1` scores 0.888662F versus frozen B 0.913720F and versus both #48/#45 individual components, with predeclared paired station/date CIs below zero and safety pass; #48 review, historical feature timing and exact Kalshi settlement labels are unresolved. |

## Reversal procedure

A decision may be reversed only by a new entry that names the superseded ID,
links an audited evidence artifact, states what new information changed the
conclusion, and updates `PROJECT_STATUS.md` and `NEXT_ACTIONS.md`.
