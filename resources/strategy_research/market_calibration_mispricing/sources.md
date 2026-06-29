# Sources

## Data
- KLAX daily high T-24h market prices: `strategies/weather_model_error_lax_t24h/data/raw/` (Kalshi CSV exports, Feb 2025 - Apr 2026)
- ACIS ground truth: merged into same CSVs
- ML dataset: `strategies/weather_model_error_lax_t24h/data/processed/ml_dataset.csv`

## Analysis Scripts
- `strategies/weather_model_error_lax_t24h/src/calibration_analysis.py` — original calibration check (used `result` column = correct)
- `strategies/weather_model_error_lax_t24h/src/verify_no_strategy.py` — bracket logic + buy NO PnL
- Custom ad-hoc analysis in `_calibration_research.py` and `_rank_strategy.py` (deleted after results extracted)

## Methodology
- Bracket rank computed within each event by sorting `t24h_midpoint` descending
- All PnL uses Kalshi `result` column for correct settlement
- Sigma_k from ml_dataset.csv (computed from bracket prices at T-24h)
- Train/holdout split: 2025 = train, 2026 = holdout
- Fees assumed $0.01/contract on winning trades
