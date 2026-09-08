# KLAS 2023-09-01 09:30Z LAV parser anomaly

Date: 2026-09-07

## Finding

The stopped collection was not caused by the three-column fixed-width decoder
losing alignment. In the official archived object
`lmp_lavtxt.202309.0930z.gz`, the KLAS 2023-09-01 09:30Z TMP row is exactly:

```text
 UTC  10 11 12 13 14 15 16 17 18 19 20 21 22 23 00 01 02 03 04 05 06 07 08 09 10
 TMP  87 86 85 84 83 83 84 85 87177 86 86 82 79 83 85 79 77 77 74 74 71 73 73 74
```

The 10th three-column TMP field is therefore literally `177`, valid at 19Z.
Scanning every canonical-station TMP field in this monthly 09:30 object found
exactly one configured-range violation: this KLAS field.

Adjacent source cycles make a layout interpretation implausible: the KLAS
08:30Z cycle forecasts 88F at 19Z and the 10:30Z cycle forecasts 86F at 19Z.
The next KLAS 09:30Z daily blocks are normally formatted and contain plausible
temperatures.

NOAA MDL's LAMP alphanumeric card documents numerical missing values as `99` or
`999`. Because TMP occupies a three-column field, `999` is the unambiguous TMP
missing sentinel; `99` must remain available as a valid Fahrenheit temperature.
`177` is not a documented missing code. It is classified here as an isolated
upstream invalid numeric value, not silently decoded as a temperature or a
generic missing sentinel.

Official format evidence:
https://vlab.noaa.gov/web/mdl/lamp-card-2.6.0

## Fail-closed repair

The corrected config contains an exact anomaly allowlist binding all of:

* source filename `lmp_lavtxt.202309.0930z.gz`;
* station `KLAS`;
* model initialization `2023-09-01T09:30:00Z`;
* horizon index 9;
* raw token `177`;
* action `preserve_as_null`.

Only that exact field is preserved as a null temperature with explicit anomaly
metadata. Any different out-of-range value, source object, station, cycle, or
horizon still fails closed. Documented `999` TMP missing fields are also kept as
nulls with their missing-horizon indices. The raw compressed source object and
its SHA remain immutable evidence.

The regression fixture in
`tests/fixtures/lav_klas_20230901_0930_anomaly.txt` is copied from the archived
native fixed-width block.

