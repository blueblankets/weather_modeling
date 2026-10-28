"""Deterministic scoring and integer-contract mapping for NBP quantiles."""

from __future__ import annotations

import math
from typing import Any, Iterable, Mapping, Sequence


QUANTILE_FIELDS = ("TXNP1", "TXNP2", "TXNP5", "TXNP7", "TXNP9")
QUANTILE_LEVELS = (0.10, 0.25, 0.50, 0.75, 0.90)
NODE_LEVELS = (0.0, *QUANTILE_LEVELS, 1.0)


class DistributionError(ValueError):
    """Invalid quantiles, forecast distribution, or contract partition."""


def quantile_values(values: Mapping[str, Any] | Sequence[float]) -> tuple[float, ...]:
    if isinstance(values, Mapping):
        try:
            result = tuple(float(values[field]) for field in QUANTILE_FIELDS)
        except (KeyError, TypeError, ValueError) as exc:
            raise DistributionError("missing or invalid TXNP quantile") from exc
    else:
        try:
            result = tuple(float(value) for value in values)
        except (TypeError, ValueError) as exc:
            raise DistributionError("invalid quantile sequence") from exc
    if len(result) != 5 or any(not math.isfinite(value) for value in result):
        raise DistributionError("five finite TXNP quantiles are required")
    if any(left > right for left, right in zip(result, result[1:])):
        raise DistributionError("TXNP quantiles cross")
    return result


def quantile_nodes(values: Mapping[str, Any] | Sequence[float]) -> tuple[tuple[float, ...], tuple[float, ...]]:
    """Return frozen seven-node piecewise-linear inverse-CDF knots."""
    q10, q25, q50, q75, q90 = quantile_values(values)
    low = q10 - (q25 - q10) * (0.10 / (0.25 - 0.10))
    high = q90 + (q90 - q75) * (0.10 / (0.90 - 0.75))
    levels = NODE_LEVELS
    temperatures = (low, q10, q25, q50, q75, q90, high)
    if any(left > right for left, right in zip(temperatures, temperatures[1:])):
        raise DistributionError("extrapolated inverse CDF is not monotone")
    return levels, temperatures


def _integrate_polynomial(a: float, length: float, constant: float, linear: float, quadratic: float) -> float:
    return (
        constant * length
        + linear * length * length / 2.0
        + quadratic * length * length * length / 3.0
    )


def crps_from_quantiles(values: Mapping[str, Any] | Sequence[float], observation: float) -> float:
    """Exact CRPS for the frozen piecewise-linear inverse-CDF transform."""
    if not math.isfinite(float(observation)):
        raise DistributionError("observation must be finite")
    levels, temperatures = quantile_nodes(values)
    total_pinball = 0.0
    y = float(observation)
    for a, b, q0, q1 in zip(levels, levels[1:], temperatures, temperatures[1:]):
        if q1 > q0 and q0 < y < q1:
            crossing = a + (y - q0) * (b - a) / (q1 - q0)
            total_pinball += _pinball_segment(a, crossing, q0, y, observation=y)
            total_pinball += _pinball_segment(crossing, b, y, q1, observation=y)
        else:
            total_pinball += _pinball_segment(a, b, q0, q1, observation=y)
    return 2.0 * total_pinball


def _pinball_segment(
    a: float,
    b: float,
    q0: float,
    q1: float,
    *,
    observation: float | None = None,
) -> float:
    """Integrate rho_p(y-Q(p)) on one segment where its sign does not cross."""
    if b <= a:
        return 0.0
    length = b - a
    slope = (q1 - q0) / length
    if observation is None:
        raise DistributionError("pinball integration requires its observation")
    y = float(observation)
    midpoint_q = (q0 + q1) / 2.0
    below = midpoint_q <= y
    if below:
        difference = y - q0
        constant = a * difference
        linear = difference - a * slope
        quadratic = -slope
    else:
        difference = q0 - y
        constant = (1.0 - a) * difference
        linear = (1.0 - a) * slope - difference
        quadratic = -slope
    return _integrate_polynomial(a, length, constant, linear, quadratic)


def logistic_crps(observation: float, location: float, scale: float) -> float:
    """Analytic CRPS for a logistic distribution in the same temperature unit."""
    y, mu, s = float(observation), float(location), float(scale)
    if not all(math.isfinite(value) for value in (y, mu, s)) or s <= 0:
        raise DistributionError("logistic observation/location must be finite and scale positive")
    difference = abs(y - mu)
    return difference + 2.0 * s * math.log1p(math.exp(-difference / s)) - s


def cdf_piecewise(values: Mapping[str, Any] | Sequence[float], threshold: float, *, inclusive: bool) -> float:
    """Compute P(X <= threshold) or P(X < threshold) for X=Q(U), U~Uniform."""
    x = float(threshold)
    if not math.isfinite(x):
        raise DistributionError("CDF threshold must be finite")
    levels, temperatures = quantile_nodes(values)
    probability = 0.0
    for p0, p1, q0, q1 in zip(levels, levels[1:], temperatures, temperatures[1:]):
        width = p1 - p0
        if q1 == q0:
            if q0 < x or (inclusive and q0 == x):
                probability += width
        elif x <= q0:
            continue
        elif x >= q1:
            probability += width
        else:
            probability += width * (x - q0) / (q1 - q0)
    return min(1.0, max(0.0, probability))


def integer_survival(values: Mapping[str, Any] | Sequence[float], threshold: int) -> float:
    """Return P(round-half-away-from-zero(X) >= threshold)."""
    k = int(threshold)
    cutoff = k - 0.5
    # At negative half-integers ties round downward; positive ties round up.
    probability_below = cdf_piecewise(values, cutoff, inclusive=(k <= 0))
    return min(1.0, max(0.0, 1.0 - probability_below))


def bracket_probabilities(
    values: Mapping[str, Any] | Sequence[float],
    contracts: Iterable[Mapping[str, Any]],
) -> list[float]:
    """Use the repository's canonical lower/interior/upper integer strikes."""
    ordered = list(contracts)
    if len(ordered) != 6:
        raise DistributionError("expected six ordered contracts")
    result: list[float] = []
    for contract in ordered:
        kind = contract["kind"]
        if kind == "less":
            result.append(1.0 - integer_survival(values, int(contract["cap"])))
        elif kind == "between":
            result.append(
                integer_survival(values, int(contract["floor"]))
                - integer_survival(values, int(contract["cap"]) + 1)
            )
        elif kind == "greater":
            result.append(integer_survival(values, int(contract["floor"]) + 1))
        else:
            raise DistributionError(f"unsupported contract type: {kind}")
    if min(result) < -1e-12 or not math.isclose(sum(result), 1.0, rel_tol=0.0, abs_tol=1e-8):
        raise DistributionError("contracts do not form a valid probability partition")
    return [max(0.0, value) for value in result]


def ranked_probability_score(probabilities: Sequence[float], winner: int) -> float:
    """Return the repository benchmark's normalized six-bracket RPS."""
    vector = [float(value) for value in probabilities]
    if len(vector) != 6 or any(not math.isfinite(value) or value < -1e-12 for value in vector):
        raise DistributionError("RPS requires six finite nonnegative probabilities")
    if not math.isclose(sum(vector), 1.0, rel_tol=0.0, abs_tol=1e-8):
        raise DistributionError("RPS probability vector must sum to one")
    if not 0 <= int(winner) < 6:
        raise DistributionError("winner index outside six-bracket partition")
    cumulative = 0.0
    score = 0.0
    for index in range(5):
        cumulative += vector[index]
        score += (cumulative - float(int(winner) <= index)) ** 2
    return score / 5.0

