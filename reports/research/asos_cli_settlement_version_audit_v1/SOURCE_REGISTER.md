# ASOS CLI Settlement-Version Audit v1 — Source Register

| ID | Source | Role | Timing/identity limits |
|---|---|---|---|
| S1 | Captured Kalshi market evidence in `data/external/google_cloud/kalshi-weather-research-noaa-native-20260712/geographic-rich-native-v2/attempts/20260730T072558Z-geo-rich-native-v2-1/results/data/market_candles/geographic_holdout_v2/geographic_holdout_v2_evidence.raw.jsonl`; SHA-256 `0c9e60a1cac83200e91f74fad58fb0c47bca45e80ffc23d9fc23d94919d717ae` | Market event keys, captured rule strings, payout value, `settlement_ts`, and nested record identity | Historical API snapshot retrieved 2026-07-29; `settlement_ts` is the recorded market field, not independently verified exchange decision-time telemetry. Raw data remains outside Git. |
| S2 | `reports/research/intraday_kalshi_settlement_rule_audit_v1/AUDIT_V1.json` and `REPORT.md` | Existing eight-station rule and label audit; 1,152 events, 1,132 values, one KLAX ACIS mismatch | Prior result is exposed development evidence. The report provides one targeted revision timeline only. The market input hash is recorded separately in S1 and inside the JSON artifact. |
| S3 | Kalshi Help Center, [Weather Markets](https://help.kalshi.com/en/articles/13823837-weather-markets) | Current public statement that daily markets use the final NWS CLI and that determination may be delayed when the final high is below a prior preliminary high | Published July 22, 2026; contextual only for earlier historical rules. Must bind each captured contract's own rule version. |
| S4 | NWS Chicago, [Weather Observations and NWS Climate Products FAQ](https://www.weather.gov/lot/weather_observations_faq) | Official description of CLI preliminary/revision status; NCEI final QC; ASOS rolling five-minute average operator and distinctions from archived raw one-minute values | Regional NWS FAQ; general measurement semantics, not station-specific Kalshi payout policy. |
| S5 | NWS, [ASOS Information Reporting](https://www.weather.gov/asos/InformationReporting.html) | DSM contents, daily `[00:00, 23:59]` LST summary window, transmission and memory details | DSM is related source evidence, not a replacement for CLI where the contract names CLI. |
| S6 | Iowa Environmental Mesonet, [NWS Text Archives](https://mesonet2.agron.iastate.edu/nws/text.php), [NWS Text Product Archive dataset notes](https://mesonet3.agron.iastate.edu/info/datasets/), and [`nwstext` API](https://mesonet.agron.iastate.edu/api/1/nwstext/) | Discovery and retrieval of archived raw NWS text products by product ID | IEM states the archive is sourced from NOAAPort, with some historical backfill from NCEI and UW; completeness is not guaranteed. Preserve IEM retrieval metadata and raw hashes; do not represent archive presence/absence as proof of Kalshi receipt. |
| S7 | IEM, [`cli_audit.py` documentation](https://www.mesonet.agron.iastate.edu/json/cli_audit.py?help=) | Discovery of a CLI/DSM/METAR/CF6 chronology for a station-date | IEM's reconstructed event sequence is discovery evidence, not authoritative settlement value. Verify consequential rows against raw product bytes and source IDs. |
| S8 | NCEI, [Local Climatological Data](https://www.ncei.noaa.gov/products/land-based-station/local-climatological-data) | Later certified climate record when an exact airport/station and report period can be bound | NCEI's final data are not necessarily the version used for a historical market payout; keep distinct from CLI-at-settlement. |
| S9 | IEM AFOS `retrieve.py` ZIP archive, with per-member raw bytes and hashes under the external collection directory | Bulk retrieval of target-station CLI histories and separate DSM/CF6 corroboration | ZIP names can repeat for revisions; bind members by content hash, WMO header, correction marker, and archive timestamp. Five non-correction CLI records have WMO/archive timestamp disagreement; inspect the source body and retain the flag. Archive completeness is not guaranteed. DSM centers were corrected under `COLLECTION_PLAN_AMENDMENT_1.md`. |
| S10 | IEM, [NWS Text Archives](https://mesonet2.agron.iastate.edu/nws/text.php) and [CLI ZIP example](https://mesonet.agron.iastate.edu/wx/afos/p.php?e=200907230634&pil=CLIAMW) | Meaning of IEM product identifier timestamp and product timestamp in archive ZIP filenames | The IEM timestamp is UTC, but it remains an archive product identity and may disagree with a product's WMO header. Five frozen records were manually checked against the product-body local issuance line. |
| S11 | IEM [`cli_audit.py` API](https://www.mesonet.agron.iastate.edu/json/cli_audit.py?help=), saved event-specific JSON snapshots in the external collection directory | Correction chronology discovery for KAUS 2026-05-22, KLAX 2026-01-04, KMSY 2026-05-19, and KSEA 2026-04-02 | Raw response SHA-256 values: KAUS `704a4e9357200827db4f8bb0162a61726c6d2b74e2a352fb6c28d9cd42e6c9ac`; KLAX `34317f88a6bb4cc863ddf7902c58de52cfdde03786284774ed9212bd6b033f67`; KMSY `79435c6cbc93171a2a32a0fec4f8e07dc05280c8d42ef46eb51f9b234c7d23bd`; KSEA `ece77dc4328f5343a5b4a197f128cc37279dfb7ea86651d3f289c1fe8a4e6772`. For CCA rows, `utc_valid` matched the base product's valid time and was not used as correction issue time. |
| S12 | Hash-matched NWS public CLI product pages for [KAUS](https://forecast.weather.gov/product.php?format=CI&glossary=1&issuedby=AUS&product=CLI&site=OAX&version=2) and [KMSY](https://forecast.weather.gov/product.php?format=CI&glossary=1&issuedby=MSY&product=CLI&site=CHS&version=7), plus the IEM archived raw [KSEA CCA](https://mesonet.agron.iastate.edu/wx/afos/p.php?bbb=CCA&e=202604031626&pil=CLISEA) | Publicly establishes the WMO CCA transmission date/time for the three correction products whose chronology `utc_valid` contained only base-product time | Each bulletin is matched by product ID and raw member SHA-256 in `CORRECTION_ISSUANCE_EVIDENCE.json`. KMSY's WMO header is five minutes later than its body issuance line/archive ID; both precede settlement. Public availability does not prove Kalshi receipt or version selection. |

| S13 | NWS, [Automated Surface Observing System User's Guide](https://www.weather.gov/media/asos/aum-toc.pdf), March 1998, pp. 18–19 | Primary technical description of one-minute averages, the rolling five-minute average, and minute-updated daily extrema | The guide is an older general ASOS description, not a station-specific software/version record or proof of the exact product/rule consulted by Kalshi; cross-checked against current NWS FAQ and Information Reporting pages. |
| S14 | NCEI, [Data Documentation for Data Set 6406 (DSI-6406): ASOS Surface 1-Minute, Page 2 Data](https://www.ncei.noaa.gov/data/automated-surface-weather-observing-system-one-minute-pg2/doc/asos-1min-pg2_documentation.pdf), November 8, 2022; [NCEI DSI 6406_02 metadata](https://www.ncei.noaa.gov/access/metadata/landing-page/bin/iso?id=gov.noaa.ncdc%3AC00387) | Identifies Page-2 temperature as average 1-minute dry-bulb temperature in degrees F; NCEI metadata names the product as 1-Minute Page 2 | It documents the archive element, not the daily CLI/DSM operator or Kalshi's event-specific source/version/receipt. Project normalization configs bind the field to zero-based columns `[93, 98)`; no Page-2-to-DSM reconstruction is validated here. |

## Technical source findings already verified

- Kalshi's current Help Center says daily temperature markets settle from the
  final NWS Daily Climate Report and may be delayed in rare cases when that
  final high is lower than an earlier preliminary report. It instructs users to
  check individual market rules, so this statement does not retroactively
  replace historical contract terms.
- NWS says CLI products are preliminary and subject to revision, with final
  certified climate data following later quality control. The same FAQ says
  daily ASOS extrema use a rolling five-minute average updated each minute; raw
  one-minute archive maxima and decoded five-minute METAR temperatures are not
  interchangeable with that stored daily operator.
- NCEI's November 2022 DSI-6406 format guide names the Page-2 temperature
  element as average 1-minute dry-bulb temperature (Deg F). The frozen project
  normalizer extracts it from zero-based columns `[93, 98)`. Its identity is
  resolved, but its untransformed maximum is not the CLI/DSM rolling five-minute
  statistic, and no reconstruction has been validated.
- NWS ASOS guidance distinguishes the daily summary (DSM) from the midnight
  LST METAR temperature group and notes they can occasionally differ because
  their windows/transmission times differ.
- IEM's CLI audit endpoint exposes chronology for METAR, DSM, CLI, and CF6
  values, but the audit's output is a derived view. Raw source product identity
  and bytes must be retained for conclusions.
- IEM documents its product identifier timestamp as UTC and describes the ZIP
  filename timestamp as the product timestamp. Five non-correction CLI records
  disagree with their WMO header transmission time; in each, the report-body
  local issuance line converts to the IEM timestamp to the minute. These remain
  visible QA anomalies. For KPHX 2026-06-20, two distinct products share an IEM
  timestamp, but a later CLI before the recorded settlement resolves the
  latest-at-settlement value.
- The four saved `cli_audit.py` chronology snapshots do not establish the CCA
  transmission date. Their `utc_valid` field refers to the base product's
  valid time in these cases. Follow-up hash-bound public product headers now
  resolve the KAUS, KMSY, and KSEA issue times; the KLAX correction uses the
  separate hash-bound receipt timeline. None establishes Kalshi receipt.
- NCEI states that only PDF summaries of LCD data can be certified. No
  exact-station certified PDF was in the frozen inputs, so no machine-readable
  LCD download was represented as a certified record.
- Live one-date IEM CLI audit responses exposed `CLIAUS`/KEWX and
  `CLIDEN`/KBOU for the two stations whose captured market rule text did not
  provide those links. These mappings are discovery evidence; target ZIP
  members must still pass raw WMO/PIL and report-location checks.
