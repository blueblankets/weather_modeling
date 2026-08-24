"""Component 4 core: KLAX daily-high Kalshi contract/quote evaluator V3.

This is the pure, stdlib-only evaluator core for Component 4 of the intraday
probability pipeline.  It independently and deterministically:

- Derives the contractual clock per KLAX event day (11:59 PM ET on the event
  date, ``23:59`` ``America/New_York``, nominal weather decision = LTT - 86400s),
  never consulting API ``close_time`` as the clock.  The captured
  ``early_close_condition`` is parsed and cross-checked per event.
- Maps real Kalshi KXHIGHLAX contracts from captured market-record fields
  (``floor_strike``/``cap_strike``/``strike_type`` plus title/subtitle/rules),
  never by inferring brackets from ticker text alone, and records settlement
  semantics with exact inclusive/exclusive bounds.
- Converts the model's one-degree daily-max distribution (integer settlement T:
  ``prob_bracket_lt40``, ``prob_bracket_eqK`` for K in 40..109,
  ``prob_bracket_ge110``) into each contract's YES probability using the exact
  inclusive/exclusive bounds from the payload rules text, and verifies that the
  mapped markets partition the represented outcome space (recording uncovered
  tails explicitly).
- Selects the first valid executable quote/candle timestamp at or after the
  requested decision time and no later than decision + one 30-minute window.
  A pre-decision stale candle is never eligible; a post-window candle is never
  eligible; a conflicting duplicate at one timestamp invalidates that
  timestamp; only a complete YES bid + YES ask BBO qualifies.  Candle close /
  last trade / midpoint are never treated as an executable ask.
- Prices exact YES/NO taker sides with a pinned, documented fee schedule and
  reports maker diagnostics separately without assuming maker fills.
- Emits one canonical evaluation/candidate row per (decision, contract) with
  exact keys, model probability, executable side/price, fees, gross and net EV
  diagnostics, mapping lineage, quote lineage, delay, fail-closed codes, and the
  preserved Component 3 model NO-GO verdict.  No PnL field is emitted because no
  trade-execution/settlement sample is being evaluated here.

The module is pure (no I/O, no network, no weather training) and lock-verifiable
by canonical SHA-256 at runtime.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import dataclass
from datetime import date, datetime, time as wall_time, timedelta, timezone
from typing import Any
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
# Corrected contractual clock (11:59 PM ET = 23:59 America/New_York)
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
        ltt_date = date(year, month, day)
    except ValueError as exc:
        return {"ok": False, "error": f"invalid_ltt_date:{exc}", "ltt_date_iso": ""}
    clock = f"{hour_s:02d}:{minute_s:02d}"
    return {
        "ok": True,
        "ltt_clock_et": clock,
        "ltt_date_iso": ltt_date.isoformat(),
        "error": "",
    }


@dataclass(frozen=True)
class ContractualTimes:
    """The corrected contractual clock for one KLAX event day."""

    event_day: str
    timezone_name: str
    contractual_ltt_local_iso: str
    contractual_ltt_utc_iso: str
    nominal_weather_decision_ts: int
    nominal_weather_decision_utc_iso: str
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


def contractual_times_v2(
    event_day: str,
    early_close_condition: Any = None,
    *,
    timezone_name: str = CONTRACTUAL_LTT_TZ,
    ltt_text: str = CONTRACTUAL_LTT_TEXT,
    signal_offset_seconds: int = SIGNAL_OFFSET_SECONDS,
) -> ContractualTimes:
    """Derive the corrected contractual clock for one KLAX event day."""
    target = date.fromisoformat(event_day)
    parsed_time = wall_time.fromisoformat(ltt_text)
    local_ltt = datetime.combine(target, parsed_time, tzinfo=ZoneInfo(timezone_name))
    ltt_utc = local_ltt.astimezone(timezone.utc)
    signal = ltt_utc + timedelta(seconds=signal_offset_seconds)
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
        nominal_weather_decision_ts=exact_epoch_seconds(signal),
        nominal_weather_decision_utc_iso=signal.isoformat(),
        ltt_clock_et=clock_et,
        early_close_ltt_date_iso=ec_ltt_date,
        early_close_clock_verified=verified,
    )


def contractual_ltt_utc_iso_for(event_day: str) -> str:
    return contractual_times_v2(event_day).contractual_ltt_utc_iso


def nominal_decision_utc_iso_for(event_day: str) -> str:
    return contractual_times_v2(event_day).nominal_weather_decision_utc_iso


# --------------------------------------------------------------------------- #
# Numeric / quote helpers (fail closed)
# --------------------------------------------------------------------------- #


def numeric(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def quote_close(component: Any, field: str = "close") -> float | None:
    """Read a Kalshi dollar or cent quote value, or ``None`` when malformed."""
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


def candle_complete_bbo(candle: dict[str, Any]) -> tuple[float, float] | None:
    """Return ``(yes_bid, yes_ask)`` for a complete BBO candle, else ``None``.

    A complete BBO requires both a numeric YES bid and YES ask with
    ``0 <= bid <= ask <= 1``.  A candle missing either side or where the close
    series alone (without an explicit yes_bid/yes_ask) exists is not usable as
    an executable quote.
    """
    if not isinstance(candle, dict):
        return None
    bid = quote_close(candle.get("yes_bid"))
    ask = quote_close(candle.get("yes_ask"))
    if bid is None or ask is None:
        return None
    if not (0.0 <= bid <= ask <= 1.0):
        return None
    return bid, ask


# --------------------------------------------------------------------------- #
# Event-date and bracket mapping (real captured fields only)
# --------------------------------------------------------------------------- #

_EVENT_DATE_SUFFIX = re.compile(r"(?:^|-)(\d{2}[A-Z]{3}\d{2})$")


def event_date(event_ticker: str) -> str:
    """Extract the conventional YYMONDD Kalshi event suffix as an ISO date."""
    match = _EVENT_DATE_SUFFIX.search((event_ticker or "").upper())
    if not match:
        return ""
    try:
        return datetime.strptime(match.group(1), "%y%b%d").date().isoformat()
    except ValueError:
        return ""


@dataclass(frozen=True)
class BracketSpec:
    """A normalized bracket / strike definition for a Kalshi contract."""

    ticker: str
    event_ticker: str
    strike_type: str
    floor_strike: float | None
    cap_strike: float | None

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


def bracket_spec(market: dict[str, Any]) -> BracketSpec:
    """Build a normalized bracket spec from a real Kalshi market record."""
    ticker = str(market.get("ticker") or market.get("market_ticker") or "")
    event_ticker = str(market.get("event_ticker") or "")
    strike_type = str(market.get("strike_type") or "").lower()
    if strike_type not in {"between", "greater", "less", "floor", "cap", "range"}:
        raise ValueError(f"unsupported strike_type {strike_type!r} for {ticker!r}")
    return BracketSpec(
        ticker=ticker,
        event_ticker=event_ticker,
        strike_type=strike_type,
        floor_strike=numeric(market.get("floor_strike")),
        cap_strike=numeric(market.get("cap_strike")),
    )


ACCEPTED_TERMINAL_STATUSES = frozenset({"finalized", "settled"})


def is_terminal_status(status: Any) -> bool:
    return str(status or "").strip().lower() in ACCEPTED_TERMINAL_STATUSES


# --------------------------------------------------------------------------- #
# Model distribution -> per-contract YES probability (exact integer bounds)
# --------------------------------------------------------------------------- #

# Model integer settlement support.
DIST_LOWER = 40
DIST_UPPER = 109
TAIL_BELOW = "prob_bracket_lt40"
TAIL_ABOVE = "prob_bracket_ge110"


def model_bucket_probabilities(pred: dict[str, Any]) -> dict[str, Any]:
    """Expand the model's compact bracket encoding into a per-bucket table.

    Returns ``{"buckets": {int_k: p_k}, "below": P(T<=39), "above": P(T>=110)}``
    so callers can apply exact inclusive/exclusive integer bounds.  Bracket
    masses for integer k in 40..109 are read from ``prob_bracket_eqk``.
    P(T<=39) and P(T>=110) are the two tail masses.
    """
    buckets: dict[int, float] = {}
    for k in range(DIST_LOWER, DIST_UPPER + 1):
        label = f"prob_bracket_eq{k}"
        buckets[k] = numeric(pred.get(label)) or 0.0
    below = numeric(pred.get(TAIL_BELOW))
    above = numeric(pred.get(TAIL_ABOVE))
    if below is None or above is None or not math.isfinite(below) or not math.isfinite(above):
        raise ValueError("model distribution requires finite prob_bracket_lt40 and prob_bracket_ge110")
    return {"buckets": buckets, "below": below, "above": above}


def contract_yes_probability(
    spec: BracketSpec,
    dist: dict[str, Any],
    tolerance: float = 1e-9,
) -> tuple[float, bool]:
    """YES probability for a contract under exact bounded integer semantics.

    ``yes`` requires ``floor <= T <= cap`` (between), ``T < cap`` (less),
    ``T > floor`` (greater), ``T >= floor`` (range).  ``dist`` is the dict from
    ``model_bucket_probabilities`` (``buckets`` / ``below`` / ``above``).
    Returns ``(probability, exact)``; raises (fail closed) if the result leaves
    [0, 1].
    """
    buckets: dict[int, float] = dist["buckets"]
    dist_below: float = dist["below"]
    dist_above: float = dist["above"]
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
        exact = True
    elif strike in {"greater", "floor"}:
        floor = spec.floor_strike if spec.floor_strike is not None else -(10**9)
        # YES iff integer T > floor  => T >= ceil(floor + 1).
        lo = int(math.ceil(floor + 1.0))
        for k, p in buckets.items():
            if k >= lo:
                total += p
        total += dist_above
        exact = True
    elif strike in {"less", "cap"}:
        cap = spec.cap_strike if spec.cap_strike is not None else 10**9
        # YES iff integer T < cap  => T <= ceil(cap - 1).
        hi = int(math.ceil(cap - 1.0))
        for k, p in buckets.items():
            if k <= hi:
                total += p
        total += dist_below
        exact = True
    elif strike == "range":
        floor = spec.floor_strike if spec.floor_strike is not None else -(10**9)
        lo = int(math.ceil(floor))
        for k, p in buckets.items():
            if k >= lo:
                total += p
        total += dist_above
        exact = True
    else:
        raise ValueError(f"unsupported strike_type {strike!r}")
    if not (0.0 - tolerance <= total <= 1.0 + tolerance) or not math.isfinite(total):
        raise ValueError(
            f"contract_yes_probability out of range: {total!r} for {spec.ticker!r}"
        )
    total = min(1.0, max(0.0, total))
    return total, exact


def partition_mapped_probabilities(
    counts: dict[str, float],
    tolerance: float = 1e-9,
) -> tuple[bool, float]:
    """Verify mapped market YES probabilities sum (partition) to 1 within tol."""
    total = sum(counts.values())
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


def _complete_bbo_true(
    candles: list[dict[str, Any]],
    end_period_ts: int,
) -> tuple[float, float] | None:
    """Conflict-free complete BBO at exactly ``end_period_ts`` or ``None``."""
    bbo: tuple[float, float] | None = None
    conflicted = False
    seen_hash: str | None = None
    for candle in candles:
        if not isinstance(candle, dict):
            continue
        try:
            if int(candle["end_period_ts"]) != end_period_ts:
                continue
        except (KeyError, TypeError, ValueError):
            continue
        candidate = candle_complete_bbo(candle)
        if candidate is None:
            continue
        h = object_sha256(candle)
        if seen_hash is not None and seen_hash != h:
            conflicted = True
            bbo = None
            continue
        if seen_hash is None:
            seen_hash = h
        if bbo is None:
            bbo = candidate
    return None if conflicted else bbo


@dataclass(frozen=True)
class QuoteSelectionOutcome:
    """The deterministic result of selecting an executable quote."""

    quote: SelectedQuote | None
    exclusion_code: str | None
    detail: str = ""


def select_executable_quote(
    candles: list[dict[str, Any]],
    decision_ts: int,
    min_delay: int,
    max_delay: int,
) -> QuoteSelectionOutcome:
    """Select the first valid executable quote within ``[decision+min_delay,
    decision+max_delay]`` (inclusive).

    Deterministic, causal, fail-closed.  A pre-decision candle is never
    eligible; a post-window candle is never eligible; a conflicting duplicate at
    one ``end_period_ts`` invalidates that timestamp; only a complete YES
    bid+ask BBO qualifies.  Returns an exclusion code with detail when no quote
    is selectable.
    """
    low = decision_ts + min_delay
    high = decision_ts + max_delay
    cands: dict[int, tuple[float, float]] = {}
    for candle in candles:
        if not isinstance(candle, dict):
            continue
        try:
            end_period_ts = int(candle["end_period_ts"])
        except (KeyError, TypeError, ValueError):
            continue
        if end_period_ts in cands:
            continue
        if end_period_ts < low:
            continue
        if end_period_ts > high:
            continue
        bbo = _complete_bbo_true(candles, end_period_ts)
        if bbo is not None:
            cands[end_period_ts] = bbo
    if not cands:
        # Classify the reason.
        end_ts = []
        for candle in candles:
            if isinstance(candle, dict):
                try:
                    end_ts.append(int(candle["end_period_ts"]))
                except (TypeError, ValueError):
                    continue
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
        return QuoteSelectionOutcome(
            None, "no_executable_quote_in_window",
            f"window={low}..{high};no_complete_nonconflicting_bbo",
        )
    end_period_ts = min(cands)
    bid, ask = cands[end_period_ts]
    return QuoteSelectionOutcome(
        SelectedQuote(
            selected_quote_ts=end_period_ts,
            delay_seconds=end_period_ts - decision_ts,
            yes_bid=bid,
            yes_ask=ask,
        ),
        None,
        "",
    )


# --------------------------------------------------------------------------- #
# Side-aware executable prices and fees
# --------------------------------------------------------------------------- #


def marketable_yes_price(quote: SelectedQuote) -> float:
    return quote.yes_ask


def marketable_no_price(quote: SelectedQuote) -> float:
    return round(1.0 - quote.yes_bid, 10)


def math_ceil_to(value: float, decimals: int) -> float:
    scale = 10**decimals
    return math.ceil(value * scale - 1e-12) / scale


def contract_fee(price: float, fee_rate: float) -> float:
    """trade_fee = ceil_centicent(fee_rate * price * (1 - price))."""
    if not (0.0 <= price <= 1.0):
        raise ValueError("contract price must be within [0, 1]")
    raw_fee = fee_rate * price * (1.0 - price)
    return math_ceil_to(raw_fee, 4)


def rounded_entry_cost(price: float, fee_rate: float) -> float:
    return math_ceil_to(price + contract_fee(price, fee_rate), 2)


@dataclass(frozen=True)
class ExecutableSide:
    """The taker executable cost of taking one side of a selected contract."""

    side: str  # "yes" or "no"
    executable_price: float
    trade_fee: float
    entry_cost: float
    maker_passive_price: float | None = None
    maker_note: str = ""


def executable_side(
    quote: SelectedQuote,
    side: str,
    fee_rate: float,
    maker_passive_price: float | None = None,
) -> ExecutableSide:
    """Exact YES/NO taker pricing from the selected quote.

    YES toker pays the executable ask; NO taker pays (1 - executable YES bid).
    ``maker_passive_price`` (a diagnostic, never assumed to fill) is carried
    through unchanged.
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
    maker_note = (
        "maker_passive_diagnostic_only;not_assumed_to_fill"
        if maker_passive_price is not None
        else "no_maker_quote"
    )
    return ExecutableSide(
        side=normalized,
        executable_price=executable_price,
        trade_fee=contract_fee(executable_price, fee_rate),
        entry_cost=rounded_entry_cost(executable_price, fee_rate),
        maker_passive_price=maker_passive_price,
        maker_note=maker_note,
    )


def ev_diagnostics(
    model_probability: float,
    side: str,
    executable_price: float,
    trade_fee: float,
) -> dict[str, float]:
    """Gross and net expected value diagnostics for one candidate row.

    Payout is 1.0 for a binary contract resolved YES and 0.0 for NO.
    - gross_ev = model_yes_prob * 1.0 + model_no_prob * 0.0  (expected payout)
    - For a YES side: gross EV = P(yes contract).  For a NO side: gross EV =
      P(no contract) = 1 - P(yes contract).
    - net_ev (taker) = gross_ev - executable_price - trade_fee, i.e. the
      expected net return of paying ``executable_price + trade_fee`` and
      collecting the expected payout.  This is an EV diagnostic over the model
      distribution only; it is NOT a PnL claim over execution because no
      settlement sample is evaluated here.
    """
    gross_ev = model_probability if side == "yes" else 1.0 - model_probability
    net_ev = gross_ev - executable_price - trade_fee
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
    contract_close_time: str
    mapping_code: str
    mapping_exclusion_code: str
    contract_yes_condition: str
    model_yes_probability: float
    partition_sum_represented: float | None
    partition_uncovered_tail: str
    selected_quote_time_utc: str | None
    delay_seconds: int | None
    source_availability_utc: str | None
    quote_exclusion_code: str | None
    yes_bid: float | None
    yes_ask: float | None
    yes_mid: float | None
    recommended_side: str | None
    executable_price: float | None
    trade_fee: float | None
    entry_cost: float | None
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
