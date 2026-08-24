"""Component 4 V4 collector: capture real KXHIGHLAX June 18/19 raw payloads.

Collects from the PUBLIC Kalshi trade-api/v2 (no credentials, no orders):

1.  Event payloads:
    ``GET /trade-api/v2/events/KXHIGHLAX-26JUN18`` and ``...-26JUN19``
    (each returns 6 finalized markets).
2.  Per-market one-minute candlesticks over the Component 3 decision window
    for every KXHIGHLAX market on those two event dates, using a documented
    fail-closed current-vs-historical resolver:
      * Fetch ``/trade-api/v2/historical/cutoff`` once and read
        ``market_settled_ts`` as the archive cutoff.
      * For a target market, if its ``settlement_ts`` < cutoff it is on the
        historical side (use the historical candlestick endpoint); otherwise it
        is on the standard/current side (use the standard series candlestick
        endpoint). The June 2026 markets settle 2026-06-19/06-25 and are on the
        standard side (the historical endpoint returns 404 for them).
3.  Records EVERY attempted URL with HTTP status, request params, retrieval
    UTC, response bytes, raw SHA-256, chosen side, and local path.

Bounded raw payloads are stored under
``data/raw/kalshi_klax_model_contract_evaluator_v4/<event_ticker>/`` and a
per-attempt manifest is written to
``data/raw/kalshi_klax_model_contract_evaluator_v4/collection_manifest_v4.json``.

No credentials are read or printed. No live orders. No cloud backfill.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

import kalshi_klax_model_contract_evaluator_v4_core as core  # noqa: E402

RAW_ROOT = ROOT / "data/raw/kalshi_klax_model_contract_evaluator_v4"
EVENT_DATE_TICKERS = {
    "2026-06-18": "KXHIGHLAX-26JUN18",
    "2026-06-19": "KXHIGHLAX-26JUN19",
}
CUTOFF_ENDPOINT = "https://api.elections.kalshi.com/trade-api/v2/historical/cutoff"
EVENT_ENDPOINT_TMPL = "https://api.elections.kalshi.com/trade-api/v2/events/{ticker}"
SERIES_CANDLE_TMPL = (
    "https://api.elections.kalshi.com/trade-api/v2/series/KXHIGHLAX/markets/{ticker}/candlesticks"
)
HIST_CANDLE_TMPL = (
    "https://api.elections.kalshi.com/trade-api/v2/historical/series/KXHIGHLAX/markets/{ticker}/candlesticks"
)
PERIOD_INTERVAL = 1
CHUNK_SECONDS = 6 * 3600  # 6h chunks to keep each response bounded


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def get_bytes(url: str, timeout: int = 60, max_retries: int = 6) -> tuple[int, bytes]:
    """Return (http_status, body). Retries 429/5xx with exponential backoff so
    rate-limit gaps in the tape are filled deterministically. Status 0 denotes a
    transport error and is recorded as a non-2xx attempt."""
    last_status, last_body = 0, b""
    for attempt in range(max_retries + 1):
        req = urllib.request.Request(url, headers={"Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
                last_status, last_body = int(resp.status), resp.read()
        except urllib.error.HTTPError as exc:
            body = b""
            try:
                body = exc.read()
            except Exception:  # noqa: BLE001
                body = b""
            last_status, last_body = int(exc.code), body
        except urllib.error.URLError as exc:
            last_status, last_body = 0, str(exc).encode("utf-8")
        if last_status not in {429, 500, 502, 503, 504} or attempt >= max_retries:
            return last_status, last_body
        time.sleep(min(2.0 * (2**attempt), 20.0))
    return last_status, last_body


def _event_decision_window(preds: list[dict[str, Any]], event_local_date: str) -> tuple[int, int]:
    """Return (window_start_ts, window_end_ts) for the date's decision rows."""
    ts_list: list[int] = []
    for row in preds:
        if (row.get("event_local_date") or "") == event_local_date:
            ts_list.append(core.iso_utc_to_epoch_seconds(row["decision_time_utc"]))
    if not ts_list:
        raise ValueError(f"no prediction rows for {event_local_date}")
    return min(ts_list), max(ts_list) + 1800


def _candle_chunks(start_ts: int, end_ts: int, chunk_seconds: int) -> list[tuple[int, int]]:
    chunks = []
    cursor = start_ts
    while cursor < end_ts:
        hi = min(cursor + chunk_seconds, end_ts)
        chunks.append((cursor, hi))
        cursor = hi
    return chunks


def resolve_side(market: dict[str, Any], cutoff_ts: int | None) -> str:
    """Fail-closed current-vs-historical resolution for a market's candles."""
    sts_text = market.get("settlement_ts")
    if not sts_text:
        # Fall back to the latest_expiration_time as a settlement proxy; if
        # neither is present, default to standard (fail-open only after the
        # resolver has exhausted evidence, then the caller will still record
        # the attempted standard URL and its HTTP status).
        sts_text = market.get("latest_expiration_time") or market.get("expiration_time")
    try:
        norm = str(sts_text).replace("Z", "+00:00") if str(sts_text).endswith("Z") else str(sts_text)
        ms_ts = int(datetime.fromisoformat(norm).timestamp())
    except (TypeError, ValueError):
        return "standard"  # indeterminate -> try standard; caller records result
    if cutoff_ts is not None and ms_ts < cutoff_ts:
        return "historical"
    return "standard"


def collect_event(
    ticker: str,
    event_date: str,
    preds: list[dict[str, Any]],
    cutoff_ts: int | None,
    outdir: Path,
    attempts: list[dict[str, Any]],
    max_bytes_per_chunk: int,
    reuse_cached: bool,
) -> dict[str, Any]:
    """Collect the event payload + all its markets' candlesticks."""
    ev_url = EVENT_ENDPOINT_TMPL.format(ticker=ticker)
    status, body = get_bytes(ev_url)
    retrieval_utc = utc_now()
    raw_sha = sha256_bytes(body)
    ev_path = outdir / f"event_{ticker}.json"
    ev_path.write_bytes(body)
    attempts.append(
        {
            "kind": "event",
            "url": ev_url,
            "http_status": status,
            "request_params": {},
            "retrieval_utc": retrieval_utc,
            "response_bytes": len(body),
            "raw_sha256": raw_sha,
            "local_path": str(ev_path.relative_to(ROOT)),
            "endpoint_side": "standard",
            "resolved_settlement_side": "n/a",
        }
    )
    if status != 200:
        return {"ticker": ticker, "event_status": status, "markets": [], "error": "event_fetch_failed"}
    try:
        payload = json.loads(body)
    except ValueError as exc:
        return {"ticker": ticker, "event_status": status, "markets": [], "error": f"event_parse_failed:{exc}"}
    markets = (payload.get("event") or None) and (payload.get("markets") or [])
    # Bound the number of markets to collect.
    if len(markets) > 64:
        raise ValueError(f"unexpectedly large market ladder ({len(markets)}) - refusing")
    collected_markets: list[dict[str, Any]] = []
    window_start, window_end = _event_decision_window(preds, event_date)
    for m in markets:
        m_ticker = m.get("ticker") or ""
        if not m_ticker:
            continue
        side = resolve_side(m, cutoff_ts)
        m_entry = {
            "market_ticker": m_ticker,
            "resolved_settlement_side": side,
            "settlement_ts": m.get("settlement_ts"),
            "candle_chunks": [],
        }
        for (cs, ce) in _candle_chunks(window_start, window_end, CHUNK_SECONDS):
            params = {
                "start_ts": cs,
                "end_ts": ce,
                "period_interval": PERIOD_INTERVAL,
            }
            qs = "&".join(f"{k}={v}" for k, v in params.items())
            if side == "historical":
                c_url = HIST_CANDLE_TMPL.format(ticker=m_ticker)
            else:
                c_url = SERIES_CANDLE_TMPL.format(ticker=m_ticker)
            full_url = c_url + "?" + qs
            c_path = outdir / f"candles_{m_ticker}_chunk_{cs}_{ce}.json"
            c_status: int
            c_body: bytes
            if (
                reuse_cached
                and c_path.exists()
                and _is_valid_200_json(c_path)
            ):
                # Reuse an already-captured valid 200 chunk so re-runs are
                # idempotent and preserve the exact captured bytes/hashes.
                c_status, c_body = 200, c_path.read_bytes()
            else:
                c_status, c_body = get_bytes(full_url)
            c_retrieval = utc_now()
            c_sha = sha256_bytes(c_body)
            c_path = outdir / f"candles_{m_ticker}_chunk_{cs}_{ce}.json"
            c_path.write_bytes(c_body)
            attempts.append(
                {
                    "kind": "candles",
                    "url": full_url,
                    "http_status": c_status,
                    "request_params": params,
                    "retrieval_utc": c_retrieval,
                    "response_bytes": len(c_body),
                    "raw_sha256": c_sha,
                    "local_path": str(c_path.relative_to(ROOT)),
                    "endpoint_side": side,
                    "resolved_settlement_side": side,
                    "window_start_ts": cs,
                    "window_end_ts": ce,
                    "period_interval": PERIOD_INTERVAL,
                }
            )
            if len(c_body) > max_bytes_per_chunk:
                raise ValueError(f"candle chunk exceeds {max_bytes_per_chunk} bytes: {m_ticker} {cs}")
            m_entry["candle_chunks"].append(
                {
                    "window_start_ts": cs,
                    "window_end_ts": ce,
                    "http_status": c_status,
                    "response_bytes": len(c_body),
                    "raw_sha256": c_sha,
                    "local_path": str(c_path.relative_to(ROOT)),
                    "fetch_order": len(m_entry["candle_chunks"]),
                }
            )
        collected_markets.append(m_entry)
    return {
        "ticker": ticker,
        "event_date": event_date,
        "event_status": status,
        "event_raw_sha256": raw_sha,
        "event_local_path": str(ev_path.relative_to(ROOT)),
        "window_start_ts": window_start,
        "window_end_ts": window_end,
        "num_markets": len(collected_markets),
        "markets": collected_markets,
        "cutoff_market_settled_ts": _fmt_ts(cutoff_ts),
    }


def _fmt_ts(ts: int | None) -> str | None:
    if ts is None:
        return None
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _is_valid_200_json(path: Path) -> bool:
    """A captured candle chunk is reusable only if it is a valid JSON object
    containing a non-empty candlesticks list (i.e. not a 429/404 body)."""
    try:
        data = json.loads(path.read_bytes())
    except (ValueError, OSError):
        return False
    if not isinstance(data, dict):
        return False
    candles = data.get("candlesticks")
    return isinstance(candles, list) and len(candles) > 0


def load_predictions(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            rows.append(dict(row))
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--predictions", default=str(ROOT / "reports/research/intraday_probability_model_v1/walk_forward_predictions.csv"))
    parser.add_argument("--raw-root", default=str(RAW_ROOT))
    parser.add_argument("--max-bytes-per-chunk", type=int, default=8_000_000)
    parser.add_argument("--skip-network", action="store_true", help="use previously cached raw payloads if present (offline redeterministic run)")
    args = parser.parse_args()

    raw_root = Path(args.raw_root)
    raw_root.mkdir(parents=True, exist_ok=True)
    preds = load_predictions(Path(args.predictions))

    attempts: list[dict[str, Any]] = []

    # 1) Fetch /historical/cutoff
    cutoff_ts: int | None = None
    cutoff_status, cutoff_body = 0, b""
    if not args.skip_network:
        cutoff_status, cutoff_body = get_bytes(CUTOFF_ENDPOINT)
        retrieval_cutoff = utc_now()
        cutoff_path = raw_root / "historical_cutoff.json"
        cutoff_path.write_bytes(cutoff_body)
        attempts.append(
            {
                "kind": "cutoff",
                "url": CUTOFF_ENDPOINT,
                "http_status": cutoff_status,
                "request_params": {},
                "retrieval_utc": retrieval_cutoff,
                "response_bytes": len(cutoff_body),
                "raw_sha256": sha256_bytes(cutoff_body),
                "local_path": str(cutoff_path.relative_to(ROOT)),
                "endpoint_side": "historical_cutoff_metadata",
                "resolved_settlement_side": "n/a",
            }
        )
        try:
            cutoff_json = json.loads(cutoff_body)
            msts = cutoff_json.get("market_settled_ts")
            if msts:
                norm = str(msts).replace("Z", "+00:00") if str(msts).endswith("Z") else str(msts)
                cutoff_ts = int(datetime.fromisoformat(norm).timestamp())
        except (ValueError, TypeError):
            cutoff_ts = None
    else:
        cutoff_path = raw_root / "historical_cutoff.json"
        if cutoff_path.exists():
            try:
                cutoff_ts = int(datetime.fromisoformat(
                    (json.loads(cutoff_path.read_bytes()).get("market_settled_ts") or "").replace("Z", "+00:00")
                ).timestamp())
            except (ValueError, TypeError, KeyError):
                cutoff_ts = None

    events_result: dict[str, Any] = {}
    offline_preserved_manifest_bytes: bytes | None = None
    if args.skip_network:
        # READ-ONLY offline replay: validate the EXISTING live manifest at the
        # SELECTED raw root (never module-global RAW_ROOT) and rebuild the events
        # structure from it. This preserves the live URL/status/params/retrieval
        # lineage byte-for-byte and never substitutes an offline replay manifest.
        try:
            live_manifest = validate_live_manifest(raw_root)
        except ValueError as exc:
            print(f"OFFLINE_REPLAY_FAIL_CLOSED: {exc}", file=sys.stderr)
            return 1
        offline_preserved_manifest_bytes = (raw_root / "collection_manifest_v4.json").read_bytes()
        # The canonical ROOT-relative local_paths come from the live manifest
        # (NOT from the temp root, which may sit outside ROOT), so downstream
        # evaluator path resolution stays stable and canonical.
        live_events = live_manifest.get("events") or {}
        for event_date, ticker in EVENT_DATE_TICKERS.items():
            ev_path = raw_root / ticker / f"event_{ticker}.json"
            if ev_path.exists():
                cached_markets = _cached_markets_from_manifest(ticker, raw_root)
                live_ev = live_events.get(event_date) or {}
                events_result[event_date] = {
                    "ticker": ticker,
                    "event_date": event_date,
                    "event_status": 200,
                    "event_raw_sha256": sha256_bytes(ev_path.read_bytes()),
                    "event_local_path": live_ev.get("event_local_path")
                    or str(ev_path.relative_to(ROOT) if ROOT in ev_path.parents else ev_path),
                    "markets": cached_markets,
                    "num_markets": len(cached_markets),
                    "cutoff_market_settled_ts": live_ev.get("cutoff_market_settled_ts") or _fmt_ts(cutoff_ts),
                }
    else:
        for event_date, ticker in EVENT_DATE_TICKERS.items():
            outdir = raw_root / ticker
            outdir.mkdir(parents=True, exist_ok=True)
            events_result[event_date] = collect_event(
                ticker, event_date, preds, cutoff_ts, outdir, attempts, args.max_bytes_per_chunk,
                reuse_cached=False,
            )

    # Preserve the ORIGINAL capture time on offline replay so the candidate
    # table archive_retrieved_at_utc stays byte-identical across offline runs.
    # Only live collection stamps a fresh capture time.
    generated_utc = utc_now()
    prior_path = raw_root / "collection_manifest_v4.json"
    if args.skip_network and prior_path.exists():
        try:
            generated_utc = json.loads(prior_path.read_text(encoding="utf-8")).get("generated_utc") or generated_utc
        except (ValueError, OSError):
            pass

    manifest_path = raw_root / "collection_manifest_v4.json"
    if args.skip_network:
        # TRULY READ-ONLY replay: after validate_live_manifest() above has
        # already fail-closed on the existing manifest's structure/bytes/hashes,
        # do NOT call write_bytes/write_text on the manifest at all. Neither the
        # SHA-256 nor the LastWriteTimeUtc of the existing manifest is touched.
        # The replay reads the existing manifest and prints only. Missing/bad
        # manifests remain fail-closed (nonzero) because validate_live_manifest
        # raises before this point.
        replayed = json.loads(offline_preserved_manifest_bytes.decode("utf-8"))
        summary = {
            key: {"event_status": v.get("event_status"), "num_markets": v.get("num_markets")}
            for key, v in replayed.get("events", {}).items()
        }
        reported_attempt_count = replayed.get("attempt_count")
        print(f"Read-only offline replay (manifest not modified): {manifest_path}", file=sys.stderr)
        print(json.dumps({"events": summary, "attempt_count": reported_attempt_count,
                          "preserved_byte_for_byte": True, "manifest_untouched": True},
                         indent=2, sort_keys=True))
        return 0
    manifest = {
        "schema_version": 1,
        "component": "kalshi_klax_model_contract_evaluator_v4",
        "generated_utc": generated_utc,
        "generated_by": "collect_kalshi_klax_model_contract_v4.py",
        "network_attempts_skipped": args.skip_network,
        "fee_schedule_authority": FEESCHEDULE_AUTHORITY,
        "events": events_result,
        "attempts": attempts,
        "attempt_count": len(attempts),
    }
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"Wrote collection manifest: {manifest_path}")
    summary = {
        key: {"event_status": v.get("event_status"), "num_markets": v.get("num_markets")}
        for key, v in events_result.items()
    }
    print(json.dumps({"events": summary, "attempt_count": len(attempts),
                      "preserved_byte_for_byte": False}, indent=2, sort_keys=True))
    return 0



def _cached_markets_from_manifest(event_ticker: str, raw_root: Path) -> list[dict[str, Any]]:
    """Replay the markets structure for ONE event from the existing manifest
    (offline redeterministic path). Returns only that event's 6 market entries,
    each carrying its own candle_chunks referencing the already-captured files.

    Reads at the SELECTED raw root (``raw_root``), never the module-global
    ``RAW_ROOT``, so offline replay against a copied temp raw tree uses that
    tree's manifest."""
    mp = raw_root / "collection_manifest_v4.json"
    if not mp.exists():
        return []
    data = json.loads(mp.read_text(encoding="utf-8"))
    for ev in (data.get("events") or {}).values():
        if ev.get("ticker") == event_ticker:
            return ev.get("markets") or []
    return []


LIVE_ATTEMPT_REQUIRED_FIELDS = (
    "url", "http_status", "request_params", "retrieval_utc", "response_bytes",
    "raw_sha256", "local_path", "endpoint_side",
)


def _resolve_raw_local_path(raw_root: Path, local_path: str) -> Path:
    """Resolve a manifest ``local_path`` (ROOT-relative, e.g.
    ``data/raw/kalshi_klax_model_contract_evaluator_v4/KXHIGHLAX-26JUN18/...``)
    against a SELECTED raw root.

    When ``raw_root`` is the canonical repo raw root, ``ROOT / local_path`` is
    exact. When ``raw_root`` is a copied temp tree that mirrors the canonical
    raw-root layout (``raw_root/<event>/...``), strip the canonical
    ``data/raw/<component-name>/`` prefix and join under ``raw_root``. The
    component directory name is the manifest's ``component`` value (e.g.
    ``kalshi_klax_model_contract_evaluator_v4``), which the copied tree layout
    retains regardless of the temp root's own directory name."""
    if Path(local_path).is_absolute():
        return Path(local_path)
    norm = local_path.replace("\\", "/")
    # The canonical raw payloads always live under data/raw/<component>/,
    # and raw_root is (a copy of) <component>/ itself.
    for seg in ("data/raw/", "data\\raw\\"):
        seg_norm = seg.replace("\\", "/")
        if norm.startswith(seg_norm):
            rel = norm[len(seg_norm):]
            # Drop the leading component-directory segment (e.g.
            # kalshi_klax_model_contract_evaluator_v4/) so the remainder is
            # resolved directly against the selected raw_root.
            first, _, rest = rel.partition("/")
            if rest:
                return raw_root / rest
            return raw_root / first
    return ROOT / local_path


def validate_live_manifest(raw_root: Path) -> dict[str, Any]:
    """Fail-closed validation of an EXISTING live collection manifest.

    Used on the --skip-network (offline redeterministic) path so that replay
    NEVER replaces live lineage with a degraded offline manifest: it must
    preserve the original live manifest byte-for-byte. Raises ValueError on any
    violation:
      * manifest file absent
      * attempt_count != 39
      * an attempt missing url/http_status/request_params/retrieval_utc/
        response_bytes/raw_sha256/local_path/endpoint_side
      * a referenced raw file's on-disk byte count or SHA-256 no longer matches
        the recorded values
    Returns the validated manifest dict."""
    mp = raw_root / "collection_manifest_v4.json"
    if not mp.exists():
        raise ValueError(
            f"offline replay fail-closed: collection manifest absent at {mp}"
        )
    data = json.loads(mp.read_text(encoding="utf-8"))
    attempts = data.get("attempts") or []
    if data.get("attempt_count") != len(attempts):
        raise ValueError(
            f"offline replay fail-closed: attempt_count {data.get('attempt_count')} "
            f"!= len(attempts) {len(attempts)}"
        )
    if len(attempts) != 39:
        raise ValueError(
            f"offline replay fail-closed: expected 39 live collection attempts, "
            f"got {len(attempts)}"
        )
    for i, att in enumerate(attempts):
        missing = [f for f in LIVE_ATTEMPT_REQUIRED_FIELDS if f not in att]
        if missing:
            raise ValueError(
                f"offline replay fail-closed: attempt[{i}] missing fields {missing}"
            )
        lp = att.get("local_path")
        if not lp:
            raise ValueError(f"offline replay fail-closed: attempt[{i}] empty local_path")
        p = _resolve_raw_local_path(raw_root, lp)
        if not p.exists():
            raise ValueError(
                f"offline replay fail-closed: referenced raw file missing {lp}"
            )
        b = p.read_bytes()
        if len(b) != att.get("response_bytes"):
            raise ValueError(
                f"offline replay fail-closed: byte count mismatch for {lp}: "
                f"manifest {att.get('response_bytes')} != on-disk {len(b)}"
            )
        if sha256_bytes(b) != att.get("raw_sha256"):
            raise ValueError(
                f"offline replay fail-closed: SHA-256 mismatch for {lp}"
            )
    if "network_attempts_skipped" in data and data.get("network_attempts_skipped"):
        raise ValueError(
            "offline replay fail-closed: manifest claims network_attempts_skipped "
            "and carries no live lineage; refusing to preserve a non-live manifest"
        )
    return data



FEESCHEDULE_AUTHORITY = {
    "source_url": "https://kalshi.com/docs/kalshi-fee-schedule.pdf",
    "source_is_raw_evidence": True,
    "captured_evidence_file": "data/raw/kalshi_klax_model_contract_evaluator_v4/kalshi_fee_schedule_v4.pdf",
    "captured_sha256": "815e2d5127d02d2fb90773d1a3844dc15a987696171eddc4e58de87b59c6124c",
    "captured_bytes": 382507,
    "document_title": "Fee Schedule for July 2026 - 7.7.26 Update",
    "document_effective_date": "2026-07-07",
    "retrieved_utc": "2026-08-10T07:12:09Z",
    "fee_formula_rule": "fees = round up(M x 0.07 x C x P x (1-P)); P = contract price in dollars; M = multiplier (default 1 for most markets); 'round up' rounds up such that fee + positionCost is rounded to a centicent. KXHIGHLAX (Climate/Weather daily-high) is a 'Most markets' standard-fee product (multiplier 1).",
    "fee_rounding_api_doc_url": "https://docs.kalshi.com/getting_started/fee_rounding",
    "fee_rounding_api_doc_file": "data/raw/kalshi_klax_model_contract_evaluator_v4/fee_rounding_doc_v4.html",
    "fee_rounding_api_doc_sha256": "1687dd00caf1f55f34fdbb3bb21a9c5a86cf1e0af8a378abaee2e30cc7f15fab",
    "effective_date_checked": "2026-08-10T07:12:09Z",
    "reconcile_note": (
        "Raw official Kalshi evidence (preserved as the official PDF + the official "
        "API fee-rounding doc). trading fee = round_up(0.07 * price * (1 - price)) "
        "per contract (multiplier 1, standard 'Most markets'); 'round up' makes "
        "fee + positionCost a centicent. Candidate markets use "
        "price_level_structure=linear_cent. One-contract cash debit on entry is the "
        "executable price plus the trade-fee / rounding adjustment to a cent-aligned "
        "balance: cash_entry_cost = ceil2(price + fee) where fee = ceil4(0.07*p*(1-p)). "
        "This is the sole one-contract cash-flow convention."
    ),
}


if __name__ == "__main__":
    raise SystemExit(main())
