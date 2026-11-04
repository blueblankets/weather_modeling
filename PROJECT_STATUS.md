# Project Status

Status: **CANONICAL CURRENT STATE**
As of: **2026-11-04**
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
- `codex/weather-vs-kalshi-root-cause-audit-v1` at
  `79768185f2a97ed9381e2f9e6b3c033eff791c9a`: the independent audit passes the
  corrected 31,412-row benchmark reconstruction. Within that frozen scope, the
  market gap grows from 0.00307 RPS when C1 center error is at most 0.5°F to
  0.08523 RPS above 2°F. The diagnostic out-of-fold conditional scale recovers
  4.3% of the gap; oracle center/scale arms are noncausal upper bounds. This
  supports testing causal center updates from the existing receipt-timed source
  work before another generic width-only adjustment; it does not establish that
  any active source improves C1+B. Corrected mapping integration is in main;
  this row-level root-cause report remains branch-only.

These conclusions are valid only for their frozen scopes. Neither branch is
merged into `main` as of this status date.

## Active work

| Work | Branch/worktree state | Status |
|---|---|---|
| Additional forecast collector | `codex/additional-forecast-collector-v1` at `1c45151` | **ACTIVE** — source inventory, resumable framework, and LAV adapter/plan committed; required live/interruption/endurance evidence not yet reported |
| Prospective paired weather-market confirmation (#11) | Existing task branch `codex/prospective-paired-weather-market-confirmation-v1`; dependency artifact on this branch | **BLOCKED, P0** — `reports/research/prospective_paired_weather_market_confirmation_v1/DEPENDENCY_TABLE.md` specifies the aligned event/contract/quote/outcome requirements and one-row smoke. Task #21 has no evidenced accepted real event row; the clean upstream-builder handoff, collector acceptance, and prospective event binding remain open. No quotes, outcomes, new score, or edge were produced. |
| NDFD edited MaxT C1+B source capture | `codex/ndfd-edited-maxt-c1b-v1` | **ACTIVE; original session preserved** — hash-only and full-parser audits PASS at 04:10Z on 348 ledger entries / 110 objects / 346,619,258 bytes; 187 missed-as-of keys; tail `c4d64855a0fdf8d7e019cab5ffc1bb0b04d0b2c7eb421e74b86dadf700f748bc`. New issue `YGUZ98_KWBN_202611040406` was locally received at 04:09:26.552Z, parser-complete at 04:09:26.808Z, and candidate-adapter-ready at 04:09:27.393Z as 24 rows; full parser reparse matched all 110 captured objects. Its GRIB reference is 04:30Z, after local receipt and adapter readiness. The 03:46Z-to-04:06Z transition matched 24/24 identities with zero MaxT changes. Alignment has 2,664 rows; 49/2,232 comparable values changed across 14/109 transitions, with zero cross-date or LST-midnight rows. NOAA NDFD documentation identifies reference time as production-cycle time; local GET alone is insufficient for decision eligibility. Require source receipt, known cycle/reference, and applicable validated consumer readiness to be no later than decision. Frozen C1+B readiness remains 0/2,544, with no shared event key, score, or edge. #21 handoff remains P0; #13 remains P1 source-only. See `reports/research/ndfd_edited_maxt_c1b_v1/CYCLE_REFERENCE_ELIGIBILITY_20261104.md` and `CAPTURE_RESUMPTION_20261104.md`. |
| Model experiment selection | C1 comparator and active causal-source work | **NOT SELECTED** — the audited adaptive discrete head V1 is rejected; keep C1 frozen and choose a materially different candidate after active source evidence is ready. See `NEXT_ACTIONS.md`. |

The 2026-10-30 source-timing review found a candidate as-of clock for the
current public S3 object version: `LastModified` is its creation/latest-change
time, with no bucket versioning configured. Across selected dates, all 63
April 16–17, 2020 objects were last modified on June 1 (about 45–46 days after
issue), while selected June 2020, November 2023, and October 2026 objects were
generally modified within minutes of issue. Historical public-read state is
unverified. AWS's July 15, 2020 public-dataset announcement lists NDFD among
datasets made available, but it and NCEI's archive coverage page do not establish the
bucket's exact first anonymous-read time; `LastModified` alone cannot date
public readability. The clock is not adopted for causal scoring. See the
detailed report and 207-object metadata artifact in the NDFD research
directory.

The live capture then had no recorded listings from 16:41:42Z to 22:51:00Z on
October 30. Its next successful listing caught 12 issues from 16:46Z through
22:16Z in one batch, with local GET receipts at about 22:51Z. The following
poll received the 22:46Z issue at 22:56Z. These records remain unavailable to
the feature before their local receipts; archive timestamps are not substituted
for the collector gap.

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
Kalshi performance result follows from this source check. S3 `LastModified` may
date the current archived version but does not prove historical public access
or original upstream first availability. See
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
2026-10-29T17:25Z named TWC for all eight October 30 target events. Scripted
exact-event metadata checks for all eight October 31 tickers returned HTTP 404
through 2026-10-30T04:57:40Z. Three later scripted attempts failed local DNS;
the 2026-10-30T14:31Z browser view rendered TWC metadata for all eight but did
not retain request status, exact request time, or raw response bodies. A
hash-bound metadata-only capture at 2026-10-31T03:40:41Z–03:40:44Z then returned
HTTP 200 for all eight October 31 event tickers and named The Weather Company
for each. All eight saved response bodies match their manifest hashes; the
manifest SHA-256 is
`3c99c0a64e06ef53a1307abeb0a45c8bd6b8f149827ddf54f2ce6b0f87148ccb`.
This confirms source-metadata availability at that capture time, not when it
first became available or which rule version applied earlier. Metadata alone
does not bind the station point, measurement window, outcome revision policy,
or exchange adjudication. Task #12's rejected historical CLI audit remains
bound only to its frozen event set.

A metadata-only check for all eight November 1 event tickers at
2026-10-31T03:46:01Z–03:46:04Z returned HTTP 404. All eight 52-byte response
bodies were hash-verified; manifest SHA-256
`a38ee264df42018b99f61ad0e50fcf6320f758bf8314e01b4365d6f554aa380a`. This is
only a request-time availability result; do not infer the eventual source or
rules from the October 31 contracts.

The live NDFD collector then captured issue `YGUZ98_KWBN_202610310346` on
poll 266. Its local GET receipt was `2026-10-31T03:52:13.529Z` (3,123,146
bytes; SHA-256
`9947e27962816b18a56fcf33dda29b8260037ab3e9a34858c88ec5d540905ba5`). A
receipt-time interval refresh verified all 97 raw hashes and materialized
2,352 station-band rows over five forecast-valid dates on the 268-entry ledger
(tail `e5815ebb2ae5bb621e986680e95fa9f35adcdaa8c3a6b882715c4cf2e0711d39`).
The alignment snapshot SHA-256 is
`a5f00ae800c7f9a0cbf33c18be3acb72c8d237a3355511da4ff432e7e662e4d1`. These
are source-integrity and interval-mapping results only; the local GET receipt
does not establish original public availability. Seven missed-as-of keys,
the 225.58-minute gap, incomplete 75-date coverage, and settlement/source
binding and preregistration gates remain. No labels, market prices, payouts,
outcomes, or forecast scores were accessed or produced.

An official API-schema review found that Kalshi's documented event-metadata
endpoint omits full rule text, while the documented event and market objects
place rule fields alongside price and result/settlement fields. No event or
market endpoint was called. No rules-only API path was identified among the
reviewed docs; this leaves the event-specific rule/source binding gate open.
See the hash-bound schema note and links in the NDFD source-feasibility report.

Related TWC developer documentation describes separate forecast and historical
summary windows (07:00–19:00 local forecast highs, midnight-to-midnight
calendar-day forecast highs, and 07:00–07:00 local historical summaries). It
does not document the event-specific `weather.com/kalshi` settlement record;
none of those API products is a substitute label for these contracts. The
official [TWC/Kalshi portal](https://weather.com/kalshi) has separate Hourly
Temps and Daily Climate tabs. Its current Hourly Temperatures description
identifies airport METAR observations relayed through TWC and describes
provisional, revised, and no-report states. Do not generalize that hourly-tab
description to the Daily Climate tab or a contract's settlement record. The
exact airport, daily operator, quality controls, and revision record remain
open.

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

The prior full NDFD parser reparse completed at `2026-10-31T02:57:06Z` and
passed for 95 unique objects / 299,674,617 bytes on the 254-entry ledger prefix
through sequence 253. Poll 252 captured issue `202610310246` at local GET
receipt `02:52:01Z`; a full reparse included it. Poll 254 at `02:57:02Z` listed
six keys and added no object, bringing the ledger to 255 entries with no
`SESSION_END`. Poll 244 at `2026-10-30T23:01:17Z` was followed by a
225.58-minute gap before poll 246 at `2026-10-31T02:46:52Z`. The October 30
date-close listing found 48 keys, 46 locally ready, and two missed-as-of keys
(`wmo/maxt/2026/10/30/YGUZ98_KWBN_202610302316` and
`wmo/maxt/2026/10/30/YGUZ98_KWBN_202610302347`); these remain excluded from
earlier decisions. Poll 246 captured five October 31 issues from 00:16Z through
02:16Z, with local GET receipts around 02:47Z. Seven missed-as-of keys are
recorded across October 29–30. The 95-object timing snapshot has median
issue-to-`LastModified` lag 4.45 minutes and median `LastModified`-to-receipt
lag 87.94 minutes; historical public-read timing remains unverified. The audit
artifact and detailed limitations are in
`reports/research/ndfd_edited_maxt_c1b_v1/CAPTURE_CONTINUITY_20261031.md`.
This remains source-only evidence; settlement-label and scoring gates remain
closed.

Follow-up as of `2026-10-31T03:12Z`: poll 257 captured issue `202610310306`
at local GET receipt `03:12:05.964Z` (3,123,433 bytes; SHA-256
`95227adf62a5394f8e8c774803ac3f7e6f59b91c5a099179a02e6839cee6b9ec`). A full
parser reparse passed for 96 objects / 302,798,050 bytes on the 259-entry
ledger through sequence 258, tail
`d3a0013d9722faa21b86686a7b840896db70bceb5a669b4ed1d5b4578f0172d1`; its
artifact is `capture_full_parser_reparse_asof_20261031T0312Z.json` (SHA-256
`6c2911fe22fdc188d793353bdbd687f7dc7d7728f2a3cf4de5cfdd12302`). Seven
missed-as-of keys remain and no `SESSION_END` is present. The process identity
is not visible from this shell, and the lock checker conservatively refused a
one-shot resume on access-denied process inspection. Since poll 257 advanced
the same ledger, preserve the possibly active session; no lock was cleared and
no second collector was launched.

Prospective metadata-only captures on Oct 30 linked all eight Oct 31 event
tickers to their series and recorded TWC as the source; the Oct 31 03:40Z
hash-bound exact-event capture confirms the same source name for all eight.
The Oct 2026 series terms PDF adds generic source and finality semantics. The
linked Dec 2025 product certification instead lists NWS first, and the reviewed
public material did not explain the version difference. This is a provenance
discrepancy, not a reason to discard current event metadata. Event-specific
station, period, overrides, final TWC response/version, and exchange
adjudication remain open. The work remains source-only with no scoring.


NDFD follow-up (2026-10-31 05:26Z): the source capture has 100 fully reparsed objects and 2,424 unambiguous aligned rows, with seven missed keys still explicit. A 24-row real-object smoke now records readiness for the separate NDFD candidate interval feature after durable, hash-verified output. This adapter is not the frozen C1+B consumer; its readiness remains 0/2,424 in the C1+B sidecar. No model or market result follows. See the indexed artifacts and continuity report.

NDFD consumer activation (2026-10-31 05:31Z): commit 76dfdd46e2347110ed88cf6c22b991604dac2e8b is pushed. The default candidate consumer bootstrapped at source sequence 289, excluded all 100 prestart objects, and passed a second resume run; hidden PID 8652 is active. This consumer writes only ndfd_candidate_interval_max_v1 batches and does not feed the frozen C1+B producer. Startup artifact: data/derived/ndfd_edited_maxt_c1b_v1/candidate_feature_consumer_bootstrap_asof_20261031T0531Z.json.

NDFD live-cursor follow-up (2026-10-31 05:33Z): after bootstrap, source poll sequence 290 returned HTTP 200 with no new object; candidate consumer PID 8652 advanced its durable cursor to source tail bba0eaef12c866df40f067666e7b822e52341a95c3d25b1196746239221a0a8e at 05:32:34.693Z. No post-bootstrap candidate feature batch has been accepted yet. The committed checkpoint is data/derived/ndfd_edited_maxt_c1b_v1/candidate_feature_consumer_cursor_asof_20261031T0533Z.json.

NDFD settlement-source metadata follow-up (2026-10-31 05:36Z): official metadata-only requests for all eight November 1 daily-high tickers returned HTTP 404 from 05:36:15.597Z to 05:36:18.689Z. Manifest SHA-256 f529f8e3b465a553b80e7a991a909d8d3992fc92de6167a4c56dfb5dca33a698. This is point-in-time endpoint availability only; it does not establish contract or rule unavailability, and no quotes, payouts, outcomes, or scores were requested.
