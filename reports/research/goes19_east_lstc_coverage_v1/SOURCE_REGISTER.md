# GOES-19 LST-C source register

Checked 2026-10-28. The experiment is a source/coverage feasibility screen only.

| ID | Source | Evidence and role | Limitation |
|---|---|---|---|
| S01 | NOAA NCEI, GOES-R ABI/GLM product table: https://www.ncei.noaa.gov/products/goes-terrestrial-weather-abi-glm | Lists GOES-19 ABI LST public from 2024-10-01 and the product's LST description; current table marks GOES-19 LST provisional. | Product maturity is provisional, not full validation. |
| S02 | NOAA Open Data registry: https://registry.opendata.aws/noaa-goes/ | Identifies public bucket `noaa-goes19`, no AWS account requirement, open data terms, and the GOES-19 transition to the East position in April 2025. | Registry availability does not establish the first time each historical object became available. |
| S03 | NOAA GOES-R operations: https://www.goes-r.gov/ | Current satellite position/role; GOES-19 at 75.2°W as East after the 2025 transition. | Current role information does not certify a historical product's receipt time. |
| S04 | NOAA NCEI GOES LST metadata: https://www.ncei.noaa.gov/access/metadata/landing-page/bin/iso?id=gov.noaa.ncdc%3AC01521 | Defines the ABI L2 LST product and links product metadata for platform-specific data. | Metadata describes the product, not point-in-time archive ingestion or version history. |
| S05 | GOES-18 predecessor stop: `reports/research/goes_lst_skin_air_gradient_v1/STOP_REPORT.md`, branch `codex/goes-lst-skin-air-v1`, report commit `95697f5` | Source/coverage STOP: 10.33% train rows, 13.70% test rows, and only KLAX/KPHX met >=20 valid station-dates. | This is evidence for GOES-18 only; it is not a GOES-19 performance result. |

NOAA objects are publicly accessible and no paid services are used. Preserve object key, S3 metadata, byte count, ETag, raw SHA-256, retrieval time, parser version, and re-acquisition route in the resulting catalog/ledger.