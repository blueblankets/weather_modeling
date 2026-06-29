# Sources

## Kalshi
- Kalshi API: `https://trading-api.kalshi.com/trade-api/v2/`
- Kalshi market data (no auth): public market endpoints
- Settlement rules: NWS official data

## Weather Data
- ACIS API: `https://data.rcc-acis.org/StnData` — free, no auth, decades of historical data
- IEM ASOS Archive: `https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py` — hourly METAR data back to ~1998
- NDBC Buoy Data: `https://www.ndbc.noaa.gov/data/realtime2/` — hourly SST and weather
- Open-Meteo: `https://open-meteo.com/` — historical forecasts, ensemble data, free tier

## Verification
Bracket settlement rules verified against Kalshi `result` column in collected data (Feb 2025 - Apr 2026, KLAX daily high markets).
