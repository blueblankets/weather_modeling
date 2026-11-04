# Project Status

Status: **CANONICAL CURRENT STATE**
As of: **2026-09-11**
Integrated baseline: documentation authority and fixed-LST settlement-window repair

This file answers what is true now. Branch results are labeled separately from
work integrated into `main`.

## Parallel experimentation infrastructure (branch, not integrated)

As of 2026-10-28, `codex/multi-agent-experiment-safety-v1` adds a lightweight
local SQLite task board, machine-readable experiment preregistration, protected
input/candidate checks, and a **mock-only** sealed-evaluator contract with
version rotation. The project-science snapshot below remains dated 2026-09-11;
this infrastructure changes no model, label, benchmark, historical claim, or
live trading permission. See `WORKFLOW.md` for the startup and audit gates.
The board is coordination rather than evidence, and a real sealed holdout is
**not provisioned**. A separately authorized, credential-isolated GCS/CI
evaluator is the outstanding integration dependency; no paid deployment was
initiated.

## Objective

Build a point-in-time, settlement-aligned intraday probability distribution for
Kalshi daily-high temperature contracts. Freeze weather predictions before
comparing them with executable Kalshi prices. Production promotion ultimately
requires prospective execution evidence.

No production-approved weather model or verified executable trading edge exists
yet.

**Branch-only update, 2026-11-03 (not integrated into `main`):** Researcher 5
`codex/researcher5-nonlinear-c1b-v1` task #42 has a single predeclared
development-only nonlinear C1+B result on 42,657 exposed rows: equal-station/date
CRPS delta −0.016888°F (registered 95% CI [−0.021513, −0.012289]°F).
Independent auditor Researcher 6 (#46, `3cd2758`) reproduced the original
results but found preregistration compliance **FAIL** because the registered
out-of-sample ridge residuals were actually fitted in-sample. Accordingly #42
is **REJECTED as the registered hypothesis** and cannot be promoted. Three folds regress, historical source
availability is modeled rather than receipt-certified, the outcome is an ACIS
proxy, and the original first-stage residual target is in-sample despite
the registry describing it as out-of-sample. An experimental frozen shadow
overlay exists on its branch with source-receipt and fixed-LST checks; the
source-certified 29-feature producer is still absent. It has **zero** eligible
fresh confirmation dates and status `INSUFFICIENT_COVERAGE` (target 75).
No change to accepted baseline or production/trading status. See
`reports/research/researcher5_nonlinear_c1b_v1/FOLLOWUP_AUDIT_AND_SHADOW_REPORT.md`.

**Branch-only Researcher 5 follow-on, 2026-11-03 (not merged):** New task #51,
`codex/researcher5-hrrr-path-gate-v1`, was precommitted at `ac28830` before the
only development score. A fixed physically gated, HRRR future-path correction,
learned solely from earlier B calibration rows with test-time label availability
checked, improves frozen B equal-station/date CRPS from 0.91372024°F to
0.89777153°F (delta **−0.01594872°F**, 95% station/date bootstrap CI
[−0.02037756, −0.01172661]°F) on all 42,657 originally exposed keys.
Six of eight stations improve; KDEN/KSEA deteriorate, and 11 folds regress;
numerical development station/tail gates still pass. A separate 7-date-block
bootstrap CI [−0.02194, −0.01091]°F also excludes zero. Status **development
scored, advance only for genuinely fresh independent confirmation**, not
operationally eligible. Source receipts and exact settlement are uncertified;
no real B+A accepted-event producer exists, so no new confirmation dates or
model promotion. The shadow model transfer is expressly untested as the exact
OOF candidate. Frozen C1+B remains unchanged. Full report:
`reports/research/researcher5_hrrr_path_gate_v1/REPORT.md`.

**Researcher 5 #56 follow-on — REJECTED (branch only, not merged).** Newly
registered signed HRRR issued-path × global-forecast disagreement center head
on the original 28 frozen C1+B folds produced candidate-minus-B equal-station/
date CRPS **−0.002506°F** (95% date CI [−0.004850, −0.000374]°F), versus
the predeclared practical target −0.010°F. Only 5/8 stations improved; KSEA's
station CI is entirely positive and a 7-date block CI crosses zero. All 42,657
B decisions were retained; no operational update is warranted. A critical
prescore source-lineage gap was repaired by a *label-free*, exact 62,472-key
HRRR forecast cycle and signed path reconstruction from pinned local caches.
This certifies historical assumed-cycle consistency, not actual receipt times
or exact settlement outcomes. The initial run was stopped before any artifact;
only one source-certified-as-historical complete development score is retained.
See `reports/research/researcher5_hrrr_signed_geometry_v1/REPORT.md`.

**Researcher 5 #63 no-fit NWP forecast-geometry experiment — REJECTED.** On
the same 42,657 SHA-pinned B decisions / 28 original OOF folds, a fixed
equally weighted, member-mean-centered mixture of HRRR/GFS/GEFS forecast
remaining-high locations (0.5 damping, same original B logistic component
scales) **worsened** balanced weather CRPS 0.913720°F → 0.929792°F:
**+0.016072°F** (95% date-bootstrap CI [+0.011685,+0.020476]°F).
Zero of eight stations improved; 24 of 28 folds worsened, seven-date-block CI
also favors original B. The original B center is unchanged and p99 CRPS tail
improves, but all four 65/75/85/95°F Brier thresholds worsen and late-day
mean scores degrade sharply. The preregistration and scorer were committed
before the single score, no additional data gathered. No model promotion or
further retrospective tuning. Full report:
`reports/research/researcher5_nwp_ensemble_dress_v1/REPORT.md`.

**Researcher 5 #64 split-calibration HRRR reliability gate — REJECTED.**
Precommitted registration `c21069d` and scorer/tests `dc6702c` before fitting;
all original 28 frozen B folds and 42,657 exact keys retained. The new head
fit only on early calibration dates T and was activated only after last-ten-date
validation V. Nine folds activated, 19 used exact B; balanced C1+B CRPS
0.91372024°F versus #64 0.90499904°F (−0.00872121°F, 95% station/date CI
[−0.01105025, −0.00640314]°F). This improves six stations and limits
adverse folds to one but **fails the unchanged −0.010°F practical gate**.
Historical same-cycle forecast identity remains assumed, not true receipt
certification; zero fresh accepted B+A events or authoritative outcomes exist.
No model promotion, source collection or update to operational C1+B. See
`reports/research/researcher5_hrrr_calibration_split_v1/REPORT.md`.

**Researcher 5 #68 issued-HRRR supplemental cloud/moisture forecast-path
experiment — REJECTED (separate clean branch, not merged).** The complete
historically assumed-available HRRR temperature+HRRR_supp cloud/dewpoint path
sources were pinned from the existing original Stage1 caches at 62,472/62,472
original physical decision keys; no additional forecast was collected.
Registered weather CRPS delta versus frozen C1+B was **−0.00897988°F**, date
95% CI [−0.01114865,−0.00689434]°F, 6/8 station improvements, but 9/28
regressing folds and KDEN/KSEA point losses. It **fails the unchanged −0.010°F
minimum**. The saved 42,657-row score independently passed a no-fit arithmetic
audit; its post-save diagnostic print failed with an obsolete field key and the
original result was deliberately not rerun. Final report on clean pushed branch
`codex/researcher5-hrrr-cloud-moist-path-v1` at `dbc233c`.

**Researcher 5 #71 issued-HRRR hourly-temperature heating-rate experiment —
REJECTED (branch-only, not merged).** Its distinct protocol was committed at
`3f29489` **before #68 outcome access**. On the 28 original B folds/42,657
keys, frozen B 0.91372024→candidate 0.90630700°F, **−0.00741325°F**,
95% station/date CI [−0.00922434,−0.00569985]°F. Six stations improve,
KDEN/KSEA regress slightly, 9/28 folds regress and all original tail/station
gates pass, but the practical −0.010°F rule **fails**. Only 12,604 keys use
the new source-confirmed-as-historical hourly head; the other 30,053 are exact
B fallback. Prescore source proof covered 62,472 original keys (47,128 have
3-hour consecutive forecast temperature geometry). Source issue times are
historically assumed, not actual receipt-certified; settlement labels remain
ACIS proxy. An initial partial scoring invocation was interrupted in memory
before saving, then the frozen scorer was rerun to complete; this is a
**one-attempt governance deviation** explicitly documented in the report,
not an independent confirmation. No correction, operational B change or
model promotion. Separate R5-native accepted-ledger/SHADOW_RUN attestation
at `4cc68f9` is tested research-only plumbing; #21 real receipts and #11
authoritative outcomes still absent. Full #71 report:
`reports/research/researcher5_hrrr_thermal_curvature_v1/REPORT.md`.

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
| Settlement-aware discrete probability head | branch from corrected benchmark integration | **NEXT CONTROLLED EXPERIMENT** — preserve C1 center and row eligibility; isolate adaptive distribution value before changing location |

## Completed isolated work awaiting audit or integration

| Branch | Head | Decision state |
|---|---|---|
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
