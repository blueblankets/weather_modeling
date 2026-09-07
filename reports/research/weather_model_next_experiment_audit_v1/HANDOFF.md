# Handoff

## Current state

- Branch: codex/luna-max-weather-research-audit-v1.
- Audit directory: reports/research/weather_model_next_experiment_audit_v1.
- Existing exploratory diagnostics were preserved and explicitly classified; no existing output was overwritten.
- The final next experiment was not fitted.
- Lead audit status is partial pass for preservation and no-go for model execution.
- Lead approval is required before any new fit, score, source substitution, or settlement-authoritative claim.

## Evidence to review first

1. REPORT.md for the decision summary.
2. SOURCE_CAPABILITY_MATRIX.csv for the capability matrix.
3. EXPLORATORY_ARTIFACT_AUDIT.json for hashes and isolated reproduction.
4. FEATURE_COVERAGE.json for current-run residual coverage and source-ablation dependencies.
5. NBM_EXISTING_WORK_AUDIT.md for the no-recollection identity-binding repair.
6. LEAD_AUDIT.md for independent corrections and remaining gates.
7. EXTERNAL_SOURCE_FEASIBILITY.md for the official-source feasibility audit.
8. NEXT_EXPERIMENT_PREDECLARATION.md for the corrected single candidate.

## Recommended lead decision

Accept the preserved diagnostics as exploratory evidence. Do not yet approve execution until the corrected predeclaration has its own commit and review checkpoint. Do not approve a confirmatory geographic-v2 substitution. The later `legacy_openmeteo_validity_v2` audit has resolved the legacy comparison as a hard drop because the inputs contain post-decision information.

## If approved later

- First repair the NBM materialized-path/recheck-manifest identity binding without recollection.
- Separately create a new experiment ID for the residual candidate.
- Rebuild a training view that includes only the two predeclared residual fields, preserving the existing fold schedule, date weights, two-date embargo, and exact 05:00 test rows.
- Require an independent validator and source/label certificate before interpreting any score.
- Keep proxy-label and settlement-authoritative results in separate reports.
