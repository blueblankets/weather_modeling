# GOES-18 DSR Prospective Capture and CSM Overlap Audit

**Researcher:** Cumulattice (Researcher 2)
**Board task:** #34
**Branch:** `codex/goes18-dsr-prospective-capture-v1`
**Base:** `f5809fa72bc31045b8a02e027a9c48456351953e`
**Experiment ID:** `goes18_dsr_prospective_capture_v1`
**Scope:** source receipts and unscored coverage only

## Research question

Can receipt-timed GOES-18 Enterprise Downward Shortwave Radiation at Surface
(DSR) provide sufficiently fresh, high-quality daylight observations at the
eight frozen airport windows to justify a later causal forecast ablation, and
does its accepted coverage overlap the already-running GOES-18 Cloud Mask
(CSM) stream?

## Falsifiable hypothesis

The existing C1+B location model has no observed shortwave-flux feature. It does
use forecast cloud amount, solar elevation, temperature trajectory and
additional forecast guidance. The root-cause audit finds that large center
misses account for most of the increase in the C1-versus-market RPS gap. A
recent DSR retrieval could add information about realized daytime solar
attenuation and heating that the forecast fields did not anticipate. If that
information is causal, timely, spatially representative and not already
subsumed by CSM and HRRR cloud inputs, it could help correct some large daytime
center errors and thereby improve later Kalshi bracket probabilities.

This is a **plausibility hypothesis**, not an established effect. DSR is an
ABI-derived retrieval that shares upstream cloud, reflectance, aerosol,
surface and atmospheric inputs with other ABI products. It is not an
independent ground radiometer, and it may simply re-express information already
present in the active CSM stream or C1+B.

## Why this direction, and why only a source trial now

The authoritative corrected benchmark is C1 RPS 0.08820 versus normalized
Kalshi midpoint RPS 0.05654 (gap 0.03166) over 31,412 decisions, 840
station-dates and eight stations. The gap grows from 0.00307 when center error
is at most 0.5°F to 0.08523 when it exceeds 2°F. This establishes where a
center-information source might matter, but not that DSR will help. Current C1
already contains HRRR supplemental cloud percent and solar position, and the
V5 work also uses forecast and observed temperature-state variables. Therefore
the only novel candidate here is **receipt-timed, local observed ABI-derived
surface flux**, not another cloud forecast or a re-labeled CSM state.

The source screen (#32) found one daytime sample with DQF=0 throughout seven
stations' 5×5 windows and degraded DQF throughout KBOS. The range-read audit
(#33) then reproduced all eight 5×5 raw DSR and DQF windows exactly against a
full-object parse using 5.36% of that one object's bytes. Neither result
establishes first-public availability, stable coverage or forecast value. A
capped prospective receipt audit is the cheapest next discriminator.

Other promising directions are already owned or blocked: CSM transition work
is active in #16 and #26; MRMS capture/adapter work is active in #28–#30;
neighboring METAR innovations and forecaster-edited NDFD guidance are active in
#5 and #13. The settlement-operator task #12 is rejected and the replayable
event producer #21 is blocked. I will not duplicate those streams or score a
candidate before those evaluation dependencies are repaired.

## Collection and overlap scope

- Source: public NOAA GOES-18 `ABI-L2-DSRF` Full Disk Enterprise objects.
- Grid: the eight frozen task #32 airport pixels and their 5×5 windows.
- Time: one object at a time, 60-second object-list polls, ending
  `2026-11-13T08:00:00Z`; record the actual start at launch.
- Network ceiling: 8 GB of transferred response bytes; no more than one object
  in flight; range-read station windows only; no silent full-object fallback.
- Disk preflight: approximately 321 GB free on C: at the preflight, far above
  the 8 GB transfer ceiling. Recheck immediately before launch.
- Capture fields: scan start/end, object key, list request and completion times,
  last poll that did not list the key, first local listing time, retrieval
  start/end, ETag, object size, every range/status/Content-Range/byte count and
  payload hash, parser/config identity, raw packed DSR/DQF values, decoded
  values/units, missingness and terminal state.
- Availability language: `first_listed_at` is the first time this collector
  observed the object. With polling it is interval-censored; it is not NOAA's
  exact publication time or proof of when any market participant could first
  retrieve the object.
- Quality: preserve every raw DQF value. DQF=0 is the eligible “good” subset
  for future consideration; degraded or invalid pixels remain receipts but
  cannot silently enter a future feature. Do not use global DQF percentage
  attributes as a substitute for per-pixel flags.
- Overlap: compare only identity-bound public #26 CSM receipts for matching
  scan IDs, receipt windows and stations. Do not inspect, stop, alter or copy
  the active #26 collector. If its receipts cannot support a matched comparison,
  report overlap as unavailable rather than inferring it.
- Raw data: keep outside Git; commit code, compact receipts/manifest, hashes and
  summary artifacts only. Retain explicit retryable, missing, expected-dark,
  rejected and terminal-failure states.

## Source-only preregistration and gates

Board task #34 is the preregistration for this **capture/coverage audit**, not a
model-scoring registration. The frozen source question, station window, poll
cadence, transfer cap, stop time, overlap boundary and prohibited inputs are
recorded above and in the board task. There is no repository experiment-registry
CLI or registry directory in this checkout; the task ID, experiment ID and
committed preregistration form the durable registration for this non-scoring
source stage.

Before any sustained run, the collector must pass a live production-entry-point
smoke with a real object, nonempty parsed windows, identity/hash checks, forced
stop and resume, corruption rejection, and idempotent rerun. It must have an
append-only recoverable ledger, atomic object receipts, lock against competing
instances, rate-limited retries, deterministic output, exact coverage summary,
and a tested 8 GB hard cap. Commit and push the recoverable collector before
launch. No run begins unless measured transfer/storage and retry estimates fit
the cap.

Capture passes its narrow feasibility objective only if it safely produces
identity-verified local receipts and a reproducible accounting of accepted,
retryable, expected-dark, missing and terminal states through the end time.
Coverage or DQF weakness is a valid negative result. Any HTTP, parser, hash,
range, packed-axis or cap invariant failure stops the run pending repair.

## What would falsify the scientific premise

Reject or defer a later DSR feature experiment if DSR objects are routinely
listed too late for relevant remaining-heating decisions, if good-pixel coverage
is too sparse or biased by station/solar angle, if DSR's time series is
effectively redundant with the CSM/HRRR cloud state, or if DSR does not improve
center error and full-distribution scores on a frozen, leakage-safe evaluation.
An apparent benefit driven by daylight/station selection, DQF degradation,
post-decision receipts, an airport-pixel representativeness artifact, or
exposed-date tuning is also a rejection.

The subsequent model experiment, if justified, needs its own committed
registration with C1 frozen, causal accepted-receipt rules, training/visible
development folds, station-date grouping, ablation versus CSM and existing C1
cloud fields, primary proper score, center-error and station/regime safety
gates, limited search budget and explicit rejection conditions. It must wait
for the exact settlement/event-producer dependencies, freeze weather forecasts
before market comparison, and use a clean evaluation design. No market prices,
labels, probabilities, candidate scores, or edge calculations are in scope for
this capture task.

## Economic pathway and stop rule

The possible path is DSR receipt → causal update to the remaining-heating state
→ better C1 center conditional on daylight/cloud regime → better integer
settlement bracket probabilities → later executable-price comparison after
fees, delay, fills and risk. Each arrow is unproven except that large center
misses matter to the historical informational RPS gap. If source receipts are
not timely/usable or the later frozen ablation does not improve station-date
held-out RPS without material center/station regressions, stop the DSR family.
No trading value or profitability is claimed by this work.

## Source and governance limitations

The current GOES-R guide describes DSR Full Disk Mode 6 at ten-minute cadence
and instantaneous W/m²; the GOES-18 full-validation documentation places the
Enterprise product on a 2-km grid and describes daytime-only retrievals.
Actual object receipt timing and usable daylight coverage remain unknown.
Ground-validation statistics from SURFRAD/SOLRAD cannot be transferred to the
airport pixels without station-level evidence. The product's indirect retrieval
and shared ABI inputs make redundancy a core risk. Preserve the generic NetCDF
“approved users only” attribute in receipts alongside NOAA NODD's public-data
policy statement; do not silently erase or reinterpret that conflict.

## Local evidence consulted

See [`source_register.md`](source_register.md) for the claims and caveats from
the root-cause audit, V5 model, fixed-LST settlement audit, GOES-18 feasibility
screen, range-read audit and authoritative external sources.
