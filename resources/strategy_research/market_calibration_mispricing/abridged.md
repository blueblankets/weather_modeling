# Market Calibration Mispricing

## The Central Finding
Kalshi KLAX daily high markets show systematic bracket-level mispricing by rank, NOT by weather regime. The most likely bracket (rank 1) is slightly underpriced; lower-rank brackets (rank 3, 4) are overpriced.

## Key Numbers
| Rank | Signal | Unconditional Edge | Conditional (low sigma_k) Sharpe |
|---|---|---|---|
| 1 (most likely) | Buy YES (underpriced) | -2.5 cents | +1.41 |
| 2 | Fair | ~0 | - |
| 3 | Buy NO (overpriced) | +3.3 cents | +2.05 |
| 4 | Buy NO (overpriced) | +1.6 cents | - |

## Why It Works
Behavioral: Retail traders anchor on the point forecast. Market makers shade prices — offer slightly worse prices on less-likely brackets, slightly better prices on the modal bracket. The edge is strongest on low-uncertainty days (sigma_k < 2.35F).

## Fee Impact
- Rank 1 buy YES: survives $0.01/contract fee
- Rank 3 buy NO: survives $0.01/contract fee
- Rank 4 buy NO: killed by fees

## What Doesn't Work
The original weather regime features (Tier C) do NOT predict market error. Lasso drops all features. Ridge shows 0.7% improvement. The delta_mu prediction strategy is falsified.

## Next Research
Test on other cities, test on low temp markets, test adaptive rank threshold, test spread construction.
