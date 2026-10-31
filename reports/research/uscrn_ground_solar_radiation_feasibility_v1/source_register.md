# Source register

## Station inventory

- Official NCEI station-listing page: <https://www.ncei.noaa.gov/access/crn/station-listing>
- Request start/end UTC: 2026-10-31T05:30:38.374Z / 2026-10-31T05:30:38.841Z
- HTTP status: 200
- Payload size: 88,075 bytes
- Payload SHA-256: `a34e22a2356200602d9a1e67b0a160456d46b860d13610789e5da64b2b271f71`
- ETag and Last-Modified: absent
- Parsed: 144 active `CRN` station rows; regional `USRCRN` sites excluded.
- The raw HTML is preserved locally under ignored `data/raw/`; the compact
  receipt and nearest-station table are committed.

## Measurement and availability documentation

- NOAA NCEI, [USCRN Data](https://www.ncei.noaa.gov/access/crn/data.html):
  describes current observations as near-real-time raw data from USCRN stations
  and separately lists quality-controlled 5-minute product data.
- NOAA NCEI, [USCRN Measurements](https://www.ncei.noaa.gov/access/crn/measurements.html):
  describes the global solar-radiation pyranometer and five-minute averaging.
- NOAA NCEI, [Current Observations](https://www.ncei.noaa.gov/access/crn/current-observations):
  current display page. No observation values were downloaded by this task.
- These docs do not prove the first-public or end-to-end receipt time for any
  particular radiation record. Causal availability remains unverified.

## Frozen market coordinates

- File: `configs/geographic_rich_native_transfer_v1.json`
- SHA-256: `3eb7638563f288fc6f593ba727b7400cb0e70abc8916ee0c58fe96154758073c`
- Markets: KATL, KAUS, KBOS, KDEN, KLAX, KMSY, KPHX, and KSEA.
- Distances were computed from the file's frozen station coordinates to the
  nearest active CRN station coordinates in the captured NCEI inventory.

## Access limits

No credentials, paid service, bulk archive, USCRN observation record, weather
label, forecast, Kalshi price, candidate score, or trading result was accessed.
