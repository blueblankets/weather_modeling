# Predeclaration: prequential trailing C1+B station bias

**Board task:** #97  
**Experiment ID:** `researcher3_online_center_bias_v2`  
**Status:** corrected input identity; declared before candidate scoring  
**Registration:** `experiments/registry/researcher3_online_center_bias_v2.json`  
**Research brief/source register:** `reports/research/researcher3_online_center_bias_v2/BRIEF.md`

The only candidate is a station-specific mean of complete station-date C1+B center errors from a fixed 30-calendar-day window ending seven days before each target date. It requires 15 complete prior dates, uses exact parent fallback otherwise, and does not alter the parent probability scale. The single primary weather score and all safety gates are frozen in the JSON registration. The visible 2026 ACIS-proxy panel is already exposed, so any result is development evidence only.

The v1 preflight failed on its mistyped folds hash before candidate scoring. This v2 registration corrects only that artifact identity; no candidate score has been computed.