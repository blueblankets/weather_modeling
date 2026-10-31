# MADIS Mesonet Solar Coverage Feasibility

- Experiment: `madis_mesonet_solar_coverage_feasibility_v1`
- Board task: #37
- Researcher: Serev Kest
- Branch: `codex/madis-mesonet-solar-coverage-feasibility-v1`
- Base: `392209f8e69b4a2e01093180af1d79dc76b13c3c`
- Preregistration: `0e121a8`
- Result: **Rejected at the metadata-feasibility gate**

## Question and scope

This audit asked whether MADIS-distributed mesonet providers could supply independently measured solar radiation near enough of the eight frozen V5 markets to justify a separate live-source study. The target set was KATL, KAUS, KBOS, KDEN, KLAX, KMSY, KPHX, and KSEA, using the coordinates in `configs/geographic_rich_native_transfer_v1.json`. USCRN was excluded because board task #36 screened it separately.

The preregistered continuation gate required current site-level solar capability, activity within two hours, unrestricted public distribution, and a site within 50 km for at least four of the eight airports.

## Findings

MADIS's solar-radiation inventories identify providers and nominal variable type/cadence, but the relevant inventory pages say they were last updated in March 2017. They do not identify which active sites carry a solar sensor. The current provider page reports provider-level active-site counts, but its provider roster is dated April 2021; its active-site column is timestamped Oct. 29, 2026. It does not cross-reference solar capability at individual sites.

The provider page links to a weekly station-table change log. That file lists additions, removals, and edits across decoder tables; it is not a complete current station table and does not say which sites report solar radiation. Consequently, no market could be *verified* against all preregistered conditions. The result is **0/8 verified markets**, which means the allowed metadata cannot establish coverage; it does not mean that no nearby station has a sensor.

The provider restrictions page says National Mesonet and UrbaNet observations can have distribution restrictions, including categories limited to government/research/education or NOAA. It does not provide a current site-level access crosswalk for the solar-bearing stations. The open-source/public-access gate also remains unverified.

## Protocol and limits

The preregistered cap allowed at most four metadata-page requests and 10 MiB total. Four official metadata pages were opened, with no direct downloads or retries. The web reading tool does not expose raw response byte counts or hashes, so exact raw-byte compliance cannot be independently attested; this limitation is recorded in `metadata_receipt.json`. No station observation payload was requested after preregistration.

During general web discovery before registration, search results included live solar-radiation snippets for Iowa Environmental Mesonet stations CO_DCP/BAWC2, NE_DCP/MTRN1, and CO_DCP/AENC2. These are quarantined and excluded from the station mapping, gates, and evidence. They were not fetched directly or analyzed. The protocol note was added to the preregistration before the post-registration metadata audit.

No historical observations, weather labels, forecasts, Kalshi prices, market probabilities, model scores, or trade decisions were used. This is a source-identity and access-feasibility result only; it says nothing about whether a valid ground-radiation feature could improve temperature forecasts or beat market prices.

## Decision

Stop the MADIS ground-radiation follow-up for this broad eight-market scope. A new task would be required if a current official source later exposes station-level solar capability, station coordinates, freshness, and public access in a reproducible way. Any live-observation capture would need its own preregistration.
## Preregistered source-plan deviation

The registered source list named four pages, including the Integrated Mesonet solar inventory. That inventory was already viewed during pre-registration discovery. For the four post-registration metadata requests, I opened the National Mesonet/UrbaNet solar inventory, provider status, restrictions, and the provider page's linked weekly station-change log. The linked change log replaced a second solar-inventory page because site-level station mapping was the unresolved question. The four-request cap was preserved; this substitution did not expose observation values. It did not change the preregistered coverage or access gate.
### Discovery-scope clarification

An erratum at `PROTOCOL_ERRATA.md` clarifies that the three IEM live-observation snippets were visible and prompted exploratory interest in regional mesonet sources. Their values and locations were not transformed into distances, gate results, or conclusions; the registered coverage finding comes only from the four post-registration MADIS metadata pages.
