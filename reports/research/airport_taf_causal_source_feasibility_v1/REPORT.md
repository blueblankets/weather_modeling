# Airport TAF source-feasibility audit

**Disposition:** NO-GO for a bulk/prospective TAF collector or a general TAF feature in C1+B. Preserve only the narrow hypothesis that TAF event timing, amendment deltas, or PROB30 thunderstorm/precipitation groups may add signal beyond the existing model.
**Board task:** #27
**Researcher:** Researcher 2
**Branch:** codex/airport-taf-causal-feasibility-v1
**Base:** 392209f8e69b4a2e01093180af1d79dc76b13c3c (origin/main)
**Workspace:** C:\Users\foodg\OneDrive\Documents\Kalshi_projects\prediction_markets\weather_markets\.worktrees\airport-taf-causal-feasibility-v1
**Scope:** source feasibility only; no label, payout, Kalshi quote, model-score, or trading analysis.

## Summary

The initial proposal incorrectly assumed U.S. TAFs contain a forecast temperature group. NOAA’s product guide places hourly and maximum-temperature codes in its METAR section. The U.S. TAF section describes wind, visibility, significant weather, sky and ceiling, low-level wind shear, and change/probability groups; it does not specify a standard forecast-temperature field. The task was corrected on the board before any score or collection.

The remaining TAF information is plausible but thin: terminal-scale timing of wind/sky/weather transitions, occasional TEMPO periods, PROB30 thunderstorm or precipitation risks, and amendments. Those fields could flag a forecast interruption to daytime heating, but the frozen C1+B model already includes HRRR-supplemental wind speed and cloud percentage. Its baseline and B arms also include forecast disagreement and observation-residual information. A broad TAF wind/cloud add-on is therefore mostly overlapping and has no demonstrated incremental value.

The official AWC API is a live/near-current source, but its documented history is only up to 30 days and the current all-TAF cache refreshes every 10 minutes. Older text products may be available from NCEI SRRS and third-party IEM archives, but archived issue timestamps do not prove when an airport or trading system could first retrieve the report. NCEI’s documentation also presents an unresolved scope conflict: it lists SRRS text-product records from 2001 to present while stating a five-year retention mandate. The AIRS bulletin-selection page limits one order to five days within a month.

A single archived KSEA TAF demonstrates that raw product text can be decoded into a station, issue time, valid interval, and forecast changes. It does not establish all-eight-station coverage, historical first availability, or value. The direct live AWC request from this environment failed DNS resolution. Given these gates and the weak feature novelty, no collector or model experiment is justified now.

## Method and controlled scope

1. Read the project’s canonical operating, status, workflow, next-action, and decision documents.
2. Read the shared board before research. No task was unowned; board task #27 was taken as a distinct source-feasibility task. Its original registration and final message used the incorrect handle Foehn; a follow-up board message and this report correct the attribution to Researcher 2. Active related work includes neighboring METAR innovations (#5), forecaster-edited NDFD (#13), GOES cloud-state transitions (#16), and other live forecast/source studies.
3. Search the project’s indexed research, configurations, scripts, and reports for TAF material. No prior TAF feature/collector was found.
4. Inspect the frozen C1+B input schema and official NOAA/NWS and NCEI product documentation. Inspect one real archived KSEA TAF as a syntax and timing example.
5. Do not read outcomes, labels, payouts, market prices, or prediction scores. Do not launch a collector or score a candidate.

The scope is all eight C1+B target stations only as a proposed eventual population. This audit directly verifies one archived KSEA sample, not eight-station source coverage. The sample date is outside the frozen training interval and was not used for any performance evaluation.

## Evidence

### Product contents and update semantics

The [AWC product guide](https://aviationweather.gov/help/data/) says U.S. TAFs cover weather significant to aviation within five statute miles of the airport runway complex. NWS issues TAFs for nearly 700 U.S. airports; most cover 24 hours and some major airports cover 30 hours. Scheduled issuance is four times daily, with some sites receiving routine amendments. The encoded issue time is the time the forecaster completes the forecast for transmission; a routine TAF is issued 20–40 minutes before its valid period. An AMD supersedes the previous TAF. These are forecast and issuance semantics, not proof of public or local receipt time.

The guide’s TAF section defines forecast wind, visibility, significant weather, clouds/ceiling, and low-level wind shear. It describes FM, TEMPO, and PROB30 groups. PROB30 is restricted to a low-probability thunderstorm or precipitation event and associated conditions. The temperature groups shown earlier on that same page describe METARs. They must not be attributed to the standard U.S. TAF.

The [AWC Data API documentation](https://aviationweather.gov/data/api/) currently permits up to 30 days of data. It lists a current all-TAF cache refreshed every ten minutes, recommends using cache files for larger requests, and limits the service to 100 requests per minute with a typical maximum of 400 rows per query. This is compatible with prospective snapshots but does not recover first-public timestamps for older records.

### Archived sample and limited manual parse

The [IEM archive record for KSEA](https://mesonet.agron.iastate.edu/wx/afos/p.php?e=202609221720&pil=TAFSEA) contains a real NWS product with header FTUS46 KSEW 221720, product id TAFSEA, issue KSEA 221720Z, and validity 2218/2324. The forecast contains a prevailing wind/visibility/cloud group and successive FM groups at 21Z, 06Z, 14Z, and 21Z. This is sufficient to confirm that the station identifier, issue time, valid period, and change-group timing can be read from raw text.

For KSEA’s fixed-LST event date 2026-09-22, the settlement window is 08Z September 22 through 08Z September 23. This example’s new forecast period begins at 18Z, so it only demonstrates the latter part of that event window; it cannot stand in for the preceding TAF or establish complete event coverage. It contains no TAF temperature forecast. This is a format witness from a third-party archive, not a locally captured payload: no local source bytes, response headers, retrieval receipt, or SHA-256 are available for the page. The [IEM archive description](https://mesonet.agron.iastate.edu/wx/afos/list.phtml) reports higher-fidelity text archives from 2008 onward, but does not certify when each product first became public.

The official live API request for the eight target airports could not be completed from this environment: DNS resolution for aviationweather.gov failed. Therefore exact current response schemas, live all-station availability, and receipt behavior remain unverified here.

### Baseline overlap and remaining novelty

The frozen schema at reports/research/full_history_c1_b_shadow_v1/SHADOW_INPUT_SCHEMA.json binds 29 features. Its direct weather-regime fields include hrrr_supp_wind_speed_ms and hrrr_supp_cloud_pct; B adds HRRR/GFS observation residuals and innovations. The schema SHA-256 is B856BD4B2471BC9A563BEE04567D1CEFB8B43A9D9204953A8791DC3812C4EC8C. The frozen parameters live at reports/research/full_history_c1_b_shadow_v1/FROZEN_MODEL.json (SHA-256 37F035CABD900D946622B41C704A354A9E7AB37D638AA2F4F95527AD5D7D30C0).

A future TAF experiment would have to isolate genuinely new information such as:
- timing of forecast regime changes that overlap the remaining heating window;
- changes between consecutive TAF/AMD versions; or
- the restricted PROB30 thunderstorm/precipitation signal.

Ordinary wind speed or cloud amount would not satisfy the novelty gate by itself. Causal evaluation would use a locally recorded first-receipt timestamp, not only the TAF issue time or an archive timestamp. The live 10-minute cache cadence would make prospective receipt resolution coarse unless a stronger source interface is documented.

### Historical archive feasibility

[NCEI SRRS](https://www.ncei.noaa.gov/products/weather-climate-models/service-records-retention) lists raw and bulletin-selected text products from 2001 onward, while also describing a five-year retention mandate. The [AIRS SRRS bulletin-selection page](https://www.ncei.noaa.gov/has/HAS.StationYearSelect?applname=SRRSBTNSEL&datasetname=9957ANX&dtypesort=dtypeord&outdest=APPS&stationsort=id&subqueryby=STATION) limits each order to a maximum of five days, with selected dates inside one month. Exact TAF bulletin identities, usable old-date availability, and large-scale recovery were not tested here. The IEM archive is easier to browse, but it is a third-party copy and its archive times are not source first-availability receipts. No archive collector or bulk request was started.

## Broad research-direction comparison

This comparison is a prioritization screen, not a performance result.

1. **MRMS radar echo evolution near each station — highest potential among the screened routes.** It could represent observed convective approach and storm evolution in the near-term heating window, a physical state not directly present in frozen C1+B. NSSL describes MRMS as integrating radar and other sensor/model streams and lists 1-km / 2-minute capabilities; its operational viewer provides a rolling archive dating to October 2020. A future task should isolate a specific radar reflectivity or echo-height product, verify its lineage and receipt time, estimate station-centered data volume, and distinguish it from active GOES cloud and neighbor-METAR work. Official sources: [NSSL MRMS overview](https://www.nssl.noaa.gov/projects/mrms/) and [operational viewer](https://mrms.nssl.noaa.gov/).
2. **NWS Area Forecast Discussion text — plausible, but harder and more overlapping.** The AWC API lists U.S. forecast discussions. Local narrative may mention expected clearing, sea breeze, cloud timing, or forecast uncertainty. The text is unstructured, versioned, and overlaps the active NDFD human-edit study; deterministic extraction and point-in-time issue/receipt capture are required. Source: [AWC Data API](https://aviationweather.gov/data/api/).
3. **TAF groups and amendments — no-go for a broad feature.** Station-specific and structured but lacking standard U.S. forecast temperatures; wind/cloud overlaps C1+B; historical local first availability is unproven. Only event-timing and narrow PROB30/AMD features remain plausible.

MRMS is not declared a useful predictor; it is the next research route worth a separate source-feasibility decision. This task does not create that follow-on.

## Gate verdict

| Gate | Result |
|---|---|
| Correct TAF field interpretation | PASS with correction: no standard U.S. TAF temperature group was found in NOAA’s TAF specification |
| Raw TAF syntax/one-station example | LIMITED PASS: one historical KSEA product was decoded manually from IEM |
| Exact mapping and response coverage for all eight stations | NOT VERIFIED |
| Historical first-public/market-available timestamp | FAIL for retrospective archive; requires prospective local receipts |
| Official historical coverage and retrieval scale | UNRESOLVED (NCEI period/retention documentation conflict; per-order limit; IEM is third-party) |
| Incremental novelty over frozen C1+B | WEAK for generic wind/cloud; unproven for discrete timing/PROB30/AMD |
| Bulk/prospective collector justification | NO-GO |
| Model, Kalshi, or execution value | NOT EVALUATED |

This is a source-feasibility negative result, not proof that every possible TAF-derived event feature has zero predictive value. The auditable decision is to reject the general TAF feature/collector proposal and preserve a narrowly specified event-timing hypothesis only if future archive and causal-receipt evidence changes.

## Artifacts

- reports/research/airport_taf_causal_source_feasibility_v1/RESEARCH_BRIEF.md
- reports/research/airport_taf_causal_source_feasibility_v1/REPORT.md

No code, tests, raw-data downloads, collector, model score, market comparison, trade estimate, or decision-register change was produced.
