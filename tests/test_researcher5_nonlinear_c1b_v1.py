"""Focused scoring invariants for the predeclared Researcher 5 experiment."""

import importlib.util
import sys
from pathlib import Path

import numpy as np
import pytest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/research/score_researcher5_nonlinear_c1b_v1.py"
sys.path.insert(0, str(SCRIPT.parent))
spec = importlib.util.spec_from_file_location("researcher5_score", SCRIPT)
scorer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(scorer)


def test_integer_brackets_use_correct_inclusive_endpoints():
    # Three consecutive interior bands represent an exhaustive integer partition.
    result = scorer.integer_bracket_probabilities(72.0, 1.0, [(70, 70), (71, 72), (73, 74)])
    assert len(result) == 5
    assert sum(result) == pytest.approx(1.0, abs=1e-12)
    # Exactly at 72°F the inclusive 71–72°F bracket receives most mass.
    assert result[2] > result[1]
    with pytest.raises(ValueError, match="contiguous"):
        scorer.integer_bracket_probabilities(72.0, 1.0, [(70, 70), (72, 72)])


def test_zero_blend_reproduces_original_floor_and_clip():
    class V5:
        @staticmethod
        def candidate_location(values, correction):
            return np.maximum(values["maximum"], values["base"] + np.clip(correction, -8, 8))

    v = {"maximum": np.array([76.0, 75.0]), "base": np.array([75.0, 76.0])}
    ridge = np.array([-4.0, 10.0])
    booster = np.array([100.0, -100.0])
    assert np.array_equal(scorer.candidate_location(V5, v, ridge, booster, 0),
                          V5.candidate_location(v, ridge))
    assert np.all(scorer.candidate_location(V5, v, ridge, booster, .5) >= v["maximum"])


def test_station_date_means_does_not_treat_15min_rows_as_independent():
    rows = [
        {"station": "A", "event_local_date": "2026-01-01", "difference": 9},
        {"station": "A", "event_local_date": "2026-01-01", "difference": 9},
        {"station": "A", "event_local_date": "2026-01-02", "difference": 0},
        {"station": "B", "event_local_date": "2026-01-01", "difference": 0},
    ]
    # A's two equal-weight days are 9 and 0; station B is 0.
    assert scorer.mean_station_date(rows, "difference") == pytest.approx(2.25)


def test_committed_frozen_json_recovers_exact_historical_sha_without_other_worktrees():
    import recover_researcher5_frozen_source_v1 as recovery

    receipts = recovery.release()
    assert len(receipts) == 5
    assert all(x["source_worktrees_accessed"] is False for x in receipts)
    assert all(x["original_sha256"] == recovery.sha((recovery.ROOT / x["recovered_path"]).read_bytes()) for x in receipts)
    assert any(x["recovery"] == "git_eol_lf_to_historical_crlf" for x in receipts)
    with pytest.raises(RuntimeError, match="no byte-exact"):
        recovery.recover(receipts[0]["path"], "0" * 64)
