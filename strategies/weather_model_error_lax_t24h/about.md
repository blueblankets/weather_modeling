# Weather Model Error LAX T24h

## Hypothesis

Kalshi LAX daily high temperature markets may contain exploitable errors when the market-implied temperature distribution is compared with physically motivated weather-regime features.

The core target is `delta_mu`:

```text
delta_mu = actual_high_temperature - market_implied_mean_temperature
```

The strategy family asks whether features such as post-rain state, coastal SST anomaly, inversion strength, Catalina Eddy proxies, and inter-model forecast spread predict systematic market error.

## Market

- Market family: Kalshi LAX daily high temperature contracts.
- Primary ticker family observed in the source project: `KXHIGHLAX`.
- Snapshot timing: T-24h bracket prices.
- Location: KLAX / Los Angeles International Airport.
- Settlement target: official daily high temperature used by Kalshi/NWS source data.

## Why It Might Work

The source research argues that simple forecast disagreement is likely visible to other participants, but some physically grounded model failure modes may remain under-modeled:

- Post-rain land-surface model bias.
- Sea surface temperature initialization error.
- Marine-layer and inversion effects.
- Catalina Eddy regime effects.
- Ensemble or inter-model under-dispersion during regime transitions.

These mechanisms can affect daily high temperature enough to move a 2-degree Kalshi bucket.

## Relevant Resources

- `resources/strategy_research/weather_model_error_lax_t24h/blueprint.md`
- `resources/strategy_research/weather_model_error_lax_t24h/feature_research.md`
- `resources/strategy_research/weather_model_error_lax_t24h/tier_c_data_audit.md`
- `resources/cities/los_angeles_lax/abridged.md`
- `resources/cities/los_angeles_lax/full_text.md`

## Data Required

- Kalshi T-24h bracket prices and bid/ask snapshots.
- ACIS daily high temperature and precipitation for KLAX.
- IEM METAR-derived cloud/wind features for KLAX.
- NDBC buoy SST data, currently 46025.
- Open-Meteo pressure-level, SST proxy, and multi-model forecast data.

## Falsification Criteria

Reject or downgrade this strategy if:

- T-24h data cannot be aligned without lookahead risk.
- Model features do not improve out-of-sample `delta_mu` prediction against a naive baseline.
- PnL results disappear under conservative bid/ask and fill assumptions.
- Signal only appears after heavy filtering with too few trades.
- Results are driven by a data-quality or settlement mismatch.

## Adaptation Notes

This strategy was adapted from the source archive:

`weather_model_error-20260629T032101Z-3-001/weather_model_error`

The original archive is preserved at the project root. Working copies of its scripts, data, and research notes now live inside this strategy folder.
