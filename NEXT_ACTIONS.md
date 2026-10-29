# Next Actions

Status: **CANONICAL ACTIVE QUEUE**
As of: **2026-10-28**

This file contains only active, dependency-ordered work. Detailed history belongs
in research reports and the archive.

## Active workers

| Priority | Task | Branch | Completion condition |
|---:|---|---|---|
| 1 | Additional forecast collector | `codex/additional-forecast-collector-v1` | live real-source smoke, forced interruption/resume, corruption recovery, idempotence, endurance test, measured runtime/storage estimate, and safe launch recommendation |
| 2 | Aviation neighbor METAR V1 | Owner branch `codex/aviation-neighbor-metar-v1-repo`; supplemental audit `codex/aviation-neighbor-metar-v1` | complete the 24-hour capture and integrity/resume audit. Latest read-only output cycle 5977428 finished at 23:01:07Z; this audit makes no claim about PID liveness or termination. The ledger contains 367 pre-manifest rows and 374 session rows across 65 stations; all eight targets appear, but six graph stations do not. All post-manifest raw coded times match API `obsTime`; the ten mismatches remain pre-manifest only. Two earlier >20-minute polling gaps remain unresolved. Numeric cycle ID 5977426 is absent, consistent with the five-minute epoch-bucket formula. Cycle 5977428 recovered one HTTP 504 with a successful same-group retry, but this is not a forced-resume test. Before scoring, owner must freeze source/QC and historical availability. The conservative GHCNh archive candidate is exact ICAO FM15/FM16, source 223, quality 1 (documented as USAF SWO / Good), but does not prove decision-time availability. No score yet; retain the 75-date prospective confirmation gate. |
| 3 | Prospective paired weather-market confirmation stream | `codex/prospective-paired-weather-market-confirmation-v1` | replace the infeasible C1+B V1 window only with a new predeclared prospective window after live input production and station-specific settlement binding pass; capture exact-key quotes and receipt times; finish with certificates or explicit NO-GO. Current audit: 48/48 public orderbooks returned, but no paired weather keys or bound labels. |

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

5. **Resolve station-specific ASOS reconstruction and payout revisions.**
   General NWS guidance now defines the daily CLI high as the maximum of
   minute-updated rolling five-minute averages over 00:00–23:59 LST. Compare
   Page-2 inputs and a reproducible rolling-average reconstruction with DSM/CLI
   versions for each settlement station; audit QC and post-settlement revision
   handling against captured payouts. Page-2 archive presence alone does not
   prove first availability. Do not certify a hard lower bound or exact label
   before those station-specific checks pass. See
   `reports/research/asos_daily_high_operator_audit_v1/REPORT.md`.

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

## Aviation neighbor METAR V1 queue

1. Allow the bounded 24-hour capture to finish. Audit source hashes, station coverage, response limits, duplicate handling, restart/resume, and measured storage; keep the ignored raw data local. The latest read-only snapshot is `aviation_neighbor_metar_v1/AWC_CAPTURE_LINEAGE_AUDIT_20261028.md`; its 23:01:07Z follow-up records 741 unique rows (367 pre-manifest, 374 session rows) across 65 stations and all eight targets. All 374 post-manifest raw coded times match API `obsTime`. Two earlier polling gaps and six graph stations without a post-manifest row remain unresolved. Cycle 5977428 recovered an HTTP 504 through a successful same-group retry; this does not demonstrate forced-interruption resume. The numeric gap from 5977425 to 5977427 is consistent with the five-minute epoch-bucket ID formula and does not establish a missed poll.
2. The GHCNh station identity and raw coverage audit is recorded in `aviation_neighbor_metar_v1/GHCNH_SOURCE_AUDIT.md`. It cross-checks 61/71 graph IDs through exact `ICAO-<code>` observation source IDs; eight candidate 2026 files return 404, KAUD's candidate has no temperature/dewpoint/wind rows, and K1YT remains unmatched. A conservative archive-presence candidate now has documented source/QC semantics: exact ICAO FM15/FM16, source code 223, quality code 1. The owner must decide whether to freeze this subset and still must define permissible development-time availability; archived records do not prove local first capture. MADIS's saved-real-time METAR archive is a possible source to inspect. Its surface overview says datasets can be retrieved from first-ingest time, but v4.7 notes describe receipt-time filtering as real-time only, archive output lacks a receipt-time field, and registered-user archive access is by request. Verify this interface only if the experiment owner already has authorized archive access; otherwise retain the existing `NO_SCORE` gate for retrospective development. See `aviation_neighbor_metar_v1/MADIS_ARCHIVE_FEASIBILITY.md`; do not score until the owner freezes a mapping that meets the causal contract, and never substitute stations or relax the gate. The latest observed owner output finished at cycle 5977428, but process liveness and 24-hour completion remain unverified; confirm ownership before any resume or restart.
3. Build the three predeclared neighbor features against the frozen station graph. Require exact row-key parity with C1+B, preserve missingness, and impute only inside training folds.
4. Run the all-eight-station development gate on the same keys and folds as C1+B. Report station-level results and confidence intervals. Do not add market data to weather fitting or scoring.
5. If the candidate passes development, keep prospective collection active for 75 complete dates within the frozen 90-day confirmation window. Retrospective archive records without audited first-availability lineage cannot substitute for this confirmation.
6. Compare with executable Kalshi prices only after the weather candidate and confirmation set are frozen.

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
