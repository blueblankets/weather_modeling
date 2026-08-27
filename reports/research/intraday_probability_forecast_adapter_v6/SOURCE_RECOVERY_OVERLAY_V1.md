# Canonical Source Recovery Overlay V1

Status: **PASS for exact-cycle integration; source coverage remains NO-GO**

The canonical V6 launch path now reads two ordered, read-only roots per source
family: the original checkpoint root and the published targeted-retry root.
Recovery files are not copied into or substituted for the original collection.
If both roots provide the same canonical weather key, the adapter's existing
duplicate-key guard fails closed.

## Locked recovery identity

- GCS prefix: `gs://kalshi-weather-research-noaa-native-20260712/intraday-data-foundation-v1/source-gap-retries-v1/20260825T220316Z-cb51f72`
- Reviewed overlay-lock canonical SHA-256: `0c8b9979b9a65940d7700f9cc7b71df38420373e0a16258be399ec1f26c57d6a`
- Generation receipt canonical SHA-256: `ecac3360d717d8e0268b7feaef1e07c7c579b8ab89a74b0397cf766984c00c30`
- Receipt objects: 1,177 / 17,349,810 bytes
- Recovered cycles: 1,174
- Remaining non-OK family/cycle rows: 414

The preflight and independent validator both verify the reviewed lock, receipt,
versioned GCS URI and generation, object size and content hash, recovered-cycle
inventory, remaining-cycle inventory, and exact receipt/artifact bijection.

## Reconciled readiness

The regenerated `FULL_HISTORY_PREFLIGHT_20260827.json` reports only the current
residuals:

- GEFS operational: 18
- GFS GDEX: 15
- HRRR temperature: 190
- HRRR supplemental: 191

Total: **414**. Package engineering remains GO. Source readiness, IAM readiness,
execution authorization, and therefore overall launch readiness remain NO-GO.
No full-history payload execution was started.

## Runtime efficiency

Both base and recovery roots are scanned by requested `runs/YYYY/MM/DD`
partitions. A monthly job therefore enumerates only its required day buckets,
not the full multi-year object tree.
