# Researcher 6 independent clean-source replay of Researcher 5's nonlinear model

**Reproducibility verdict: PASS. Preregistration-mechanism compliance: FAIL.**

This is an independent execution and source-provenance audit of the *unchanged*
committed Researcher 5 model, not a new model architecture or development
hyperparameter search. The 1.85% historical improvement was reproduced using
only existing local weather inputs and clean Git objects. The candidate remains
development-only and must not be deployed or described as having verified
Kalshi contract or trading value.

## Independently verified result

| Measure | Frozen C1+B | R5 nonlinear model |
| --- | ---: | ---: |
| Equal-station, equal-date survival CRPS, °F | 0.91372024 | **0.89683236** |
| Candidate minus B, °F | — | **−0.01688788** |
| Relative CRPS improvement | — | **1.85%** |
| Date-stratified 95% interval for paired CRPS delta, °F | — | **[−0.02151251, −0.01228869]** |

All **42,657** decision keys, **28** station/folds, and **eight** stations
matched exactly. Every B baseline location, logistic scale and CRPS reproduced
with a **0.0** recorded maximum difference. Training the published nonlinear
candidate anew produced location values within **1.990×10^-12°F**, per-row
CRPS within **1.529×10^-12°F**, and pooled score within **2.34×10^-15°F**
of the committed R5 prediction artifact. Every selected per-fold blend,
label, and prediction key matched the published result.

The historical station-level mean effect is positive for all eight stations,
but uneven: KLAX is the strongest; KAUS and KDEN have station-specific
uncertainty intervals that include zero. The exposed 28-fold analysis has
three adverse blocks, including **KDEN fold 4 (+0.0220°F CRPS)**. The
candidate passes its original mechanical score and tail-safety gates on this
development sample, but a passed score gate does not cure preregistration or
data-availability limitations.

## Clean-source provenance, no owner worktree access

The R5 scorer was extracted from the local Git commit `3b63cf6`, not from
any running or dirty agent's checkout. Source identities:

- Frozen R5 scorer SHA-256: `7577a4e3a183793895c5428163d9ecc012b4cfb4eca72fe1413add110b8b4495`
- Frozen R5 preregistration SHA-256: `e1205b3946867ad38ee4a12d59d51b0730edce149dc86398408f19ca8436e683`
- Original B OOF forecast SHA-256: `1f1cb3b930ff6312bb1ac38926b5b65fd0b7c9def9a52e6d0e9b3c1c7cc7660c`
- Stage-1 canonical panel manifest SHA-256: `3c9f3d456b4a90efaae1867c2446cd7310f7b8d53c162cdf5c799095885b3325`
- Original published R5 candidate rows SHA-256: `55a48f98607743df6f3e034fa1d2ceafae1fa41c9b7540d82c19a39d41cd35ca`

The frozen C1/B metadata mismatch was a **Git checkout line-ending
conversion**. The original source hashes require CRLF line endings; the
repository-wide `*.json text eol=lf` attribute was converting them to LF.
For five pinned metadata files, restoring CRLF from the unmodified clean
checkout bytes reproduced the **exact expected hash and byte count**.
The pretty-printed C1 audit JSON required restoration of 62 line breaks;
each of the remaining four compact JSON files required one.

The separate, reviewable `.gitattributes` fix at `de69fcc` adds explicit
`eol=crlf` for those five exact paths only. A completely new Git worktree
was created from that commit: **all five checked-out files passed their
original pinned SHA-256 checks**. The smoke worktree was then removed.
No raw data, protected prediction artifacts or source manifests were modified.

The archived B sidecar manifest contains an absolute path into the
unhanded full-history checkout. **A first numerical replay did not intercept
that absolute path**, so its clean-isolation claim was withdrawn. The audit
now redirects the exact sidecar reference *before I/O* to the SHA-identical
B.csv.gz in its own clean checkout (verified hash
`4c6cb42ab2a35b5b0a6863c32034444065c2555e94626e17397bf2f75ae88375`).
The first replay is superseded for provenance. Only the subsequent full
replay with output-bound `source_resolution` evidence can establish that
this audit read from the approved clean sidecar.

**Corrected full replay: PASS.** The audit reran the frozen B and nonlinear
model with the clean-sidecar redirect enabled. The output record binds
`reports/research/full_history_feature_mechanisms_v1/sidecars/B.csv.gz`
to SHA-256
`4c6cb42ab2a35b5b0a6863c32034444065c2555e94626e17397bf2f75ae88375`
and sets `foreign_source_path_opened=false`. Every one of the 42,657
published prediction keys, 28 fold identities, and selected blend weights
matched. The maximum candidate location difference remained
`1.9895196601282805e-12°F`, maximum row CRPS difference
`1.5285550603039155e-12°F`, and pooled score difference
`2.338407245616736e-15°F`. The clean replay's scored gzip SHA-256 was
`8651ef907a9e94642cc7d12b37674ce6175ac26215745c2628db4b4ba39c193d`.
This is the final computational evidence for task #46.

Machine-readable verification, containing every original SHA and restored
byte count, is in `REPRODUCTION.json`. The audit's own generated full
prediction output is ignored by Git because it is reproducible from the committed
code and existing local inputs. Its SHA-256 is
`8651ef907a9e94642cc7d12b37674ce6175ac26215745c2628db4b4ba39c193d`;
the original gzip has a different byte digest but the rows match to the
machine-precision tolerances above.

## Preregistration discrepancy: a separate failed check

R5's immutable registration describes the model as training on
**out-of-sample ridge residuals**. The committed scorer instead refits a
ridge on the full outer-fold training matrix and trains the histogram
gradient-boosted corrector on labels minus that ridge's predictions for
**those same training rows**. These are **in-sample residual targets**.
The actual code's train, calibration and test date partitions remain
chronologically separated; the mismatch does not by itself establish direct
held-out target leakage. It nevertheless invalidates a claim that the
registered out-of-sample residual-learning mechanism was implemented.

**Compliance verdict: the registered mechanism was not followed.** Preserve
the frozen R5 experiment and its historical results. If cross-fitted residual
targets are desired, they require a new preregistration and genuinely
untouched/future confirmation; changing this candidate after viewing its
historical test metrics would not repair the original registration.

## Limits and next requirements

All 2026-02-03 through 2026-06-29 test dates are already exposed development
data. Historical first-publication and consumer-ready times for Stage-1 and
the four B weather features are not fully certified, and the label is the
existing **ACIS daily-high proxy** rather than an exactly bound
exchange-settled Weather Company outcome. A numerically reproducible
retrospective model does not establish executable Kalshi advantage.

The next scientific gate is genuinely fresh, independently preserved
station/date confirmation with trustworthy as-of weather receipts and exact
settlement labels. P0 tasks #21 (real accepted 29-feature event producer) and
#11 (matched event/outcome/quote stream) are still necessary before trading
claims. Do not combine this exposed win with the separately exposed width
calibration candidate on task #45 and call the result an independent gain.

## Reproduction

From the independent audit branch:

```powershell
python -m pytest -q tests/test_audit_researcher6_r5_clean_source_v1.py
python scripts/research/audit_researcher6_r5_clean_source_v1.py --preflight-only
python scripts/research/audit_researcher6_r5_clean_source_v1.py --score
```

The audit loads the published Git objects via `git show`, uses only local
canonical data, refuses any other source-content change besides SHA-verified
CRLF normalization, and compares all 42,657 output keys with the original
published R5 results.
