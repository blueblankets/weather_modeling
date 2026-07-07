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
