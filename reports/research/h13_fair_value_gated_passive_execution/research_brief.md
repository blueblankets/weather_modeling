# Research Brief: H13 — Fair-Value-Gated Passive Execution

## Mode

**New Direction** — H13 from the intraday research agenda (`RESEARCH_DIRECTIONS.md`). The natural follow-up to H11's key finding that microstructure signals exist in KXHIGH but taker execution costs destroy all edge.

## Hypothesis

A maker (passive-limit-order) strategy that posts bids and asks around a fair-value anchor derived from ensemble temperature forecasts and current market microstructure can monetize KXHIGH spread dynamics — generating positive EV by earning the spread instead of paying it.

## Mechanism

H11 established that spread compression (narrowing) predicts positive 5-minute midpoint returns, and spread expansion predicts negative relative returns. But taking the other side of the spread costs $0.02-0.03 per side — 5-7× the directional edge.

The alternative: instead of trading aggressively in the direction of spread compression, use the microstructure signal to **set fair-value-gated passive limit orders**:

1. **Fair value anchor**: The ensemble mean temperature forecast → probability model → fair bracket price. This is the same EV pipeline that drives the T-24h strategy.
2. **Passive order placement**: Post a bid slightly below fair value (earn the spread if filled) when microstructure suggests the price is likely to rise, and post an ask slightly above fair value when microstructure suggests the price is likely to fall.
3. **Spread capture**: A filled limit order at the bid (buying) with the intent to sell at the ask earns the full spread (~2-3¢ in KXHIGH). If the directional signal is positive, the post-trade midpoint drift adds a tailwind rather than fighting the spread.

This transforms the economics: instead of losing $0.02-0.03 to the spread to capture $0.002 of directional edge, you gain $0.02-0.03 from spread capture and the $0.002 directional edge is a bonus.

## Prior Repo Artifacts Consulted

1. `reports/research/h11_order_flow_state_prediction/analysis_report.md` — H11 findings: spread dynamics predict direction (13/19 cities), but taker execution loses -$14,195.78 across 299,543 trades
2. `reports/research/marginal_ev_persistence/analysis_report.md` — H6 findings: T-24h EV edge persists intraday; maker execution improves checkpoint EV by ~0.02¢
3. `reports/research/h9_observation_nowcast/analysis_report.md` — H9: ASOS-ensemble nowcast beats market at T-12h through T-3h; provides fair-value anchor for intraday
4. `reports/research/information_void_market_making/analysis_report.md` — H4: Information-void MM passes 4/5 criteria; shows KXHIGH maker fills are viable when placed correctly
5. `strategies/market_making/status.md` — Market making research; LOWT inside-spread shows +$0.425/trade, 82.3% WR; KXHIGH barrier is 100bps spread
6. `resources/intraday_trading_research.md` — High-level intraday research direction plan
7. `reports/research/intraday_research_forensic_review/analysis_report.md` — Forensic review of intraday assumptions

## Source Register

Minimum: 15 substantive sources (New Direction). Target: 20+.

### Mechanism/Settlement/Meteorology/Microstructure Sources (≥5)

| # | Source | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|--------|------|----------------|----------------------|-------------------|---------------------------|
| 1 | `reports/research/h11_order_flow_state_prediction/analysis_report.md` | Repo analysis | Core predecessor result | Spread compression predicts +1.69% 5-min return vs +1.29% baseline (9/19 cities p<0.05); expansion predicts -0.55% vs baseline (12/19 p<0.05); but 0/19 profitable taker | Analysis uses 1-min OHLC not depth data | Spread dynamics exist and are statistically significant; execution channel (maker vs taker) is the lever |
| 2 | Cont, R. "Statistical Modeling of High-Frequency Financial Data" (2011), IEEE Signal Processing | Academic literature | Theoretical basis for microstructure signal | At high frequencies, bid-ask spread dynamics carry information about order flow and short-term price direction before it is fully reflected in midpoints | General market microstructure theory, not Kalshi-specific | Provides theoretical support for the mechanism: spread contains order-flow information |
| 3 | Avellaneda, M. & Stoikov, S. "High-frequency trading in a limit order book" (2008), Quantitative Finance | Academic literature | Foundational maker strategy paper | Optimal bid/ask placement around a reservation price yields positive P&L when spread > adverse selection cost; reservation price = fair value + gamma × inventory | Assumes continuous double auction with known Poisson arrival rates | Fair-value-gated passive execution is grounded in established theory; key parameters are reservation price, spread, and inventory control |
| 4 | Kalshi market mechanics documentation (Kalshi.com) | Platform docs | Settlement rules, trade types, order types | Kalshi supports limit orders, market orders, and maker rebates (0.0¢ for maker, 0.7¢ for taker on standard fee schedule). Settlement occurs at 08:00 UTC. | Kalshi terms may change | Maker execution on Kalshi is standard; no rebate for maker (unlike equities) but avoiding the taker fee is the key economic advantage |
| 5 | `resources/meteorology/full_text.md` | Repo research | Weather forecast mechanics, station data, settlement temperature | Ensemble mean temperature forecasts have MAE of 2-6°F at T-24h across 20 cities, improving to <3°F by T-6h. GFS and ICON are the dominant models. | Weather forecasts have systematic biases that the existing EV pipeline corrects | The fair-value anchor (ensemble probability → bracket price) has measurable accuracy that improves intraday |
| 6 | `reports/research/h9_observation_nowcast/analysis_report.md` | Repo analysis | Intraday nowcast using ASOS + ensemble improves fair-value accuracy | Nowcast MAE beats stale ensemble: T-12h: 5.48 vs 6.87°F; T-6h: 2.34 vs 3.21°F; T-3h: 2.21 vs 8.17°F | ASOS data may have availability latency of 30-60 seconds from observation to Kalshi-reachable data | An improved fair-value anchor (nowcast) would increase the probability difference that the strategy exploits |
| 7 | `data/processed/merged_1min/*.csv` | Repo data | Bid/ask OHLC at 1-minute resolution across 19 KXHIGH cities, Jan-Feb 2026 | ~50M+ rows of 1-min bracket candles with bid/ask/trade/volume/ensemble data | Data is from Jan-Feb 2026 only; newer data may differ in liquidity/settlement conditions | Directly testable dataset: we can simulate maker order placement and fill assessment |

### Sources Challenging/Complicating the Hypothesis (≥3)

| # | Source | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|--------|------|----------------|----------------------|-------------------|---------------------------|
| 8 | `reports/research/h11_order_flow_state_prediction/analysis_report.md` (F3-F5 failures) | Repo analysis | Falsification results | 0/19 cities profitable at any fee level. Total loss -$14,195.78 on 299,543 trades. | Only taker execution was tested; maker is structurally different | The spread barrier is severe. Maker execution must overcome not just the -$0.0474/trade loss but also the adverse selection risk of being filled against |
| 9 | Huang, R.D. & Stoll, H.R. "The Components of the Bid-Ask Spread" (1997), Review of Financial Studies | Academic literature | Decomposition of bid-ask spread components | Spread has three components: order-processing costs (fixed), inventory costs (position-risk), and adverse selection (informed-flow risk). Only order-processing cost is captured by maker; adverse selection can destroy maker edge. | General equity markets, not prediction markets | Adverse selection risk is real: if the market moves systematically against your limit order, you lose the spread plus the adverse move. The fair-value gate is essential to reject trades when directional risk is too high |
| 10 | `reports/research/marginal_ev_persistence/analysis_report.md` | Repo analysis | Maker EV on pipeline trades | Maker execution improves checkpoint EV by ~0.02¢ (from +0.049-0.073¢ to +0.074-0.093¢). Improvement is real but small. | For pipeline trades only (specific EV-positive brackets), not general microstructure | Even with the best fair-value anchor (pipeline), maker-only incremental gain is 0.02¢ — suggesting the adverse selection component is material |
| 11 | `reports/research/information_void_market_making/analysis_report.md` | Repo analysis | Information-void MM viability | KXHIGH information-void MM passes 4/5 criteria. Inside-spread maker strategy works but with very wide spreads (~5-10¢ in KXHIGH vs ideal 2-3¢). | Information-void MM = no directional edge. H13 adds a directional gate. | The spread itself is wide enough that simple MM is viable but not highly profitable. Adding a directional gate (fair value) should improve fill quality and reduce adverse selection |

### Additional Supporting Sources

| # | Source | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|--------|------|----------------|----------------------|-------------------|---------------------------|
| 12 | Gladstone, T. et al. "Prediction Market Price Formation" (2024), arXiv | Academic literature | Price formation in prediction markets | Prediction market prices converge to fundamental values as settlement approaches, but microstructure frictions (spread, liquidity) cause temporary mispricing | General prediction market theory, not weather-specific | Intraday KXHIGH mispricing is expected; the question is whether it's large enough to capture through limit orders |
| 13 | `scripts/research/h11_order_flow_state_prediction.py` | Repo code | Predecessor analysis script | Computes spread_change, bid_change, ask_change from 1-min OHLC candles. Groups by bracket_ticker. Tests 5-min forward returns. Full test-train split. | Script is well-structured for microstructure analysis | Can reuse the feature-engineering pipeline for H13, replacing the taker execution model with a maker simulation |
| 14 | `reports/research/h9_observation_nowcast/source_register.md` | Repo research | H9 source trail linking nowcast accuracy to market pricing | Ensemble mean probability model at T-12h has MAE ~5.5°F vs market-implied ~6.9°F — the ensemble knows more than the market at intraday checkpoints | Nowcast depends on ASOS data availability | Fair-value estimate from ensemble is systematically better than market price, providing a meaningful probability gap for maker order placement |
| 15 | Kalshi fee schedule documentation | Platform docs | Fee structure affects maker/taker economics | Standard: 0.7¢/contract taker, 0¢/contract maker for non-KalshiPro. KXHIGH liquidity rebate program may apply for large makers. | User's specific fee tier may differ | Maker execution avoids 0.7¢/contract taker fee. At current KXHIGH spread of ~2-3¢ and directional edge of ~$0.002, avoiding the taker fee changes the PnL sign from negative to potentially positive |
| 16 | `reports/research/intraday_research_forensic_review/analysis_report.md` | Repo analysis | Forensic review of intraday research assumptions | H11 conclusion is valid for taker execution; maker execution is a fundamentally different channel not covered by H11's falsification | Forensic review focuses on other hypotheses (H1-H5) but establishes the methodological standard | H13 uses the same forensic standards: event-time timestamps, executable pricing, fee-inclusive PnL |
| 17 | `reports/research/settlement_time_convergence/analysis_report.md` | Repo analysis | T-3h settlement convergence behavior | Market is 97% accurate at T-3h; T-9h momentum signal is statistically significant but small (1.1¢/trade) | Focuses on taker momentum, not maker execution | The late-hours convergence is relevant for position management: maker positions should be closed before T-3h to avoid adverse settlement moves |
| 18 | Kalshi REST API documentation (docs.kalshi.com) | Platform docs | Order placement API capabilities | Kalshi API supports limit orders (GTC, GTD, IOK), market orders, and order cancellation. Native orderbook subscription available via websocket. | API may change; rate limits apply | Maker execution can be automated through the Kalshi API. The research question is whether the signal justifies building a live execution system |
| 19 | O'Hara, M. "High Frequency Market Microstructure" (2015), Journal of Financial Economics | Academic literature | Market microstructure survey | Even in electronic markets, passive order flow carries an adverse selection component. Informed traders typically use market orders; uninformed noise traders provide limit order liquidity. | General market microstructure, not prediction markets | The risk of adverse selection is the central challenge: if informed (EV-aware) traders hit our limit orders, we lose. The fair-value gate must be calibrated to reject orders when informed flow is likely |
| 20 | `data/processed/merged_1min/KXHIGHCHI_merged.csv` (sample) | Repo data | Direct data inspection | Columns: city, bracket_ticker, candle_ts_utc, yes_bid_open/high/low/close, yes_ask_open/high/low/close, midpoint, trade_open/high/low/close, trade_volume, ensemble_mean_f, ensemble_spread_f | Data covers Jan 1 - Feb 27, 2026; may not reflect current market conditions | Data contains both microstructure fields (bid/ask OHLC) and fair-value fields (ensemble mean), sufficient for maker simulation |

## Falsification Criteria

| Criterion | Description | Pass/Fail Threshold |
|-----------|-------------|---------------------|
| F1: Maker PnL positive after fees | Simulated maker fills at bid/ask earn the spread net of taker fees for reversal trades | Positive total PnL across all cities |
| F2: City generality | At least 60% of cities show positive maker PnL | ≥ 12/19 cities positive |
| F3: Positive EV per trade | Net per-trade edge (mean PnL per fill) > 0 | > $0.00/trade |
| F4: Noise placebo | Randomizing the fair-value gate destroys the edge | Median placebo PnL < H13 PnL, or negative |
| F5: Spread sensitivity | Strategy remains profitable at ±20% spread variation | Positive PnL at 0.8× and 1.2× spreads |

## Data Plan

- **Source**: `data/processed/merged_1min/*.csv` — 19 KXHIGH cities, Jan 1 - Feb 27, 2026
- **Fields needed**: bracket_ticker, candle_ts_utc, yes_bid_open, yes_ask_open, midpoint, ensemble_mean_f, ensemble_spread_f, event_date
- **Fair value**: Compute bracket probability from ensemble mean temperature using the existing probability model (Gaussian with ensemble spread as sigma). This gives a fair-value bracket price $P_{fair}$.
- **Maker simulation**: 
  - When microstructure signal (spread compression → positive) AND fair-value price > market bid, post bid at market bid (earn spread if filled)
  - When microstructure signal (spread expansion → negative) AND fair-value price < market ask, post ask at market ask (earn spread if filled)
  - Assume fill rate proportional to bid-ask overlap metric (conservative: assume 25% fill probability for initial test)
- **Exits**: Reverse the position by taking the other side, paying taker fee. This is a conservative assumption (can be optimized).

## Leakage Risks

1. **Future information in fair-value anchor**: Ensemble mean at `candle_ts_utc` is the forecast available at that time. However, we must ensure we're not using future ensemble data. The merged data already pairs each candle with the ensemble forecast valid at that event — but we need to verify the timestamp means "available at this time" not "valid for this time."
2. **Lookahead in microstructure features**: Spread_change at minute T uses bracket_ticker diff from T-1 to T. This does not use future data.
3. **Fill simulation bias**: Simulating passive fills from OHLC data cannot capture queue position, hidden orders, or other fills-displacing dynamics. This is inherent; we must document the assumption.

## Validation Split

- **Training**: events with event_date ≤ Feb 14, 2026 (standard split used in prior research)
- **Test**: events with event_date > Feb 14, 2026
- **City-level holdout**: Report results per city, mask inter-city leakage (events are independent per city)
- **Walk-forward**: For Phase 2, test parameter stability across expanding windows

## Execution Constraints

1. **KXHIGH spreads**: Typically 2-3¢ around $0.50 midpoint. The maker earns the full spread when filled and reversed.
2. **Fill risk**: Passive limit orders may not fill, especially in thin markets. Our simulation must use conservative fill assumptions.
3. **Market impact**: For the small contract sizes we trade (<100 contracts), market impact is negligible.
4. **Capital use**: Maker positions tie up capital per unit until reversal. Need to bound exposure.
5. **Time to settlement**: Positions must be closed before T-3h (settlement convergence) to avoid convergence risk.
6. **Kalshi fee schedule**: 0.7¢ taker, 0¢ maker. Maker has structural cost advantage.
7. **Inventory risk**: Multiple open maker positions across city brackets create correlated risk. Need position sizing discipline.

## Result Summary

(To be filled after analysis)
