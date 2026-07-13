# Research Brief: H11 — Order-Flow State Prediction for KXHIGH Intraday Price Formation

## Mode

**New Direction** — H11 from RESEARCH_DIRECTIONS.md/forensic review. Tests whether microstructure features extracted from 1-minute Kalshi bid/ask OHLC data predict short-horizon bracket price direction (5-15 min), independent of weather information.

## Hypothesis

At intraday checkpoints (T-24h to T-1h), microstructure features derived from the Kalshi 1-minute bracket candles — bid-ask spread dynamics, volume-pressure divergence, and cross-bracket bid-ask relationships — predict the direction of the next 5-minute midpoint move, producing positive EV on KXHIGH contracts where the market's price formation is dominated by order flow rather than fundamental weather information.

## Mechanism

The edge, if it exists, comes from three microstructure channels:

1. **Spread compression as informed-flow indicator**: In thin KXHIGH markets (typical 2-3¢ spread), a narrowing spread signals someone is actively working both sides or a new participant has better information about the bracket's value. Contraria, widening spreads signal information uncertainty. The spread itself may predict short-horizon price direction, especially when it compresses from the ask side (buying pressure) or bid side (selling pressure).

2. **Volume-price divergence (absorption vs impulse)**: When trade volume is high but the midpoint price doesn't move proportionally, it signals the market is absorbing flow without changing its consensus — a stock that suggests informed flow is being passively consumed. When price moves on low volume, it suggests the move comes from quote updates (change in standing orders) rather than aggressive flow — potentially transient and mean-reverting.

3. **Cross-bracket spread topography**: The KXHIGH bracket structure (e.g., `<58, [58,59], [60,61], [62,63], ..., >= 72`) creates a smooth "probability curve" at each point in time. Anomalies in this curve — a bracket whose spread is unusually wide relative to its neighbors, or where the bid-ask moved in opposite direction to adjacent brackets — may indicate stale quotes or dislocations that will revert. This is a pure microstructure signal with no weather content.

**Key novelty vs prior work**: All prior KXHIGH research tests weather-model-based bracket selection (H1-H9). This is the first test of whether **order-flow mechanics alone** produce predictive signals in KXHIGH prices. If confirmed, it would enable (a) timing improvements to the pipeline's entries/exits, (b) a secondary signal orthogonal to weather-based EV, and (c) a non-weather-dependent edge useful when the ensemble forecast is near its error floor.

## Prior Repo Artifacts Consulted

1. **`reports/research/volume_tiebreaker_overlay/analysis_report.md`** — v137: Volume-based buy-highest-volume overlay on T-24h pipeline: -$25.00 delta. "Do NOT deploy. Do NOT revisit." Tests volume bracket-level selection, NOT microstructural price prediction. Orthogonal to H11.

2. **`reports/research/signal_fusion_ev_volume/analysis_report.md`** — Tested fusing volume signal with EV signal. Volume standalone had $96.99 PnL. Combined +$122.31 vs EV alone. Overlap rate 52.5%. This tested volume as a separate bracket-selection signal, not microstructure timing.

3. **`reports/research/information_void_market_making/research_brief.md`** — H4/v134: Information-void market making. Tests the concept of detecting "no new information" periods using existing data. Proves market making during voids has reduced adverse selection. Related microstructure concept but different direction.

4. **`reports/research/market_microstructure_delta_mu/`** — Tests the delta-mu (model-minus-market) fusion concept. Uses model-data discrepancy; NOT pure microstructure signal.

5. **`reports/research/strategy_exploitability_audit/analysis_report.md`** — Confirms that no existing strategy has proven executable fill-level evidence. Any intraday microstructure signal must first pass the PnL-as-taker test before claiming deployable edge.

6. **`data/processed/merged_1min/`** — 1-minute KXHIGH bracket candles for 20 cities. Contains yes_bid_open/high/low/close, yes_ask_open/high/low/close, midpoint, trade_open/high/low/close, trade_volume. Key microstructural features available: bid-ask spread (ohlc), trade count proxy (volume), midpoint return.

7. **`resources/market_mechanics/rounding_and_settlement.md`** — Kalshi bracket structure (inclusive bounds, probability sum ~$1.00, typical 2-3¢ spread). Confirms bracket mechanics for PnL simulation.

8. **`reports/research/intraday_research_forensic_review/analysis_report.md`** — Defines H11 explicitly: "Use the authenticated/public Kalshi WebSocket feeds to build event-time book features: top-of-book depth, imbalance, cancellation rate, trade aggressor..." Notes that the 1-min merged data lacks depth. This test is a conservative version using available OHLC.

## Source Register

Minimum target: 15 sources (New Direction). Target: 20+.

Rules: At least 5 mechanism/meteorology/microstructure/data-generation sources. At least 3 challenging/complicating sources.

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | https://github.com/tejeshvenkat/microstructure-alpha | Code/Literature | Reference implementation for order-flow imbalance price prediction | OFI (order flow imbalance) predicts short-horizon price moves; when one side drains faster than refills, price moves | Tested on equity limit order books (LOB data), not prediction markets | Confirms OFI works in continuous LOBs. KXHIGH is discrete binary; OFI may translate via bid-size imbalance proxy |
| 2 | https://microalphas.com/order-flow-imbalance/ | Article | Clear explanation of OFI mechanics and price impact | OFI explains short-horizon price moves more reliably than trade imbalance | General market microstructure, not specifically event contracts | Core mechanism reference: order flow → price impact should apply to any LOB |
| 3 | https://nexusfi.com/a/prediction-markets/prediction-market-microstructure | Article | Dedicated to prediction market microstructure — how Kalshi/Polymarket books differ | Kalshi's CLOB has $0-$1 bounded range; spread dynamics differ from continuous futures due to probability anchoring at 0 and 1 | Authoritative for institutional microstructure, but generic to all prediction markets | Key insight: bounded price range means spreads compress nonlinearly near 0 and 1. Affects which brackets have informative microstructure signals |
| 4 | https://navnoorbawa.substack.com/p/the-mathematical-execution-behind | Research article | Detailed quant framework for prediction market alpha | Three alpha sources: binary pricing, Kelly sizing, microstructure order flow | Practitioner blog, not peer-reviewed | Confirms microstructure as a recognized alpha source in prediction markets. Directly supports H11 premise |
| 5 | https://docs.kalshi.com/websockets/orderbook-updates | API Doc | Official Kalshi orderbook WebSocket spec | Kalshi provides L2 orderbook depth with price/size per level | Public docs, may not reflect full API surface | Shows depth data IS available via WebSocket — this test uses only the 1-min OHLC proxy, which is a degraded version |
| 6 | https://arxiv.org/abs/2408.03594 | Academic paper | High-frequency OFI forecasting using point processes | Market information events are intermittent; OFI asymmetry is predictable | Tests on equities, not prediction markets | OFI forecasting methodology could apply; but KXHIGH is far lower frequency |
| 7 | https://arxiv.org/html/2505.17388v1 | Academic paper | Price dynamics in response to OFI: evidence from multiple asset classes | OFI predicts returns at short horizons (<15 min); regime-dependent predictive power | Multi-asset study, no prediction markets | Nearest empirical evidence: if OFI works across asset classes, it may work in event contracts too |
| 8 | `reports/research/volume_tiebreaker_overlay/analysis_report.md` | Repo report | Prior volume-based bracket selection was tested and failed | Buy-2nd-highest-volume bracket: +$7.26 delta over pipeline baseline; buy-highest-volume: -$25.00 (destroyed value) | Tested T-24h, not intraday microstructure; uses volume as bracket selector, not timing | CRUCIAL: volume at T-24h as bracket signal is weak. H11 uses volume intraday with spread and price context for timing — different hypothesis |
| 9 | `reports/research/market_microstructure_delta_mu/` | Repo research | Model-minus-market discrepancy tested | Delta-mu fusion (-$26.94, -22.7%) destroyed value. Market price already reflects model info at T-24h | T-24h only; does not test intraday dynamics | Reinforces that at T-24h, price is well-calibrated. Intraday microstructure may find signal where fundamental signals don't work |
| 10 | `reports/research/information_void_market_making/` | Repo research | Market making during low-info periods validated | H4: Information-void MM confirmed (4/5 criteria). Spread-capture works when no new info arrives | MM execution premium, not directional alpha | Suggests KXHIGH has microstructure-identifiable regimes (information void vs informed flow). Supports that state classification is possible |
| 11 | Cont, B. & Bouchaud, J.-P. (2013). "Price dynamics in a Markovian limit order market." | Academic literature (classic) | Foundational theory of order book dynamics | Price impact is non-linear in order flow; volume imbalance predicts short-term price moves | General microstructure theory | Theoretical foundation for why microstructure features should predict price direction |
| 12 | Cont, R. (2011). "Statistical modeling of high-frequency financial data." IEEE Signal Processing. | Academic literature | Statistical properties of HF data | Bid-ask spread, order book imbalance, and trade arrival rates carry predictive information about future price moves | Standard reference; does not address binary option markets | Confirms the feature set (spread, imbalance, volume) is standard for price prediction |
| 13 | Madhavan, A. (2000). "Market microstructure: A survey." Journal of Financial Markets. | Literature survey | Comprehensive market microstructure survey | Prices react to order flow; bid-ask spread reflects adverse selection, inventory costs, and order processing costs | Classic reference, pre-HFT era | Established framework: spread decomposition (adverse selection + inventory + processing) applies to KXHIGH market making |
| 14 | `reports/research/intraday_research_forensic_review/analysis_report.md` | Repo forensic review | Defines H11; warns about data limitations | H11: "order-flow state prediction" requires book depth, imbalance, cancellation rate — not directly available in 1-min merged data | Covers limitations of existing data | H11 as proposed requires WebSocket data we don't have. This test uses a degraded version (spread, volume, mid from OHLC). If this fails, it doesn't falsify H11 — a future WebSocket test is needed |
| 15 | Kyle, A.S. (1985). "Continuous auctions and insider trading." Econometrica. | Academic literature (foundational) | Kyle's lambda model of price impact | Price impact (λ) measures informed trading intensity; higher λ means market makers are being adversely selected. λ can be estimated from price/volume data | Classic model, requires L2 depth for precise estimation | We can estimate Kyle's λ from 1-min price/volume data as a strength-of-signal feature. If λ is high, adverse selection risk is high — useful for timing |

### Challenging sources (≥3 required)

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| C1 | `reports/research/volume_tiebreaker_overlay/analysis_report.md` | Repo research | Prior volume-as-signal tested and failed | Volume-high bracket selection produces at best +$7.26 (not significant) and at worst -$25.00 | T-24h snapshot, not intraday time series | Volume as standalone bracket signal fails. H11 uses volume in combination with spread and price — if volume alone fails at all horizons, the intraday variant may also fail |
| C2 | NexusFI prediction market microstructure article (source #3) | External article | Bounded $0-$1 pricing changes LOB dynamics | At prices near $0 or $1, spreads can be 0¢ (locked markets); the probability constraint ΣP≈1 means microstructure has different meaning | General principles, not KXHIGH-specific | If KXHIGH brackets near 0 or 1 have locked spreads (0¢), our spread-based features become uninformative for those brackets |
| C3 | Forensic review (source #14) | Repo report | Explicitly notes depth data limitations for H11 | L2 depth is needed for true order-flow features; 1-min OHLC proxies are degraded | Author's own analysis | Without depth, we lose bid-size/ask-size and trade direction. The 1-min candles have bid/ask OHLC but no size. This test's "order flow features" are incomplete proxies |

## Falsification Criteria

The hypothesis is falsified if:

1. **F1: No microstructure feature predicts 5-min midpoint direction at >55% accuracy.** If no single feature (or simple linear combination) exceeds chance-level directional prediction, no microstructure edge exists in the 1-min data.

2. **F2: Zero positive median EV after fees when trading the predicted direction as taker.** Even if directional prediction works, the spread may consume all edge. Taker entry at ask, taker exit at bid, 0.7¢/contract fee.

3. **F3: Less than 60% of cities show positive median EV.** If the signal is restricted to a single city, it's not a general property of KXHIGH microstructure.

4. **F4: Placebo test — shuffled prediction horizon labels produce positive PnL (p < 0.05).** Random timestamps should produce zero edge.

5. **F5: Fee sensitivity fails — 200% of current fees destroys all PnL, suggesting marginal edge.**

## Data Plan

**Data source**: 1-minute merged KXHIGH candles (`data/processed/merged_1min/*.csv`) for all 20 cities. Each row has bid/ask OHLC, midpoint, trade_volume, trade OHLC, and the ensemble forecast (used only as control variable).

**Period**: Jan 1, 2026 to latest available per city (varies: Jan 8 for core cities, Feb 27 for newest).
**Split**: Jan-Feb train (events up to Feb 14), Feb 15+ test (events after Feb 15). This ensures forward-looking test.
**Features** (computed from each 1-min candle):

| Feature | Definition | Rationale |
|---------|-----------|-----------|
| spread_open | yes_ask_open - yes_bid_open | Current transaction cost; wide = uncertainty, narrow = consensus |
| spread_mean | (spread_open + spread_close) / 2 | Average spread over the minute |
| mid_return_5min | midpoint(t+5) / midpoint(t) - 1 | Target variable: 5-min forward return |
| mid_return_1min | midpoint(t+1) / midpoint(t) - 1 | Additional target: 1-min forward return |
| volume_z | (trade_volume - rolling_mean_vol) / rolling_std_vol | Volume anomaly relative to recent mean (30-min window) |
| spread_relative | spread_open / midpoint | Spread as fraction of price; normalized across brackets |
| vol_price_corr | Trade OHLC range / midpoint change | Volume-to-price ratio: high vol + low price change = absorption |
| spread_compression | spread_close - spread_open | Direction of spread change within the minute |
| bid_ask_imbalance | (yes_bid_close - yes_bid_open) - (yes_ask_close - yes_ask_open) | Which side moved more — proxy for directional flow |
| hour_of_day | Hour (0-23) from candle_ts_utc | Control for diurnal patterns |

**Target**: Direction of 5-minute forward midpoint return (sign: +1 = buy, -1 = sell). Also test 1-minute and 15-minute horizons.

## Leakage Risks

1. **Price auto-correlation**: Midpoint returns are auto-correlated in thin markets. Test must use event-date holdout (no event's features used in its own prediction).
2. **Look-ahead in feature computation**: Rolling windows must use only data up to the prediction timestamp. All features are point-in-time computable.
3. **Causal confusion**: If volume predicts price direction, it could be because volume IS the price change (trade-throughs updating the midpoint). Use bid/ask-derived features (not trade price) for the main test.
4. **Spread as both feature and cost**: Spread-driven predictions may be profitable only because the feature (wide spread) indicates entry opportunity, but execution costs (half-spread) consume the edge. Must test both midpoint and taker PnL.

## Validation Split

- **Training set**: Events with event_date ≤ Feb 14, 2026 (approximately 6 weeks of data per city)
- **Test set**: Events with event_date > Feb 14, 2026 (approximately 2-6 weeks depending on city)
- **Walk-forward**: Train on 30 days, test on next 14 days, slide by 14 days. This produces multiple non-overlapping test periods.
- **Per-city**: Test each city independently. Report aggregate across cities with per-city breakdown.
- **Placebo**: Shuffle all 5-min returns across events within each city — this preserves the feature distribution but breaks temporal causality. Mean PnL across 1000 shuffles should be near zero.

## Execution Constraints

- **Entry**: Taker at ask for predicted YES buy, taker at bid for predicted YES sell. No market orders simulated — use the ask_open / bid_open at the prediction timestamp.
- **Exit**: Taker at bid for YES sell exit, taker at ask for YES buy exit. Exit after 5 minutes using first available candle's bid/ask.
- **Fees**: 0.7¢ per contract per side (Kalshi standard for active tier). Total round-trip: 1.4¢.
- **Spread cost**: Taker entry + taker exit = full round-trip spread. This is the conservative bound.
- **Position limits**: 1 contract per prediction. Scalability not addressed (would require depth data).
- **Holding period**: 5 minutes. Positions held to end of period regardless of price — no early exits (avoids cherry-picking).

## Result Summary

(TBD after analysis)
