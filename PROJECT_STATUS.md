# Project Status

Status: **CANONICAL CURRENT STATE**
As of: **2026-10-30**
Integrated baseline: documentation authority and fixed-LST settlement-window repair

This file answers what is true now. Branch results are labeled separately from
work integrated into `main`.

## Objective

Build a point-in-time, settlement-aligned intraday probability distribution for
Kalshi daily-high temperature contracts. Freeze weather predictions before
comparing them with executable Kalshi prices. Production promotion ultimately
requires prospective execution evidence.

No production-approved weather model or verified executable trading edge exists
yet.

## Current system

| Layer | Current state |
|---|---|
| Raw/native forecasts | GFS, GEFS, HRRR, HRRR supplemental, RAP, and NBM evidence exist at differing coverage levels. Gaps remain explicit. |
| Canonical forecast adapter | V6 completed and independently verified 96 months from 2018-07 through 2026-06. Reuse it; do not regenerate it for ordinary feature work. |
| Local cloud mirror | 201,745 canonical non-script objects; 13,686,309,628 bytes (12.75 GiB). |
| Observations and labels | Settlement-day membership is fixed Local Standard Time. ACIS remains a proxy; exact measurement-operator and revision semantics remain unresolved. |
| Intraday panel | Corrected eight-station V5 panels use fixed-LST valid-time membership and retain 57 civil-local decisions per day from 05:00 through 19:00. |
| Operational cadence | Intended live inference is event-driven after an accepted observation, newly available forecast run, or other material input update. This is not implemented as the canonical training/evaluation surface yet. |
| Weather comparator | V5 operator-residual plus conditional-width work is the current retrospective comparator, not a production model. |
| Market evaluation | Corrected C1 informational benchmark is authoritative at RPS 0.08820 versus Kalshi 0.05654 on 840 station-dates; historical midpoint evidence cannot establish prospective fills. |

## Current scientific conclusions

### Integrated or independently established

- Full-history V6 adapter output is complete and reusable.
- V5 is a mixed-intraday model; it is not a 05:00-only model.
- Exact 05:00 local has been used as a bounded experimental slice and must not
  be generalized to the complete intraday system.
- Legacy Open-Meteo rolling-ridge inputs used post-decision full-day information
  and are a hard drop as a causal benchmark. The exact audit is on an isolated
  branch and requires integration into the new documentation index.
- Deterministic NBM produced useful pooled MAE signal but failed its frozen
  adoption gate because only KDEN improved materially and separate source-
  certificate gates failed. KDEN remains an exploratory station-specific lead,
  not an adopted feature.
- The audited settlement-window repair replaces DST-changing civil-day
  membership with fixed 24-hour Local Standard Time membership while preserving
  civil-local decision clocks, selected cycles, availability gates, and labels.
  It changed 21,749 of 137,712 decision states across 954 station-dates. The
  corrected V5 location and width gates pass, but score changes are small and do
  not establish a new predictive gain.
- The corrected current-run Residual V1 result narrowly passes its old mechanical
  gate only on exposed retrospective dates. It is not promoted and still needs
  fresh confirmation. Full Innovation V2 remains blocked by 32 missing source
  records for one ledger row; corrected NBM remains a source-coverage NO-GO.
- The canonical Kalshi bracket mapping now follows `S(k)=P(T>=k)` exactly. The
  authoritative corrected C1 informational RPS is `0.08820`; Kalshi is
  `0.05654`, leaving a `0.03166` gap. The audit identifies mixed center and
  distribution failure and does not establish execution evidence.

### Audited branch results pending integration

- `codex/settlement-running-lower-bound-audit-v1` at `f6de1e2`:
  the raw V5 running maximum is not settlement-consistent. No tested nontrivial
  candidate is mathematically safe as a hard probability floor. Physically
  reconstructed maxima may be soft features only.
- `codex/residual-innovation-fresh-confirmation-v2` at `8b192fb`:
  exact-05 HRRR residual innovation improved pooled CRPS by only 0.108%, with a
  confidence interval crossing zero. Do not promote the universal exact-05
  feature. KSEA is exploratory; KLAX degraded. GFS residual arms were worse in
  this formulation.

These conclusions are valid only for their frozen scopes. Neither branch is
merged into `main` as of this status date.

## Active work

| Work | Branch/worktree state | Status |
|---|---|---|
| Additional forecast collector | `codex/additional-forecast-collector-v1` at `1c45151` | **ACTIVE** — source inventory, resumable framework, and LAV adapter/plan committed; required live/interruption/endurance evidence not yet reported |
| NDFD edited MaxT C1+B source capture | `codex/ndfd-edited-maxt-c1b-v1` | **ACTIVE; PID 5548 live by the project process helper at 05:12Z** — poll 169 at `2026-10-30T04:51:15.385Z` (HTTP 200, ten product keys) captured `YGUZ98_KWBN_202610300446` (receipt `04:51:15.844Z`, 3,111,111 bytes, SHA-256 `69e52133225bf161ce257a4363912b40a930528b6b863209fdc4891472e420d8`). Full parser/capture-timing audit `capture_audit_asof_20261030T045300Z.json` passed for 53 objects / 165,465,565 bytes on a 171-entry ledger; all 53 were reparsed. Poll 171 at `04:56:17.482Z` returned HTTP 200 with ten keys and no new object. Hash-only audit verified the same 53 objects on the 172-entry ledger (tail `927b875ae0fbbdc0cf743c973b11c6e1dcb9ba0cde458b1b973ed0f1ffdc6dc7`); Poll 174 at 2026-10-30T05:11:20.144Z captured YGUZ98_KWBN_202610300506 (HTTP 200, eleven keys; local receipt 05:11:20.578Z; 3,105,648 bytes; SHA-256 d272820903fbe7ad3e797955ab8e1c01f73f8f8b91a7790d2cbedae56526837a). Full parser/capture-timing audit at 05:13:58.941Z passed for 54 objects / 168,571,213 bytes on the 176-entry ledger (tail 6767fa6c2ba7fb13bdbfee85e15d5d124d994c19351f72811203ed29751cd448); audit artifact capture_audit_asof_20261030T051200Z.json has SHA-256 852b1ca7fba073b636a6545f0495323e1d5feb81e8f43cf1b1654d752ee5dd3b. The latest WMO issue time was 05:06Z, while GRIB reference time was 05:30Z; local receipt preceded the reference by 18.657 minutes, so successful GET receipt remains the as-of cutoff. Five Oct 29 Modern Standby gaps remain. The 1,296-row Oct 29–Nov 1 alignment maps all intervals unambiguously; 22/1,096 comparable values changed across six of 53 transitions, with one transition lacking comparable intervals. The 05:06Z issue added no new value change. Band-1 duration remains 2.5–12h across issue cycles; bands 2–3 are 12h in this sample. Twenty of 54 local GET receipts preceded GRIB reference time by 1.16-18.87 minutes. The Oct 30 timing audit found 424/424 receipts before interval start, none during or after. On Oct 29, strict local-receipt selection found a prior NDFD issue for all 456 grid decisions; selected intervals were before/during/at-or-after decision in 44/378/34 rows. Metadata-only recheck at `04:57:40.361Z`–`04:57:43.550Z` again returned HTTP 404 for all eight exact Oct 31 tickers; the earlier local DNS failure was not a Kalshi response. No quotes, payouts, or outcomes were requested. No model score; settlement/source-version gates remain open. See `reports/research/ndfd_edited_maxt_c1b_v1/ASOF_DECISION_FEATURE_AVAILABILITY.md`, `INTERVAL_ALIGNMENT_AUDIT.md`, and `SOURCE_FEASIBILITY.md`. |
| Model experiment selection | C1 comparator and active causal-source work | **NOT SELECTED** — the audited adaptive discrete head V1 is rejected; keep C1 frozen and choose a materially different candidate after active source evidence is ready. See `NEXT_ACTIONS.md`. |

## Completed isolated work awaiting audit or integration

| Branch | Head | Decision state |
|---|---|---|
| `codex/settlement-aware-discrete-head-v1` | `333b7c2` | independent audit passed; candidate **REJECT** — pooled RPS gain did not pass the KMSY (+0.01459, CI above zero) and tail (+0.01195) safeguards. No center experiment followed. Local branch is clean and two commits ahead; 48.7 MB prediction artifact remains held for data-safety review and owner handoff. |
| `codex/settlement-running-lower-bound-audit-v1` | `f6de1e2` | audited; integrate negative result |
| `codex/residual-innovation-fresh-confirmation-v2` | `8b192fb` | audited; do not promote universal exact-05 residual |
| `codex/feature-priority-audit-v1` | `a438e80` | worker report complete; retain as hypothesis prioritization, not performance evidence |
| `codex/luna-max-weather-research-audit-v1` | `c25f5ec` | research/audit branch; integrate only audited conclusions |
| `codex/wethr-causal-source-audit-v1` | `a59773e` | source feasibility context; paid Wethr access is not the current collection plan |

## Important limitations

- Fixed-LST membership repairs the climate-day boundary but does not resolve the
  one-minute Page-2 versus five-minute ASOS climate-extremum operator.
- The raw one-minute Page-2 maximum and final CLI/settlement maximum use
  different operators and revision semantics.
- ACIS remains a useful weather proxy but is not universally identical to the
  exact contract settlement source/version.
- Existing intraday panels sample every 15 minutes. They do not yet materialize
  a decision at every accepted observation update.
- Most recent feature and source experiments use already exposed dates. New
  promotion decisions require an exposure ledger and untouched confirmation.

## Next dependency

Recover the 32 source records needed for the complete Innovation V2 ledger,
repair corrected-window NBM source coverage, obtain fresh Residual V1
confirmation, and finish the additional-forecast collector acceptance tests.
The ASOS five-minute operator limitation remains a separate settlement gate. See
`NEXT_ACTIONS.md`.

## New source feasibility result

On `codex/ndfd-edited-maxt-c1b-v1`, one public NDFD `YGUZ98_KWBN_` MaxT GRIB
object decoded successfully on the frozen C1+B station points. The source is
feasible for prospective, receipt-timestamped capture as a candidate additive
feature. Archive `LastModified` does not establish first availability, daytime
MaxT is not equated with the fixed-LST settlement maximum, and no weather or
Kalshi performance result follows from this source check. See
`reports/research/ndfd_edited_maxt_c1b_v1/`.

For prospective market evaluation, official Kalshi daily-high event rules
observed on 2026-10-29 name The Weather Company for seven of eight current target
cities. Boston's October 29 event rule was not verified; its October 28 event
uses TWC. This evidence does not change the historical CLI audit. Bind the
exact station, source, rule version, and TWC observation point per prospective
contract before selecting labels.

The official Kalshi Help Center article dated 2026-07-22 says daily high/low
markets generally use the final NWS Daily Climate Report and hourly markets use
TWC; it also directs users to each contract's specific rules. This guidance is
not sufficient to override the October 29 event-level TWC evidence or to infer
the source for a future date. Capture the full rule text/version for each exact
event and bind its named station, source, outcome record, measurement method,
and revision path before labels or scoring. A public event-metadata snapshot at
2026-10-29T17:25Z named TWC for all eight October 30 target events; the eight
October 31 metadata requests returned 404 then, so those sources remain
unbound. Metadata alone does not bind the station point or outcome revision
policy. Metadata-only rechecks of all eight exact October 31 tickers at
19:37Z, 20:03:42–20:03:45Z, and 20:19:43–20:19:47Z returned HTTP 404 (latest
manifest SHA-256
`08e917371f53d4ccd7945b5a73a9b40a7284c0b5aa29bae3ef800a46c3f4ff4a`); this is
point-in-time unavailability only. Task #12's rejected historical CLI audit
remains bound only to its frozen event set.

Related TWC developer documentation describes separate forecast and historical
summary windows (07:00–19:00 local forecast highs, midnight-to-midnight
calendar-day forecast highs, and 07:00–07:00 local historical summaries). It
does not document the event-specific `weather.com/kalshi` settlement record;
none of those API products is a substitute label for these contracts. The
Weather Company portal generally describes its values as airport METAR
observations relayed through TWC, but that does not bind a contract's exact
airport, daily operator, quality controls, or revision record. Those event-
specific items remain open.

The NDFD capture audit was strengthened on its active branch after review found
that the previous full-reparse path checked grid identity but not the complete
station-value and interval payload against the capture-time ledger. The fixed
audit now verifies all parsed fields. At 05:21Z, 11 captured objects / 34.44 MB
passed exact parser-output revalidation; the source-only collector remained
live. This does not change the source-feasibility-only verdict or establish
predictive value.

The follow-on source-alignment audit maps every captured GRIB band to fixed-LST
event dates while preserving its 12-hour duration. At 05:31Z, all 264
station-band rows mapped to one unambiguous event date across October 29–31;
this does not make the daytime interval a full-day settlement forecast. See
`reports/research/ndfd_edited_maxt_c1b_v1/INTERVAL_ALIGNMENT_AUDIT.md`.

A source-content comparison across 10 adjacent captured objects found four
changed station-band values among 240 matched intervals; all were in the two
later forecast bands between the 04:46Z and 05:06Z issues. This is content
volatility evidence only, not evidence that NDFD improves the forecast.

A listing-only historical inventory now covers every embedded issue date from
2020-04-16 through 2026-06-30: 2,267/2,267 dates have at least one exact key
(108,094 forecast objects; 345.55 GB). It also found 23 keys filed one or two
days after their embedded issue date, so archive folder dates cannot define
issue-date coverage. This establishes object presence in the archive, not
first-public availability, historical cell validity, or forecast value. The
full page-hash-bound inventory is in
`data/derived/ndfd_edited_maxt_c1b_v1/archive_key_coverage_asof_20261029.json`;
the detailed method and limitations are in the NDFD source-feasibility report.

The latest local capture received issue `YGUZ98_KWBN_202610291416` at
`14:37:05.098Z`. The collector missed polls during a Windows sleep interval
from `12:08:14.897Z` to `14:31:46.110Z`; 11 discovered NDFD issues were received
only after wake, with their local receipt times preserved. The next poll at
14:36:59.540Z captured five newer issues. Full parser/hash reparse passed for
29 objects / 90.66 MB and 73 ledger entries, with zero missed keys or finalized
dates. This is source-only evidence; settlement-label and score gates remain
closed.
