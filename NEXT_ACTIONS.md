# Next Actions

Status: **CANONICAL ACTIVE QUEUE**
As of: **2026-11-04**

This file contains only active, dependency-ordered work. Detailed history belongs
in research reports and the archive.

## Active workers

| Priority | Task | Branch | Completion condition |
|---:|---|---|---|
| P0 | #21 accepted-event C1+B probability producer | Existing branch `codex/event-driven-c1b-shadow-producer-v1` | Clean upstream-builder owner handoff; document frozen schema, event key, lineage/readiness times, and known forecast-cycle/reference <= decision; emit and replay the first complete real event row. Preserve the dirty upstream tree until its owner provides a clean handoff. |
| P0 | #11 prospective paired weather-market confirmation | Existing branch `codex/prospective-paired-weather-market-confirmation-v1` | After #21 handoff, run the single-event smoke in `reports/research/prospective_paired_weather_market_confirmation_v1/DEPENDENCY_TABLE.md`; keep it outside the scored holdout. Do not bulk-score before collector acceptance, exact contract mapping, and preregistration. |
| P1 | Additional forecast collector | `codex/additional-forecast-collector-v1` | live real-source smoke, forced interruption/resume, corruption recovery, idempotence, endurance test, measured runtime/storage estimate, and safe launch recommendation |
| P1 | NDFD edited MaxT C1+B source evidence | Existing branch `codex/ndfd-edited-maxt-c1b-v1` | **Collection stopped per user direction; do not resume.** Preserve the partial 110-object snapshot (six finalized UTC dates; 187 missed-as-of keys). Use already-held data for any future preregistered model test; no new source collection. |

## Current NDFD capture checkpoint — 2026-11-04 04:23Z

At the preceding 03:52Z checkpoint, the original source-only session had resumed in place after a 91h06m11s outage; missed issues remained explicit and were not backfilled. The hash-only and full-parser audits then passed on 343 ledger entries / 109 objects / 343,482,212 bytes, with 187 missed-as-of keys. The 03:46Z issue was locally received and candidate-adapter-ready before its 04:00Z GRIB reference. Details and hashes for that checkpoint remain in `reports/research/ndfd_edited_maxt_c1b_v1/CAPTURE_RESUMPTION_20261104.md`.

As of 04:10Z, hash-only and full-parser audits pass on 348 ledger entries through tail `c4d64855a0fdf8d7e019cab5ffc1bb0b04d0b2c7eb421e74b86dadf700f748bc`: 110 verified objects / 346,619,258 bytes, six finalized UTC dates, and 187 missed-as-of keys. The audits are `capture_audit_asof_20261104T0410Z.json` (SHA-256 `C7AE308F2A52349C363C1D3E24697A3FA7318C4A53D5201F68A4FF657C8E392C`) and `capture_full_parser_reparse_asof_20261104T0410Z.json` (SHA-256 `47ADFD857CDC6BB60310BE9B706EE0E6C2530A612B3BC1EF021D7EE66CA76AD5`); the latter reparsed all 110 objects. Alignment has 2,664 rows, zero cross-date or LST-midnight rows, and 49/2,232 comparable values changed across 14/109 transitions; SHA-256 `C8A1D5755D41DDB4D56F70D7432DF2E06E7A6AB9C3652B65F9BEFD70A1E35DBE`. The new issue `YGUZ98_KWBN_202611040406` (3,137,046 bytes; raw SHA-256 `134a96ae14a90fe61604cdcec37a46e79012bfb8a48971b1fb87bbd75bfb4da9`) was received at 04:09:26.552Z, parser-complete at 04:09:26.808Z, and accepted by the separate 24-row candidate adapter at 04:09:27.393Z (batch SHA-256 `c72cae6264f00dc93f10515236f84999d3c59310de4cd9770e7e4ddd4997f956`). Its GRIB reference is 04:30Z, after receipt and adapter readiness, so it remains ineligible before 04:30Z under the conservative cycle gate. The latest 03:46Z-to-04:06Z transition matched 24/24 identities with zero MaxT changes. Frozen C1+B readiness remains 0/2,544; no shared event key, score, or edge exists. #21 handoff remains P0; #13 remains P1 source-only. Full details: `reports/research/ndfd_edited_maxt_c1b_v1/CYCLE_REFERENCE_ELIGIBILITY_20261104.md`.

At 04:23Z, per user instruction, the #13 source collector and its candidate adapter were stopped after poll 349 and consumer-cursor advancement through that source tail. Both polls after the 04:10Z audit found no new objects. The post-stop hash-only audit passes on 350 ledger entries, the same 110 objects / 346,619,258 bytes, and tail `4abbf63cf4fcfec8e420b24f553f05a781387e67f034769549a67e983320674a`; audit SHA-256 `6c7f8bc0259d2372b22dccb643d0945c4e833921b916808315d36b7b7a4bb7a3`. The post-stop alignment SHA-256 is `039d1cd126eae07df2259269671e56e0b9a66e4f3f2616922a657fb80f3f6f2f`. The 04:10 full-parser reparse covers the same unchanged set of 110 source objects. Capture remains incomplete and source-only. Do not resume collection; continue model work only with existing data. See `reports/research/ndfd_edited_maxt_c1b_v1/CYCLE_REFERENCE_ELIGIBILITY_20261104.md`.

## Completed controlled experiment — do not repeat

The planned adaptive discrete settlement-head V1 was run on the frozen C1
population and independently audited. The audit passed its reconstruction
checks, but the candidate is **REJECTED**: pooled bracket RPS improved by
0.00529, while KMSY worsened by 0.01459 (95% CI +0.00992 to +0.01895) and tail
RPS worsened by 0.01195. No center experiment followed. Do not rerun this head
or proceed to a center change built on it.

Evidence remains on the existing local branch
`codex/settlement-aware-discrete-head-v1` at `333b7c229b4b381e850e6809460056673c6d649b`;
its `FINAL_AUDIT.json` SHA-256 is
`fe6f7a43442e63427ddd0daf01f6b9b01efd45f61ddf12531c10866482b60617`. The
branch is clean and two commits ahead of origin. Its 48.7 MB row-level
predictions artifact is held for data-safety review; preserve the worktree and
wait for its owner to complete a clean handoff. Do not cherry-pick or copy that
artifact.

C1 remains the frozen comparator. The next model experiment must use a
materially different causal hypothesis and keep the station and tail safeguards.
Within the frozen 31,412-row root-cause audit, the C1-minus-market gap was 0.00307
RPS when center error was at most 0.5°F and 0.08523 above 2°F; the diagnostic
out-of-fold conditional scale recovered only 4.3% of the gap. The oracle arms
are noncausal. Treat this as candidate-selection evidence, not a model result:
after the P0 accepted-event producer is ready, prioritize a preregistered causal
center-update test using already-registered receipt-timed sources, and evaluate
distribution shape separately. The NDFD receipt capture alone remains
availability evidence and is not a reason to score.

## Dependency-ordered queue

1. **Recover the 32 missing Innovation V2 source records.**
   Recover genuine source-bound GFS plus all 31 GEFS-member records for the
   KDEN 2026-07-16 ledger row, validate their immutable identities, and rerun all
   393 original keys under the already-fixed method. Do not retune against the
   exposed July-August dates or reduce the full ledger to the 392-row diagnostic.

2. **Repair NBM corrected-window source coverage.**
   Collect or recover the missing fixed-LST valid hours in a new version while
   retaining all source-certificate gates. The current 43-date / nine-ridge-row
   result is a source-coverage NO-GO and cannot support promotion.

3. **Finish collector acceptance before bulk collection.**
   The LAV adapter and frozen local plan exist, but no bulk run is authorized by
   code completion alone. Require real-source overnight-readiness evidence and a
   measured estimate. Obtain explicit approval before new Google Cloud spending.

4. **Obtain fresh Residual V1 confirmation.**
   Predeclare an untouched temporal or geographic confirmation set for the
   corrected current-run residual feature. The narrow retrospective gate reversal
   on exposed dates is not promotion evidence.

5. **Resolve the ASOS five-minute operator limitation.**
   Bind the one-minute Page-2, running five-minute climate-extremum, final CLI,
   and payout revision semantics before certifying any hard lower bound or exact
   settlement label.

6. **Complete the selected additional-forecast tranche.**
   Preserve official source identities and gaps. Add new model families to the
   modeling table only after source and causal-availability gates pass.

7. **Predeclare station-aware modeling.**
   Test partial pooling and station-by-source behavior without post-hoc feature
   enablement. KDEN/NBM and KSEA/HRRR-residual are hypotheses requiring new or
   otherwise untouched confirmation, not automatic station overrides.

8. **Build the full intraday residual representation only on the corrected base.**
   If still scientifically justified, use observation-triggered residual level,
   persistence, tendency, time-to-settlement, and uncertainty effects. Do not
   repeat the rejected universal exact-05 coefficient.

9. **Compare frozen weather distributions with Kalshi.**
   Begin only after the weather model, settlement operator, and evaluation dates
   are frozen. Use executable prices and preserve a prospective holdout.

10. **Use the held NDFD snapshot only in a preregistered existing-data test.**
    Collection was stopped per user direction after 110 objects; do not resume
    or start another source collector. Any later NDFD model test must use this
    held snapshot and pass its existing-data, causal-cycle, settlement, and
    preregistration gates. Treat successful local GET as observed local availability, not the complete
    decision-eligibility rule. Require source receipt and the applicable
    validated feature-ready/shared consumer-ready time to be no later than the
    decision; when known, the forecast production-cycle/reference time must
    also be no later than the decision. Keep valid-period bounds separate.
    Evaluate
    S3 `LastModified` as a strict cutoff for the current archived object
    version only after historical anonymous-read availability and exact
    ETag-to-bytes binding are validated; the bucket currently has no versioning
    and retains no sampled prior versions. In the 207-object probe, all 63
    April 16–17, 2020 objects were last modified on June 1, 45–46 days after
    issue, while selected June 2020, November 2023, and October 2026 objects
    were generally modified within minutes. AWS's July 15, 2020 public-dataset
    announcement lists NDFD among datasets made available, but neither it nor
    NCEI's archive coverage page supplies the bucket's exact first anonymous-read
    time. This is current-version storage timing, not an upstream
    first-publication fact, and supports no score yet; details:
    `ARCHIVE_AVAILABILITY_BOUND_REVIEW.md`. Keep the task #12
    historical CLI settlement audit bound to its frozen events. For each
    prospective contract, capture and
    hash-bind the exact event rule and version, then bind its named station,
    settlement source, outcome record, measurement method, and revision path.
    Poll 169 completed at `2026-10-30T04:51:15.385Z` (HTTP 200, ten product
    keys) and captured `YGUZ98_KWBN_202610300446`; the local GET receipt was
    `04:51:15.844Z` (3,111,111 bytes; SHA-256
    `69e52133225bf161ce257a4363912b40a930528b6b863209fdc4891472e420d8`). The
    full parser/capture-timing audit passed for 53 objects / 165,465,565 bytes
    on a 171-entry ledger (tail
    `4d5496107bc2c4c25d538fbffe8587577d8e32e25adfe8ba7406d628e3252fa0`);
    all 53 were reparsed and verified. Artifact
    `data/derived/ndfd_edited_maxt_c1b_v1/capture_audit_asof_20261030T045300Z.json`
    SHA-256 `1dd3f0a66db3f1efc5df7019d314315a0b1ccdf9782cc462423b9e33346f14e5`.
    Poll 171 completed at `2026-10-30T04:56:17.482Z` (HTTP 200, ten keys,
    no new object). A hash-only audit verified 53 objects / 165,465,565 bytes
    on the 172-entry ledger (tail
    `927b875ae0fbbdc0cf743c973b11c6e1dcb9ba0cde458b1b973ed0f1ffdc6dc7`);
    artifact
    `data/derived/ndfd_edited_maxt_c1b_v1/capture_audit_asof_20261030T045740Z.json`
    SHA-256 `9ad462ecaac35719eefd10d00169bdb450fb2afc1de1d983edfb511208c3b7b5`.
    The full parser audit remains valid for the unchanged 53-object set. PID
    5548 was still responding at 04:57:28Z; its lock is untouched. The earlier
    restricted process query was inconclusive. Five Oct 29 Modern Standby gaps
    remain.
    Metadata-only check of the exact Oct 31 event tickers at 03:49Z returned
    HTTP 404 for all eight; no quotes, payouts, or outcomes were requested.
    Its timestamped manifest and method are recorded in `SOURCE_FEASIBILITY.md`.
    A further metadata-only recheck at `04:39:55.838Z`–`04:39:59.124Z` again
    returned HTTP 404 for all eight tickers; the 52-byte response bodies share
    SHA-256 `dea78f843e46c45482b84c9d9db6d16b10a294376e65bcf67a43484f071428c1`.
    The preceding `04:39:37Z` attempt failed local DNS resolution and is not
    an exchange result. Neither attempt requested prices, payouts, or outcomes.
    A third metadata-only retry at `04:57:40.361Z`–`04:57:43.550Z` again
    returned HTTP 404 for all eight tickers; its manifest is
    `data/derived/ndfd_edited_maxt_c1b_v1/prospective_event_source_metadata_asof_20261030T045740Z.json`
    (SHA-256
    `5a8094e062a36215062e9dc2ef0ff825db93be91beb71c2349f47871ec8535f2`).
    All eight 52-byte bodies match the recorded SHA-256; prices, payouts, and
    outcomes were not requested.
    Poll 173 completed at `2026-10-30T05:06:19.288Z` (HTTP 200, ten keys, no
    new object). The project process helper confirmed PID 5548 live at 05:07Z.
    Hash-only audit `capture_audit_asof_20261030T050846Z.json` passed on the
    174-entry ledger for 53 objects / 165,465,565 bytes (tail
    `e4eeb3768dcc5eef96143ccfc72f3a06decfdf5e98d828e23364aa695dd568bd`); its
    SHA-256 is
    `6fb4bf9097476467c6d0e68eaea37337c301388d953716c5722e18a926f3fbd3`.
    This audit found one finalized UTC date and five explicit missed-as-of
    keys. No new object was captured, no model or market data was read, and the
    collector was neither restarted nor unlocked.
    Poll 174 completed at `2026-10-30T05:11:20.144Z` and captured
    `YGUZ98_KWBN_202610300506` (3,105,648 bytes; local receipt
    `05:11:20.578Z`; SHA-256
    `d272820903fbe7ad3e797955ab8e1c01f73f8f8b91a7790d2cbedae56526837a`).
    Full parser audit passed for 54 objects / 168,571,213 bytes on the
    176-entry ledger; artifact `capture_audit_asof_20261030T051200Z.json`
    SHA-256 `852b1ca7fba073b636a6545f0495323e1d5feb81e8f43cf1b1654d752ee5dd3b`.
    Alignment now has 1,296 unambiguous rows across Oct 29–Nov 1; 22/1,096
    comparable values changed in six of 53 transitions, with no new value
    change on the latest issue. The 05:06Z WMO issue had a 05:30Z GRIB
    reference time, but the object was locally received at 05:11:20.578Z;
    that GET records local availability but does not make the object eligible
    before its known production cycle. Its cycle-clock and receipt-timing audits
    are recorded in the research report. No labels,
    market data, or scores were read.
    Five Oct 29 keys missed during Modern Standby remain explicit gaps.
    Poll 177 at `2026-10-30T09:49:59.976Z` returned HTTP 200 with 20 product
    keys and listed nine new objects. Six local GETs completed by 09:50:05.898Z;
    the final three were received at 14:15:59.501Z–14:16:01.588Z after a
    4h25m ledger gap. Their actual receipts remain unchanged. Full parser audit
    passed for 63 objects / 196,589,652 bytes on the 187-entry ledger; artifact
    `capture_audit_asof_20261030T141700Z.json` SHA-256
    `37ec1df3b4a60aea140912c6a46b4dbf99cc3826dd5538274428f4124a602f55`.
    Alignment has 1,512 unambiguous rows and 41/1,312 comparable values changed
    across nine of 62 transitions; the latest change was at the 07:17Z issue.
    Oct 30 timing is 480/504 receipts before interval start, 24 during, none
    after. The latest Oct 31 metadata-only recheck failed local DNS for all
    eight tickers; no HTTP response, prices, payouts, or outcomes were received.
    Full method and clock/timing artifacts are in SOURCE_FEASIBILITY.md.
    A subsequent poll at `14:21:02.796Z` (ledger sequence 187) returned HTTP
    200 with 29 product keys and discovered nine more objects, received locally
    by `14:21:09.897Z`. Full reparse passed for 72 objects / 224,607,643 bytes
    on the 197-entry ledger (tail `7217667004b084bb5213442b2558d6c4a00473baeaa22753804be2d5a9945c65`).
    The 1,728-row alignment has 41/1,488 comparable values changed across nine
    of 71 transitions; Oct 30 timing is 488/576 before interval start, 88 during,
    none after. Five Oct 29 gaps remain. Source-only; no model or market scores.
    The `14:26:11.173Z` ledger poll (sequence 197) returned HTTP 200 with
    29 product keys and no new object. Hash-only audit at `14:27:52Z` verified
    the unchanged 72-object set / 224,607,643 bytes on 198 ledger entries; its
    exact tail and artifact are recorded in SOURCE_FEASIBILITY.md. A browser
    observation then showed The Weather Company as the settlement source for
    all eight Oct 31 event metadata pages; raw bodies/statuses and full rule
    snapshots remain uncaptured. The metadata-only script itself again failed
    local DNS. No prices, payouts, outcomes, or model scores were accessed.
    The next poll at `14:31:11.936Z` (ledger sequence 198) returned HTTP 200
    with the same 29 keys and no new object. A 14:33 hash-only audit verified
    all 72 objects / 224,607,643 bytes on the 199-entry ledger; tail
    `6fd87a4013908a8ff8573a562d21564b3759993a3ca94f9ff2ac0c7ec9d811e3` and
    audit hashes are in SOURCE_FEASIBILITY.md. The existing full parser audit
    remains applicable because no raw object changed.
    Snapshot `interval_alignment_asof_20261030T045300Z.jsonl` (SHA-256
    `b368a8704dbd000c0b6d2ac7a55b0d921c132ac79b43bdf9d0c7c69870cb4a0a`)
    maps 1,272 rows across Oct 29–Nov 1 (344/424/424/80); all are unambiguous,
    with no cross-date or LST-midnight rows. Across 52 transitions, 22/1,072
    comparable station-band values changed in six transitions, with one
    transition lacking comparable intervals. Band-1 duration remains 2.5 to
    12 hours by issue; bands 2–3 are 12 hours in this sample. Oct 30 receipt
    timing is 424/424 before interval start, none during or after; receipt-to-
    end is 19.145599–44.465651 hours (median 33.382447). Nineteen of 53 local
    GET receipts preceded GRIB reference time by 1.16–18.87 minutes; a decision
    must satisfy both the local-receipt/readiness and known-cycle gates. Storage
    estimates remain 11.24 GB at the historical median rate and 12.16 GB
    conservatively, below the 20 GB cap. Exact event rules, settlement-source/
    revision binding, authorized TWC access, and task #12 settlement lineage
    remain open. Source-only; no predictive score or market comparison. The
    selected interval was before, during, or at/after the decision in 44, 378,
    and 34 of 456 rows, respectively; preserve interval bounds, duration, and
    phase if this source advances to feature testing. In that Oct 29 selector,
    only 132/456 rows selected 12-hour intervals; 324 selected periods were
    2.5–9.5 hours. The full parser/capture-timing audit is
    `data/derived/ndfd_edited_maxt_c1b_v1/capture_audit_asof_20261030T045300Z.json`
    (SHA-256
    `1dd3f0a66db3f1efc5df7019d314315a0b1ccdf9782cc462423b9e33346f14e5`); its
    cycle-clock artifact is
    `data/derived/ndfd_edited_maxt_c1b_v1/grib_cycle_clock_audit_asof_20261030T045300Z.json`
    (SHA-256 `3158f29f1dc5a8586b41cf8d1c0312659e99c2a260c51d9d7e7efd857cecd810`)
    and its receipt-timing artifact is
    `data/derived/ndfd_edited_maxt_c1b_v1/receipt_interval_timing_asof_20261030T045300Z.json`
    (SHA-256 `ee843a64b988a272174a769ffcfa692df79aeb623345c07ea9bcf75d977babcf`).
    The separate Oct 29 availability audit selected a strictly prior local GET
    receipt for all 456 grid decisions, using 10 issue objects with nine
    switches per station; it is source timing only. See
    `ASOF_DECISION_FEATURE_AVAILABILITY.md` for the bounded method and result.
    See `INTERVAL_ALIGNMENT_AUDIT.md` and `SOURCE_FEASIBILITY.md` for the
    capture methods and broader limitations.
    The October 29 event metadata named TWC for all eight target cities, and
    seven inspected event rules explicitly named TWC; Boston's full rule text
    was not retrieved. Metadata-only snapshots on October 29 named TWC for all
    eight October 30 target events, including a recheck at 19:37Z; all eight
    October 31 metadata requests returned HTTP 404 at 19:37Z and 20:03Z. A
    sequential metadata-only recheck at 20:19:43–20:19:47Z again returned HTTP
    404 for all eight exact Oct31 tickers (manifest SHA-256
    `08e917371f53d4ccd7945b5a73a9b40a7284c0b5aa29bae3ef800a46c3f4ff4a`); this
    remains point-in-time unavailability only, not a prediction of later listing.
    Kalshi's July 22, 2026 general Help article says daily
    highs/lows use the final NWS Daily Climate Report, while hourly markets use
    TWC, and directs users to the specific rules. Do not generalize any source
    claim across event dates; capture the exact rule/version for the target
    ticker before label construction.
    When a rule names TWC, bind the exact TWC observation point, climate date,
    daily-max operator, and outcome/revision record; when it names NWS, bind
    the exact CLI/DSM operator and version. TWC's public Kalshi portal
    describes airport METAR observations relayed through TWC, while its
    separate CoD historical summary uses a 07:00–07:00 local day. Do not treat
    that general API summary as the exact event outcome without rule evidence.
    TWC's consumer-site terms limit use to personal, non-commercial purposes
    and restrict automated copying for unauthorized or commercial purposes;
    its developer APIs require a key and product authorization. Do not
    automate TWC portal outcome capture until an authorized API/data license
    or express written permission covers the intended research/trading use.
    No TWC API-key environment variable is present in the current task
    environment.
    Freeze MaxT interval-to-fixed-LST-date mapping, row eligibility,
    baseline, price definition, and holdout before scoring.

    Latest source-binding update (14:54Z): poll 201 at 14:46Z returned HTTP
    200 with 29 product keys and no new NDFD object; the 14:41Z hash-only audit
    passed on 201 ledger entries with 72 objects / 224,607,643 bytes. Five
    Oct 29 gaps remain. Safe Oct 31 event and series captures now bind all
    eight event-to-series mappings and name TWC. The linked generic terms PDF
    covers source hierarchy and finality but permits event-specific station,
    period, and report overrides. All eight strike_date values align with the
    next fixed-LST midnight under the existing station offsets; this is only a
    metadata consistency check, not proof of the event measurement window.
    Exact event terms, final TWC record/version, and any exchange adjudication
    remain open. Keep the task source-only; do not score.
    Provenance follow-up: the same series records link a Dec 2025
    GLOBALTEMPERATURE product-certification PDF listing NWS first, while the
    Oct 2026 GLOBALTEMPERATURE terms PDF lists TWC first and the event metadata
    names TWC. The reviewed materials do not explain this version difference.
    Preserve it as an open provenance item; do not substitute the separate
    LOCALTEMPERATURE filing's time semantics for these GLOBALTEMPERATURE
    events. Bind an authoritative event-level rule/version before claiming
    exact settlement semantics.

    Capture checkpoint (15:14Z): poll 202 first captured
    `YGUZ98_KWBN_202610301446` at local GET receipt 14:51:15.400Z (3,114,101
    bytes; SHA-256 `643c1c4bad5b83b16538f8ed37edaf4fc1b014d86490e0b080e8fb609bbb0587`).
    Poll 207 at 15:11:19Z returned HTTP 200 with 30 product keys and no new
    object. Hash-only audit passed for 73 verified objects / 227,721,744 bytes
    on the 208-entry ledger (tail
    `473df6ee95660425583b45ff8e719a1f14ac27da6cd3aa8a89c454b1885b0462`;
    ledger SHA-256
    `2e8f462d1439e0cddb16c0d78928e34cb44cd5974c702eb61a2ade9e8b9e9e9d`).
    One UTC date is finalized; five Oct 29 missed-as-of keys remain explicit.
    The ledger advanced while its lock remained held, though local process
    inspection cannot identify PID 5548. Preserve this collector session and
    do not start a second one. Audit artifact
    `data/derived/ndfd_edited_maxt_c1b_v1/capture_audit_asof_20261030T1514Z.json`
    has SHA-256
    `fa2a904f9c7ffc712371db4d1d13f76f24e79abb292ed40a53c40ac7b60626cf`.
    Source-only; no labels, market data, or scores.

    Follow-up at 15:16Z: poll 208 completed at 15:16:20.150Z with 30
    product keys and no new object. Hash-only audit completed at 15:16:36.471Z
    and passed for 73 objects / 227,721,744 bytes on the 209-entry ledger
    (tail `794bf42eb3d6392dc5cdedcc6c0f58a80535c7cbebc1f16acb53c3ee3acfabb9`;
    ledger SHA-256
    `3afd672a155723cfd47372f20640161bccacf90880149e5dbc1d1527d6d05eef`).
    Five Oct 29 missed-as-of keys remain explicit. The collector continued to
    append while holding its lock; local process inspection still cannot
    expose PID 5548. Preserve the existing session and do not start a second
    collector. Audit artifact
    `data/derived/ndfd_edited_maxt_c1b_v1/capture_audit_asof_20261030T1516Z.json`
    has SHA-256
    `6c7aac2e86c83721aafb4fd1a11d0d037af33bb3a01f59a51cfad3f1c3d4ae76`.
    No score or market data.

    Follow-up at 15:22Z: poll 209 completed at 15:21:20.859Z, listed 31
    product keys, and captured issue `YGUZ98_KWBN_202610301516` at local GET
    receipt 15:21:21.365Z (3,114,250 bytes; SHA-256
    `9e2ddcbd457900dd67bee909e085c35ca56bb93558f8224949fc247156712856`).
    Hash-only audit passed for 74 objects / 230,835,994 bytes on 211 ledger
    entries (tail
    `bea66463544002a55e99b621d6f4ec8eccdfb88c05a154dfe1102a0a510f9b45`;
    artifact `capture_audit_asof_20261030T1522Z.json`, SHA-256
    `986bbbc5bcc50d8eb05b41492c251ea809f581570cc2268fac96e0c9b391991b`).
    The fresh interval materialization verifies all 74 raw hashes and maps
    1,776 rows; all rows have a local receipt and one unambiguous fixed-LST
    event date. In the latest 14:46Z→15:16Z issue pair, 16 same-interval
    band-2/3 values were unchanged; all eight band-1 intervals shifted start
    by 30 minutes and were not comparable. This is source-content evidence,
    not forecast skill. Alignment artifact
    `data/derived/ndfd_edited_maxt_c1b_v1/interval_alignment_asof_20261030T1521Z.jsonl`
    has SHA-256
    `734d66e78b1764d416c5bd5a20dc8d72cac4da71fbca1e967d12259af938af44`.
    Five Oct 29 missed-as-of keys and the event-specific settlement gate
    remain open; keep collection source-only and do not score.

    Follow-up at 15:28Z: poll 211 completed at 15:26:22.766Z, returned HTTP
    200, and found no new object. Hash-only audit passed for the unchanged 74
    objects / 230,835,994 bytes on 212 ledger entries (tail
    `3e02bfa7439ed4eb0a5f93fb52e2b8e11d6da8115a4a11afe6c3cf1f1e17d3b3`;
    artifact `capture_audit_asof_20261030T152805Z.json`, SHA-256
    `3941d3fecc1cb0161d8d33299b8ef931611a87b339bd0359ef1179262ecddf52`).
    Five Oct 29 missed-as-of keys remain explicit. No raw object changed,
    labels, market data, or scores were read, and the existing collector was
    left running without restart.

    Follow-up at 15:52Z: poll 216 at 15:51:29.307Z listed 32 keys and captured
    `YGUZ98_KWBN_202610301546` at local GET receipt 15:51:29.873Z (3,115,326
    bytes; SHA-256
    `b3b42db1974f2885576df8ef8950cb937c280fb39211b36582f41bc1b7faa8cb`). The
    refreshed alignment verifies all 75 objects and 1,800 rows; 41/1,536
    comparable values changed across nine of 74 transitions. The latest
    15:16Z→15:46Z pair has 24 matching intervals and zero changes. Hash-only
    audit passed for 75 objects / 233,951,320 bytes on 218 ledger entries (tail
    `cedf2816ac7012f4243a792fee0d019ee0605d1e9226a9074d90f18eb1a70ba0`,
    artifact `capture_audit_asof_20261030T155218Z.json`, SHA-256
    `c8d343dd47816b6de17fe3f793c725545d870d9338ff2d47f173fa433b540d5d`). Five
    Oct 29 gaps and the event-specific settlement gate remain open. No labels,
    market data, or scores; keep capture source-only.

    Follow-up at 15:57Z: poll 218 completed at 15:56:31.622Z with 32 product
    keys and no new object. Hash-only audit at 15:56:52Z passed for the same
    75 objects / 233,951,320 bytes on 219 ledger entries (tail
    `02fb534c94e9c3b53544ea2ad45840f3b03d3dec84a9bb539d4724885a5b2a16`;
    artifact `capture_audit_asof_20261030T155652Z.json`, SHA-256
    `03fff3ecd263e27e14d3a82d4fa592843c133bcb12d239a45f1ca088c1855cce`).
    Five Oct 29 gaps remain; no source object changed, and no labels, market
    data, or scores were accessed.

    Follow-up at 02:49Z Oct 31: poll 244 at 23:01:17Z was followed by no
    recorded listing until poll 246 at 02:46:52Z (225.58 minutes). Date-close
    sequence 245 listed 48 October 30 keys; 46 were ready and two remained
    missed-as-of (`YGUZ98_KWBN_202610302316` and `_202610302347`). Poll 246
    captured five October 31 issues (00:16Z–02:16Z) with successful local GET
    receipts around 02:47Z. Poll 252 then captured issue 02:46Z at local GET
    receipt 02:52:01Z. Full parser reparse passed for 95 objects /
    299,674,617 bytes on the ledger prefix through sequence 253; poll 254 at
    02:57:02Z added no object. Seven missed-as-of keys remain. Historical
    public-read timing is still unverified; no backdating, labels, market data,
    payouts, outcomes, or scores. See
    `reports/research/ndfd_edited_maxt_c1b_v1/CAPTURE_CONTINUITY_20261031.md`.

    Follow-up at 03:12Z: poll 257 captured `YGUZ98_KWBN_202610310306` at local
    GET receipt 03:12:05.964Z. Full parser reparse passed for 96 objects /
    302,798,050 bytes on the 259-entry ledger (tail
    `d3a0013d9722faa21b86686a7b840896db70bceb5a669b4ed1d5b4578f0172d1`;
    artifact `capture_full_parser_reparse_asof_20261031T0312Z.json`, SHA-256
    `6c2911fe22fdc188d793353bdbd687f7dc7d7728f2a3cf4de5cfdd12302`). Seven
    missed-as-of keys remain. The process identity is not visible from this
    shell and the safety check refused a one-shot resume on access denied;
    poll 257 confirms the writer advanced. Preserve the lock; do not launch
    another collector. No labels, quotes, outcomes, or scores were accessed.

    Follow-up at 03:22Z: poll 260 completed at 03:22:07Z with seven listed
    keys and no new object. A privileged process check confirmed Python PID
    5548 is live and its local start time matches the collector lock; preserve
    it and do not start a second collector. The receipt-timed interval
    materializer reverified all 96 raw hashes and produced 2,328 unambiguous
    rows over five forecast-valid dates on the 261-entry ledger (tail
    `ecbebcaf06b4f7b6c0ca341952f155b236504b37d8cc12430d04d285171e024b`).
    Across 95 adjacent issue transitions, 47/1,920 comparable values changed;
    this is source-content evidence only. Artifact
    `data/derived/ndfd_edited_maxt_c1b_v1/interval_alignment_asof_20261031T032207Z.jsonl`
    has SHA-256
    `4e1516201ea24d0914e50e542cb2a7ba896d08c1eb7522c9204c71a06f2c9a22`.
    Seven missed-as-of keys remain, and the 75-event-local-date capture is
    incomplete. No labels, prices, outcomes, or scores.

    The receipt-only selector also produced a bounded availability artifact
    for the two completed event dates, Oct 29–30, at the same 03:22:07Z cutoff:
    912/912 05:00–19:00 decision rows had a locally received source. On each
    date, 44/456 decisions were before the selected interval, 378 within it,
    and 34 at or after its end. This timing evidence does not measure skill
    and is not the canonical event-driven schedule. Artifact
    `data/derived/ndfd_edited_maxt_c1b_v1/decision_feature_availability_asof_20261031T032207Z.jsonl`
    has SHA-256
    `bcc00bd562b43248df56d5f5f06e38a2f4d046eacbc58eed18610708a0b02a97`.

## Initial NDFD candidate-consumer bootstrap — 2026-10-31 (historical)

Commit `76dfdd46e2347110ed88cf6c22b991604dac2e8b` is pushed. The default
consumer bootstrapped at source sequence 289 / tail
`57356df51d08d085205363e67b64f87298e6f93b252b56a82c62c129ee99ae81`, excluded
all 100 prestart objects, and passed a second `once` resume check without
reprocessing. Hidden consumer PID 8652 is running from
`2026-10-31T05:31:09.646Z` and watches only the local append-only ledger. Its
bootstrap identity is bound in
`data/derived/ndfd_edited_maxt_c1b_v1/candidate_feature_consumer_bootstrap_asof_20261031T0531Z.json`.
Continue monitoring its durable consumer ledger for post-bootstrap source
objects. The first live poll, sequence 290 at `05:32:30.810Z`, returned HTTP
200 with no new object; PID 8652 durably advanced the cursor at
`05:32:34.693Z` to tail
`bba0eaef12c866df40f067666e7b822e52341a95c3d25b1196746239221a0a8e`. No
post-bootstrap feature batch has been accepted yet; see
`data/derived/ndfd_edited_maxt_c1b_v1/candidate_feature_consumer_cursor_asof_20261031T0533Z.json`.
Any `feature_ready_utc` applies only to the separate
`ndfd_candidate_interval_max_v1` schema; C1+B consumer readiness remains
unmeasured and the feature-test score gate stays closed pending exact settlement
binding and preregistration.

## Do not start or repeat

- Do not treat exact 05:00 as the project's canonical decision point.
- Do not impose raw `max_temp_so_far_f` or a post-hoc buffer as a hard floor.
- Do not use the legacy Open-Meteo rolling ridge as a causal benchmark.
- Do not reuse the shifted weather-bracket formulas `1-S(c-1)`,
  `S(f-1)-S(c)`, and `S(f)`.
- Do not adopt NBM globally or at KDEN from the exposed development result.
- Do not promote KSEA residuals from the exposed exact-05 result.
- Do not promote corrected Residual V1 without fresh confirmation.
- Do not treat the 392-row Innovation V2 diagnostic or nine-row NBM ridge result
  as a complete corrected-window experiment.
- Do not rerun immutable V6 full history for ordinary feature additions.
- Do not launch paid/cloud collection without the applicable approval and cost
  boundary.

The previous queue is preserved at
`docs/archive/NEXT_ACTIONS_pre_2026-09-07.md`.
