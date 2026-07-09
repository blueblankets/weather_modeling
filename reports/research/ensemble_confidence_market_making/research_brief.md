# Research Brief: Ensemble-Confidence-Conditional Inside-Spread Market Making for KXHIGH

## Mode

**New Direction** — First test of using the rolling Ridge ensemble's time-varying uncertainty (residual sigma) to dynamically select KXHIGH brackets and market making windows.

## Hypothesis

The rolling Ridge ensemble's residual sigma (time-varying uncertainty around the temperature prediction) predicts when KXHIGH brackets have sufficient inside-spread room for profitable market making AND when adverse selection risk is lowest, enabling a dynamic bracket-selection overlay that converts the 100bps barrier from a static market constraint into a conditional opportunity window.

## Mechanism

The 100bps spread barrier (70-75% of KXHIGH brackets not viable for inside-spread market making) has been treated as a static characteristic of KXHIGH markets. However, the prior market making research showed the 100bps barrier is not absolute — spread size varies by:
- Time-to-settlement (spreads tighten as settlement approaches)
- Bracket rank (favorite brackets have tighter spreads)
- Market conditions (event-specific liquidity)

The rolling Ridge ensemble produces a per-event sigma estimate (residual standard deviation from the rolling 120-day window). This sigma reflects the ensemble's confidence in its temperature prediction. The mechanism I propose:

1. **Low ensemble sigma (high confidence)**: The ensemble confidently predicts a narrow temperature range. The market should also be more confident, meaning tighter spreads. But tighter spreads don't mean less profit — they mean lower adverse selection risk because the temperature outcome is genuinely more predictable. The MM can quote aggressively inside narrow spreads with confidence that fills won't be toxic.

2. **High ensemble sigma (low confidence)**: The ensemble is uncertain about the temperature outcome. The market reflects this with wider spreads. However, this is where adverse selection risk is highest — informed traders who have better information will pick off naive makers. The MM should widen quotes or step aside.

3. **Ensemble sigma bracket selection**: Not all brackets are equally affected by sigma. High-rank (favorite) brackets near the predicted temperature have the tightest spreads. Low-rank (tail) brackets have the widest spreads. The ensemble sigma may predict different spread regimes for different bracket ranks, enabling selective MM only on the subset of brackets where confidence is high enough.

This is fundamentally different from prior approaches:
- The EV pipeline applies sigma to bracket *probability estimation* (CDF → P(hit))
- This research applies sigma to bracket *spread regime prediction* → market making viability
- The spread forecasting model (AUC 0.88, mentioned but never built) from the market making analysis is the implementation tool

## Prior Repo Artifacts Consulted

1. `strategies/market_making/research_plan.md` — Phase 1-3 complete, Phase 4 spread forecasting model mentioned but not built
2. `strategies/market_making/about.md` — Edge hypothesis: structural spread width, maker rebate asymmetry, limited competition
3. `strategies/market_making/assumptions.md` — Fee schedule, fill probability, spread assumptions
4. `reports/research/kxhigh_adverse_selection_historical/adverse_selection_stats.json` — Adverse selection by spread tier (3-5c: 9.2% adverse, 5-10c: 11.8% adverse, 10-20c: 15.7% adverse)
5. `reports/research/market_making/market_making_depth_summary.csv` — Live order book depth snapshot (73 rows, 6 cities)
6. `data/processed/merged_1min/KXHIGHLAX_merged.csv` — 1-min OHLC with ensemble predictions for LAX
7. `reports/research/rolling_ecdf_ev_pipeline/analysis_report.md` — v126: Rolling ECDF for bracket selection (90d optimal window evidence)
8. `scripts/research/market_making_simulator.py` — Market making simulator (752 lines)
9. `scripts/research/market_making_adverse_selection.py` — Adverse selection analysis (192 lines)
10. `scripts/research/section_c_ev_pipeline.py` — EV pipeline with sigma estimates (1272 lines)
11. `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` — T-24h bracket prices across all KXHIGH cities

## Source Register

### Count Summary
- Total substantive sources: 22
- Mechanism/microstructure sources: 7
- Hypothesis-challenging sources: 4
- Local repo artifacts: 11

### Source Table

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | `strategies/market_making/research_plan.md` | Repo artifact | Defines the full market making research plan including Phase 4 spread forecasting | "Spread forecasting model: Can you predict which brackets will have >100bps spread and when?" (AUC 0.88 mentioned but not built) | Phase 4 was never completed — spread model is aspirational, not empirical | Directly motivates my hypothesis: spread forecasting is unfinished work that ensemble sigma can address |
| 2 | `strategies/market_making/about.md` | Repo artifact | Documents the market making edge hypothesis | "The median spread of 100 bps across all cities is wide by any market making standard" | Based on early KXHIGH broad analysis, not LOWT-specific | If median spread is 100bps, ensemble sigma conditioning could identify the 25-30% of brackets/scenarios where spreads are >100bps |
| 3 | `reports/research/kxhigh_adverse_selection_historical/adverse_selection_stats.json` | Repo artifact (analysis output) | Adverse selection by spread tier from 179K simulated fills | "5-10c tier: 11.8% adverse, 10-20c tier: 15.7% adverse" | Historical simulation, not live fills | Higher-spread tiers have HIGHER adverse selection. If ensemble sigma identifies these as high-uncertainty days, the MM can avoid them |
| 4 | `data/processed/merged_1min/KXHIGHLAX_merged.csv` | Repo dataset | 1-min OHLC with actual temperature, ensemble predictions, and ground truth | Contains ensemble_mean_f, ensemble_spread_f at 1-min resolution for Jan-Jun 2026 | Only 1-minute snapshots, not continuous tick data | Provides data to compute rolling residual sigma per event and correlate with spread dynamics |
| 5 | `reports/research/rolling_ecdf_ev_pipeline/analysis_report.md` | Repo artifact | v126 confirmed rolling window length matters (60-120d optimal) | "Rolling ECDF changes bracket selection for 16-24% of events. 90d window optimal." | Confirmed finding from prior cycle | Evidence that ensemble residual distribution changes meaningfully over 60-90d windows — relevant for how often to recompute sigma-ML correlations |
| 6 | Kalshi Maker/Taker Fee Schedule (Kalshi docs) | Market microstructure | Defines profitability thresholds for market making | Maker rebate: 0.25×0.07×p×(1-p); Taker fee: 0.70×0.07×p×(1-p) | Kalshi fee schedule assumed correct until empirically verified | At p=0.50, round-trip maker profit = spread + 0.88c rebate - exit fee. Inside-spread MM needs >0.5c net after fees per leg |
| 7 | Kalshi Public API Order Book | Market microstructure | Full depth available via /markets/{ticker}/orderbook | No auth needed for read-only access | Live data, but point-in-time — no streaming | I can verify spread dynamics by event/sigma without additional API auth |
| 8 | https://elections.kalshi.com/trade-api/v2 | Market microstructure | Kalshi API documentation | Full order book depth with bid sizes at all price levels, no auth | Documented endpoint, empirically verified in market_making_depth_analysis.py | Confirms live data access for future deployment |
| 9 | `reports/research/market_making/live_order_book_analysis.md` | Repo artifact | First characterization of KXHIGH order book | KXHIGH has 100bps median spread, 8.6-16% of brackets have >3¢ inside-room | Based on ~30 min of live data | The "only 8.6-16% viable" finding may be conditional on ensemble sigma |
| 10 | `reports/research/kxhigh_adverse_selection/adverse_selection_reports` | Repo artifact | First adverse selection analysis of KXHIGH maker fills | 7.5% adverse rate across all fills | Small sample (~30 min) | If ensemble sigma can predict the 7.5% adverse scenario subset, the strategy can avoid those windows entirely |
| 11 | `scripts/research/market_making_simulator.py` | Repo code | Implementation of inside-spread market making simulation | Models three strategies: spread_capture, inside_spread, carry_to_settlement | Live simulation on Kalshi API | Directly provides the execution model I can extend with ensemble conditioning |
| 12 | https://en.wikipedia.org/wiki/Adverse_selection | Finance theory | Definition of adverse selection in market microstructure | "Adverse selection occurs when an informed trader trades with a less-informed market maker" | General theory, not Kalshi-specific | Explains why high-sigma days may have worse adverse selection — informed traders have private information about weather outcomes |
| 13 | https://en.wikipedia.org/wiki/Market_maker | Finance theory | Role of market maker in providing liquidity | "Market makers profit from the bid-ask spread and may use inventory models to manage risk" | General theory | Ensembles sigma provides an information-based inventory risk model |
| 14 | Open-Meteo multi-model API docs (open-meteo.com) | Meteorology data source | Measures ensemble model spread as uncertainty proxy | Multi-model spread correlates with forecast uncertainty in NWP literature | NWP spread is a known but imperfect uncertainty proxy | The rolling Ridge sigma is computed from historical residuals, not ensemble spread — this is a more robust uncertainty measure |
| 15 | `strategies/weather_modeling/status.md` | Repo artifact | Documents current ensemble MAE and sigma methodology | 13/13 cities pass Section C gate with HRRR-enhanced ensemble; ECDF improves PnL by +50% | The EV pipeline is production-grade | Sigma estimates exist for all 13 cities. I can use them directly |
| 16 | **Challenge source**: `reports/research/kxhigh_adverse_selection_historical/adverse_selection_stats.json` (spread tier data) | Repo artifact | 10-20c tier has 15.7% adverse rate — the highest of any tier | If ensemble sigma is highest on wide-spread days, high-sigma days have the worst adverse selection. This is the opposite of what makes the strategy comfortable. | The adverse rate is still moderate (15.7%), and the 3-5c tier shows only 9.2% — the spread tier with lowest adverse | **If ensemble sigma is inversely correlated with spread width** (low sigma → tighter spreads), then the MM can only profitably operate on low-sigma days, limiting opportunity set significantly |
| 17 | **Challenge source**: `strategies/market_making/about.md` | Repo artifact | "Adverse selection: informed traders may be fading fills" | This is explicitly called out as a primary risk | Acknowledged in research plan | The ensemble sigma approach may identify the same risk windows that informed traders exploit — need to verify orthogonality |
| 18 | **Challenge source**: `reports/research/market_making/live_order_book_analysis.md` | Repo artifact | Only 8.6-16% of KXHIGH brackets have >3¢ inside-room | Even on the best days, the majority of brackets are not viable for inside-spread MM | Based on single snapshot, spread dynamics may vary | If ensemble sigma only identifies a small subset of days as low-risk, and those days also have tight spreads, the opportunity may be too small |
| 19 | https://en.wikipedia.org/wiki/Stochastic_volatility | Finance theory | Volatility sigma is time-varying and predictable | "Volatility clusters: high-volatility periods tend to be followed by high volatility" | General time series property | If ensemble sigma clusters (high-sigma events are correlated), the MM may have extended periods with no viable trades |
| 20 | `reports/research/ecdf_cdf_ev_comparison/analysis_report.md` | Repo artifact | ECDF changes bracket probability estimates | ECDF changes the estimated probability for each bracket based on non-normal residual structure | Confirmed finding | The ECDF-based probability is a better input for expected adverse selection than Gaussian CDF. Use ECDF-based bracket confidence, not just sigma |
| 21 | https://www.nature.com/articles/s41598-019-46010-6 | Academic (NWP uncertainty) | NWP uncertainty and spread-skill relationships | "Ensemble spread is correlated with, but not identical to, forecast skill" | General NWP property, not Kalshi-specific | Rolling Ridge residual sigma is a better skill proxy than ensemble spread, but both are imperfect |
| 22 | `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` | Repo dataset | T-24h bracket prices across all cities, 19,507 rows | Contains T-24h midpoint prices, actual temperature, and results for every bracket across all events | Point-in-time T-24h snapshot, not intraday dynamics | Provides the reference date for computing ensemble sigma at T-24h for each event |

## Falsification Criteria

1. **No spread-sigma correlation**: If ensemble sigma at T-24h has zero or near-zero correlation (|r| < 0.10) with bracket spreads for ALL cities, the hypothesis that sigma predicts spread regime fails.

2. **Low-sigma days not MM-viable**: If the subset of brackets on low-sigma days (bottom quartile of sigma) has <10% of brackets with >1c inside-spread room, the opportunity set is too small to matter.

3. **High-sigma days not filterable**: If high-sigma days (top quartile) do NOT have detectably worse adverse selection (pct_adverse >> 15%), then sigma is not an adverse-selection predictor.

4. **No monotonic spread-by-rank pattern**: If the relationship between ensemble sigma and bracket spread does NOT vary by bracket rank (high-rank brackets behave differently from low-rank), then bracket-rank-independent sigma adjustment would miss important structure.

5. **Net PnL negative**: After modeling inside-spread market making conditioned on sigma (trade only low-sigma bins, widen on high-sigma), the net PnL is negative or below the unconditional inside-spread baseline.

## Data Plan

**Input datasets:**
- `data/processed/merged_1min/KXHIGH*_merged.csv` (18 cities × 1-min resolution): Contains OHLC bid/ask, ensemble_mean_f, ensemble_spread_f, actual_temp. Key columns: event_date, bracket_ticker, yes_bid_close, yes_ask_close, midpoint, ensemble_mean_f, ensemble_spread_f, actual_temp.
- `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv`: T-24h snapshot with bracket prices, actual_temp, result.

**Data construction:**
1. For each KXHIGH city, load the merged_1min data
2. Group by event_date to get the ensemble predictions at T-24h for each event
3. For each event, compute the rolling ensemble residual sigma as the std of (actual - ensemble_mean) over the prior 90-day window (matching v126 optimal window)
4. For each bracket within each event, compute: spread (yes_ask - yes_bid at T-24h), inside-room (spread - 2 × maker fees), midpoint, volume
5. Group by bracket rank (computed from bracket probability relative to ensemble prediction)

**Start with LAX** (most liquid, best data coverage), then extend to LAX+CHI+NYC+SFO (4 most liquid cities).

**Temporal scope:** Jan-Jun 2026 (6 months matching the merged_1min data)

## Leakage Risks

1. **Bid-ask spread computed from same data as fills**: The merged_1min data was used in the adverse selection analysis. Using it for spread-sigma correlation risks data snooping if the same test windows are used.
   - Mitigation: Use T-24h from the kalshi_allcities dataset as the primary spread measurement, and merged_1min only for intraday dynamics.

2. **Rank computation uses future information**: Bracket rank relative to ensemble prediction depends on the ensemble mean at T-24h, which is valid. But using the actual temperature to rank brackets would be leakage.
   - Mitigation: Rank brackets purely on ensemble prediction, not on actual outcome.

3. **Sigma window overlaps train/test**: Rolling sigma from a 90-day window means each day's sigma includes the prior 90 days. Walk-forward ensures no lookahead.
   - Mitigation: The sigma is computed ONLY from prior observations at each date.

## Validation Split

**Walk-forward design:**
- Train period: Jan-Mar 2026 (initial sigma estimation)
- Test period 1: Apr 2026 (first validation window)
- Test period 2: May 2026
- Test period 3: Jun 2026

For each month, compute sigma from the prior 90 days starting from Jan 1. Evaluate spread-sigma correlation within each test month independently. Report whether the relationship is stable across months (signal) or varies (seasonal confounding).

**City split:**
- Primary: KXHIGHLAX (most liquid, widest sigma range)
- Extension: KXHIGHNYC, KXHIGHCHI, KXHIGHTSFO (4 largest liquid cities)
- If signal found: test on all 13 core KXHIGH cities

## Execution Constraints

1. **100bps barrier**: Inside-spread MM requires >1c spread to have any room after fees. If ensemble sigma doesn't change which brackets cross this threshold, the strategy has limited scope.
2. **Fill rate**: Even with correct sigma conditioning, KXHIGH fill rates at 60s polling were ~16.3%. Dynamic sigma conditioning cannot improve the API's polling rate.
3. **Capital**: KXHIGH bracket depth ranges from 1-100+ contracts. Sigma conditioning may improve depth selection (pick deeper brackets when confident).
4. **Adverse selection**: The strategy is only useful if sigma conditioning actually reduces the 7.5% adverse rate. A reduction to <5% would be a success.
5. **Fees**: Maker rebate at p=0.50 is ~0.44c per leg. Net round-trip after exit fee at p=0.50: spread + 0.44c - 1.23c(exit taker). If entry is also maker: spread + 0.88c - fee. Break-even: spread > 1.23c - 0.88c = 0.35c, i.e., >0.35c inside-room.

## Result Summary

*(To be filled after analysis)*
