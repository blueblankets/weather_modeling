# Source collection and integrity report

**Task:** board #7

**Experiment:** `nbm_qmd_maxt_distribution_v1`
**Checkpoint:** collection and source-integrity stage; no outcome or market score has been opened.

## Source and extraction

Collected the public NOAA NBM probabilistic text bulletin for the 07Z issue on each of the 60 frozen event dates. The object pattern is `blend.YYYYMMDD/07/text/blend_nbptx.t07z`. The [NOAA NBM download page](https://vlab.noaa.gov/web/mdl/nbm-download) documents the NBP full-text product and its all-station bulletin structure. The [NBM text archive page](https://vlab.noaa.gov/web/mdl/nbm-text-archives) documents the archive object pattern. The [v4.3 text card](https://vlab.noaa.gov/web/mdl/nbm-textcard-v4.3) identifies `TXNP1/2/5/7/9` as the 10th, 25th, 50th, 75th, and 90th percentile temperature fields and describes MaxT as the 18-hour 12Z-to-06Z window.

The collector accepted only station blocks headed `NBM V4.3 NBP GUIDANCE`, selected the first column with `FHR=17`, and parsed those five fields for stations needed by the frozen key set. It made one sequential request sequence at a time with a one-second inter-date delay, verified HEAD/GET ETag, Last-Modified, and Content-Length identity, wrote compressed raw files atomically, and appended progress to its ledger.

## Coverage and timing

- Frozen population: 245 station-date keys across 60 event dates and eight stations.
- Accepted source objects: 59 of 60 dates; no 404 or missing-object response.
- Forecast rows available after the timing gate: 244 of 245 keys (99.59%).
- All station coverage gates passed. KLAX has 57 of 58 keys (98.28%); each other station has 100% coverage.
- One key, KLAX on 2026-02-21, was excluded. The source returned HTTP 200 with Last-Modified `2026-02-21T14:11:30Z`, ETag `"ab6152d9e84df887b75578fffae618de"`, and length 34,806,674 bytes. With the registered 15-minute margin, availability is 14:26:30Z, after its 13:00Z decision. No GET or score was made for that key.
- Three transient DNS retries were logged and recovered. The only terminal failures are repeated attempts for the same late 2026-02-21 object.

The source timestamp is archive metadata and is used as the registered conservative availability proxy. It does not independently establish when NOAA's operational recipient first received the bulletin. The 18-hour NBM MaxT window also differs from the full station-local settlement day; the experiment treats it as a predictor and scores it against the actual settlement label, without claiming target-window equivalence.

## Integrity results

The terminal audit rehashed and reparsed all 59 accepted source objects. Raw bytes total 2,053,593,766; compressed bytes total 297,472,750. Every compressed SHA-256 and decompressed SHA-256 matched its manifest entry, every parsed station/quantile tuple matched the manifest, and the full HEAD recheck preserved recorded source identity. The registered overall and per-station coverage floors passed.

Tracked data artifacts in this directory:

- `source_manifest.json`: exact copy of the collector source manifest; SHA-256 `f52091416a57b9c53a04ef7996e5aaa08a5becb7d2480427f824a800c0563232`.
- `nbp_quantiles.csv`: normalized source quantiles for 244 available keys; SHA-256 `79cdf6707716d78a0101e758374e577d1f5ac19c522e22d35cbfdb165f3ef81a`.
- `collection_integrity.json`: per-object hashes, byte counts, station coverage, ledger counts, and gate result.
- `collection_exclusions.json`: the late-object metadata and affected key.

Raw bulletins, append-only ledger, and resumable collector manifest remain under ignored `data/external/nbm_qmd_maxt_distribution_v1/collection/`. Resume with:

```powershell
python scripts/research/collect_nbm_nbp_maxt_v1.py --output-root data/external/nbm_qmd_maxt_distribution_v1/collection --request-delay 1
```

## Decision

Source identity, parser, local integrity, recheck, and coverage gates pass for the available 244 rows. Proceed to build the outcome-free forecast file using the frozen C1 location/scale fields, commit its hash lock, and only then score weather CRPS. Market fields remain unopened until the weather score is committed.
