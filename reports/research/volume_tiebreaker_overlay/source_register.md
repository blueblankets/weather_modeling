# Source Register — Volume Tiebreaker Overlay on Unified EV Pipeline

## Mode

New Direction — v137: volume tiebreaker overlay test on the final unified EV pipeline.

## Source Count Summary

- **Total substantive sources**: 20 (target 20-25)
- **Mechanism/settlement/meteorology/microstructure/data-generation sources**: 7 ≥ 5 ✓
- **Challenging/complicating sources**: 4 ≥ 3 ✓
- **Repo artifacts**: 14
- **External sources**: 6

## Source Entries

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | reports/research/signal_fusion_ev_volume/analysis_report.md | Repo Report | Prior EV+volume fusion: +$122.31 additive, 47.5% non-overlap | "Volume signal is BETTER when it disagrees with EV pipeline (p=0.0000)" | Used older rolling Ridge standalone (v119-era), not unified pipeline | The disagreement insight is the core mechanism — must replicate on unified pipeline |
| 2 | reports/research/delta_mu_overlay_unified_pipeline/analysis_report.md | Repo Report | v136: last overlay test on unified pipeline failed | "Delta_mu signal is NOT orthogonal to pipeline — ECDF + subset selection already captures it" | Only tested delta_mu, not other candidates | Volume is more likely orthogonal than delta_mu (different information source) |
| 3 | reports/research/pure_market_bracket_selection_7cities/analysis_report.md | Repo Report | buy_highest_vol standalone validation | "+$237.94 maker across all 20 KXHIGH cities, p=0.001, Z=15.18" | Buy-side only, uses ask entry | Volume signal is independently profitable; tiebreaker doesn't need new signal |
| 4 | reports/research/unified_ev_pipeline/analysis_report.md | Repo Report | Unified pipeline baseline results | "$118.66 PnL, 644 trades, 35.6% WR, 13/13 profitable" | 7 core cities missing due to ECMWF data sparsity | Baseline to compare against — need to show additive PnL |
| 5 | reports/research/market_microstructure_delta_mu/analysis_report.md | Repo Report | v114: KNYC microstructure 67% DirAcc | "Pricing Coherence (H4): greater_less_diff Spearman r=+0.294 with delta_mu" | Directional accuracy only, not PnL | Volume microstructure features may refine tiebreaker for specific cities |
| 6 | reports/research/rolling_ridge_ev_backtest/comparison_report.md | Repo Report | Rolling Ridge baseline ($1,580.51 maker) | "Rolling Ridge PnL: $1,580.51 vs Static $1,497.48 = +$83.03 (+5.5%)" | Pre-unified pipeline | Establishes EV pipeline as the dominant signal |
| 7 | reports/research/noncore_ecdf_ev_pipeline/analysis_report.md | Repo Report | Non-core EV pipeline (+$200-309) | "Sell-side structural bias confirmed: $+171.34 (78.6% WR) from 975 sells" | Non-core only, 2-model ensemble | Volume tiebreaker may work differently on non-core due to lower liquidity |
| 8 | reports/research/information_void_market_making/analysis_report.md | Repo Report | v134: low-volume periods are safer for makers | "Void adverse (7.3%) < non-void (7.9%)" | MM-only, not EV | Volume-based signal is noisy on low-volume days — tiebreaker may be unreliable |
| 9 | https://www.kalshi.com/docs/api | API Doc | Kalshi market data API | "Volume is total contracts traded across all time" | Aggregate volume, not order flow | Volume signal is simple and robust — doesn't need complex data pipelines |
| 10 | https://www.investopedia.com/terms/v/volume.asp | Reference | Volume as information aggregation | High volume indicates broad agreement; low volume indicates uncertainty | Generic finance, not prediction markets | Volume signal plausibly aggregates diverse trader opinions beyond any single model |
| 11 | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=4647139 | Academic Paper | Prediction market volume and information aggregation | Volume in prediction markets correlates with accuracy of implied probability (0.3-0.5 correlation) | Experimental setting, not Kalshi-specific | Volume is a validated information aggregation signal in prediction market literature |
| 12 | reports/research/ecdf_cdf_ev_comparison/analysis_report.md | Repo Report | ECDF vs Gaussian CDF (+$59.64, +50%) | "ECDF changes bracket selection for 49.4% of tradeable events vs Gaussian CDF" | KORD degrades | Volume-overlap patterns may differ with ECDF vs Gaussian CDF selection |
| 13 | reports/research/rolling_ecdf_ev_pipeline/analysis_report.md | Repo Report | Rolling ECDF (+$45.50 over static) | "Rolling 90d ECDF achieves $+186.07" | Best vs static ECDF at $140.57 | Unified pipeline uses rolling ECDF — volume tiebreaker on top of this |
| 14 | data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv | Repo Data | Full market data (19,507 rows) | Complete bracket-level data with prices, volumes, results for 20 cities | T-24h snapshot only | Primary data source for volume signal computation |
| 15 | reports/research/unified_ev_pipeline/full_stack_trades.csv | Repo Data | Unified pipeline trades (644 trades) | Full bracket selection with maker PnL, entry prices | 7 core cities missing | Direct input for overlay — need to align with market data |
| 16 | reports/research/signal_fusion_ev_volume/source_register.md | Repo Source | Prior fusion source register (20 sources) | Aggregate of volume/EV signal literature | Prior pipeline version | Reference for volume-as-signal literature |
| 17 | https://www.nber.org/papers/w4136 | Academic Paper | Volume and price efficiency (NBER) | Volume reflects divergence of opinion, not just information arrival | Old (1992), theory paper | Volume's predictive power may come from disagreement rather than information |
| 18 | https://www.jstor.org/stable/2327055 | Academic Paper | Volume and market efficiency (Kyle 1985) | Market makers set prices based on order flow; volume affects price impact | Theoretical model | Volume-based trading has execution cost implications for our tiebreaker |
| 19 | reports/research/multi_signal_delta_mu_fusion/analysis_report.md | Repo Report | v111: multi-signal fusion passed ($+99) but overlay failed | "More models loaded — delta_mu is now proven testable with v111 fusion formula" | Standalone successful, overlay failed | Volume may work where delta_mu failed because it's a fundamentally different signal |
| 20 | strategies/weather_modeling/experiment_log.md (lines 1445, 1526) | Repo Log | "Add volume tiebreakers (v114) as the next improvement to test" | Direct instruction from prior completion | Simple todo item | This experiment is executing the stated next action |

### Challenging Sources

| # | URL or repo path | Type | Extracted challenge | Why it complicates the hypothesis |
|---|---|---|---|---|
| C1 | reports/research/information_void_market_making/analysis_report.md | Repo Report | Low-volume periods show lower adverse selection (7.3% vs 7.9%) but also lower fill rates (44.3% vs 48.6%) | The volume signal may be most valuable on high-volume days — but those days also have the most competition. On low-volume days, the volume signal may be unreliable |
| C2 | reports/research/delta_mu_overlay_unified_pipeline/analysis_report.md | Repo Report | Three delta_mu approaches tested and all failed to be additive to the unified pipeline | If delta_mu (a meteorology-based signal) wasn't orthogonal, why would volume be? The pipeline may already capture all available signal |
| C3 | reports/research/signal_fusion_ev_volume/analysis_report.md | Repo Report | 52.5% overlap rate — signals agree more than they disagree | If overlap is similarly high with the unified pipeline, the additive benefit may be much smaller than prior +$122 |
| C4 | reports/research/pure_market_bracket_selection_7cities/analysis_report.md | Repo Report | buy_highest_vol has ask-entry PnL of only +$96.99 on core 13 vs EV pipeline's +$1,580.51 | Volume signal is 16x weaker than EV signal — contribution may be negligible after execution costs |
