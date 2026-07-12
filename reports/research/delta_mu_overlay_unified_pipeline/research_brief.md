# Research Brief — Delta_mu Fusion Overlay on Full Stack Unified EV Pipeline

## Mode
**New Direction** — Testing the v111 multi-signal delta_mu fusion overlay ($+99 standalone PnL) as a Kelly-style position sizing adjustment on top of the fully integrated unified EV pipeline (v135, $118.66). Plus closing the deferred C5 fee sensitivity gate.

## Hypothesis
Adding the validated multi-signal delta_mu fusion overlay (v111) as a confidence-weighted Kelly sizing adjustment on top of the full unified EV pipeline (v135) produces total combined PnL of at least $+135 (baseline $118.66 + ~$16 minimum additive edge), and passes all 5 falsification criteria (C1-C5) outright — including C4 (all placebos) and C5 (fee sensitivity) which were previously Partial/Deferred.

## Mechanism
The unified EV pipeline selects the highest-EV bracket per event. The delta_mu fusion model predicts when the market's implied temperature (mu_k) is wrong by >0.5°F. These are orthogonal:

1. **Bracket selection** (EV pipeline): Which bracket to trade based on ensemble temperature + CDF probability.
2. **Sizing overlay** (delta_mu fusion): How much conviction to have — when the market is demonstrably wrong about the temperature, the ensemble's probability estimate should be trusted more.

The overlay works by:
- When |predicted_delta_mu| > 0.5°F, increase the trade's effective EV by a confidence multiplier
- When predicted_delta_mu direction agrees with the trade direction (e.g., buy YES when market under-estimates temp), boost confidence further
- This is Kelly-optimal: higher conviction on high-signal events, baseline sizing on low-signal events

Since the overlay adjusts sizing, not bracket selection, and the delta_mu signal is orthogonal to the ensemble temperature prediction (the ensemble predicts temperature from NWP models; delta_mu predicts market error from price + error features), the edge should be additive.

## Prior Repo Artifacts Consulted
1. `reports/research/unified_ev_pipeline/analysis_report.md` — Full stack pipeline results
2. `reports/research/multi_signal_delta_mu_fusion/analysis_report.md` — v111 fusion results ($+99)
3. `reports/research/signal_fusion_ev_volume/analysis_report.md` — Prior successful overlay
4. `scripts/research/ev_pipeline_unified.py` — Existing unified pipeline code
5. `scripts/research/multi_signal_delta_mu_fusion.py` — Existing fusion code
6. `strategies/weather_modeling/unified_ev_pipeline/status.md` — Strategy status
7. `reports/research/unified_ev_pipeline/summary_results.json` — Baseline metrics
8. `resources/integration_arc_prompt.md` — Integration specification
9. `reports/research/rolling_ecdf_ev_pipeline/analysis_report.md` — Rolling ECDF methodology
10. `reports/research/city_subset_ev_implementation/analysis_report.md` — City subsets
11. `reports/research/noncore_ecdf_ev_pipeline/analysis_report.md` — Non-core methodology
12. `reports/research/ecdf_cdf_ev_comparison/analysis_report.md` — ECDF vs Gaussian comparison

## Source Register
See `source_register.md` for the full register.

## Falsification Criteria
Same as the unified pipeline, with C4 required to pass fully and C5 to be tested:

| # | Criterion | Threshold |
|---|-----------|-----------|
| C1 | Full stack + overlay > baseline (unified w/o overlay) | Paired permutation p < 0.05 |
| C2 | ≥60% of cities individually profitable | ≥8/13 cities |
| C3 | No city >30% of total PnL | Max concentration < 30% |
| C4 | All placebo tests pass | Random outcomes p > 0.05 (FAIL?), reversed signals p < 0.001, shuffled labels p < 0.001 |
| C5 | Fee sensitivity | PnL > 0 at ±20% fee variation |

## Data Plan
- **Primary data**: Same merged market + ensemble data used in v135 unified pipeline
- **Delta_mu features**: Error persistence features from existing market data (lagged ensemble errors, rolling MAE, error streaks, model spread) — no external API needed
- **Period**: Jan-Jun 2026 (same as unified pipeline OOS)
- **Execution**: Walk-forward 120d rolling Ridge retraining, one-step-ahead prediction; overlay applied at trade decision time

## Leakage Risks
- All delta_mu features are computed from T-24h observable data (lagged ensemble errors, rolling MAE computed on expanding windows that only use past data)
- No future information enters: delta_mu prediction uses past ensemble errors and current market features. The target (mu_k) is the T-24h market price, which is also observable at decision time — the delta_mu is the price error which we're predicting from past errors
- Rolling window design ensures strict temporal ordering

## Validation Split
- Walk-forward: train on expanding 120d window, test on the next day
- Pre-2026 data for initial Ridge warmup
- Jan-Jun 2026: pure OOS test period
- Paired permutation test on common events (with and without overlay)

## Execution Constraints
- Maker execution: inside-spread limit order at 1/3 spread inside + maker rebate ($0.0025)
- Taker execution (sensitivity): bid/ask entry + taker fee
- Standard Kalshi fees: $0.0055 taker, $0.0025 maker rebate
- Single contract per trade baseline; Kelly adjustment adjusts effective EV, not contract count
- No capital constraints modeled (single-contract sizing)
