# ASOS Daily-High Measurement Operator Audit V1

**Audit ID:** `asos_daily_high_operator_audit_v1`\
**Evidence checked:** 2026-10-28\
**Decision:** `OPERATOR_DOCUMENTED; MARKET_LABEL_BINDING_OPEN`

## Scope

This audit uses official NWS and NCEI public documentation to clarify the
measurement process behind an ASOS daily climate high. It does not certify a
station-specific reconstruction, a final CLI revision, or equivalence with a
Kalshi payout. The KLAX payout/revision example is from the separate
`intraday_kalshi_settlement_rule_audit_v1` report.

## Finding

NWS documentation describes the ASOS daily temperature high as the maximum of
its minute-updated rolling five-minute average temperature values during the
calendar day. The sensor samples approximately every 10 seconds; readings are
averaged and stored internally once per minute in whole degrees Fahrenheit;
the rolling five-minute average is then refreshed each minute and is used for
the daily high/low.

The climate day is 00:00 through 23:59 Local Standard Time (LST). ASOS DSMs
carry this daily maximum and are normally transmitted early the following day.
The DSM completes a Preliminary Local Climatic Data record used to generate
the CLI. NWS climate products can receive quality control and correction.

This resolves the general ASOS measurement-operator description, but not the
exact public-data reconstruction or payout label:

- Raw one-minute archive values are not the same as the rolling five-minute
  averages used for the daily maximum.
- Five-minute METAR temperatures are converted to Celsius and rounded before
  transmission, so converting them back to Fahrenheit does not recover the
  internal value.
- The midnight-LST hourly METAR's `4s` daily-extrema remark may differ from the
  later DSM because the midnight report can be transmitted before 23:59 LST.
- NCEI's Page 2 dataset includes one-minute temperature observations, but its
  public lineage describes archival processing within about one day and
  occasional later additions. It does not establish first-ingest timestamps
  or prove that an archive query reproduces the inputs available to a live
  decision process.
- NWS quality control may remove or correct bad data before CLI dissemination.
  The eight series do not all expose the same captured revision wording, and
  the KLAX example shows a payout matching a 63°F overnight CLI before a later
  correction to 62°F.

## Consequence

Do not treat a raw one-minute maximum, decoded rounded five-minute METAR, or
midnight `4s` remark as an exact substitute for the ASOS daily CLI high. Do not
certify a hard lower bound from those inputs until station-specific completeness,
the rolling-average calculation, QC treatment, and permitted revisions are
bound to the actual settlement source. Keep the frozen Kalshi payout/result as
the market target and the revision-pinned CLI as a separate weather target.

The useful next step is a bounded station-by-station parity audit comparing
NCEI Page 2 records, the reconstructed rolling-five-minute extrema, available
DSM/CLI versions, and captured market payouts. This remains descriptive unless
the observation source's decision-time availability is independently proved.

## Official sources

All sources below were checked on 2026-10-28. They are live public pages and
were not frozen as source-byte artifacts for this report.

1. NWS Chicago, [Weather Observations and NWS Climate Products FAQ](https://www.weather.gov/lot/weather_observations_faq), especially “How are temperature observations taken by ASOS stations?” and the daily-high comparisons with one-minute and five-minute observations. Describes the 10-second sensor samples, one-minute stored temperatures, minute-updated rolling five-minute averages, and why raw/rounded observations can differ from the CLI high.
2. NWS Los Angeles/Oxnard, [How is Temperature Reported at Airports (like LAX)?](https://www.weather.gov/lox/asostemperature). Station-specific confirmation that LAX ASOS stores rolling five-minute averages and daily extrema, with the prior day's values sent around 1 a.m. and used in the CLI.
3. NWS, [ASOS Information Reporting](https://www.weather.gov/asos/InformationReporting.html). Defines DSM climate-day validity as 00:00–23:59 LST, following-morning transmission, DSM role in completing the preliminary climate record, and retention timing.
4. NWS, [ASOS User's Manual](https://www.weather.gov/media/asos/aum-toc.pdf), temperature section 3.1.2 and daily/monthly summaries section 5.6. Describes the once-per-minute rolling-five-minute extrema and the possible difference between midnight `4s` remarks and the later DSM.
5. NWS Boston, [Product Descriptions](https://www.weather.gov/box/product_descriptions), Daily Climatological Report (CLI). Describes mandatory CLI timing against the prior day's midnight-to-midnight LST data and optional additional issues.
6. NCEI, [1-Minute Page 2 ASOS dataset metadata](https://www.ncei.noaa.gov/access/metadata/landing-page/bin/iso?id=gov.noaa.ncdc%3AC00387). Identifies one-minute temperature observations and states that NCEI acquires/processes the data within one day, with some previous-month additions during days one to three or later when delayed.
7. NCEI, [ASOS/AWOS data overview](https://www.ncei.noaa.gov/products/land-based-station/automated-surface-weather-observing-systems). Lists Page 1, Page 2, five-minute data, and daily/monthly summaries as distinct products.

## Limitations

- The NWS Chicago FAQ is general ASOS operator guidance; the LAX page is
  station-specific only for KLAX. This report does not infer exact station
  processing or CLI revisions for the other seven settlement stations.
- The one KLAX mismatch is not a rate estimate for post-settlement corrections.
- No archived Page 2 sample, rolling-average reconstruction, QC audit, or
  station-by-station payout comparison was performed here.
- No model score, market edge, or trading result is claimed.
