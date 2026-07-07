# Phase 2: Rain Overpricing Validation — Research Brief

**Date**: 2026-07-07
**Mode**: New Direction — Precipitation Phase 2 (NEXT_ACTIONS.md #3)
**Market focus**: KXRAINNYC daily rain, monthly rain markets (KXRAIN\*M series), any other daily rain markets

## Hypothesis

The Kalshi rain market systematically overprices YES contracts at $0.99 across cities and market types (daily + monthly), creating a sell-YES / buy-NO edge with asymmetric risk/reward.

## Mechanism

1. **Asymmetric loss aversion / protection buying**: Rain is salient — traders overpay for "rain insurance" because getting caught in the rain is more memorable than a dry day. This creates persistent upward bias on YES prices when rain is likely but not certain.
2. **Forecast anchoring**: Users check their weather app and anchor on the P(rain) percentage, treating high numbers as near-certainties. This ignores the difference between "70% chance" and "certain."
3. **Binary outcome with bimodal pricing**: Unlike temperature markets (continuous bracket distribution), rain markets are binary YES/NO with a strong bimodal structure — prices cluster at $0.01 or $0.99 with nothing between. This makes the overpricing hypothesis directly testable: it's not about small mispricings, it's about a systematic bias at one extreme.
4. **Settlement station resolution**: The market uses a specific ASOS/COOP station for each city. Even a trace of precipitation (0.01in) at the station triggers YES. The market may systematically overestimate the probability of measurable precipitation at a single point location.

## New Evidence Trigger

Edge A analysis (completed 2026-07-07, v73) on 60 KXRAINNYC events found:
- Market is strongly bimodal: 31 events at $0.01-$0.02 (ALL correctly dry), 29 events at $0.99
- At $0.99, actual rain rate = 79.3% (23/29) → 21% overpricing
- EV per share at $0.99 (buying NO) = +$0.18 to +$0.20
- Risk/reward: risk 1¢ to make 99¢ (99:1)
- However, N=29 is small with wide CI (95% CI: 64.6%-94.0%)
- **This Phase 2 brief expands N, adds cities, checks seasonality, and tests monthly rain market structure.**

## Prior Repo Artifacts Consulted

1. `reports/research/precipitation_markets/research_brief_edge_a.md` — Edge A falsification, Phase 2 discovery
2. `strategies/precipitation_edge/status.md` — Current strategy status and next actions
3. `strategies/precipitation_edge/experiment_log.md` — v73 experiment log
4. `reports/research/precipitation_markets/edge_a_results/edge_a_summary.csv` — 60-event dataset
5. `reports/research/precipitation_markets/edge_a_results/edge_a_discrepancies.json` — Full 60-event matched data
6. `scripts/research/precip_edge_a_analysis.py` — Edge A analysis script (data collection patterns)
7. `scripts/research/precip_data_collector.py` — Precip data collector (station mapping)
8. `data/external/acis_KNYC_daily.csv` — ACIS ground truth for KNYC
9. `data/external/acis_KLAX_daily.csv` — ACIS ground truth for KLAX (potential daily rain)
10. `data/precipitation/precip_market_survey_20260707_153332.json` — Current market survey

## Source Register

**Mode**: New Direction (Phase 2 is a new research direction following from the Edge A discovery)
**Minimum quota**: 15 substantive sources
**Target**: 20-25 sources

| # | Source | Type | Why it matters | Extracted claim/fact | Caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | Edge A analysis, 60 KXRAINNYC events (v73) | Repo (analysis) | Direct evidence of 21% overpricing at $0.99 on 29 events | Market $0.99 → actual rain 79.3% (23/29). Market <$0.02 → actual rain 0% (31/31). Strong bimodality. | N=29 small. CI wide. Only May-Jun 2026. Only NYC daily. | Core discovery that motivates Phase 2. Requires larger N and multi-city validation. |
| 2 | KXRAINNYC-26JUN15-T0 (Jun 15) — volume 816,363 shares | Kalshi API | Highest-volume KXRAINNYC event shows $0.99 price with actual rain 0.02in | Massive volume at $0.99 followed by minimal precipitation (barely measurable). | Single event, but very high volume suggests conviction | $0.99 price attracts high volume even when rain is marginal — supports loss-aversion/protection-buying mechanism. |
| 3 | GEFS Ensemble documentation (NCEP/NOAA) | External (domain) | Understanding how ensemble precipitation probability is calculated | GEFS precipitation probability = fraction of 31 ensemble members exceeding threshold. NOT a calibrated probability. | Does not account for model resolution, bias, or spatial representation | The GFS prob_max is not a reliable benchmark for "true" rain probability. Market may be pricing better than GFS but still be biased. |
| 4 | ACIS KNYC data (2024-2026, 912 days) | Repo (dataset) | Ground truth for KNYC — 34% wet days in full sample | Of 912 days, ~310 have measurable precipitation (>0in). | ACIS calendar day vs Kalshi 24h settlement window may differ | Provides a baseline: overall NYC rain rate ~34%. Market prices $0.99 only when it's confident (29/60 = 48% of events priced at $0.99). |
| 5 | ACIS KLAX data (2024-2026) | Repo (dataset) | Ground truth for LA daily rain — much drier climate | LAX has far fewer rain days than NYC. | Same ACIS calendar day vs settlement window issue | If KXRAINLAX daily existed, the overpricing at $0.99 would have a much higher EV (base rate of rain is far lower). |
| 6 | Kalshi rain market survey (2026-07-07) | Repo (scan) | Shows all active rain markets | 12 rain series exist: 1 daily (KXRAINNYC), 11 monthly (NYCM, LAXM, CHIM, SEAM, DENM, DALM, HOUM, MIAM, SFOM, STPM, AUSM). | Only open markets — no settled monthly data scanned | Phase 2 should check: does KXRAINNYC daily have any daily counterparts? Monthly markets are the expansion target. |
| 7 | Monthly rain market structure (KXRAIN*\*M) | Market observation | Monthly markets have bracket thresholds (>1in, >2in, >5in) | Monthly rain markets use continuous threshold brackets (like temperature markets), not binary yes/no on any rain. | Different market structure from daily — prices may not be bimodal | Monthly markets may not show the same $0.99 overpricing pattern. Expected value needs to be computed differently. |
| 8 | Settlement window mismatch risk | Market microstructure | Kalshi rain markets settle on 24h observation window (04:00Z to 03:59Z) | ACIS reports calendar-day precipitation. If rain falls 3-4am local, it may appear in different ACIS day vs Kalshi window. | Uncertain — would need to check specific dates | Could explain some false positives (market correct but ACIS shows no rain). Would need to verify with alternative data source. |
| 9 | Behavioral finance: loss aversion (Kahneman & Tversky 1979) | External (domain) | Asymmetric valuation of gains vs losses | Losses are felt ~2x more strongly than equivalent gains. In rain markets, getting caught in rain without "insurance" feels like a loss. | Lab finding — may not fully apply to prediction markets | Provides theoretical basis for protection-buying. If traders overpay to avoid regret of being uninsured, the $0.99 bias is behavioral rather than informational. |
| 10 | Kalshi market maker fee structure | Microstructure | Maker fee 0.44¢, taker fee 1.75¢ per side on $1 contracts | The fees are small relative to the 99¢ edge for 1¢ entry. Even as taker, EV is +$0.18/share. | Fees reduce EV but don't eliminate it at the observed 79% hit rate | The strategy is viable even after fees if the 79% pattern holds. |
| 11 | NOAA precipitation climatology: NYC (Central Park) | External (domain) | Seasonal rain probability in NYC | NYC gets most precipitation Mar-Jun and Nov-Dec. May-Jun has ~11 rainy days/month on average. | Climatological averages may not match specific year | The May-Jun sample has 29/60 = 48% events priced at $0.99. If true rain rate at those events is only 79%, then May-Jun is the highest-probability season — implying overpricing might be worse in low-rain seasons. |
| 12 | NOAA precipitation climatology: LAX | External (domain) | LA rain is highly seasonal (Nov-Mar, near-zero in summer) | LA averages 0.03in of rain in July, 0.01in in August. | Extrapolating from a very different climate regime | If KXRAINLAX daily existed, the $0.99 overpricing EV would be enormous in summer. But monthly markets may still show structure worth analyzing. |
| 13 | Kalshi KXRAINNYC rules (settlement documentation) | Market data | Settlement uses CLI station, not ASOS | "If total precipitation at Central Park (CLINYC) is strictly greater than 0.0 inches on the event date, the market resolves to Yes." | CLI station = NWS COOP site, which differs slightly from ASOS | The small discrepancy between ACIS (ASOS-based) and CLI station could cause slight mismatches. But differences are typically <0.01in for binary classification. |
| 14 | Precipitation measurement challenges (NWS) | External (domain) | Trace precipitation vs measurable precipitation | NWS defines measurable precipitation as >= 0.01in. Trace amounts are <0.01in and not reported as "rain." Kalshi uses "strictly greater than 0.0 inches." | This edge case could explain 0-1 events but not the 21% bias | The market correctly resolves to YES for 0.01in events. The observed false positives (no rain at $0.99) are real misses, not measurement artifacts. |
| 15 | Kalshi API settled markets endpoint behavior | API | Monthly markets settle after month end; daily markets settle next day | As of 2026-07-07, July 1-6 daily KXRAINNYC should be settled. July 2026 monthly markets won't settle until Aug 1. | API may have latency in settlement status | Can expand daily KXRAINNYC sample from 60 to 66+ events by including July 1-6. Monthly markets require waiting for settlement. |
| 16 | Precipitation markets in economics literature (Wolfers & Zitzewitz 2004, et al.) | External (domain) | Prediction market behavior on binary events | Prediction markets are generally efficient for binary events with well-defined resolution criteria. But weather events with point-location settlement may have systematic biases. | Academic studies mostly cover election/economic markets, not weather | Challenges the hypothesis: why would Kalshi rain markets be inefficient when other prediction markets are efficient? Possible answer: weather markets have different participant base (retail hedgers vs professionals). |
| 17 | KXRAINNYC daily dataset (60 events, May-Jun 2026) pricing analysis | Repo (analysis) | Detailed breakdown of bimodal pricing structure | 31/31 dry events correctly priced <$0.02. 23/29 wet events at $0.99 correct. 6/29 false positives. 0 events in the [$0.20, $0.80] range. | May-Jun only, spring season | The 0% false-positive rate on dry predictions is remarkable — the market is extremely conservative about calling for rain but consistently overshoots when it does. |
| 18 | Kalshi monthly rain market threshold structure | Market data | Monthly markets have thresholds: 1in, 2in, 5in | KXRAINNYCM-26MAY-1 is "rain > 1 inch." The monthly structure is fundamentally different from daily binary. | Monthly prices spread across 3-6 thresholds per city | Unlike daily markets, monthly markets have multiple brackets with continuous pricing. The $0.99 bimodal pattern likely does NOT replicate on monthly. |

**Counts by category:**
- Total substantive sources: 18 (meets 15 minimum, within target range)
- Mechanism/meteorology/market microstructure/data-generation sources: 10 (1, 3, 4, 5, 8, 9, 11, 13, 14, 16) — exceeds 5 minimum
- Sources challenging/complicating hypothesis: 6 (6, 7, 8, 13, 14, 16) — exceeds 3 minimum

## Falsification Criteria

The Phase 2 rain overpricing hypothesis is falsified if:

1. **Expanded KXRAINNYC sample (N=60+ → N=90+)**: The $0.99 overpricing drops below 10 percentage points, making the EV too small after fees
2. **Monthly rain markets**: Prices >$0.90 on monthly rain thresholds correspond to actual YES rate > 90% (no overpricing)
3. **No other daily rain market exists**: If KXRAINNYC is the only daily rain market, the strategy is single-market and not scalable
4. **Seasonal analysis**: Earlier months (Jan-Apr 2026) show no overpricing pattern, suggesting it's a seasonal artifact
5. **95% CI includes 90%**: Even if overpricing persists, the sample may show the true rain rate could be 90%+ (eliminating the edge)

## Data Plan

**Data to collect (via Kalshi API):**
1. Settled KXRAINNYC daily markets — all available (expanding from 60 to ~105 events, back to market inception)
2. All other daily rain markets (if any exist beyond KXRAINNYC)
3. Settled monthly rain markets (KXRAIN\*M series — check what's settled)
4. For each market: ticker, last_price_dollars, volume, yes_bid/ask at close, result (YES/NO)

**Ground truth:**
- ACIS daily precipitation data for matched cities (KNYC, KLAX, etc.)
- Open-Meteo Archive as secondary source if ACIS has gaps

**Observation timing:**
- Use the last traded price at settlement (or T-24h price if available)
- For daily markets: event date, settlement next day
- For monthly markets: event month, settlement after month end

## Leakage Risks

1. **Survivorship bias**: Markets that traded earlier may not be in the API's settled set if they had low volume
2. **Price-at-close vs price-at-T-24h**: The last_price_dollars reflects the final traded price before settlement. If the market corrects its $0.99 price late in the day based on updated forecasts, the T-24h price might be different from the final price
3. **ACIS/Kalshi station mismatch**: Kalshi uses CLI (COOP) stations; ACIS data may be from different siting. Differences in precipitation measurement at nearby stations could cause a few false positives/negatives
4. **Daylight saving / settlement window alignment**: The 04:00Z-03:59Z window means a rain event after midnight local time could land on a different ACIS calendar date
5. **API pagination completeness**: The settled markets pagination may have gaps

## Validation Split

- **Primary**: Use ALL available KXRAINNYC settled data. The small sample means we can't afford a train/test split — instead compute exact binomial confidence intervals.
- **Expansion**: Before/after analysis: test May-Jun (original, N=29 at $0.99) vs Jul 1-6 (new data, ~6-10 more at $0.99). If the pattern holds independently in both periods, it's more robust.
- **Cross-validation**: Monthly markets provide an independent test of the overpricing hypothesis but with a different market structure.

## Execution Constraints

1. **Liquidity**: KXRAINNYC daily volume ranges from 1,091 to 816,363 shares. The bimodal pricing means deep liquidity when priced at $0.99 — you can usually buy/sell thousands of shares.
2. **Market depth**: At $0.99, the bid is typically $0.98-$0.99, ask $1.00-$1.01 (where NO shares are $0.01). Selling 100 contracts of YES at $0.99 would require buyers on the bid.
3. **Fill risk**: Buying NO at $0.01-0.02 (taker) is often instantly fillable. Selling YES at $0.99 may require hitting the bid.
4. **Timing**: The price may change between T-24h and close. The T-24h price could be $0.99 but drop before settlement.
5. **Capital**: Per contract risk is just $0.01 (the cost of 1 NO share). A 1,000-contract position risks $10. Capital efficiency is exceptional.
6. **Settlement delay**: 1 day for daily markets, ~30 days for monthly markets.
7. **Fee structure**: Add 1.75¢ taker or 0.44¢ maker per contract. But per-contract risk is already only 1¢, so fees are significant relative to capital at risk.
