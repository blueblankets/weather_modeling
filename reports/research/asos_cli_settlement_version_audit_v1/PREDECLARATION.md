# ASOS CLI Settlement-Version Audit v1 — Preregistration

- **Status:** frozen before targeted event-history retrieval and reconciliation
- **Experiment ID:** `asos_cli_settlement_version_audit_v1`
- **Research identity:** Researcher 2
- **Board task:** #12
- **Branch:** `codex/asos-cli-version-audit-v1`
- **Base:** `392209f8e69b4a2e01093180af1d79dc76b13c3c` (`origin/main` at registration)
- **Outcome scope:** source/version reconciliation only; no weather model score,
  market-edge estimate, trade simulation, or promotion claim

## Question and hypothesis

Do recorded Kalshi daily-high payouts align with the NWS CLI version issued by
the time the market was recorded as settled, and when do later corrections
change the archived weather value without changing the recorded payout?

The working hypothesis is that most payout values match a full-day CLI report
issued before the recorded settlement timestamp, while some later CLI/CF6/NCEI
revisions may differ. This would explain why a later “latest” value is not
automatically the historical payout label. Reject this hypothesis if the
captured payout values do not generally match the relevant pre-settlement CLI
versions, or if version identity/order cannot be reconstructed. Do not infer a
per-series policy from another station.

This audit adds label-version and timing evidence, not a new weather predictor.
Its value is preventing a one-degree revision mismatch from silently changing
the event target or the resolved bracket, and establishing what additional
evidence is required before prospective confirmation. It cannot show that any
weather model beats Kalshi.

## Frozen population and inputs

Use the complete event population already bound in
`configs/intraday_kalshi_settlement_rule_audit_v1.json` and its raw market
evidence SHA-256
`0c9e60a1cac83200e91f74fad58fb0c47bca45e80ffc23d9fc23d94919d717ae`:

- eight series/stations: KATL, KAUS, KBOS, KDEN, KLAX, KMSY, KPHX, KSEA;
- 1,152 station-date events through 2026-06-30;
- 1,132 events with captured expiration values and 20 without them;
- all events are retained; missing values are never imputed.

The existing audit found one ACIS-versus-payout difference among 1,132
comparable events and has already exposed the KLAX 2026-01-04 case. This audit
is therefore an exposed historical source investigation, not untouched
confirmation. All event keys, settlement timestamps, rules, payouts, and
existing label comparisons must remain source-bound to the original market
artifact and audit. No dates or stations may be dropped because their evidence
is inconvenient.

## Source and timing protocol

1. Recover the complete archived NWS CLI version sequence for each event date
   from the relevant WFO/product, including correction suffixes. Preserve raw
   product bytes, full product ID, WMO header, issuance timestamp, archive
   retrieval timestamp, byte size, and SHA-256.
2. Retain related DSM and CF6 products as separate corroborating records. Do
   not silently substitute DSM, CF6, ACIS, GHCN-Daily, or a later NCEI value for
   a contract whose rule names CLI.
3. Compare the payout value with (a) the first full-day CLI, (b) the latest CLI
   issued no later than the captured Kalshi `settlement_ts`, (c) each later
   correction, and (d) later certified climate data only where an exact station
   identity and record are verified.
4. Treat NWS product issue time as product publication time only. It is not
   proof of Kalshi’s receipt time, the exchange’s adjudication time, or which
   version its reviewer consulted. Keep these claims distinct.
5. Use archived contract-rule text from the event record, not current Help
   Center guidance as if it governed every historical contract. Current
   guidance is contextual evidence only.
6. Mark a missing product, duplicate/ambiguous product ID, date/location
   mismatch, unknown version order, or unavailable certified record as
   unresolved. Do not infer a version policy from a point estimate or from an
   unrelated station.

The primary audit outputs are the count and station-level rate of exact payout
agreement for the four version categories above, the number of payout-changing
revisions before and after `settlement_ts`, and a complete event-level
reconciliation table. Report unmatched counts and the rule text that applies
to each station. Do not test model performance or select new features on these
exposed events.

## Completion gates and rejection conditions

- Bind every captured market event key to its exact contract-rule record and
  recorded settlement timestamp, or mark the row unresolved.
- Bind each included NWS product to raw bytes, product identity, issuance time,
  event date, and named station/WFO mapping.
- Report every event with competing CLI versions and every payout/version
  mismatch, by station; preserve the known KLAX case.
- Keep `latest CLI at settlement` as a timestamped reconstruction, not a claim
  about exchange receipt unless separate receipt evidence exists.
- Return `PARTIAL/NO_GO` for any station whose rule/source/version pathway
  remains ambiguous. This work cannot authorize exact labels or a hard weather
  constraint by itself.

The study is rejected as a complete binding audit if raw product histories are
not sufficiently complete to order versions for each station, if an event
cannot be joined without station substitution, or if the market timestamp field
cannot be validated as the recorded settlement time. No post-hoc station
exclusions, policy relaxation, model score, or repeated candidate test is
allowed.

## Known source exposure at registration

- Prior `intraday_kalshi_settlement_rule_audit_v1` report and its 1,152-event
  results were read before this registration.
- The known KLAX 2026-01-04 raw product IDs and 62/63/62°F sequence were read
  before registration.
- One non-target KDSM example from the IEM CLI audit API was inspected to
  understand output fields. It is not in the frozen population and is not
  evidence for any target-station conclusion.
- Official NWS and Kalshi documentation was read to formulate this source
  audit. No new target-station version histories were retrieved before this
  preregistration.
