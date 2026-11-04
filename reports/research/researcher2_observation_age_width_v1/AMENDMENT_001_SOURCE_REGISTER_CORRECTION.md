# Amendment 001: Source-Register Transcription Correction

**Date:** 2026-11-04  
**Status:** committed before outcome-scoring rerun

The initial preregistration copied the KAUS prepared-observation SHA-256 with a final character of `1`. The canonical `PANEL_MANIFEST.json` and the local archive both report the correct identity as:

```text
80af205ca7785bc7449f3b37ad79e49ea1e631618a4a026a6837e2fa3b080be8
```

The file size remains 29,227,724 bytes. The first scorer invocation stopped at this source-identity check before computing weather CRPS, beta updates, or market RPS; it produced no score artifacts. The source register, registry, and frozen scorer were corrected to the manifest value. The hypothesis, sample, model formula, beta grid, embargo, score definitions, fallback, gates, and bootstrap procedure are unchanged.
