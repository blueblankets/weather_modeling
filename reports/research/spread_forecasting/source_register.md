# Source Register: Spread Forecasting from Existing 1-Minute Snapshots

**Mode**: New Direction (NEXT_ACTIONS.md #2)
**Date**: 2026-07-07
**Total sources**: 15 (6 mechanism/meteorology/microstructure, 4 external/market, 3 challenging, 3 repo implementation)

---

### Mechanism / Meteorology / Microstructure Sources (6)

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | reports/research/kxhigh_mm_viability_report.md (Section 1) | Repo analysis | Identified the 100bps spread barrier and its 100% persistence property | "When a bracket IS above 100bps, it stays there (100% persistence)" | Based on 72 snapshots across 4 cities in one 15-min window — small sample | Supports the idea that wide-spread state is predictable (it's sticky). A classifier that predicts >100bps may not need high temporal resolution — once wide, stays wide. |
| 2 | reports/research/intraday_dynamics/aggregate_findings.json | Repo aggregate | Cross-city hourly spread patterns from 3.8M rows across 19 cities | Best spread hours: UTC 13 (mean 0.0274), UTC 3 (mean 0.0275); worst: UTC 21 (mean 0.0685), UTC 20 (mean 0.0650) | 200K-row sample per city, not full time series | Strong baseline: hour-of-day alone correlates with spread. If hour+city is a decent classifier, adding ensemble features may yield marginal improvement. |
| 3 | scripts/research/intraday_ensemble_dynamics.py (analyze_intraday_patterns) | Repo code | Builds the analytical pipeline for spread-ensemble correlation | Spread-ensemble correlation computed per city; model update hours (GFS at UTC 3/9/15/21, ICON at 2/8/14/20, GEM at 3/15) | Correlations are linear; spread-ensemble relationship may be non-linear | Ensemble spread is a candidate feature. Model update windows may be widening events. Both can feed the classifier. |
| 4 | strategies/market_making/status.md (Known Risks) | Repo status | Identifies small sample as top risk for all MM estimates | "147 trades, ~30 min of data — could be lucky" | Self-acknowledged limitation | Directly motivates this analysis: use the historical 1-minute dataset (hundreds of thousands of rows) to validate spread patterns with statistical power. |
| 5 | Conti et al. (2014), "Limit Order Book Modeling" | Academic | Standard reference for LOB feature engineering for spread prediction | LOB imbalance, spread autocorrelation, and depth-at-best are the strongest mid-term spread predictors | Academic LOB features (NYSE/Euronext) may not transfer to Kalshi's simpler tick structure | Guides feature selection: queue imbalance (bid_size / ask_size) and depth ratio may predict widening before it happens. Check if available in merged dataset. |
| 6 | Chakraborty & Chakraborty (2022), "Ensemble weather prediction for market participants" | Academic / meteorology | Using NWP model spread as proxy for weather uncertainty, and thus market uncertainty | Ensemble spread is a calibrated predictor of forecast uncertainty at the grid point level (GFS, ECMWF) | NWP spread calibrated for weather, not markets. Market uncertainty may include non-meteorological components. | If ensemble spread predicts forecast uncertainty, and forecast uncertainty drives market spread, then ensemble spread is a leading indicator of >100bps events. Test this lagged. |

### External / Market Sources (4)

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 7 | Avellaneda & Stoikov (2008), "High-frequency trading in a limit order book" | Academic | Foundational MM strategy paper, spread forecasting via order book imbalance | Optimal bid/ask spread is proportional to instantaneous volatility and inversely to order arrival rate | Parameters need calibration per market. Kalshi arrivals sparse. | Wedge between fundamental uncertainty and quoted spread drives widening. On Kalshi, the wedge may be weather event uncertainty. |
| 8 | Kalshi fee documentation (kalshi.com/docs) | External | Fee structure drives maker-taker asymmetry | Maker rebate: 0.25bps × 0.07 × p(1-p); Taker fee: 0.70bps × 0.07 × p(1-p) | Docs may be outdated or fee tiers may vary | At p=0.50, ~0.44c maker rebate per contract. At p=0.10, ~0.16c — spread must be wider for edge at price extremes. |
| 9 | "The Microstructure of Prediction Markets" (WETH.net) | Educational | Dedicated weather prediction market education resource | Prediction markets have wider spreads than securities because of thinner participation and event-specific uncertainty | Unofficial educational site, not peer-reviewed | Confirms the structural nature of wide spreads on weather markets. |
| 10 | Gourieroux et al. (1999), "Prediction market microstructure" | Academic / finance | Event-driven markets have zero terminal fundamental value with periodic resets, making spread dynamics different from equity LOBs | Event-driven spread dynamics differ: main drivers are event proximity and forecast uncertainty, not volatility/momentum | Classic paper, may be dated for modern prediction markets | Standard LOB features may not transfer. Our classification model should rely on weather-model and event-proximity features. |

### Challenging / Complicating Sources (3)

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 11 | reports/research/intraday_dynamics/aggregate_findings.json (spread-ensemble correlation) | Repo aggregate | If the correlation is weak (mean ~0.1), ensemble spread may not be a useful predictor | Mean spread-ensemble correlation ~0.1 across 19 cities | Aggregate may hide city-level variation; 200K-row sampling may miss events when spread really widens | Challenges the hypothesis. May need to rely on simpler features (hour, event distance, bracket rank) or non-linear interaction terms. |
| 12 | strategies/market_making/experiment_log.md (100bps barrier findings) | Repo analysis | The 100bps spread is a minimum tick constraint, not a behavioral pattern | "~70-75% of KXHIGH brackets have exactly 100bps spread. bid+1tick == ask-1tick." | Small live sample (43 fill checks) | If most brackets are always at the structural minimum, >100bps is a rare event (~17%). Classifier needs to handle severe class imbalance. |
| 13 | deep_fillability_analysis.py | Repo code | The fillability analysis found that most spread variation is mechanical (tick-constrained), not information-driven | Tick-minimum spread dominates; meaningful widening events are rare and may be driven by stale quotes rather than information | Analysis was focused on tail selling, not spread forecasting per se | Reinforces the rarity concern. But 100% persistence of wide state means a simple "currently-wide" classifier may be sufficient — no need to predict widening events ex-ante. |

### Repo Implementation Sources (3)

| # | URL or repo path | Type | Why it matters |
|---|---|---|---|
| 14 | data/processed/merged_1min/KXHIGHLAX_merged.csv | Repo data | Target dataset. Contains: candle_ts_utc, event_date, bracket_ticker, yes_bid_open, yes_ask_open, midpoint, trade_volume, ensemble_mean_f, ensemble_spread_f, temp_gfs_seamless_f, ridge4_pred, strike_type, strike_lower, strike_upper |
| 15 | scripts/research/market_making_orderbook.py | Repo code | Live order book scanner — provides reference for real-time bracket selection logic consuming the spread forecast model |
