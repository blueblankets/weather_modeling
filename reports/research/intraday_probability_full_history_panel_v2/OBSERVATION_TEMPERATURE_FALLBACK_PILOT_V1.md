# KLAX Observation Temperature Fallback Pilot

Date: 2026-09-01

Status: **PASS WITH LIMITED COVERAGE RECOVERY**

## Result

The accepted Page-2 temperature table was augmented with ledger-bound NCEI
DSI-6401 five-minute temperature records only at timestamps where Page-2 had
no row. Page-2 always wins on overlap; values are never averaged,
interpolated, or borrowed from another station.

- Primary Page-2 rows: 267,498
- Parsed five-minute temperature records: 53,473
- Five-minute/Page-2 overlap timestamps: 53,028
- Five-minute fallback rows added: 445
- Combined rows: 267,943
- Output bytes: 2,388,453
- SHA-256: `44f984726f4d77e89a46f9ec538c936c07d3d2f075bceb80d2b5bbdc0aaaddaf`

The output is deterministic across repeated real-data builds.

## Format finding

The official NCEI manuals show that DSI-6405 Page-1 contains visibility and
wind fields but no temperature element. It therefore cannot be a temperature
fallback. DSI-6401 five-minute records do contain temperature. The parser uses
the METAR `T` group (tenths Celsius), converts it to degrees Fahrenheit, and
excludes and counts records without exactly one valid group.

All ten five-minute source objects were verified against the immutable
terminal ledger at both stored-gzip and decompressed-payload levels. Of the
five-minute records, 168 lacked the required `T` group and were excluded; no
conflicting duplicate timestamp survived.

## Coverage effect

On the exact 302-date, 57-decision-per-date pilot surface:

- missing fresh-observation decisions before fallback: 5,227;
- missing fresh-observation decisions after fallback: 5,110;
- recovered decisions: 117 of 17,214 total (0.68 percentage points).

The limited gain shows that the large Page-2 gaps substantially overlap the
five-minute archive gaps. This fallback is valid and should be retained, but
it does not make the pilot observation-complete. Remaining work must examine
another recorded temperature source or explicitly train/evaluate on complete
decision groups; silent interpolation remains forbidden.
