# Scaffold Migration Notes

> **HISTORICAL — NON-AUTHORITATIVE.** The current map is
> `/PROJECT_STRUCTURE.md`.

Imported strategy candidate:

`weather_model_error_lax_t24h`

Source archive preserved at:

`weather_model_error-20260629T032101Z-3-001/weather_model_error`

The source archive was copied into the scaffold instead of moved so existing work remains recoverable.

## Mapping

- Source `scripts/*.py` -> `strategies/weather_model_error_lax_t24h/src/`
- Source `collect_kalshi_t24h.py` -> `strategies/weather_model_error_lax_t24h/src/`
- Source root Kalshi CSVs -> `strategies/weather_model_error_lax_t24h/data/raw/`
- Source derived data CSVs -> `strategies/weather_model_error_lax_t24h/data/processed/`
- Source markdown research -> `strategies/weather_model_error_lax_t24h/reports/research/`
- Source markdown research -> `resources/strategy_research/weather_model_error_lax_t24h/`
- Seeded city notes -> `resources/cities/los_angeles_lax/`

No live trading, data collection, model training, or backtest rerun was performed during this migration.
