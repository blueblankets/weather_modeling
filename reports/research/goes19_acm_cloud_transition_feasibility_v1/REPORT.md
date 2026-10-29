# GOES-19 ABI Cloud-State Transition Feasibility V1

Date: 2026-10-28  
Researcher: Researcher 2  
Board task: #16 (goes19-acm-cloud-transition-feasibility-v1)  
Branch base: 392209f8e69b4a2e01093180af1d79dc76b13c3c

## Question

Can point-in-time GOES-19 ABI Clear Sky Mask (CSM) observations supply a distinct, timely cloud-clearing signal for updating the remaining-day high-temperature forecast beyond frozen C1?

This is a source-feasibility audit only. No local GOES object was downloaded or parsed, no historical model score was computed, and no market edge is claimed.

## Finding

The CSM is a plausible, distinct input family worth a tightly scoped feasibility and prospective-capture check. NOAA documents per-pixel cloud probability, a four-level cloud class, and a data-quality flag. Candidate features could summarize the latest quality-accepted cloud probability near the settlement station and its recent change. The physical hypothesis is that observed cloud clearing or thickening can update expected remaining solar heating when cloud evolution differs from the weather model forecast.

This finding does not establish that the fields add forecast skill. It does not set the final pixel window, feature formula, station/date scope, score, or market decision rule; those require source inspection and a frozen protocol.

## Official source checks

- NOAA/NCEI lists GOES-19 Clear Sky Mask as public from 2024-10-01 and links both Beta and Provisional documentation. The product table lists 288 CONUS scans per day per satellite for ABI modes 3, 4, and 6 (nominally five-minute cadence). [NCEI GOES-R ABI/GLM product catalog](https://www.ncei.noaa.gov/products/goes-terrestrial-weather-abi-glm)
- The GOES-19 CSM release note describes a four-level mask (clear, probably clear, probably cloudy, cloudy), cloud probability, and a quality flag. It defines DQF 0 as good, 1 as bad, 2 as invalid space view, and 6 as degraded because of focal-plane temperature or missing-channel conditions. The note records that a GOES-19 Planck-coefficient issue affecting the radiative-transfer calculation was resolved on 2024-10-23, while a CSM lookup-table update was planned after provisional status. The actual served product version and current DQF behavior still need to be checked in sample files. [GOES-19 CSM Beta release note](https://www.ncei.noaa.gov/sites/default/files/2024-12/GOES-19_ABI_L2_CSM_Beta_ReadMe.pdf)
- NOAA’s algorithm description says the mask uses spectral, spatial, and temporal tests on ABI observations. This supports testing observed cloud-state change as a separate mechanism, while leaving forecast value unproven. [NOAA STAR Clear Sky Mask description](https://www.star.nesdis.noaa.gov/goesr/product_cp_clearskymask.php)
- I deprioritized GOES-19 Downward Shortwave Radiation (DSR) for this first candidate. Its release note says the GOES-19 DSR/RSR/PAR files were Full Disk only every 10 minutes, without CONUS or mesoscale files, and lists known issues including GOES-16-derived reflectance-to-albedo coefficients, occasionally incorrect retrieval-quality percentages, and resets to the clear-sky albedo time series that can affect retrieval quality. These limitations make CSM the cleaner first source to inspect, not a validated substitute for surface irradiance. [GOES-19 DSR Beta release note](https://www.ncei.noaa.gov/sites/default/files/2024-12/GOES-19_ABI_L2_SW_Radiation_Beta_ReadMe.pdf)

## Overlap check

This is not a repeat of GOES LST/skin-temperature tasks #8 or #10: it tests observed cloud state and cloud clearing rather than surface-temperature retrievals. It is also distinct from neighboring-METAR innovations (#5), NDFD guidance (#13), and the residual-shape head (#15).

## Gates before any evaluation

1. Inspect a small number of real GOES-19 CSM CONUS files and record exact object identity, product version, field names, grid coordinates, scan times, and DQF values.
2. Establish spatial mapping to each settlement station and quantify valid-pixel coverage and gaps without substituting stations or encoding missingness as zero.
3. Start prospective capture with local successful-GET receipt time, UTC scan times, object key, byte count, and SHA-256. Archive timestamps alone do not prove when a revision first became available.
4. Estimate storage and poll cost from the sample before any broader collection.
5. Freeze the feature family and evaluation scope before scoring. Keep market prices out of weather inputs.
6. Keep the exact settlement-label/source gate closed unless independently satisfied. Board task #12 remains PARTIAL/NO-GO on exact rule/version binding; this report supplies no evidence that changes that gate.

## Current decision

Proceed only to source-sample inspection and prospective capture feasibility. Do not score historical rows, claim a model improvement, or promote a trading signal from this audit.
