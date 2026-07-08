# Status — Ensemble Disagreement → Delta Mu Prediction

**Status**: rejected

## Summary

| Metric | Value |
|--------|-------|
| Mode | New Direction |
| N events analyzed | 1,974 (12 KXHIGH cities) |
| N trades (whole sample) | 226 |
| Maker PnL (whole sample) | -$3.14 |
| Taker PnL (whole sample) | -$11.42 |
| Maker PnL/trade | -$0.0139 |
| Win Rate (whole sample) | 35.4% |
| OOS trades | 127 |
| OOS Maker PnL | +$2.14 (p=0.352) |
| Pooled correlation r(spread, |delta_mu|) | 0.2079 |
| Confirmed directional bias cities | KBOS (+0.77F), KHOU (-0.67F), KSFO (+0.70F), KMIA (+0.30F) |

## Verdict

**Hypothesis PARTIALLY CONFIRMED for correlation, REJECTED for trading.**

The ensemble spread does predict market temperature error magnitude (r=0.21 pooled, up to r=0.46 for KPHL) and the directional bias on high-spread days is real and consistent with prior v95/v96 findings. However, the signal is too weak to survive bracket-level execution costs — the trading edge does not exist for a simple directional-bias strategy.

## Why Rejected

1. **Signal-to-cost ratio is too small**: The directional prediction is 63-72% correct, but the per-trade expected value (~$0.01-0.02) is consumed by spreads ($0.02-0.08 midpoint) and fees ($0.0055).

2. **Bracket selection mismatch**: Being right about which direction the market is wrong (+0.77°F for KBOS) does not mean the specific bracket near mu_k will settle. The bracket's win/loss is determined by the exact temperature, not the mean error.

3. **Maker execution uncertainty**: 1/3 inside spread orders may not fill, and the trade log assumes they do. With realistic fill rates (50-60%), PnL would be more negative.

4. **OOS inconsistency**: OOS was positive but not significant (p=0.352). The positive flip suggests the effect may be seasonally dependent (stronger in summer) rather than a stable edge.

## What This Means for the Project

1. **Delta_mu prediction as a standalone strategy is not viable** — two different approaches (physical features in weather_model_error_lax_t24h, ensemble features here) have both failed.

2. **The spread→error correlation is a modeling insight, not a trading insight**. It should be documented in `resources/meteorology/` as a note on how ensemble disagreement relates to market pricing.

3. **Continue focusing on the validated EV pipeline** (+$162.33 maker, 13 cities) and the KHOU SHORT conditional overlay (21 trades, +$3.89, p=0.008) from the directional bias backtest.

## Files
- `analysis_report.md` — Full analysis with 8-step results
- `run_analysis.py` — Analysis script
- `about.md` — Strategy definition
- `source_register.md` — Source register (18 sources)
- `research_brief.md` — Research brief
