# GOES-18 DSR quality-angle coordinate sidecar

**Board task:** #35  
**Experiment ID:** `goes18_dsr_quality_angle_receipt_qa_v1`  
**Owner:** Researcher 2  
**Amendment:** scalar-coordinate inspection after metadata preflight

## Question and scope

The accepted task-34 nighttime object has DQF=0 and raw DSR fill at the chosen
pixels. The task-34 receipt names retrieval and quantitative local- and
solar-zenith coordinate variables, but does not contain their metadata. This
sidecar checks whether those named variables are scalar quality thresholds or
per-pixel geometry fields, and records their scalar metadata and values if they
are scalars.

The first sidecar metadata preflight found the first named coordinate had HDF5
shape `()`. It stopped before reading any angle value or raster. Its three
range responses totaled 155,324 bytes. The amended scope therefore reads only
HDF5 metadata and bounded scalar values for the four named variables. It does
not read any of the eight 5x5 station windows or make a station-window geometry
claim.

## Frozen source and cumulative transfer bound

Read only the already accepted nighttime object:

- key: `ABI-L2-DSRF/2026/304/04/OR_ABI-L2-DSRF-M6_G18_s20263040440210_e20263040449518_c20263040455133.nc`
- accepted receipt SHA-256: `f2939e5e4fe93be49eb719073edec2d71d08ddd258ecc3799b8fd058fdb894bf`
- ETag: `b937a7e4432fa3fedcb471dd2ec0a0ca`
- object size: 9,264,828 bytes
- fields: `retrieval_local_zenith_angle`, `quantitative_local_zenith_angle`,
  `retrieval_solar_zenith_angle`, and `quantitative_solar_zenith_angle`

The hard cap is **2,097,152 range-response payload bytes cumulative across all
sidecar attempts**. The first attempt used 155,324 bytes, leaving 1,941,828
bytes before the amended attempt. Repeated metadata reads count again. The
reader validates its prior ignored runtime receipt before accessing the
source, then gives the range reader only the remaining allowance. It rejects
unexpected response headers before reading a range body and pins each GET to
the accepted ETag. Full-object GETs and object reconstruction are prohibited.

## Procedure

1. Verify the accepted receipt using the collector's canonical JSON digest and
   confirm the frozen object identity and station set locally.
2. Validate the existing sidecar byte ledger and derive the remaining
   cumulative allowance before opening the source.
3. Issue a HEAD and metadata-first range reads; require the exact accepted size,
   ETag, and byte-range support.
4. Inspect the four named HDF5 variables' shape, dtype, storage, fill value, and
   attributes. Require all four to be scalars (`shape == ()`) before planning
   any value read. If any are not scalar or their storage cannot be bounded,
   stop without reading angle-array payloads.
5. Deduplicate the aligned range blocks needed for the scalar values. Include
   all prior attempt bytes and all metadata ranges in the cap calculation. Read
   only those scalar values if the complete plan stays within the remaining
   budget.
6. Preserve per-range hashes, byte counts, ETag, Content-Range, and every
   attempt in the ignored runtime ledger. Commit only compact metadata and
   interpretation, never raw pixel arrays.

## Interpretation limits

Scalar quality-angle coordinates describe quality thresholds or bounds; they
are not per-pixel local/solar geometry. Their values cannot validate each
station window or establish daylight usability. DQF and raw DSR remain separate
evidence: DQF=0 alone does not make fill-valued flux usable. This one nighttime
object cannot establish daylight coverage, forecast skill, or trading value.

Do not access labels, forecasts, Kalshi prices, candidate scores, or trading
decisions. Do not edit or interrupt the task-34 collector.
