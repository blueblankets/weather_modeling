# Experiment Log

## 2026-06-29 Unified Strategy

**Hypothesis**: Combining the volatility curve trade with the NWS>METAR condition creates a stronger signal than either alone.

**Data**: KLAX daily high, 362 events, Feb 2025 - Apr 2026. NWS>METAR condition from ACIS vs IEM hourly METAR comparison.

**Analysis**: Tested 9 strategy variants combining volatility trade, NWS>METAR condition, sigma_k filter, and model spread filter.

**Results**:
- Vol trade on NWS>METAR days: Net +$1,668, Sharpe 0.97, p=0.084
- Vol trade on NWS=METAR days: Net -$179, Sharpe -0.18
- Two variants achieve significance (p<0.05): high-spread+NWS>METAR vol trade, and low-sigma+NWS>METAR vol trade
- NWS>METAR is the most powerful conditioning variable found in this research

**Interpretation**: The NWS>METAR condition identifies days where Kalshi's resolution source will report a higher temperature than what METAR-based pricing implies. On these days, the market's overpriced sigma is even more exploitable. The two signals (volatility overpricing + resolution premium) compound each other.

**Next step**: This is the strongest strategy found. Document, commit, consider for further refinement or paper trading.
