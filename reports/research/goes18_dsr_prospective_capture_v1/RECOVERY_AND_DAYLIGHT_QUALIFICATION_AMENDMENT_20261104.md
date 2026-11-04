# Recovery and daylight qualification amendment

**Recorded:** 2026-11-04, before resuming the prospective collector or inspecting
any daylight receipts.

## Purpose and preserved scope

This amendment records a safe recovery procedure for the existing task-34 run
and a capped source-quality gate requested by the project coordinator. It does
not replace the original registration, change its eight station windows, allow
full-object downloads, raise the 8 GB transfer cap, extend the
2026-11-13T08:00Z stop, or authorize labels, forecasts, market data, model
scores, or trading claims. Task #26 remains read-only to this work.

The existing run stopped after poll 96 at 2026-10-31T06:18:47.850Z. Its lock
file named PID 35384, which is absent. Seven DSR objects had accepted receipts;
two later objects were marked terminal after `PermissionError [WinError 5]`
replacing the local `budget_state.json`. The failure happened before a
`transfer_reserved` event and before the range response body was requested.
The current ledger therefore ends without claiming the collector is active.

## Persistence repair

The append-only ledger is the durable reservation authority. Before every
range or listing response body, the collector must append and fsync a
`transfer_reserved` event for the maximum requested bytes. It may advance the
in-memory counter only after that journal append succeeds. The JSON budget
snapshot is replayable: if it is behind the journal, restart reconstructs the
larger charged reservation and rewrites the snapshot. If the snapshot write
fails after the journal append, the request is still not issued and the bytes
remain charged. If the journal append fails, the counter remains unchanged and
the request is not issued.

Atomic replacement retries only transient access/sharing errors, five times
with bounded backoff. A persistent lock stops the request path; the collector
does not delete the destination and does not fall back to copy-and-delete.
Temporary files are cleaned up. The original `run_config.json` script hash is
preserved; a recovery ledger event records the active recovery-code hash.

Only the two object keys with the verified old `budget_state.json` WinError 5
signature may be reopened, and only once, after confirming that neither has an
accepted receipt and that its attempt limit remains available. All other
terminal records remain untouched. The one-shot recovery mode makes no source
request. The normal collector resumes only after focused persistence and
recovery checks pass.

## Capped daylight qualification gate

The source-only preflight sample has two strata, both drawn from unique
accepted GOES-18 Full Disk DSR scans listed after the preflight is armed:

- the first 12 scans where all seven geometry-eligible station centers meet
  the strict good-quality geometry below;
- the first 3 scans where at least one of those seven centers has
  `65° ≤ SZA ≤90°`, before it enters the strict good-quality stratum.

The collector stops making source requests when both strata are complete, and
stays stopped while the audit is evaluated. It preserves all eight station
windows in each sample, so KBOS's station-center LZA above 70° is reported as a
production-only geometry case alongside the seven strict centers. Scans before
the recovery time are not range-downloaded, except the two explicitly
reopened local budget-write failures; other excluded objects are ledgered as
stale for this preflight. This avoids spending the daylight cap on a multi-day
backfill whose local receipt time would be too late for the prospective gate.

No more than 64 MiB of additional reserved DSR range bytes may be used for the
preflight. Listing responses remain charged to the original 8 GB run cap. The
range cap is enforced before each body; if it is reached before both strata
are complete, the sample is insufficient and the collector stops.

Task #35's bounded angle audit established that the four named
`retrieval_*_zenith_angle` and `quantitative_*_zenith_angle` values in the
examined product are scalar thresholds, not per-pixel grids. Therefore this
gate stratifies by approximate frozen station-center SZA/LZA calculated at
scan midpoint, and separately counts raw per-pixel DQF and DSR values. It makes
no per-pixel angle claim.

The strict good-quality geometry stratum requires station-center LZA ≤70°,
solar elevation >25° (equivalently SZA <65°), and SZA ≤70°, following the
current GOES-R PUG. A station-scan is classed as usable only when at least 13
of its 25 window pixels have DQF=0, raw DSR not equal to the declared fill
value, and a finite decoded flux. The 13-pixel minimum is a majority-window
availability rule for this qualification audit; it is not a model feature or
a universal project threshold.

**Pass:** at least 6 of the 7 station centers that can meet the strict LZA
condition have a usable window on at least 9 of the 12 strict scans. At least
9 of those 12 accepted scan receipts must also have local retrieval completion
no more than 600 seconds after scan end, the nominal 10-minute product
interval. Report DQF, nonfill flux and receipt timing separately for the three
SZA-edge scans. Report scan-end-to-first-local-listing and
scan-end-to-accepted-retrieval separately; these are local observation times,
not NOAA first-publication latency or proof of availability at a trading
decision.

**Stop:** if the range cap is reached before 12 strict and 3 SZA-edge scans,
fewer than 6 of the 7 stations meet the 9-of-12 usability rule, or fewer than
9 of 12 strict receipts meet the 600-second retrieval rule, fail the source
preflight, stop collection scale-up, and do not score a candidate feature.
Report each station and each scan. Preserve `70° < LZA/SZA ≤90°`
production-only geometry and `SZA >90°` nighttime separately; neither counts
toward the strict pass. Passing only permits continuation of the already
bounded task-34 source capture. A future model evaluation still needs its own
registration and the event/settlement prerequisites.

This is a scoped source-availability threshold, not evidence of incremental
weather skill or market value. The 12 scans are repeated observations, not 12
independent weather cases.
