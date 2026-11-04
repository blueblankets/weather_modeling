# Input-only preflight errata

Two early input-only preflight attempts failed before any candidate scoring:

1. The first assumed 28 distinct global fold IDs; the frozen predictions actually have five global fold IDs and 28 station-fold pairs. The check was corrected to validate both populations separately.
2. The second passed pandas `usecols` in an order that differed from the source header. The selected columns are now explicitly reordered after reading.

Neither attempt opened target labels, CRPS outcomes, or market-price fields. The final preflight completed the exact 42,657-key match, checked all 768 partition hashes, and reported `PASS_INPUT_ONLY`. The final preflight identity and code are frozen in the experiment registry.
