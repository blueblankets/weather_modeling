# USCRN ground solar-radiation feasibility

**Board task:** #36  
**Experiment ID:** `uscrn_ground_solar_radiation_feasibility_v1`  
**Owner:** Serev Kest  
**Branch:** `codex/uscrn-ground-solar-radiation-feasibility-v1`  
**Result commit:** see the shared board's task #36 record

## Finding

USCRN offers a distinct physical measurement: NOAA describes a pyranometer
measurement of global solar radiation every five minutes, and labels its
current-observations page as near-real-time raw observations. This could in
principle check realized surface cloud attenuation independently of
satellite-derived Enterprise DSR. The network does not cover the frozen market
airports closely enough for the preregistered broad-network screen.

The official NCEI station inventory contained 144 active USCRN stations in the
parsed table. Mapping their coordinates to the eight frozen airport
coordinates found only **1/8 within 50 km** and **4/8 within 100 km**. The nearest
site was 19.172 km from KBOS; three others fell between 50 and 100 km (KAUS,
KDEN, KATL). The nearest sites for KLAX, KMSY, KPHX, and KSEA were 113–154 km
away. Exact per-market distances and station identities are in
`station_coverage.csv`.

This fails the preregistered continuation gate of at least four markets with a
site within 50 km. I stopped before requesting any near-real-time observation
or historical data. The data page's “near real-time” description is not a
measured publication/receipt-latency guarantee; this experiment establishes no
causal availability at a market decision.

## Research interpretation

- **New information considered:** surface pyranometer radiation, independent
  of the GOES Enterprise DSR retrieval.
- **Coverage:** only one airport is within 50 km, and even that does not prove
  airport representativeness. A broad eight-market feature is not justified.
- **Baseline/candidate:** none. No forecast, label, market price, probability,
  or model score was accessed or produced.
- **Economic relevance:** unestablished. The source feasibility result gives no
  reason to expect a measurable Kalshi improvement at the current market
  coverage.
- **Verdict:** reject USCRN pyranometer radiation as a broad C1+B feature for
  this frozen eight-market set. Do not continue to live-observation capture or
  scoring under this registration.

The inventory response was 88,075 bytes (SHA-256
`a34e22a2356200602d9a1e67b0a160456d46b860d13610789e5da64b2b271f71`), well
below the 10 MiB cap. It returned HTTP 200 without ETag or Last-Modified
headers; the local request interval and payload hash are recorded in
`station_inventory_receipt.json`. The raw HTML remains outside Git.

## Reproducibility and scope

- Frozen target coordinates: `configs/geographic_rich_native_transfer_v1.json`,
  SHA-256 `3eb7638563f288fc6f593ba727b7400cb0e70abc8916ee0c58fe96154758073c`.
- Official inventory: `https://www.ncei.noaa.gov/access/crn/station-listing`.
- Coverage method: nearest active `CRN` station by great-circle distance using
  Earth radius 6,371.0088 km. `USRCRN` regional stations were excluded because
  the registered measurement source is the national USCRN network.
- Reader: `scripts/research/audit_uscrn_ground_solar_radiation_v1.py`.
- No tests were run; this was a bounded metadata feasibility screen, not a
  software release or model evaluation.
- No canonical model or market decision changed. The detailed source list is
  in `source_register.md`.
