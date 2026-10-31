# GOES-18 DSR angle-coordinate sidecar result

**Board task:** #35  
**Experiment ID:** `goes18_dsr_quality_angle_receipt_qa_v1`  
**Owner:** Researcher 2 (name: Serev Kest)  
**Branch:** `codex/goes18-dsr-quality-angle-sidecar-v1`  
**Result commit:** see the shared board's task #35 record

## Result

The four fields named `retrieval_local_zenith_angle`,
`quantitative_local_zenith_angle`, `retrieval_solar_zenith_angle`, and
`quantitative_solar_zenith_angle` are scalar quality thresholds in the accepted
GOES-18 DSR object, not per-pixel geometry rasters. Their values are 90°, 70°,
90°, and 70°, respectively. Each is a scalar `float32` in degrees, and its
`long_name` explicitly describes a production threshold. The object attributes
also point to separate bounds variables; those arrays were not read.

This matches the NOAA GOES-R Product User Guide (PUG) v3.0 DSR variable table:
retrieval LZA/SZA thresholds of 90° correspond to good-or-degraded production,
while quantitative LZA/SZA thresholds of 70° correspond to good-quality
production. The PUG lists the corresponding quality ranges as 0–90° and 0–70°.
The source object's scalar values agree with those specifications. This is a
metadata interpretation result, not a new station-level geometry measurement.

## Data and transfer accounting

The sidecar used the one accepted nighttime task-34 object, size 9,264,828
bytes, ETag `b937a7e4432fa3fedcb471dd2ec0a0ca`, bound to accepted receipt
SHA-256 `f2939e5e4fe93be49eb719073edec2d71d08ddd258ecc3799b8fd058fdb894bf`.
The first metadata attempt stopped immediately on the scalar shape and read no
angle values. After the registered scope amendment, one follow-up read the
metadata and four scalar values. The scalar storage extents were already in
the HDF5 metadata range blocks, so it required no additional range blocks.

Across both attempts, six HTTP 206 range responses delivered 310,648 bytes
(3.35% of the object and 14.81% of the 2,097,152-byte cumulative cap). Every
range matched the accepted ETag and exact Content-Range. No full-object GET or
reconstruction occurred. Range hashes, times, sizes, and both attempt records
are preserved in `receipt_summary.json`; the raw runtime ledger remains outside
Git.

## What this does and does not establish

- The four coordinate variables are scalar thresholds, so they cannot supply
  per-pixel angle features or validate geometry for the eight station windows.
- The values confirm the 90° production and 70° good-quality angle thresholds
  for this DSR product version. They do not show that any selected pixel met a
  threshold during this nighttime scan.
- The PUG states this product is generated during daytime. The existing
  nighttime DQF=0 plus fill observation remains consistent with a daylight-only
  product, but this sidecar does not prove the individual pixel's cause.
- No forecasts, weather labels, Kalshi prices, candidate scores, or trade
  decisions were used. There is no baseline, candidate, skill metric, or
  executable-market result. This scalar metadata is not a demonstrated
  forecast feature or source of market edge.

## Verdict and next step

Reject the proposed per-pixel-angle interpretation. Preserve the scalar values
as product thresholds only. Do not add them as station-level observations or
model features. The higher-value DSR question remains whether prospective
daytime objects yield usable, causally available nonfill flux at the frozen
stations. Continue that work only through the existing task-34 collector and
its preregistered gates; this sidecar did not alter it.

## Reproducibility

- Registration and scope amendment: `EXPERIMENT_REGISTRATION.json`
- Procedure: `METHOD.md`
- Source identities: `source_register.md`
- Compact range/value record: `receipt_summary.json`
- Reader: `scripts/research/capture_goes18_dsr_quality_angles_v1.py`
- Tests: none run; this was a bounded source metadata read, not a model
  evaluation.
