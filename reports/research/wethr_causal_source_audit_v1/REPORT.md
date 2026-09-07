# Wethr causal forecast-source audit v1

Date: 2026-09-07  
Branch: `codex/wethr-causal-source-audit-v1`  
Base commit: `dec3dd7`  
Scope: source/provenance feasibility only. No model fitting, scoring, market-price use, or bulk download.

## Executive conclusion

**Current status: BLOCKED for causal model research.** Wethr's API design is substantially better suited to causal research than the project's legacy target-date Open-Meteo archive because forecast rows expose an exact model `run_time`, `valid_time`, `forecast_hour`, unique row `id`, station coordinates, and—critically—`inserted_at`, documented as the UTC time the forecast record was ingested into Wethr's database. Historical runs can be pinned by exact ISO-8601 `run_time`.

However, no Wethr API credential is configured in the approved repository/worktree environment. A single unauthenticated probe returned HTTP 401 as expected, so this audit did **not** query forecast payloads. Consequently the earliest retained historical run, effective forecast horizon, effective temporal sampling, historical missingness, and exact per-station/model coverage cannot be established from live API evidence.

Even with authentication, `inserted_at` must be treated as a **necessary but not yet sufficient causal certificate**. Wethr documents it as an ingestion timestamp, but the public documentation does not establish that historical forecast rows are append-only/immutable, that `inserted_at` is never preserved during an in-place overwrite, that backfilled rows always receive their actual later insertion time, or that the current database is an auditable point-in-time snapshot of what users could query historically. Wethr's general data policy states that data are preliminary and subject to change. The update log also records a GEM-GDPS ingestion break following an upstream upgrade on 2026-05-29. Until these semantics are clarified and stability is tested, a row should not be called historically causally certified merely because its current `inserted_at` precedes a project decision.

The recommended disposition is therefore: **Wethr is a high-priority conditional acquisition source, not yet an approved causal source.** Its strongest value is LAV-MOS/GFS-MOS access plus one uniform API across ECMWF-IFS, NAM4KM, and GEM-GDPS. A bounded authenticated qualification sample should be the next step if a credential is later made available through the existing project environment; this audit does not request or purchase one.

## 1. Frozen project scope used by this audit

The V5 configuration binds these eight stations:

| Station | Project timezone |
|---|---|
| KATL | America/New_York |
| KAUS | America/Chicago |
| KBOS | America/New_York |
| KDEN | America/Denver |
| KLAX | America/Los_Angeles |
| KMSY | America/Chicago |
| KPHX | America/Phoenix |
| KSEA | America/Los_Angeles |

The bound V5 training-view files cover `2025-09-01` through `2026-06-29`. The existing exact comparison decision is **05:00 station-local wall-clock time**. Existing code converts that civil local decision time through the station IANA timezone, so the UTC decision instant changes with daylight-saving time where applicable. This is intentionally distinct from the **Local Standard Time (LST)** day used for NWS/Kalshi daily-temperature resolution.

Relevant repository evidence:

- `configs/intraday_probability_model_v5_operator_residual.json` — exact eight stations, IANA timezones, bound V5 views.
- `configs/rolling_daily_high_adaptation_v1.json` — date window and `decision_time_local = 05:00:00`.
- `scripts/research/build_intraday_probability_panel_causal_v1.py` — conversion of the local decision wall clock to UTC.
- `reports/research/deep_research_consultation_v1/BRIEF.md` — legacy forecast archive is temporally unverifiable; current V6 availability uses configured-delay assumptions rather than certified historical availability.
- `reports/research/causal_rolling_source_readiness_v1/REPORT.md` — strict historical availability gate for the V6-derived corpus is NO-GO.

## 2. Official Wethr documentation reviewed

Primary official Wethr pages reviewed on 2026-09-07:

1. API Documentation — `https://wethr.net/edu/api-docs`
2. Weather Model Update Schedule — `https://wethr.net/model-schedule`
3. Subscription Plans — `https://wethr.net/subscribe`
4. Data Policy & Disclaimer — `https://wethr.net/data-disclaimer`
5. Website Update Log — `https://wethr.net/updates`

Key documented facts:

- Forecast endpoint: `GET /api/v2/forecasts.php`.
- Authentication is required for all API requests using either an Authorization Bearer header or `X-API-Key`.
- A single historical model run can be pinned with `run=<ISO timestamp matching run_time>`; when `run` is set, the valid-time window is optional.
- Raw forecast rows expose `id`, `model`, `location_name`, `latitude`, `longitude`, `run_time`, `valid_time`, `forecast_hour`, temperature fields, nullable extended weather fields, and `inserted_at`.
- `inserted_at` is documented as the UTC timestamp when the forecast record was ingested into Wethr's database.
- Wethr documents `mode=daily&tz_mode=standard` as using Local Standard Time year-round and matching NWS/Kalshi day boundaries. This audit **does not propose using Wethr's daily summary as a research feature**; it is useful only as an independent QA reference for our reconstruction.
- Wethr warns that not every model has data for every station/run in its model-accuracy API, so station presence in the station catalog cannot by itself prove model-by-station historical coverage.
- Wethr's general data disclaimer says data are preliminary, subject to change, and may contain errors/omissions; it does not promise immutable forecast history.
- Wethr's update log says forecast API access was added on 2025-10-28 and that several models / broader station model support were added on 2025-12-27. Neither statement proves the earliest retained forecast run in the database.
- On 2026-05-29 Wethr reported that a GEM-GDPS upstream upgrade broke its ingestion flow and that fresh data would resume after the fix. Historical missingness around this incident therefore requires measurement, not assumption.

## 3. Local authentication audit

The approved repository and isolated worktree were checked without printing values:

- Process environment: no variable name containing `WETHR` was present.
- Repository `.env*`: only `.env.example` was present; no Wethr-named key declaration was found.
- Repository text/config search: no Wethr API credential configuration was found.
- No browser session, cookie store, password manager, unrelated user directory, or external account was inspected.

One unauthenticated request was issued solely to verify fail-closed API behavior:

`GET https://wethr.net/api/v2/forecasts.php?location_name=KATL&model=GFS-MOS&run=latest`

Result: HTTP 401. Evidence is retained without credentials:

| File | Bytes | SHA-256 |
|---|---:|---|
| `evidence/auth_probe_body.json` | 104 | `a1916a8d51d2d51b5da28782834480c3902029895ea5e5e23fcf2ac40b1eb993` |
| `evidence/auth_probe_headers.txt` | 203 | `62746cef2932adbeefab75b7f439fea285e6cbe275d303c413815e14882fa55a` |

No authenticated forecast rows were downloaded.

## 4. Model-by-model feasibility matrix

All eight project station codes appear in Wethr's supported US-station catalog. The table below distinguishes that station-catalog fact from **per-model historical coverage**, which remains unverified without authenticated calls.

| Model | Station catalog | Schedule documented by Wethr | Historical run pinning | Forecast horizon / raw time resolution | Row metadata | Historical immutability | V5-window earliest run / missingness |
|---|---|---|---|---|---|---|---|
| **LAV-MOS** | All 8 stations are recognized; exact LAV coverage unverified | Hourly; every hour; typically fully ingested ~51m after run | Yes | **Not documented for LAV-MOS in the Forecast API docs; requires payload measurement**. Guidance products may be coarser than hourly models. | Common forecast schema includes id/run/valid/FH/inserted_at/coords/temp | **Unproven** | **Blocked by auth** |
| **ECMWF-IFS** | All 8 recognized; exact IFS coverage unverified | 4x/day: 00/06/12/18Z; ~7h55m fully ingested | Yes | **Not documented in Wethr API docs; requires payload measurement** | Same common schema | **Unproven** | **Blocked by auth** |
| **NAM4KM** | All 8 recognized; exact NAM4KM coverage unverified | 4x/day: 00/06/12/18Z; ~2h59m fully ingested | Yes | **Not documented in Wethr API docs; requires payload measurement** | Same common schema | **Unproven** | **Blocked by auth** |
| **GEM-GDPS** | All 8 recognized; exact GDPS coverage unverified | 2x/day: 00/12Z; ~5h34m fully ingested | Yes | **Not documented in Wethr API docs; requires payload measurement** | Same common schema | **Unproven; documented ingest outage after upstream upgrade** | **Blocked by auth** |
| **GFS-MOS** control | All 8 recognized; exact MOS coverage unverified | 4x/day: 00/06/12/18Z; ~4h24m fully ingested | Yes | **Not documented in Wethr API docs; requires payload measurement** | Same common schema | **Unproven** | **Blocked by auth** |

### Field-level answer

For all five model identifiers, the documented generic forecast-row schema provides:

- `run_time`: **yes**
- `valid_time`: **yes**
- `forecast_hour`: **yes**
- `inserted_at`: **yes**
- unique row ID: **yes**, field name `id`
- latitude / longitude: **yes**
- model and location identifiers: **yes**
- explicit per-row upstream source artifact/product/version/hash: **no documented field**
- temperature: **yes**, Wethr says temperature fields are present for all models
- extended fields: **nullable and model-dependent**

The data disclaimer gives producer-level attribution by model family, but it does not bind an individual API row to an upstream filename, object generation, grid-point identity, source hash, or provider version. That is weaker provenance than the project's NOAA-native geographic-v2 source manifests.

## 5. Nominal availability at the project's 05:00 local decision

This section is only a **schedule sanity check**, not a causal certificate. Wethr explicitly describes schedule latencies as recent averages that may vary. Historical eligibility must instead be determined from `inserted_at` on the exact required rows.

At 05:00 civil local time, project decision UTC values are:

| Station group | Decision UTC during DST | Decision UTC during standard time |
|---|---:|---:|
| KATL, KBOS (Eastern) | 09Z | 10Z |
| KAUS, KMSY (Central) | 10Z | 11Z |
| KDEN (Mountain) | 11Z | 12Z |
| KLAX, KSEA (Pacific) | 12Z | 13Z |
| KPHX (Arizona MST year-round) | 12Z | 12Z |

Using Wethr's average *fully ingested* lag only, the nominal newest cycle available by those decisions is:

| Group | LAV-MOS | ECMWF-IFS | NAM4KM | GEM-GDPS | GFS-MOS |
|---|---|---|---|---|---|
| Eastern, DST 09Z | ~08Z hourly | 00Z | 06Z | 00Z | 00Z |
| Eastern, standard 10Z | ~09Z | 00Z | 06Z | 00Z | 00Z |
| Central, DST 10Z | ~09Z | 00Z | 06Z | 00Z | 00Z |
| Central, standard 11Z | ~10Z | 00Z | 06Z | 00Z | 06Z |
| Mountain, DST 11Z | ~10Z | 00Z | 06Z | 00Z | 06Z |
| Mountain/Arizona, 12Z | ~11Z | 00Z | 06Z | 00Z | 06Z |
| Pacific, DST 12Z | ~11Z | 00Z | 06Z | 00Z | 06Z |
| Pacific, standard 13Z | ~12Z | 00Z | 06Z | 00Z | 06Z |

Two important qualifications:

1. A cycle being nominally fully ingested does **not** prove that every row needed for a complete LST-day trajectory had been inserted by the decision. The acquisition gate must use the maximum `inserted_at` across all required rows.
2. The most recently available run is not necessarily capable of reconstructing an entire LST day. For example, an hourly LAV run issued during the local morning cannot forecast the already elapsed midnight-to-run segment. If the desired feature is a full-day model maximum, the selected pinned run must cover the complete LST day. If the desired feature is a V5-style remaining-day maximum, its time window must be separately predeclared and combined only with observations already available by the decision.

## 6. Can raw Wethr rows reconstruct a Local Standard Time daily maximum?

**Structurally yes, subject to model-specific coverage verification.** Raw rows contain UTC `valid_time` and temperature, and the API's own `tz_mode=standard` documentation confirms the intended fixed-standard-time convention for NWS/Kalshi. The research pipeline should independently reconstruct the maximum rather than consume Wethr's daily high.

Proposed reconstruction:

1. Convert event date `D` to the station's fixed **standard** UTC offset year-round:
   - Eastern: UTC-5
   - Central: UTC-6
   - Mountain and Phoenix: UTC-7
   - Pacific: UTC-8
2. Define the LST climate day as `[D 00:00 LST, D+1 00:00 LST)`, always exactly 24 hours.
3. Pin exactly one historical model run by `run_time`.
4. Select only raw rows whose `valid_time` lies in that 24-hour UTC interval.
5. Determine the model/run's expected valid-time sampling from authenticated payload evidence; require the complete expected sequence. Do not infer completeness from `forecast_hour` endpoints alone.
6. Require a non-null temperature and a non-null `inserted_at` for every required row.
7. Require `max(inserted_at_required_rows) <= decision_time_utc` for a causal feature.
8. Compute the maximum over the retained raw temperature values; retain the row `id` and `valid_time` of the maximum, plus the raw-response hash.

For guidance products with intervals coarser than hourly, the maximum is explicitly a **sampled-guidance maximum**, not a continuous/inter-hour maximum. Missing points must not be silently interpolated for the causal experiment. Wethr's `mode=daily` and `points_used` may be used only as an audit cross-check after the independent raw-row reconstruction.

## 7. Why `inserted_at` is necessary but not yet sufficient

The minimum causal rule is:

`eligible_run = all required forecast rows have inserted_at <= decision_time_utc`

This is stronger than using `run_time` alone and stronger than the V6 configured-delay assumption. But the following evidence is still required before assigning `availability_certified=true`:

1. **Insertion semantics** — provider confirmation that `inserted_at` is the first actual database availability of that exact row, not a reconstructed/model-derived timestamp.
2. **Backfill semantics** — a historical row inserted later must receive the later real insertion timestamp; backfill must never be stamped with a synthetic historical time.
3. **Update semantics** — if row values can be changed in place, determine whether `inserted_at` changes and whether an `updated_at`/version history exists.
4. **Historical immutability** — documented retention/version policy, or an append-only/event log, sufficient to show what a user could actually query at the historical decision instant.
5. **Repeated-retrieval stability** — re-fetch identical pinned runs on separated audits and compare row IDs, values, inserted_at, counts, coordinates, and raw hashes. A difference is a hard failure, not something to average away.
6. **Exact source identity** — identify upstream product/grid/postprocessing behind each Wethr model ID, especially `NAM4KM`, the MOS products, and whether ECMWF/GEM rows are direct or routed through an aggregator.
7. **Archive retention** — earliest retained run and any deletion/migration policy.
8. **Coverage audit** — exact valid-time sampling and missingness across the eight stations and V5 window, including the documented GEM-GDPS ingestion incident.

Without these, current Wethr data can support exploratory source characterization but not a strong historical point-in-time availability claim.

## 8. Bounded sample that would be allowed if authentication later becomes available

No such sample was executed in this audit. The proposed qualification sample is intentionally small:

- Stations: KATL, KDEN, KLAX (Eastern, Mountain, Pacific)
- Dates: one standard-time date and one daylight-time date inside the V5 window
- Models: LAV-MOS, ECMWF-IFS, NAM4KM, GEM-GDPS, GFS-MOS
- Use known schedule candidates and exact `run=<timestamp>`; never use a broad archive query
- Initial cap: 30 pinned station/date/model responses, with a hard raw-response byte cap
- Save exact request parameters without credentials, response headers, raw response bytes, capture timestamp, file size, and SHA-256
- Repeat the same pinned subset later only for immutability testing

The sample must not be expanded merely because a model is missing. Missingness is itself an audit result.

## 9. Request-count, subscription, and byte planning

### Existing eight-station V5 window

The V5 window contains 302 event dates per station (`2025-09-01` through `2026-06-29`). Five audited model families (four priorities + GFS-MOS control) yield:

`8 stations × 302 dates × 5 models = 12,080 station-date-model acquisition units`

If one exact pinned response is sufficient for each unit, the floor is **12,080 requests**. A conservative discover-then-pin workflow would be approximately **24,160 requests** before any retry or stability recheck. Exact requests can be reduced if one pinned run response legitimately covers multiple adjacent event dates and the raw response is retained once and referenced by hash; optimization must not change run selection or availability gates.

### Longer archive planning

| Archive length | One pinned response per station/date/model | Two-call discover+pin envelope |
|---:|---:|---:|
| 365 days | 14,600 | 29,200 |
| 730 days | 29,200 | 58,400 |

These are planning counts, not evidence that Wethr actually retains those archive lengths.

### Subscription / cost

Official published tiers relevant to the Forecasts API:

- Professional: **$24.99/month**, 60 requests/minute, 5,000 requests/day, Forecasts API included.
- Developer: **$99/month**, 300 requests/minute, 100,000 requests/day.
- Enterprise: custom pricing; not required for the request counts above on published limits.

No purchase was made or requested. At the published daily caps, the V5 floor exceeds one Professional daily quota but is below one Developer daily quota. Subscription cost is therefore at least the applicable monthly tier if the user does not already have access; archive availability, not rate limit, is the larger unresolved issue.

### Bytes

**No defensible byte-volume estimate is available without an authenticated raw forecast sample.** The API documentation does not provide a payload-size reference for the Forecasts endpoint, and the unauthenticated 104-byte error body is not a useful proxy. Rather than invent a row-size assumption, `FEASIBILITY.json` records bytes as blocked and gives the required measurement method: record compressed and raw response bytes for the bounded 30-response qualification sample, then project V5 and longer-archive p50/p95 volumes from actual model-specific payload sizes.

## 10. Recommended source shortlist (maximum three)

1. **Wethr Forecasts API — conditional candidate.** Best single interface for all five requested families and uniquely attractive for LAV-MOS/GFS-MOS. Do not approve for historical causal fitting until `inserted_at`/mutation/backfill semantics and archive stability pass the acquisition contract.
2. **Direct NOAA/NCEP/MDL products — provenance comparator/fallback for LAV-MOS, NAM/NAM nest, and GFS-MOS.** Prefer direct producer identities where practical because they can preserve exact product/file/run provenance. Historical first-availability evidence still needs an explicit contract; direct origin alone is not automatically causal certification.
3. **Direct ECMWF/ECCC producer data path — provenance comparator for IFS and GEM-GDPS.** Treat these as the non-NOAA direct-producer fallback class; exact endpoints/licensing/archive retention should be separately audited before collection.

This shortlist deliberately favors source identity and point-in-time auditability over convenience. It does not recommend using the legacy target-date Open-Meteo backfill as causal evidence.

## 11. Final feasibility call

| Question | Result |
|---|---|
| API can pin exact historical runs? | **YES, documented** |
| API exposes run/valid/FH/id/coords? | **YES, documented** |
| API exposes `inserted_at`? | **YES, documented** |
| All eight station codes supported by Wethr catalog? | **YES** |
| All five models guaranteed at all eight stations throughout V5? | **UNVERIFIED** |
| Earliest historical run known? | **NO — authentication blocked** |
| Priority-model horizon/resolution known from Wethr payloads? | **NO — authentication blocked / docs incomplete** |
| Historical missingness measured? | **NO — authentication blocked** |
| Historical rows proven immutable? | **NO** |
| `inserted_at` alone proves historical public availability? | **NO** |
| Raw rows can in principle reconstruct an LST max? | **YES, if the pinned run completely covers the required LST grid** |
| Approved now for causal model fitting? | **NO / BLOCKED** |

The provider has the right *shape* of metadata to become useful. The missing step is not model scoring; it is source qualification.
