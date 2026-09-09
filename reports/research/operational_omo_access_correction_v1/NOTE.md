# Operational OMO Access Correction

Date: 2026-09-09

## Corrected conclusion

Do **not** state that one-minute ASOS observations are unavailable in real
time. They are not normally exposed on the standard public NWS time-series
page, but specialized operational access exists. Wethr currently displays a
one-minute KLAX stream and says that its real-time high/low state already uses
One-Minute Observations (OMO). Wethr separately says that raw OMO is not yet
available through its REST Observations API.

The user-provided KLAX screenshot showed consecutive 09:54-09:57 one-minute
rows and locked 09:58-10:00 rows with a countdown of roughly three minutes.
Treat that countdown as evidence of Wethr's free-display withholding policy,
not as a measurement of upstream FAA/ASOS latency. Paid visibility, upstream
receipt time, parsing time, and browser-display time remain distinct clocks.

This correction also means that the project's current
`observation time + 15 minutes` rule is neither certified nor automatically
evidence of leakage. It
may be materially later than information available to specialized traders.
Conversely, assigning an earlier time without receipts could create leakage.
The rule must remain explicitly assumed until the live and historical products
are compared.

## Evidence and limits

1. Wethr API documentation:
   <https://www.wethr.net/edu/api-docs>
   - Wethr says raw OMO is not currently returned by its Observations REST API.
   - It also says Wethr High/Low already incorporates OMO and updates in real
     time when OMO changes the calculated extreme.
   - This documents Wethr behavior, not the identity of every upstream byte or
     the historical first-arrival time.
2. Wethr market-bot guide:
   <https://wethr.net/edu/market-bots>
   - Wethr describes automated access to near-real-time OMO through ASOS
     telephone systems traditionally used by pilots.
   - It warns that such access may reveal an extreme before ordinary public
     reports and says the temperature is typically supplied in Celsius.
3. Wethr data policy:
   <https://www.wethr.net/data-disclaimer>
   - Wethr lists FAA ASOS among its sources. The policy is source attribution,
     not a field-level lineage or latency certificate.
4. NWS ASOS User's Guide:
   <https://www.weather.gov/media/asos/aum-toc.pdf>
   - ASOS updates the OMO once each minute after internal diagnostics and
     quality control. This establishes the product's existence and cadence,
     not universal public-web availability.
5. NOAA MADIS OMO documentation:
   <https://madis.ncep.noaa.gov/madis_OMO.shtml>
   - MADIS documents operational OMO ingestion and later recovery processing.
     Therefore a later archive can contain data that were not present in the
     first live delivery, and archive completeness cannot certify first
     availability by itself.

The displayed `93.2 F` in the supplied example is exactly `34 C`. That is
consistent with Wethr's warning that an OMO access path can transmit whole
Celsius. Do not infer that the displayed value is the ASOS internal
highest-precision Fahrenheit climate state. Preserve the transmitted value,
units, source type, and uncertainty interval rather than inventing precision.

## Unresolved parity question

The NCEI Page-2 history used by the project may describe the same underlying
one-minute ASOS process, but that is not yet proven for trading use. Before it
can support a causal historical market backtest, establish separately:

- timestamp parity: observation/valid time and settlement-day assignment;
- value parity: transmitted Celsius/Fahrenheit representation, rolling-average
  operator, precision, and quality flags;
- coverage parity: missing minutes, duplicates, station outages, and recovery
  insertions;
- revision parity: whether later Page-2 values can differ from what arrived
  live;
- availability parity: first receipt time in each tradable operational feed;
- access parity: what a subscribed Wethr user, MADIS credential holder, direct
  FAA/ASOS caller, and ordinary public-page user could see at that moment.

These are separate verdicts. Scientific value parity does not certify
historical arrival time, and a viable live feed does not prove that a later
archive is an exact as-of reconstruction.

## Required prospective validation

Run a station-stratified receipt study, beginning with KLAX and including the
other settlement stations. Capture the same observation concurrently from:

1. Wethr's visible OMO interface (and paid visibility if authorized);
2. MADIS OMO/HF-METAR using the user's credentials;
3. ordinary NWS/METAR/SPECI and five-minute feeds; and
4. the later NCEI Page-2 archive when it becomes available.

For every record preserve station, raw payload, source observation time,
upstream issue time if supplied, local receipt time from a synchronized clock,
first-visible time, retrieval URL/feed identity, parser version, units,
temperature representation, correction/recovery status, and content hash.

Compute latency distributions by station, source, report type, minute within
the hour, and outage/recovery regime. Compare values and missingness against
the later archive. A market event study must then align those first receipts to
Kalshi order-book sequence timestamps; candle timestamps or browser display
times are not sufficient.

## Admission rule

Until this study passes:

- keep existing Page-2 features available for explicitly assumption-conditioned
  weather research;
- do not call the `+15 minute` policy certified, conservative, or leaked;
- do not use Page-2 timing to claim an executable historical Kalshi edge;
- do not discard OMO as operationally inaccessible; and
- fail closed if an experiment requires exact market-relative availability.

Promote a source only when its exact live-access product and historical product
pass value/coverage/revision parity and its availability rule is supported by
receipt evidence. When historical first receipts cannot be recovered, report a
latency interval and sensitivity analysis rather than a false point timestamp.
