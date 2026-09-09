# Source register — source parity / market latency audit v1

Date: 2026-09-09 UTC

## NOAA GFS LAMP/LAV

| Field | Historical path | Live/current path |
|---|---|---|
| Family | `noaa_lamp_lav` | `noaa_lamp_lav` |
| Product | GFS LAMP station alphanumeric guidance | GFS LAMP station alphanumeric guidance |
| Host | `lamp.mdl.nws.noaa.gov` | `nomads.ncep.noaa.gov` |
| URL pattern | `https://lamp.mdl.nws.noaa.gov/lamp/Data/archives/lmp_lavtxt.YYYYMM.HH30z.gz` | `https://nomads.ncep.noaa.gov/pub/data/nccf/com/lmp/prod/lmp.YYYYMMDD/lmp.tHH30z.lavtxt.ascii` |
| Packaging | monthly gzip containing many station/date bulletins for one nominal cycle hour | uncompressed current standard bulletin |
| Scientific record | station LAV guidance, hourly valid-time row, `TMP` | station LAV guidance, hourly valid-time row, `TMP` |
| Canonical stations | 20 | 20 expected / live-smoke verified |
| Historical plan | 2018-07..2026-06, 24 HH30 objects/month | not applicable |
| Availability evidence | archive identity only; original receipt uncertified | local receipt can be measured prospectively |
| Revision evidence | not yet established against live-first payloads | must preserve subsequent versions |

Official/reference URLs already present in project evidence:

- LAMP archive: `https://lamp.mdl.nws.noaa.gov/lamp/Data/archives/`
- NOAA/MDL archived-bulletin documentation:
  `https://vlab.noaa.gov/web/mdl/lamp-archived-bulletins`
- NOAA/MDL LAMP documentation: `https://vlab.noaa.gov/web/mdl/lamp`

Frozen historical source evidence is read from the active LAV collection worktree
at commit `92973ba93e99547b6ec042bdeb07cbff7612f7e5`, without modifying that
worktree.

## Existing forecast controls

The canonical forecast adapter on the audit base contains HRRR, HRRR
supplemental, GFS/GDEX and GEFS operational sources. Each is useful as an
architectural control for cycle/valid-time keys and fail-closed availability
handling. Their configured publication delays are assumptions rather than
historical receipt certification, so none is used to weaken the LAV parity gate.

## MADIS

MADIS is in scope only for a bounded feasibility/parity check. Exact live and
historical product identities, credential availability, QC/revision semantics,
receipt timing and legal/use restrictions are intentionally left `PENDING` here
until the bounded MADIS trace is completed. Credentials must never be printed,
committed, included in command-line logs, hashed into manifests or copied into
reports.

## Kalshi market data

Existing candles, merged minute data and point order-book captures are candidates
for inspection only. No existing market dataset is admitted for the market-lead
gate until it is shown to carry synchronized executable bid/ask, depth when
available, trades, ordering/sequence evidence, receipt time, market status,
contract identity and fee context for the same source-arrival events.

