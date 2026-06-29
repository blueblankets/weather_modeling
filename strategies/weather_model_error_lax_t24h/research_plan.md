# Research Plan

## Questions

- Does `delta_mu` show a stable unconditional bias?
- Do post-rain, SST anomaly, inversion, eddy, or model-spread features improve prediction of `delta_mu` out of sample?
- Are market tails or middle brackets mispriced after accounting for bid/ask spread?
- Are the apparent PnL results robust to conservative fill assumptions?
- Are any results driven by a small number of rare-weather dates?

## Sources to Check

- Existing research notes in `reports/research/`.
- Kalshi contract and settlement definitions for LAX daily high markets.
- ACIS/NWS data definitions for KLAX daily maximum temperature.
- IEM ASOS/METAR archive conventions and timestamps.
- NDBC 46025 station metadata and missing-data conventions.
- Open-Meteo historical forecast data documentation.

## Exit Criteria Before Refactor

- Scripts run from the new strategy folder.
- Input/output paths are documented.
- Existing outputs are reproducible.
- Any lookahead-sensitive feature is reviewed and timestamp-aligned.
- PnL calculations include bid/ask and fill assumptions.
