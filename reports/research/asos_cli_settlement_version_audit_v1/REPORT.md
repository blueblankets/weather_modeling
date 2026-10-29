# ASOS CLI Settlement-Version Audit v1

- Experiment: `asos_cli_settlement_version_audit_v1`
- Board task: #12 (preregistered owner: Researcher 2)
- Branch: `codex/asos-cli-version-audit-v1`
- Scope: historical source/version reconciliation only; no weather-model score,
  market-edge estimate, trade simulation, or promotion claim
- Verdict: **PARTIAL / NO-GO — label source/version pathway is not fully bound**

## Finding

Among 1,132 captured payouts, the first non-preliminary full-day CLI in the
archive agrees with 1,131. The only mismatch is KMSY on 2026-05-19: the
full-day CLI is 87°F and the captured payout is 88°F. A same-key CCA product
reports 88°F. Its WMO transmission header places it before the recorded payout
settlement, resolving the chronology question for this event.

After binding the three previously unresolved CCA headers to hash-matched NWS
products, the latest eligible CLI can be ordered for all 1,132 payout-bearing
events. It agrees with all 1,132 captured payouts. This remains a comparison
against the recorded `settlement_ts` field and public archive products; it does
not establish Kalshi's private receipt or the exact version consulted.

Four CCA products occur in the event population: two were issued before or at
the recorded settlement and two after it. The KLAX correction was issued after
settlement and changed 63°F to 62°F. The KMSY correction changed 87°F to 88°F
before settlement. The KAUS correction reports 88°F before settlement; the
KSEA correction reports 54°F after settlement. Do not replace any captured
payout with a later archived value.

## Frozen scope and inputs

The audit retained all 1,152 station-date events across KATL, KAUS, KBOS, KDEN,
KLAX, KMSY, KPHX, and KSEA through 2026-06-30. It joined 6,912 market records
to the event set. There are 1,132 captured expiration payouts and 20 missing
payouts (10 KDEN, 10 KLAX); missing values were not imputed. CLI archive
coverage exists for all 1,152 target event dates.

The market evidence SHA-256 is
`0c9e60a1cac83200e91f74fad58fb0c47bca45e80ffc23d9fc23d94919d717ae`; its
manifest SHA-256 is `65d49c2823cd1184d9c2b11e46a8a99b294736699cd587811733f83c617db59b`.
The frozen collection-plan SHA-256 is
`bbceb582b3cf2325be3a4395903ab610ce0b79a85af0e2cb0edfc94b0df4162d`; the
external collection-manifest SHA-256 is
`5d9c8e7b6e1b568dd1bf5c7e0e77d08056b928eb2d7caf9a2780ccffbcaadeed`.
The collection contains 24 ZIP archives, 17,033 members, and 41,652,579 bytes:
2,517 CF6, 6,454 CLI, and 8,062 DSM members. Archive CRCs, archive hashes,
member counts, and all raw member hashes match the external manifest. The
archives remain outside Git.

## Event-level results

| Station | Events | Payouts | First full-day CLI matches | Latest exact-time matches | Latest time unresolved | Captured rule names CLI / says latest |
|---|---:|---:|---:|---:|---:|---|
| KATL | 147 | 147 | 147 | 147 | 0 | Yes / Yes |
| KAUS | 91 | 91 | 91 | 91 | 0 | No / No |
| KBOS | 146 | 146 | 146 | 146 | 0 | Yes / Yes |
| KDEN | 181 | 171 | 171 | 171 | 0 | No / No |
| KLAX | 181 | 171 | 171 | 171 | 0 | No / No |
| KMSY | 91 | 91 | 90 | 91 | 0 | Yes / Yes |
| KPHX | 147 | 147 | 147 | 147 | 0 | Yes / Yes |
| KSEA | 168 | 168 | 168 | 168 | 0 | Yes / Yes |

The 20 missing payouts are excluded only from agreement denominators, not from
the event population. Captured rule text at KAUS, KDEN, and KLAX does not
explicitly bind an exact CLI product code and a latest-revision instruction.
The remaining five station rules name a CLI code and include a latest-version
instruction; this does not independently establish which product Kalshi
received or consulted.

### KMSY 2026-05-19

| Evidence | UTC timestamp | High |
|---|---|---:|
| Preliminary CLI | 2026-05-19 21:50 | 88°F |
| First full-day CLI, WMO `CDUS44 KLIX 200733` | 2026-05-20 07:33 | 87°F |
| CCA, WMO `CDUS44 KLIX 200738 CCA` | 2026-05-20 07:38 | 88°F |
| Captured payout | Settlement field: 2026-05-21 19:31:05Z | 88°F |

The CCA was issued before the captured payout. Its WMO header gives 07:38Z;
the body-local issuance line and IEM archive identifier give 07:33Z, a
five-minute discrepancy. Both times precede the recorded settlement by more
than a day, so the as-of classification is unchanged. The CLI audit chronology
also exposes `utc_valid` as 07:33Z, which is the base product's valid time and
is not used as the correction transmission time.

### KLAX 2026-01-04

The full-day CLI issued 2026-01-05 09:29Z reported 63°F, matching the captured
payout; recorded `settlement_ts` is 2026-01-05 15:47:09Z. The same-key CCA
reported 62°F and a previously preserved, hash-bound receipt timeline dates it
to 2026-01-06 21:42Z, after that settlement field. This is direct evidence that
a later revision can change the CLI value without changing the captured payout
in this event. It does not show whether the market had additional private
receipt or adjudication timing.

### Three additional CCA transmission dates

The archived CCA member hashes and product IDs were matched to public product
pages. The NWS pages for KAUS and KMSY display the WMO header and local issuance
line; the KSEA record is available in the IEM raw-product archive. The header
dates resolve the three previously open chronology cases:

| Station/event | CCA WMO header time (UTC) | Recorded settlement (UTC) | Order | CCA high |
|---|---|---|---|---:|
| KAUS, 2026-05-22 | 2026-05-23 01:32 | 2026-05-23 12:02:31 | Before | 88°F |
| KMSY, 2026-05-19 | 2026-05-20 07:38 | 2026-05-21 19:31:05 | Before | 88°F |
| KSEA, 2026-04-02 | 2026-04-03 16:26 | 2026-04-03 11:32:23 | After | 54°F |

The product hashes, source URLs, body issuance timestamps, and the KMSY
five-minute header/body discrepancy are recorded in
`CORRECTION_ISSUANCE_EVIDENCE.json`. The resulting set of four CCA products has
two pre-settlement and two post-settlement transmissions, with no unknown order.

## Product-time quality checks

IEM documents its product identifier timestamp as UTC and its AFOS bulk ZIP
example describes member filenames as carrying the product timestamp ([IEM
archive identifier documentation](https://mesonet2.agron.iastate.edu/nws/text.php),
[IEM CLI ZIP example](https://mesonet.agron.iastate.edu/wx/afos/p.php?e=200907230634&pil=CLIAMW)).
The raw collection has five non-correction CLI records whose WMO header time
differs from the IEM archive identifier. These are retained as explicit header
anomalies, not counted as structural archive failures. In each case the
product's local issuance line converts to the IEM identifier time to the
minute:

| Station | IEM ID time (UTC) | WMO header DDHHMM | Product-body local issuance line |
|---|---|---|---|
| KLAX | 2026-10-23 08:48 | `232344` | 1:48 AM PDT, Fri Oct 23 |
| KPHX | 2026-10-27 00:25 | `270026` | 5:25 PM MST, Mon Oct 26 |
| KPHX | 2026-09-27 08:46 | `272100` | 1:46 AM MST, Sun Sep 27 |
| KPHX | 2026-09-18 08:31 | `180835` | 1:31 AM MST, Fri Sep 18 |
| KPHX | 2026-06-21 00:20 | `210513` | 5:20 PM MST, Sat Jun 20 |

Only the June 20 KPHX event is in the frozen market population. Two distinct
products share the same IEM timestamp on that event date, which is an ordering
tie. A later, unambiguous CLI at 2026-06-21 08:23Z reports 105°F, before the
recorded 11:31:55Z settlement, and matches the payout. Thus the tie does not
alter that event's latest-at-settlement result. The discrepancy list and raw
hashes are in `RESULTS.json`.

The IEM `cli_audit.py` chronology responses were saved and hash-bound for all
four target CCA events. Their `utc_valid` fields match the underlying/base
product time in these cases, not the CCA transmission time. The CCA issue times
are instead bound to hash-matched product headers, with the pre-existing KLAX
receipt timeline retained for KLAX. NWS product timestamps and IEM archive
records are not proof of Kalshi receipt, exchange decision time, or the exact
version consulted.

## Certified climate data and source boundary

No exact-station NCEI certified climate record was present in the frozen inputs.
NCEI distinguishes its certifiable PDF summaries from machine-readable LCD
downloads ([NCEI Local Climatological Data](https://www.ncei.noaa.gov/products/land-based-station/local-climatological-data)).
No CSV or related DSM/CF6/ACIS value was substituted for CLI. A later certified
record, if recovered, would still be separate evidence from the historical
version available at market settlement.

## ASOS daily-maximum operator clarification

The public ASOS operator is now explicit in the NWS documentation. The ASOS
User's Guide describes one-minute temperature averages feeding a rolling
five-minute average that is updated each minute; the current NWS climate FAQ
says the daily high/low uses those rolling averages, not the archived raw
one-minute values. NWS ASOS documentation defines the DSM calendar day as
00:00–23:59 Local Standard Time. Rounded five-minute METAR temperatures may
also differ from the internal temperature values used for the climate extrema.
See the [NWS ASOS User's Guide (March 1998), pp. 18–19](https://www.weather.gov/media/asos/aum-toc.pdf),
[NWS climate FAQ](https://www.weather.gov/lot/weather_observations_faq), and
[NWS ASOS Information Reporting](https://www.weather.gov/asos/InformationReporting.html).

NCEI's format guide identifies the Page-2 temperature field as **Average
1-minute dry bulb temperature (Deg F)** in DSI-6406. The frozen Page-2
normalization configurations bind that element to columns `[93, 98)`
(zero-based), and the parser reads those bytes. This is a one-minute average,
not the rolling five-minute average used for daily climate extrema. A Page-2
series could be assessed as input to a separately validated reconstruction,
but its untransformed daily maximum is not interchangeable with the CLI/DSM
operator.

This resolves the general public ASOS operator and the identity of the
project's Page-2 temperature field. It does not identify the exact product or
version seen by Kalshi, establish a validated Page-2-to-DSM reconstruction, or
bind historical exchange receipt/adjudication. Do not promote Page-2 maxima as
exact CLI/DSM labels on field identity alone.

## Conclusion and next evidence

The captured payouts agree with the latest publicly archived CLI version
ordered at or before the recorded settlement field for all payout-bearing rows.
The first full-day CLI still differs from the KMSY payout by 1°F, and the
hash-matched 88°F correction was issued before settlement. The later KLAX and
KSEA corrections show why payout labels cannot be replaced with later archive
values. Exact settlement-label promotion remains blocked because captured rules
at KAUS, KDEN, and KLAX do not bind the exact CLI code/version, and no
exchange-side receipt or adjudication telemetry is available. The general ASOS
operator and Page-2 field identity are now clarified below. The exact
exchange-consulted version and any Page-2-to-DSM reconstruction remain
unbound.

Keep this outcome as **PARTIAL / NO-GO**. The general public ASOS operator is
now documented, and the Page-2 temperature element is identified as an average
1-minute dry-bulb field. Exact label promotion still requires binding the
captured event rule and exact product/version for KAUS, KDEN, and KLAX, plus
exchange-side receipt or adjudication evidence. A Page-2-based reconstruction
would need separate validation before use as a climate label. The public CCA
transmission chronology is resolved for all four correction products. This
exposed historical analysis does not demonstrate that any weather model beats
Kalshi. Prospective evaluation still requires frozen forecasts and executable
market prices on untouched dates.

## Artifacts

- `PREDECLARATION.md` — frozen question, scope, and rejection gates.
- `COLLECTION_PLAN.json` and amendments — bounded source requests and
  documented center/title decisions.
- `EVENT_RECONCILIATION.csv` — all 1,152 event rows.
- `RESULTS.json` — machine-readable summary, raw identities, corrections,
  source hashes, and archive QA.
- `CORRECTION_ISSUANCE_EVIDENCE.json` — hash-bound public source evidence for
  the three previously unresolved CCA transmission timestamps.
- `COLLECTION_SMOKE.md` — source retrieval and restart smoke evidence.
- Raw IEM ZIPs and chronology responses — external data path recorded in the
  collection manifest; not committed.
