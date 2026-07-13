"""Run a deliberately tiny, real-order forward test of an ensemble signal.

This program loads the project .env internally, without printing or logging
credentials. It uses only these names:
  KALSHI_API_KEY
  KALSHI_API_SECRET_PATH

The submit action is intentionally constrained to one post-only, one-contract
YES bid, with a notional of at most $0.99 and a maximum 15-minute resting time.
It is an execution and forward-PnL measurement tool, not a deployment engine.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import requests
from cryptography.hazmat.backends import default_backend
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding
from dotenv import load_dotenv


ROOT = Path(__file__).resolve().parents[2]
API_BASE = "https://api.elections.kalshi.com/trade-api/v2"
ORDER_PATH = "/portfolio/events/orders"
LOG_DIR = ROOT / "data" / "live_ensemble_verification"
LOG_PATH = LOG_DIR / "orders.jsonl"
SIGNAL_PATH = ROOT / "reports" / "research" / "ev_signal_generator" / "signal_ev_latest.json"

MAX_CONTRACTS = 1
MAX_PRICE = 0.99
REST_MINUTES = 15
MAX_SIGNAL_AGE_MINUTES = 120


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def load_credentials():
    """Load the two allowed credentials without printing or logging either."""
    load_dotenv(ROOT / ".env", override=False)
    api_key = os.environ.get("KALSHI_API_KEY", "").strip()
    key_path_text = os.environ.get("KALSHI_API_SECRET_PATH", "").strip()
    if not api_key or not key_path_text:
        raise RuntimeError(
            "Missing KALSHI_API_KEY or KALSHI_API_SECRET_PATH after loading the project .env."
        )
    key_path = Path(key_path_text).expanduser()
    if not key_path.is_file():
        raise RuntimeError("KALSHI_API_SECRET_PATH does not point to a readable private-key file.")
    with key_path.open("rb") as handle:
        private_key = serialization.load_pem_private_key(
            handle.read(), password=None, backend=default_backend()
        )
    return api_key, private_key


def signature(private_key, timestamp: str, method: str, path: str) -> str:
    signed_path = urlparse(API_BASE + path).path
    message = f"{timestamp}{method.upper()}{signed_path}".encode("utf-8")
    value = private_key.sign(
        message,
        padding.PSS(
            mgf=padding.MGF1(hashes.SHA256()), salt_length=padding.PSS.DIGEST_LENGTH
        ),
        hashes.SHA256(),
    )
    return base64.b64encode(value).decode("utf-8")


def authenticated_request(method: str, path: str, payload: dict | None = None) -> requests.Response:
    api_key, private_key = load_credentials()
    timestamp = str(int(time.time() * 1000))
    headers = {
        "KALSHI-ACCESS-KEY": api_key,
        "KALSHI-ACCESS-SIGNATURE": signature(private_key, timestamp, method, path),
        "KALSHI-ACCESS-TIMESTAMP": timestamp,
        "Content-Type": "application/json",
    }
    return requests.request(method, API_BASE + path, headers=headers, json=payload, timeout=20)


def public_market(ticker: str) -> dict:
    response = requests.get(f"{API_BASE}/markets/{ticker}", timeout=20)
    response.raise_for_status()
    market = response.json().get("market", response.json())
    if not isinstance(market, dict):
        raise RuntimeError("Kalshi market response was not an object.")
    return market


def dollars(value) -> float:
    if value is None or value == "":
        return 0.0
    return float(value)


def market_yes_quotes(market: dict) -> tuple[float, float]:
    bid = dollars(market.get("yes_bid_dollars", market.get("yes_bid")))
    ask = dollars(market.get("yes_ask_dollars", market.get("yes_ask")))
    if not (0.0 <= bid <= 1.0 and 0.0 < ask <= 1.0 and bid < ask):
        raise RuntimeError(f"Invalid or non-tradable YES quote: bid={bid}, ask={ask}")
    return bid, ask


def read_signal(path: Path) -> dict:
    signal_doc = json.loads(path.read_text(encoding="utf-8"))
    generated = datetime.fromisoformat(signal_doc["generated_at"].replace("Z", "+00:00"))
    age = (now_utc() - generated.astimezone(timezone.utc)).total_seconds() / 60
    if age < -5 or age > MAX_SIGNAL_AGE_MINUTES:
        raise RuntimeError(f"Signal is stale ({age:.1f} minutes old); generate a fresh ensemble signal first.")
    signals = signal_doc.get("signals", [])
    if not signals:
        raise RuntimeError("Fresh signal document contains no actionable ensemble signals.")
    signal = signals[0]
    if signal.get("direction") != "buy_yes":
        raise RuntimeError("This verifier only permits a positive-EV buy-YES signal.")
    if not signal.get("bracket_ticker"):
        raise RuntimeError("Signal is missing bracket_ticker.")
    return signal


def append_log(record: dict) -> None:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    if LOG_PATH.exists():
        sanitized_lines = []
        for line in LOG_PATH.read_text(encoding="utf-8").splitlines():
            prior = json.loads(line)
            if isinstance(prior.get("kalshi_order"), dict):
                prior["kalshi_order"] = sanitized_order(prior["kalshi_order"])
            sanitized_lines.append(json.dumps(prior, sort_keys=True))
        LOG_PATH.write_text("\n".join(sanitized_lines) + "\n", encoding="utf-8")
    with LOG_PATH.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, sort_keys=True) + "\n")


def sanitized_order(order: dict) -> dict:
    """Keep exchange execution fields while excluding account identifiers."""
    return {key: value for key, value in order.items() if key not in {"user_id", "user"}}


def submitted_today() -> bool:
    if not LOG_PATH.exists():
        return False
    today = now_utc().date().isoformat()
    for line in LOG_PATH.read_text(encoding="utf-8").splitlines():
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            continue
        if record.get("record_type") == "submission" and record.get("submitted_at_utc", "").startswith(today):
            return True
    return False


def submit_one(signal_path: Path) -> None:
    if submitted_today():
        raise RuntimeError("A live verifier order was already submitted today; refusing another.")
    signal = read_signal(signal_path)
    ticker = signal["bracket_ticker"]
    market = public_market(ticker)
    bid, ask = market_yes_quotes(market)
    signal_limit = dollars(signal.get("limit_price"))

    # At least one tick below the current ask, with post_only enforced by Kalshi.
    price = round(min(signal_limit, ask - 0.01, MAX_PRICE), 2)
    if price < 0.01:
        raise RuntimeError("No passive one-cent price is available for this signal.")
    if price >= ask:
        raise RuntimeError("Refusing a crossing order; price must be below best ask.")

    client_order_id = str(uuid.uuid4())
    expiry = int(time.time()) + REST_MINUTES * 60
    payload = {
        "ticker": ticker,
        "client_order_id": client_order_id,
        "side": "bid",
        "count": "1.00",
        "price": f"{price:.4f}",
        "time_in_force": "good_till_canceled",
        "expiration_time": expiry,
        "self_trade_prevention_type": "taker_at_cross",
        "post_only": True,
        "cancel_order_on_pause": True,
        "reduce_only": False,
        "subaccount": 0,
        "exchange_index": 0,
    }
    response = authenticated_request("POST", ORDER_PATH, payload)
    if response.status_code != 201:
        raise RuntimeError(f"Order rejected ({response.status_code}): {response.text[:500]}")
    order = sanitized_order(response.json())
    append_log(
        {
            "record_type": "submission",
            "submitted_at_utc": now_utc().isoformat(),
            "pipeline": "section_c_ev_pipeline",
            "signal": signal,
            "market_quote_at_submit": {"yes_bid": bid, "yes_ask": ask},
            "order_payload": payload,
            "kalshi_order": order,
        }
    )
    print(json.dumps({"submitted": True, "ticker": ticker, "price": price, "order": order}, indent=2))


def poll_orders() -> None:
    if not LOG_PATH.exists():
        raise RuntimeError("No verifier order log exists.")
    submissions = []
    for line in LOG_PATH.read_text(encoding="utf-8").splitlines():
        record = json.loads(line)
        if record.get("record_type") == "submission":
            submissions.append(record)
    if not submissions:
        raise RuntimeError("No verifier submissions found.")

    for record in submissions:
        order_id = record.get("kalshi_order", {}).get("order_id")
        if not order_id:
            continue
        response = authenticated_request("GET", f"/portfolio/orders/{order_id}")
        if response.status_code != 200:
            print(json.dumps({"order_id": order_id, "status_code": response.status_code, "body": response.text[:300]}))
            continue
        order = sanitized_order(response.json().get("order", response.json()))
        append_log(
            {
                "record_type": "poll",
                "polled_at_utc": now_utc().isoformat(),
                "order_id": order_id,
                "kalshi_order": order,
            }
        )
        print(json.dumps({"order": order}, indent=2))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    command = parser.add_mutually_exclusive_group(required=True)
    command.add_argument("--submit-one", action="store_true", help="Submit exactly one bounded live maker order.")
    command.add_argument("--poll", action="store_true", help="Record authenticated status for submitted verifier orders.")
    parser.add_argument("--signal", type=Path, default=SIGNAL_PATH, help="Fresh signal JSON generated by ev_signal_generator.py")
    args = parser.parse_args()
    if args.submit_one:
        submit_one(args.signal)
    else:
        poll_orders()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
