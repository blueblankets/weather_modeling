from __future__ import annotations

import hashlib
import importlib.util
import json
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest


MODULE_PATH = Path(__file__).parents[1] / "scripts" / "coordination" / "experiments.py"
SPEC = importlib.util.spec_from_file_location("coordination_experiments", MODULE_PATH)
assert SPEC and SPEC.loader
E = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(E)


def run(root: Path, *args: str) -> str:
    proc = subprocess.run(["git", *args], cwd=root, text=True, capture_output=True, check=True)
    return proc.stdout.strip()


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # Use stable LF bytes because the production guard intentionally compares
    # the working file byte-for-byte with `git show HEAD:path`.
    path.write_bytes((json.dumps(value, indent=2) + "\n").encode("utf-8"))


def commit_all(root: Path, message: str) -> str:
    run(root, "add", ".")
    run(root, "commit", "-m", message)
    return run(root, "rev-parse", "HEAD")


def declaration(
    experiment_id: str, base: str, budget: int = 2, search_limit: int = 3
) -> dict[str, object]:
    return {
        "experiment_id": experiment_id,
        "owner": "test-owner",
        "base_commit": base,
        "branch": "codex/experiment",
        "hypothesis": "new causal information improves the frozen comparator",
        "candidate_family": "test-family",
        "new_information": "test-only feature",
        "allowed_datasets": ["fixture-v1"],
        "uses_market_prices": False,
        "produces_market_probabilities": True,
        "produces_trade_decisions": False,
        "causal_availability_rules": "fixture timestamps must precede decision",
        "training_interval": "fixture-development-only",
        "development_folds": ["fold-a"],
        "primary_metric": "crps",
        "baseline": "frozen-test-baseline",
        "safety_checks": ["causal availability"],
        "stop_conditions": ["budget exhausted"],
        "search_limit": search_limit,
        "sealed_submission_budget": budget,
        "output_type": "weather_probabilities",
    }


def make_repo(
    tmp_path: Path, budget: int = 2, search_limit: int = 3
) -> tuple[Path, Path, str, dict[str, list[str]]]:
    root = tmp_path / "repo"
    root.mkdir()
    run(root, "init", "-b", "codex/experiment")
    run(root, "config", "user.email", "tests@example.invalid")
    run(root, "config", "user.name", "Tests")
    write_json(
        root / "configs/coordination/protected_paths.json",
        {
            "schema_version": 1,
            "protected_globs": [
                "data/**/manifest*.json",
                "scripts/evaluation/**",
                "experiments/registry/**",
            ],
        },
    )
    (root / "README.md").write_text("base\n", encoding="utf-8")
    base = commit_all(root, "base")

    exp_id = "exp-test-v1"
    write_json(
        root / f"experiments/registry/{exp_id}.json",
        declaration(exp_id, base, budget, search_limit),
    )
    manifests = {}
    for kind in E.MANIFEST_KINDS:
        path = root / f"artifacts/{kind}.manifest.json"
        write_json(path, {"kind": kind, "identity": "fixture"})
        manifests[kind] = [
            {
                "path": path.relative_to(root).as_posix(),
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            }
        ]
    commit_all(root, "preregister candidate")
    paths_by_kind = {
        kind: [entry["path"] for entry in manifests[kind]] for kind in E.MANIFEST_KINDS
    }
    prepared = E.prepare_candidate(root, exp_id, "weather-probabilities", "v1", paths_by_kind)
    return root, Path(prepared["candidate_manifest"]), exp_id, paths_by_kind


def test_submit_records_bounded_aggregate_and_budget(tmp_path: Path) -> None:
    root, candidate, exp_id, paths = make_repo(tmp_path, budget=2)
    E.activate_evaluator(root, "mock-v1")
    first = E.score(root, exp_id, candidate)
    second_candidate = Path(
        E.prepare_candidate(root, exp_id, "weather-probabilities", "v1", paths)[
            "candidate_manifest"
        ]
    )
    second = E.score(root, exp_id, second_candidate)
    assert set(first) == {
        "experiment_id",
        "evaluator_version",
        "request_number",
        "primary_metric",
        "aggregate_score",
        "output_type",
    }
    assert 0 <= first["aggregate_score"] <= 1
    assert first["request_number"] == 1
    assert second["request_number"] == 2
    assert not ({"labels", "dates", "predictions"} & set(first))
    with pytest.raises(E.ExperimentError, match="budget exhausted"):
        third_candidate = Path(
            E.prepare_candidate(root, exp_id, "weather-probabilities", "v1", paths)[
                "candidate_manifest"
            ]
        )
        E.score(root, exp_id, third_candidate)
    with E.db_connect(root) as conn:
        row = conn.execute(
            "SELECT last_submission_json FROM experiments WHERE experiment_id=?", (exp_id,)
        ).fetchone()
    submission = json.loads(row[0])
    assert submission["git_status_clean"] is True
    assert submission["prediction_interface"] == "weather-probabilities"
    assert submission["eval_request_count"] == 2


def test_search_limit_caps_scoring_even_with_larger_sealed_budget(tmp_path: Path) -> None:
    root, candidate, exp_id, paths = make_repo(tmp_path, budget=5, search_limit=1)
    E.activate_evaluator(root, "mock-v1")
    E.score(root, exp_id, candidate)
    second_candidate = Path(
        E.prepare_candidate(root, exp_id, "weather-probabilities", "v1", paths)[
            "candidate_manifest"
        ]
    )
    with pytest.raises(E.ExperimentError, match="search/scoring attempt budget exhausted"):
        E.score(root, exp_id, second_candidate)


def test_dirty_submission_fails_closed(tmp_path: Path) -> None:
    root, candidate, exp_id, _ = make_repo(tmp_path)
    E.activate_evaluator(root, "mock-v1")
    (root / "README.md").write_text("dirty\n", encoding="utf-8")
    with pytest.raises(E.ExperimentError, match="working tree must be clean"):
        E.score(root, exp_id, candidate)


def test_declaration_drift_after_score_is_rejected(tmp_path: Path) -> None:
    root, candidate, exp_id, paths = make_repo(tmp_path)
    E.activate_evaluator(root, "mock-v1")
    E.score(root, exp_id, candidate)
    path = root / f"experiments/registry/{exp_id}.json"
    changed = json.loads(path.read_text(encoding="utf-8"))
    changed["hypothesis"] = "changed after seeing score"
    write_json(path, changed)
    commit_all(root, "illegal prereg drift")
    with pytest.raises(E.ExperimentError, match="use a new experiment_id"):
        E.prepare_candidate(root, exp_id, "weather-probabilities", "v1", paths)


def test_protected_change_since_base_is_rejected(tmp_path: Path) -> None:
    root, candidate, exp_id, _ = make_repo(tmp_path)
    E.activate_evaluator(root, "mock-v1")
    (root / "data/canonical/manifest.json").parent.mkdir(parents=True)
    (root / "data/canonical/manifest.json").write_text("{}\n", encoding="utf-8")
    commit_all(root, "touch protected data")
    with pytest.raises(E.ExperimentError, match="protected paths changed"):
        E.score(root, exp_id, candidate)


def test_evaluator_rotation_preserves_version_identity_and_exposure(tmp_path: Path) -> None:
    root, candidate, exp_id, paths = make_repo(tmp_path)
    E.activate_evaluator(root, "mock-v1")
    first = E.score(root, exp_id, candidate)
    E.retire_evaluator(root, "mock-v1")
    E.activate_evaluator(root, "mock-v2")
    second_candidate = Path(
        E.prepare_candidate(root, exp_id, "weather-probabilities", "v1", paths)[
            "candidate_manifest"
        ]
    )
    second = E.score(root, exp_id, second_candidate)
    exposure = E.evaluator_exposure(root)
    assert first["evaluator_version"] == "mock-v1"
    assert second["evaluator_version"] == "mock-v2"
    assert exposure["versions"]["mock-v1"]["retired"] is True
    assert exposure["versions"]["mock-v1"]["exposures"] == 1
    assert exposure["versions"]["mock-v1"]["first_exposed_at"].endswith("Z")
    assert exposure["versions"]["mock-v2"]["retired"] is False
    assert exposure["versions"]["mock-v2"]["exposures"] == 1
    assert exposure["versions"]["mock-v2"]["first_exposed_at"].endswith("Z")
    with pytest.raises(E.ExperimentError, match="cannot be reactivated"):
        E.activate_evaluator(root, "mock-v1")


def test_candidate_rejects_extra_fields_to_keep_sealed_request_secret_free(tmp_path: Path) -> None:
    root, candidate, exp_id, _ = make_repo(tmp_path)
    E.activate_evaluator(root, "mock-v1")
    payload = json.loads(candidate.read_text(encoding="utf-8"))
    payload["secret"] = "do-not-store"
    write_json(candidate, payload)
    with pytest.raises(E.ExperimentError, match="unexpected or missing"):
        E.score(root, exp_id, candidate)


def test_derived_report_allowed_but_evaluator_code_protected(tmp_path: Path) -> None:
    root, _, exp_id, paths = make_repo(tmp_path)
    report = root / "reports/research/new_experiment/result.json"
    write_json(report, {"derived": True})
    commit_all(root, "derived report")
    decl = E.validate_declaration(E.load_json(root / f"experiments/registry/{exp_id}.json"), exp_id)
    E.require_git_contract(root, decl)
    E.prepare_candidate(root, exp_id, "weather-probabilities", "v1", paths)

    evaluator = root / "scripts/evaluation/hidden_evaluator.py"
    evaluator.parent.mkdir(parents=True, exist_ok=True)
    evaluator.write_text("print('changed')\n", encoding="utf-8")
    commit_all(root, "change evaluator")
    with pytest.raises(E.ExperimentError, match="protected paths changed"):
        E.require_git_contract(root, decl)


def test_concurrent_duplicate_submission_cannot_bypass_budget(tmp_path: Path) -> None:
    root, candidate, exp_id, _ = make_repo(tmp_path, budget=1)
    E.activate_evaluator(root, "mock-v1")

    def attempt() -> str:
        try:
            E.score(root, exp_id, candidate)
            return "scored"
        except E.ExperimentError as exc:
            return str(exc)

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(lambda _: attempt(), range(2)))
    assert outcomes.count("scored") == 1
    assert any(
        "budget exhausted" in outcome or "out of sequence" in outcome
        for outcome in outcomes
        if outcome != "scored"
    )
    with E.db_connect(root) as conn:
        count = conn.execute(
            "SELECT request_count FROM experiments WHERE experiment_id=?", (exp_id,)
        ).fetchone()[0]
    assert count == 1


def test_freeze_anchors_development_preregistration_before_sealed_score(tmp_path: Path) -> None:
    root, _, exp_id, paths = make_repo(tmp_path)
    frozen = E.freeze_declaration(root, exp_id)
    assert frozen["frozen"] is True
    path = root / f"experiments/registry/{exp_id}.json"
    changed = json.loads(path.read_text(encoding="utf-8"))
    changed["hypothesis"] = "changed after visible development score"
    write_json(path, changed)
    commit_all(root, "drift after development score")
    with pytest.raises(E.ExperimentError, match="use a new experiment_id"):
        E.prepare_candidate(root, exp_id, "weather-probabilities", "v1", paths)

    new_id = "exp-test-v2"
    new_base = run(root, "rev-parse", "HEAD")
    write_json(root / f"experiments/registry/{new_id}.json", declaration(new_id, new_base))
    commit_all(root, "new experiment id for changed hypothesis")
    prepared = E.prepare_candidate(root, new_id, "weather-probabilities", "v1", paths)
    assert prepared["candidate"]["experiment_id"] == new_id


def test_experiment_id_rejects_path_traversal(tmp_path: Path) -> None:
    root, _, _, _ = make_repo(tmp_path)
    with pytest.raises(E.ExperimentError, match="safe slug"):
        E.declaration_path(root, "../escape")
