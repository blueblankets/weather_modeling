# Intraday rawinsonde source feasibility

**Experiment:** `nws_rawinsonde_intraday_source_feasibility_v1`  
**Board task:** #25  
**Researcher:** Researcher 3  
**Branch:** `codex/nws-upperair-profile-source-v1`  
**Status:** source-only screen complete; metadata-only receipt capture finished and passed aggregate integrity review; no feature score.

## Finding

The public NWS TEMP/PILOT directory is accessible and exposes a rolling stream of report snapshots. Its documented refresh schedule does not establish prompt or continuous receipt by our collector: the completed capture below had multi-hour polling gaps and did not retain profile measurements. A retrospective sample of the 29 October 2026 12Z cycle found temperature and significant-level temperature/moisture report headers at several nearby stations, with NWS snapshot `Last-Modified` times from 12:00Z to 13:05Z. Those times are server metadata from retained files, not the first time our system would have accepted each report.

Routine-site coverage is the main constraint. From the frozen target grid centers, two of eight cities have an active listed sounding site within 100 km; four more are within 200 km; Austin and Denver are about 269 km and 340 km from their nearest candidates. Phoenix has a WFO Phoenix IGRA inventory entry 7.2 km from its target center, but Phoenix is not in the current NWS operational sounding list, and no Phoenix report header appeared in the sampled 12Z feed window.

**Recommendation:** no broad eight-city feature integration and no immediate same-day KATL/KMSY feature score from this capture. The target-site 12Z headers were first locally received at about 14:21Z after multi-hour polling gaps; this does not establish source first-public timing. The capture persisted no profile values, and no accepted event-time C1+B input path is available. Keep KATL and KMSY as conditional candidates for a separately preregistered follow-up only after a values-preserving collector demonstrates reliable local receipt and task #21 supplies accepted events. Any test must compare against the complete frozen C1+B baseline and record both source receipt and feature-pipeline acceptance times. Keep other cities as explicitly distant or missing-coverage cases.

This screen does not establish incremental information, improved weather forecasts, or an edge over Kalshi. It read no sounding measurements, outcomes, market quotes, forecast grid values, or scores.

## Baseline and scope

The comparison target is the frozen 29-feature `full_history_c1_b_shadow_v1` schema, not a surface-only model. Its inputs include forecast trajectories, the operator/LAV fields, observed temperature trajectory, and four HRRR/GFS observation-residual and innovation fields. The schema is at `reports/research/full_history_c1_b_shadow_v1/SHADOW_INPUT_SCHEMA.json`. No C1+B fields were changed or rescored here.

The source screen covers only the eight frozen target cities and one retained 12Z source window. It is not a test of all stations, seasons, launch cycles, or soundings. Site distances use the frozen HRRR-grid target centers in `configs/hrrr_zarr_grid_map_v1.json`, the NCEI station inventory, and a curated set of nearby sites that appear in the current NWS upper-air list. The JSON artifact preserves all candidate distances and makes that coverage limitation explicit.

## Network coverage and sampled report timing

Distances below are great-circle distances to the closest candidate routine NWS site in the curated local network set. “12Z header first retained” is the NWS `Last-Modified` timestamp of the earliest retained feed snapshot in this window with the specified report type and WMO observation-time group. In the NWS TEMP header, the `YY` group is the observation day (with 50 added when the report uses knots) and `GG` is the observation hour UTC; the observed groups begin `79 12`, meaning day 29 at 12Z. The trailing indicator is retained without interpretation. See the NWS [RRS Workstation User Manual](https://www.weather.gov/media/upperair/Documents/RWS_Build_3.4_User_Manual_%20071818.pdf).

| Target | Nearest listed site | Distance | First retained 12Z `TTAA` | First retained 12Z `TTBB` |
|---|---|---:|---:|---:|
| KATL | KFFC, Peachtree City | 33.1 km | 12:40:38Z | 12:50:22Z |
| KAUS | KCRP, Corpus Christi | 268.6 km | 13:05:30Z | 13:05:30Z |
| KBOS | KGYX, Gray | 181.7 km | 12:30:54Z | 12:35:17Z |
| KDEN | KGJT, Grand Junction | 339.7 km | Not found in the 11:00–15:00Z snapshot window | Not found in the window |
| KLAX | KNKX, San Diego | 171.8 km | 12:00:42Z | 12:15:48Z |
| KMSY | KLIX, Slidell | 58.2 km | 12:20:11Z | 12:20:11Z |
| KPHX | KTWC, Tucson | 168.3 km | Not found in the window | 12:20:11Z |
| KSEA | KUIL, Quillayute | 176.5 km | 12:05:05Z | 12:15:48Z |

“Not found” means no matching header for that site, product, and time group was present in the 45 retained snapshots checked; it is not evidence that the site never reports. For Austin, the farther KFWD and KDRT sites also reported earlier in the window. For Phoenix, the nearby WFO Phoenix IGRA inventory record is not treated as a current routine NWS site; the audited 12Z headers did not include WMO 74626.

The NWS describes the raw feed directory and its TEMP/PILOT fixed-land product path in its [Data-Specific Collective Files documentation](https://www.weather.gov/tg/obsfiles). Its [current upper-air site list](https://www.weather.gov/upperair/sounding) and the [NCEI IGRA station inventory](https://www.ncei.noaa.gov/data/integrated-global-radiosonde-archive/doc/igra2-station-list.txt) support the network crosswalk and coordinates. The source file `source_sample.json` contains the requested window, HTTP and server timestamps, local download times, bytes, SHA-256 hashes, candidate coordinates, distances, and only non-value report headers.

## Causal overlap with the existing model

Vertical temperature and moisture structure can distinguish a shallow stable layer, dry entrainment, or a cap from surface conditions alone. That is a plausible mechanism, but much of a routine 00/12Z sounding overlaps the current forecast inputs. NOAA’s [HRRR FAQ](https://rapidrefresh.noaa.gov/faq/HRRR.faq.html) says most 00/12Z observations enter those same cycles, but those runs use an early observation dump containing about two-thirds of the radiosonde data, mostly lower-to-mid levels; the following 01/13Z cycles benefit from complete reports through RAP initial conditions. Thus overlap can change with the exact source receipt and which downstream HRRR run has actually become available. The frozen C1+B features include HRRR/GFS forecasts and model-observation residuals. Any direct-sounding feature therefore needs to demonstrate incremental value after the causally available model inputs, not just correlation with the daily high.

Adjacent observation-impact evidence varies by forecast layer, model, and verification target. James and Benjamin (2017) report in RAPv3 data-denial experiments that rawinsondes reduced vertically integrated (1000–100 hPa) 6-h temperature RMSE by about 0.02–0.06 K (roughly 5%–12%), while describing rawinsonde contribution to METAR-verified surface skill, including 2-m temperature, as modest. Murdzek and Ladwig (2025), using real-data and OSSE data-denial experiments with an RRFS variant, report almost no 2-m surface impact from radiosondes; the largest upper-air impact was at analysis time, with little effect at 1-, 3-, or 6-h forecast leads. They cite the much higher commercial-aircraft observation volume and twice-daily sounding schedule as likely factors. These studies measure observation impact within different assimilation systems; neither tests adding raw profiles to our C1+B downstream model. Their findings do not support a broad, universal prior: surface impacts are modest or small in those systems, while a separate heat-wave OSE found a stronger radiosonde contribution to 2-m forecast errors. The combined evidence points to regime- and cycle-dependent impact. A fresh HRRR/RAP cycle may already contain much of the information, but that does not rule out a local residual signal or establish whether raw profiles could improve Kalshi probabilities. Any follow-on must bind the actually accepted forecast cycle and test only incremental, causally received profile information. See the [James and Benjamin 2017 NOAA record](https://repository.library.noaa.gov/view/noaa/20483) and [Murdzek and Ladwig 2025 NOAA record](https://repository.library.noaa.gov/view/noaa/67319).

Kim and Kim (2023) provide a positive, regime-specific counterexample: in WRF-3DVAR observing-system experiments during the July–August 2018 East Asian heat wave, withholding radiosonde observations produced the largest 2-m temperature forecast RMSE among the tested upper-air observation-denial groups. The authors attribute the surface impact in part to the soundings' higher vertical resolution in the lower atmosphere. This is a heat-wave case study over Korea, Japan, and eastern China, and evaluates data assimilation in a WRF forecast system—not U.S. daily maxima, an added raw-profile feature after HRRR/RAP, or Kalshi-compatible probabilities. It raises the plausibility of a conditional signal in some synoptic regimes but does not change the source-only recommendation or establish incremental C1+B value. See the [full-text article in PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC10703856/) and its [DOI](https://doi.org/10.1016/j.heliyon.2023.e23064).

Direct daily-extreme evidence is also relevant but does not establish incremental value over an operational model. Skok, Hoxha, and Zaplotnik (2021) trained neural networks on 3,800 quality-controlled profiles from one Ljubljana station (2004–2019); most launches were at 03–04 UTC. A profile-only model for same-day maximum temperature barely beat persistence and was worse than climatology by day two; adding previous-day maximum temperature and climatology for the valid date produced a same-day MAE of 1.8 °C, 0.5 °C below persistence. The study notes that its short- to medium-range models relied mostly on the lowest 1 km, but explicitly did not aim to outperform operational NWP. It tests direct single-site prediction, not a source-timed profile feature added to HRRR/RAP and C1+B, and does not test probabilistic market outcomes. This supports low-level thermodynamic structure as a candidate mechanism while leaving transfer to KATL/KMSY and any market edge unproven. See [Skok et al. 2021](https://www.mdpi.com/2076-3417/11/22/10852).

The paper randomly selected 10% of its 2004–2019 cases for testing rather than reserving a later chronological period. Its climatology was calculated from 2000–2020, overlapping the target years. I therefore treat the reported 1.8 °C result as exploratory rather than strict prospective evidence; this caveat bears most directly on the setup that adds climatology.

The NWS feed documentation’s update schedule does not supply our collector’s receipt. A historical `Last-Modified` timestamp cannot replace it. The running collector records the local request/response interval, source response headers, snapshot hash, station ID, and report type for new snapshots while discarding profile values. These are source-collector receipts, not proof of acceptance by a production feature pipeline. Its output directory is `live_capture_20261030T0206Z/`; it is scheduled to stop after 24 hours.

That distinction is a current integration dependency, not just a future schema
detail. The committed task #21 event schema (`reports/research/event_driven_c1_b_shadow_producer_v1/EVENT_SCHEMA.json`,
commit `3a6c755`) requires each source receipt's local receipt time, any known
availability time, observation time, and forecast-cycle time to be no later
than `decision_time_utc`; its feature-lineage map must bind every model input
to source receipts. Task #21's committed report still says there is no accepted
raw-source 29-feature builder connected to that downstream validator/scorer.
Therefore a NWS feed receipt alone cannot establish acceptance into a C1+B
event. The source screen can determine whether report receipts are promising,
but cannot establish that a profile would reach C1+B before a decision. A
follow-on feature score must wait for accepted event-time inputs and its own
predeclared experiment; the existing dirty builder tree remains untouched.

## Live capture lifecycle and recovery

The initial capture retained three snapshots (`sn.0185.txt` through `sn.0187.txt`) with local receipts. It found no target-site headers in two snapshots and two duplicate KFGZ `TTCC` headers in the other; no sounding values were persisted. Retrospective server timestamps remain separate from these local receipts.

Before continuing the 24-hour window, the collector was hardened to acquire a cross-platform single-instance lock, retry transient requests with bounded exponential backoff, verify each snapshot's byte count and SHA-256, distinguish accepted, retryable, missing, and terminal-failure states, and recover seen IDs from both `state.json` and valid snapshot-ledger rows. JSONL tails with malformed bytes are preserved and reported; the next append begins on a new line. A forced stop may leave a session without a stop marker, but a resume replays the durable snapshot ledger and avoids refetching accepted snapshots. Five focused collector tests cover these invariants, including interruption/resume and duplicate suppression. Three auditor tests cover ledger/status reconciliation and metadata-only validation. Three manifest tests cover deterministic sorting/writing, refusal of incomplete or value-bearing captures, and protection against racing an active collector. Four coverage-summary tests cover nearest-site deduplication and receipt semantics, deterministic atomic output with capture-directory refusal, fail-closed incomplete or value-bearing inputs, and active-collector exclusion. All fifteen focused tests pass.

Five polls under the default restricted process environment attempted the NWS feed and failed DNS resolution after four bounded retries (`getaddrinfo failed`). Those polls are recorded as retryable failures and did not alter or discard prior snapshot receipts. Restarting the same capture directory with the approved network-access path succeeded on its first request at 2026-10-30 02:34Z and accepted `sn.0188.txt` through `sn.0190.txt`; none contained a matching target-site report header. This indicates the earlier gap was local process network access, not a confirmed NWS feed outage. The 24-hour capture continues in `live_capture_20261030T0206Z/`.

A read-only integrity audit of the still-running capture at 2026-10-30 02:35Z found six unique accepted snapshot rows, no malformed JSONL lines, and no state/ledger mismatch. Five polls had recorded retryable DNS failures. The audit returned `warn` only because the run had no `complete.json` while still active; this is not a terminal coverage or integrity verdict. The final audit report should be generated after the bounded capture stops.

A metadata-only follow-up audit at 2026-10-30 03:59Z found 22 unique accepted snapshot rows across 26 polls, five retryable poll failures, and zero missing snapshots, malformed ledger lines, state/ledger mismatches, or terminal failures. The latest accepted feed receipt was at 03:59:16Z. The audit remained `warn` solely because `complete.json` is absent during the active 24-hour capture. This is an interim integrity checkpoint, not terminal coverage evidence or a model result.

The three initial successful live polls took 0.52–0.87 seconds each from the recorded request-start/response-receipt intervals (0.69 seconds mean for index-plus-snapshot requests). At the 02:35Z check, nine poll rows occupied 4,194 bytes and six snapshot rows occupied 3,787 bytes. A deliberately high-rate linear projection of one new snapshot on every five-minute poll is about 0.32 MB per 24 hours; use 1 MB/day as the working metadata-storage envelope to allow for larger header lists. This estimate excludes raw responses because the collector never stores them.

An alternative federal distribution was checked while the live collector waited. NCEI describes a raw NWS-managed BUFR product covering 92 North American/Pacific and 10 Caribbean sites, with direct near-real-time transmission to NCEI from roughly 80 sites and monthly transfer for the rest. The public [archive index](https://www.ncei.noaa.gov/data/us-radiosonde-bufr/archive/) exposes month-sized compressed files; at the 2026-10-30 check, its newest visible observation-month object was September 2026, last modified 2026-10-17 and about 1.25 GB. That listing does not establish a usable receipt within the same-day decision window, and the public documentation warns of intermittent access delays during NCEI's cloud migration. The separate raw archive therefore does not currently displace the five-minute NWS feed as the candidate receipt source. Do not treat NCEI's “near-real-time” upstream transmission description as the timestamp at which this pipeline could access the data. NCEI also says the NWS-managed archive is not included in IGRA because it adds no significant information beyond IGRA's other sources; that archive-level statement is not evidence about incremental value relative to C1+B.

MADIS documents a more frequent radiosonde dissemination schedule: about 40% of reports are available by observation hour +54 minutes and most of the remainder by +94 minutes. However, its [application page](https://madis.ncep.noaa.gov/data_application.shtml) requires requesting an FTP, OPeNDAP, or real-time LDM account for access. No credentials are configured for this task, so MADIS remains a documented alternative rather than a second collector; Researcher 1 had already reported the same access constraint on this board task.

An interim metadata-only audit at 2026-10-30 14:26Z found 108 accepted unique snapshots across 44 polls, five retryable DNS failures, and zero missing snapshots, malformed ledger rows, state/ledger mismatches, or terminal failures. The audit status is `warn` only because `complete.json` is absent during the planned 24-hour run. The collector process was verified present at 14:25Z, then emitted another accepted poll at 14:26:20Z; it was not restarted and its lock was not changed.

The observed poll schedule did not meet the configured 300-second interval. The receipts at 05:14:41Z, 09:49:59Z, and 14:21:06Z left gaps of about 4h35m and 4h31m; those catch-up polls accepted 36 and 39 snapshots. Polling then resumed at roughly five-minute intervals from 14:21Z through 14:56Z, with successful index receipts at 14:26:20Z, 14:31:20Z, 14:36:21Z, 14:41:21Z, 14:46:22Z, 14:51:22Z, and 14:56:23Z. This shows a short recovery of the configured cadence but cannot establish timely local receipt for the 12Z sounding headers, which were first captured after the earlier gaps.

The collector's first local downloads containing the target-site 12Z coded report headers were received at about 14:21Z, after the multi-hour polling gaps:

| Site | Report | `YYGGI` | Snapshot index time (UTC) | Local body receipt (UTC) |
|---|---|---|---|---|
| KLIX, Slidell | `TTAA` | `80121` | 12:25Z | 14:21:10.738Z |
| KLIX, Slidell | `TTBB` | `80128` | 12:40Z | 14:21:12.172Z |
| KFFC, Peachtree City | `TTAA` | `80121` | 12:50Z | 14:21:12.683Z |
| KFFC, Peachtree City | `TTBB` | `80128` | 12:55Z | 14:21:13.391Z |

These rows come from metadata-only `snapshot_receipts.jsonl`; duplicate headers are retained in the raw ledger and will be deduplicated by the terminal coverage summarizer. Snapshot index times are not proof of first-public availability. The later local body-receipt times show when this collector actually downloaded a snapshot containing each header, not when a production feature pipeline would accept a profile. No profile measurements were read or persisted. At the 14:26Z checkpoint, ledger hashes were poll `6e28253dc121a925d0942358c0a81cbce9a9294d3e0369607b364aa04e9677a1`, snapshot `c4b10bf81757e1676a4f3011f67eab3946ad6c97c4f88b0cff91d53cbd3afd2d`, and session `be3c73b5938a32c1d38dbae3a288e62831fb1314381d21f933debdc6a0ee6f03`.

An interim metadata-only audit at 2026-10-30 14:41Z found 111 accepted unique snapshots across 47 polls, five retryable DNS failures, and zero missing snapshots, malformed ledger rows, state/ledger mismatches, or terminal failures. The audit status is `warn` only because `complete.json` is absent during the planned 24-hour run. PID 28744 was verified present and the 14:41:21Z poll accepted `sn.0295.txt`; the collector was not restarted and its lock was not changed. The 14:41Z ledger hashes are poll `a96d950ec4415f815817ca2330e63495813225e93e496bf1c1b4741f5b5c4c0f`, snapshot `e10d82fd07859b8fa3ce64eeaaabd9bec88603176a110853413466a163b5d21c`, and session `be3c73b5938a32c1d38dbae3a288e62831fb1314381d21f933debdc6a0ee6f03`; the terminal audit and manifest must bind the final versions.

At 2026-10-30 14:49Z, a read-only metadata audit found 112 accepted unique snapshots across 48 polls, five retryable DNS failures, and zero missing snapshots, malformed ledger rows, state/ledger mismatches, or terminal failures. The audit remained `warn` only because `complete.json` is absent during the bounded run. Poll 40 completed at 14:46:22Z and accepted `sn.0296.txt`; the latest collector session has no stop record and the exclusive collector lock remains held. Process-list access was unavailable during this check, so no PID is asserted. The 14:49Z ledger hashes are poll `52d5786524348a83facfdd2c0585aecf766c2704d579eb611c6cc01a29d7e28f`, snapshot `81ac69c33be73139a947aeccdacdded48126392418d62dc79e3f4413d0dd5937`, and session `be3c73b5938a32c1d38dbae3a288e62831fb1314381d21f933debdc6a0ee6f03`; the terminal audit and manifest must bind final versions. No profile measurements or model values were read.

At 2026-10-30 15:01Z, a read-only metadata audit found 114 accepted unique snapshots across 50 polls, five retryable DNS failures, and zero missing snapshots, malformed ledger rows, state/ledger mismatches, or terminal failures. The audit remained `warn` only because `complete.json` is absent during the bounded run. Poll 42 completed at 14:56:23Z and accepted `sn.0298.txt`; PID 28744 was confirmed live by an elevated process query at 15:01Z, and its session and exclusive lock remain active. The metadata-only header audit found no new KFFC/KLIX matching headers after the 14:21:19Z receipts through this checkpoint. The 15:01Z ledger hashes are poll `1e7580f2f0129bb5c7d48ddd7a6d0bfb1427e03d66613b9989d5b42bb71ee1ac`, snapshot `74070593e889554c358543a9b399b67b3e0ef18288b8cfe35cce388d548d2cc5`, and session `be3c73b5938a32c1d38dbae3a288e62831fb1314381d21f933debdc6a0ee6f03`; the terminal audit and manifest must bind the final versions. No profile measurements or model values were read.

At 2026-10-30 15:12Z, a read-only metadata audit found 116 accepted unique snapshots across 53 polls, five retryable DNS failures, and zero missing snapshots, malformed ledger rows, state/ledger mismatches, or terminal failures. The audit remained `warn` only because `complete.json` is absent during the active bounded run. PID 28744 was verified live and its command line still points to the same `capture_nws_rawinsonde_receipts_v1.py --resume` process. Poll 44 at 15:06:32Z returned an accepted index receipt with no new snapshots; poll 45 at 15:11:32Z accepted `sn.0300.txt`, whose metadata-only matching header list was empty. No new KFFC/KLIX matching report headers were received after the 14:21:19Z receipts through this checkpoint. The 15:12Z ledger hashes are poll `786ac3a61cb23ede6fde17c844762db7fe881b438a7e1d528a8639f90b71d4ae`, snapshot `27fb73899dda34206521bc40a5933cd40a378dbf082f8eccc313686d1127e1a9`, and session `be3c73b5938a32c1d38dbae3a288e62831fb1314381d21f933debdc6a0ee6f03`; terminal audit and manifest must bind the final versions. No profile measurements, model values, outcomes, or market data were read.
At 2026-10-30 15:17Z, a read-only audit found 117 accepted unique snapshots across 54 polls, five retryable DNS failures, and zero missing snapshots, malformed ledger rows, state/ledger mismatches, or terminal failures. Poll 46 at 15:16:32Z accepted `sn.0000.txt` after poll 45 accepted `sn.0300.txt`; neither receipt has matching target-site headers, and the accepted-name ledger still has no duplicate. PID 28744 remained live. The 15:17Z ledger hashes are poll `2d9b94d42f930dc69b64907e22033606b8e543866ce8cdbb110c44a7c9666008`, snapshot `2ab18e80af29da99889ce924532229544d1a651a30340f68ed1123c7a08927a1`, and session `be3c73b5938a32c1d38dbae3a288e62831fb1314381d21f933debdc6a0ee6f03`. `complete.json` remains absent as expected for the live run.

A metadata-only review of the session ledger found an early session start (`20261030T021929Z-1b44de4c`, 02:19:29Z) with no matching stop entry. Two later startup sessions are explicitly recorded as interrupted: `20261030T022042Z-f2d85301` (02:20:42–02:21:23Z) and `20261030T022246Z-c600169a` (02:22:46–02:33:43Z). Their stopped summaries remain in `session_receipts.jsonl`, and temporary `complete.json.11100.tmp` / `complete.json.25944.tmp` files record zero new snapshots, three previously seen names, and one / three retryable poll failures. The current session `20261030T023406Z-d9b94415` is still active. The snapshot auditor does not reconcile session start/stop pairs or temporary completion summaries, so this session-history caveat will be carried into the terminal review; no temporary files or live state were changed. No profile measurements or model values were read.

At 2026-10-30 15:28Z, a read-only integrity audit found 118 accepted unique snapshots across 56 polls, five retryable DNS failures, and zero missing snapshots, corrupt ledger rows, state-ledger mismatches, or terminal failures. The audit remains `warn` only because `complete.json` is absent during the active bounded run. Poll 56 accepted `sn.0001.txt` (index time 15:25Z); its metadata-only matching-header list was empty. The preceding accepted snapshots `sn.0299.txt`, `sn.0300.txt`, and `sn.0000.txt` also had no matching target-site headers. PID 28744 was confirmed live as the same `capture_nws_rawinsonde_receipts_v1.py --resume` process. No new KFFC/KLIX headers were captured after the approximately 14:21Z local receipts; this remains a statement about this collector's receipts, not first-public or production-pipeline acceptance timing. The 15:28Z ledger hashes are poll `837d1521ba5b0e36e08abb02998d7296231ab60bc0544979ee65f997beac8f2d`, snapshot `9df48d7ca75abdb87c33681b8d454ac0c3c2d183dd7182b0cf2d40165af02b5e`, and session `be3c73b5938a32c1d38dbae3a288e62831fb1314381d21f933debdc6a0ee6f03`. No profile measurements, outcomes, market quotes, forecast values, or scores were read.

## Terminal receipt capture and integrity review

Capture `20261030T020624Z` completed at `2026-10-31T02:46:48.743Z`, about 40 minutes after its planned `2026-10-31T02:06:24.540630Z` end. The read-only aggregate integrity auditor passed: 168 unique accepted snapshots across 74 poll receipts, five retryable poll failures, zero missing snapshots, zero corrupt ledger lines, and zero terminal failures. The coverage summary found 136 unique report identities and 85 duplicate header occurrences within snapshots; duplicates were retained in the append-only receipts and deduplicated in the summary.

The KFFC and KLIX target-site 12Z temperature/moisture headers were first locally captured only after the multi-hour polling gaps:

| Site | Report | WMO time group | First snapshot index time (UTC) | First local body receipt (UTC) |
|---|---|---|---|---|
| KLIX, Slidell | `TTAA` | `80121` | 12:25Z | 14:21:10.738Z |
| KLIX, Slidell | `TTBB` | `80128` | 12:40Z | 14:21:12.172Z |
| KFFC, Peachtree City | `TTAA` | `80121` | 12:50Z | 14:21:12.683Z |
| KFFC, Peachtree City | `TTBB` | `80128` | 12:55Z | 14:21:13.391Z |

The final coverage summary contains additional `TTCC` and `PPBB` metadata and reports no later KFFC/KLIX headers through the last accepted snapshot at 23:01Z. The snapshot index timestamp is not evidence of first-public availability. The local body receipt is only when this collector downloaded a snapshot containing the header. `profile_values_persisted` is `false`; no profile values were available for feature construction or scoring.

The aggregate ledger audit does not fully reconcile per-session counters or temporary completion summaries. The final-session completion marker reports 165 snapshots and 66 polls, while the combined ledgers contain 168 unique accepted snapshots and 74 poll receipts. This is consistent with retained earlier startup/interrupted-session records, but one early session has no stop receipt and two startup sessions were interrupted; their temporary completion summaries remain in the capture directory. Keep these discrepancies explicit: the audit `PASS` covers the combined ledger/snapshot integrity checks, not a full session-history reconciliation. The temporary files, capture lock, and append-only receipts were preserved.

Final ledger SHA-256 values: poll receipts `686b94ac3f0591f01a5310f7be9493110f6b601b278f205f310830e24b9796ef`; session receipts `28044b8b297ce619e07c5df4a67bd42b37412a3b9712b7483ca54dd19751a7f3`; snapshot receipts `cc5e41f7b43a8b2acb43fac6dc90a591c0f4ffec5136448c58860c4014365632`. The deterministic metadata-only source manifest is `live_capture_20261030T0206Z/source_manifest.json` (SHA-256 `d19b6b5affd8529a070313b6051a30d1c84915cdc265f4a47a3e7b5cd9eac0a3`); the deterministic coverage summary is `LIVE_RECEIPT_COVERAGE_20261031T024648Z.json` (SHA-256 `ed9207c80c4cbf962aefec65b8a46f11e097fbe2e567220c6b2becb2e1c25bf1`). Both contain report-header and receipt metadata only, not profile measurements.

## Reproducibility

Run the bounded retrospective screen with:

```powershell
python -X utf8 scripts/research/audit_nws_rawinsonde_source_v1.py `
  --start-utc 2026-10-29T11:00:00Z `
  --end-utc 2026-10-29T15:00:00Z
```

The script records metadata and message headers only. The NWS feed is a rolling archive, so the source snapshots themselves may no longer be retrievable after roughly a day; the saved hashes and metadata identify exactly what was inspected. The bounded live collector is `scripts/research/capture_nws_rawinsonde_receipts_v1.py`.

Resume the existing bounded capture from this worktree with:

```powershell
python -u scripts/research/capture_nws_rawinsonde_receipts_v1.py `
  --resume --interval-seconds 300 `
  --output-dir reports/research/nws_rawinsonde_intraday_source_feasibility_v1/live_capture_20261030T0206Z
```

After the capture stops, run the read-only integrity audit and retain its JSON summary with:

```powershell
python -X utf8 scripts/research/audit_nws_rawinsonde_receipt_capture_v1.py `
  --capture-dir reports/research/nws_rawinsonde_intraday_source_feasibility_v1/live_capture_20261030T0206Z `
  --output reports/research/nws_rawinsonde_intraday_source_feasibility_v1/live_capture_20261030T0206Z/integrity_report.json
```

After the integrity audit passes, build a deterministic metadata-only manifest
that sorts snapshot receipts and binds the run configuration, completion
status, per-snapshot receipt metadata, collector/auditor hashes, and ledger
hashes. It refuses a still-running or integrity-failing capture:

```powershell
python -X utf8 scripts/research/build_nws_rawinsonde_receipt_manifest_v1.py `
  --capture-dir reports/research/nws_rawinsonde_intraday_source_feasibility_v1/live_capture_20261030T0206Z `
  --output reports/research/nws_rawinsonde_intraday_source_feasibility_v1/live_capture_20261030T0206Z/source_manifest.json
```

After manifest creation, summarize captured site coverage against the frozen
nearest-site mapping. The metadata-only summarizer requires a terminal passing
audit, acquires the collector lock, de-duplicates repeated headers within a
snapshot, and reports local capture receipts without treating them as first-
public availability or C1+B acceptance:

```powershell
python -X utf8 scripts/research/summarize_nws_rawinsonde_receipt_coverage_v1.py --capture-dir reports/research/nws_rawinsonde_intraday_source_feasibility_v1/live_capture_20261030T0206Z --source-sample reports/research/nws_rawinsonde_intraday_source_feasibility_v1/source_sample.json --output reports/research/nws_rawinsonde_intraday_source_feasibility_v1/LIVE_RECEIPT_COVERAGE_20261030T020624Z.json
```

## Sources

- [NWS Data-Specific Collective Files](https://www.weather.gov/tg/obsfiles)
- [NWS Upper Air Sounding Data and current listed sites](https://www.weather.gov/upperair/sounding)
- [NWS radiosonde factsheet](https://www.weather.gov/upperair/factsheet)
- [NWS RRS Workstation User Manual, TEMP message fields](https://www.weather.gov/media/upperair/Documents/RWS_Build_3.4_User_Manual_%20071818.pdf)
- [NCEI IGRA product information](https://www.ncei.noaa.gov/products/weather-balloon/integrated-global-radiosonde-archive)
- [NCEI IGRA station inventory](https://www.ncei.noaa.gov/data/integrated-global-radiosonde-archive/doc/igra2-station-list.txt)
- [NCEI Raw NWS-Managed Upper Air BUFR product](https://www.ncei.noaa.gov/data/us-radiosonde-bufr/)
- [MADIS radiosonde dataset schedule](https://madis.ncep.noaa.gov/madis_raob.shtml)
- [MADIS data application and access requirements](https://madis.ncep.noaa.gov/data_application.shtml)
- [NOAA HRRR FAQ on radiosonde assimilation](https://rapidrefresh.noaa.gov/faq/HRRR.faq.html)
- Skok, Hoxha, and Zaplotnik (2021), [Forecasting the Daily Maximal and Minimal Temperatures from Radiosonde Measurements Using Neural Networks](https://www.mdpi.com/2076-3417/11/22/10852), *Applied Sciences*, 11(22), 10852.
- James and Benjamin (2017), [Observation System Experiments with the Hourly Updating Rapid Refresh Model Using GSI Hybrid Ensemble–Variational Data Assimilation](https://repository.library.noaa.gov/view/noaa/20483), *Monthly Weather Review*, 145(8), 2897–2918.
- Murdzek and Ladwig (2025), [The Development of a Regional, High-Resolution OSSE Framework to Study the Impact of Observations from Uncrewed Aircraft Systems on Numerical Weather Prediction](https://repository.library.noaa.gov/view/noaa/67319), *Journal of Atmospheric and Oceanic Technology*, 42, 207–229.
- Kim and Kim (2023), [Evaluation of observation impact on the meteorological forecasts associated with heat wave in 2018 over East Asia using observing system experiments](https://pmc.ncbi.nlm.nih.gov/articles/PMC10703856/), *Heliyon*, 9(12), e23064.

