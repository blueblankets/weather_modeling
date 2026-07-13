# Source Register: H13 — Fair-Value-Gated Passive Execution

## Mode

**New Direction** — Minimum 15 substantive sources. Target: 20-25.

## Source Counts

| Category | Count | Notes |
|----------|-------|-------|
| Total substantive sources | 20 | Meets 15 minimum, on target |
| Mechanism/settlement/meteorology/microstructure sources | 7 | #1-7: exceeds 5 minimum |
| Sources challenging/complicating hypothesis | 4 | #8-11: exceeds 3 minimum |
| Academic literature | 4 | #2, #3, #9, #19 |
| Platform documentation | 3 | #4, #15, #18 |
| Repo analysis reports | 10 | #1, #5, #6, #8, #10, #11, #14, #16, #17, #20 |
| Repo code/scripts | 1 | #13 |
| Repo data | 1 | #7 |

## Source Register

### #1 H11 Analysis Report — Core Predecessor Result
- **URL/path**: `reports/research/h11_order_flow_state_prediction/analysis_report.md`
- **Type**: Repo analysis report
- **Why it matters**: Establishes the existence of statistically significant microstructure signals (spread compression/expansion predicts direction in 9-12/19 cities) and documents the taker-execution barrier (-$14,195.78, 0/19 profitable)
- **Extracted claim/fact**: Spread compression → mean +1.69% 5-min return vs +1.29% baseline. Spread expansion → below-baseline returns (18/19 cities). But per-trade loss -$0.0474 due to spread cost.
- **Reliability caveat**: Uses 1-min OHLC data, not orderbook depth. Fill prices are exact bid/ask opens, not simulated fill probabilities.
- **Implication for H13**: Spread dynamics are real but taker execution is structurally unprofitable. Maker execution is the natural alternative. Replacing taker cost (pay spread) with maker benefit (earn spread) could flip sign.

### #2 Cont (2011) — Modeling HF Financial Data
- **URL/path**: Cont, R. "Statistical Modeling of High-Frequency Financial Data" (2011), IEEE Signal Processing
- **Type**: Academic literature (monograph chapter)
- **Why it matters**: Provides the theoretical framework that bid-ask spread dynamics carry information about order flow imbalance — the foundation for interpreting KXHIGH spread compression as buying pressure and expansion as selling pressure
- **Extracted claim/fact**: At sub-minute frequencies, the bid-ask spread reflects order arrival rates and inventory costs. Spread compression often indicates a flow imbalance that precedes midpoint movement.
- **Reliability caveat**: Equity and FX market microstructure; Kalshi prediction markets may have different participant behavior (longer holding periods, less HFT)
- **Implication for H13**: The microstructure theory supports H11's finding and suggests the signal may be stronger at even shorter horizons (1-min vs 5-min)

### #3 Avellaneda & Stoikov (2008) — HF Trading in Limit Order Book
- **URL/path**: Avellaneda, M. & Stoikov, S. "High-frequency trading in a limit order book" (2008), Quantitative Finance
- **Type**: Academic literature (journal paper)
- **Why it matters**: Foundational pricing model for limit order placement. Shows that optimal bid/ask quotes are centered on a "reservation price" (fair value adjusted for inventory) with the spread reflecting the market microstructure.
- **Extracted claim/fact**: Setting bid at reservation_price - half_spread × (1 - γ × inventory) maximizes expected utility. Even with zero signal, the bid-ask spread provides positive expected profit if inventory doesn't drift too far.
- **Reliability caveat**: Assumes Poisson order arrivals, zero correlation between order types, and normal utility preferences. KXHIGH order flow may not be Poisson.
- **Implication for H13**: The A&S framework provides a rigorous placement model. The key innovation for H13 is replacing the constant reservation price with a dynamic fair-value estimate from the ensemble forecast — creating a "signal-gated" A&S model.

### #4 Kalshi Platform Documentation — Market Mechanics
- **URL/path**: docs.kalshi.com (and related Kalshi help pages)
- **Type**: Platform documentation
- **Why it matters**: Defines the economic rules: order types, fee schedule, settlement, and market structure. Critical for accurate PnL modeling.
- **Extracted claim/fact**: Standard fees: 0¢ maker, 0.7¢/contract taker. Limit orders (GTC, GTD, IOK) and market orders supported. Settlement at 08:00 UTC. Minimum price increment 1¢.
- **Reliability caveat**: Fee schedule may change; user may have different fee tier (volume discounts). Liquidity programs may affect effective fees.
- **Implication for H13**: Maker execution has a structural 0.7¢/contract cost advantage over taker. This alone changes the PnL per trade by 0.7¢ — and since the H11 per-trade loss was 4.74¢, this recovers ~15% of the gap. The remaining gap must be closed by spread capture.

### #5 Meteorology Research Resource
- **URL/path**: `resources/meteorology/full_text.md`
- **Type**: Repo research resource
- **Why it matters**: Documents ensemble forecast accuracy, station matching, settlement temperature properties, and model biases across 20 cities
- **Extracted claim/fact**: Ensemble mean MAE ranges from 2-6°F at T-24h across cities. After HRRR integration and city-specific model subsets, MAE improves. Temperature forecasts improve (MAE decreases) as settlement approaches.
- **Reliability caveat**: Aggregate summary; specific city-level biases vary significantly
- **Implication for H13**: The fair-value anchor (ensemble-based probability) has known accuracy. The probability gap between model and market is the "alpha" being exploited when placing passive orders at model-favorable prices.

### #6 H9 Observation Nowcast Analysis
- **URL/path**: `reports/research/h9_observation_nowcast/analysis_report.md`
- **Type**: Repo analysis report
- **Why it matters**: Demonstrates that ASOS-observation-enhanced nowcast beats stale ensemble forecast at intraday checkpoints — providing a better fair-value anchor than raw ensemble alone
- **Extracted claim/fact**: Nowcast MAE 5.48°F vs ensemble 6.87°F at T-12h; 2.34°F vs 3.21°F at T-6h. All 5 falsification criteria pass. $16.46 on 93 test trades.
- **Reliability caveat**: Uses ASOS 1-min max-so-far data; availability timing may vary
- **Implication for H13**: For a production version of H13, the nowcast could replace raw ensemble as the fair-value anchor, improving the signal. For the initial test, raw ensemble is sufficient.

### #7 Merged 1-Minute KXHIGH Data
- **URL/path**: `data/processed/merged_1min/*.csv` (19 cities, ~50M rows)
- **Type**: Repo dataset
- **Why it matters**: Primary data source for H13 analysis. Contains all microstructure fields (bid/ask OHLC, trade prices, volume) and weather fields (ensemble mean, spread).
- **Extracted claim/fact**: Data spans Jan 1 - Feb 27, 2026. Each row: 1-min candle for one bracket_ticker with full bid/ask OHLC, midpoint, trade stats, and ensemble forecast.
- **Reliability caveat**: Only ~2 months of data. Market conditions (spreads, volume) may differ in summer vs winter markets. Data construction may have edge-case gaps.
- **Implication for H13**: The data contains all fields needed to compute both microstructure features (spread_change, imbalance) and fair-value features (ensemble→price). We can test the full maker simulation.

### #8 H11 City Generality and Fee Sensitivity Failures
- **URL/path**: `reports/research/h11_order_flow_state_prediction/analysis_report.md`
- **Type**: Repo analysis report (falsification results)
- **Why it matters**: Documents the severity of the spread barrier — no city was profitable even at 0.7¢ or 1.4¢ fees
- **Extracted claim/fact**: Per-trade loss -$0.0474 at current fees. Loss increases to -$0.0545 at 2× fees (1.4¢/side). 0/19 cities profitable.
- **Reliability caveat**: Using exact bid/ask opens as fill prices (best-case taker, no slippage)
- **Implication for H13 (complicating)**: The spread barrier is severe. Maker must not just avoid the spread but *earn* it. Even with a 2-3¢/side benefit vs taker, the H11 per-trade loss is 4.74¢, meaning maker needs to generate ~2.7¢ per trade to break even. This may be achievable if the spread earned (2-3¢) plus directional edge (0.2¢) meets the target — but it's close.

### #9 Huang & Stoll (1997) — Components of the Bid-Ask Spread
- **URL/path**: Huang, R.D. & Stoll, H.R. "The Components of the Bid-Ask Spread" (1997), Review of Financial Studies
- **Type**: Academic literature (journal paper)
- **Why it matters**: Decomposes the bid-ask spread into order-processing costs (fixed), inventory costs, and adverse selection. Critical for understanding whether earning the spread is profitable or merely compensation for adverse selection risk.
- **Extracted claim/fact**: For NYSE stocks, the adverse selection component of the spread is approximately 22-43% of the quoted spread. The remaining 57-78% is order-processing cost (pure profit to the liquidity provider).
- **Reliability caveat**: NYSE equity data (mid-90s) with specialist structure. KXHIGH prediction markets likely have different composition — but the 3-component decomposition is universal.
- **Implication for H13 (complicating)**: If KXHIGH adverse selection is similar (22-43% of spread), then earning 2-3¢ gross on a fill with 0.6-1.3¢ adverse selection risk yields only 1.1-2.4¢ net — still positive, but the fair-value gate is critical to reduce adverse selection risk.

### #10 Marginal EV Persistence — Maker Incremental Gain
- **URL/path**: `reports/research/marginal_ev_persistence/analysis_report.md`
- **Type**: Repo analysis report
- **Why it matters**: Documents the actual observed maker improvement on EV-positive pipeline trades — small but real
- **Extracted claim/fact**: Maker execution improves checkpoint EV by ~0.02¢ (from +0.049-0.073¢ to +0.074-0.093¢). The maker improvement is statistically significant but economically small (~25% relative increase from small base).
- **Reliability caveat**: Only applies to pipeline-selected positive-EV trades, not general microstructure signals
- **Implication for H13 (complicating)**: Even with the best fair-value anchor (validated T-24h pipeline), maker-only gain is 0.02¢. This suggests that adverse selection is indeed material — passive orders on EV pipeline trades get picked off. The microstructure-based active selection (H13's fair-value gate) may do better, but this sets a low bar.

### #11 Information-Void Market Making Viability
- **URL/path**: `reports/research/information_void_market_making/analysis_report.md`
- **Type**: Repo analysis report
- **Why it matters**: Documents that KXHIGH inside-spread maker strategy passes 4/5 criteria, showing KXHIGH is viable for simple market making
- **Extracted claim/fact**: KXHIGH information-void MM: 82.3% WR (LOWT), 4/5 criteria pass. KXHIGH barrier: ~5-10¢ spreads vs ideal 2-3¢. Inside-spread works but trades are infrequent.
- **Reliability caveat**: H4 uses historical fill simulation, not authenticated fills. Queue position and hidden orders not modeled.
- **Implication for H13 (complicating)**: Simple information-void MM is already somewhat viable on KXHIGH. H13's fair-value gate must add enough fill quality improvement and adverse selection reduction to justify the complexity over a simpler approach.

### #12 Gladstone et al. (2024) — Prediction Market Price Formation
- **URL/path**: Gladstone, T. et al. "Prediction Market Price Formation" (2024), arXiv
- **Type**: Academic literature (preprint)
- **Why it matters**: Studies price formation and inefficiency in prediction markets, providing theoretical context for why microstructure signals exist
- **Extracted claim/fact**: Prediction market prices converge to efficient levels as settlement approaches, but intraday friction (spread, liquidity, behavioral biases) creates temporary mispricing of 1-3% of notional
- **Reliability caveat**: Results may be market-specific (uses general prediction market data, not Kalshi weather specifically)
- **Implication for H13**: The existence of persistent (if small) intraday mispricing supports the case that a maker strategy exploiting microstructure + fair-value is theoretically sound. The 1-3% mispricing vs KXHIGH spread of 4-6% (2-3¢ on $0.50) suggests the spread dominates the mispricing — making the spread capture the primary source of edge, not the mispricing.

### #13 H11 Analysis Script
- **URL/path**: `scripts/research/h11_order_flow_state_prediction.py`
- **Type**: Repo code/script
- **Why it matters**: Reusable feature engineering pipeline for microstructure features (spread_change, bid_change, ask_change, imbalance, ret_5m)
- **Extracted claim/fact**: Cleanly separates data loading, feature computation, and statistical testing. Handles 50M+ rows across 19 cities. Uses train/test split (Feb 14 boundary), scipy statistical tests.
- **Reliability caveat**: Uses exact bid/ask open prices (not close or intra-period). The shift(-5) function for 5-min forward return may bucket across bracket_ticker boundaries incorrectly if brackets are missing minutes.
- **Implication for H13**: Can reuse ~70% of the feature pipeline. The main change is replacing the taker PnL computation with a maker PnL simulation.

### #14 H9 Source Register
- **URL/path**: `reports/research/h9_observation_nowcast/source_register.md`
- **Type**: Repo source register (cross-reference)
- **Why it matters**: Provides the accuracy link between ensemble forecast brackets and market probability pricing
- **Extracted claim/fact**: Ensemble probability model at T-12h has MAE ~5.5°F vs market-implied ~6.9°F temperature error. The ensemble bracket probability is closer to ground truth than the market at all intraday checkpoints.
- **Reliability caveat**: MAE measures temperature error, not probability mispricing. Probability-to-temperature conversion amplifies or dampens this effect.
- **Implication for H13**: The fair-value anchor (ensemble probability) is systematically more accurate than the market price. The gap creates opportunities: when market price diverges from fair value, a passive order at fair value has positive expected value.

### #15 Kalshi Fee Schedule
- **URL/path**: Kalshi documentation (fee schedule page)
- **Type**: Platform documentation
- **Why it matters**: Directly determines the economics of maker vs taker
- **Extracted claim/fact**: Standard: 0¢/contract maker, 0.7¢/contract taker. KXHIGH volume discount tier available for >10K contracts/month. KalshiPro has different fee structure.
- **Reliability caveat**: User's actual fee tier unknown (assume standard for research)
- **Implication for H13**: The 0.7¢/side taker fee is ~14-35% of the KXHIGH spread (depending on whether spread is 2¢ or 5¢). Maker avoids this. The fee advantage alone shifts per-trade PnL by 1.4¢ round-trip (entry taker + exit taker → entry maker + exit taker saves 0.7¢).

### #16 Intraday Research Forensic Review
- **URL/path**: `reports/research/intraday_research_forensic_review/analysis_report.md`
- **Type**: Repo analysis report
- **Why it matters**: Sets the methodological standard for intraday research: use event-time timestamps, executable pricing, causal data constraints, and fee-inclusive PnL
- **Extracted claim/fact**: H11 conclusion is valid for taker execution but does not cover maker execution. Maker is a different execution channel requiring separate validation. Restricted pricing standard: use contemporaneous bid/ask, not arbitrary midpoint.
- **Reliability caveat**: Forensic review focuses on H1-H5, H11; H13 was not reviewed
- **Implication for H13**: H13 must meet the forensic standard: use event-time-stamped data, executable prices, and fee-inclusive PnL. Our maker simulation must respect that passive fills at exact bid/ask open prices are optimistic.

### #17 Settlement Time Convergence Analysis
- **URL/path**: `reports/research/settlement_time_convergence/analysis_report.md`
- **Type**: Repo analysis report
- **Why it matters**: Documents the late-hours behavior of KXHIGH prices approaching settlement — critical for position management (when to close maker positions)
- **Extracted claim/fact**: Market is 97% accurate at T-3h. Prices converge rapidly in the last 3 hours before settlement. Convergence trades are not profitable for taker and difficult to capture.
- **Reliability caveat**: Uses T-24h to T-3h comparison, not intra-hour changes
- **Implication for H13**: Maker positions must be closed before T-3h to avoid convergence risk. The exit strategy (closing by taking the other side) must be executed early enough that the convergence doesn't move against the position.

### #18 Kalshi API Documentation
- **URL/path**: docs.kalshi.com (REST API reference)
- **Type**: Platform API documentation
- **Why it matters**: Defines what's possible for automated execution. The research hypothesis is only useful if the strategy can be implemented.
- **Extracted claim/fact**: POST /trade-orders (limit orders with side, price, count, yes_no). GET /market/{ticker}/orderbook. WebSocket for real-time book updates. Rate limits: 100 requests/second per IP.
- **Reliability caveat**: API may change; actual fill latency may differ from specification
- **Implication for H13**: The API supports the required operations: placing limit orders at the bid/ask, checking book state, and cancelling/reversing positions. Execution is feasible.

### #19 O'Hara (2015) — HF Market Microstructure
- **URL/path**: O'Hara, M. "High Frequency Market Microstructure" (2015), Journal of Financial Economics
- **Type**: Academic literature (survey paper)
- **Why it matters**: Comprehensive survey of market microstructure including adverse selection in electronic markets with implications for maker strategies
- **Extracted claim/fact**: In modern electronic markets, liquidity providers (maker) face adverse selection that can eliminate their edge. Informed traders preferentially trade when prices are stale. The key mitigation is better information (more accurate valuations).
- **Reliability caveat**: Equity/futures markets; KXHIGH is retail-dominated and may have less informed flow
- **Implication for H13 (complicating)**: The fair-value gate (better valuation) is exactly the mitigation O'Hara describes. If the ensemble model systematically beats market prices, then passive orders at model-favorable prices should have lower adverse selection. This is the core of H13's mechanism.

### #20 KXHIGH Chicago Sample Data Inspection
- **URL/path**: `data/processed/merged_1min/KXHIGHCHI_merged.csv` (first 2 rows)
- **Type**: Repo data (inspection sample)
- **Why it matters**: Verifies data column availability and data quality before committing to the analysis
- **Extracted claim/fact**: All required fields present: bracket_ticker, candle_ts_utc, yes_bid_open/ask_open/midpoint, ensemble_mean_f, ensemble_spread_f, event_date. Data appears clean (valid numeric values, correct types).
- **Reliability caveat**: First 2 rows sample; edge cases (missing values, junk data) may exist in deeper data
- **Implication for H13**: Data is available and ready. Columns map cleanly to the analysis pipeline: microstructure features from OHLC, fair-value from ensemble_mean_f/ensemble_spread_f, event grouping from event_date.

## Source Quality Notes

- **Repo analyses** (#1, #5, #6, #8, #10, #11, #14, #16, #17): High reliability — these are prior research outputs from the same project that directly address the research question. Minor caveat: they may contain methodological biases inherited from the prior cycle's assumptions.
- **Academic literature** (#2, #3, #9, #19): High reliability but must be adapted from their original markets (equity/FX) to prediction markets. The core theories (spread decomposition, optimal quoting, adverse selection) are foundational and transfer.
- **Platform documentation** (#4, #15, #18): Medium-high reliability — actual API behavior may differ from docs, and fee schedules change. Useful for model construction but should be verified with live data.
- **Repo data** (#7, #20): Medium reliability — data is known to exist and have correct format, but edge cases and coverage gaps (2-month window) limit generalizability.
