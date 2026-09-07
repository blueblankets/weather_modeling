# Recommended source shortlist

This shortlist is intentionally capped at three acquisition paths and ranks provenance/causal auditability above convenience.

| Rank | Source | Recommendation | Why |
|---:|---|---|---|
| 1 | **Wethr Forecasts API** | **Conditional candidate; do not approve yet** | One API exposes all requested model IDs, exact historical run pinning, row IDs, run/valid/FH metadata, coordinates, and `inserted_at`. It is especially attractive for LAV-MOS and GFS-MOS. Approval requires the fail-closed contract's backfill/mutation/stability gates. |
| 2 | **Direct NOAA/NCEP/MDL products** | **Provenance comparator / fallback** | Best direct-provider path for LAV-MOS, NAM-family data, and GFS-MOS. It can potentially preserve exact upstream product/file/run identity rather than only an aggregator model label. Historical first-availability still requires proof. |
| 3 | **Direct ECMWF/ECCC producer data path** | **Non-NOAA provenance comparator / fallback class** | Direct-origin alternative for ECMWF-IFS and GEM-GDPS. Exact endpoints, archive retention, licensing, and publication-time evidence should be audited before collection. |

The legacy target-date Open-Meteo archive is not recommended as historical causal evidence because the project has already classified its relevant forecast identities/timing as temporally unverifiable.
