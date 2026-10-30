# Next Actions

Status: **CANONICAL ACTIVE QUEUE**
As of: **2026-10-30**

This file contains only active, dependency-ordered work. Detailed history belongs
in research reports and the archive.

## Active workers

| Priority | Task | Branch | Completion condition |
|---:|---|---|---|
| 1 | Additional forecast collector | `codex/additional-forecast-collector-v1` | live real-source smoke, forced interruption/resume, corruption recovery, idempotence, endurance test, measured runtime/storage estimate, and safe launch recommendation |
| 2 | NDFD edited MaxT C1+B source capture | `codex/ndfd-edited-maxt-c1b-v1` | source-only capture of 75 complete event-local dates, verified object/ledger audit, and report of coverage gaps and measured storage; no model score in the collection task |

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
Choose it from new evidence produced by the active source investigations; the
NDFD one-day receipt audit is availability evidence only and is not a reason to
score yet.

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

10. **Complete the NDFD source-only capture, then preregister its feature test.**
    Use local successful-GET receipts for as-of eligibility; never substitute
    archive `LastModified`. Keep the task #12 historical CLI settlement audit
    bound to its frozen events. For each prospective contract, capture and
    hash-bind the exact event rule and version, then bind its named station,
    settlement source, outcome record, measurement method, and revision path.
    The latest observed poll (sequence 159) completed at
    `2026-10-30T04:06:06.172Z` with HTTP 200 and no new object among eight
    product keys. Do not restart the existing collector or remove its lock.
    Full parser audit at 03:54Z passed for 51 objects / 159,245,724 bytes on
    the 157-entry ledger; the subsequent hash-only audit passed with 159 ledger
    entries as of poll 158 and 160 entries as of poll 159, with the same 51
    verified objects / 159,245,724 bytes. The latest ledger tail is
    `cba2061063017c45a5bdbf53a1016fab08b39bd77b379217e7ac379f14c878ed`.
    Five Oct 29 Modern Standby gaps remain. Poll 155's new object was
    `YGUZ98_KWBN_202610300346`, received at `03:51:03.054Z` (3,108,153 bytes;
    SHA-256 `a2beee0eb57dcd84aefc934d97d3600191ea9572d7046ed288760bab85a458ad`).
    Metadata-only check of the exact Oct 31 event tickers at 03:49Z returned
    HTTP 404 for all eight; no quotes, payouts, or outcomes were requested.
    Its timestamped manifest and method are recorded in `SOURCE_FEASIBILITY.md`.
    Five Oct 29 keys missed during Modern Standby remain explicit gaps.
    Snapshot `interval_alignment_asof_20261030T035309Z.jsonl` (SHA-256
    `b382aa89ef4968939f9535ea1e64c89094ffc49c772519a249ca28cc9fd2770b`)
    maps 1,224 rows across Oct 29–Nov 1 (344/408/408/64); all are unambiguous,
    with no cross-date or LST-midnight rows. Across 50 transitions, 22/1,024
    comparable station-band values changed in six transitions. Oct 30 receipt
    timing is 408/408 before interval start, none during or after; receipt-to-
    end is 20.149152–44.465651 hours (median 33.382697). Among 51 objects, 17
    local GET receipts preceded the GRIB reference time by 1.16–16.75 minutes;
    local receipt remains the as-of cutoff. Storage estimates remain 11.24 GB
    at the historical median rate and 12.16 GB conservatively, below the 20 GB
    cap. Exact event rules, settlement-source/revision binding, authorized TWC
    access, and task #12 settlement lineage remain open. Source-only; no
    predictive score or market comparison. The selected interval was before,
    during, or at/after the decision in 44, 378, and 34 of 456 rows,
    respectively; preserve interval bounds and phase if this source advances
    to feature testing. Full audit
    `data/derived/ndfd_edited_maxt_c1b_v1/capture_audit_asof_20261030T035406Z.json`
    SHA-256 `6901773e3ee68f3f4df5ffc0def36a5aad9ee1780dbbaba3c4938bfa54128d62`;
    cycle-clock audit
    `data/derived/ndfd_edited_maxt_c1b_v1/grib_cycle_clock_audit_asof_20261030T035406Z.json`
    SHA-256 `4672d9eb707b1891a32a4ea83cf45fe523345446e93f36c855175e36f37ecf06`;
    timing artifact
    `data/derived/ndfd_edited_maxt_c1b_v1/receipt_interval_timing_asof_20261030T035406Z.json`
    SHA-256 `2882e7ad911df11964c9bb90cc5ba10d3b7f8980726796006740813b5f22603d`.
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
