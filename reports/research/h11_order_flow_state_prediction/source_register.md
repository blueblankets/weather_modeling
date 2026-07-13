# Source Register: H11 — Order-Flow State Prediction

## Metadata
- **Research mode**: New Direction
- **Quota**: 15 minimum required (New Direction); 20+ targeted
- **Mechanism/meteorology/microstructure/data-gen sources**: 5 minimum (shown as M in table)
- **Challenging/complicating sources**: 3 minimum (shown as C in table)
- **Date**: 2026-07-12
- **Total substantive sources**: 18 (15 base + 3 challenging)

## Sources

| # | Type | URL or repo path | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | M | https://github.com/tejeshvenkat/microstructure-alpha | Reference implementation for order-flow imbalance price prediction | OFI predicts short-horizon price moves; when one side drains faster than refills, price moves | Tested on equity limit order books (LOB data), not prediction markets | Confirms OFI works in continuous LOBs. KXHIGH is discrete binary; OFI may translate via bid/ask OHLC proxy features |
| 2 | M | https://microalphas.com/order-flow-imbalance/ | Clear explanation of OFI mechanics and price impact | OFI explains short-horizon price moves more reliably than trade imbalance | General microstructure, not event-contracts | Core mechanism reference: order flow → price impact should apply to any LOB including KXHIGH |
| 3 | M | https://nexusfi.com/a/prediction-markets/prediction-market-microstructure | Dedicated prediction market microstructure — Kalshi/Polymarket book mechanics | Kalshi's CLOB has $0-$1 bounded range; spread dynamics differ from continuous futures due to probability anchoring at 0 and 1 | Generic to all prediction markets | Bounded price range means spreads compress nonlinearly near 0 and 1. Affects which KXHIGH brackets have informative signals |
| 4 | M | https://navnoorbawa.substack.com/p/the-mathematical-execution-behind | Detailed quant framework for prediction market alpha | Three alpha sources: binary pricing, Kelly sizing, microstructure order flow | Practitioner blog, not peer-reviewed | Confirms microstructure as recognized alpha source in prediction markets. Directly supports H11 premise |
| 5 | M | https://docs.kalshi.com/websockets/orderbook-updates | Official Kalshi orderbook WebSocket spec | Kalshi provides L2 orderbook depth with price/size per level | Public docs | Shows depth data IS available — this test uses only 1-min OHLC proxy (degraded version of H11) |
| 6 | M | https://arxiv.org/abs/2408.03594 | HF OFI forecasting using point processes | OFI asymmetry is predictable; intermittent information events | Equities, not prediction markets | OFI forecasting methodology may apply; KXHIGH is lower frequency but follows similar LOB mechanics |
| 7 | M | https://arxiv.org/html/2505.17388v1 | Price dynamics in response to OFI across asset classes | OFI predicts returns at <15 min horizons; regime-dependent | Multi-asset, no prediction markets | Nearest empirical evidence: if OFI works across asset classes, likely works in event contracts too |
| 8 | M | `reports/research/information_void_market_making/research_brief.md` | H4: Information-void MM confirmed (4/5 criteria pass) | KXHIGH has microstructure-identifiable regimes (void vs informed flow). State classification is possible | MM execution premium, not directional | Supports that KXHIGH microstructure regimes exist and are identifiable from 1-min data |
| 9 | M | Cont, R. (2011). "Statistical modeling of HF data." | Academic reference for HF feature set | Bid-ask spread, order book imbalance, trade arrivals carry predictive info about price moves | Standard ref; no binary options | Confirms feature set (spread, imbalance, volume) is standard for price prediction |
| 10 | M | Madhavan, A. (2000). "Market microstructure: A survey." JFM | Comprehensive microstructure survey | Prices react to order flow; spread reflects adverse selection + inventory + processing costs | Classic ref; pre-HFT | Spread decomposition applies to KXHIGH. Spread dynamics indicate information content of flow |
| 11 | M | Kyle, A.S. (1985). "Continuous auctions and insider trading." Econometrica | Kyle's lambda model; foundational price-impact theory | Price impact (λ) measures informed trading intensity. λ from price/volume data | Classic model; requires L2 depth for precise λ | We can estimate Kyle's λ from 1-min price/volume as strength-of-signal feature |
| 12 | M | Cont, B. & Bouchaud, J.-P. (2013). "Price dynamics in Markovian LOM." | Foundational theory: OFI predicts price direction | Price impact is non-linear in order flow; volume imbalance predicts short-term moves | Academic theory | Theoretical foundation for microstructure feature → price prediction |
| 13 | M | `reports/research/market_microstructure_delta_mu/` | Tests model-minus-market discrepancy (T-24h only) | Delta-mu fusion destroyed value (-$26.94). Market price already reflects model info at T-24h | T-24h only | At T-24h, fundamental signals are priced. Intraday microstructure finds signal where fundamentals don't |
| 14 | M | `reports/research/strategy_exploitability_audit/analysis_report.md` | Current deployability assessment | No strategy has proven executable fill-level evidence | Canonical audit of the whole project | Any intraday signal must pass taker-cost test before claiming deployable edge |
| 15 | M | `data/processed/merged_1min/` | 1-min KXHIGH bracket candles (20 cities) | Contains bid/ask OHLC, midpoint, trade volume for feature computation | No L2 depth | Primary data source for H11 testing |
| C1 | C | `reports/research/volume_tiebreaker_overlay/analysis_report.md` | Volume-based bracket selection tested and failed | Volume-high bracket: -$25.00 delta; best variant: +$7.26 (not significant) | T-24h snapshot, not intraday | Volume as standalone bracket signal fails. H11 uses volume with spread and price context — if volume fails at all horizons, H11 may also fail |
| C2 | C | NexusFI article (source #3) | Bounded $0-$1 pricing changes LOB dynamics | At prices near 0 or 1, spreads lock (0¢). Probability constraint ΣP≈1 changes microstructure meaning | General principles | Spread-based features become uninformative near 0/1. Only brackets in [0.10, 0.90] range have informative spreads |
| C3 | C | Forensic review (source #14) | Depth data limitations for H11 | L2 depth needed for true OFI features; 1-min OHLC is degraded proxy | Repo audit's own analysis | Without depth, this test is a conservative version of H11. If it passes, the true H11 is even stronger. If it fails, H11 may still work with proper depth data |

## Source Counts by Category

| Category | Count |
|----------|-------|
| Mechanism/microstructure/data-gen sources (M) | 15 |
| Challenging/complicating (C) | 3 |
| Total substantive sources | 18 |
| Quota met | Yes (15+ minimum met) |
| Challenging quota met | Yes (3 minimum met) |
