# Settlement distribution representation V2

SOFT_PRIOR_CANDIDATE_REJECTED

Stage 1 used the pinned corrected C1 rows, folds, labels, contract ladders, and
market-match population: 44,367 weather rows, 31,412 market rows, 840
station-dates, and eight stations. The authoritative continuous C1 bracket RPS
was reproduced at 0.08820384644044979. Scores average rows per station-date,
dates per station, then stations equally. Intervals use 20,000 paired
station-stratified station-date bootstrap draws.

The exact settlement-bin conversion is mathematically equivalent to the
authoritative bracket mapping. Rounding changed KMSY and tail bracket RPS by
2.80e-21 and 1.05e-19 respectively: zero within numerical precision. Reproducing V1's
finite support without tilt also changed neither: its maximum bracket-vector
error was 4.44e-16. The saved V1 mean-tilted vectors were independently
reproduced with maximum error 8.20e-12.

Mean tilting is the identified regression source. On KMSY, bracket RPS changed
by +0.0178948632 (0.0797232732 to 0.0976181364), with a 95% station-date
bootstrap interval [+0.0134144972, +0.0221179517]. On tail-winning market rows,
the change was +0.0133511195 (0.0868530539 to 0.1002041734), interval
[+0.0101446106, +0.0164526527]. The wider support reduced these tilted losses
by only 0.0000551990 on KMSY and 0.0000196432 on tails. Rounding and finite
support contributed zero at the evaluated bracket precision.

The same pattern appears in weather CRPS: KMSY worsened by +0.1645784121 and
late-day weather CRPS worsened by +0.0638329220 under tilting, while the
untilted arms were identical to C1. The overall tilted bracket score improved
because other rows dominate the pooled average; that pooled gain does not clear
the KMSY/tail safety rule.

The safe frozen base is `ROUNDING_BIN_DISCRETE`, an unbounded integer-bin
encoding with analytic lower and upper tails and no mean forcing. The implied
latent bins are [k,k+1), equivalently nearest-integer bins around mu-.5. This
is a C1 encoding, not a physical ASOS rounding certification. The actual
integer mean averages -0.49999994 F relative to C1's location, and its lower
median averages -0.55035583 F. Forcing the integer mean to mu changes the
distribution upward. The original latent parameter remains fixed, but the
tilted distribution no longer has C1's original survival function.

| Arm | Overall weather CRPS | Overall bracket RPS | KMSY RPS | Tail RPS | Late RPS |
|---|---:|---:|---:|---:|---:|
| C1 continuous | 0.95560500 | 0.08820385 | 0.07972327 | 0.08685305 | 0.05662262 |
| Unbounded integer bins | 0.95560500 | 0.08820385 | 0.07972327 | 0.08685305 | 0.05662262 |
| Finite untilted | 0.95560500 | 0.08820385 | 0.07972327 | 0.08685305 | 0.05662262 |
| Finite mean-tilted | 0.95050347 | 0.08769234 | 0.09761814 | 0.10020417 | 0.06273710 |
| Wider untilted | 0.95560500 | 0.08820385 | 0.07972327 | 0.08685305 | 0.05662262 |
| Wider mean-tilted | 0.95125083 | 0.08778445 | 0.09756294 | 0.10018453 | 0.06270165 |

All station, time-band, and interior/tail slices, including matched weather
scores, are in REPRESENTATION_ABLATION.json. Attribution above concerns the
representation-only baseline; it is distinct from V1's learned candidate's
tail change of +0.01195. Contract strikes 26..113 F lie inside both supports.
Independent Stage 1 audit reconstructed every row, 91 aggregate summaries and
218 intervals, with maximum aggregate/interval errors 2.22e-16/4.44e-16.

## Stage 2: one frozen soft-prior successor

The publication blocker was resolved with explicit approval. Stage 1 results
were pushed at e44dd7c before Stage 2 predeclaration c3ecd39. Implementation
5ec824c reuses all 49 causal V1 features, its 28 folds and tree settings,
training-only imputation, and weather-only calibration. Ten distinct blend/
bound pairs use nominal tree weights 0,.33,.67,.98 and absolute mean-minus-C1
bounds .75,1.5,3 F. Effective weight shrinks toward the safe prior as needed.
No exponential tilt is applied; at least 2% of full unbounded C1 remains.
Prediction hashes were published at eec74d2 before market scoring.

| Evaluation | C1 | Candidate | Difference [95% CI] |
|---|---:|---:|---|
| Weather CRPS | 0.95560500 | 0.84072102 | -0.11488398 [-0.13255736,-0.09694035] |
| Bracket RPS | 0.08820385 | 0.07852466 | -0.00967919 [-0.01163925,-0.00771021] |
| KMSY RPS | 0.07972327 | 0.08662628 | +0.00690301 [+0.00301523,+0.01086081] |
| Tail RPS | 0.08685305 | 0.09160294 | +0.00474988 [-0.00181037,+0.01133770] |
| Interior RPS | 0.09036204 | 0.07837520 | -0.01198684 [-0.01407686,-0.00990042] |
| Late RPS | 0.05662262 | 0.04376472 | -0.01285790 [-0.01426285,-0.01143256] |
| Exact-minute RPS | 0.08664495 | 0.07679638 | -0.00984857 [-0.01219654,-0.00747109] |
| Forward-match RPS | 0.08781832 | 0.07823582 | -0.00958250 [-0.01152329,-0.00761225] |

Pooled gains are 12.02% weather CRPS and 10.97% bracket RPS. Late RPS improves
22.71%, and late reliability RMSE improves from 0.06372986 to 0.03115461.
Reliability bin masses, predictions and observations are retained in METRICS.
The informational Kalshi benchmark is 0.05654; prices never entered fitting
or calibration and this is not an executable-profit comparison.

| Station | C1 RPS | Candidate RPS | Difference |
|---|---:|---:|---:|
| KATL | 0.09686283 | 0.08632482 | -0.01053800 |
| KAUS | 0.09465031 | 0.08960089 | -0.00504942 |
| KBOS | 0.10999866 | 0.09836779 | -0.01163087 |
| KDEN | 0.08173533 | 0.07074312 | -0.01099220 |
| KLAX | 0.08250757 | 0.05820529 | -0.02430228 |
| KMSY | 0.07972327 | 0.08662628 | +0.00690301 |
| KPHX | 0.06897733 | 0.06247265 | -0.00650468 |
| KSEA | 0.09117548 | 0.07585641 | -0.01531907 |

All five time bands improve pointwise. Large-error rows (frozen C1 absolute
error >=4 F) improve weather CRPS by -0.29038148 and bracket RPS by -0.02073200,
both intervals entirely below zero. Full station, time, center-error and
market-match breakdowns are in METRICS.json.

Weighted signed mean shift relative to C1 location is -0.17389658 F, mean
absolute shift 0.44311974 F, and incremental shift from the integer prior
+0.32610336 F. Median row absolute shift is 0.410680 F; 95th percentile
1.038475 F; maximum 3.0 F. Signed range is [-3.0,+1.721007] F. The bounds
reduce learned weight on 5.7881% of rows. All selected bounds hold. Mean
entropy change is -0.24331504 nats, with maximum remainder bound 1.10e-22
nats. Station/time distributions are saved. One KMSY fold selects C1 alone
using calibration; that is an allowed choice, not a post-result override.

The candidate fails the no-station-regression gate because KMSY's interval
is wholly positive and the tail gate because +0.00474988 exceeds the frozen
+0.001 materiality limit. Seven station improvements and pooled/late gains
do not override those failures. There is no retuning or station carve-out.
C1 remains the comparator; V2 is rejected on exposed retrospective evidence.

## Artifacts and verification

Focused tests: 7 successor tests plus 2 canonical mapping tests pass. They
cover boundaries, tails, mean tilt distinction, weighting, score reconstruction,
bounded mixture means, medians and entropy. Independent audit receipts and
FINAL_AUDIT.json record reconstruction and final publication status.

The full candidate is retained analytically as center, scale, weight and 25
learned integer atoms, together with six-bracket vectors, winning probabilities,
mean, median, shifts and entropy. No full-tail mass is lost to plotting support.
Run stage2-fit only for an explicit reproduction in a fresh output directory;
it rejects overwriting FIT_RECEIPT.json. stage2-score reconstructs evaluations
from the frozen prediction artifact without refitting. Audit programs stay
ignored locally with hashes recorded in their lightweight receipts.

Large ignored artifacts under data/processed/settlement_distribution_representation_v2:

| File | Bytes | Weather / market rows | SHA-256 |
|---|---:|---|---|
| stage1_rows.npz | 92,506,893 | 44,367 / 31,412 | 3613899d86c1e188c1c65fc0447651cb1ab6907b5513eee3a5c4c017cd3ae4bc |
| stage2_predictions.npz | 8,480,298 | 44,367 / derived matches | f68f66a405c216f345ac9f3df5f3567c1cb3a749242b6acf12bfdf4ab9ff633e |
| stage2_evaluation.npz | 4,186,492 | 44,367 / 31,412 | 5103c189d42b2483ca63555323f3308f53f91b397f67dacc1aa299de03f55a4e |

No arrays were committed/uploaded, no production code or data sources changed,
and no merge to main occurred. Every result is limited to these exposed dates.
