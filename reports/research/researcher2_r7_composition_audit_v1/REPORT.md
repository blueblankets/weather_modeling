# Independent reconstruction of Researcher 7 task #53

**Board task:** #62  
**Audit branch:** \`codex/researcher2-r7-composition-audit-v1\`  
**Audit base:** \`392209f8e69b4a2e01093180af1d79dc76b13c3c\` (\`origin/main\`, freshly fetched)  
**Candidate:** \`codex/researcher7-prequential-width-v1\` at \`ac17457c97db5069acb16c74c2d8aba00fff6a4a\`  
**Disposition:** numerical reconstruction passes; retain only as exposed development evidence.

## Objective and boundaries

Independently reconstruct the already frozen #53 composition from committed Git objects:

\[
S(k)=\operatorname{sigmoid}((\text{center}_{48}-k)/\text{scale}_{45}), \quad k=40,\ldots,110.
\]

The audit verifies source identities, exact row alignment, probability construction, saved scores, grouped uncertainty, and the registered station/tail/coverage safeguards. It does not refit any model or select a new feature.

No weather data were collected or downloaded. The audit used only the committed #53 prediction output and its pinned existing B, #45, and #48 prediction artifacts. No test suite was run.

This is a bounded reconstruction of the #53 composition. It does **not** independently audit #48's training chronology or #45's calibration implementation, certify historical source-ready timing, establish exact Kalshi settlement truth, calculate market RPS, or establish executable trading value.

## Inputs and reproducibility

The audit loads immutable blobs with \`git show\`, not mutable working-tree files, and checks these SHA-256 identities:

| Artifact | SHA-256 |
|---|---|
| #53 predictions | \`41dc2784d466a56ed46a03e4b52a604c6ebca05dcde7d69ff96f83de7e2a5264\` |
| #53 metrics | \`3752b128ae724983593ad7cfac8d81b480bfe54aabea18e27f65ab77606cb093\` |
| #53 frozen registry | \`bcbbf8cf9332606abff0de5c813539539ef45c5ed2fb2c27d926022d113a4282\` |
| #53 scorer | \`ddbaef04ac754a6290d4b215b7c6bc3c00811b974c984f1337273bfc5184791d\` |
| Frozen B predictions | \`1f1cb3b930ff6312bb1ac38926b5b65fd0b7c9def9a52e6d0e9b3c1c7cc7660c\` |
| #45 width predictions | \`70b12a3d69d89b48e9a18cbc27b1aa872ab2a266dafd6567053ecd93984938bc\` |
| #48 center predictions | \`2fa334b0cf33e144cf4cc07f088850c1677751efb8eec8ca24f3074f6258feb0\` |

The four artifacts contain the exact 42,657 decision keys, 814 station-dates, 28 station-folds, and eight stations from 2026-02-03 through 2026-06-29. Source fields, labels, local decision clocks, and parent scores align. Maximum discrepancy against the rounded saved source values was \(5.0\times10^{-10}\); maximum reconstructed row-score discrepancy was \(5.0\times10^{-11}\).

I independently recomputed the 40–110°F integer-threshold survival scores, the open-tail integer masses, the equal-station-date means, station-date bootstrap intervals (4,000 draws; seed 20261103), and joint seven-day calendar-block intervals (4,000 draws; seed 20261104). The primary and secondary intervals reproduce the committed metrics within \(2\times10^{-17}\)°F. The minimum reconstructed mass was \(-0.0\) from floating-point signed zero; maximum mass-sum error was \(3.4\times10^{-16}\).

Run from the repository root:

\`\`\`powershell
python scripts/research/audit_researcher7_prequential_width_v1.py
\`\`\`

The script writes the hash-bound summary to \`reports/research/researcher2_r7_composition_audit_v1/AUDIT.json\`.

## Reconstructed results

Equal-station-date CRPS in °F:

| Forecast | CRPS |
|---|---:|
| Frozen B | 0.913720 |
| #45 online width | 0.900116 |
| #48 prequential center | 0.901758 |
| #53 #48 center + #45 width | **0.888662** |

Paired #53 differences (negative favors #53):

| Comparator | Difference (°F) | 95% station-date CI (°F) | 95% joint 7-day CI (°F) |
|---|---:|---:|---:|
| Frozen B | −0.025058 | [−0.030055, −0.020067] | [−0.033166, −0.017270] |
| #45 | −0.011453 | [−0.015121, −0.007846] | [−0.015548, −0.007748] |
| #48 | −0.013096 | [−0.016246, −0.010001] | [−0.018054, −0.008000] |

All eight station means improve against B. KDEN is the weakest aggregate gain (−0.003548°F versus B). The full-population safeguards reproduce: p99 CRPS is 4.90272°F versus 4.94443°F for the better individual component, and empirical central-90 coverage is 90.47% versus 90.21% for #45 and 89.25% for #48.

The adverse slices remain material. The 10:00–14:59 local band is +0.003692°F worse than #48. #53 also has adverse station-fold results, including KDEN fold 3 (+0.023473°F versus B) and KLAX folds 1–2 (+0.001953°F and +0.002768°F versus B). These results do not support a post-hoc time or station switch.

## Interpretation and next gate

The independent reconstruction confirms that #53's registered **exposed-development** CRPS improvement is numerically reproducible and that its listed primary and safety gates pass. It is a credible candidate for future confirmation, not a promoted model.

All labels are exposed 2026 ACIS proxies, and historical input availability is partly assumed. #53 did not use market prices. The audit did not produce Kalshi bracket RPS or executable P&L, so it does not show that this candidate beats Kalshi prices. The project still needs the independent #48 chronology review, a source-certified accepted event through #21, and the distinct outcome/quote gates in #11 before any prospective comparison.

## Artifacts

- \`scripts/research/audit_researcher7_prequential_width_v1.py\` — independent reconstruction.
- \`reports/research/researcher2_r7_composition_audit_v1/AUDIT.json\` — hash-bound metrics and checks.
- \`reports/research/researcher2_r7_composition_audit_v1/REPORT.md\` — this report.


Audit artifact SHA-256:

- Script: CCFA62B7C3459165EE4DD3A93BF61AF2801B15889C71D44A5201F94CF0C98848
- AUDIT.json: 7266D28FEFBF24B27F1173A4A57B017CF03E15D5C38A8A2E2D8CC526F542E1DE
