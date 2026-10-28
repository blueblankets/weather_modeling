"""An actual two-worktree local integration smoke for the coordination boundary.

The mock evaluator exercises control flow only; it never handles sealed data.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path


PROJECT = Path(__file__).resolve().parents[1]
BOARD = PROJECT / "scripts" / "coordination" / "board.py"
EXPERIMENTS = PROJECT / "scripts" / "coordination" / "experiments.py"


def command(cwd: Path, *args: str, ok: bool = True) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(args, cwd=cwd, text=True, capture_output=True, check=False)
    if ok:
        assert result.returncode == 0, (args, result.stdout, result.stderr)
    return result


def write_json(path: Path, value: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # Git on Windows normalizes CRLF; the submit gate checks exact committed bytes.
    path.write_bytes((json.dumps(value, indent=2) + "\n").encode("utf-8"))


def declaration(experiment_id: str, base_commit: str) -> dict[str, object]:
    return {
        "experiment_id": experiment_id,
        "owner": "agent-a",
        "base_commit": base_commit,
        "branch": "codex/smoke-agent-a",
        "hypothesis": "A harmless synthetic feature changes aggregate mock score",
        "candidate_family": "synthetic-fixture-probability",
        "new_information": "a fixed dummy value, never production evidence",
        "allowed_datasets": ["synthetic-no-labels"],
        "uses_market_prices": False,
        "produces_market_probabilities": True,
        "produces_trade_decisions": False,
        "causal_availability_rules": "synthetic inputs have no decision times",
        "training_interval": "synthetic fixture, no dates",
        "development_folds": ["synthetic-fold-only"],
        "primary_metric": "mock_aggregate_only",
        "baseline": "synthetic baseline",
        "safety_checks": ["synthetic fold integrity", "no production trading"],
        "stop_conditions": ["no meaningful candidate outcome"],
        "search_limit": 1,
        "sealed_submission_budget": 1,
        "output_type": "probabilities",
    }


def test_two_worktree_to_mock_aggregate_to_archived_board(tmp_path: Path) -> None:
    """Two clients share state, but only the owner can submit a clean candidate."""
    seed = tmp_path / "seed"
    seed.mkdir()
    command(seed, "git", "init", "-b", "main")
    command(seed, "git", "config", "user.name", "Smoke")
    command(seed, "git", "config", "user.email", "smoke@example.invalid")
    (seed / "README.md").write_text("synthetic integration test\n", encoding="utf-8")
    command(seed, "git", "add", "README.md")
    command(seed, "git", "commit", "-m", "initial baseline")
    base_commit = command(seed, "git", "rev-parse", "HEAD").stdout.strip()

    owner = tmp_path / "agent-a"
    challenger = tmp_path / "agent-b"
    command(seed, "git", "worktree", "add", "-b", "codex/smoke-agent-a", str(owner), "main")
    command(seed, "git", "worktree", "add", "-b", "codex/smoke-agent-b", str(challenger), "main")

    board_a = (sys.executable, str(BOARD))
    board_b = (sys.executable, str(BOARD))
    board_path_a = command(owner, *board_a, "init").stdout.strip()
    board_path_b = command(challenger, *board_b, "init").stdout.strip()
    assert board_path_a == board_path_b
    assert board_path_a.endswith("board.sqlite3")

    assert "created #1" in command(owner, *board_a, "create", "synthetic test").stdout
    assert "synthetic test" in command(challenger, *board_b, "list").stdout
    assert "claimed #1" in command(owner, *board_a, "claim", "1", "agent-a").stdout
    denied = command(challenger, *board_b, "claim", "1", "agent-b", ok=False)
    assert denied.returncode != 0 and "unavailable" in denied.stderr
    command(
        owner,
        *board_a,
        "status",
        "1",
        "implementing",
        "--branch",
        "codex/smoke-agent-a",
        "--base-commit",
        base_commit,
        "--experiment-id",
        "synthetic-001",
    )

    write_json(
        owner / "experiments/registry/synthetic-001.json", declaration("synthetic-001", base_commit)
    )
    manifests: dict[str, list[dict[str, str]]] = {}
    for kind in ("code", "config", "data"):
        path = owner / f"fixture/{kind}.json"
        write_json(path, {"kind": kind, "synthetic": True})
        manifests[kind] = [
            {
                "path": path.relative_to(owner).as_posix(),
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            }
        ]
    command(owner, "git", "add", ".")
    command(owner, "git", "commit", "-m", "preregister synthetic candidate")
    candidate_commit = command(owner, "git", "rev-parse", "HEAD").stdout.strip()

    evaluator = (sys.executable, str(EXPERIMENTS), "--repo-root", str(owner))
    command(owner, *evaluator, "validate", "synthetic-001")
    command(owner, *evaluator, "evaluator", "activate", "promotion_v1")
    prepared = command(
        owner,
        *evaluator,
        "prepare",
        "synthetic-001",
        "--prediction-interface",
        "synthetic-probability-interface",
        "--prediction-version",
        "mock-v1",
        "--code-manifest",
        manifests["code"][0]["path"],
        "--config-manifest",
        manifests["config"][0]["path"],
        "--data-manifest",
        manifests["data"][0]["path"],
    )
    manifest = json.loads(prepared.stdout)
    assert manifest["candidate"]["git_commit"] == candidate_commit
    assert manifest["candidate"]["eval_request_count"] == 1
    assert Path(manifest["candidate_manifest"]).is_file()
    result = command(
        owner, *evaluator, "mock-evaluate", "synthetic-001", manifest["candidate_manifest"]
    )
    aggregate = json.loads(result.stdout)
    assert aggregate["experiment_id"] == "synthetic-001"
    assert aggregate["evaluator_version"] == "promotion_v1"
    assert "aggregate_score" in aggregate
    assert not ({"labels", "dates", "predictions", "row_errors"} & aggregate.keys())

    command(
        owner, *board_a, "status", "1", "development_scored", "--result-commit", candidate_commit
    )
    command(
        challenger,
        *board_b,
        "message",
        "1",
        "agent-b",
        "Verified synthetic aggregate response only",
    )
    command(owner, *board_a, "attach", "1", f"git:{candidate_commit}")
    output = owner / "board_snapshot.md"
    command(owner, *board_a, "export", "--output", str(output))
    snapshot = output.read_text(encoding="utf-8")
    assert "synthetic-001" in snapshot
    assert candidate_commit in snapshot
    assert "Verified synthetic aggregate response" in snapshot
    assert "labels" not in snapshot and "row_errors" not in snapshot
