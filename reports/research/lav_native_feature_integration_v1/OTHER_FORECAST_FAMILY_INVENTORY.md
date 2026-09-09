# Other forecast-family inventory after the LAV screen

Date: **2026-09-09**

Do not combine another family with the already scored LAV experiment. No other
family has a frozen, unopened evaluation in this task.

| Family | Collection / integrity | Causal availability | Feature readiness | Baseline duplication | Recommended action |
|---|---|---|---|---|---|
| NOAA GFS LAMP/LAV | **Complete and terminally validated:** 2,304 / 2,304 objects, exact hashes and explicit gaps | Historical first receipt uncertified; +30/+45/+60 are assumptions | **Ready and scored** as the frozen four-field family | Very high level overlap with consensus (`r=0.987`), but useful residual disagreement | Resolve timing, then unchanged fresh confirmation |
| Existing NOAA NBM/NBS | Existing repository family; corrected-window experiment remains source-limited | Existing source-certificate gate fails for the corrected screen | Not ready for adoption; repair missing fixed-LST hours first | Blend likely overlaps core deterministic/ensemble fields | Repair coverage, then a separately frozen NBM-only rerun |
| NOAA NAM Grid 218 | Technically collectible, not collected for this task | Archive metadata is not historical receipt; requires a separate rule | No feature materialization | Substantial overlap with existing raw NWP temperature fields | After LAV/NBM dependencies, predeclare a compact station-subset NAM-only screen before collection/scoring |
| NOAA GFS MOS MAV/MEX | Historical first-party route blocked by VLab authentication | Unresolved | Not ready | Station-calibrated guidance may overlap LAV and consensus | Resolve lawful archive access; then predeclare a MOS-only screen |
| NOAA NAM MOS MET | Historical archive access unverified; product retired | Unresolved | Not ready | Station-calibrated guidance overlaps LAV/NAM | Lower priority than GFS MOS; do not substitute another version |
| ECCC GDPS/HRDPS | Full free 2018–2026 archive not available under current evidence | Unresolved | Not ready | Raw NWP overlap | Leave blocked unless archive access/cost is separately approved |
| ECMWF IFS / DWD ICON / other current-only trees | Current or rolling access does not provide the required operational history | Live-only timing could be measured prospectively; historical causal backtest unsupported | Not ready for this retrospective surface | Raw NWP overlap | Consider only a separately predeclared prospective experiment |

One-family-at-a-time order:

1. resolve LAV timing and run genuinely untouched LAV confirmation;
2. repair and rerun the already defined corrected NBM experiment;
3. only then predeclare a NAM Grid 218 point/subset experiment if its incremental
   mechanism is distinct enough from the core NWP fields;
4. pursue GFS MOS only after exact historical access and timing evidence exist;
5. reserve current-only international families for prospective designs.

This ordering avoids post-outcome bundling and keeps each family's incremental
value attributable.
