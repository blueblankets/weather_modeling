# Aviation Neighbor METAR V1: Source Feasibility

Status: **SOURCE FEASIBILITY ONLY**

Evidence cutoff: **2026-10-28 20:52:53 UTC**

Experiment branch: `codex/aviation-neighbor-metar-v1-repo`

## Finding

The public Aviation Weather Center METAR API is feasible for a bounded, prospective neighbor-observation capture. A predeclared station graph covers all eight C1+B targets, and the live smoke and three scheduled collector cycles produced 376 unique report identities from 66 stations. This establishes endpoint access and basic collector behavior only. No weather model score, Kalshi price comparison, trading result, or improvement has been measured.

## Source and collection evidence

The collector uses the official [AviationWeather.gov Data API](https://aviationweather.gov/data/api/) METAR endpoint. Its public documentation describes up to 30 days of METAR history, a maximum of 400 entries per request, a 100-request-per-minute limit, and a preference for low-frequency polling. Each five-minute cycle requests the 71 frozen graph station IDs in four groups of at most 20 IDs, or 48 requests per hour at the configured cadence. The [METAR data description](https://aviationweather.gov/help/data/) documents the observation fields used here, including observation and report times.

At the evidence cutoff, the local request ledger contained 23 events: 22 HTTP 200 and one HTTP 400. The 400 came from an early call that encoded `hours` as `3.0`; the API expects an integer. The collector was corrected to send `hours=3`. All 22 successful responses contained at most 145 records, below the 400-record cap. The immutable store held 18 distinct compressed response bodies (193,505 bytes) and 1,605 response rows including overlap. The first-seen ledger held 376 unique report identities across 66 stations, including all eight target stations, with no duplicate report identities. The complete local capture directory occupied 566,927 bytes at the cutoff. This is a short smoke footprint, not a full-run storage estimate.

A bounded 24-hour capture started at `2026-10-28T20:42:13Z`, polling every 300 seconds under graph SHA256 `6453789bc0c06776e21e05cc638920b5690763b85675b9f70b9612e95e014686`. It had completed three scheduled cycles by `2026-10-28T20:52:53Z` and remained active at audit time. Completion, restart/resume behavior, longer-run coverage, and measured full-run storage remain pending. Runtime capture files are local ignored data and are not part of the source checkpoint.

## Frozen station graph and feature scope

The graph has eight settlement targets and 63 selected neighbor stations, 71 collection IDs in total. For each target, it selects the nearest METAR-capable station in each 45-degree compass sector within 200 km, breaking ties by ICAO. The graph and its source snapshots are frozen in `station_graph.json` and `stationinfo_snapshots/`; graph SHA256 is `6453789bc0c06776e21e05cc638920b5690763b85675b9f70b9612e95e014686`. `STATION_GRAPH_MANIFEST.json` binds this identity to the predeclaration and freezer script.

The predeclared development features are upwind neighbor-minus-target temperature, upwind neighbor-minus-target dewpoint, and the weighted neighbor-minus-target one-hour temperature change. They require usable numeric winds of at least 3 kt, reports no more than 90 minutes old, and locally captured inputs available by the decision time. Missing features remain missing until fold-local imputation. The frozen comparator is C1+B on identical keys and folds. No market prices, payouts, positions, or trade outcomes enter feature fitting or weather scoring. The feature construction and candidate model have not yet been built or scored.

## Availability and confirmation limits

Aviation Weather Center records expose `obsTime`, `reportTime`, and `receiptTime`. These clocks help describe a report, but a retrospective response containing an AWC receipt time does not prove when that response first became available to a live trading process. For confirmation, the evidence must include the collector's local first-capture time and show that the input was captured by the simulated decision time. The smoke ledger deliberately keeps source receipt and local first capture separate; one record was first captured at `20:39:13.552Z` with AWC `receiptTime` `20:38:14.324Z`.

NCEI's current [GHCNh hourly archive](https://www.ncei.noaa.gov/products/global-historical-climatology-network-hourly) replaces ISD and includes hourly/synoptic temperature, dewpoint, and wind observations. Its [official documentation](https://www.ncei.noaa.gov/oa/global-historical-climatology-network/hourly/doc/ghcnh_DOCUMENTATION.pdf) describes ICAO identifiers in the station list and bulk PSV/Parquet downloads. This makes GHCNh a plausible archived development source for matching the frozen ICAO graph. Per-station and per-element coverage, period of record, quality flags, and timing semantics have not yet been audited for these 71 stations. Retrospective GHCNh/ISD data may support development and coverage diagnostics only; without separately audited first-availability lineage, they cannot serve as point-in-time confirmation. AWC's 30-day history is insufficient to reconstruct a long untouched confirmation period. The predeclared confirmation requires 75 complete new dates within 90 days after candidate freeze, so continued prospective capture beyond this initial 24-hour run will be needed if the feature survives development.

## Exact-key development preflight

The existing full-history B scored output and its C1 parent each contain 42,657 development decision keys with exactly identical key sets across the eight target stations, from 2026-02-03 through 2026-06-29. At the 2026-10-28 evidence cutoff, the AWC 30-day history window reaches back only to approximately 2026-09-28, 91 calendar days after the final parent key. Therefore AWC-only historical reconstruction overlaps **0 of 42,657** parent development keys. On AWC-only inputs, the candidate's exact-key development preflight is **NO_SCORE**.

This does not block prospective capture or establish a model result. The frozen predeclaration allows long-history archives such as NCEI for development and feature-coverage diagnostics, but retrospective results cannot serve as confirmation absent a separate point-in-time availability audit. Before scoring, audit whether an archived source can supply the frozen feature fields and a permissible development-time availability mapping. If not, stop without scoring or amend the predeclaration before any candidate score. Preserve the 75-date prospective confirmation gate after the candidate is frozen.

## Research alternatives

The ordering below ranks distinct information mechanisms and practical readiness, not measured performance.

| Rank | Direction | Potential information | Evidence and cost boundary |
|---:|---|---|---|
| 1 | Neighbor METAR innovations (selected) | Direct spatial differences in current air mass and short-term temperature tendency, refreshed as observations arrive | Public API and live smoke are verified; historical first-availability and predictive value are unproven; low infrastructure cost |
| 2 | GEFS member peak-time and maximum-shape summaries | Ensemble timing and spread around the daily peak can improve distribution shape | A separate active experiment already studies this family; avoid duplicating it; use only source-native, point-in-time member data |
| 3 | NBM native forecast coverage | A distinct operational forecast source may add signal beyond the current source mixture | Existing source-coverage and certificate issues remain; reuse the active collector work rather than starting a parallel collection plan |
| 4 | Exact settlement operator and source-latency alignment | Better alignment can prevent false weather labels and improve market evaluation | High market-evaluation relevance, but it repairs the target and availability semantics rather than adding a weather predictor; existing settlement audit remains a dependency |

## Next gates

1. Finish the 24-hour run and audit response hashes, station coverage, row caps, resume behavior, idempotence, and measured storage.
2. Audit a retrospective development source against the frozen parent keys. AWC-only history overlaps 0 of 42,657; if no archived source can provide a permissible development-time availability mapping, stop at `NO_SCORE` or amend before scoring.
3. Construct the feature sidecar against the frozen graph and predeclared rules. Require exact key parity with C1+B and preserve nulls until fold-local imputation.
4. Apply the predeclared all-eight-station development gate with the same rows and folds. Do not inspect market prices as part of this gate.
5. If development passes, keep prospective capture running and collect the predeclared 75 complete confirmation dates. Only after that separate weather confirmation should the frozen forecast be compared with executable Kalshi prices.

## Reproducibility identities

- Predeclaration: `PREDECLARATION.md`
- Station graph: `station_graph.json`, SHA256 `6453789bc0c06776e21e05cc638920b5690763b85675b9f70b9612e95e014686`
- Graph binding: `STATION_GRAPH_MANIFEST.json`
- Collector: `scripts/data/collect_aviation_neighbor_metars.py`
- Graph freezer: `scripts/data/freeze_aviation_neighbor_station_graph.py`
