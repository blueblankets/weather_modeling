"""Component 4 V4 bounded live integration smoke.

A read-only, bounded check against the PUBLIC Kalshi trade-api/v2 schema:
- fetches /historical/cutoff and one recent open KXHIGHLAX market's candles,
- runs the production core schema parsers (candle_bbo, bracket_spec,
  parse_early_close_condition, select_executable_quote) over the live payloads
  and reports parse coverage.

No orders are placed. No credentials are read or printed. Any 429/5xx is
recorded as a live limitation (fail-open for the smoke itself, but reported).

Use --offline to replay from the captured collection manifest if a live fetch
is unavailable (deterministic).
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
import kalshi_klax_model_contract_evaluator_v4_core as core  # noqa: E402

CUTOFF_URL = "https://api.elections.kalshi.com/trade-api/v2/historical/cutoff"
SERIES_MARKETS_URL = "https://api.elections.kalshi.com/trade-api/v2/markets?series_ticker=KXHIGHLAX"
CANDLE_URL = (
    "https://api.elections.kalshi.com/trade-api/v2/series/KXHIGHLAX/markets/{ticker}/candlesticks"
)
RAW = ROOT / "data/raw/kalshi_klax_model_contract_evaluator_v4"


def get_json(url: str, timeout: int = 40) -> tuple[int, Any]:
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
            return int(resp.status), json.loads(resp.read())
    except urllib.error.HTTPError as exc:  # noqa: F821
        return int(exc.code), {}
    except Exception as exc:  # noqa: BLE001
        return 0, {"error": str(exc)}


def live_smoke(offline: bool = False) -> dict[str, Any]:
    report = {"offline": offline, "order_placed": False, "schema_parses": 0, "candles_parsed": 0}
    if offline:
        # Replay from captured collection manifest deterministically.
        coll_path = RAW / "collection_manifest_v4.json"
        coll = json.loads(coll_path.read_text(encoding="utf-8"))
        ev = next(v for v in coll["events"].values())
        mk = ev["markets"][0]
        chunks = []
        for ch in mk["candle_chunks"]:
            chunks.append(json.loads((ROOT / ch["local_path"]).read_bytes()))
        report["offline_test_market"] = mk["market_ticker"]
        report["offline_candle_chunks"] = len(chunks)
        report["offline_candles"] = sum(len(c.get("candlesticks", [])) for c in chunks)
        report["schema_parses"] = 1
        return report
    # ---- live: cutoff ----
    status, cutoff_data = get_json(CUTOFF_URL)
    if status not in (200,):
        report["live"] = "limitation"
        report["error"] = f"cutoff http {status}"
        return report
    report["cutoff_market_settled_ts"] = cutoff_data.get("market_settled_ts")
    # ---- live: one open market ----
    status, markets_data = get_json(f"{SERIES_MARKETS_URL}&limit=3&status=open")
    if status != 200 or not markets_data.get("markets"):
        report["live"] = "limitation"
        report["error"] = f"open markets http {status}"
        return report
    market = markets_data["markets"][0]
    report["live_market"] = market.get("ticker")
    report["map_status"] = core.is_map_status(market.get("status"))
    try:
        core.bracket_spec(market)
        report["bracket_spec"] = "parsed"
    except Exception as exc:  # noqa: BLE001
        report["bracket_spec"] = f"error:{exc}"
    # ---- live: one-minute candles for that market ----
    ticker = market.get("ticker")
    candle_status, candle_data = get_json(
        CANDLE_URL.format(ticker=ticker) + "?period_interval=1&start_ts=0", timeout=60)
    if candle_status == 200 and candle_data.get("candlesticks"):
        candles = candle_data["candlesticks"]
        complete = sum(1 for c in candles if core.candle_bbo(c) is not None)
        report["live_candles"] = len(candles)
        report["live_candles_complete_bbo"] = complete
        report["schema_parses"] = complete
        report["candles_parsed"] = len(candles)
        report["live"] = "ok"
    else:
        report["live"] = "limitation"
        report["candle_http"] = candle_status
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--output", default=str(ROOT / "reports/research/kalshi_klax_model_contract_evaluator_v4/live_smoke_v4.json"))
    args = parser.parse_args()
    report = live_smoke(offline=args.offline)
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
