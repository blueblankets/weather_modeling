# Weather Markets Pipeline

Status: **CANONICAL PIPELINE AND GATES**
Last reviewed: **2026-10-28**

This file describes how work moves from sources to a production decision. It is
not the chronological experiment log and does not own current task priority.
See `PROJECT_STATUS.md`, `NEXT_ACTIONS.md`, and `reports/research/INDEX.md`.

## System boundary

```text
immutable weather sources
  -> point-in-time source tables
  -> settlement-aligned observation/label contracts
  -> causal intraday feature panel
  -> weather-only probability model
  -> frozen out-of-sample distributions
  -> executable Kalshi comparison
  -> prospective fills and risk evidence
  -> production consideration
```

Weather-model development and market-policy evaluation remain separate. Market
prices may benchmark or price frozen weather predictions; they may not leak into
weather-feature fitting unless a separately declared market model is being built.

## Parallel experiments and promotion boundary

These are **coordination gates**, not another research silo. All experiments
target better causal decisions and potential trading value for Kalshi **daily**
weather contracts. Each experiment records `uses_market_prices`,
`produces_market_probabilities`, and `produces_trade_decisions`. Even a
weather-only candidate must be converted to settlement-aligned Kalshi contract
probabilities and assessed for market usefulness. Market inputs must have
point-in-time provenance; a predictive metric and executable trade PnL are
separate claims. For trade claims bind quote age, bid/ask, fees, spread,
availability, latency, and fill assumptions.

**Coordination:** `scripts/coordination/board.py` uses SQLite WAL and atomic
claims, with its database under the shared Git common directory rather than a
worktree. Run `python scripts/coordination/board.py --help` for the board CLI.
Read `board.py directive` and acknowledge the printed SHA-256 using
`board.py ack "<BOARD OWNER>" --sha256 "<PRINTED SHA256>"` before claiming or
advancing work. The shared database trigger enforces the current version;
messages, safe blocker/rejection updates, and task releases remain usable.
The directive coordinates priorities only; it does not revise frozen gates,
retroactively certify source availability or grant access to sealed labels.
Each task references the owning branch, base commit, experiment ID, resulting
commit, and hash-bound artifact paths. The database is live coordination, **not
evidence**; exported Markdown snapshots can be committed for history. Do not
put passwords, labels, private evaluator paths, or credentials in messages.

Quick start (run from the repository or your new worktree):

This example assumes the infrastructure branch has been independently reviewed
and integrated into the starting commit. **Until then, `origin/main` does not
contain these tools**; do not launch agents from that base or merge this branch
without owner review.

```powershell
python scripts/coordination/board.py init
python scripts/coordination/board.py list
python scripts/coordination/board.py create "Specific causal hypothesis"
python scripts/coordination/board.py claim 1 my-agent-id
# From the main repository directory; use a unique branch and folder:
git worktree add -b codex/my-experiment .worktrees/my-experiment origin/main
```

In the new worktree, copy `configs/coordination/experiment_template.json`
into `experiments/registry/<unique-id>.json` and replace all example values.
Set the exact branch/base commit, dataset identities, visible folds, metric,
safety gates, search limit and sealed submission budget. Commit it before
running any development score, then run:

```powershell
python scripts/coordination/experiments.py validate my-experiment-id
python scripts/coordination/experiments.py freeze my-experiment-id
```

After implementing and committing candidate code and its code/config/data
manifests (which must include stable SHA-256 input and reacquisition records),
create a standalone candidate manifest:

```powershell
python scripts/coordination/experiments.py prepare my-experiment-id --prediction-interface kalshi-contract-probabilities --prediction-version v1 --code-manifest path/to/committed-code-manifest.json --config-manifest path/to/committed-config-manifest.json --data-manifest path/to/committed-data-manifest.json
```

The command returns a manifest path under the **shared Git common directory**,
outside version control. A locally authorized mock evaluator can activate an
opaque version with `python scripts/coordination/experiments.py evaluator
activate promotion_v1`, then run `python
scripts/coordination/experiments.py mock-evaluate my-experiment-id
<candidate-manifest-path>`. The result is a synthetic bounded aggregate, **not
a scientific model score**. For a real holdout, transfer the manifest to a
separately authenticated evaluator that owns sealed credentials and server-side
budget/version state; do not give workers access to that execution environment.
Use the board's `status`, `message`, `attach`, and `export` commands to
report progress and archive a snapshot.

**Experiment owner lifecycle:** check `AGENTS.md`, status, and board; claim a
task; create an independent `codex/...` branch/worktree; write a complete
predeclaration under `experiments/registry/<experiment_id>.json`; validate and
commit it before the first score; implement and tune on explicitly visible
development folds; record every result with commit and manifest identity;
reject honestly or request one independent promotion audit. Different model
families and stations can require different frozen safety gates, but each gate
and stopping rule must be declared *in advance*. Once scored, the original
predeclaration cannot be edited. Material changes require a **new** experiment
ID, not a rewritten historical registration.
The local mock submitter conservatively caps requests by both the sealed
submission budget and the declared search limit, but cannot count arbitrary
development model fits performed outside this CLI; owners must log and obey
their full visible-development search limit separately.

**Protected inputs:** canonical native data, settlement/label mappings,
accepted manifests, benchmark/evaluator code, and frozen evaluation folds are
read-only to experiment owners. Derivatives must have new destinations, exact
input hashes, and reacquisition instructions for large external objects. The
local submitter blocks dirty Git trees, uncommitted registrations, changed
protected files, registrations altered after scoring, and spent submission
budgets. These are workflow checks, **not** adversarial security. Local agents
can change local files and therefore must not be granted sealed credentials.

**Sealed confirmation:** `scripts/coordination/experiments.py` defines the
candidate-manifest and mock evaluator contracts. The worker submits only
committed code/config/data identities and an evaluation version identifier;
the separately authorized evaluator independently rebuilds the candidate from
that commit, verifies its benchmark and data identities, enforces the submission
budget, and returns *bounded aggregate statistics only*. Never return dates,
individual predictions, row errors, raw labels, hidden fold boundaries, or
reconstructive artifacts. A locally executed mock only checks interface
behavior: it is **not** sealed. A real holdout must be hosted in a genuinely
private GCS bucket or protected CI job using credentials unavailable to
workers. Provisioning paid cloud resources requires explicit authorization and
a hard cost ceiling; none are configured by this branch. **Default additional
cloud budget: $0.** Before any paid job, the owner must explicitly approve
the project/account, resource type, maximum dollars per run, aggregate budget,
timeout and cleanup plan. Stop rather than exceed a cap. Cloud jobs and
privileged credentials are not part of this local infrastructure.

**Rotation:** the evaluator-only version registry maintains active/retired
versions such as `promotion_v1`, `promotion_v2`; historical identities and
first-exposure timestamps persist. Workers see only an opaque version and
input/output schema, never hidden dates, labels, rows, or storage locations.
The authorized owner selects replacement folds before viewing candidate
performance and matches target stations, local decision clocks, seasons,
weather regimes, and contract types. Do not tune replacement selection against
current candidate scores. Rotate on meaningful exposure/periodic review;
exposed versions stay recorded and cannot be repackaged as fresh confirmation.
For local contract testing only, use `python scripts/coordination/experiments.py
evaluator retire promotion_v1` followed by `python
scripts/coordination/experiments.py evaluator activate promotion_v2`. The
real version registry and its labels must be secured outside worker access.

**Audit:** an independent agent or project owner reproduces key evidence from
locked commits and artifact manifests and reviews causal timing, data identity,
benchmark integrity, changed code, and station/regime regressions before any
accepted result can be promoted. The experiment owner may develop and reject
unassisted; no routine handoff is required. No worker may merge to `main`.

## Stage ledger

| Stage | Purpose | Current gate |
|---|---|---|
| 0. Source inventory | Identify exact products, versions, coverage, licenses, and availability semantics | Existing core families inventoried; additional LAV/MOS work active |
| 1. Immutable bronze | Capture exact source bytes/byte ranges and identities with explicit gaps | Core evidence substantially recovered; source-specific gaps remain explicit |
| 2. Point-in-time adapter | Normalize forecasts while preserving cycle, valid time, availability, source, and output identity | V6 full history complete for 2018-07 through 2026-06 |
| 3. Settlement contract | Define station-specific settlement source, climate day, operator, rounding, QC, and revision semantics | Fixed-LST day membership accepted; measurement-operator and revision gaps remain |
| 4. Causal intraday panel | Join only information available at each decision and aggregate over the correct settlement window | Corrected eight-station V5 panels validated; use the versioned corrected index |
| 5. Weather comparator | Fit/calibrate a compact weather-only distribution under walk-forward isolation | V5 is retrospective comparator only |
| 6. Incremental information | Test forecast diversity, ensemble shape, residual evolution, spatial context, and station-aware effects | NBM global gate failed; exact-05 residual not promoted; additional sources active |
| 7. Locked weather evaluation | Score complete distributions on untouched station-date blocks and exact/qualified targets | Not production-complete |
| 8. Market benchmark | Compare frozen probabilities with historical Kalshi distributions and executable quotes | Corrected C1 midpoint benchmark integrated; executable-price gate remains open |
| 9. Prospective execution | Validate latency, orders, fills, fees, markouts, and risk with no historical fill assumptions | Not started for this candidate |
| 10. Production | Deploy only after explicit user authorization and all prior gates | **NO-GO** |

## Decision-time contract

Decision time is an input event, not a universal clock constant.

The existing research grid has 57 local points from 05:00 through 19:00 at a
15-minute cadence. Exact 05:00 experiments are bounded diagnostics. The intended
live system recalculates when any of these causally accepted events occurs:

- a new station observation;
- a new forecast run becomes available;
- a relevant source correction/revision arrives;
- a market quote changes enough to affect executable value.

Probability recalculation does not require trading. Execution still requires an
edge exceeding fees, slippage, latency uncertainty, and risk constraints.

When building an event-driven panel, preserve station-date as the independent
evaluation unit. Dense updates from one day must not receive the statistical
weight of independent days.

## Source acceptance gate

Every source family must have:

- exact model/product/version;
- cycle and valid-time semantics;
- publication or conservative availability rule;
- immutable URL/object identity and content hash;
- station/grid extraction identity;
- explicit missing-cycle ledger;
- parser/output version and deterministic output identity;
- live production-shaped smoke evidence before an overnight/full run;
- crash-safe resume, corruption rejection, and idempotent rerun behavior.

Unavailable historical forecasts remain missing. Do not fill them with
reanalysis, later forecasts, reconstructed APIs, or another model version.

## Settlement acceptance gate

For each Kalshi series/station, bind:

- exact named settlement source and station/location;
- event date and climate-day timezone/window;
- daily maximum measurement operator;
- rounding and quality-control semantics;
- correction/revision and version-as-of policy;
- payout evidence where available.

Settlement-day valid-time membership uses the fixed Local Standard Time interval
`[event-date 00:00 LST, next-event-date 00:00 LST)`, with an inclusive start,
exclusive end, and a fixed 24-hour duration. Decision clocks remain civil local
time. Apply the versioned fixed-offset rules in
`configs/intraday_settlement_window_rules_v1.json`; do not apply civil-time DST
offsets to settlement membership or fixed-LST offsets to the decision schedule.

An observation-derived value may be a soft feature under an empirically useful
definition. It may be a hard probability constraint only when it is proven to
be a lower bound under the same settlement operator and permitted revisions.

## Panel acceptance gate

- No feature is available after its decision timestamp.
- Observation time and assumed/recorded availability time are both enforced.
- Forecast selection uses only runs available at the decision.
- Forecast valid times are aggregated over the correct settlement interval.
- Missingness is explicit; later rows/runs are never substituted silently.
- Labels are unavailable at prediction time and isolated by fold/embargo.
- Threshold rows reconstruct one coherent monotone distribution.
- Every derived artifact binds its exact inputs, configuration, and producer.
- Every corrected config binds the settlement-window rules path and SHA-256;
  configs without that binding remain historical civil-window reproductions.
- A bounded reconstruction and independent validator prove fixed-LST boundary
  membership, unchanged decision/source-availability gates, and artifact
  identities before scaling.

## Model acceptance gate

- Strong simple comparator defined before candidate scoring.
- Training/calibration/test dates are chronologically isolated.
- Preprocessing and feature learning occur inside folds.
- Repeated intraday rows are weighted/grouped by station-date.
- Primary proper score, effect size, uncertainty, and practical gate are frozen.
- Station/regime results are reported without post-hoc promotion.
- Calibration, tail behavior, missingness, and failure cases are assessed.
- Evaluation exposure is recorded; promotion uses untouched confirmation.
- Independent validation reproduces the score and gate from frozen predictions.
- Integer-settlement heads emit a normalized probability mass function and form
  Kalshi bracket probabilities by summing integer masses. When attribution is
  the experiment's purpose, a frozen head-only comparison precedes any center
  change.

## Market and execution gate

- Weather predictions are frozen before market comparison.
- Exact contracts, bracket boundaries, settlement rules, and quote timestamps
  are bound.
- Executable bid/ask and actual fees replace midpoint or fixed-spread assumptions.
- Maker and taker results are separate; unfilled orders are not profits.
- No-trade behavior and exposure limits are explicit.
- Event-level uncertainty, placebos, and multiple-testing controls pass.
- Prospective order/fill telemetry validates latency and queue assumptions.
- Live deployment requires explicit user authorization.

## Change protocol

- Update this file only when a stage, dependency, or acceptance gate changes.
- Update `PROJECT_STATUS.md` for new results and active state.
- Update `NEXT_ACTIONS.md` for priority changes.
- Add durable interpretations to `DECISIONS.md`.
- Put detailed methods and results in `reports/research/<experiment_id>/`.
- Commit and push documentation with the code/result that changed it whenever
  practical. If concurrent branches prevent that, record the pending integration
  explicitly in `PROJECT_STATUS.md`.

The former combined roadmap/changelog is preserved at
`docs/archive/WORKFLOW_through_2026-09-06.md`.
