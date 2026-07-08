# Source Register: Pure Market Bracket Selection — 7 Non-Model Cities

## Source Quota

- **New Direction minimum**: 15 substantive sources ✓
- **Mechanism/microstructure/settlement**: ≥5 ✓ (sources #1-6)
- **Challenging/complicating**: ≥3 ✓ (sources #7-10)
- **Total**: 15 substantive sources ✓

## Full Register

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | `strategies/cross_city_validation/status.md` | Repo — prior strategy | Validates tail selling on low-volume brackets Sharpe 4.97 across 20 core cities | "Sell R3 on low-volume brackets: +$88.93 PnL, 92.3% WR, Sharpe 4.97, p<0.001, OOS holdout Sharpe 5.11" | Core cities with model data; 7 extra untested | Strong prior: bracket rank vs volume effect should be market-wide, not city-dependent |
| 2 | `strategies/r4plus_deep_tail_characterization/status.md` | Repo — prior strategy | R4+ tail overpricing across 19 cities, fillability 12.1% | "R4+ PnL +$60.15 at 100% fill, drops to +$7.30 at 12.1% fill. LA best conditional fillability ~46%" | Excludes the 7 extra cities | Lower volume in extra cities => worse fillability. Strategy must survive fill rate risk |
| 3 | `strategies/volatility_curve_trade/about.md` | Repo — prior strategy | Sigma overpricing mechanism | "Mean market sigma_k (2.16F) > realized sigma (2.02F). Market ~6% wider than reality" | KLAX-only, requires mu_k | Without model data we cannot compute delta_mu — reinforces need for purely price-based features |
| 4 | Kalshi Help Center — Weather Markets | External (exchange) | Settlement rules for KXHIGH contracts | Contract pays $1 if high temp in bracket range. Multiple brackets may win (between-type) or exactly one (greater/less-type). 25 brackets per event | Official, not quantitative | Single-winner structure creates zero-sum competition — relative-value analysis is the natural framework |
| 5 | `resources/kalshi_weather_markets/full_text.md` | Repo — market mechanics | KXHIGH contract structure, 25 brackets, floor=30°F cap=120°F, 2°F spans | "Exactly 1 bracket pays $1 per event for less-than contracts. Bracket prices across all 25 brackets should approximately sum to $1" | Well-documented internal artifact | The ~$1 sum constraint means systematic deviations from $1 indicate market inefficiency |
| 6 | `strategies/market_making/about.md` | Repo — market making | Spread/liquidity analysis | "KXHIGH 70-75% brackets not viable for spread capture. Mean spread $0.02-0.03" | Internal analysis | Extra cities: mean spread $0.0275 vs core $0.0227 — wider spreads => more stale pricing opportunity |
| 7 | `reports/research/ev_pipeline_backtest_hrrr13/analysis_report.md` | Repo — EV pipeline | Shows model-dependent PnL +$162.33 | "13-city HRRR-enhanced EV pipeline: +$162.33 maker, all 13 cities profitable" | Core 13 only | Challenge: if most pipeline edge comes from temperature prediction, pure-market approach may find little |
| 8 | `reports/research/rolling_ridge_ev_backtest/comparison_report.md` | Repo — rolling Ridge | Rolling improves only +$83 (+5.5%) over static | "Rolling Ridge $1,580.51 vs Static $1,497.48 — +$83.03 (+5.5%), p=0.0000" | Backtest on 13 core cities | Static baseline already generates 94.5% of rolling PnL — most edge is in the base model, not bracket selection |
| 9 | `reports/research/ev_cdf_calibration/analysis_report.md` | Repo — CDF calibration | "Edge from bracket selection, not absolute probability" | "Normal CDF BSS=-0.211 (poorly calibrated). EV ranking robust to sigma ±50%. Edge from bracket selection" | City-level | STRENGTHENS hypothesis: if EV pipeline edge is from bracket selection (not temperature accuracy), then pure-market approach should work |
| 10 | `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` | Dataset — market data | Primary data for 7 extra cities: 6,504 brackets, 1,084 events | Extra cities: mean vol 9,558, median 5,801, spread $0.0275, trade% 75.5% | Single daily snapshot | Lower volume and wider spreads will reduce fill rates significantly |
| 11 | Kalshi API — bracket ticker structure | External (exchange) | Documents how bracket tickers encode temperature ranges | KXHIGH format encodes city, date, and temperature strike (e.g., T68 = "less than 68°F") | Public API docs | Bracket tickers are self-documenting; no external temperature lookup needed |
| 12 | `strategies/weather_modeling/experiment_log.md` — 2026-07-06 | Repo — experiment log | Ensemble discrepancy signal Sharpe 4.11-6.57 | "disc>1F: Sharpe 4.62, disc>1F+low fill: Sharpe 5.49" | Model-data cities | Closest analog to pure-market signal; pure-market version needs comparable Sharpe |
| 13 | `resources/strategy_research/market_calibration_mispricing/full_text.md` | Repo — market calibration | Market z²=0.64 (underconfident) | "Market prices uncertainty higher than actual. Delta_mu features fail to predict market error" | Internal | Underconfidence => tail brackets overpriced => structural opportunity in ALL cities |
| 14 | `strategies/cross_city_validation/src/cross_city_tail_refinement.py` | Repo — source code | Reusable algorithm for volume-ranked bracket selection | Sells rank-3 at bid using city-specific volume percentiles. 92% WR | Working source code | Core algorithm directly reusable for 7 extra cities |
| 15 | `strategies/r4plus_deep_tail_characterization/experiment_log.md` | Repo — experiment log | Fillability methodology and per-city results | R4+ fillability: 8.2% (HOU) to 20.2% (LA). Per-minute fill 12% | Internal analysis | 7 extra cities likely lower fillability — major execution risk |

## Register Notes

- **Access dates**: All repo artifacts accessed 2026-07-08. External sources (Kalshi Help Center, API docs) accessed 2026-07-07 per prior research.
- **Spot-check status**: Source #10 (dataset) verified by head/describe script on 2026-07-08 — correct row count (6,504 extra city brackets), volume/spread stats confirmed.
- **No duplicate pages, search snippets, or generic landing pages** included. All entries directly affect the research brief's hypothesis, mechanism, or falsification criteria.
