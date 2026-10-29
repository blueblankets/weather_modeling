# ASOS CLI archive collector — bounded live-source smoke

The collection plan was frozen at `2026-10-29T02:40:09Z` before any full
archive pull. It covers the preregistered 1,152 events, requests one ZIP at a
time, caps cumulative archive bytes at 100 MiB, and writes raw data outside
Git. Its station/PIL/WFO map is in `COLLECTION_PLAN.json`.

## Live request

- Source: IEM AFOS archive, `pil=CLILAX`, `center=KLOX`, `fmt=zip`,
  `limit=9999`.
- Range: `[2026-01-04T00:00:00Z, 2026-01-07T00:00:00Z)`.
- Retrieval: `2026-10-29T02:43:01Z`.
- ZIP: 32,264 bytes, 7 members, 6 distinct member names; SHA-256
  `75bab5c16862123fd006a60d9f21765411db849ecdad8807c3def38cf60965d1`.
- The source ZIP includes the same filename twice for the original and CCA
  corrected CLILAX product. The collector reads by ZIP member entry and
  distinguishes them by WMO header and correction marker.
- The ZIP container hash varied across repeated retrievals; member-level raw
  hashes were stable and matched the earlier frozen KLAX receipt. Preserve
  both archive and member hashes; use raw member hashes for product identity.

## Reproduced target versions

| Candidate product ID | WMO header | Event date | CLI high | Issue time | Raw member SHA-256 |
|---|---|---|---:|---|---|
| `202601050242-KLOX-CDUS46-CLILAX` | `CDUS46 KLOX 050242` | 2026-01-04 | 62°F | 2026-01-05 02:42Z | `bf0b5a24c9f3c64ded1dfabdcafbe8c57db697b9bfb12187644c535c477f6720` |
| `202601050929-KLOX-CDUS46-CLILAX` | `CDUS46 KLOX 050929` | 2026-01-04 | 63°F | 2026-01-05 09:29Z | `e357533b1773ad08db1077a8f4b6723595f8553484d457f8a9ad66427471a724` |
| `202601050929-KLOX-CDUS46-CLILAX-CCA` | `CDUS46 KLOX 062142 CCA` | 2026-01-04 | 62°F | 2026-01-06 21:42Z | `9b1cd1a4c7a13b77d11b6adf21fb402acd37ab92567cb5998af53b3adf5703fc` |

All three member hashes and values reproduce the pre-existing KLAX timeline.
The CCA issue timestamp in the table is from the previously frozen KLAX
timeline. This collector does **not** promote its month/year inference from the
WMO day/time to an exact timestamp; it records that separately as an inferred
candidate. Other correction records remain unresolved pending a station-date
chronology cross-check. No product issue time is evidence of Kalshi receipt.

This smoke validates the collector's real ZIP handling and KLAX parser path;
it does not establish archive completeness for other stations or dates. No
weather-model score or market-edge calculation was run.
