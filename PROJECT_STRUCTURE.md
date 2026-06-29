# Project Structure

```text
kalshi_weather_agent_loops/
  README.md
  MASTER_PROMPT.md
  PROJECT_STRUCTURE.md
  pyproject.toml
  .env.example
  .gitignore

  configs/
    data_sources.example.yaml
    backtest_defaults.yaml
    markets.yaml

  resources/
    README.md
    kalshi_weather_markets/
      abridged.md
      full_text.md
      sources.md
    meteorology/
      abridged.md
      full_text.md
      sources.md
    cities/
      README.md
    market_mechanics/
      rounding_and_settlement.md
      daily_high_low_definitions.md
      station_reference_notes.md
    strategy_research/
      README.md

  strategies/
    README.md
    _template/
      about.md
      status.md
      research_plan.md
      experiment_log.md
      assumptions.md
      data/
        README.md
      src/
        README.md
      notebooks/
        README.md
      backtests/
        README.md
      reports/
        README.md

  src/
    kalshi_weather_agent/
      __init__.py
      data/
      markets/
      weather/
      backtesting/
      evaluation/
      execution/
      utils/

  scripts/
    data/
    research/
    backtests/
    maintenance/

  data/
    README.md
    raw/
    external/
    interim/
    processed/

  notebooks/
    exploratory/

  tests/
    unit/
    integration/

  reports/
    strategy_summaries/
    backtest_runs/

  logs/
    README.md
```

## Conventions

- `resources/` contains reusable research, not strategy code.
- `strategies/<strategy_slug>/` contains one strategy's hypothesis, assumptions, code, data, notebooks, backtests, and reports.
- `src/kalshi_weather_agent/` contains reusable project code.
- `scripts/` contains thin command-line wrappers around reusable code.
- `data/raw/` is immutable once written.
- `data/interim/` and `data/processed/` contain derived datasets.
- `reports/` contains durable, human-readable outputs.
- `logs/` is for local runtime logs and should usually not be committed.

