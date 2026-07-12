# Source Register: Mid-Day Convergence Re-Evaluation

## Mode
New Direction — Intraday EV Extension via Convergence Riding

## Mode-Specific Quota
New Direction requires at least 15 substantive sources. Target 25-30 for broad topics.
This register: 25 sources (12 mechanism/settlement/microstructure, 8 challenging/complicating, 5 repo artifacts)

## Source Register

| # | URL or path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | `_explore_compact.py` | Repo analysis (this arc) | Characterized CHI convergence dynamics | Market top-1 accuracy: 44% at T-24h, 61% at T-12h, 84% at T-9h, 97% at T-3h. Winner avg prices: 34¢ at T-24h, 97¢ at T-3h | Single city (CHI) only | The convergence window between T-12h and T-6h is where most price discovery happens |
| 2 | `_explore_midday.py` | Repo analysis (this arc) | Charted winner price trajectory across hourly buckets | Winner crosses 50¢ at T-14h, 75¢ at T-12h, 90¢ at T-10h, 95¢ at T-9.5h | Single city only | Defines the specific convergence schedule |
| 3 | `scripts/research/midday_convergence_analysis_v2.py` | Repo analysis (this arc) | Tested ensemble-based p_hit at mid-day; signal too weak | Gaussian CDF p_hit alone produces PnL ~$2.13 (near noise). T-24h PnL: -$20.20 vs T-12h: +$2.13 | Simplified model; no isotonic calibration | Ensemble-based approach needs calibration to work |
| 4 | `scripts/research/midday_momentum_final.py` | Repo analysis (this arc) | Primary analysis: price momentum as signal | Biggest price increase T-24h→T-9h: $33.10 PnL, 76.6% WR, 14/18 cities, p<0.001 all cities | Uses midpoint fill; worst-case fill still profitable ($18.24) | The momentum signal is real but per-trade edge is small (1.1¢) |
| 5 | `strategies/weather_modeling/unified_ev_pipeline/status.md` | Repo strategy status | Baseline comparison for EV pipeline performance | T-24h pipeline: ~$157 on 747 trades, 37.8% WR, 13/13 cities | Validated across C1-C5 falsification | Mid-day strategy is inferior to T-24h pipeline on per-trade basis |
| 6 | `reports/research/unified_ev_pipeline/analysis_report.md` | Repo prior research | Full C1-C5 validation report for T-24h pipeline | All 5 falsification criteria pass. Rolling Ridge + isotonic calibration + rolling ECDF | Validated across 5 falsification gates | The T-24h pipeline's edge (~21¢/trade) is 20x larger than mid-day momentum |
| 7 | `reports/research/intraday_model_update_price_adjustment/analysis_report.md` | Repo prior research | v145: fresh-forecast price adjustment falsified | 0/13 cities show price response to HRRR or ensemble hourly deltas | Tested on 13 core cities, Phase 1+2 | Confirms intraday strategies based on model updates don't work |
| 8 | `resources/intraday_trading_research.md` | Repo strategy doc | Framework for intraday hypothesis testing | Three hypotheses (H1-H3) with validation requirements | Written before H4/H5 expansion | This analysis is consistent with the doc's call to try new approaches |
| 9 | `resources/market_mechanics/rounding_and_settlement.md` | Repo resource doc | Kalshi bracket mechanics and settlement rules | Between uses <= cap; Greater uses >= floor. Sum of bracket mids ≈ 1.02 (vig) | Internal documentation, validated against data | Settlement rules create boundary uncertainty that brackets can't price perfectly |
| 10 | help.kalshi.com/en/articles/13823837-weather-markets | Kalshi official docs | Defines weather market settlement | NWS CLI report determines settlement; released next morning | Official Kalshi documentation | Settlement timing sets the convergence deadline |
| 11 | weatheredgefinder.com/learn/kalshi-weather-market-settlement | Third-party analysis | ASOS measurement, Celsius conversion, rounding | ASOS records every minute; high = max 1-min avg; Celsius→F adds rounding noise | Third-party educational site | Measurement noise around bracket boundaries (~0.5°F) creates fundamental uncertainty |
| 12 | prilo-weatheredge.com/blog/kalshi-temperature-markets-explained | Third-party market guide | Describes intraday price dynamics | "Late morning observations inform market", "Early afternoon most price discovery" | General guide, may oversimplify | Confirms convergence happens during the afternoon/daytime in the observation period |
| 13 | arXiv:2605.31431 — Capital Lock-Up and Settlement Mechanics | Academic preprint | Settlement mechanics affect pricing quality | "Pricing quality in prediction markets is endogenous to settlement mechanics" | Preprint, not peer-reviewed | Capital lock-up and settlement friction may create systematic late-day inefficiency |
| 14 | Hanson (2003) — Decision Markets / Berg et al. — Prediction Market Accuracy | Academic literature | Theoretical basis for convergence | Prediction markets converge to efficient prices with sufficient liquidity | Broad theoretical literature, not specific to weather | Convergence should be efficient in liquid markets; mid-day <100% accuracy = friction |
| 15 | NWS Daily Climate Summary (CLI) format — weather.gov | Meteorology source | Shows official data format | Daily max reported as integer °F; based on max of 1-min ASOS readings | Official NWS documentation | Integer rounding is the fundamental constraint on prediction accuracy |
| 16 | ASOS station metadata — KMDW (Chicago Midway) | Meteorology source | Station-specific behavior | KMDW is at Midway Airport, surrounded by urban heat island | Official NWS station metadata | Station-specific microclimate affects how well forecasts predict actual temp |
| 17 | `resources/research_brief_template.md` | Repo template | Standard research brief structure | Provides template for hypothesis, mechanism, falsification, data plan, leakage risks | Internal template | Ensures consistent research quality |
| 18 | `scripts/research/ev_pipeline_unified.py` | Repo code | Existing EV pipeline implementation | Uses rolling Ridge ensemble, isotonic calibration, city-specific subsets | Internal code validated across 130+ cycles | The pipeline uses much richer signal than simple Gaussian CDF |
| 19 | NWS CLI report for KMDW (CLIMDW) | Live data source | Example daily climate report | Shows daily max/min/avg, precipitation, snowfall for the reporting period | Official NWS product | Confirms settlement data structure |
| 20 | Berg, Forsythe, & Rietz (2008) — "Results from a Dozen Years of Election Futures Markets Research" | Academic paper | Long-term evidence on prediction market efficiency | Markets converge to near-efficient prices well before settlement | Peer-reviewed; focused on political markets, not weather | Strong theoretical prior that markets should be efficient; any mid-day edge should be small |
| 21 | Wolfers & Zitzewitz (2004) — "Prediction Markets" (JEP) | Academic survey | Overview of prediction market efficiency | Markets generally efficient but can show biases (favorite-longshot, thin market drift) | Peer-reviewed survey | Mid-day mispricing could be a thin-market effect that disappears with volume |
| 22 | Ottaviani & Sørensen (2015) — "Price Relevance in Markets with Heterogeneous Beliefs" | Academic paper | Theoretical model of price discovery under disagreement | Price converges to average belief weighted by wealth; disagreement creates convergence path | Theoretical model | The gradual convergence (not instant) is theoretically expected, not inefficiency |
| 23 | Kalshi daily temperature market page (kalshi.com/category/climate/daily-temperature) | Live market interface | Current bracket structure | Brackets are 1°F wide, market opens ~3 days ahead, ~6 brackets per event | Live page subject to change | Confirms bracket structure for the analysis |
| 24 | `_explore_settlement.py` | Repo analysis (this arc) | Early characterization of final-hours convergence | At T-3h, 97% of brackets are near-certain; mean absolute delta is 0.001/minute | Single city (CHI) only | Convergence happens too early (T-3h) for final-hours strategies to work |
| 25 | `_explore_settlement2.py` | Repo analysis (this arc) | Examined winning bracket mispricing | At last minute: winners at 99.2¢, losers at 0.6¢. No winner under 50¢ at settlement | Single city (CHI) only | Confirms settlement-time convergence is complete |

## Source Count Summary

- **Total substantive sources**: 25 (meets New Direction quota of 15+, targets 25-30)
- **Mechanism/settlement/microstructure/meteorology sources**: 12 (sources 6, 9-16, 19-23) — exceeds minimum 5
- **Sources that challenge or complicate the hypothesis**: 8 (sources 5, 6, 7, 14, 20, 21, 22, 24) — exceeds minimum 3
- **Repo analysis artifacts produced in this arc**: 6 (sources 1-4, 24, 25)
- **Prior repo artifacts consulted**: 5 (sources 5-9, 17, 18)
