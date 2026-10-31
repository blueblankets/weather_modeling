# IEM DCP Solar-Radiation Source Feasibility

- Experiment: `iem_dcp_solar_source_feasibility_v1`
- Board task: #38
- Researcher: Serev Kest
- Branch: `codex/iem-dcp-solar-source-feasibility-v1`
- Base: `392209f8e69b4a2e01093180af1d79dc76b13c3c`
- Preregistration: `0219c77`
- Amendment: `b0eaf3d`
- Result: **Rejected at the current-source gate**

## Result

The eight named IEM DCP networks each returned station metadata, and the nearest listed station was only 0.9–6.1 km from its frozen airport. That passes the geometry screen, but proximity did not identify a usable radiation station.

One latest-record API request was made for each nearest station. All eight responses returned HTTP 200, but none contained a usable SHEF `RW` radiation value. The API exposed an alternate hourly shortwave field, `srad_1h[J m-2]`, as null at all eight sites. Only six records had a valid time within the preregistered 120-minute screen; KLAX was 169 minutes old, and KPHX's record was last valid in July 2023. Thus **0/8 markets passed the preregistered source gate**.

The distance and source checks are reported in [station_coverage.csv](station_coverage.csv); request times, statuses, byte counts, and SHA-256 digests are in [source_receipt.json](source_receipt.json). Raw response files are retained locally under ignored `data/raw/iem_dcp_solar_source_feasibility_v1/` and are not included in Git.

## Protocol

The experiment used three IEM documentation pages, eight one-time network GeoJSON requests, and eight one-time latest-record JSON requests. Direct API bodies total 7,446,138 bytes, below the registered 10 MiB cap. No request was retried, and no alternate stations were queried after the nearest-site results.

The documentation page says the IEM services are available for lawful purposes, including commercial use. The GeoJSON documentation describes station locations by network, and the Current Obs endpoint returns the latest observation for a specified station/network pair. Exact raw byte counts for the three browser-rendered documentation pages are unavailable; the API response bytes are captured exactly in the receipt.

Search-result snippets exposed live values before registration. They are listed in the registration and [protocol erratum](PROTOCOL_ERRATA.md), quarantined, and excluded from station selection, distances, and conclusions.

No historical archive, forecast, settled weather label, Kalshi price, model fit, score, market probability, or trade decision was used. This is a bounded source-feasibility result only. It does not test whether ground radiation can improve forecast error or market performance.

## Decision

Stop this IEM DCP path for the frozen eight-market scope. The tested nearest sites do not provide a current radiation value through the registered latest-record endpoint. Any broader network search or alternative station selection would be a separate experiment with a new preregistration.
