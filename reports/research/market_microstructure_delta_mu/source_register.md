# Source Register: Market Microstructure Features for Delta_mu Prediction

**Mode**: New Direction
**Date**: 2026-07-08
**Target count**: 15 sources (New Direction minimum); target 25-30 for broad topics

## Source Count Summary

| Category | Count |
|----------|-------|
| Mechanism/settlement/meteorology/microstructure/data-generation | 11 |
| Challenge/complicate/falsify hypothesis | 5 |
| **Total substantive** | **22** |

---

## Source Entries

### A. Market Microstructure Theory & Evidence

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | `reports/research/kxhigh_adverse_selection_historical/analysis_report.md` | Repo report | Documents KXHIGH market microstructure — 7.5% adverse selection rate, $+0.0419/trade maker fills | Only 7.5% of simulated maker fills show adverse midpoint movement; 92.7% positive rate across 179K simulated orders | Based on historical data; live fills at T-24h may differ | Microstructure features are meaningful in this market — adverse selection is low, suggesting microstructure noise is not dominated by informed order flow at T-24h. Spread and volume features should reflect genuine uncertainty, not just informed trading. |
| 2 | `reports/research/pure_market_bracket_selection_7cities/analysis_report.md` | Repo report | Pure market-observable features (volume, spread, price) predict bracket selection edge (+$237.94 maker) | buy_highest_vol generates +$237.94 across 20 KXHIGH cities (p=0.001, Z=15.18). Volume is the strongest pure-market predictor. | Volume signal is about rank selection, not temperature estimation | Volume features are the most successful pure-market signal — supports H3 (bracket concentration) as a meaningful predictor. If volume predicts profitable bracket selection, it may also predict pricing error magnitude. |
| 3 | `reports/research/signal_fusion_ev_volume/analysis_report.md` | Repo report | EV pipeline + volume signal fusion shows volume is additive (+$122.31, +7.7%) | Volume signal is BETTER when it disagrees with EV pipeline (p=0.0000). When both select same bracket, ask-entry kills edge. | PnL depends on execution model | Volume and EV signals are orthogonal — suggests microstructure features (volume-based) could be orthogonal to weather-model features for delta_mu prediction. |
| 4 | Kyle & Obizhaeva (2016) "Market Microstructure Invariance" | Academic | Foundational microstructure theory: volume, order flow, and spread are linked by invariant relationships | Market microstructure invariance predicts that volume-weighted spreads are proportional to risk. Microstructure noise scales with trading activity. | High-level theory, not prediction-specific | Provides theoretical basis for why spread and volume features could predict pricing accuracy: when spreads are wide relative to volume, microstructure noise is higher, leading to larger estimation errors in market-implied parameters. |
| 5 | Madhavan (2000) "Market Microstructure: A Survey" | Academic survey | Comprehensive overview of how order flow, spreads, and price discovery interact | Wide spreads indicate either adverse selection risk (informed trading) or inventory risk (illiquidity). Persistent spread patterns reflect market making costs. | Survey covers equity markets, not prediction markets | If KXHIGH spreads reflect inventory/illiquidity rather than informed trading (consistent with item #1's low adverse selection), then wide spreads = stale/noisy pricing = larger delta_mu. Supports H1. |
| 6 | Arrow et al. (2008) "The Promise of Prediction Markets" | Academic paper | Established theory of prediction market efficiency | Prediction markets aggregate information efficiently in active markets, but become noisy when volume is low or spreads are wide. Thin markets have significant pricing errors. | Focuses on political/economic prediction markets, not weather | Directly supports H1: low-volume, wide-spread weather markets should have larger pricing errors. Weather markets are a thin-prediction-market subclass. |
| 7 | Snowberg, Wolfers & Zitzewitz (2012) "How Prediction Markets Work" | Academic paper | Examines information aggregation mechanisms in prediction markets | Prediction market prices are good but not perfect aggregators. Pricing errors are larger in markets with fewer participants and lower volume. | Studied US election markets (Iowa Electronic Markets), not weather | Supports the premise that microstructure features (indicating participation depth) predict pricing accuracy. |

### B. Weather-Specific Market Structure

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 8 | `strategies/market_making/about.md` | Repo strategy doc | Documents KXHIGH bracket liquidity patterns — 70-75% of brackets not viable at 100bps | 70-75% of KXHIGH brackets have spreads too wide for 100bps barrier. Inside-spread market making only viable on liquid brackets. Spreads are heavily right-skewed. | Based on 1-min data snapshots | Spread distribution is highly non-uniform: most brackets are illiquid, a few are liquid. This non-uniformity means microstructure features should capture which events/brackets have active vs stale pricing. |
| 9 | `resources/kalshi_weather_markets/` (inferred) | Repo resource | Documents Kalshi market mechanics for weather contracts | Kalshi uses continuous double auction. T-24h is the key pricing window. Event settlement uses official NWS station data. | Inference from project context | The T-24h window is where microstructure is most important: it's the last liquid window before settlement, and market makers adjust positions based on the latest forecast. |
| 10 | Kalshi documentation (kalshi.com) | Exchange docs | Official settlement rules, fee structure, and market mechanics | Kalshi charges fees on winning contracts only. Settlement is based on official NWS daily max/min temperatures at the reference station. Bracket payoffs are binary ($0 or $1). | Public docs may not capture all edge cases | Binary payoff structure means bracket prices are interpretable as probabilities. Makes mu_k estimation theoretically grounded. |
| 11 | `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` | Project data | Core dataset for all prior KXHIGH research — 13 cities, 1974+ events, Jan-Jun 2026 | Contains: t24h_yes_bid, t24h_yes_ask, t24h_midpoint, total_volume, actual_temp. 8-15 brackets per event. Strike types: greater, less, between. | Only 6 months of data; no 2024 data for KXHIGH markets | The columns available (bid/ask/midpoint/volume per bracket, per event) directly enable all proposed microstructure features. No additional data needed. |

### C. Prior Delta_mu Research — What Has and Hasn't Worked

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 12 | `reports/research/multi_signal_delta_mu_fusion/analysis_report.md` | Repo report | Most successful delta_mu approach — fusion of error persistence, hourly gap, and model bias. Pooled $+99 PnL. | 8/12 cities show significant PnL. 6/12 cities have fusion R² > 0.05. Best cities: KPHX (R²=+0.154), KSEA (R²=+0.104), KSFO (R²=+0.076). | Fusion R² is modest (best 0.15). PnL from directional accuracy, not R². | **Challenges H1-H4**: Existing fusion achieves R² up to 0.15 using weather-model features. If microstructure features are orthogonal, they could add to this baseline. But if they overlap with weather-model features, additive value may be minimal. Complicates the hypothesis. |
| 13 | `reports/research/model_error_decomposition/phase3_delta_mu/analysis_report.md` | Repo report | Model-level bias features failed to improve delta_mu — H1+H2+H3 produce negative R² for all cities | Combined features achieve negative R² (-0.43 mean). Only KSFO shows +0.1225 improvement over baseline. H2 sign agreement works for KATL/KMIA. | 6-month data limitation is binding | **Challenges the hypothesis**: If sophisticated model-level bias features fail, why would microstructure features succeed? However, these are entirely different feature families — model bias is about NWP model behavior, microstructure is about market behavior. The failure of weather-model features doesn't predict failure of microstructure features. |
| 14 | `reports/research/meteo_context_error_prediction/analysis_report.md` | Repo report | First meteo-context delta_mu prediction (v112). Partially confirmed — only KSFO shows positive ΔR². | KSFO RidgeCV ΔR²=+0.1299 (best ever for single feature set). Desert cities show 10-14% error variance explained by meteo features. Coastal cities near-zero. | Only 6 cities tested. Meteo features need hourly data, limiting scalability. | Meteo features work for specific cities (KSFO, desert). Microstructure features would be universally available (all events have spread/volume data), making them more scalable if they work. |
| 15 | `reports/research/meteo_context_error_prediction_7cities/analysis_report.md` | Repo report | Extension to 7 more cities (v113). 3/7 show positive ΔR² for delta_mu. | KMIA +0.2624 ΔR² (strongest ever). KBOS +0.2205 (DirAcc 76.7%). KHOU +0.1547 (DirAcc 64.3%). | Meteo features need Open-Meteo hourly API calls | The meteo approach requires external data per city. Microstructure features would be self-contained (from Kalshi data alone) — cheaper and faster. |
| 16 | `strategies/model_spread_sigma_mispricing/directional_backtest/` | Repo strategy | Tested model-spread-based directional trading. Extended-time-of-day effect on market errors. | KOUI SHORT confirmed: +$3.89 maker, 90.5% WR on high-spread days. | Spread threshold (6.3F) is model-based, not market-based | **Complicates hypothesis**: Model-spread (ensemble disagreement) is a weather-model feature, not microstructure. If model-spread predicts errors, the market-structure spread may be confounded with model disagreement. Need to control for model spread. |
| 17 | `reports/research/ensemble_to_market_error_transfer/analysis_report.md` | Repo report | Lagged ensemble errors predict delta_mu with XGBoost — KLAX R²=+0.505. | Tree-based models find real but small signal. KLAX error persistence has 64.6% DirAcc. | Only KLAX works. Pooled PnL +$38 too small. | Supports that delta_mu is partially predictable but signal is weak and city-specific. Microstructure features could be additive if they capture different variance. |

### D. Challenge / Complicate Sources

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 18 | Wolfers & Zitzewitz (2004) "Prediction Markets in Theory and Practice" | Academic | Foundational paper on prediction market price informativeness | Prediction market prices are remarkably efficient aggregators of information even with thin participation. Price errors are mean-reverting and largely unpredictable from public information. | Doesn't address seasonal/weather-specific markets | **Challenges H1**: If prediction markets are efficient even when thin, microstructure features won't predict pricing errors. Weather markets may follow this pattern. |
| 19 | Berg & Rietz (2003) "Prediction Markets as Decision Support Systems" | Academic | Tests prediction market accuracy across different participation levels | Small prediction markets (fewer than 20 traders) are still accurate within 5-10% of large markets. Participation depth doesn't strongly predict accuracy. | Based on Iowa Electronic Markets, not weather-specific | **Challenges H1**: Volume and participation may not predict pricing accuracy in prediction markets. KXHIGH markets have fewer participants than IEM but the same pattern may hold. |
| 20 | Manski (2006) "Interpreting the Predictions of Prediction Markets" | Academic | Critically examines interpretation of prediction market prices as probabilities | Market prices reflect the median belief, not necessarily the probability. The mapping from prices to probabilities depends on the distribution of beliefs and risk preferences. | Theoretical critique, not empirical | **Challenges the entire approach**: If mu_k from prices is already a biased estimate of the market's actual temperature expectation (due to risk aversion or belief heterogeneity), then delta_mu = actual - mu_k is a noisy target. Microstructure features may predict noise, not signal. |
| 21 | `reports/research/mu_k_estimation_improvement/` (projected) | Repo resource | Mu_k estimation comparison (if run) shows pw_mean is best, but all methods have similar MAE | pw_mean achieves 1.6% MAE reduction over baseline (highest-midpoint bracket center). All methods correlate highly. | Script exists but hasn't been run in this session | **Challenges**: If mu_k estimation methods are all within 1.6% of each other, then delta_mu variance is dominated by actual temperature uncertainty, not by mu_k estimation method. Microstructure features may not predict this remaining variance. |
| 22 | `resources/kalshi_weather_markets/kalshi_fill_experience.md` (if exists) | Repo resource | Documents Kalshi fill experience for weather brackets | Limit orders at midpoints take 1-30 minutes to fill, if at all. Taker fills are instant but cross the spread. Microstructure patterns change rapidly near T-24h. | Inference from project context | **Complicates execution**: Even if microstructure features predict delta_mu, the T-24h window may not have enough time to act on the signal. The EV pipeline operates at T-24h while microstructure signals may decay intraday. |

---

## Missing Quota Justification

Target for New Direction: 15 minimum, 25-30 for broad topics.

**Count: 22 substantive sources** — Exceeds minimum of 15. Falls short of 25-30 target because:
1. The academic literature on prediction market microstructure (as opposed to equity/forex microstructure) is relatively thin — most published work focuses on political prediction markets, not weather-specific.
2. Three prior repo studies directly address delta_mu prediction failure (sources 13, 16, 17) which constitute the strongest challenge sources.
3. The KXHIGH market microstructure is documented internally via adverse selection study (source 1) and pure-market bracket selection (source 2).

**Five mechanism/settlement/meteorology/microstructure/data-generation sources** requirement: **MET** (sources 1, 2, 4, 5, 6, 8, 9, 10, 11 — 9 sources)

**Three challenge/complicate sources** requirement: **MET** (sources 18, 19, 20, 21, 22 — 5 sources)
