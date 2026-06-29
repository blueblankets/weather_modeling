# Los Angeles / KLAX Weather-Market Notes: Full Text

This city folder is seeded from the imported weather-model-error strategy candidate.

The source project focuses on KLAX / LAX daily high temperature markets, especially `KXHIGHLAX` contracts sampled at T-24h. It reconstructs market-implied mean and variance from Kalshi bracket prices, compares those moments with ACIS observed daily highs, and studies whether weather-regime features predict `delta_mu`.

Primary local mechanisms to track:

- Marine layer: stratus persistence and burn-off timing can suppress highs.
- Catalina Eddy: southerly/easterly coastal flow can deepen marine influence.
- SST anomaly: buoy-observed SST versus model-implied SST may indicate marine-layer forecast error.
- Rain history: post-rain model land-surface bias may affect max temperature forecasts.
- Regime transitions: markets may underprice uncertainty when the coastal regime changes quickly.

This resource should be expanded as future agents verify settlement definitions, station details, and historical regime examples.
