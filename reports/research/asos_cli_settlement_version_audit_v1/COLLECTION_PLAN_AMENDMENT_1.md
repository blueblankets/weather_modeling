# Collection plan amendment 1 — DSM archive centers

- **Parent plan:** `COLLECTION_PLAN.json`, initially committed in `350a71f`.
- **Amended:** 2026-10-29 02:48 UTC.
- **Reason:** the first full archive pass reused each CLI WFO code as the AFOS
  `center` for DSM. One IEM `cli_audit.py` high-event sample per station showed
  that the actual CDUS27 DSM product links use separate climate-center IDs.
  Seven resulting DSM ZIPs were empty; the eighth (`DSMDEN`, center `KBOU`)
  contained a different `CXUS45 KBOU` product stream. This was a mapping issue,
  not evidence that those stations lack DSM observations.

## Corrected DSM product center map

| Station | Sample event date | Product family observed in IEM chronology | Center used for corrected retrieval |
|---|---|---|---|
| KATL | 2026-02-04 | `CDUS27-DSMATL` | `KZTL` |
| KAUS | 2026-04-01 | `CDUS27-DSMAUS` | `KZHU` |
| KBOS | 2026-02-05 | `CDUS27-DSMBOS` | `KZBW` |
| KDEN | 2026-01-13 | `CDUS27-DSMDEN` | `KZDV` |
| KLAX | 2026-01-04 | `CDUS27-DSMLAX` | `KZLA` |
| KMSY | 2026-04-01 | `CDUS27-DSMMSY` | `KZHU` |
| KPHX | 2026-02-04 | `CDUS27-DSMPHX` | `KZAB` |
| KSEA | 2026-01-14 | `CDUS27-DSMSEA` | `KZSE` |

The mapping comes from the center encoded in the IEM chronology links, not from
the neighboring CLI/CF6 WFO. The chronology is discovery evidence. The amended
bulk request must still be checked against each raw product WMO header, PIL,
event date, and airport/station identity.

A bounded KLAX query using `center=KZLA` for January 4–7 returned 9 DSM
members. Those raw DSM member bodies contain the station token and `DD/MM`
report date but no WMO header or PIL. The collector therefore does not invent
an exact product ID: it preserves archive timestamp, request center, requested
PIL, station/date parsed from the body, and raw member SHA-256 as a unique
source-member key. The exact `CDUS27` product ID remains linked through the
chronology API until the archive representation provides it.

## Treatment of the first retrieval

Keep the first eight DSM ZIPs and their ledger records. The seven empty ZIPs
are valid source responses to the original request and remain evidence of the
mapping mistake. Preserve the 1,084-member `KDEN / DSM / KBOU` ZIP as a separate
product stream; do not combine its values with the corrected `KZDV` DSM history
or substitute it for the CLI. The collector now binds resume/skip decisions to
the complete request URL, archives an old request as `.superseded.*` when the
center changes, and records the new source request separately.

The event population, comparison, date range, byte cap, and prohibition on
model scoring or trading claims are unchanged.
