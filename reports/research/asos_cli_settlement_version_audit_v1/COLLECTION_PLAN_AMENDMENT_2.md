# Collection plan amendment 2 — identity checks and CLI record marker

- **Amended:** 2026-10-29 02:53:45 UTC.
- **Scope:** parser/identity clarification only. The frozen station-event
  population, source date range, product families, 100 MiB retrieval cap, and
  comparison rules do not change.

## KBOS report-location token

Raw `CLIBOS` headers in the archive name the report location `THE BOSTON MA`,
while the captured contract rules identify Boston Logan Airport. The exact
`CLIBOS` PIL plus station-specific WFO/product mapping binds the target; the
report body does not repeat “Logan”. Therefore the content check uses `BOSTON`
for the body and retains `CLIBOS` and the market rule as the station identity
evidence. It no longer requires “LOGAN” in each body excerpt.

## CLI maximum record marker

Some NWS CLI maximum rows append `R` to an integer (for example `88R`) to mark
a record. The parser now retains the raw product unchanged, records the
normalized integer high, and captures the adjacent local time. This is a
format marker, not a degree adjustment. Missing `MM` values remain missing.

The corrected-center DSM collector also records a source-member key from the
archive timestamp, request center, requested PIL, and raw member hash because
the DSM member body itself omits its WMO line and PIL. It does not fabricate
either value as observed text.
