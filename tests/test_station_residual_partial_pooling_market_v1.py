from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "research"))

import score_station_residual_partial_pooling_market_v1 as scorer


def contracts() -> list[dict[str, object]]:
    return [
        {"kind": "less", "floor": None, "cap": 38, "ticker": "L"},
        {"kind": "between", "floor": 38, "cap": 39, "ticker": "I1"},
        {"kind": "between", "floor": 40, "cap": 41, "ticker": "I2"},
        {"kind": "between", "floor": 42, "cap": 43, "ticker": "I3"},
        {"kind": "between", "floor": 44, "cap": 45, "ticker": "I4"},
        {"kind": "greater", "floor": 45, "cap": None, "ticker": "U"},
    ]


def test_full_support_bracket_mapping_normalizes_below_weather_crps_grid() -> None:
    brackets = scorer.bracket_probabilities(35.0, 2.0, contracts())

    assert len(brackets) == 6
    assert all(value >= 0.0 for value in brackets)
    assert sum(brackets) == pytest.approx(1.0, abs=1e-12)
    assert brackets[0] == pytest.approx(1.0 - scorer.sigmoid((35.0 - 38) / 2.0))
    assert brackets[1] == pytest.approx(scorer.sigmoid((35.0 - 38) / 2.0) - scorer.sigmoid((35.0 - 40) / 2.0))
    assert brackets[-1] == pytest.approx(scorer.sigmoid((35.0 - 46) / 2.0))


def test_contract_winner_respects_inclusive_interior_boundaries() -> None:
    ladder = contracts()

    assert scorer.contract_winner(37.0, ladder) == 0
    assert scorer.contract_winner(38.0, ladder) == 1
    assert scorer.contract_winner(39.0, ladder) == 1
    assert scorer.contract_winner(40.0, ladder) == 2
    assert scorer.contract_winner(45.0, ladder) == 4
    assert scorer.contract_winner(46.0, ladder) == 5
    with pytest.raises(scorer.MarketScoringError):
        scorer.contract_winner(38.5, ladder)


def test_ordinal_rps_uses_five_cumulative_cutpoints() -> None:
    perfect = [0.0, 0.0, 1.0, 0.0, 0.0, 0.0]
    wrong_low = [1.0, 0.0, 0.0, 0.0, 0.0, 0.0]

    assert scorer.rps(perfect, 2) == pytest.approx(0.0)
    assert scorer.rps(wrong_low, 2) == pytest.approx(0.4)


def test_parse_contracts_fails_closed_on_partition_gap() -> None:
    row = {
        "contract_strike_types": "less|between|between|between|between|greater",
        "contract_floor_strikes": "|38|40|42|44|45",
        "contract_cap_strikes": "38|39|41|43|45|",
        "contract_tickers": "L|I1|I2|I3|I4|U",
    }
    assert len(scorer.parse_contracts(row)) == 6
    row["contract_floor_strikes"] = "|38|41|42|44|45"
    with pytest.raises(scorer.MarketScoringError):
        scorer.parse_contracts(row)
