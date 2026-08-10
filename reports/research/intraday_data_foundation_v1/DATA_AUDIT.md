# Intraday Data Foundation V1 Audit

Generated: `2026-07-29T08:19:30Z`

## Decision

The repository has a useful forecast and market research base, but it does not yet contain the complete causal intraday stack. Existing HRRR/GFS collection must be preserved. Missing observation, model-issuance, satellite, spatial, and execution sources require separate immutable bronze collectors.

No missing value may be encoded as `N/A`, zero, a substituted station, or a later revision. Missingness is represented by an empty nullable field plus a required machine-readable reason code.

## Local Inventory

| Dataset | Files | Bytes | Exact rows | Header readable |
|---|---:|---:|---:|---|
| acis_daily | 20 | 515831 | 18460 | True |
| kalshi_merged_1min | 19 | 4321458734 | 14847431 | True |
| kord_lake_temperature | 6 | 19259311 | 156597 | True |
| legacy_asos_1min | 13 | 59648758 | 2293885 | True |
| legacy_openmeteo_intraday | 1 | 163467273 | not scanned | True |
| market_making_live | 33 | 58869817 | not scanned | True |
| noaa_native_kord | 3 | 34729589 | 42741 | True |
| noaa_native_locked_t24 | 12 | 235038236 | 285150 | True |
| prospective_live_orders | 1 | 3940 | not scanned | True |

Total inventoried bytes: `4892991489`.

## Cloud Inventory

Snapshot: `2026-07-29T08:18:45Z`.

| Collection | VM state | Coverage | Quality state | Cloud bytes |
|---|---|---|---|---:|
| geographic_hr_rich_native_v2 | RUNNING | 15055 / 48480 source jobs | collecting; final source recheck and retry still required | 679992931 |
| nbm_native_feature_v1 | RUNNING | 8643 NBM rows; 17286 comparator rows | payload complete; third checkpoint-only source recheck attempt is running after the prior attempt hit two transient HTTP 503 responses | 139713988 |
| ncei_asos_v1 | RUNNING | 2059 / 6120 source objects | collecting; all downloaded payloads passed identity and embedded station/month checks; historical 404 gaps are explicit | 197132288 |

## Requirements Matrix

| Requirement | Status | Current evidence | Quality gap | Action |
|---|---|---|---|---|
| Exact Kalshi contract rules and settlement station | partial | Locked v2 station/rule regex catalog for 20 stations | No immutable historical rule-document archive by contract | Archive rule documents and API metadata with hashes |
| Kalshi one-minute historical BBO candles | available_legacy | 19 merged city files | Legacy merged files mix market and approximate weather data | Retain market-only canonical candles and exact lineage |
| Prospective Kalshi L2 snapshots, deltas, trades, sequence | insufficient_sample | Small July 2026 experiments only | No continuous multi-city history or reliable queue position | Run continuous authenticated WebSocket collector |
| NOAA-native HRRR complete trajectories | collecting | Geographic v2 cloud collector, 20 stations | Current job must finish and retry transient source gaps | Complete v2 and source-identity recheck |
| NOAA-native GFS complete trajectories | collecting | Geographic v2 cloud collector, 20 stations | Current job must finish and retry transient source gaps | Complete v2 and source-identity recheck |
| Every hourly HRRR issuance for intraday decisions | missing | Current v2 retains extended 00/06/12/18 cycles only | Cannot reconstruct every hourly intraday forecast update | Add hourly-cycle station trajectory collector |
| Timestamp-native NBM deterministic temperature | collected_pending_recheck | KATL/KDEN/KLAX 2023-02 through 2024-01 sampled panel | Transient HRRR comparator HEAD 503s block the all-or-nothing recheck | Resume checkpoint and rerun source recheck |
| GEFS or EPS ensemble members | missing | No canonical member-level panel | Cannot estimate member threshold probabilities | Collect GEFS members after compact baseline |
| NCEI ASOS one-minute Page 1 and Page 2 raw data | legacy_temperature_only | Six-month IEM-derived valid_utc,tmpf files | No raw Page 1/2 evidence, receipt time, dew point, wind, pressure | Run new NCEI bronze collector for 2018-2026 |
| Five-minute and full hourly METAR reports | missing | No canonical raw METAR archive | Cannot model reporting precision or exact public message state | Add METAR bronze collector and parser |
| NWS CLI and NOAA LCD settlement labels | partial | ACIS daily files plus limited native LCD panels | No complete immutable CLI occurrence-time archive | Collect CLI/LCD evidence and retain revisions |
| NOAA HOMR station metadata history | missing | Static coordinates in configuration only | Equipment and station moves are not represented | Collect HOMR station histories |
| Nearby station observations and gradients | missing | Settlement stations only | No upwind or coast-to-inland propagation features | Freeze nearby-station graph, then collect ASOS/MADIS |
| GOES cloud and burnoff evidence | missing | No GOES source objects found locally | No observed cloud fraction, edge motion, or burnoff timing | Collect cropped source arrays and derived features |
| PORTS/NDBC coastal observations | missing | No LAX coastal source archive | Marine push and coastal SST are unobserved | Collect configured buoy/PORTS stations with lineage |
| Lake Michigan surface temperature | available | Hourly/daily KORD lake files and source registers | Must verify station mapping is KMDW for current contracts | Retain as contextual data; audit settlement mapping |
| Unified bronze/silver/gold point-in-time architecture | partial | Strong lineage in native NOAA collectors | Observation, satellite, labels, and market sources are not unified | Apply shared quality contract to every new collector |

## Acceptance Contract

1. Preserve immutable raw source evidence and SHA-256.
2. Preserve source valid, issue, available, ingest, and revision times separately.
3. Require exact station identifiers; never substitute another station.
4. Keep every failure and exclusion with a reason code.
5. Recheck source identity before evaluation.
6. Fail closed on schema drift, duplicate keys, changed source identity, or incomplete local-day trajectories.
7. Keep weather-model development separate from Kalshi market validation.
8. Split all model validation by complete event dates, never random intraday rows.

## Collection Order

1. Finish and recheck geographic HRRR/GFS v2.
2. Retry the completed NBM panel's single transient source recheck.
3. Backfill NCEI ASOS Page 1, Page 2, and five-minute raw station files.
4. Add every-hour HRRR intraday cycles and canonical METAR messages.
5. Add nearby stations and LAX PORTS/NDBC.
6. Add compact GOES cloud/burnoff evidence.
7. Add GEFS members only after the compact causal baseline is frozen.
8. Run continuous Kalshi L2 collection prospectively.
