# Full-History Daily Outcome Collection V1

## Purpose

Collect the missing daily maximum-temperature label layer needed to join the
completed V6 forecast table and the existing NCEI observation archive into a
full-history causal panel.

The surface is frozen at 20 stations and 2,922 dates per station from
2018-07-01 through 2026-06-30: 58,440 station-dates total. Requests are split
into calendar-year intersections, yielding 180 small, independently resumable
station-year requests.

## Identity and failure policy

- Query ACIS by the exact ICAO/type-5 station identifier.
- Verify returned station identifiers and coordinates against the checked-in
  20-station catalog.
- Store every raw response by SHA-256 and append a hash-protected evidence row.
- Resume a chunk only after revalidating its raw bytes and parsed surface.
- Reject station substitutions, duplicate dates, malformed values, and dates
  outside the request.
- Preserve `M`, blank, or unreturned dates as explicit missing labels. Never
  fill them from observations, neighboring dates, or another station.

The derived station tables and manifest will remain local/ignored data. Their
hashes and coverage report will be committed. Publication to cloud, if useful,
will use an immutable create-only generation and a separate receipt.

## Interpretation limit

ACIS daily maxima are suitable weather-training proxies, but they are not
authoritative Kalshi payout labels. The existing KLAX 2026-01-04 revision case
already proves that distinction. Market evaluation must continue to use exact
captured payouts or an as-of/revision-pinned NWS CLI source.

## Next stages after collection

1. independently validate all raw-response and station-table identities;
2. normalize the NCEI observation bronze over the same surface;
3. assemble station-local decision rows from the immutable V6 forecast shards;
4. build and independently validate the full causal training views; and
5. run a locked chronological confirmation of the frozen V5 location plus
   conditional-width candidate.
