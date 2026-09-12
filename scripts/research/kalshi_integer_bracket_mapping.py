"""Canonical integer-settlement mapping for Kalshi daily-high brackets."""

from __future__ import annotations

import math
from typing import Any, Iterable


class BracketMappingError(ValueError):
    pass


def _sigmoid(value: float) -> float:
    if value >= 0:
        return 1.0 / (1.0 + math.exp(-value))
    exponential = math.exp(value)
    return exponential / (1.0 + exponential)


def logistic_survival(location_f: float, scale_f: float, threshold_f: int) -> float:
    """Return S(k)=P(integer settlement temperature >= k)."""
    if not math.isfinite(location_f) or not math.isfinite(scale_f) or scale_f <= 0:
        raise BracketMappingError("location and positive scale must be finite")
    return _sigmoid((location_f - threshold_f) / scale_f)


def bracket_probabilities(
    location_f: float,
    scale_f: float,
    ordered_contracts: Iterable[dict[str, Any]],
) -> list[float]:
    """Map S(k) to one lower tail, inclusive interiors, and one upper tail."""
    contracts = list(ordered_contracts)
    if len(contracts) != 6:
        raise BracketMappingError("expected six ordered contracts")
    masses = []
    for contract in contracts:
        kind = contract["kind"]
        if kind == "less":
            masses.append(
                1.0 - logistic_survival(location_f, scale_f, int(contract["cap"]))
            )
        elif kind == "between":
            masses.append(
                logistic_survival(location_f, scale_f, int(contract["floor"]))
                - logistic_survival(location_f, scale_f, int(contract["cap"]) + 1)
            )
        elif kind == "greater":
            masses.append(
                logistic_survival(location_f, scale_f, int(contract["floor"]) + 1)
            )
        else:
            raise BracketMappingError(f"unsupported strike type: {kind}")
    if min(masses) < -1e-15 or not math.isclose(sum(masses), 1.0, abs_tol=1e-12):
        raise BracketMappingError("contracts do not form a valid probability partition")
    return [max(0.0, value) for value in masses]

