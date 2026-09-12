# Handoff

The Stage 1 protocol is published at commit
`abdc81975d79ae3d938966c644024ecc697a522a` on
`codex/settlement-distribution-representation-v2`.

Run the focused tests before publication. Then commit and push the script,
tests, `REPRESENTATION_ABLATION.json`, `METRICS.json`, `REPORT.md`,
`FINAL_AUDIT.json`, and this handoff. Do not add `data/processed/settlement_distribution_representation_v2/stage1_rows.npz`.

Only after that checkpoint is remotely visible may Stage 2 begin. Its frozen
baseline is `ROUNDING_BIN_DISCRETE`; the rejected V1 mean-tilted representation
must not be used as a prior. Stage 2 must have its own predeclaration and may
test one bounded, regularized soft-prior tree family only.
