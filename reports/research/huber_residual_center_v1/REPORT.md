# Huber center correction — result

Board task: #57 (`huber_residual_center_v1`)  
Owner: Researcher 2  
Branch: `codex/huber-residual-center-v1`  
Protocol commit: `56603e4`  
Exact parent-reproduction preflight: `3b356df`

## Decision

**NO_ADVANCE.** The fixed Huber-loss candidate worsened the primary paired score on the frozen B out-of-fold panel. On 42,657 decisions across 28 folds and eight stations, candidate-minus-ridge CRPS was **+0.009076°F**, with a station-stratified event-date 95% bootstrap interval of **[+0.002301, +0.016003]°F**. Only KPHX improved. The interval is entirely adverse, and the effect misses the predeclared −0.010°F advance threshold.

The tail safeguards also fail overall: maximum station degradation was **+0.021728°F**, just beyond the +0.020°F limit. P95 absolute-error degradation was +0.065421°F and p99 CRPS degradation was +0.158149°F, each inside its +0.25°F cap. Two station intervals were entirely adverse (KBOS and KLAX).

| Station | Candidate minus control CRPS (°F) | Station-date 95% interval (°F) |
|---|---:|---:|
| KATL | +0.003344 | [−0.001744, +0.008726] |
| KAUS | +0.017367 | [−0.024179, +0.059309] |
| KBOS | +0.021728 | [+0.010861, +0.033867] |
| KDEN | +0.012962 | [−0.011565, +0.037730] |
| KLAX | +0.018480 | [+0.005208, +0.032188] |
| KMSY | +0.001599 | [−0.005583, +0.008505] |
| KPHX | −0.004138 | [−0.010638, +0.001990] |
| KSEA | +0.001270 | [−0.011620, +0.015883] |

## Integrity and method

The standard V5 ridge control exactly reproduced the frozen B parent on every fold: all 42,657 keys matched, all 28 fold alphas matched, and the maximum test-center difference and CRPS difference were both **0.0**. The Huber fit converged in every fold; the selected-alpha fits used a mean 15.29 IRLS iterations (maximum 24).

The only candidate change was a fixed 2.0°F Huber loss on the same 29 C1+B features, with the frozen training, calibration, test rows, B scale, alpha grid, and output clip. No delta or feature search was run. The evaluation labels are exposed ACIS proxies. No market prices, payouts, downloads, collectors, or newly collected data were used.

The machine-readable result and hash-bound predictions are in `scored/`; `scored/manifest.json` records the artifact digests. This result does not change the model, does not establish exact settlement skill, and does not support a Kalshi edge or trading claim. The branch is not integrated into `main`.
