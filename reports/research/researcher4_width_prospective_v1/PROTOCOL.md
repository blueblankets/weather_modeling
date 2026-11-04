# Researcher 4 prospective shadow evaluation protocol — board #47

Scope: downstream read-only integration of the accepted *C1+B* result from task
#21 and the *frozen #45 width calibration state* committed at `84a7805`.
No weather data is downloaded, collected, repaired, substituted or refitted.
Operational C1+B remains the fallback and is not changed. Researcher 1 retains
ownership of task #11's certified settlement/market confirmation stream.

At protocol creation the frozen C1+B ledger had only a `FREEZE` entry, with
zero real accepted event predictions. June 30 ACIS was historical and July
1–25's earlier sealed holdout was used in other projects. Neither supplies
untouched confirmation. The original C1+B 75-complete-day / 90-day test
schedule from 2026-09-21 is missed and cannot be backfilled honestly.

This successor protocol begins with the **first genuinely accepted, newly
captured** producer event, then starts its 90-calendar-day coverage clock on
the following full calendar day. Within that window it requires **75 complete
dates with eligible paired event forecasts and post-outcome labels at all
eight stations**, and freezes evaluation to the first 75 such dates. It
retains #45's original 0.01 F practical CRPS gain, pooled CI, station, p99
CRPS, and central-90%-coverage safety thresholds. No date or station may be
chosen after seeing its score. Missing accepted events, out-of-support
updates and missing outcome certificates are counted as coverage failures.
Final confirmation scoring occurs only after the 90-day capture window closes
**and seven additional calendar days for outcome publication have elapsed**;
before then, only coverage, chronology, and explicitly nonconfirmatory
diagnostics are available. This prevents late outcomes from changing the
first-75-date selection after a provisional winning score.

Capture reads `SHADOW_EVENT_ACCEPTED` manifests **after** task #21 has
accepted an event. It independently verifies the source receipts, frozen
model identity, exact decision key, producer prediction artifact bytes and
the original B logistic distribution. It snapshots immutable baseline and
candidate survival vectors **before** outcomes, with separate source-ready
evidence and actual local capture time. The candidate only applies to #45's
studied civil-local 15-minute grid from 05:00 to 19:00. All other accepted
events are recorded as `OUT_OF_SUPPORT`, keeping unmodified B probabilities.
Historical or synthetic replay is always flagged diagnostic, never fresh.

The outcome interface consumes a **locally existing** source-bound certificate
generated after a settled climate day, with fixed Local Standard Time day
rules, first public time, local receipt time, final product/version, a parsed
source-extraction artifact reproducing its label and clocks, and a hash of
the original raw artifact. EXACT_SETTLEMENT also requires an independent,
versioned, hash-bound operator/revision proof for each station, including the
three stations whose legacy fixed-LST rule file still says
`UNPROVEN_SOURCE_SEMANTICS`. The frozen rule version remains unchanged;
without future #11 evidence those stations stay unverified. Conflicting
final outcomes are quarantined and not silently replaced. ACIS proxy,
missing source readiness or unverifiable revision semantics cannot be
promoted to authoritative settlement skill.
Weather-only proper score and prospective trade/market evaluation are separate.

Predictions, receipts and outcomes are append-once, fsynced per-key JSON files,
with immutable calibration-state hash, original frozen model hash and source
artifact identities. Repeated identical event IDs are idempotent; conflicting
identities fail closed. Evaluation outputs are immutable snapshot artifacts
keyed by their eligible input evidence hashes. A local timestamp or SHA-256
alone is **not** externally trusted proof of when an event became available;
independent task-owner confirmation and source-ready receipts remain separate
requirements for any credible promotion decision.

An opt-in forward-only shadow runner cannot change the accepted model. A
passed metric gate yields **REQUIRES_INDEPENDENT_CONFIRMATION**, never
automatic promotion or claims of exchange execution advantage.

### Pre-capture clarification after independent read-only review

Before any new accepted producer event was recorded, reviewers identified
three integration defects: the original hardcoded station revision-policy gate
would permanently exclude KAUS/KDEN/KLAX; a sparse subset of captured events
could appear to cover an entire date; and a self-asserted label was not parsed
back from the raw source. We corrected the certification interface above, made
date completeness depend on the full #21 accepted manifest universe for each
station/date, and require at least **80%** of accepted daytime event updates to
fall within the frozen candidate's supported 15-minute grid. Unsupported
events and missing captures are explicitly accounted for. This amendment
changes no #45 model weights or retrospective scores and was committed
before any real prospective forecast/outcome ingestion.
