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

## Authorized controlled model experiment

1. **Freeze C1 and isolate an adaptive discrete settlement head.**
   Use the authoritative corrected RPS `0.08820`, identical C1 centers, folds,
   labels, and row eligibility. Fit integer-settlement probabilities with only
   causal weather, observation, trajectory, forecast-state, station, and regime
   inputs. Evaluate late-day calibration explicitly and reject the candidate if
   pooled improvement hides material station regressions.

2. **Change the center only after the head result is frozen.**
   Preserve the accepted head and separately test a station-aware center using
   existing forecast/LAV/observation trajectory evidence. Report head-only,
   center-only, and combined effects without adding oracle fractions.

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
    The latest poll (sequence 151) completed at `2026-10-30T03:30:59.504Z`
    with HTTP 200 and no new objects; seven product keys were listed. The
    existing collector lock still names PID 5548, and the successful poll
    record confirms activity at 03:30:59Z. Do not restart the collector or
    remove its lock. The latest full parser audit, completed at 03:27Z, passed
    for 50 objects / 156,137,571 bytes over the then-current 151-entry ledger
    (tail `8a42759327a182afa96736679f8de39649c8af5c2fd270d736b49897063e6d7a`).
    Poll 151 added only a no-object poll record; the current 152-entry ledger
    tail is `fa3853a448f08177a1c4b147cef9665da9a91617194e661cf8a8552647b5f1dd`,
    and the audited 50-object set is unchanged.
    Five Oct 29 keys missed during Modern Standby remain explicit gaps.
    Snapshot `interval_alignment_asof_20261030T032700Z.jsonl` (SHA-256
    `a73d347cb3843f865f126787943197a7d405a3a2001787ad7199fd4c967bcce7`)
    maps 1,200 rows across Oct 29–Nov 1 (344/400/400/56); all are unambiguous,
    with no cross-date or LST-midnight rows. Across 49 transitions, 22/1,000
    comparable station-band values changed in six transitions. Oct 30 receipt
    timing is 400/400 before interval start, none during or after; receipt-to-
    end is 20.734280–44.465651 hours (median 33.382849). Among 50 objects, 16
    local GET receipts preceded the GRIB reference time by 1.16–16.75 minutes;
    local receipt remains the as-of cutoff. Storage estimates remain 11.24 GB
    at the historical median rate and 12.16 GB conservatively, below the 20 GB
    cap. Exact event rules, settlement-source/revision binding, authorized TWC
    access, and task #12 settlement lineage remain open. Source-only; no
    predictive score or market comparison. Full audit
    `data/derived/ndfd_edited_maxt_c1b_v1/capture_audit_asof_20261030T032700Z.json`
    SHA-256 `6f8c16b6323e17eab8e362a67c41a72765d7ebdfe190cd2ef87c4ede4d354fc2`;
    cycle-clock audit
    `data/derived/ndfd_edited_maxt_c1b_v1/grib_cycle_clock_audit_asof_20261030T032700Z.json`
    SHA-256 `4fb101fb5e20998d2fb8fedc9f38fc5a28810bc377ac7a0000543ae69782bdaf`;
    timing artifact
    `data/derived/ndfd_edited_maxt_c1b_v1/receipt_interval_timing_asof_20261030T032700Z.json`
    SHA-256 `47925845e189732bfe222bd2bc9c198f25ab2a5731283578987356a7e77d001e`.
    See `INTERVAL_ALIGNMENT_AUDIT.md` and `SOURCE_FEASIBILITY.md` for methods
    and the bounded interpretation.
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
