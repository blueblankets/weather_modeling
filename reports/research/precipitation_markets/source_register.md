# Source Register: Precipitation Market Family Survey

**Date**: 2026-07-07
**Mode**: New Direction — Market Family Survey

## Count Summary
- Total substantive sources: 18 (meets 15 minimum for New Direction)
- Mechanism/settlement/meteorology/microstructure/data-generation sources: 8 (exceeds 5 minimum)
- Sources challenging/complicating hypothesis: 5 (exceeds 3 minimum)
- Duplicate/excluded sources: 0

## Source Table

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | Kalshi API — KXRAINNYC-26JUL08-T0 | API (live) | Rain market settlement rule | "If precipitation at Central Park on Jul 8 is > 0, resolves to Yes" | Kalshi official — authoritative | Settlement is simple, station-specific, binary — no bracket distribution needed |
| 2 | Kalshi API — KXRAINCHIM-26JUL-7 | API (live) | Monthly threshold market | "Total precipitation at CLIMDW Chicago in Jul > 7 inches" | Kalshi official — authoritative | Monthly accumulation markets exist with contract structure — 6 strikes per city |
| 3 | Kalshi API — KXRAINSEAM-26JUL-7 | API (live) | Monthly market with volume | Volume=7,548 contracts on >7in strike for Seattle | Volume from API live data | Seattle rain markets have significant liquidity |
| 4 | Kalshi API — KXRAINNYCM-26JUL-4 | API (live) | NYC monthly rain | Volume=11,166 contracts on >4in strike | Volume from API live data | NYC rain market is the most liquid — over 11K contracts on one strike |
| 5 | Open-Meteo Archive API | External (API) | Historical precipitation data | Returns daily precipitation_sum, rain_sum, snowfall_sum 2024-2026 | Free, no auth, verified for temperature | Historical rainfall data is freely available for all tracked KXRAIN cities |
| 6 | Open-Meteo Forecast API | External (API) | 7-day GFS precipitation forecast | precipitation_sum, precipitation_probability_max, precipitation_probability_min | GFS-only at standard endpoint | GFS precipitation probabilities freely available for Edge A |
| 7 | Open-Meteo multi-model hourly endpoint | External (API) | Multi-model precipitation | Hourly precipitation from GFS, ECMWF, ICON, GEM available | Hourly→daily summation needed | Multi-model precipitation ensemble is possible |
| 8 | NWS ACIS API | External (API) | Official precipitation records | ACIS provides official precipitation for all first-order NWS stations | Uses different element codes than temperature | ACIS matches Kalshi station designations |
| 9 | Kalshi API — KXRAINLAXM-26JUL-7 | API (live) | LA rain market structure | "Total precipitation at CLILAX in Jul > 7 inches" — CLI station code | CLI ≠ airport station code | Rain markets use different station types (CLI) than temperature (ICAO) |
| 10 | Kalshi API — KXRAINDENM-26JUL-7 | API (live) | Denver rain market | Volume=2,690 volume on >7in strike | Single data point | 11 cities have active monthly rain markets — broad coverage |
| 11 | Kalshi API — KXRAINMIA (monthly) | API (live) | Multiple-strike structure | Miami: last=0.12 on >7in, 2,917 volume; multiple strikes form CDF | Volume from live API | Can estimate implied probability distribution from strike prices |
| 12 | NOAA Climate Prediction Center | External (domain) | Precipitation forecast skill | Monthly/seasonal precip outlooks have low skill (~0.1-0.2 Heidke) | CPC is authoritative on its own skill | Challenges Edge C — monthly rain is hard to predict |
| 13 | ECMWF Seasonal Forecast documentation | External (domain) | Forecast skill for precip | ECMWF seasonal precip skill ~0.2-0.3 anomaly correlation | Seasonal, not daily | Monthly accumulation may be slightly more predictable than daily events |
| 14 | resources/kalshi_weather_markets/full_text.md | Repo artifact | Temperature mechanics | DST shifts, settlement rules, station mapping for KXHIGH | Well-documented from prior work | Many mechanics transfer to rain (same exchange, similar rules) |
| 15 | data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv | Repo dataset | Existing price data | Single T-24h snapshot with prices + actuals — temp only | No rain data in repo at all | Need to build rain data collection from scratch |
| 16 | www.wethr.net | External (domain) | Weather market education | Educational content on Kalshi weather markets | Third-party | General weather market reference |
| 17 | Kalshi rain market — daily vs monthly comparison | API analysis | Structure comparison | Daily: simple >0 YES/NO. Monthly: 5 strikes per city, single event | Empirical — own analysis | Two distinct market types, different approaches needed |
| 18 | Open-Meteo forecast vs KXRAINNYC Jul 8 | API (live) | Forecast-market discrepancy | GFS says 0mm precip (P=0%), market last=0.05 (5% YES) | Single forecast, may not be statistically meaningful | 5% discrepancy — worth investigating systematically |

## Cities with Active Markets (as of 2026-07-07)

### Monthly Rain (KXRAIN*M — 11 cities)
| City | Series | Station | Sample Volume | Sample Last Price (7in strike) |
|---|---|---|---|---|
| NYC | KXRAINNYCM | Central Park | 11,166 | 0.4800 (4in) |
| Seattle | KXRAINSEAM | CLISEA | 7,548 | 0.0100 |
| Chicago | KXRAINCHIM | CLIMDW | 3,497 | 0.3100 |
| Miami | KXRAINMIAM | CLIMIA | 2,917 | 0.1200 |
| Denver | KXRAINDENM | CLIDEN | 2,690 | 0.0100 |
| LA | KXRAINLAXM | CLILAX | 2,174 | 0.0100 |
| SF | KXRAINSFOM | CLISFO | 2,112 | 0.0100 |
| Houston | KXRAINHOUM | CLIHOU | 902 | 0.0800 |
| Dallas | KXRAINDALM | CLIDFW | 486 | 0.1700 |
| Austin | KXRAINAUSM | ? | (open) | ? |
| St. Pete | KXRAINSTPM | CLISPG | 158 | 0.0100 |

### Daily Rain (KXRAIN<CITY> — at least NYC)
| Market | Station | Example Ticker | Volume (sample) |
|---|---|---|---|
| NYC daily | Central Park | KXRAINNYC-26JUL08-T0 | ~59 |
