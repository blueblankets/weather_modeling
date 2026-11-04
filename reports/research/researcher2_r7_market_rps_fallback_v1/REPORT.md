# Researcher 2 — R7 market RPS with C1 fallback

**Experiment:** researcher2_r7_market_rps_fallback_v1
**Mode:** Prior Strategy Refinement, triggered by the independent #62 reconstruction of #53
**Branch:** codex/researcher2-r7-market-rps-fallback-v1
**Disposition:** **ADVANCE_FRESH_CONFIRMATION_ONLY for C1-relative development skill; does not beat the market midpoint.**
**Data collection:** None. Only immutable committed #53 and corrected benchmark artifacts were read.

## Question

Does the frozen #53 composition’s exposed CRPS improvement transfer to six-bracket Kalshi Ranked Probability Score (RPS) when the model is evaluated on exact matching decision keys and corrected C1 is used as a predeclared fallback for every missing #53 key?

The protocol and source register were committed before scoring at fcd227e; the scorer was frozen at cb1c318, bound to SHA-256 31aaeb735cc62a1393125287e8a5302d15dc33b26a24df0ee653d53591b9a041, and locked in the registry at 39aaf6b.

## Method

The candidate was the one saved #53 output: #48’s prequential center with #45’s online calibrated width. No refit, recalibration, tuning, feature selection, or alternate candidate was used. The benchmark contained all 31,412 fixed decisions, 840 station-dates, and eight stations.

The candidate matched exactly 29,979 benchmark decision keys. On the remaining 1,433 keys, all at KLAX, the policy used the benchmark row’s frozen C1 distribution without substitution or interpolation. The valid-only comparison used only the 29,979 exact matches across 814 station-dates. The complete fallback-policy comparison retained all 31,412 benchmark decisions and all 840 station-dates.

Six contract probabilities were rebuilt from the frozen center and scale using the canonical integer survival mapping. The evaluator reproduced the published C1 and normalized-midpoint benchmark RPS values before interpreting #53. RPS was averaged within station-date, then across dates within each station, then equally across the eight stations. Paired station-stratified station-date bootstrap intervals used 20,000 replicates and seed 20260911. Row-level joins stayed in memory; only aggregate metrics were saved.

## Results

Lower RPS is better.

| Population / policy | Candidate RPS | C1 RPS | Market midpoint RPS | Candidate − C1, 95% CI | Candidate − market, 95% CI |
|---|---:|---:|---:|---:|---:|
| All 31,412 decisions; #53 plus exact C1 fallback | **0.083244** | 0.088204 | 0.056540 | **−0.004959** [−0.006795, −0.003109] | +0.026705 [+0.023236, +0.030301] |
| 29,979 exact #53 matches only | **0.082221** | 0.087122 | 0.056396 | **−0.004901** [−0.006746, −0.003048] | +0.025825 [+0.022321, +0.029463] |

The full-population C1-relative screen passed its frozen gate: seven of eight station means improved, and no station’s 95% interval showed a significant regression. The fallback fraction was 4.56% (1,433/31,412), all at KLAX. KLAX remained the only adverse station point estimate on the all-key policy (+0.002930 RPS versus C1); its interval crossed zero.

The improvement over C1 did **not** close the market gap. The all-key policy’s RPS remained 0.026705 worse than normalized midpoint RPS, with the full paired interval above zero. The candidate therefore does **not** beat Kalshi midpoint probabilities in this screen.

The fixed tail diagnostic was adverse: when the ACIS proxy outcome landed in an open-ended lower or upper bracket, policy RPS worsened +0.004348 versus C1; interior outcomes improved −0.005647. This is descriptive, not a new post-hoc gate. All predeclared local-time bands improved against C1, but the tail result argues against treating the pooled change as uniform.

## Interpretation and limits

The independent #62 CRPS result transfers to a statistically clear but modest improvement in the exposed contract-probability score relative to C1, even after preserving the full population with an explicit fallback. The transfer does not make the model competitive with the market midpoint. The market still had substantially lower RPS, and the candidate’s tail-outcome score was worse than C1.

The benchmark winner is an ACIS proxy, not a verified event-specific Kalshi settlement. Kalshi’s general help page identifies the final NWS climate report as the daily high/low source but directs users to each event’s rules; this benchmark does not bind every row to the exact event rule, final source revision, or exchange adjudication. Historical source-ready timing for #53 is also uncertified. The result is retrospective development evidence on exposed dates, not fresh confirmation.

Normalized midpoint probabilities are not executable bids or asks. This evaluation omits fees, spread, slippage, latency, queue position, fills, liquidity, capital limits, and risk. It makes no profitability or trading-edge claim.

## Research handoff

1. **What changed:** #53 improves the complete-key ACIS-proxy bracket score over C1 by 0.004959 RPS under the frozen C1 fallback policy; the independent estimate’s interval is below zero.
2. **Broader hypotheses:** The #48 center plus #45 width composition has useful exposed distribution signal. Better continuous CRPS does not erase the much stronger market benchmark, and open-tail outcomes remain a weakness. The residual market gap may include information, settlement-source, and price aggregation advantages not represented by this proxy screen.
3. **What could change the decision:** A #48 chronology/source-readiness audit, exact event-rule and settlement-record binding, plus an untouched prospective cohort with executable quotes could change whether #53 is a promotion candidate. No new weather or market data were collected in this cycle.
4. **Next direction:** Keep #53 as a future-confirmation candidate only. Do not tune it on these exposed rows or add it mid-cohort; the existing B+#45 accepted-event path remains the only runnable first-cohort arm until its own source gates clear. For current model work, use already committed evidence and avoid repeating the rejected discrete-head or active tail/width experiments.

## Reproduction and artifacts

- Preregistration: experiments/registry/researcher2_r7_market_rps_fallback_v1.json
- Research brief and source register: this report directory
- Frozen evaluator: scripts/research/evaluate_researcher2_r7_market_rps_fallback_v1.py
- Aggregate metrics and input hashes: reports/research/researcher2_r7_market_rps_fallback_v1/AUDIT.json
- Synthetic mapping/RPS self-test passed; Python compilation passed before the scorer lock. No repository test suite was run.
- No joined row-level predictions, labels, or market probabilities were written.
