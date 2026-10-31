# GOES-18 DSR quality-angle sidecar method

**Board task:** #35  
**Experiment ID:** `goes18_dsr_quality_angle_receipt_qa_v1`  
**Status:** registered before any sidecar NOAA range read  
**Owner:** Researcher 2  

## Question

The task-34 nighttime receipts have DQF=0 and raw DSR fill at every selected
pixel. Current receipt metadata names retrieval and quantitative local- and
solar-zenith coordinate fields, but the task-34 collector did not capture those
arrays. This one-object sidecar will determine whether their per-pixel values
clarify that combination and check station-center angle screens against actual
window geometry. It is not a daylight availability, forecast, or market test.

## Frozen source and transfer bound

Read only the already accepted nighttime object:

- key: `ABI-L2-DSRF/2026/304/04/OR_ABI-L2-DSRF-M6_G18_s20263040440210_e20263040449518_c20263040455133.nc`
- accepted receipt SHA-256: `f2939e5e4fe93be49eb719073edec2d71d08ddd258ecc3799b8fd058fdb894bf`
- ETag: `b937a7e4432fa3fedcb471dd2ec0a0ca`
- object size: 9,264,828 bytes
- selection: the same eight frozen 5x5 windows and recorded row/column identities
- fields: `retrieval_local_zenith_angle`, `quantitative_local_zenith_angle`,
  `retrieval_solar_zenith_angle`, and `quantitative_solar_zenith_angle`

The hard cap is **2,097,152 new range-response payload bytes** across metadata and
angle data, less than 23% of this object. This replaces the sidecar task's
initial generic 64 MiB ceiling. No full-object GET or reconstruction is
permitted. Every response must be an exact HTTP 206 range with matching object
size, ETag, and Content-Range; each payload hash and byte count is retained.
The reader must stop before requesting any range that would exceed the cap.

## Two-phase procedure

1. Verify the local accepted receipt's SHA-256 and use only its frozen object
   identity and pixel windows.
2. Before angle data reads, open the source using bounded range access; verify
   HEAD size and ETag; inspect only HDF5 metadata for the four named variables.
3. Determine the deduplicated, 65,536-byte-aligned response-block plan for the
   selected 5x5 chunks. Count metadata requests already made and require the
   projected total to stay within the remaining cap. If the plan cannot be
   bounded, stop with no-go.
4. Fetch only the selected chunks, pin each request with `If-Match`, verify exact
   response identity and hash, and preserve field fill/missing values.
5. Compare the four angle fields with the receipt's raw DSR/DQF pixels and
   current GOES-R PUG v3.0 geometry limits. Report only source-quality evidence.

The station-center schedule uses a derived solar-elevation threshold; the
sidecar will check actual pixel coordinate values without claiming the center
calculation represents every pixel. DQF and raw DSR remain separate evidence: a
DQF value alone never makes a fill-valued flux usable.

## Stop conditions and prohibited inputs

Stop before a data payload request if any coordinate field is absent, the source
identity changed, the planned transfer exceeds the 2 MiB bound, or the reader
would need a non-range/full-object request. Do not access labels, forecasts,
Kalshi prices, candidate scores, or trading decisions. Do not edit or interrupt
the task-34 collector or its source. Keep raw pixel arrays out of Git; commit
only the method, compact receipt identities/range hashes, interpretation, and
report.
