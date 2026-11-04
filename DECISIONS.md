# Project Decisions

Status: **CANONICAL DECISION REGISTER**
Last reviewed: **2026-11-04**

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
| D012 | C1 remains the comparator; the tested adaptive discrete-head and bounded soft-prior candidates are rejected. | Updated 2026-11-04 | The independently reconstructed discrete head improved pooled RPS but failed KMSY and tail safeguards; the audited soft-prior successor also failed both. Do not retune their exposed rows or proceed to a center change on either candidate. See `settlement_aware_discrete_head_v1/` and `settlement_distribution_representation_v2/` branch reports. |
| D013 | C1+B annual-cycle residual modulation v2 is not adopted and must not be retuned on its exposed 2023–2024 rows. | No advance 2026-11-04 | Frozen retrospective test lowered CRPS by `0.00583°F`, but missed the `0.01°F` gate, improved only five of eight stations, and KPHX regressed with a wholly adverse interval. It used ACIS proxy labels and no Kalshi prices; see `reports/research/c1b_seasonal_residual_modulation_v2/`. |
| D014 | Researcher 1's current assignment uses existing project data only; no new collection or source refresh. | User direction 2026-11-04 | Supersedes the pasted brief's external-data mandate for this assignment. This does not establish that project-wide collector processes are stopped or change their owners' worktrees. |
| D015 | Saved #53 improves weather CRPS over full-history C1 on exposed keys, but its #66 comparison overlaps R2's same-policy market-RPS screen and is not independent evidence. | Supplementary result 2026-11-04 | #66 delta `-0.03909°F` (95% date-block CI `[-0.04635, -0.03194]`) on 42,657 exact keys. R2's market screen reports C1-relative RPS `-0.004959` but midpoint-relative `+0.026705`; tail outcomes worsen `+0.004348`. No settlement-exact or executable edge; see #66 and R2 reports. |
| D016 | R7 #59's exact no-fit prequential center + online width + transferred skew composition is rejected under its frozen calibration safeguard; do not retune it on exposed folds. | No advance 2026-11-04 | CRPS fell to `0.873262°F`, but nominal central-90 coverage was `88.4614%` versus `90.4658%` for #53, worsening absolute calibration error by `1.0728` percentage points above the `1.0000`-point limit. R1 #69 consequently produced NO_SCORE. See task #59 result at `7955c0e`. |
| D017 | R6 #55 with C1 fallback is an exposed C1-relative RPS improvement only; it does not beat the midpoint or establish an edge. | Development result 2026-11-04 | Task #67 all-key RPS `0.082924` vs C1 `0.088204`, delta `-0.005280` (95% CI `[-0.007319, -0.003191]`), but midpoint delta `+0.026384` (95% CI `[+0.022984, +0.029985]`) and open-tail delta `+0.015346`. See `researcher2_r6_asymmetric_market_rps_v1/` at `c7ff797`. |

## Reversal procedure

A decision may be reversed only by a new entry that names the superseded ID,
links an audited evidence artifact, states what new information changed the
conclusion, and updates `PROJECT_STATUS.md` and `NEXT_ACTIONS.md`.
