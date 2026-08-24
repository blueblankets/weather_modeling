"""Component 4 bounded live integration smoke (V3).

Requirement 10: one bounded, read-only live integration smoke against the actual
Kalshi ``trade-api/v2`` schema, using python-dotenv internally.  The smoke:

- loads environment via python-dotenv and records only the *presence* of Kalshi
  credentials (never the values, and never prints/logs/echoes any secret);
- issues a bounded number of read-only GETs (one series, a small market page,
  one candlestick tape) against ``api.elections.kalshi.com/trade-api/v2``;
- parses each response with the PRODUCTION evaluator core parsing helpers
  (``bracket_spec``, ``parse_early_close_condition``, ``candle_complete_bbo``)
  to prove the evaluator's schema assumptions hold against the live API;
- records, per source unit, the exact source URI, retrieval time, response
  bytes and SHA-256, and the parsed-field presence matrix;
- NEVER places an order and never sends credentials over the wire (the public
  market/candle GET endpoints require no auth, so the smoke avoids handling
  secret values entirely while still honoring the python-dotenv requirement by
  detecting credential availability internally).

If the API is unreachable or the bounded call fails, the smoke reports a
limitation and the primary verified path remains the already-captured
byte-for-byte fixtures (candidate_table_canonical.csv / _fixture.csv).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import traceback
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

import requests  # noqa: E402

import kalshi_klax_model_contract_evaluator_v3_core as core  # noqa: E402

API_BASE = "https://api.elections.kalshi.com/trade-api/v2"
OUTPUT_DIR = ROOT / "reports/research/kalshi_klax_model_contract_evaluator_v3/live_smoke"
SERIES = "KXHIGHLAX"
MARKET_LIMIT = 5  # bounded


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _presence(fields: dict[str, Any], body: dict[str, Any]) -> dict[str, bool]:
    return {f: f in body for f in fields}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default=API_BASE)
    parser.add_argument("--limit", type=int, default=MARKET_LIMIT)
    parser.add_argument("--output-dir", default=str(OUTPUT_DIR))
    args = parser.parse_args()

    # python-dotenv load (presence-only; never read/print values).
    cred_present: dict[str, bool] = {}
    try:
        from dotenv import load_dotenv  # type: ignore
        load_dotenv(ROOT / ".env")
    except Exception:  # noqa: BLE001 - dotenv optional
        load_dotenv = None  # type: ignore
    for name in ("KALSHI_API_KEY", "KALSHI_API_KEY_DEMO",
                 "KALSHI_API_SECRET_PATH", "KALSHI_API_SECRET_DEMO_PATH"):
        cred_present[name] = bool(os.environ.get(name))

    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    source_units: list[dict[str, Any]] = []
    schema_checks: list[dict[str, Any]] = []
    order_placed = False

    def fetch(url: str, params: dict | None = None) -> dict[str, Any]:
        resp = requests.get(url, params=params, timeout=20)
        resp.raise_for_status()
        return {
            "url": resp.url,
            "status": resp.status_code,
            "bytes": len(resp.content),
            "sha256": hashlib.sha256(resp.content).hexdigest(),
            "retrieved_at_utc": utc_now(),
            "json": resp.json(),
        }

    try:
        # 1. Series
        ser = fetch(f"{args.base_url}/series/{SERIES}")
        source_units.append({"kind": "series", **{k: ser[k] for k in ("url", "bytes", "sha256", "retrieved_at_utc")}})
        series_obj = ser["json"].get("series") or {}
        schema_checks.append({
            "kind": "series",
            "fields": _presence(["ticker", "category", "subtitle", "title"], series_obj),
            "observed_failure": None,
        })

        # 2. Markets (bounded page) for the series / a recent event
        mkts = fetch(
            f"{args.base_url}/markets",
            params={"series_ticker": SERIES, "limit": args.limit, "status": "open"},
        )
        source_units.append({"kind": "markets_open", **{k: mkts[k] for k in ("url", "bytes", "sha256", "retrieved_at_utc")}})
        market_list = mkts["json"].get("markets") or []
        required_market_fields = [
            "ticker", "event_ticker", "strike_type", "floor_strike", "cap_strike",
            "status", "result", "expiration_value", "title", "yes_sub_title",
            "rules_primary", "rules_secondary", "early_close_condition", "close_time",
        ]
        parsed_markets: list[dict[str, Any]] = []
        for m in market_list:
            fields_present = _presence(required_market_fields, m)
            parse_issue = None
            try:
                spec = core.bracket_spec(m)
                ec = core.parse_early_close_condition(m.get("early_close_condition"))
                parsed_markets.append({"ticker": m.get("ticker"), "spec_ok": True,
                                       "ltt_clock_et": ec.get("ltt_clock_et"), "spec": str(spec)})
            except Exception as exc:  # noqa: BLE001 - capture any parse failure
                parse_issue = f"{type(exc).__name__}: {exc}"
                parsed_markets.append({"ticker": m.get("ticker"), "spec_ok": False, "issue": parse_issue})
            schema_checks.append({"kind": "market", "ticker": m.get("ticker"),
                                  "fields_present": fields_present, "parse_issue": parse_issue})

        # 3. One candlestick tape for a settled KLAX market (the same surface the
        #    production evaluator consumed in the captured fixtures), drawn live.
        settled_ticker = "KXHIGHLAX-26APR01-B67.5"
        tape_sample = None
        try:
            # Bounded window around 2026-04-01T06:59Z decision (1775026740).
            cand_resp = fetch(
                f"{args.base_url}/historical/markets/{settled_ticker}/candlesticks",
                params={"start_ts": "1775016000", "end_ts": "1775034000",
                        "period_interval": "1"},
            )
            source_units.append({"kind": "candlesticks", "market": settled_ticker,
                                 **{k: cand_resp[k] for k in ("url", "bytes", "sha256", "retrieved_at_utc")}})
            candles = cand_resp["json"].get("candlesticks") or []
            complete = sum(1 for c in candles if core.candle_complete_bbo(c))
            first = candles[0] if candles else {}
            schema_checks.append({
                "kind": "candlesticks", "market": settled_ticker,
                "num_candles_returned": len(candles),
                "num_complete_bbo": complete,
                "candle_keys_present": _presence(
                    ["end_period_ts", "yes_bid", "yes_ask", "price", "open_interest", "volume"], first),
            })
            tape_sample = {"ticker": settled_ticker, "num_candles_returned": len(candles),
                           "num_complete_bbo": complete}
        except (requests.HTTPError, requests.ConnectionError) as exc:
            schema_checks.append({"kind": "candlesticks", "market": settled_ticker,
                                  "live_fetch_error": f"{type(exc).__name__}: {exc}"})
            tape_sample = None

        manifest = {
            "schema_version": 1,
            "component": "kalshi_klax_model_contract_evaluator_v3",
            "live_smoke": True,
            "generated_utc": utc_now(),
            "api_base": args.base_url,
            "bounded_requests": [u["kind"] for u in source_units],
            "credentials_present_boolean_only": cred_present,
            "order_placed": order_placed,
            "source_units": source_units,
            "schema_checks": schema_checks,
            "market_count_parsed": len(parsed_markets),
            "tape_sample": tape_sample,
            "note": ("Live read-only smoke against the actual Kalshi trade-api/v2 "
                     "schema. No order placed; no credentials printed. Public "
                     "market/candle GET endpoints require no auth, so no secret is "
                     "sent over the wire."),
        }
        manifest_path = output_dir / "live_smoke_manifest_v3.json"
        manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(json.dumps(manifest, indent=2, sort_keys=True))
        return 0
    except Exception as exc:  # noqa: BLE001
        limitation = {
            "status": "limitation",
            "error": f"{type(exc).__name__}: {exc}",
            "traceback": traceback.format_exc()[-2000:],
            "note": ("Live API unreachable/failed for this bounded smoke. The primary "
                     "verified path uses the already-captured byte-for-byte real API "
                     "fixtures (candidate_table_canonical.csv / _fixture.csv); this "
                     "limitation is reported per requirement 10."),
        }
        (output_dir / "live_smoke_manifest_v3.json").write_text(
            json.dumps(limitation, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(json.dumps(limitation, indent=2, sort_keys=True))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
