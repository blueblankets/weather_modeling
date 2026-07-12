# Research Brief: Volume Tiebreaker Overlay on Unified EV Pipeline

## Mode

**New Direction** — Testing whether the validated buy_highest_vol pure-market signal, applied as a disciplined tiebreaker overlay on the final unified EV pipeline (v135/v136 baseline), produces additive PnL. Prior volume-EV fusion study used the older rolling Ridge standalone pipeline; delta_mu overlay (v136) was tested on the unified pipeline and failed. Volume is the next candidate.

## Hypothesis

Adding the buy_highest_vol bracket as a tiebreaker overlay on the unified EV pipeline — specifically, adding the volume-max bracket to the trade set ONLY when it is NOT already selected by the EV pipeline — produces additive PnL of at least +$30 (25% improvement over the $118.66 baseline) while passing all falsification criteria.

## Mechanism

1. **Information orthogonality**: Market volume reflects the aggregate consensus of all traders (including those with private information, local weather knowledge, and alternative forecast sources). The EV pipeline's edge comes from statistical temperature prediction. These are fundamentally different information sources.
2. **Agreement signal quality**: The prior fusion study (v114 era) found that when EV and volume select DIFFERENT brackets, the volume bracket is profitable (+$0.12/trade). When they agree, the volume bracket loses money (-$0.02/trade) due to ask-entry degradation. This suggests the volume signal is a genuine orthogonal edge that the EV pipeline doesn't capture.
3. **Execution cost structure**: The EV pipeline uses maker entry (1/3 spread inside) for its own trades. The volume tiebreaker uses taker entry (at ask). The tiebreaker must generate enough signal to overcome the ~1¢ taker cost penalty.
4. **Non-overlapping expansion**: On 47.5% of events, the volume signal selects a bracket the EV pipeline does NOT trade. Adding these brackets expands the trade set without diluting the existing EV selection.
5. **City-specific refinement**: The fusion study showed massive city variation in overlap (KLAX 26% → KPHX 68%). City-specific tiebreaker rules may improve results.

## New Evidence Trigger

The delta_mu overlay (v136) was tested on the unified pipeline and **failed comprehensively** (-$26.94 PnL destruction). The experiment_log.md explicitly recommends: "Next overlay to test: volume tiebreakers (v114, $+122 orthogonal signal)." This is the final remaining overlay candidate before moving to operational deployment. The fusion study (v114 era) used the older standalone rolling Ridge pipeline; this test uses the proper unified pipeline baseline ($118.66, ECDF + city subsets + inside-spread maker execution).

## Prior Repo Artifacts Consulted

1. `reports/research/signal_fusion_ev_volume/analysis_report.md` — Prior EV+volume fusion study ($+122.31 additive, 47.5% non-overlap)
2. `reports/research/delta_mu_overlay_unified_pipeline/analysis_report.md` — v136 delta_mu overlay test (failed, -$26.94)
3. `reports/research/unified_ev_pipeline/analysis_report.md` — v135 unified pipeline full results ($118.66, 644 trades)
4. `reports/research/pure_market_bracket_selection_7cities/analysis_report.md` — buy_highest_vol standalone validation (+$237.94 on 20 cities)
5. `strategies/weather_modeling/experiment_log.md` — Experiment tracking (lines 1445, 1526)
6. `strategies/weather_modeling/unified_ev_pipeline/status.md` — Strategy status with next actions
7. `scripts/research/ev_pipeline_unified.py` — Unified pipeline code (1312 lines)
8. `scripts/research/signal_fusion_ev_volume.py` — Prior fusion analysis
9. `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` — Market data (19,507 rows)
10. `reports/research/unified_ev_pipeline/full_stack_trades.csv` — Unified pipeline trade output
11. `reports/research/market_microstructure_delta_mu/analysis_report.md` — v114 microstructure features for KNYC (67% DirAcc)

## Source Register

Minimum: 15 substantive sources. Target: 20-25.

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
| 20 | strategies/weather_modeling/experiment_log.md line 1445, 1526 | Repo Log | "Add volume tiebreakers (v114) as the next improvement to test" | Direct instruction from prior completion | Simple todo item | This experiment is executing the stated next action |

### Challenging Sources (minimum 3 that complicate the hypothesis)

| # | URL or repo path | Type | Extracted challenge | Why it complicates H2 |
|---|---|---|---|---|
| C1 | reports/research/information_void_market_making/analysis_report.md | Repo Report | Low-volume periods show lower adverse selection (7.3% vs 7.9%) but ALSO lower fill rates (44.3% vs 48.6%) | The volume signal may be most valuable on high-volume days — but those days also have the most competition. On low-volume days, the volume signal may be unreliable. |
| C2 | reports/research/delta_mu_overlay_unified_pipeline/analysis_report.md | Repo Report | Three delta_mu approaches tested and all failed to be additive to the unified pipeline | If delta_mu (a meteorology-based signal) wasn't orthogonal, why would volume (a market-based signal) be orthogonal? The pipeline may already capture all available signal. |
| C3 | reports/research/signal_fusion_ev_volume/analysis_report.md | Repo Report | 52.5% overlap rate — signals agree more than they disagree | If overlap is similarly high with the unified pipeline, the additive benefit may be much smaller than the prior +$122 estimate. The unified pipeline's ECDF selection could further increase overlap. |
| C4 | reports/research/pure_market_bracket_selection_7cities/analysis_report.md | Repo Report | buy_highest_vol has ask-entry PnL of only +$96.99 on core 13 vs EV pipeline's +$1,580.51 | The volume signal is 16x weaker than the EV signal. As a tiebreaker overlay, its contribution may be negligible or negative after execution costs. |

### Source Count Summary
- **Total substantive sources**: 20, with 4 challenging
- **Mechanism/settlement/meteorology/microstructure/data-generation sources**: 7 (#9, #10, #11, #14, #17, #18, #19) ≥ 5 ✓
- **Challenging/complicating sources**: 4 ≥ 3 ✓
- **Repo artifacts**: 14 (#1-#8, #12, #13, #15, #16, #19, #20)

## Falsification Criteria

F1 (Additive PnL): Volume tiebreaker overlay must produce combined PnL > $118.66 (unified pipeline alone). If combined PnL ≤ $118.66, the overlay adds no value.

F2 (Overlap < 60%): The volume signal must select brackets NOT in the EV trade set for at least 40% of events. If overlap > 60%, orthogonality is insufficient for additive benefit.

F3 (City generality): At least 5/13 core cities must show positive contribution from the volume tiebreaker. If fewer than 5, the effect is localized.

F4 (Placebo — reversed volume): Shuffling volume labels within each event must produce combined PnL near zero (p > 0.50). If shuffled volume produces similar PnL, the signal is not volume-driven.

F5 (Disagreement rule validates): For events where EV and volume disagree, the volume bracket must have positive average PnL (replicating the prior fusion study's key finding).

## Data Plan

### Primary data
- **Market data**: `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` — Full bracket-level data with volumes, prices, settlement results
- **EV pipeline trades**: `reports/research/unified_ev_pipeline/full_stack_trades.csv` — EV-selected brackets with maker PnL
- **Scope**: All 13 core KXHIGH cities, Jan-Jun 2026

### Analysis approach
1. Compute `buy_highest_vol` per event (bracket with max total_volume)
2. Compute `buy_second_highest_vol` per event (bracket with 2nd max volume — more orthogonal test)
3. Align EV pipeline trade set with market data by event_ticker
4. For each event, determine overlap or disagreement between EV and volume brackets
5. Test multiple overlay strategies:
   - **Simple add**: Add volume bracket to EV trade set regardless of overlap
   - **Disagreement add**: Only add volume bracket when NOT in EV trade set (from fusion study finding)
   - **City-specific**: Per-city overlap-refined rules
   - **Dual tiebreaker**: Buy 1st and 2nd highest volume brackets not in EV set
6. Compute combined PnL, compare to EV baseline
7. Run placebo test (shuffled volume labels)
8. Run per-city analysis

### Execution model
- Volume bracket trades use ask entry (buy YES at ask) to match the buy_highest_vol strategy
- EV pipeline trades use maker entry (1/3 spread inside) as in the unified pipeline
- Kalshi fee rate: 0.5% (0.005)

## Leakage Risks

1. **Volume at T-24h snapshot**: The volume data in the market CSV is total_volume at T-24h. If volume changes between T-24h and settlement, the T-24h volume signal is stale. However, the buy_highest_vol strategy was validated using exactly this data, so the same caveat applies.
2. **Lookahead from EV pipeline**: The unified pipeline's trade set uses the same T-24h prices. Both signals are computed from the same snapshot — no temporal leakage.
3. **Event ticker alignment**: Must correctly join on event_ticker (or city+event_date). The EV trade set may use a different event_ticker format.
4. **Price inversion**: EV pipeline uses maker entry (improves PnL). Volume signal uses taker entry (worse PnL). Combining the two PnL metrics must use consistent execution assumptions.

## Validation Split

- **Full-sample analysis**: All 13 core cities, all available events Jan-Jun 2026
- **Walk-forward**: Not applicable for this overlay (we're combining validated signals, not training a new model)
- **Per-city validation**: Each city's contribution must be individually reported
- **Placebo test**: 5000 permutations of shuffled volume labels within events

## Execution Constraints

1. **Taker entry**: Volume tiebreaker uses ask entry, which is ~1-2¢ worse than maker entry. The signal must overcome this execution cost penalty.
2. **Liquidity risk**: The highest-volume bracket may still have thin liquidity. Our PnL assumes fill at ask — real fills may be worse.
3. **Bracket count**: KXHIGH has ~10 brackets per event. The EV pipeline already selects 2-4 brackets. The volume tiebreaker adds 0-2 more.
4. **Capital allocation**: Adding more brackets per event increases capital deployment. Must verify max bracket count doesn't exceed liquidity limits.
5. **Operational complexity**: A two-signal fusion is more complex than a single pipeline. Must define clear priority rules for when signals conflict.
