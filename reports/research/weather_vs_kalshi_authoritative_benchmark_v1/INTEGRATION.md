# Authoritative corrected C1 benchmark

The audited weather-to-contract mapping correction is integrated here without
merging the unrelated experimental lineage. The authoritative informational
C1 benchmark is RPS `0.0882038464`, compared with Kalshi's normalized-midpoint
RPS `0.0565395712` on 31,412 decisions, 840 station-dates, and eight stations.

The canonical mapping follows the trained survival semantics
`S(k)=P(T>=k)`: lower tails use `1-S(c)`, inclusive interiors use
`S(f)-S(c+1)`, and upper tails use `S(f+1)`.

Full row-level evidence and independent reconstruction remain immutable on
`codex/weather-vs-kalshi-root-cause-audit-v1` at
`79768185f2a97ed9381e2f9e6b3c033eff791c9a`. The reusable benchmark producer
was corrected at `7927590` on that branch. This integration does not adopt a
weather model or establish execution evidence.

