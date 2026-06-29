# Model Spread and Market Calibration Mispricing

## Key Finding

The market-implied uncertainty (sigma_k) is almost completely **insensitive** to inter-model forecast spread. When weather models disagree strongly (high spread), the actual forecast error is larger, but the market does not adjust its priced uncertainty. This creates systematic opportunities.

## Quantitative Evidence

From the LAX dataset (414 events):

| Model Spread Quartile | Market sigma_k | Realized sigma | Ratio | Mean delta_mu |
|---|---|---|---|---|
| Q1 (lowest) | 2.44F | 1.72F | 0.70 | +0.10F |
| Q2 | 2.42F | 1.97F | 0.81 | +0.09F |
| Q3 | 2.36F | 1.86F | 0.79 | +0.02F |
| Q4 (highest) | 2.40F | 2.30F | 0.96 | -0.93F |

Key observations:

1. **sigma_k is nearly constant** across all spread quartiles (range: 2.36-2.44F). Correlation with model spread: r = -0.04 (essentially zero).

2. **Realized error increases with spread**: Q1 1.72F → Q4 2.30F. Correlation: r = 0.15.

3. **On low-spread days, the market is massively underconfident** (sigma too wide by ~30%). The market overpays for uncertainty on easy days.

4. **On high-spread days, the market is directionally biased**: 0.93F too warm on average. This is significant — it means when models disagree, LAX tends to be cooler than the market expects (consistent with marine layer / stratus surprises that the ensemble doesn't capture well).

## Why This Might Work

The mechanism: Market makers likely use a baseline sigma estimate from historical data and don't condition it on current model spread. When the GEFS ensemble spread is wide (members predicting 68-78F), the market still prices each bracket as if the uncertainty were 2.4F. The correct uncertainty should be wider; the directional bias suggests the models are disagreeing about marine layer / cloud cover, and the actual tends toward the cooler (cloudier) side.

## Actionable Implications

1. **On high spread days**: 
   - The market is directionally biased ~1F warm → skew probability mass toward cooler outcomes
   - The sigma is correctly calibrated (unusual) → tail pricing may be fair
   
2. **On low spread days**:
   - The market is overconfident in reverse (sigma too wide) → tails are overpriced, sell tails
   - Directional bias is small
