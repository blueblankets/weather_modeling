# Strategy Status

Status: researching

## Latest Result

Initial discovery phase. Key relationships identified from 414 events of KLAX data:

1. **sigma_k is uncorrelated with model spread** (r = -0.04). Market prices 2.4F sigma regardless of whether models agree or disagree.

2. **On high-spread days**: mean delta_mu = -0.93F (market too warm). Realized sigma = 2.30F ≈ market sigma = 2.40F.

3. **On low-spread days**: mean delta_mu ≈ 0F. Realized sigma = 1.72F << market sigma = 2.44F (market underconfident).

## Backtest Summary

No backtest yet. Need to build and run.

## Known Risks

1. Single-city (KLAX) data only
2. Model spread from Open-Meteo may have its own biases
3. The -0.93F mean bias on high-spread days comes from Q4 of a 4-way split — only ~104 events. Statistical significance not yet tested.
4. The mechanism (market makers using a fixed sigma) is hypothesized, not verified

## Next Actions

1. Build backtest testing the two actionable patterns:
   a. On high-spread days: shift probability mass ~1F cooler
   b. On low-spread days: trade smaller sigma (sell tail brackets that are overpriced)
2. Test statistical significance of each pattern
3. Combine with rank-based mispricing if both signals are complementary
4. Document results
