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
- Exact Wayback/frontend follow-up could not prove a one-click candlestick CSV request route. The closest retained `/market-data` replay for 2023-12-31, 2024-06-01 and 2025-01-01 resolves to the same 2024-12-28 Next.js build (`Yt3MtRLtPNWf0xhMckmcK`). Its core app bundle proves that `/market-data` and `/trade-data` route to lazy component module `73111`, but the required lazy chunk `73111.46707c8d3eee62ad.js` was not retained: direct replay is 404 and the exact CDX query returns an empty result. The preserved core bundle has zero `.csv` literals and its download code is image export (`Kalshi_<ticker>.png`), not candle export. Therefore the exact historical candle-CSV UI/network route remains **unproven**, not disproven.
- The former `/market-data` daily feed is separately proven: public historical client code requests `market_data_YYYY-MM-DD.json`, parses JSON, then writes CSV locally. The same-name official S3 `.csv` key returns `NoSuchKey`/404. This daily reporting JSON must not be confused with the historical candlestick endpoint.
- The 2024-01-01 S3 object was preserved byte-for-byte for independent validation under the ignored recovery raw root: 440,561 bytes, SHA-256 `a979f21eff60784dc86746998fd925d57497ab39ec97a37092b5b6fee0855b45`, Last-Modified `Tue, 02 Jan 2024 10:16:32 GMT`.
- Two additional official daily-report objects were preserved to test whether the Jan-1 equality generalized: 2024-06-15 is 2,908,894 bytes, SHA-256 `3e96dc55f7c482ded3e67ea643d33cfb3a2ff35f6d848183685c43a0cd6dc579`; 2024-12-25 is 10,216,187 bytes, SHA-256 `01488c17d8ede6ba4c426701032795400a9c92f1f6af0cb98e22e1fa4f96c8c0`. Both remain HTTP 200 official S3 objects.
- The broader S3 comparison exposed a semantic boundary: the regulatory daily-report window is not always identical to the collector's station-local event-day candle window. Some exact tickers therefore disagree on daily volume or daily high/low even when the underlying official candle responses are valid. These extra S3 files are retained as provenance/diagnostic evidence, but only the separately verified Jan-1 anchor is used as a hard equality check; no false all-days S3 equivalence is claimed.

## Frozen expected calendar discovery

- A complete paginated `/events?series_ticker=<current>&status=settled` scan was materialized into `EXPECTED_MARKET_CALENDAR.csv` (SHA-256 `b9762923e0536457f560a4d37c6c1ce2d833c6f8889bc4c5b252f17ecc27a4dd`).
- For 2024-01-01 through 2025-12-31 it contains 4,099 actual event rows, 4,098 current-series/date pairs, and all 731 calendar dates. Pre-2026 event counts are: KXHIGHCHI 732; KXHIGHMIA 731; KXHIGHNY 731; KXHIGHAUS 730; KXHIGHDEN 407; KXHIGHPHIL 407; KXHIGHLAX 361.
- The only multi-event current-series/date in that period is KXHIGHCHI on 2024-02-28: `HIGHCHI-24FEB28` plus `HIGHCHI-2-24FEB28` (“alternate strikes”). Both are preserved rather than collapsed.
- Legacy-prefix evidence comes from raw, hash-bound event pages returned while querying the **current** series IDs. This independently establishes that modern-series enumeration exposes the legacy 2024 names; no alias guessing is used.

## Public third-party sources inventoried

- Hugging Face dataset `TrevorJS/kalshi-trades` advertises public Kalshi trades from 2021 through January 2026 under CC-BY-4.0. It is a fallback only; official Kalshi API data remains preferred.
- Other public trade/market datasets were located, but no third-party copy will be treated as authoritative where official historical endpoints survive.

## Cloud/data-estate policy

- The locally recovered GCE archive at `data/external/legacy_gce_20260703/` is the accepted 2026 comparison source. This task does not repeat its normalization audit.
- No `gcloud` command and no cloud VM start has been used in this branch, honoring the project constraint to avoid cloud-credit consumption. Local manifests, recovered archives, Git history and saved cloud artifacts may be inventoried without exposing credentials.

## Local/Git/data-estate archaeology

- `data/external/legacy_gce_20260703/all_weather_data.zip` is 151,304,149 bytes, SHA-256 `4c99b1d0dd8d01d9bf7559e8697913d9a091d990f6b06364fdbdac66419c4612`. Its central directory contains exactly the 19 known `_1min_2026.csv` members; there are no 2024/2025 members. The extracted `kalshi_1min` directory is the same accepted 2026 source, not an independent older archive.
- Preserved 2025 evidence exists locally at `strategies/weather_model_error_lax_t24h/data/raw/kalshi_lax_t24h_prices.csv`: 303,641 bytes, 2,538 rows, SHA-256 `195f2ee284b23f66eba170fb5008565f42dfee727e6035045f54575626f45d82`. It begins 2025-02-01 and contains real KXHIGHLAX event/market tickers plus candle bid/ask/trade timestamp values. It is used as secondary overlap corroboration, not treated as the primary one-minute archive.
- Repository code/history was searched for historical Kalshi routes and saved candle artifacts. Relevant surviving collectors include `scripts/data/historical_collector.py`, `scripts/data/multi_city_collector.py`, and `strategies/weather_model_error_lax_t24h/src/collect_kalshi_t24h.py`; they independently preserve the historical-market/candlestick API behavior but do not contain the old browser CSV implementation.
- All local Git refs/branches/history and the deleted `data/market_candles` lineage were inspected. The latter was repair-state material, not a hidden 2024/2025 bulk archive. No Git tag/LFS/release artifact containing a full pre-2026 one-minute tape was found.
- Historical scripts reference the former Windows data location `E:\\Projects\\kalshi_weather_agent_loops\\data\\raw\\kalshi_1min`; the current OneDrive project/data estate and project-adjacent saved data were searched without finding a separate 2024/2025 full one-minute archive.
- The requested Linux GCE path `/home/foodgao500/kalshi_project/data/kalshi_1min` is not locally mounted. The preserved local GCE ZIP above is the recoverable machine artifact already copied off that environment. Saved `data/external/google_cloud/` market/quote artifacts were inventoried and contain no independent older one-minute archive; previously preserved geographic-holdout quote CSVs are empty/zero-row evidence rather than usable candles.
- Shell/history-style project traces and old collector source were searched for additional download endpoints and filenames. No secret-bearing material was copied into reports, and no credentials/cookies/tokens were logged.

## Public-source negative/fallback search

- Official Kalshi historical API and official public-docs S3 reporting remain the authoritative sources and supersede third-party copies for this task.
- GitHub/public-code search surfaced historical clients demonstrating the S3 `market_data_YYYY-MM-DD.json` feed and historical API use, but no authoritative bulk weather candle CSV mirror.
- Hugging Face `TrevorJS/kalshi-trades` advertises a CC-BY-4.0 public trade archive spanning June 2021 through January 2026; it is a legitimate reconstruction fallback but was **not used** because official candles survived.
- A second public Kalshi trade corpus associated with `thomaswmitch/kalshi-prediction-markets-betting` covers a large 2023-2025 trade sample, but again is not promoted over official exchange data.
- Kaggle, Zenodo, OSF, academic-supplement and general public-web searches did not produce a stronger provenance weather-specific candle archive than the official surviving API. No unattributed third-party table was accepted as authoritative.
