# Intraday Kalshi Settlement-Rule Audit V1

## Decision

`NO_GO_PROXY_LABEL_MISMATCH`

The captured Kalshi contracts consistently name the NWS Climatological Report
(Daily) and their recorded results are internally coherent, but ACIS is not an
exact substitute for the market payout label. Keep two explicit targets:

1. **Weather target:** a revision-pinned NWS CLI daily maximum with a declared
   as-of policy.
2. **Market payout target:** Kalshi's captured expiration value and result for
   the historical contract.

Never overwrite one with the other.

## Audited evidence

- 6,912 market records across 1,152 station-date events and eight series.
- 1,132 events have both a captured Kalshi expiration value and the bound ACIS
  proxy label.
- 1,131 of 1,132 values match exactly (99.912%).
- All 6,912 recorded results agree with the rule-text bracket semantics.
- Every settled event has exactly one winning bracket.
- Twenty early KDEN/KLAX events lack a captured expiration value and are not
  silently filled.

The exact bracket rules are:

- Less: `T < cap`
- Between: `floor <= T <= cap`
- Greater: `T > floor`

The previous repository note that treated Greater as inclusive was wrong and
has been corrected. A `T68` greater contract starts at integer temperature
69°F; it does not overlap a between bracket ending at 68°F.

## The one label mismatch

For `KXHIGHLAX-26JAN04`, Kalshi recorded an expiration value of 63°F and the
62-63°F bracket won. The bound ACIS proxy is 62°F. The archived CLILAX timeline
explains why both values exist:

| Archived NWS product | Version state | Maximum |
|---|---|---:|
| `202601050242-KLOX-CDUS46-CLILAX` | 5 PM preliminary | 62°F |
| `202601050929-KLOX-CDUS46-CLILAX` | overnight report | 63°F |
| `202601050929-KLOX-CDUS46-CLILAX-CCA` | later corrected transmission | 62°F |

Kalshi's payout agrees with the overnight report. ACIS agrees with the later
correction. The captured KLAX secondary rule calls the market value "official
and final" but does not specify how a correction transmitted after settlement
changes—or does not change—the payout. This is a genuine version-policy issue,
not a rounding, line-ending, or station-substitution error.

Exact archive product IDs, response sizes, hashes, report values, and policy
consequences are frozen in `KLAX_2026-01-04_CLI_TIMELINE_V1.json`.

## Rule-reference coverage

Every audited series has a single named settlement location and the required
NWS daily climate product in its primary rules. KATL, KBOS, KMSY, KPHX, and
KSEA additionally contain an explicit CLI code, WFO link, report location, and
latest-version instruction in captured secondary text. KAUS, KDEN, and KLAX do
not expose those explicit links or the same revision instruction in the
captured text, so their exact version policy must not be inferred from the
other five series.

## Consequence for the next model

This mismatch is too rare to explain V4's large CRPS loss, but it is decisive
for honest claims near a one-degree bracket boundary. V5 should start from the
stronger causal operator-aware center
`max(maximum observed so far, consensus remaining maximum)` and add only
weather information. Training may use a clearly named weather-label proxy;
historical market evaluation must score only against exact captured Kalshi
payouts/results and must preserve the label-version distinction.

## Reproduction

Run:

```powershell
.\.venv\Scripts\python.exe scripts/research/audit_intraday_kalshi_settlement_rules_v1.py
.\.venv\Scripts\python.exe -m pytest tests/test_audit_intraday_kalshi_settlement_rules_v1.py -q
```

The audit fails closed on changes to the 108.7 MB market evidence, its source
manifest, the corrected eight-station panel index, every station label file or
manifest, the revision-case receipt, nested market-record hashes, series
identity, duplicate tickers, inconsistent event dates, non-integer settlement
values, or bracket-result semantics.
