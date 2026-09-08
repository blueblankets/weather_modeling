# Settlement alignment implementation handoff

Branch: `codex/settlement-window-alignment-v1`; base `9001c3a`.
All writes are confined to the existing `.settlement-window-alignment` worktree.
The unrelated original checkout is read-only input evidence.

Phase 1: diagnostic inventory independently verified. Four focused boundary
tests pass. Original counts reproduce, including the three-threshold distinction
and the KBOS source-LST example. See REPORT.md and independent_inventory.json.

Remaining required phases: production helper and integration tests; versioned
derived rebuild with full threshold/availability comparison; corrected V5 and
available dependent evaluations; final audited reporting and synchronization.
This checkpoint is not a final model result or an availability certification.

Reproduction:

```text
../.venv/Scripts/python.exe scripts/research/verify_settlement_window_diagnostic_v1.py
../.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider --basetemp .codex_tmp/phase1_tests tests/test_settlement_window_alignment_v1.py
```
