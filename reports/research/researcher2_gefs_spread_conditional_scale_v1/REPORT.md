# GEFS peak-time spread as a conditional scale input

**Experiment:** `researcher2_gefs_spread_conditional_scale_v1`

**Board task:** #92

**Owner:** Researcher 2

**Branch:** `codex/researcher2-gefs-spread-conditional-scale-v1`

**Verdict:** **INCONCLUSIVE; do not promote or tune this candidate**

## Result

The one locked candidate made a negligible change to the frozen #53 distribution.
On the complete 31,412-row corrected benchmark, D011 RPS moved from 0.08324448
for #53 with C1 fallback to 0.08321110, a paired improvement of 0.00003338.
The station-date 95% interval was [-0.00012399, +0.00005890], so it includes
zero. Four of eight station means improved; four worsened. The worst station
change was +0.00026252, within the frozen station safety margin but insufficient
for advancement.

The candidate's D011 RPS remained 0.02667153 above the evaluation-only market
midpoint RPS of 0.05653957. This is an informational comparison, not evidence
about executable prices or profit.

On all 42,657 #53 weather predictions, threshold CRPS moved from 0.88866234°F
to 0.88854588°F, an improvement of 0.00011646°F. Its station-date 95% interval
was [-0.00088173, +0.00064809], also including zero.

The frozen advancement gate required at least 0.001 RPS improvement, a 95%
interval wholly below zero, improvement at six or more stations, and all safety
limits to pass. The point effect was far below the threshold, the interval
crossed zero, and only four stations improved. The registered verdict is
therefore **INCONCLUSIVE**. No alternate feature, transform, or coefficient was
scored.

## Method and data

The feature was `gefs_member_peak_time_iqr_hours`, joined by station, local
event date, and UTC decision time. The scorer used only the exact committed
input artifacts listed in the registry. No weather or market data was
collected. The 6,548,812-byte GEFS sidecar was copied byte-for-byte from its
existing Git commit into this experiment branch because its source commit was
not reachable from an origin branch; its SHA-256 remained
`e2ad37a3f89c8b9700b6ff754fe1dfc4506985829c7b6d1e7179474043bbfa1e`.

For each target UTC date, the scorer fitted one pooled beta on eligible earlier
matched D011 examples. A label was eligible only after the fixed-LST settlement
window end plus seven full days. Training required 200 feature-bearing
station-dates across at least six stations. The feature was standardized using
only the eligible training rows and clipped to three standard deviations. Beta
was selected from the frozen 21-value grid from -0.50 to +0.50 in 0.05 steps,
minimizing equal-station/equal-station-date RPS using contract boundaries and
the realized winning bracket. Market midpoint probabilities and prices were
not used in fitting.

The candidate changed only scale:

`candidate_scale_f * exp(beta * clipped_z_peak_time_iqr)`

It retained #53's prequential center and logistic distribution shape. Missing
features and dates below the support threshold used the exact #53 scale. Market
rows without #53 used the same corrected C1 distribution for both candidate
and comparator.

The label-free preflight verified these frozen populations and identities:

| Input | Rows | Identity |
|---|---:|---|
| #53 OOF predictions | 42,657 | SHA-256 `41dc2784d466a56ed46a03e4b52a604c6ebca05dcde7d69ff96f83de7e2a5264` |
| GEFS member-shape sidecar | 1,332,318 | SHA-256 `e2ad37a3f89c8b9700b6ff754fe1dfc4506985829c7b6d1e7179474043bbfa1e` |
| Corrected market benchmark | 31,412 | SHA-256 `0f6cf97fc4f069cf2d598253f0abe1a6fab0c1ae8e67950d9a828e8de1331f77` |

All 42,657 #53 keys had a nonmissing GEFS feature. The market panel contained
29,979 exact #53 matches and 1,433 C1 fallback rows. Weather and market
populations covered 814 and 840 station-dates, respectively, across eight
stations.

## Diagnostics and limits

The expanding fit used 145 target UTC dates: 95 met the minimum support and 50
fell back to the exact #53 scale. The selected beta was 0.05 on 80 fitted dates
and 0.10 on 15; the fallback dates used zero. Market RPS improved on four
stations (KATL, KAUS, KMSY, KPHX) and worsened on four (KBOS, KDEN, KLAX, KSEA).
Tail-winner RPS improved by 0.00036352 while interior-winner RPS worsened by
0.00000331. Clock-band results were mixed; before 08:00 and 08:00–10:00 local
worsened slightly, while later bands were flat or improved. These are
descriptive diagnostics and do not justify a subgroup model.

All labels and market outcomes are exposed ACIS-proxy development evidence.
The GEFS historical issue/availability time is assumed from archived cycle
timing, not certified by historical receipts. The midpoint comparison does not
include executable bid/ask, fees, fills, or latency. This result is not a
settlement certification, trading edge, or promotion candidate.

## Reproduction record

- Protocol and implementation commit before scoring: `aaaa0d4dbb1ea479d8c365c30ac233301f6186a3`.
- Score attempts: exactly one.
- Focused tests: 7 passed; scorer compiled; label-free key preflight passed.
- Scored metric SHA-256: `caf3c877f9c38f236a743d7780535f776afab3fcc9f9ac2122a718fde055c972`.
- Weather predictions SHA-256: `4cae28b1b633dfba8fbe16992504b1a8846a06a1d0e02d972a11a0a8ee40c1df`.
- Market predictions SHA-256: `e5c4390fd0f0b3ba1e487bf90f2fe50ae0fccdcfa9367a29a2051fde8febaff5`.
- Complete output manifest: `scored/manifest.json`.
- Frozen protocol: `PREDECLARATION.md` and `../../../experiments/registry/researcher2_gefs_spread_conditional_scale_v1.json`.

The feature did not produce a practically meaningful incremental improvement
in this frozen scope. Do not retune this specification against these exposed
dates. Any materially different uncertainty hypothesis needs a fresh board
task and preregistration.
