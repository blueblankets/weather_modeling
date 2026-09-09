# MADIS bounded parity feasibility — source parity / market latency v1

Date: 2026-09-09 UTC

## Credential state in this audit worktree

The bounded audit checked only for safe credential exposure. No environment
variable whose name begins with `MADIS` is present, and no local MADIS credential
file is present in this isolated worktree. The only local dotenv-style file is
the committed `.env.example`; `.env` itself is gitignored.

Therefore **no authenticated MADIS request was made**. No password was printed,
placed on a command line, copied into an artifact or hashed into a manifest.

To run a future bounded authenticated sample under the frozen predeclaration,
configure locally:

```text
MADIS_USERNAME=<account username>
MADIS_PASSWORD_FILE=<path to an ignored file containing only the password>
```

The audit must read the password file at runtime; the password must not be stored
directly in a command or report.

## Exact public products that are useful without restricted research data

MADIS explicitly lists unrestricted/public data families that can be tested
first:

1. **OMO / 1-minute ASOS** — `LDAD/hfmetar/netCDF`, no restrictions. This is a
   distinct binary One Minute Observation product, not METAR. The operational
   1-minute feed has been fully handled since November 2017 and is therefore
   historically relevant to the 2018-07+ project period.
2. **Standard METAR** — `point/metar/netcdf`, within the unrestricted
   meteorological-surface/non-mesonet class.
3. **Category-3/full-distribution mesonet networks** — provider-by-provider
   entries marked restriction category 3 are public/full distribution. Examples
   currently listed by MADIS include APRSWXNET/CWOP, CRN, AZDOT, CADOT, CoAgMet,
   DEDOT and VADOT; exact station/provider inclusion must still be frozen before
   a model experiment.
4. Other surface networks that MADIS labels unrestricted, such as public RWIS
   where the provider restriction is category 3.

Official references:

- https://madis.ncep.noaa.gov/madis_restrictions.shtml
- https://madis.ncep.noaa.gov/mesonet_providers.shtml
- https://madis.ncep.noaa.gov/madis_OMO.shtml
- https://madis.ncep.noaa.gov/madis_sample_data.shtml

## Restricted-data / real-money-use risk

MADIS uses provider distribution categories:

- category 2: government/research/education;
- category 2*: sponsored access;
- category 3: public/full distribution;
- category 4: NOAA only.

Non-full-distribution observations may not be redistributed. MADIS also provides
a sponsored-access mechanism for private companies participating in joint
projects, but only participating providers are included and use is constrained to
the sponsored project.

For this project, category-2/2* research-restricted mesonet observations must
remain **RESEARCH_ONLY** unless MADIS provides written confirmation that the
specific live real-money Kalshi model/trading use is permitted. Access to a
research account by itself is not treated as that permission.

Aircraft-based observations are even clearer: MADIS states that restricted
real-time aircraft reports may not be made available to commercial entities and
may not be used to develop products/services for sale. The audit therefore
classifies restricted real-time ABO as **REJECTED_FOR_LIVE_TRADING** absent a
different explicit written authorization directly from MADIS/providers.

Official references:

- https://madis.ncep.noaa.gov/madis_restrictions.shtml
- https://madis.ncep.noaa.gov/sponsored_access.shtml
- https://madis.ncep.noaa.gov/acars_restrictions.shtml

Questions about whether a particular category-2/2* provider may be used in a
real-money trading model require written MADIS confirmation; the relevant
support contact published by MADIS is `NCEP.List.MADIS_Support@noaa.gov`.

## Historical/live parity and causal-timing caveat

MADIS documentation makes a causal backtest from finalized hourly files unsafe
unless first-ingest timing is separately reconstructed or bounded:

- Surface observations arrive asynchronously; current and previous hour files
  are processed every five minutes.
- Mesonet report lag (MADIS availability minus observation time) is typically
  about 8–45 minutes and can be longer.
- MADIS database access after stage-2 QC is on average about eight minutes after
  **receipt**; the full QC suite is available about eleven minutes after receipt.
- Observations arriving more than two hours late enter daily data-recovery
  processing, including reprocessing windows for data 1, 7 and 35 days old.
- Hourly files are organized primarily by **observation time**, so later-recovered
  observations can appear in the historical representation of an earlier hour.
- MADIS describes its archive as saved real-time data dating to July 2001, but
  archive presence alone does not prove when a row was first visible to a live
  consumer.

Official references:

- https://madis.ncep.noaa.gov/madis_database.shtml
- https://madis.ncep.noaa.gov/madis_sfc.shtml
- https://madis.ncep.noaa.gov/madis_mesonet.shtml
- https://madis.ncep.noaa.gov/faq_historicaldata.shtml
- https://madis.ncep.noaa.gov/data_application.shtml

This is exactly the failure mode the project research direction already warns
about: `observation_time_utc <= decision_time_utc` is insufficient unless a
qualified first-available time also clears the decision time.

## Feasible exact parity experiment once credentials are configured

The smallest useful bounded sample should start with **public OMO** and one or
more category-3 mesonet providers, not restricted networks:

1. Capture live hourly/current files prospectively before and through their
   updates, preserving every byte version, retrieval time, QC state and row
   identity.
2. For each row, retain provider/network, station id, coordinates/elevation,
   observation time, data source, variables/precision, QC flags and first local
   receipt.
3. After archive rollover/data-recovery windows, obtain the saved-real-time
   archive representation for the exact same product/provider/station/hour.
4. Compare exact keyed scientific rows and QC flags, not just temperature values.
5. Detect late-added rows and QC/value revisions explicitly.
6. Separately compare live receipt time against the existing NOAA/IEM target and
   nearby-observation feeds. Extra coverage is not a predictive edge if it is not
   earlier or incrementally informative.

## Current MADIS admission verdict

| Data class | Parity/timing state | Trading-use state | Current project class |
|---|---|---|---|
| OMO / public 1-min ASOS | Live/archive empirical parity not yet sampled; recovery caveat applies | unrestricted | `RESEARCH_ONLY_PENDING_PARITY` |
| Category-3 mesonet | Live/archive empirical parity not yet sampled; provider timing varies | public/full distribution | `RESEARCH_ONLY_PENDING_PARITY` |
| Category-2 / 2* mesonet | same timing caveat | written permission required for intended real-money use | `RESEARCH_ONLY` |
| Category-4 mesonet | not available to this project | NOAA-only | `REJECTED` |
| restricted real-time ABO | no bounded sample | explicit commercial restriction | `REJECTED_FOR_LIVE_TRADING` |

MADIS is therefore a valid **research direction**, but no MADIS source is admitted
to the primary causal backtest by this audit yet.

