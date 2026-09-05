# Corrected Eight-Station Training Views

Status: **PASS — ready for the unchanged operator-aware benchmark rerun**

Eight one-row-per-decision training views were built from the exact corrected
panel identities recorded by the observation-QC rebuild. The build retained
the existing feature allowlist, three-threshold target surface, causal label
availability requirement, and whole-decision exclusion policy.

## Result

- Input decision groups: 137,712
- Retained decision groups: 111,577
- Excluded for missing causal observation: 26,135
- Compressed output bytes: 3,597,760
- Independent validation verdicts: 8 of 8 PASS
- Rebuild index SHA-256:
  `d9057c3842724a86f20defaf7a89b2becaaaba6e1a545ab4f076cc5f3fa1caf2`

Every validator verifies the corrected panel, producer manifest, and upstream
independent-validation hashes; reconstructs the complete threshold surface;
recomputes the labels from daily maximum; applies the whole-group missing-
observation rule; and compares the resulting view row by row. Two complete
builds produced the same index hash.

## Claim limits and next step

This result proves reproducible training input construction. It does not claim
that the spike policy improves predictive skill or changes the earlier V4
rejection. The next step is to rerun the unchanged operator-aware
probabilistic benchmark on these exact view identities and report the paired
effect of the correction.
