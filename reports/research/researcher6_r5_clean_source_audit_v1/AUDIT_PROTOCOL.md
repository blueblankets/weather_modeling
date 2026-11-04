# Researcher 6 independent clean-source reproduction of R5

**Scope:** Replay Researcher 5's single preregistered, existing-data-only
nonlinear center correction on the identical 28 frozen C1+B folds and 42,657
development decision keys. The objective is source-to-training-to-result
reproducibility. This audit cannot independently confirm weather generalization
or market profitability from the already-exposed historical sample.

The target model and parameterization are **unchanged**: the Git-committed
Researcher 5 scorer at `3b63cf6`, SHA-256
`7577a4e3a183793895c5428163d9ecc012b4cfb4eca72fe1413add110b8b4495`;
frozen registration SHA-256
`e1205b3946867ad38ee4a12d59d51b0730edce149dc86398408f19ca8436e683`;
and B comparator prediction SHA-256
`1f1cb3b930ff6312bb1ac38926b5b65fd0b7c9def9a52e6d0e9b3c1c7cc7660c`.

The replay extracts the exact committed scorer and published result files
from local Git objects using `git show`. It reads Stage-1 data and LAV
availability artifacts already present beneath the common repository root.
It never opens or copies the unhanded full-history builder worktree and makes
no external data requests.

Several JSON artifacts in Git have had `CRLF` normalized to `LF`.
The audit accepts a metadata source only if its **current raw bytes** or
the precisely reconstructed bytes obtained by globally converting LF to
CRLF match both the pinned SHA-256 and byte count. Arbitrary edits, any
other transformation, or source paths outside this independent checkout
fail closed. Recovered copies live in an isolated ignored audit directory;
all source files and protected benchmark files remain unchanged.

The archived B sidecar manifest embeds an absolute location in the
unhanded upstream worktree. The audit must intercept that exact reference
before filesystem I/O and use the clean local B sidecar only after checking
its original SHA-256
`4c6cb42ab2a35b5b0a6863c32034444065c2555e94626e17397bf2f75ae88375`.
Unknown absolute source paths are rejected. The output must record the
redirected clean path and verified digest.

An initial numerical replay matched the published model but its resolver
had not intercepted the B sidecar absolute path. That run is **superseded
for source-provenance purposes**. A full replay after the corrected
redirection must complete before any clean-isolation claim.

The audit reruns the original B ridge and calibration for all 28 folds
before running R5's untouched nonlinear candidate training and calibration.
Every weather prediction key and score is compared to the published
Git-committed R5 result. Differences above 1e-7°F in row-level center/CRPS,
any label/key/fold/selected-blend difference, or a pooled score change above
1e-9°F fail the audit.

Command:

```powershell
python -m pytest -q tests/test_audit_researcher6_r5_clean_source_v1.py
python scripts/research/audit_researcher6_r5_clean_source_v1.py --preflight-only
python scripts/research/audit_researcher6_r5_clean_source_v1.py --score
```

All outputs are retrospective development evidence. Independent review of
weather-source first availability, the ACIS versus current Kalshi settlement
operator, and prospective shadow forecasts/quotes remains open on tasks
#21/#11. A successful replay is a provenance audit, not a production
promotion or a new experiment score.
