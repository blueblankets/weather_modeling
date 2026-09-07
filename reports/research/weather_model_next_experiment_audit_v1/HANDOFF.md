# Handoff

## Current state

- Branch: codex/luna-max-weather-research-audit-v1.
- Audit directory: reports/research/weather_model_next_experiment_audit_v1.
- Existing exploratory diagnostics were preserved and explicitly classified; no existing output was overwritten.
- The final next experiment was not fitted.
- Lead approval is required before any new fit, score, source substitution, or settlement-authoritative claim.

## Evidence to review first

1. REPORT.md for the decision summary.
2. SOURCE_CAPABILITY_MATRIX.csv for the capability matrix.
3. EXPLORATORY_ARTIFACT_AUDIT.json for hashes and isolated reproduction.
4. FEATURE_COVERAGE.json for current-run residual coverage and source-ablation dependencies.
5. NBM_EXISTING_WORK_AUDIT.md for the no-recollection identity-binding repair.
6. NEXT_EXPERIMENT_PREDECLARATION.md for the single frozen candidate.

## Recommended lead decision

Approve only the audit/repair work and the predeclared current-run-residual experiment design. Do not approve a confirmatory geographic-v2 substitution or a causal legacy comparison on the current evidence.

## If approved later

- First repair the NBM materialized-path/recheck-manifest identity binding without recollection.
- Separately create a new experiment ID for the residual candidate.
- Rebuild a training view that includes only the two predeclared residual fields, preserving the existing fold schedule, date weights, two-date embargo, and exact 05:00 test rows.
- Require an independent validator and source/label certificate before interpreting any score.
- Keep proxy-label and settlement-authoritative results in separate reports.
