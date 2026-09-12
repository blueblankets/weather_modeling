from scripts.research.validate_expanded_kalshi_weather_archive_v1 import bool_csv


def test_bool_csv_parses_normalizer_boolean_output():
    assert bool_csv("True") is True
    assert bool_csv("false") is False
    assert bool_csv(1) is True
    assert bool_csv(0) is False
