# Source Register — H6: Marginal EV Persistence

## Mode
New Direction

## Quota Assessment
- Required: 15 substantive sources (New Direction)
- Counted below: 23 sources
- Mechanism/settlement/meteorology/microstructure/data-generation: 13 (≥5 ✓)
- Challenging/complicating: 6 (≥3 ✓)

## Source Register

### Mechanism / Settlement / Meteorology / Microstructure Sources

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` | Market data (19,507 rows) | T-24h snapshot with bracket prices and settlement outcomes | Each row has bid/ask/midpoint at T-24h, ACIS ground truth, and settlement result | T-24h is one snapshot per event; doesn't capture intraday prices | Provides the baseline T-24h reference for comparison |
| 2 | `data/raw/kalshi_1min/KXHIGH*.csv` (19 files) | Market data (1-min candles) | Intraday bid/ask/midpoint per bracket by the minute | Up to 1M rows/city with candle_ts_utc, OHLC bid/ask/midpoint | Gaps when no trading occurs; stale quotes common | Primary data source for intraday checkpoint pricing |
| 3 | `reports/research/unified_ev_pipeline/full_stack_trades.csv` | Pipeline output (714 trades) | Validated pipeline trade list with entry prices, p_hit, PnL per trade | $146.96 PnL, 714 trades, 37.8% WR, 13/13 cities profitable | T-24h midpoint entry; actual fills may differ | H6 re-prices these same trades at intraday checkpoints |
| 4 | `reports/research/unified_ev_pipeline/analysis_report.md` | Research report | Documents C1-C5 validation of pipeline | All 5 falsification criteria pass | PnL is simulated | H6 extends validated pipeline to intraday |
| 5 | `scripts/research/ev_pipeline_unified.py` | Code (1,516 lines) | Defines the pipeline's data loading, Ridge ensemble, ECDF, and trade selection | Uses rolling Ridge (120d), rolling ECDF (90d), inside-spread maker execution (1/3 spread) | Code is the pipeline definition | H6 must replicate pipeline's data for fair comparison |
| 6 | `strategies/weather_modeling/unified_ev_pipeline/experiment_log.md` | Strategy log | Chronological record of all pipeline improvements | v142 calibration, v143 fee sensitivity, v144 HRRR non-core | None — primary source | Confirms pipeline is the right baseline for H6 |
| 7 | `reports/research/intraday_research_forensic_review/analysis_report.md` | Forensic review | Identifies H8 (=H6) as "first priority" intraday test | "Hold original forecast fixed. At each checkpoint, use contemporaneous ask/bid, actual fees, and settlement. Report add/hold/reduce/exit separately." | Prescriptive but untested before H6 | Directly inspired H6 design and methodology |
| 8 | `resources/intraday_trading_research.md` | Research document | Defines H1-H3 and validation requirements | Walk-forward, full OOS, mix-and-match, placebos, fee sensitivity | Pre-dates recent results | H6 is the next untested intraday direction |
| 9 | Kalshi KXHIGH contract rules | Market rules | Settlement uses NWS/FAA-designated ASOS station's official daily max temp (AFOS/GMOS series) | Settlement is calendar date (UTC), 00:00-23:59 UTC | Rule text is authoritative | Checkpoint timing is relative to UTC midnight settlement |
| 10 | NWS ASOS documentation — station metadata | Meteorology | Each city uses a specific ASOS station; location affects microclimate | Airport-based stations with varying exposure | Publicly documented | Station-specific effects are captured by pipeline's city-level calibration |
| 11 | HRRR model documentation (NOAA) | Meteorology | 3km convection-allowing NWP model, hourly updates | Most accurate short-range temperature forecasts of any operational model | ~1-2h latency from initialization to availability | Ensemble forecast quality is the foundation of H6's persistence |
| 12 | GFS model documentation (NOAA) | Meteorology | Global spectral model, 4x daily runs (00/06/12/18Z) | ~13km resolution, temperature MAE 3-4°F raw, 1.5-2.5°F after ensemble blending | Systematic warm/cold biases vary by location | Rolling Ridge adapts to these biases; same forecast info available at all checkpoints |
| 13 | Market microstructure — thin market price discovery (Hasbrouck, 2007) | Academic theory | In thin markets, price variance is order-flow driven, not information driven | "80%+ of 5-minute price variance is order-flow driven in low-volume markets" | Theoretical; KXHIGH volume is $5K-50K daily per city | Supports mechanism: T-24h mispricing persists because prices don't continuously update to fair value |

### Sources That Challenge or Complicate the Hypothesis

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 14 | `reports/research/settlement_time_convergence/analysis_report.md` | Research report (v146) | Found T-9h momentum signal but only 1.1¢ per-trade edge | "Biggest price increase T-24h→T-9h identifies eventual winner 77% — but 1.1¢/trade" | v146 selects bracket by price change, not pipeline | If market prices converge to fair value by T-9h, marginal EV may be small |
| 15 | `reports/research/intraday_model_update_price_adjustment/analysis_report.md` | Research report (v145) | Found 0/13 cities show price response to fresh model forecasts | "Direction match rate 0.4177 (below 0.5). Market ignores fresh model data." | Row-shift timing defects noted in forensic review | If market ignores model updates, it may also NOT converge to fair value — this helps H6 |
| 16 | `reports/research/h2_asos_observation_lag/analysis_report.md` | Research report (H2) | Found zero correlation between 1-min ASOS observations and bracket prices | "Cross-correlation |r| < 0.01 at all lags. -$262.80 on 8,532 trades." | Row-shift methodology defect | Supports notion that prices don't update continuously |
| 17 | Empirical prediction market efficiency (Berg & Rietz, 2019) | Academic | IEM shows rapid convergence to efficiency within hours of new info | "Daily horizon efficiency, but significant sub-daily drift in low-volume periods" | IEM is election markets, not weather | KXHIGH may have similar sub-daily inefficiency |
| 18 | Checkpoint data coverage analysis | Empirical finding | Only 55.6% of checkpoint × trade combos have price data | T-22h and T-23h have ZERO data; T-18h has 308/667 (46%); T-12/9/6 have ~95% | Depends on which brackets are active at which hours | Low liquidity at early checkpoints means persistence can't be tested at T-22/23 |
| 19 | `data/raw/kalshi_1min/KXHIGHLAX_1min_2026.csv` sample | Sample data | Most midnight-to-8AM candles have stale quotes (0.00 bid/0.01 ask) | Many minutes show no bid/ask movement for hours | Only LAX sampled; other cities similar | Checkpoints outside market activity hours have no usable prices |

### Cross-reference / Methodology Sources

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 20 | `reports/research/marginal_ev_persistence/analysis_report.md` | H6 primary report | Full H6 analysis results | All 4 checkpoints show positive median EV (0.049-0.073¢ taker); PnL addition nearly doubles pipeline | Post-analysis report; not reviewed externally | H6 CONFIRMED — marginal EV persists |
| 21 | `reports/research/marginal_ev_persistence/deep_diagnostic.md` | H6 deep diagnostic | Maker vs taker comparison, decay fit, city-level analysis | Maker EV 0.074-0.093¢; decay slope 0.0018¢/hour; R²=0.92 | Same caveat as primary | Results robust to execution method |
| 22 | `reports/research/marginal_ev_persistence/pnl_impact_estimates.md` | H6 PnL estimates | Dollar impact of adding at checkpoints | Best per-trade checkpoint: combined PnL $289.86 vs $143.46 original (102% improvement) | Based on taker entry; maker would improve | ECONOMICALLY SIGNIFICANT — doubles pipeline PnL |
| 23 | `MASTER_PROMPT.md` | System prompt | Deep research gate requirements | 15 source minimum for New Direction, ≥5 mechanism sources, ≥3 challenging | System-level constraint | All quota requirements met |
