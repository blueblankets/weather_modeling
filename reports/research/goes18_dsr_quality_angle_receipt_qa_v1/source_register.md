# Source register

## GOES-18 DSR object

- Public source: `https://noaa-goes18.s3.amazonaws.com/ABI-L2-DSRF/2026/304/04/OR_ABI-L2-DSRF-M6_G18_s20263040440210_e20263040449518_c20263040455133.nc`
- Accepted task-34 receipt SHA-256 (canonical JSON): `f2939e5e4fe93be49eb719073edec2d71d08ddd258ecc3799b8fd058fdb894bf`
- Accepted task-34 receipt file-byte SHA-256: `d7cea5eea280dd6c28137899737c1cdcd801c817f54ee79d29699eb382aa9d02`
- Object size: 9,264,828 bytes
- ETag: `b937a7e4432fa3fedcb471dd2ec0a0ca`
- Sidecar transfer: 6 exact range responses, 310,648 bytes cumulative; hashes and response identities are in `receipt_summary.json`.
- Access: public HTTPS byte ranges, with `If-Match` pinned to the accepted ETag. No credentials used.
- Scope: one nighttime scan. No weather labels, forecast values, market quotes, or outcome data were accessed.

## Product specification

- NOAA OSPO, *GOES-R Series Product Definition and Users' Guide, Volume 5: Level 2+ Products*, version 3.0, effective September 11, 2025.
- DSR section 5.26.6, Table 5.26.6-2, pages 593–594.
- Official PDF: `https://www.ospo.noaa.gov/resources/documents/PUG/GS%20Series%20416-R-PUG-L2%20Plus-0349%20Vol%205%20v3.0%20final.pdf`
- The table describes these coordinate fields as scalar threshold angles. It lists retrieval local/solar zenith thresholds at 90° for good-or-degraded production and quantitative thresholds at 70° for good-quality production; the associated angle ranges are 0–90° and 0–70°.
- PUG section 5.26.6 says DSR product data are generated during daytime. Product specification metadata does not establish object publication time relative to any market decision; no such causal market timing analysis was performed here.

## Reproducible local inputs

- The accepted task-34 receipt is validated using its canonical JSON SHA-256, not the file-byte SHA-256.
- Reader source: `scripts/research/capture_goes18_dsr_quality_angles_v1.py`
- Compact committed record: `receipt_summary.json`
- Full ignored runtime receipt: `data/raw/goes18_dsr_quality_angle_receipt_qa_v1/angle_receipt.json`
