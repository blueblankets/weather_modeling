# Research brief: Airport TAF source feasibility for daily-high probabilities

**As of:** 2026-10-30 UTC
**Board task:** #27
**Researcher:** Researcher 2
**Branch/base:** codex/airport-taf-causal-feasibility-v1 / 392209f8e69b4a2e01093180af1d79dc76b13c3c
**Workspace:** repository-local .worktrees/airport-taf-causal-feasibility-v1
**Experiment identity:** airport_taf_causal_source_feasibility_v1

## Question

Can point-in-time NWS terminal aerodrome forecasts provide a distinct, reliably available input that improves the frozen eight-station C1+B daily-high probability model?

## Revised hypothesis

Do not assume TAF contains forecast temperature. NOAA's product guide places temperature and maximum-temperature groups under METAR observations; its U.S. TAF section instead specifies forecast wind, visibility, significant weather, sky/ceiling, low-level wind shear, and forecast-change groups. The only plausible incremental TAF signal is therefore the timing and uncertainty of local weather-regime changes (for example, FM, TEMPO, PROB30, and amendments) that could curtail daytime heating before the settlement maximum. This signal is not yet shown to improve predictions.

The comparator is frozen full-history C1+B, whose 29 features already include HRRR-supplemental wind speed and cloud percentage. A general TAF wind/cloud feature would be substantially overlapping. The only route worth further consideration would be a predeclared test of TAF event timing/uncertainty or amendment deltas, after exact source availability and contract-target gates pass.

## Broad direction screen

| Rank | Candidate | Possible new information | Main risk / gate |
|---|---|---|---|
| 1 | NOAA MRMS radar reflectivity or echo-height evolution near the station | Observed convective approach and near-term storm evolution could warn that solar heating will be interrupted before the daily maximum; these radar fields are not direct C1+B inputs. | MRMS is a multi-radar/multi-sensor system; bind a product whose lineage is understood, prove local receipt timing, and bound station-centered storage. GOES cloud and neighbor-METAR tasks are active, so test only the distinct storm-arrival mechanism. |
| 2 | NWS Area Forecast Discussion text | Local forecaster discussion may encode uncertainty and timing of marine-layer, cloud-clearing, frontal, or convective regimes. | Unstructured text, version/receipt timing, and substantial overlap with active forecaster-edited NDFD work. Needs a deterministic frozen text representation. |
| 3 | Airport TAF forecast groups and updates | Station-local forecast transitions and limited PROB30 thunderstorm/precipitation uncertainty may supply a useful short-horizon regime signal. | No standard U.S. forecast-temperature group; wind/cloud fields overlap C1+B; AWC history is short and archived receipt time is unresolved. |

This ranking is a research priority, not evidence of model or trading value. MRMS is the leading candidate for a separately authorized direction because it has the clearest unrepresented physical signal. This task will not create a successor task or start its collection.

## Source and timing screen

- Primary live source: NOAA Aviation Weather Center Data API, /api/data/taf. Its current documentation says the API exposes up to 30 days, recommends narrow/rate-limited requests, and publishes a full current-TAF cache every 10 minutes.
- Historical source candidates: NCEI SRRS text-product archives and the Iowa Environmental Mesonet AFOS archive. NCEI lists SRRS text products from 2001 onward but also states a five-year retention policy; its AIRS bulletin-selection order page limits an order to five days within one month. IEM describes high-fidelity text-product coverage from 2008 onward, but that archive is not first-party and does not certify first-public receipt.
- A TAF's encoded issue time identifies when the forecaster completed the forecast for transmission; it is not a measured first-public timestamp. An AMD supersedes the prior forecast. A causal prospective feature would require immutable raw bytes plus local first-receipt time, and must select the latest receipt available before each decision.
- Settlement alignment must use the project's fixed-LST event day, not TAF issue date or civil-midnight membership.

## Gates before any model score

1. Verify the exact frozen target stations and ICAO mappings with real source responses.
2. Reconcile NCEI archive period/retention and obtain deterministic exact-TAF coverage without undocumented backfills.
3. Prove parsing and preserve raw report, issue/valid times, amendment identity, retrieval/first-receipt time, bytes, hash, and parser version.
4. Demonstrate sufficient complete station-date coverage and identify the genuinely new variables after comparison to C1+B, active METAR work, and NDFD.
5. If those pass, create a distinct experiment declaration before scoring. Keep weather-only scoring separate from Kalshi comparison; task #12's settlement binding and task #21's event-driven producer remain blockers for contract or prospective claims.

## Stop rule

Do not launch a bulk or prospective collector unless the TAF-specific fields prove distinct enough to justify the expected archive and capture burden. Reject the direction if it reduces to repackaged C1+B wind/cloud guidance, cannot be bound to causal first receipt, or lacks usable station-date coverage. No outcome labels, payouts, market quotes, model scores, or live-trading evidence are part of this source-feasibility task.
