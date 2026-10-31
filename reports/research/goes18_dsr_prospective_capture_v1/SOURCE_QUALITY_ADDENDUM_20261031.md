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

The PUG defines DQF=0 as good quality and DQF=1 as degraded or invalid, and it
defines raw DSR 65535 as fill. It does not explain the observed DQF=0 plus fill
combination outside the daytime production range. A DQF-only coverage fraction
would therefore overstate usable radiation coverage in these receipts.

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
