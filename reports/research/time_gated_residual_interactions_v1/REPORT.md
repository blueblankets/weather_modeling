# Time-gated observation-residual interactions — scored development result

**Task:** shared coordination board #40, Researcher 4  
**Branch:** `codex/time-gated-residual-interactions-v1`  
**Decision:** **REJECT / NO PROMOTION**  
**Scope:** eight airports, 28 chronological C1+B test folds, 42,657 matched intraday predictions, 2026-02-03 to 2026-06-29.

## Hypothesis and implementation

The existing date-weighted ridge 29-feature C1+B center correction may respond
differently to current GFS/HRRR observation-model errors early versus late in the
day. Append four predeclared time interactions (`h *` each existing B residual
and innovation) with `h=clip((local_hour-5)/14,0,1)`. Local hour is decoded
from C1's already-available sine/cosine time features. No source is collected.
Missing values remain missing and use train-only median imputation. Per station
and fold, fit the original ridge objective with the predeclared alpha grid on
training dates and select alpha on separate calibration dates. Keep the frozen
parent B logistic scale, 40–110 F threshold grid, +/−8 F residual clip, and
observation-maximum floor.

The parent release's original local inputs were read with their frozen SHA-256
checks; 28 of 28 parent folds reproduced their stored B locations and CRPS on
every key to an absolute tolerance of 1e-8 before accepting any candidate
score. Pre-score byte identity handling is documented in `PREDECLARATION.md`.

## Locked primary and safety outcomes

| Metric | Frozen C1+B | Time-gated candidate | Candidate minus parent |
|---|---:|---:|---:|
| Equal-station, within-station-date CRPS (F) | 0.913720 | 0.910560 | **-0.003160** |

The **station-stratified, date-resampled 95% bootstrap interval** for the paired
CRPS difference is **[-0.009144, +0.002840] F** (4,000 resamples, seed
20261103). Its upper bound exceeds zero, and the mean magnitude fails the
preregistered `<= -0.010000 F` practical gate. Only **5 of 8** station point
estimates improved, short of the required six. No station confidence interval
is entirely above zero (station safety passes). The p95 absolute error changed
by **+0.021691 F** and p99 CRPS by **-0.042187 F**, both within the respective
+0.25 F tail degradation bounds. Overall advancement fails.

| Station | Station-date CRPS difference (F) | 95% date-bootstrap interval (F) | Decisions |
|---|---:|---:|---:|
| KATL | -0.011541 | [-0.021646, -0.001889] | 4,966 |
| KAUS | +0.004710 | [-0.035452, +0.047661] | 3,067 |
| KBOS | -0.005932 | [-0.015613, +0.003343] | 6,077 |
| KDEN | +0.006190 | [-0.008599, +0.020143] | 6,485 |
| KLAX | -0.018003 | [-0.031411, -0.003447] | 6,835 |
| KMSY | -0.003939 | [-0.011411, +0.003175] | 4,577 |
| KPHX | +0.006032 | [-0.000732, +0.013072] | 4,325 |
| KSEA | -0.002802 | [-0.007862, +0.002020] | 6,325 |

Station differences are predeclared diagnostics and do **not** authorize
post-hoc KATL or KLAX deployment. All retrospective test dates have been
previously exposed to other research, and these same results cannot provide
fresh confirmation.

## Reproducibility

Register: `experiments/registry/time_gated_residual_interactions_v1.json`  
Score: `python scripts/research/score_time_gated_residual_interactions_v1.py`
(environment `OPENBLAS_NUM_THREADS=1`, `OMP_NUM_THREADS=1` for efficient CPU).

`scored/manifest.json` binds the input registry and scorer hashes, original
parent B prediction/sidecar hashes, all 28 parent reproduction checks and
new immutable output hashes. Key identities, fold counts and score outputs are
in `scored/folds.json`, `scored/metrics.json`, and
`scored/predictions.csv.gz`. Source collection: **none**. External data
download: **none**. Market prices/payouts: **not used**.

Independent prediction-level check with
`python scripts/research/audit_time_gated_residual_interactions_v1.py`
passed: all 42,657 keys match the frozen parent, parent locations and CRPS
match to 1e-8, artifact SHA-256 hashes match the frozen manifest, and
recomputed station/date CRPS agrees with the primary result to 1e-11.

## Limits and next direction

This is a retrospective ACIS weather-label proxy evaluation with assumed
historical as-of source delays. It is not independently confirmed and makes
no statement about exchange-settlement accuracy or executable trading edge.
The time interaction did not clear even the development advance gate, so the
candidate should be retired. Preserve frozen C1+B as comparator. Priority
remains the raw-source-to-accepted 29-feature prospective producer (#21) and
paired outcome/quote stream (#11), followed by *distinct*, receipt-timed
observational source hypotheses (#5, #13, #30) that are already being
developed by other owners. Do not relabel this exposed residual interaction as
a fresh station-specific win.
