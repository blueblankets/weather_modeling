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
| S9 | IEM AFOS `retrieve.py` ZIP archive, with per-member raw bytes and hashes under the external collection directory | Bulk retrieval of target-station CLI histories and separate DSM/CF6 corroboration | ZIP names can repeat for revisions; bind members by content hash, WMO header, correction marker, and archive timestamp. Archive completeness is not guaranteed. DSM centers were corrected under `COLLECTION_PLAN_AMENDMENT_1.md`. |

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
- NWS ASOS guidance distinguishes the daily summary (DSM) from the midnight
  LST METAR temperature group and notes they can occasionally differ because
  their windows/transmission times differ.
- IEM's CLI audit endpoint exposes chronology for METAR, DSM, CLI, and CF6
  values, but the audit's output is a derived view. Raw source product identity
  and bytes must be retained for conclusions.
- Live one-date IEM CLI audit responses exposed `CLIAUS`/KEWX and
  `CLIDEN`/KBOU for the two stations whose captured market rule text did not
  provide those links. These mappings are discovery evidence; target ZIP
  members must still pass raw WMO/PIL and report-location checks.
