# Source-quality addendum — nighttime fill with DQF=0

**Recorded:** 2026-10-31, after the first accepted prospective receipt and
before any model or market scoring.

The first two accepted GOES-18 DSR scans (04:10–04:29 UTC on October 31) had
DQF=0 at all 400 station-window pixels, while all 400 raw DSR values were the
declared fill value. These scan times are nighttime at all eight U.S. target
stations. NOAA's current Product Definition and User's Guide specifies DSR
production only through solar zenith angle (SZA) 90 degrees, with its good-
quality condition at SZA ≤70 degrees. That makes fill during these scans
consistent with the documented daylight coverage boundary; it is not evidence
of a daytime product failure. The scan audit did not extract per-pixel SZA, so
this is a scan-time/station-geography interpretation.

Using the eight frozen station-center coordinates in the panel configurations,
approximate solar zenith angles at the four scan midpoints were:

| Station | 04:15:06.4 UTC | 04:25:06.4 UTC | 04:35:06.4 UTC | 04:45:06.4 UTC |
|---|---:|---:|---:|---:|
| KATL | 155.072° | 156.372° | 157.519° | 158.487° |
| KAUS | 148.000° | 149.949° | 151.847° | 153.682° |
| KBOS | 151.262° | 151.388° | 151.351° | 151.151° |
| KDEN | 138.538° | 140.204° | 141.822° | 143.384° |
| KLAX | 130.156° | 132.186° | 134.202° | 136.199° |
| KMSY | 153.709° | 155.481° | 157.158° | 158.718° |
| KPHX | 135.453° | 137.456° | 139.438° | 141.392° |
| KSEA | 123.859° | 125.459° | 127.036° | 128.587° |

The estimate uses the standard equation-of-time and solar-declination
approximation: `gamma = 2π/365 × (day_of_year − 1 + (UTC_hour − 12)/24)`;
equation of time is `229.18 × (0.000075 + 0.001868 cos(gamma) − 0.032077
sin(gamma) − 0.014615 cos(2 gamma) − 0.040849 sin(2 gamma))` minutes;
declination is `0.006918 − 0.399912 cos(gamma) + 0.070257 sin(gamma) −
0.006758 cos(2 gamma) + 0.000907 sin(2 gamma) − 0.002697 cos(3 gamma) +
0.00148 sin(3 gamma)` radians. True solar time is UTC minutes plus equation
of time plus four minutes per east longitude degree; hour angle is true solar
time / 4 − 180 degrees. Zenith follows `cos(SZA) = sin(latitude) sin(declination)
+ cos(latitude) cos(declination) cos(hour_angle)`. The calculation is at the
station reference point, not each product pixel. All eight centers are at
least 33.859 degrees beyond the 90-degree production limit across all four
scan midpoints.

### Prospective daylight watch windows

Using the same approximation and frozen station centers, the estimated UTC
windows for the SZA=90° production boundary and SZA=70° good-quality condition
are below for the first and last full daylight dates in this capture
(2026-10-31 and 2026-11-12). Times between those dates shift gradually. A
sunset shown after 00:00 UTC falls on the next UTC date.

| Station | SZA ≤90°, Oct 31 | SZA ≤90°, Nov 12 | SZA ≤70°, Oct 31 | SZA ≤70°, Nov 12 |
|---|---|---|---|---|
| KATL | 11:59–22:43Z | 12:10–22:33Z | 13:45–20:56Z | 14:01–20:42Z |
| KAUS | 12:47–23:40Z | 12:57–23:32Z | 14:28–22:00Z | 14:42–21:47Z |
| KBOS | 11:19–21:35Z | 11:35–21:21Z | 13:26–19:28Z | 13:51–19:05Z |
| KDEN | 13:29–23:54Z | 13:44–23:41Z | 15:29–21:54Z | 15:51–21:34Z |
| KLAX | 14:15–00:58Z (+1d) | 14:27–00:48Z (+1d) | 16:02–23:11Z | 16:18–22:56Z |
| KMSY | 12:17–23:11Z | 12:27–23:03Z | 13:58–21:31Z | 14:11–21:18Z |
| KPHX | 13:49–00:33Z (+1d) | 14:00–00:24Z (+1d) | 15:35–22:47Z | 15:51–22:33Z |
| KSEA | 14:55–00:49Z (+1d) | 15:14–00:32Z (+1d) | 17:22–22:23Z | 17:58–21:48Z |

These are solar-geometry watch windows at station centers, not predictions of
object publication, pixel-level DQF or usable-flux coverage. Around the SZA=90°
boundary, confirm actual 5×5 pixel values and flags in accepted receipts;
prioritize the SZA≤70° interval when checking the PUG's specified good-quality
condition. The NOAA solar-position source and calculation are cited below.

The PUG defines DQF=0 as good quality and DQF=1 as degraded or invalid, and it
defines raw DSR 65535 as fill. It does not explain the observed DQF=0 plus fill
combination outside the daytime production range. A DQF-only coverage fraction
would therefore overstate usable radiation coverage in these receipts.

The older Enterprise DSR ATBD v5 describes an internal overall retrieval flag
as bad when solar or local zenith exceeds 70 degrees. The same ATBD cautions
that science-code outputs do not necessarily match GOES-R Ground Segment files
and directs users to the current PUG for operational file content. This older
flag description therefore does not resolve the DQF=0 plus fill combination in
the accepted operational receipts; retain it as an open source-quality issue.

The fourth accepted receipt (scan 04:40:21–04:49:51.8 UTC; receipt SHA-256
`f2939e5e4fe93be49eb719073edec2d71d08ddd258ecc3799b8fd058fdb894bf`) confirms
that the operational arrays have distinct encodings: DSR is `uint16` with
`_FillValue=65535`, while DQF is `uint8` with `_FillValue=255`, `flag_values`
0/1 and meanings `good_quality_qf` / `degraded_quality_or_invalid_qf`. Every
station window in that receipt has DQF=0 and raw DSR=65535. The DSR metadata
names `retrieval_solar_zenith_angle` and `quantitative_solar_zenith_angle` as
coordinates, but their per-pixel values were not fetched. File-level
`percent_good_quality_qf` (39.557%) and
`percent_degraded_quality_or_invalid_qf` (0.604%) are global attributes and do
not describe these airport windows. The different field fill encodings rule
out a shared-fill-code parsing mistake but do not explain why DQF is zero for
these filled DSR pixels.

For source coverage reporting, preserve and report these separately:

- the raw DQF=0 fraction;
- the usable-flux fraction, requiring DQF=0, a nonfill raw DSR value and a
  finite decoded value.

This follows the existing registration's rule that invalid values must not be
treated as good. It changes no model hypothesis, forecast feature, scoring
gate or trading criterion. Keep the recorded DQF, raw fill state and
solar-angle applicability separate; only a daylight receipt can establish
useful flux coverage. These two overnight scans are not a daylight or seasonal
quality estimate.

Source: [GOES-R ABI Level 2+ Product Definition and User's Guide, Volume 5,
version 3.0](https://www.ospo.noaa.gov/resources/documents/PUG/GS%20Series%20416-R-PUG-L2%20Plus-0349%20Vol%205%20v3.0%20final.pdf),
effective September 11, 2025, sections 5.26.1, 5.26.4 and 5.26.6.
The solar-position approximation follows [NOAA GML, General Solar Position
Calculations](https://gml.noaa.gov/grad/solcalc/solareqns.PDF).
