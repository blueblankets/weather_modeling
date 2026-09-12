"""Synthetic contract checks independent of the exposed evaluation outcomes."""

import importlib.util
import io
import math
from pathlib import Path

import numpy as np
import pytest


PATH = (
    Path(__file__).parents[1]
    / "scripts/research/experiment_settlement_distribution_representation_v2.py"
)
SPEC = importlib.util.spec_from_file_location("representation_v2", PATH)
experiment = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(experiment)


def ladder():
    return {
        "contract_strike_types": "less|between|between|between|between|greater",
        "contract_floor_strikes": "|51|53|55|57|58",
        "contract_cap_strikes": "51|52|54|56|58|",
    }


def test_integer_contract_boundaries_and_invalid_partition():
    support = np.arange(49, 61, dtype=float)
    # Individual integer atoms prove both strict tails and inclusive interiors.
    atoms = np.eye(len(support))
    expected_winners = [0, 0, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5]
    actual = experiment.aggregate_pmf(atoms, support, ladder())
    np.testing.assert_array_equal(actual, np.eye(6)[expected_winners])
    broken = ladder()
    broken["contract_floor_strikes"] = "|50|53|55|57|58"
    with pytest.raises(AssertionError, match="partition"):
        experiment.aggregate_pmf(atoms, support, broken)


def test_latent_bin_boundary_is_integer_not_half_integer():
    support = np.arange(49, 61, dtype=float)
    center = np.array([55 - 1e-4, 55.0, 55 + 1e-4, 55.5])
    probability = experiment.integer_pmf(center, np.full(4, 1e-6), support)
    # [k,k+1) bins imply the mass moves at 55, and does not move at 55.5.
    expected = np.zeros_like(probability)
    expected[0, 5] = 1.0  # integer 54
    expected[1, 5:7] = 0.5
    expected[2:, 6] = 1.0  # integer 55
    np.testing.assert_allclose(probability, expected, atol=1e-15, rtol=0)


def test_full_tails_are_conserved_and_canonical_brackets_reproduced():
    support = np.arange(44, 66, dtype=float)
    centers = np.array([-500.0, 55.25, 500.0])
    scales = np.array([3.0, 12.0, 3.0])
    pmf = experiment.integer_pmf(centers, scales, support)
    np.testing.assert_allclose(pmf.sum(axis=1), 1.0, atol=1e-15, rtol=0)
    assert pmf.min() >= 0.0
    assert pmf[0, 0] > 1 - 1e-15
    assert pmf[-1, -1] > 1 - 1e-15
    # The plotting range omits substantial true mass at both ends.
    assert pmf[1, 0] > 0.25 and pmf[1, -1] > 0.25
    for i, (center, scale) in enumerate(zip(centers, scales, strict=True)):

        def independent_survival(k):
            z = (center - k) / scale
            return 1 / (1 + math.exp(-z)) if z >= 0 else math.exp(z) / (1 + math.exp(z))

        boundaries = [51, 53, 55, 57, 59]
        cumulative = [1 - independent_survival(k) for k in boundaries]
        expected = np.diff([0.0, *cumulative, 1.0])
        np.testing.assert_allclose(
            experiment.canonical_probabilities(center, scale, ladder()),
            expected,
            atol=1e-15,
            rtol=0,
        )
        np.testing.assert_allclose(
            experiment.rounded_probabilities(center, scale, ladder()),
            expected,
            atol=1e-15,
            rtol=0,
        )
        np.testing.assert_allclose(
            experiment.aggregate_pmf(pmf[i], support, ladder()),
            expected,
            atol=1e-15,
            rtol=0,
        )


def test_tilt_changes_distribution_and_implied_integer_mean():
    center, scale = np.array([55.0, 55.25]), np.array([1.5, 1.5])
    support = np.arange(-20, 151, dtype=float)
    raw = experiment.integer_pmf(center, scale, support)
    tilted = experiment.integer_pmf(center, scale, support, tilted=True)
    mean, median, tail_bound = experiment.implied_integer_moments(center, scale)
    np.testing.assert_allclose(mean, center - 0.5, atol=2e-10, rtol=0)
    np.testing.assert_array_equal(median, [54.0, 55.0])
    assert max(tail_bound) < 1e-10
    np.testing.assert_allclose(raw @ support, mean, atol=1e-12, rtol=0)
    np.testing.assert_allclose(tilted @ support, center, atol=1e-10, rtol=0)
    np.testing.assert_allclose(tilted.sum(axis=1), 1.0, atol=1e-15, rtol=0)
    assert tilted.min() >= 0.0
    assert np.max(np.abs(raw - tilted)) > 0.01
    assert (
        np.max(
            np.abs(
                experiment.aggregate_pmf(raw, support, ladder())
                - experiment.aggregate_pmf(tilted, support, ladder())
            )
        )
        > 0.01
    )
    with pytest.raises(experiment.HeadError, match="outside support"):
        experiment.tilt_pmf(raw[:1], np.array([support[-1]]), support)


def test_station_date_weighting_and_paired_bootstrap():
    rows = [
        {"station": "A", "date": "2026-01-01"},
        {"station": "A", "date": "2026-01-01"},
        {"station": "A", "date": "2026-01-02"},
        *[{"station": "B", "date": "2026-01-01"} for _ in range(3)],
    ]
    baseline = np.array([0, 4, 10, 30, 30, 30], dtype=float)
    result = experiment.summarize(rows, np.column_stack([baseline, baseline + 2]), True)
    # A = ((0+4)/2 + 10)/2 = 6; B = 30; equal stations = 18.
    assert result["scores"] == pytest.approx([18.0, 20.0])
    assert result["station_dates"] == 3
    assert result["stations"] == 2
    assert result["differences_vs_first"][1]["difference"] == pytest.approx(2.0)
    assert result["differences_vs_first"][1]["ci95"] == pytest.approx([2.0, 2.0])
    reverse = experiment.summarize(
        rows[::-1], np.column_stack([baseline, baseline + 2])[::-1], True
    )
    assert reverse == result


def test_saved_synthetic_probabilities_reconstruct_scores():
    support = np.arange(-20, 151, dtype=float)
    pmf = experiment.integer_pmf(np.array([55.25, 60.0]), np.array([1.2, 2.0]), support)
    probabilities = experiment.aggregate_pmf(pmf, support, ladder())
    winners = np.array([3, 5])
    scores = experiment.rps(probabilities, winners)
    arrays = {
        "pmf": pmf,
        "support": support,
        "brackets": probabilities,
        "winner": winners,
        "rps": scores,
    }
    # archive() only accepts output paths beneath ROOT; use an ordinary NPY
    # container here so the test's reconstruction does not reuse its writer.
    output = io.BytesIO()
    np.savez_compressed(output, **arrays)
    output.seek(0)
    with np.load(output, allow_pickle=False) as saved:
        independently_scored = []
        for probability, winner in zip(saved["brackets"], saved["winner"], strict=True):
            independently_scored.append(
                sum((sum(probability[: j + 1]) - int(winner <= j)) ** 2 for j in range(5)) / 5
            )
        np.testing.assert_allclose(saved["rps"], independently_scored, atol=1e-15, rtol=0)
        np.testing.assert_allclose(
            experiment.aggregate_pmf(saved["pmf"], saved["support"], ladder()),
            saved["brackets"],
            atol=1e-15,
            rtol=0,
        )


def test_soft_prior_bounds_full_mass_median_entropy_and_zero_blend():
    mu = np.array([55.25, 55.25, 55.25])
    scale = np.full(3, 1.5)
    atoms = np.tile(np.arange(43, 68), (3, 1))
    q = np.zeros((3, 25))
    q[0, -1] = q[1, 0] = q[2, 12] = 1
    prior_mean = experiment.implied_integer_moments(mu, scale)[0]
    weight = experiment.bounded_blend(prior_mean, (q * atoms).sum(1), mu, 0.98, 0.75)
    result = experiment.mixture_diagnostics(mu, scale, q, atoms, weight)
    _, candidate_mean, median, entropy, error, omitted, _ = result
    assert np.max(abs(candidate_mean - mu)) <= 0.75 + 1e-12
    assert np.all((weight >= 0) & (weight <= 0.98))
    assert weight[0] < 0.98 and weight[1] < 0.98
    support = np.arange(-200, 300)
    z = (mu[:, None] - support) / scale[:, None]
    # Independent direct CDF differences are adequate on this wide grid.
    prior = 1 / (1 + np.exp(-z)) - 1 / (1 + np.exp(-(z - 1 / scale[:, None])))
    candidate = (1 - weight[:, None]) * prior
    for i in range(3):
        candidate[i, atoms[i] - support[0]] += weight[i] * q[i]
    np.testing.assert_allclose(candidate.sum(1), 1, atol=1e-14)
    np.testing.assert_allclose(candidate @ support, candidate_mean, atol=1e-12)
    np.testing.assert_array_equal(support[np.argmax(candidate.cumsum(1) >= 0.5, axis=1)], median)
    direct_entropy = [-np.sum(p[p > 0] * np.log(p[p > 0])) for p in candidate]
    np.testing.assert_allclose(entropy[:, 1], direct_entropy, atol=1e-12)
    assert max(error) < 1e-10 and max(omitted) < 1e-20
    zero = experiment.bounded_blend(prior_mean, (q * atoms).sum(1), mu, 0, 0.75)
    np.testing.assert_array_equal(zero, 0)
    zero_result = experiment.mixture_diagnostics(mu, scale, q, atoms, zero)
    np.testing.assert_array_equal(zero_result[3][:, 0], zero_result[3][:, 1])
