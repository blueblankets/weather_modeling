from pathlib import Path

from scripts.maintenance.validate_documentation_authority import validate


def test_repository_documentation_authority_contract() -> None:
    root = Path(__file__).resolve().parents[1]
    assert validate(root) == []
