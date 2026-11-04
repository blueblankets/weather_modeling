# GOES-18 DSR receipt center-mapping diagnostic

Date: 2026-11-04

Experiment: `goes18_dsr_prospective_capture_v1`

## Scope and method

This read-only check addresses whether the retained coordinate metadata in one
accepted DSR receipt reproduces the frozen airport center indices. It uses the
receipt's axis lengths, scale factors, offsets, and geostationary projection
attributes to reconstruct regular axes, projects each airport, then compares
the nearest reconstructed row and column with the accepted receipt.

The checked receipt is bound by canonical SHA-256
`f2939e5e4fe93be49eb719073edec2d71d08ddd258ecc3799b8fd058fdb894bf`.
No source requests or collector changes were made.

## Result

All eight reconstructed airport centers match the accepted row and column
indices. Machine-readable details are in
`CENTER_MAPPING_DIAGNOSTIC_20261104.json`.

This only confirms center-index consistency under the regular-grid
reconstruction. The raw x/y axis samples and 5x5 pixel centers were not
retained in this receipt, so the check does not validate those coordinates
byte-for-byte or classify per-pixel geometry, DQF, or flux. The source receipt
is nighttime and all-fill; this is not usable DSR flux, a model score, or
market-edge evidence. It does not alter the frozen station-center gate.

## Verification

The focused test file is
`tests/research/test_goes18_dsr_center_mapping_from_receipt_v1.py` (5 passed).
The diagnostic script is
`scripts/research/audit_goes18_dsr_center_mapping_from_receipt_v1.py`.
