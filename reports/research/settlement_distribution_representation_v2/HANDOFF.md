# Handoff

SOFT_PRIOR_CANDIDATE_REJECTED. Both requested stages are complete and independently
audited. Do not resume fitting, tune the grid, carve out KMSY, or promote V2.
C1 remains the comparator; no production code or data collection changed.

Stage 1 attributes KMSY/tail representation harm to mean forcing:
+0.01789486/+0.01335112 RPS. Integer-bin conversion and endpoint tail folding
preserve C1 within floating-point precision. The safe unbounded prior was
used for one Stage 2 tree family. That family improves pooled bracket RPS
0.08820385 to 0.07852466 but worsens KMSY to 0.08662628 and tails to
0.09160294. Both violate frozen gates. Late RPS improves to 0.04376472.

Branch: `codex/settlement-distribution-representation-v2`, based on origin/main
`a23c989`. Published checkpoints: Stage 1 protocol `abdc819`, Stage 1 results
`e44dd7c`, Stage 2 protocol `c3ecd39`, implementation plus Stage 1 independent
audit `5ec824c`, frozen predictions receipt `eec74d2`. Final results/audit are
in this handoff's commit; use `git log` to resolve its hash. No merge to main.

Read REPORT.md for interpretation; REPRESENTATION_ABLATION.json and METRICS.json
contain every frozen slice. FIT_RECEIPT.json binds inputs, training/calibration/
test partitions, selected grid choices, medians and prediction hash.
INDEPENDENT_STAGE1_AUDIT.json and INDEPENDENT_STAGE2_AUDIT.json verify every
saved row, aggregate and interval. FINAL_AUDIT.json records completion.
The Stage 2 audit hash binds METRICS before completion-only audit metadata;
METRICS retains that original hash explicitly. No scored value was changed.

Local arrays under `data/processed/settlement_distribution_representation_v2/`
are ignored, never committed/uploaded, and recorded with sizes and SHA-256
in REPORT.md and receipts. Full PMFs remain recoverable from analytic C1 plus
stored sparse learned probabilities and weights. Independent audit scripts
are local alongside the arrays with receipt hashes. Their tree models were
not retrained; code, inputs, fold parity and every saved prediction were audited.

Validation: 9 focused/canonical tests pass; lint and whitespace checks pass.
To reconstruct evaluation without fitting, run the analysis script with
`stage2-score`; its result is before audit metadata. Run `finalize-audit` to
verify and attach the independent receipt. Existing fit/Stage 1 guards prevent
accidental overwrite. All dates are exposed retrospective development evidence.
