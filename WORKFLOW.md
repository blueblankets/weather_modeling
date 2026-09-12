# Weather Markets Pipeline

Status: **CANONICAL PIPELINE AND GATES**
Last reviewed: **2026-09-11**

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

## Stage ledger

| Stage | Purpose | Current gate |
|---|---|---|
| 0. Source inventory | Identify exact products, versions, coverage, licenses, and availability semantics | LAV inventoried and collected; MOS remains access-blocked and other families stay one-at-a-time |
| 1. Immutable bronze | Capture exact source bytes/byte ranges and identities with explicit gaps | LAV is complete at 2,304/2,304 objects; core source-specific gaps remain explicit |
| 2. Point-in-time adapter | Normalize forecasts while preserving cycle, valid time, availability, source, and output identity | V6 full history complete for 2018-07 through 2026-06 |
| 3. Settlement contract | Define station-specific settlement source, climate day, operator, rounding, QC, and revision semantics | Fixed-LST day membership accepted; measurement-operator and revision gaps remain |
| 4. Causal intraday panel | Join only information available at each decision and aggregate over the correct settlement window | Corrected eight-station V5 panels validated; use the versioned corrected index |
| 5. Weather comparator | Fit/calibrate a compact weather-only distribution under walk-forward isolation | V5 is retrospective comparator only |
| 6. Incremental information | Test forecast diversity, ensemble shape, residual evolution, spatial context, and station-aware effects | Availability-assumed LAV passes its frozen incremental screen and advances unchanged to fresh confirmation only; NBM global gate failed and exact-05 residual is not promoted |
| 7. Locked weather evaluation | Score complete distributions on untouched station-date blocks and exact/qualified targets | Not production-complete |
| 8. Market benchmark | Compare frozen probabilities with historical Kalshi distributions and executable quotes | Broad midpoint informational audit complete after mapping repair; executable-price gate remains open |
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
- publication or explicitly justified availability rule;
- immutable URL/object identity and content hash;
- station/grid extraction identity;
- explicit missing-cycle ledger;
- parser/output version and deterministic output identity;
- live production-shaped smoke evidence before an overnight/full run;
- crash-safe resume, corruption rejection, and idempotent rerun behavior.

For forecast availability, preserve model initialization, first product
publication/receipt, completion of all horizons required by the feature,
archive timestamp, collector retrieval, third-party ingestion, and market
reaction as separate clocks. An assumed delay may support an explicitly
conditioned weather screen with predeclared sensitivities, but it does not
satisfy historical receipt certification. A gain surviving multiple assumed
delays is robustness evidence, not timing or tradability proof.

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
- A family with uncertified historical receipt timing may advance only to an
  unchanged fresh-confirmation test after its timing contract is resolved; it
  may not be called adopted or deployment-grade from the assumed-timing screen.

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

The sealed `lav_vs_kalshi_benchmark_v1` result establishes that existing KLAX
one-minute candles can support only a two-date informational diagnostic. They do
not satisfy the executable-price gate, and repeated intraday decisions do not
replace station-date breadth.

The later broad candle audit covers eight stations and 840 station-dates for
informational scoring. It found that weather contract masses must be derived
from the trained survival semantics `S(k)=P(T>=k)` using `1-S(c)`,
`S(f)-S(c+1)`, and `S(f+1)`. Any benchmark must regression-test lower,
interior, and upper contracts against a manual six-bracket example before
scoring. This strengthens Stage 8 construction; it does not satisfy the
executable-price or prospective-fill gates.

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
