# Strategy Source

This folder contains working copies of the original strategy scripts.

Important scripts:

- `collect_kalshi_t24h.py`: collects Kalshi LAX T-24h bracket snapshots.
- `collect_acis.py`: collects ACIS KLAX daily high and precipitation data.
- `collect_iem_metar.py`: collects and summarizes KLAX METAR features.
- `collect_ndbc_sst.py`: collects NDBC buoy SST features.
- `collect_open_meteo.py`: collects Open-Meteo forecast features.
- `build_master_dataset.py`: reconstructs market-implied mean/std and merges actual outcomes.
- `build_features.py`: creates final ML feature table.
- `train_model.py`: fits Ridge/Lasso models for `delta_mu`.
- `limit_order_pnl.py`: simulates bracket-level PnL.

Path constants have been adapted so raw Kalshi snapshots read from data/raw/ and derived tables read/write data/processed/. Verify with a dry run before relying on outputs.

