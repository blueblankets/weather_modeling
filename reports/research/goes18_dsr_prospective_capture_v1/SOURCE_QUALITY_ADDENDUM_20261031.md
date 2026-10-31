# Source-quality addendum — DQF=0 with DSR fill

**Recorded:** 2026-10-31, after the first accepted prospective receipt and
before any model or market scoring.

The first accepted GOES-18 DSR scan had DQF=0 at all 200 station-window pixels,
while all 200 raw DSR values were the declared fill value. A DQF-only coverage
fraction would therefore overstate usable radiation coverage.

For source coverage reporting, preserve and report these separately:

- the raw DQF=0 fraction;
- the usable-flux fraction, requiring DQF=0, a nonfill raw DSR value and a
  finite decoded value.

This follows the existing registration's rule that invalid values must not be
treated as good. It changes no model hypothesis, forecast feature, scoring
gate or trading criterion. The observation is one overnight scan and is not a
daylight or seasonal quality estimate.
