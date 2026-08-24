"""Component 4 core: KLAX daily-high Kalshi contract/quote evaluator V4.

A pure, stdlib-only evaluator core for Component 4 V4. It independently and
deterministically:

* Derives the contractual clock per KLAX event day (23:59 America/New_York on
  the event date, per the captured ``early_close_condition``) and uses the
  Component 3 ``decision_time_utc`` from the input contract as the requested
  weather decision time.
* Maps real Kalshi KXHIGHLAX markets from captured market-record fields with
  cross-validated event/date/station mapping (event object, event_ticker,
  market event_ticker, early_close_condition date, title/rules date, and the
  KLAX/LAX NWS settlement description) and exact inclusive/exclusive bracket
  semantics from ``strike_type``/``floor_strike``/``cap_strike``, consistent
  with title/yes_sub_title/no_sub_title/rules_primary. Tick parsing alone is
  insufficient and disagreements fail closed.
* Separates mapping status from settlement lineage: open/active contracts are
  map-able for live operation; finalized/settled are valid historical states.
* Converts the one-degree daily-max Integer distribution into each contract's
  YES probability using exact inclusive/exclusive bounds, verifying the mapped
  markets partition the outcome space, and enforcing the distribution input
  contract (finite, [0,1], sum == 1 within the pinned tolerance).
* Selects the first complete, conflict-free BBO with event time in
  [decision, decision+1800]. Quote event time is the candle ``end_period_ts``
  (``quote_event_time_utc``); archive retrieval time is ``archive_retrieved_at_utc``
  and is distinguished from it. Never uses price.close or midpoint as an
  executable ask.
* Prices exact YES/NO taker sides with a pinned fee schedule, preserving
  executable price, exchange fee, cent-rounded cash entry cost, and any
  rounding component separately; net EV subtracts the actual cash entry cost.
* Emits the canonical candidate row per (decision, contract) with
  ``trade_action=NO_TRADE_MODEL_NO_GO`` (the Component 3 model is NO-GO and is
  never promoted), diagnostics ``diagnostic_best_side`` / ``diagnostic_net_ev``,
  mapping/quote lineage, and fail-closed exclusion codes. No PnL field.

The module is pure (no I/O, no network, no weather training) and lock-verifiable
by canonical SHA-256 at runtime.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import dataclass
from datetime import datetime, time as wall_time, timezone
from typing import Any, Iterable
from zoneinfo import ZoneInfo

# --------------------------------------------------------------------------- #
# Canonical JSON + hashing (repository content-addressing convention)
# --------------------------------------------------------------------------- #


def canonical_json_bytes(value: Any) -> bytes:
    """Serialize JSON with stable key ordering and no insignificant spaces."""
    return json.dumps(
        value,
        ensure_ascii=True,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")


def object_sha256(value: Any) -> str:
    """Canonical SHA-256 of a JSON-serializable value."""
    return hashlib.sha256(canonical_json_bytes(value)).hexdigest()


def file_sha256(path: Any) -> str:
    """SHA-256 of the exact file bytes on disk."""
    digest = hashlib.sha256()
    with open(path, "rb") as handle:  # noqa: PTH123 - portable stdlib
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def normalized_file_sha256(path: Any) -> str:
    """SHA-256 of a UTF-8 file with CRLF normalized to LF."""
    with open(path, "r", encoding="utf-8") as handle:  # noqa: PTH123
        content = handle.read().replace("\r\n", "\n")
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


# --------------------------------------------------------------------------- #
# Contractual clock (11:59 PM ET = 23:59 America/New_York)
# --------------------------------------------------------------------------- #

CONTRACTUAL_LTT_TZ = "America/New_York"
CONTRACTUAL_LTT_TEXT = "23:59:00"
SIGNAL_OFFSET_SECONDS = -86400

_EARLY_CLOSE_RX = re.compile(
    r"Last\s+Trading\s+Time\s+will\s+be\s+(\d{1,2}:\d{2})\s*(AM|PM)\s*ET\s+on\s+"
    r"([A-Z][a-z]+)\s+(\d{1,2}),\s+(\d{4})",
    re.IGNORECASE,
)
_MONTHS = {
    "january": 1, "february": 2, "march": 3, "april": 4,
    "may": 5, "june": 6, "july": 7, "august": 8,
    "september": 9, "october": 10, "november": 11, "december": 12,
}


def parse_early_close_condition(early_close_condition: Any) -> dict[str, Any]:
    """Extract the LTT clock text/date from a captured contract string."""
    text = str(early_close_condition or "")
    match = _EARLY_CLOSE_RX.search(text)
    if not match:
        return {"ok": False, "error": "no_11:59_PM_ET_ltt_found", "ltt_date_iso": ""}
    hour_s = int(match.group(1).split(":")[0])
    minute_s = int(match.group(1).split(":")[1])
    meridiem = match.group(2).upper()
    month_name = match.group(3).strip().lower()
    day = int(match.group(4))
    year = int(match.group(5))
    if meridiem == "PM" and hour_s != 12:
        hour_s += 12
    elif meridiem == "AM" and hour_s == 12:
        hour_s = 0
    month = _MONTHS.get(month_name)
    if month is None:
        return {"ok": False, "error": f"unknown_ltt_month:{month_name}", "ltt_date_iso": ""}
    try:
        ltt_date = date_from_ymd(year, month, day)
    except ValueError as exc:  # noqa: PERF203
        return {"ok": False, "error": f"invalid_ltt_date:{exc}", "ltt_date_iso": ""}
    clock = f"{hour_s:02d}:{minute_s:02d}"
    return {
        "ok": True,
        "ltt_clock_et": clock,
        "ltt_date_iso": ltt_date.isoformat(),
        "error": "",
    }


def date_from_ymd(year: int, month: int, day: int):
    """Import guard-local date factory (keeps ``date`` import local is fine)."""
    from datetime import date as _date

    return _date(year, month, day)


@dataclass(frozen=True)
class ContractualTimes:
    """The contractual clock for one KLAX event day."""

    event_day: str
    timezone_name: str
    contractual_ltt_local_iso: str
    contractual_ltt_utc_iso: str
    ltt_clock_et: str
    early_close_ltt_date_iso: str
    early_close_clock_verified: bool


def exact_epoch_seconds(value: datetime) -> int:
    """Require a datetime to lie on an exact one-second boundary."""
    timestamp = value.timestamp()
    if not timestamp.is_integer():
        raise ValueError("timestamp is not on an exact one-second boundary")
    return int(timestamp)


def iso_utc_to_epoch_seconds(iso: str) -> int:
    """Parse an ``...Z`` / offset ISO timestamp to an exact epoch second."""
    normalized = iso.replace("Z", "+00:00") if iso.endswith("Z") else iso
    return exact_epoch_seconds(datetime.fromisoformat(normalized))


def contractual_times(
    event_day: str,
    early_close_condition: Any = None,
    *,
    timezone_name: str = CONTRACTUAL_LTT_TZ,
    ltt_text: str = CONTRACTUAL_LTT_TEXT,
) -> ContractualTimes:
    """Derive the contractual clock for one KLAX event day."""
    from datetime import date as _date

    target = _date.fromisoformat(event_day)
    parsed_time = wall_time.fromisoformat(ltt_text)
    local_ltt = datetime.combine(target, parsed_time, tzinfo=ZoneInfo(timezone_name))
    ltt_utc = local_ltt.astimezone(timezone.utc)
    parsed = (
        parse_early_close_condition(early_close_condition)
        if early_close_condition is not None
        else {"ok": False, "ltt_clock_et": ltt_text, "ltt_date_iso": event_day}
    )
    ec_ltt_date = parsed.get("ltt_date_iso") or event_day
    parsed_clock_ok = bool(parsed.get("ok")) and parsed.get("ltt_clock_et") == "23:59"
    verified = parsed_clock_ok and ec_ltt_date == event_day
    clock_et = parsed.get("ltt_clock_et") or ltt_text
    return ContractualTimes(
        event_day=event_day,
        timezone_name=timezone_name,
        contractual_ltt_local_iso=local_ltt.isoformat(),
        contractual_ltt_utc_iso=ltt_utc.isoformat(),
        ltt_clock_et=clock_et,
        early_close_ltt_date_iso=ec_ltt_date,
        early_close_clock_verified=verified,
    )


# --------------------------------------------------------------------------- #
# Numeric / quote helpers (fail closed)
# --------------------------------------------------------------------------- #


def numeric(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _dollar_field(component: Any, field: str) -> float | None:
    """Read a Kalshi dollar or cent quote value from a component dict."""
    if not isinstance(component, dict):
        return None
    dollars = component.get(f"{field}_dollars")
    if dollars is not None:
        try:
            return float(dollars)
        except (TypeError, ValueError):
            return None
    value = component.get(field)
    if value is None:
        return None
    try:
        numeric_value = float(value)
    except (TypeError, ValueError):
        return None
    return numeric_value / 100.0 if numeric_value > 1.0 else numeric_value


def candle_bbo(candle: dict[str, Any]) -> tuple[float, float] | None:
    """Return ``(yes_bid, yes_ask)`` for a complete BBO candle, else ``None``.

    A complete BBO requires numeric YES bid and YES ask with
    ``0 <= bid <= ask <= 1``. The executable sides are the ``yes_bid``/``yes_ask``
    candle series only (``close_dollars`` or ``close``); the ``price`` series is
    last-trade and is NOT an executable quote.
    """
    if not isinstance(candle, dict):
        return None
    bid = _dollar_field(candle.get("yes_bid"), "close")
    ask = _dollar_field(candle.get("yes_ask"), "close")
    if bid is None or ask is None:
        return None
    if not (0.0 <= bid <= ask <= 1.0):
        return None
    return bid, ask


def candle_end_period_ts(candle: dict[str, Any]) -> int | None:
    try:
        return int(candle["end_period_ts"])
    except (KeyError, TypeError, ValueError):
        return None


# --------------------------------------------------------------------------- #
# Event-date and bracket mapping (real captured fields only)
# --------------------------------------------------------------------------- #

_EVENT_DATE_SUFFIX = re.compile(r"(?:^|-)(\d{2}[A-Z]{3}\d{2})$")


def event_date_from_ticker(event_ticker: str) -> str:
    """Extract the conventional YYMONDD Kalshi suffix as an ISO date."""
    match = _EVENT_DATE_SUFFIX.search((event_ticker or "").upper())
    if not match:
        return ""
    try:
        return datetime.strptime(match.group(1), "%y%b%d").date().isoformat()  # noqa: DTZ007
    except ValueError:
        return ""


_DIGIT_DATE = re.compile(r"([A-Z][a-z]{2,8})\s+(\d{1,2}),\s+(\d{4})")


def parse_event_dates_from_text(text: Any) -> set[str]:
    """Extract candidate 'Month D, YYYY' dates from free text (fail-closed)."""
    out: set[str] = set()
    for m in _DIGIT_DATE.finditer(str(text or "")):
        month_name = m.group(1).lower()
        day = int(m.group(2))
        year = int(m.group(3))
        month = _MONTHS.get(month_name)
        if month is None:
            continue
        try:
            d = date_from_ymd(year, month, day)
        except ValueError:
            continue
        out.add(d.isoformat())
    return out


def is_klax_event(event: dict[str, Any], market: dict[str, Any] | None = None) -> bool:
    """Cross-validate that an event is a KLAX (Los Angeles Airport) daily high."""
    series = str(event.get("series_ticker") or "").upper()
    if series and series != "KXHIGHLAX":
        return False
    blob = " ".join(
        [
            str(event.get("title") or ""),
            str(event.get("sub_title") or ""),
            *[str(s.get("name") or "") + " " + str(s.get("url") or "") for s in (event.get("settlement_sources") or [])],
        ]
    ).lower()
    la_ok = any(tok in blob for tok in (" los angeles", " la ", "lax", "los angeles airport", "issuedby=lax"))
    if "kax" in blob and "klax" != series:
        return False
    return la_ok or series == "KXHIGHLAX"


def is_klax_market(market: dict[str, Any], event: dict[str, Any] | None = None) -> bool:
    """Cross-validate a market record belongs to the KLAX daily-high series."""
    e_ticker = str(market.get("event_ticker") or "").upper()
    if not e_ticker.startswith("KXHIGHLAX-"):
        return False
    if event is not None:
        if str(event.get("event_ticker") or "").upper() != e_ticker:
            return False
    return True


def cross_validated_event_date(event: dict[str, Any], market: dict[str, Any]) -> str | None:
    """Return the cross-validated event date, or None on any disagreement.

    Sources: event.event_ticker suffix, event.title date, event.sub_title date,
    market.event_ticker suffix, market early_close_condition date, market
    title/rules date. Ticker parsing alone is insufficient; every available
    source must agree or the mapping fails closed.
    """
    candidates: set[str] = set()
    ev_tick = str(event.get("event_ticker") or "")
    mk_tick = str(market.get("event_ticker") or "")
    for tick in (ev_tick, mk_tick):
        d = event_date_from_ticker(tick)
        if d:
            candidates.add(d)
    for text in (
        event.get("title"),
        event.get("sub_title"),
        market.get("title"),
        market.get("rules_primary"),
        market.get("rules_secondary"),
        market.get("early_close_condition"),
    ):
        for d in parse_event_dates_from_text(text):
            candidates.add(d)
    if not candidates:
        return None
    # All non-empty cross-validation sources must agree.
    if len(candidates) != 1:
        return None
    return next(iter(candidates))


def cross_validated_ltt_date(market: dict[str, Any]) -> str | None:
    """Cross-validate the early_close_condition date matches title/rules text."""
    ec = market.get("early_close_condition")
    if ec:
        parsed = parse_early_close_condition(ec)
        if parsed.get("ok"):
            return parsed["ltt_date_iso"]
    coll = parse_event_dates_from_text(
        str(market.get("title") or "") + " " + str(market.get("rules_primary") or "")
    )
    return next(iter(coll), None) if len(coll) == 1 else None


@dataclass(frozen=True)
class BracketSpec:
    """A normalized bracket / strike definition for a Kalshi contract."""

    ticker: str
    event_ticker: str
    strike_type: str
    floor_strike: float | None
    cap_strike: float | None
    title: str = ""
    yes_sub_title: str = ""
    no_sub_title: str = ""
    rules_primary: str = ""

    def contracts_yes(self, temperature: float) -> bool:
        """Exact inclusive/exclusive settlement: does an integer temp resolve YES?"""
        strike = (self.strike_type or "").lower()
        if strike == "between":
            if self.floor_strike is None or self.cap_strike is None:
                raise ValueError(f"between bracket {self.ticker!r} requires floor and cap")
            return self.floor_strike <= temperature <= self.cap_strike
        if strike in {"greater", "floor"}:
            if self.floor_strike is None:
                raise ValueError(f"greater bracket {self.ticker!r} requires a floor")
            return temperature > self.floor_strike
        if strike in {"less", "cap"}:
            if self.cap_strike is None:
                raise ValueError(f"less bracket {self.ticker!r} requires a cap")
            return temperature < self.cap_strike
        if strike == "range":
            if self.floor_strike is None:
                raise ValueError(f"range bracket {self.ticker!r} requires a floor")
            return temperature >= self.floor_strike
        raise ValueError(f"unsupported strike_type {strike!r}")

    def yes_condition_text(self) -> str:
        s = self.strike_type.lower()
        if s == "between":
            return f"YES iff {self.floor_strike:g} <= T <= {self.cap_strike:g}"
        if s in {"greater", "floor"}:
            return f"YES iff T > {self.floor_strike:g}  (integer T >= {self.floor_strike + 1:g})"
        if s in {"less", "cap"}:
            return f"YES iff T < {self.cap_strike:g}  (integer T <= {self.cap_strike - 1:g})"
        if s == "range":
            return f"YES iff T >= {self.floor_strike:g}"
        return f"strike_type={self.strike_type}"


def bracket_spec(market: dict[str, Any]) -> BracketSpec:
    """Build a normalized bracket spec from a real Kalshi market record.

    Fails closed if the required strike bounds for the strike_type are absent
    or non-numeric (a between contract needs floor+cap, greater/floor/range
    need floor, less/cap need cap). Never guesses a bracket from the ticker.
    """
    ticker = str(market.get("ticker") or market.get("market_ticker") or "")
    event_ticker = str(market.get("event_ticker") or "")
    strike_type = str(market.get("strike_type") or "").lower()
    if strike_type not in {"between", "greater", "less", "floor", "cap", "range"}:
        raise ValueError(f"unsupported strike_type {strike_type!r} for {ticker!r}")
    floor_strike = numeric(market.get("floor_strike"))
    cap_strike = numeric(market.get("cap_strike"))
    if strike_type == "between" and (floor_strike is None or cap_strike is None):
        raise ValueError(f"between bracket {ticker!r} requires numeric floor_strike and cap_strike")
    if strike_type in {"greater", "floor", "range"} and floor_strike is None:
        raise ValueError(f"{strike_type} bracket {ticker!r} requires a numeric floor_strike")
    if strike_type in {"less", "cap"} and cap_strike is None:
        raise ValueError(f"{strike_type} bracket {ticker!r} requires a numeric cap_strike")
    return BracketSpec(
        ticker=ticker,
        event_ticker=event_ticker,
        strike_type=strike_type,
        floor_strike=floor_strike,
        cap_strike=cap_strike,
        title=str(market.get("title") or ""),
        yes_sub_title=str(market.get("yes_sub_title") or market.get("sub_title") or ""),
        no_sub_title=str(market.get("no_sub_title") or ""),
        rules_primary=str(market.get("rules_primary") or ""),
    )


def bracket_consistent_with_text(spec: BracketSpec) -> bool:
    """Fail-closed: bracket fields must be consistent with title/sub titles/rule text.

    Returns True when the text agrees with the bracket bounds, False on any
    detected disagreement. This is a conservative, documented check: if the text
    is unparseable it returns True (no evidence of disagreement) BUT the caller
    must ensure required fields exist and the ladder partitions the space.
    """
    s = spec.strike_type.lower()
    text_blob = f"{spec.title} {spec.yes_sub_title} {spec.no_sub_title} {spec.rules_primary}".lower()
    if s == "between" and spec.floor_strike is not None and spec.cap_strike is not None:
        lo = spec.floor_strike
        hi = spec.cap_strike
        # Expect "between lo-hi" or "... lo° to hi°" style text.
        if f"{lo:g}{hi:g}" in text_blob.replace(" ", "").replace("°", "").replace("–", "-").replace("—", "-"):
            return True
        if f"{lo:g}" in text_blob and f"{hi:g}" in text_blob:
            return True
        return False
    return True


def is_map_status(status: Any) -> bool:
    """Statuses that are map-able for live/historical operation."""
    return str(status or "").strip().lower() in {"open", "active", "finalized", "settled"}


def settlement_lineage_available(market: dict[str, Any]) -> bool:
    """True only when a terminal result/expiration_value is captured."""
    status = str(market.get("status") or "").strip().lower()
    if status not in {"finalized", "settled"}:
        return False
    has_result = (market.get("result") or "") != ""
    has_exp_val = (market.get("expiration_value") or "") != ""
    return has_result or has_exp_val


ACC_STATUSES_TERMINAL = frozenset({"finalized", "settled"})


# --------------------------------------------------------------------------- #
# Distribution input contract + per-contract YES probability
# --------------------------------------------------------------------------- #

DIST_LOWER = 40
DIST_UPPER = 109
TAIL_BELOW = "prob_bracket_lt40"
TAIL_ABOVE = "prob_bracket_ge110"


def check_prediction_distribution(pred: dict[str, Any], tolerance: float = 1e-4) -> dict[str, Any]:
    """Enforce the complete distribution input contract for one prediction row.

    Returns a summary dict. Raises ValueError (fail closed) on:
      - missing bracket column
      - non-finite probability
      - probability outside [0,1]
      - independent mass sum != 1 within ``tolerance``
      - bracket_probs_sum columns disagrees from independent sum beyond tolerance
    """
    buckets: list[float] = []
    for k in range(DIST_LOWER, DIST_UPPER + 1):
        label = f"prob_bracket_eq{k}"
        if label not in pred:
            raise ValueError(f"missing bracket column {label}")
        v = numeric(pred[label])
        if v is None or not math.isfinite(v):
            raise ValueError(f"nonfinite prob {label}")
        if not (0.0 <= v <= 1.0):
            raise ValueError(f"prob out of range {label}={v}")
        buckets.append(v)
    for tail in (TAIL_BELOW, TAIL_ABOVE):
        if tail not in pred:
            raise ValueError(f"missing bracket column {tail}")
        v = numeric(pred[tail])
        if v is None or not math.isfinite(v):
            raise ValueError(f"nonfinite prob {tail}")
        if not (0.0 <= v <= 1.0):
            raise ValueError(f"prob out of range {tail}={v}")
    independent_sum = sum(buckets) + float(pred[TAIL_BELOW]) + float(pred[TAIL_ABOVE])
    if abs(independent_sum - 1.0) > tolerance:
        raise ValueError(f"distribution mass sum {independent_sum:.9f} != 1 within {tolerance}")
    cm = pred.get("bracket_probs_sum")
    if cm is not None:
        cm_val = numeric(cm)
        if cm_val is None or not math.isfinite(cm_val):
            raise ValueError("bracket_probs_sum nonfinite")
        if abs(cm_val - 1.0) > tolerance:
            raise ValueError(f"bracket_probs_sum {cm_val} != 1 within {tolerance}")
        if abs(cm_val - independent_sum) > tolerance:
            raise ValueError(
                f"bracket_probs_sum {cm_val} disagrees with independent sum {independent_sum:.9f}"
            )
    return {"independent_sum": independent_sum, "buckets": buckets}


def bucket_pmf(pred: dict[str, Any]) -> dict[int, float]:
    out: dict[int, float] = {}
    for k in range(DIST_LOWER, DIST_UPPER + 1):
        out[k] = float(pred[f"prob_bracket_eq{k}"])
    return out


def contract_yes_probability(
    spec: BracketSpec,
    pred: dict[str, Any],
    tolerance: float = 1e-9,
) -> float:
    """YES probability for a contract under exact bounded integer semantics."""
    buckets = bucket_pmf(pred)
    below = float(pred[TAIL_BELOW])
    above = float(pred[TAIL_ABOVE])
    total = 0.0
    strike = (spec.strike_type or "").lower()
    if strike == "between":
        lo = int(math.floor(spec.floor_strike)) if spec.floor_strike is not None else None
        hi = int(math.ceil(spec.cap_strike)) if spec.cap_strike is not None else None
        for k, p in buckets.items():
            if lo is not None and k < lo:
                continue
            if hi is not None and k > hi:
                continue
            total += p
    elif strike in {"greater", "floor"}:
        floor = spec.floor_strike if spec.floor_strike is not None else -(10**9)
        lo = int(math.ceil(floor + 1.0))
        for k, p in buckets.items():
            if k >= lo:
                total += p
        total += above
    elif strike in {"less", "cap"}:
        cap = spec.cap_strike if spec.cap_strike is not None else 10**9
        hi = int(math.ceil(cap - 1.0))
        for k, p in buckets.items():
            if k <= hi:
                total += p
        total += below
    elif strike == "range":
        floor = spec.floor_strike if spec.floor_strike is not None else -(10**9)
        lo = int(math.ceil(floor))
        for k, p in buckets.items():
            if k >= lo:
                total += p
        total += above
    else:
        raise ValueError(f"unsupported strike_type {strike!r}")
    if not (0.0 - tolerance <= total <= 1.0 + tolerance) or not math.isfinite(total):
        raise ValueError(f"contract_yes_probability out of range: {total!r} for {spec.ticker!r}")
    return min(1.0, max(0.0, total))


def partition_mapped_probabilities(counts: Iterable[float], tolerance: float = 1e-9) -> tuple[bool, float]:
    """Verify mapped market YES probabilities sum (partition) to 1 within tol."""
    total = sum(counts)
    ok = abs(total - 1.0) <= tolerance
    return ok, total


# --------------------------------------------------------------------------- #
# Causal delayed executable quote selection
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class SelectedQuote:
    """A causally selected executable quote for one decision/contract."""

    selected_quote_ts: int
    delay_seconds: int
    yes_bid: float
    yes_ask: float

    @property
    def mid(self) -> float:
        return round((self.yes_bid + self.yes_ask) / 2.0, 10)


@dataclass(frozen=True)
class QuoteSelectionOutcome:
    """The deterministic result of selecting an executable quote."""

    quote: SelectedQuote | None
    exclusion_code: str | None
    detail: str = ""
    quote_event_time_iso: str | None = None


def select_executable_quote(
    candles: list[dict[str, Any]],
    decision_ts: int,
    min_delay: int,
    max_delay: int,
) -> QuoteSelectionOutcome:
    """Select the first conflict-free complete BBO with event time in
    ``[decision+min_delay, decision+max_delay]`` (inclusive)."""
    low = decision_ts + min_delay
    high = decision_ts + max_delay
    # Build index of end_period_ts -> list of candle hashes to detect conflicts.
    ts_to_candles: dict[int, list[dict[str, Any]]] = {}
    for candle in candles:
        if not isinstance(candle, dict):
            continue
        end_ts = candle_end_period_ts(candle)
        if end_ts is None:
            continue
        ts_to_candles.setdefault(end_ts, []).append(candle)
    best_ts: int | None = None
    best_bbo: tuple[float, float] | None = None
    for end_ts in sorted(ts_to_candles):
        if end_ts < low or end_ts > high:
            continue
        bbo, conflicted = _bbo_at_ts(ts_to_candles[end_ts])
        if bbo is not None and not conflicted:
            best_ts = end_ts
            best_bbo = bbo
            break
    if best_ts is None:
        return _classify_no_quote(candles, decision_ts, low, high)
    bid, ask = best_bbo
    return QuoteSelectionOutcome(
        quote=SelectedQuote(
            selected_quote_ts=best_ts,
            delay_seconds=best_ts - decision_ts,
            yes_bid=bid,
            yes_ask=ask,
        ),
        exclusion_code=None,
        detail="",
        quote_event_time_iso=datetime.fromtimestamp(best_ts, tz=timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        ),
    )


def _bbo_at_ts(candles: list[dict[str, Any]]) -> tuple[tuple[float, float] | None, bool]:
    """Return (bbo, conflicted) for candles sharing one end_period_ts."""
    seen: set[str] = set()
    bbo: tuple[float, float] | None = None
    for candle in candles:
        candidate = candle_bbo(candle)
        if candidate is None:
            continue
        h = object_sha256(candle)
        if h in seen:
            continue
        seen.add(h)
        if bbo is not None and bbo != candidate:
            return None, True
        bbo = candidate
    return bbo, False


def _classify_no_quote(
    candles: list[dict[str, Any]], decision_ts: int, low: int, high: int
) -> QuoteSelectionOutcome:
    end_ts = [t for c in candles if (t := candle_end_period_ts(c)) is not None]
    if not end_ts:
        return QuoteSelectionOutcome(None, "missing_quote_source", "tape_has_no_candles")
    lo = min(end_ts)
    hi = max(end_ts)
    if hi < low:
        return QuoteSelectionOutcome(
            None, "pre_decision_stale_candle",
            f"all_candles_below_window:max_ts={hi};window_low={low}",
        )
    if lo > high:
        return QuoteSelectionOutcome(
            None, "post_window_candle",
            f"all_candles_above_window:min_ts={lo};window_high={high}",
        )
    # Check whether any candle in-window has a conflicting duplicate or incomplete BBO
    in_window = [ts for ts in end_ts if low <= ts <= high]
    for ts in in_window:
        same = [c for c in candles if candle_end_period_ts(c) == ts]
        bbo, conflicted = _bbo_at_ts(same)
        if conflicted:
            return QuoteSelectionOutcome(None, "conflicting_duplicate_candle", f"ts={ts}")
        if bbo is None:
            return QuoteSelectionOutcome(None, "incomplete_bbq", f"ts={ts}")
    return QuoteSelectionOutcome(
        None, "no_executable_quote_in_window",
        f"window={low}..{high};no_complete_nonconflicting_bbo",
    )


# --------------------------------------------------------------------------- #
# Side-aware executable prices, fees, cash cost, EV
# --------------------------------------------------------------------------- #


def marketable_yes_price(quote: SelectedQuote) -> float:
    return quote.yes_ask


def marketable_no_price(quote: SelectedQuote) -> float:
    return round(1.0 - quote.yes_bid, 10)


def math_ceil_to(value: float, decimals: int) -> float:
    scale = 10**decimals
    return math.ceil(value * scale - 1e-12) / scale


def exchange_fee(price: float, fee_rate: float) -> float:
    """exchange_fee = ceil_centicent(fee_rate * price * (1 - price))."""
    if not (0.0 <= price <= 1.0):
        raise ValueError("contract price must be within [0, 1]")
    raw_fee = fee_rate * price * (1.0 - price)
    return math_ceil_to(raw_fee, 4)


@dataclass(frozen=True)
class CashFlow:
    """Preserve the exact one-contract cash-flow decomposition for one side."""

    side: str
    executable_price: float
    exchange_fee: float
    cash_entry_cost: float
    rounding_component: float
    maker_passive_price: float | None = None
    maker_note: str = ""

    @property
    def unrounded_price_plus_fee(self) -> float:
        return self.executable_price + self.exchange_fee


def executable_side(
    quote: SelectedQuote,
    side: str,
    fee_rate: float,
    maker_passive_price: float | None = None,
) -> CashFlow:
    """Exact YES/NO taker cash-flow decomposition from the selected quote.

    YES taker pays the executable ask; NO taker pays (1 - executable YES bid).
    The one-contract cash-flow convention: exchange_fee is the centicent fee
    (ceil to 4 decimals of 0.07*price*(1-price)); cash_entry_cost is the
    cent-rounded entry cost (ceil to 2 decimals of price+fee) = the actual cash
    the taker commits. ``rounding_component`` = cash_entry_cost - (price + fee).
    ``maker_passive_price`` is a diagnostic, never assumed to fill.
    """
    normalized = side.lower()
    if normalized == "yes":
        executable_price = marketable_yes_price(quote)
    elif normalized == "no":
        executable_price = marketable_no_price(quote)
    else:
        raise ValueError(f"unsupported side {side!r}")
    if not (0.0 <= executable_price <= 1.0):
        raise ValueError("executable price outside [0, 1]")
    fee = exchange_fee(executable_price, fee_rate)
    cash_entry = math_ceil_to(executable_price + fee, 2)
    rounding = round(cash_entry - (executable_price + fee), 10)
    maker_note = (
        "maker_passive_diagnostic_only;not_assumed_to_fill"
        if maker_passive_price is not None
        else "no_maker_quote"
    )
    return CashFlow(
        side=normalized,
        executable_price=executable_price,
        exchange_fee=fee,
        cash_entry_cost=cash_entry,
        rounding_component=rounding,
        maker_passive_price=maker_passive_price,
        maker_note=maker_note,
    )


def ev_diagnostics(
    model_yes_probability: float,
    side: str,
    cash_entry_cost: float,
) -> dict[str, float]:
    """Gross and net expected value diagnostics for one candidate row.

    - gross_ev = model_yes_prob * 1.0 for YES, (1 - model_yes_prob) for NO.
    - net_ev = gross_ev - cash_entry_cost where cash_entry_cost is the ACTUAL
      cash committed (cent-rounded), NOT executable_price + an unrounded fee.
    """
    gross_ev = model_yes_probability if side == "yes" else 1.0 - model_yes_probability
    net_ev = gross_ev - cash_entry_cost
    return {
        "gross_ev": round(gross_ev, 12),
        "net_ev": round(net_ev, 12),
    }


# --------------------------------------------------------------------------- #
# Canonical candidate row
# --------------------------------------------------------------------------- #


@dataclass
class CandidateRow:
    """One canonical evaluation row for a (decision, contract) pair."""

    row_key: str
    fold_id: int
    station: str
    event_local_date: str
    decision_time_utc: str
    trade_action: str
    model_verdict_no_go_preserved: bool
    prediction_source_sha256: str
    event_ticker: str
    market_ticker: str
    strike_type: str
    floor_strike: float | None
    cap_strike: float | None
    contract_title: str
    contract_sub_title: str
    contract_rules_primary_sha256: str
    market_status: str
    settlement_lineage_available: bool
    mapping_code: str
    mapping_exclusion_code: str
    contract_yes_condition: str
    model_yes_probability: float | None
    partition_sum_represented: float | None
    partition_uncovered_tail: str
    quote_event_time_utc: str | None
    delay_seconds: int | None
    archive_retrieved_at_utc: str | None
    quote_exclusion_code: str | None
    yes_bid: float | None
    yes_ask: float | None
    yes_mid: float | None
    diagnostic_best_side: str | None
    executable_price: float | None
    exchange_fee: float | None
    cash_entry_cost: float | None
    rounding_component: float | None
    gross_ev: float | None
    net_ev: float | None
    maker_side: str | None
    maker_passive_price: float | None
    maker_note: str | None

    def to_dict(self) -> dict[str, Any]:
        d = {field_: getattr(self, field_) for field_ in self.__dataclass_fields__}
        d.pop("row_key", None)
        return d

    def spec_keys(self) -> dict[str, Any]:
        return {
            "row_key": self.row_key,
            "contract_yes_condition": self.contract_yes_condition,
            "model_yes_probability": self.model_yes_probability,
            "partition_uncovered_tail": self.partition_uncovered_tail,
        }


NO_TRADE_ACTION = "NO_TRADE_MODEL_NO_GO"
