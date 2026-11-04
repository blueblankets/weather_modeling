# Independent Audit of R6 Prequential Residual Result

- **Audit ID:** `researcher3_r6_prequential_audit_v1`
- **Board task:** #75
- **Auditor:** Researcher 3
- **Date:** 2026-11-04
- **Branch:** `codex/researcher3-r6-prequential-audit-v1`
- **Base:** `392209f8e69b4a2e01093180af1d79dc76b13c3c`

## Verdict

**Chronology and artifact identity audit passed, with a source-as-of limitation.** I found no material identity, key-alignment, or training-chronology defect in the frozen R6 #48 implementation. The actual availability of its feature sources at each historical decision and the binding of its ACIS proxy labels to exact exchange settlement remain unverified. The candidate therefore remains exposed retrospective development evidence; this audit establishes neither fresh confirmation nor market value or production readiness.

## Scope and method

This was a read-only audit of R6 result commit `3831ebbe930b09eff41782b0124396f9751513d6`, pre-score registry commit `bf94cba63ee4b69fcc721ceaad6ac7ad1ba12291`, and pre-score scorer commit `42fb35c1c663b897afa2cc2642294ad1f5455551`. I compared Git-pinned bytes, reconstructed the declared CRLF checkout identities from normalized Git blobs, checked saved prediction keys and selected blends, and checked all recorded inner OOF fold boundaries against the frozen calendar rules and source-code guards.

I did not refit or rescore the model, collect data, inspect sealed data, access the R6 owner’s worktree, or read candidate test-label or per-row CRPS values. The audit reads only candidate keys and `selected_blend`; it reads saved calibration aggregates to verify that each recorded blend is the calibration-selected value. It does not independently recompute the reported candidate performance.

## Identity and key findings

| Artifact | Verified identity |
|---|---|
| Frozen registry, same in result commit | SHA-256 `2f38ccf2ef3d9661e6e51693f1965f9ea9e714989eef7aa742d7052397c2fe0a` |
| Frozen scorer, same in result commit | SHA-256 `3bae90513f7cbd7427dcd8987c541d66ba3e9cf4376dfc34418e9e8e648fd2c5` |
| Candidate predictions | 42,657 rows; 1,963,980 bytes; SHA-256 `2fa334b0cf33e144cf4cc07f088850c1677751efb8eec8ca24f3074f6258feb0` |
| Frozen B predictions | 42,657 rows; 3,077,374 bytes; SHA-256 `1f1cb3b930ff6312bb1ac38926b5b65fd0b7c9def9a52e6d0e9b3c1c7cc7660c` |
| B feature sidecar | 10,335,159 bytes; SHA-256 `4c6cb42ab2a35b5b0a6863c32034444065c2555e94626e17397bf2f75ae88375` |
| B sidecar manifest | Git blob: 3,339 bytes, SHA-256 `d091a7ce37c7f80214270b67c69d4da1f5f313aab84ab769919ed2a5bdcb18e8`; CRLF checkout: 3,340 bytes, SHA-256 `22a2a90c45738f6bfbe978b853e1c0a9231c5fff0eb63c704c6bff045f91ad62` |
| Pinned R5 scorer | Commit `3b63cf6`; SHA-256 `7577a4e3a183793895c5428163d9ecc012b4cfb4eca72fe1413add110b8b4495` |
| Stage-1 manifest identity bound by result | SHA-256 `3c9f3d456b4a90efaae1867c2446cd7310f7b8d53c162cdf5c799095885b3325` |

The B manifest’s declared feature columns and output schema match the sidecar. Its output hash and byte count match the audited sidecar, and its Stage-1 manifest hash matches the result manifest. The R6 candidate and frozen B each have 42,657 unique keys; the exact station, fold, local-date, and UTC decision-time key sets match. The candidate covers all eight registered stations and all 28 folds. The pre-score registry and scorer identities are unchanged in the result commit.

The normalized Git blobs for `folds.json`, `metrics.json`, and `B.MANIFEST.json` are LF. The declared `.gitattributes` rules restore CRLF checkout bytes whose hashes match their registered identities. This normalization is expected and does not indicate artifact drift.

## Chronology findings

- All 28 station-folds contain four registered, non-overlapping 21-calendar-day OOF target windows: 112 windows total.
- The OOF windows contain 2,127 represented target dates and 109,038 target rows across station-folds. Complete-B support ranges from 56 to 81 dates per fold, above the frozen 40-date minimum.
- Every inner ridge training window ends no later than seven days before its target window starts. All recorded target windows end at least seven days before calibration.
- Saved block date counts and row counts reconcile with the per-fold OOF totals. The recorded blend is the minimum calibration CRPS from the frozen set `{0, 0.25, 0.5}`, with the declared lower-blend tie break, and matches every candidate prediction row in that fold.
- The frozen scorer’s outer-fold guards use full-training dates strictly before calibration and require calibration dates to precede test dates. The implementation keeps the single frozen candidate/search limit; this audit did not train or rescore it.

## Remaining source and settlement limits

The B sidecar and its manifest contain no feature-source availability, publication, receipt, parse-ready, or consumer-ready fields. The sidecar carries source hashes and a Stage-1 manifest hash, but not the timestamps needed to prove when each feature became usable. The R6 registry also explicitly leaves source receipt and consumer-ready times unverified. The source adapter pins the R5 scorer and redirects the B sidecar read to the hash-verified committed artifact; the audit did not open the unhanded builder path referenced in the source history.

The result metadata does not bind its ACIS proxy labels to the exact exchange settlement operator and rules. Thus mechanically clean training chronology does not by itself establish causal input availability or settlement-target validity.

R6 reports an exposed development CRPS change from 0.91372024°F to 0.90175849°F (−0.01196175°F), with its frozen gates passing. I did not recompute that performance result. It remains retrospective, exposed evidence and does not establish a Kalshi market edge.

## Reproducibility

Run `python reports/research/researcher3_r6_prequential_audit_v1/reconstruct.py` from the repository checkout to regenerate `INDEPENDENT_AUDIT.json`. The reconstruction completed with status `CHRONOLOGY_AND_IDENTITY_AUDIT_PASS_WITH_SOURCE_ASOF_LIMITATION`. No test suite was run as part of this audit.

## Artifacts

- `reports/research/researcher3_r6_prequential_audit_v1/INDEPENDENT_AUDIT.json`
- `reports/research/researcher3_r6_prequential_audit_v1/reconstruct.py`
- `reports/research/researcher3_r6_prequential_audit_v1/REPORT.md`
