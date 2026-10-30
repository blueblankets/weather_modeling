"""Capture Kalshi event metadata only for NDFD prospective date binding.

The documented endpoint returns event metadata, including settlement sources.
This collector does not call market, quote, candle, payout, or outcome endpoints.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import time
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


STATIONS = {
    "KATL": "KXHIGHTATL",
    "KAUS": "KXHIGHAUS",
    "KBOS": "KXHIGHTBOS",
    "KDEN": "KXHIGHDEN",
    "KLAX": "KXHIGHLAX",
    "KMSY": "KXHIGHTNOLA",
    "KPHX": "KXHIGHTPHX",
    "KSEA": "KXHIGHTSEA",
}
BASE_URL = "https://external-api.kalshi.com/trade-api/v2/events"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace(
        "+00:00", "Z"
    )


def atomic_write(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_bytes(payload)
    temporary.replace(path)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--event-date", required=True, help="YYYY-MM-DD")
    parser.add_argument("--delay-seconds", type=float, default=0.25)
    args = parser.parse_args()
    event_day = date.fromisoformat(args.event_date)
    event_suffix = event_day.strftime("%y%b%d").upper()

    repo_root = Path(__file__).resolve().parents[2]
    capture_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    raw_root = repo_root / "data" / "raw" / "kalshi_event_metadata_ndfd_v1" / capture_id
    manifest_path = (
        repo_root
        / "data"
        / "derived"
        / "ndfd_edited_maxt_c1b_v1"
        / f"prospective_event_source_metadata_asof_{capture_id}.json"
    )
    if raw_root.exists() or manifest_path.exists():
        raise SystemExit(f"capture ID already exists: {capture_id}")

    started = utc_now()
    records = []
    for station, series_ticker in STATIONS.items():
        ticker = f"{series_ticker}-{event_suffix}"
        url = f"{BASE_URL}/{ticker}/metadata"
        request_started = utc_now()
        request = Request(url, headers={"User-Agent": "ndfd-event-metadata-audit/1.0"})
        status = None
        request_error = None
        body = b""
        try:
            with urlopen(request, timeout=20) as response:
                status = response.status
                body = response.read()
        except HTTPError as exc:
            status = exc.code
            body = exc.read()
        except (URLError, TimeoutError, OSError) as exc:
            request_error = f"{type(exc).__name__}: {exc}"
        received = utc_now()

        body_path = raw_root / event_suffix / f"{ticker}.json"
        body_relative_path = None
        body_hash = None
        if status is not None:
            atomic_write(body_path, body)
            body_relative_path = body_path.relative_to(repo_root).as_posix()
            body_hash = hashlib.sha256(body).hexdigest()

        settlement_sources = None
        if status == 200:
            try:
                decoded = json.loads(body)
                settlement_sources = decoded.get("settlement_sources")
            except (UnicodeDecodeError, json.JSONDecodeError):
                request_error = "HTTP 200 body was not valid JSON"

        records.append(
            {
                "event_date": event_day.isoformat(),
                "station": station,
                "event_ticker": ticker,
                "request_url": url,
                "request_started_utc": request_started,
                "response_received_utc": received,
                "http_status": status,
                "request_error": request_error,
                "body_relative_path": body_relative_path,
                "body_bytes": len(body) if status is not None else None,
                "body_sha256": body_hash,
                "settlement_sources": settlement_sources,
            }
        )
        print(f"{ticker}: HTTP {status if status is not None else 'ERROR'}")
        time.sleep(max(0.0, args.delay_seconds))

    manifest = {
        "schema_version": 1,
        "capture_id": capture_id,
        "capture_started_utc": started,
        "capture_completed_utc": utc_now(),
        "endpoint": "Kalshi public event metadata only",
        "records": records,
        "prices_requested": False,
        "payouts_requested": False,
        "outcome_values_requested": False,
        "scope_note": (
            "Point-in-time metadata-only availability and settlement-source check; "
            "not full rule text, outcome version, or exchange adjudication."
        ),
    }
    atomic_write(
        manifest_path,
        (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode("utf-8"),
    )
    print(f"manifest: {manifest_path.relative_to(repo_root).as_posix()}")
    print(f"capture_id: {capture_id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
