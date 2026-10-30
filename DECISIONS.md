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
| D012 | Keep C1 fixed while testing a predeclared distribution candidate before any center change; promotion requires station and tail safeguards. | Updated 2026-10-30 | The bounded soft-prior successor at `codex/settlement-distribution-representation-v2` (`775863a`) is rejected on exposed retrospective rows: KMSY RPS worsened `+0.00690` (95% CI `+0.00302` to `+0.01086`) and tail RPS worsened `+0.00475`, above its frozen `+0.001` materiality gate. No center change was run. This closes the tested candidate/scope only; it does not prohibit a distinct, preregistered future hypothesis with untouched confirmation. |
| D013 | The full historical LAV source archive has collector acceptance, but its first-publication availability is uncertified. | Accepted 2026-10-30 | Branch `codex/additional-forecast-collector-v1` at `92973ba` verifies all 2,304 source objects and schema-v2 extracts; `availability_certified=false`. Treat archive use as retrospective development only until a source-bound availability rule is demonstrated. |
| D014 | The tested intraday temperature trajectory-state TR V1 is not promoted. | Accepted 2026-10-30 | The frozen retrospective gate on exposed 2025-09-01 through 2026-06-29 dates missed its CRPS threshold, its confidence interval crossed zero, and KATL exceeded the station-degradation limit. Do not rerun or retune this feature family on exposed dates; any distinct successor needs a new hypothesis and untouched confirmation. Evidence: branch codex/intraday-temperature-trajectory-state-v1-resume at 572e55a, report and independent validation in reports/research/intraday_temperature_trajectory_state_v1/. |

## Reversal procedure

A decision may be reversed only by a new entry that names the superseded ID,
links an audited evidence artifact, states what new information changed the
conclusion, and updates `PROJECT_STATUS.md` and `NEXT_ACTIONS.md`.
