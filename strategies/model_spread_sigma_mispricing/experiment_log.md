# Experiment Log

## 2026-06-28 Initial Discovery

**Hypothesis**: The market prices a constant sigma_k regardless of inter-model forecast spread, creating exploitable mispricing on both high-spread and low-spread days.

**Data**: KLAX daily high ML dataset (414 events, Feb 2025 - Apr 2026). model_spread_24h from Open-Meteo multi-model forecasts.

**Analysis**:
1. Split events into quartiles by model_spread_24h
2. For each quartile, computed market sigma_k, realized sigma (std of delta_mu), and mean delta_mu

**Results**:
- sigma_k is nearly flat across all spread quartiles (2.36-2.44F). Correlation with spread: r = -0.04.
- On high spread (Q4): realized sigma ≈ market sigma (2.30 vs 2.40). Strong directional bias: -0.93F.
- On low spread (Q1): realized sigma << market sigma (1.72 vs 2.44). No directional bias.

**Interpretation**: Market makers use a fixed sigma estimate. This creates a dual opportunity: directional correction on high-spread days, and sigma overpricing on low-spread days. Both are theoretically distinct from the rank-based calibration edge.

**Next step**: Build backtest to test both patterns.
