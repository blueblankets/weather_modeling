# Kalshi Pre-2026 Candle Recovery V1 — Source Search Log

This log records source-discovery evidence only. Large/raw payloads remain outside Git.

## 2026-09-12 — official API and local archaeology

- Branch/worktree created from `origin/main` at `a23c989010ebefb68f80a57722b39c015251ee42`.
- Local preserved Kalshi-derived file `strategies/weather_model_error_lax_t24h/data/raw/kalshi_lax_t24h_prices.csv` contains KXHIGHLAX events beginning 2025-02-01 with bracket tickers, bid/ask/trade candle values, volume, result, and `candle_ts_utc`.
- Existing project collector code documents the historical candle path `/historical/markets/{ticker}/candlesticks` and current path `/series/{series}/markets/{ticker}/candlesticks`.
- Direct unauthenticated official probe of `KXHIGHLAX-25FEB01-T65` returned HTTP 200 from the historical market endpoint and HTTP 200 with 243 one-minute candles for a 2025-02-01 UTC-day window.
- Paginated `/events?series_ticker=...&status=settled` proves that current series retain legacy event identifiers. Examples: `KXHIGHNY` contains `HIGHNY-*`, `KXHIGHCHI` contains `HIGHCHI-*`, `KXHIGHAUS` contains `HIGHAUS-*`, and `KXHIGHMIA` contains `HIGHMIA-*` in older history. Historical event tickers therefore MUST be discovered, not synthesized from the current series ticker.
- Independent live probe recovered `HIGHNY-24JAN01` from the current `/events` endpoint, all six markets from `/historical/markets?event_ticker=HIGHNY-24JAN01`, and 440 one-minute candles for `HIGHNY-24JAN01-B46.5` over 2024-01-01..2024-01-02.
- The current batch endpoint `/markets/candlesticks` returned HTTP 200 with an empty `markets` array for an archived 2024 market, so it is not accepted as an archive shortcut.

## Former website reporting route

- Public GitHub code written against the former `https://kalshi.com/market-data` page records the backing daily reporting object pattern `https://kalshi-public-docs.s3.amazonaws.com/reporting/market_data_YYYY-MM-DD.json` and converts the JSON to CSV client-side.
- `https://kalshi-public-docs.s3.amazonaws.com/reporting/market_data_2024-01-01.json` remains publicly readable (HTTP 200, 440,561 bytes at probe time; Last-Modified 2024-01-02). It contains six rows for `HIGHNY-24JAN01`, including daily volume, open interest, daily high/low and closed status.
- This S3 reporting object is a daily market-level regulatory snapshot, not a one-minute candle response. It is retained as independent authoritative corroboration, not mislabeled as candle data.
- No exact archived browser route for a one-click candle CSV export has yet been proven. Work continues in Wayback/frontend archaeology; underlying official candles are nevertheless directly recoverable from the historical API.

## Public third-party sources inventoried

- Hugging Face dataset `TrevorJS/kalshi-trades` advertises public Kalshi trades from 2021 through January 2026 under CC-BY-4.0. It is a fallback only; official Kalshi API data remains preferred.
- Other public trade/market datasets were located, but no third-party copy will be treated as authoritative where official historical endpoints survive.

## Cloud/data-estate policy

- The locally recovered GCE archive at `data/external/legacy_gce_20260703/` is the accepted 2026 comparison source. This task does not repeat its normalization audit.
- No `gcloud` command and no cloud VM start has been used in this branch, honoring the project constraint to avoid cloud-credit consumption. Local manifests, recovered archives, Git history and saved cloud artifacts may be inventoried without exposing credentials.
