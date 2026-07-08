# Model Spread and Market Calibration (Updated 2026-07-08)

## Finding (Corrected)
The market prices sigma_k (1.60-1.99°F) that is weakly correlated with inter-model forecast spread (r=0.20). When models disagree more, actual errors are larger (r=0.21). On high-spread coastal days, the market is ~0.6-1.7°F too cold (positive bias).

## Key Numbers (Multi-City, 1974 events, pw_mean method)
| City | Q4 bias | p-value |
|------|---------|---------|
| KBOS | +1.70°F | 0.0000 |
| KNYC | +0.83°F | 0.0021 |
| KLAX | +0.57°F | 0.0069 |
| KHOU | -1.08°F | 0.0075 |

sigma_k = 1.60-1.99°F, CV=10-21%, Q1-Q4 range=0.06-0.23°F

## Actionable (Updated)
- High-spread coastal days: market is 0.6-1.7°F too cold → BUY (not SELL)
- High-spread days all cities: tails may be underpriced (realized sigma > market)
- Low-spread overpricing: NOT confirmed — do not trade
- Prior 2.4F constant-sigma claim was WRONG — fitting artifact

## Source
`strategies/model_spread_sigma_mispricing/multi_city_analysis_v2/analysis_report.md`
