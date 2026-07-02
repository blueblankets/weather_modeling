# Cross-City Validation

## Objective

Test whether the best strategies discovered on KLAX daily high generalize across all 20 cities in the multi-city dataset (Jan-Jun 2026).

## Hypothesis

The volatility overpricing signal (market sigma_k > realized sigma) is a structural feature of Kalshi weather markets, not a KLAX-specific artifact. If it generalizes, it represents a scalable multi-city trading opportunity.

## Data

- `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv`: 20 cities, daily HIGH, Jan-Jun 2026, 19,506 rows
- Columns: city, nws_station, series_ticker, event_date, event_ticker, bracket_ticker, strike_type, floor_strike, cap_strike, t24h_yes_bid, t24h_yes_ask, t24h_midpoint, t24h_trade_price, total_volume, actual_temp, result, candle_ts_utc, hours_from_target
- ACIS weather data: 13 of 20 cities available in `data/external/acis_*.csv`

## What Would Disprove

If the volatility trade shows negative or flat PnL across most cities, the KLAX result was a false positive specific to that city's microclimate, station quirks, or sample period.
