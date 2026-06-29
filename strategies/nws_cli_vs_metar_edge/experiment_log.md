# Experiment Log

## 2026-06-29 Initial Discovery

**Hypothesis**: Kalshi's NWS CLI resolution source reports systematically higher daily highs than hourly METAR data (used by Weather Underground / Polymarket / IBKR / Robinhood).

**Data**: ACIS daily high temps (NWS source) vs IEM hourly METAR max temps for KLAX, 432 matching days.

**Analysis**: Compared ACIS actual_temp (NWS CLI) to max of hourly temp_f from IEM METAR data for each date.

**Results**:
- NWS > METAR on 62% of days, mean discrepancy +0.77F
- 17% of days have discrepancy >= 2F (one full bucket)
- Model spread predicts discrepancy: Q4 high-spread = +1.00F, Q1 low-spread = +0.48F
- The effect is asymmetric (NWS almost always higher than METAR, not lower)

**Interpretation**: Kalshi-specific resolution creates a systematic warm bias in settlement vs what METAR-based weather data would predict. This is strongest on high model-spread days.

**Next step**: Build a strategy that exploits this by buying warm-side YES on Kalshi.
