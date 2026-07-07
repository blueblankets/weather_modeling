# Experiment Log — Precipitation Edge Strategy

## 2026-07-07 — Edge A Analysis (v73)

**Hypothesis**: GFS precipitation probability at T-24h is more accurate than market-implied probability for KXRAINNYC daily rain.

**Method**: Fetched 67 settled KXRAINNYC markets from Kalshi API. Matched 60 with ACIS ground truth. Fetched GFS precipitation probability from Open-Meteo Forecast API. Compared directional accuracy and PnL at various discrepancy thresholds.

**Inputs**:
- `data/external/acis_KNYC_daily.csv` — ACIS ground truth (KNYC, Central Park)
- Kalshi API — 67 settled KXRAINNYC markets
- Open-Meteo Forecast API — GEFS precipitation_probability_max

**Key finding**: **Hypothesis FALSIFIED.** Both GFS and market achieved 90% directional accuracy on 60 events. When they disagreed (12 events), neither side was more accurate than 50/50. The GFS prob_max is a raw GEFS ensemble count, not a calibrated probability — the core methodology was flawed.

**Discovered**: The market is strongly bimodal — prices at either $0.01 or $0.99, with nothing between. At $0.99, actual rain rate is 79.3%. This 21% overpricing creates a Phase 2 candidate edge.

**Script**: `scripts/research/precip_edge_a_analysis.py`
**Outputs**: `reports/research/precipitation_markets/edge_a_results/`

**Next step**: Phase 2 — explore the $0.99 overpricing pattern with larger sample + multi-city validation.

## 2026-07-07 — Phase 2: Rain Overpricing Validation (v74)

**Hypothesis**: The Kalshi rain market systematically overprices YES contracts at $0.99 on KXRAINNYC daily markets, creating a sell-YES / buy-NO edge with asymmetric risk/reward.

**Method**: Expanded the Edge A sample from 60 to 67 settled events (including Jul 1-6, 2026 via Kalshi result field). Analyzed all-priced events for bimodality. Computed per-month overpricing rates. Executed full trade simulation (buy NO at $0.01 when YES is $0.99). Surveyed all other daily rain markets and monthly rain market structure.

**Inputs**:
- `data/external/acis_KNYC_daily.csv` — ACIS ground truth (KNYC, Central Park)
- Kalshi API — 67 settled KXRAINNYC markets (May 1 — Jul 6, 2026)
- Kalshi API — 11 monthly rain series (KXRAIN\*M), 7 other daily rain candidates
- `reports/research/precipitation_markets/edge_a_results/edge_a_summary.csv` — Edge A baseline

**Key findings**:
1. **Overpricing confirmed but modestly reduced with larger N**: 33 events at $0.98+, actual rain rate 81.8% (27/33), overpricing 18.2% (down from 20.7% with N=29). The 4 additional July events (Jul 3-6) all resolved correctly, narrowing the gap.
2. **June is the worst month**: 28.6% overpricing (N=14), compared to May's 13.3% (N=15). Suggests a seasonal pattern where rain surprises peak in June.
3. **Low-price predictions are PERFECT**: 30/30 events at $0.05- correctly predicted no rain (100.0% dry accuracy).
4. **KXRAINNYC is the ONLY daily rain market**: No other daily rain series found; strategy is single-market.
5. **Monthly markets exist but with different structure**: Multiple threshold brackets (>1in, >2in, >5in) rather than binary rain/no-rain. Some at $0.99 (KXRAINCHIM-2, KXRAINHOUM-1, KXRAINNYCM-1) but cannot be directly validated against the same methodology.
6. **No settled monthly markets available yet** for historical validation.
7. **Trade simulation**: 33 trades, 6 wins (18.2% win rate but each win pays $0.99), gross PnL +$5.67 (+$0.1718/trade), taker PnL +$5.09 (+$0.1543/trade).
8. **Live opportunity**: KXRAINNYC-26JUL07-T0 is currently priced at $0.99 with 19,614 shares volume.

**Script**: `scripts/research/precip_phase2_overpricing_analysis.py`
**Outputs**: `reports/research/precipitation_markets/phase2_results/`

**Status**: HYPOTHESIS PARTIALLY SUPPORTED — overpricing confirmed at 18.2% on 33 events. Sample size still limited (33 events, CI: 68.7%-95.0%). June shows strongest signal (28.6%). Single-market limitation reduces scalability. No other daily rain markets exist for cross-validation.

**Remaining risks**:
- CI lower bound at 68.7% still yields +$0.05/share EV, so the trade is positive EV even in worst-case observed scenarios
- Monthly markets can't be validated yet (no settled data)
- The overpricing pattern may change as the market matures and more participants learn about it
- Fills on YES side may be limited despite high volume
- No multi-city or multi-market replication possible

**Next step**: Consider transitioning from research to decision: the data supports a small-scale live test. The risk/reward is compelling (max loss $0.01/share, max gain $0.99/share). A $100 test (10,000 shares) risks $100 to potentially gain $9,900 over 33 trade cycles. With observed 6/33 false positive rate, expected PnL = +$5,090 as taker or +$5,520 as maker over 33 trades.
