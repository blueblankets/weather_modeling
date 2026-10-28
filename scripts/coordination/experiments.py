#!/usr/bin/env python3
"""Small fail-closed experiment preregistration and mock sealed-evaluation CLI."""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


REQUIRED_FIELDS = (
    "experiment_id",
    "owner",
    "base_commit",
    "branch",
    "hypothesis",
    "candidate_family",
    "new_information",
    "allowed_datasets",
    "uses_market_prices",
    "produces_market_probabilities",
    "produces_trade_decisions",
    "causal_availability_rules",
    "training_interval",
    "development_folds",
    "primary_metric",
    "baseline",
    "safety_checks",
    "stop_conditions",
    "search_limit",
    "sealed_submission_budget",
    "output_type",
)
DEFAULT_PROTECTED = (
    "data/**/manifest*.json",
    "data/**/*MANIFEST*.json",
    "configs/intraday_settlement_window_rules_v1.json",
    "configs/intraday_dual_target_labels_v1.json",
    "configs/intraday_kalshi_settlement_rule_audit_v1.json",
    "configs/intraday_probability_model_v5_*.json",
    "configs/kalshi_klax_model_contract_evaluator_v*.json",
    "reports/research/intraday_dual_target_labels_v1/MANIFEST_V1.json",
    "reports/research/full_history_c1_baseline_v1/scored/folds.json",
    "reports/research/full_history_c1_baseline_v1/scored/manifest.json",
    "reports/research/full_history_feature_mechanisms_v1/scored/**",
    "reports/research/intraday_probability_model_v5_*/folds.json",
    "reports/research/weather_vs_kalshi_authoritative_benchmark_v1/BENCHMARK.json",
    "scripts/evaluation/**",
    "scripts/research/evaluate_full_history_c1_*.py",
    "scripts/research/evaluate_kalshi_klax_model_contract_v*.py",
    "scripts/research/kalshi_klax_model_contract_evaluator_v*_core.py",
    "src/kalshi_weather_agent/evaluation/**",
    "scripts/coordination/experiments.py",
    "configs/coordination/protected_paths.json",
    "experiments/registry/**",
)
MANIFEST_KINDS = ("code", "config", "data")
EXPERIMENT_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


class ExperimentError(RuntimeError):
    pass


def canonical_bytes(value: Any) -> bytes:
    return (
        json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n"
    ).encode()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def load_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ExperimentError(f"cannot read JSON {path}: {exc}") from exc


def git(root: Path, *args: str, check: bool = True) -> str:
    proc = subprocess.run(
        ["git", *args], cwd=root, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE
    )
    if check and proc.returncode:
        raise ExperimentError(proc.stderr.strip() or f"git {' '.join(args)} failed")
    return proc.stdout.strip()


def repo_root(root: str | None) -> Path:
    candidate = Path(root or os.getcwd()).resolve()
    return Path(git(candidate, "rev-parse", "--show-toplevel")).resolve()


def coordination_dir(root: Path) -> Path:
    common = Path(git(root, "rev-parse", "--git-common-dir"))
    if not common.is_absolute():
        common = (root / common).resolve()
    path = common / "coordination"
    path.mkdir(parents=True, exist_ok=True)
    return path


def atomic_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=path.name + ".", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(canonical_bytes(value))
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, path)
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)


def declaration_path(root: Path, experiment_id: str) -> Path:
    if not EXPERIMENT_ID_RE.fullmatch(experiment_id):
        raise ExperimentError(
            "experiment_id must be a safe slug using letters, numbers, dot, underscore, or hyphen"
        )
    return root / "experiments" / "registry" / f"{experiment_id}.json"


def validate_declaration(data: Any, expected_id: str | None = None) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise ExperimentError("declaration must be a JSON object")
    missing = [key for key in REQUIRED_FIELDS if key not in data]
    if missing:
        raise ExperimentError("declaration missing required fields: " + ", ".join(missing))
    if expected_id is not None and data["experiment_id"] != expected_id:
        raise ExperimentError("experiment_id does not match registry filename/request")
    if not isinstance(data.get("experiment_id"), str) or not EXPERIMENT_ID_RE.fullmatch(
        data["experiment_id"]
    ):
        raise ExperimentError(
            "experiment_id must be a safe slug using letters, numbers, dot, underscore, or hyphen"
        )
    for key in (
        "experiment_id",
        "owner",
        "base_commit",
        "branch",
        "hypothesis",
        "candidate_family",
        "new_information",
        "causal_availability_rules",
        "training_interval",
        "primary_metric",
        "baseline",
        "output_type",
    ):
        if not isinstance(data[key], str) or not data[key].strip():
            raise ExperimentError(f"{key} must be a non-empty string")
    for key in ("allowed_datasets", "development_folds", "safety_checks", "stop_conditions"):
        if not isinstance(data[key], list) or not data[key]:
            raise ExperimentError(f"{key} must be a non-empty list")
    for key in ("uses_market_prices", "produces_market_probabilities", "produces_trade_decisions"):
        if type(data[key]) is not bool:
            raise ExperimentError(f"{key} must be boolean")
    for key in ("search_limit", "sealed_submission_budget"):
        if type(data[key]) is not int or data[key] < 1:
            raise ExperimentError(f"{key} must be a positive integer")
    return data


def require_clean(root: Path) -> None:
    if git(root, "status", "--porcelain"):
        raise ExperimentError("working tree must be clean before sealed scoring")


def require_committed_declaration(root: Path, path: Path) -> bytes:
    try:
        rel = path.resolve().relative_to(root).as_posix()
    except ValueError as exc:
        raise ExperimentError("declaration must live inside repository") from exc
    local = path.read_bytes()
    head = subprocess.run(
        ["git", "show", f"HEAD:{rel}"], cwd=root, stdout=subprocess.PIPE, stderr=subprocess.PIPE
    )
    if head.returncode:
        raise ExperimentError("declaration must be committed at HEAD before scoring")
    if head.stdout != local:
        raise ExperimentError("local declaration bytes differ from committed HEAD declaration")
    return local


def require_committed_file(root: Path, path: Path, label: str) -> bytes:
    try:
        rel = path.resolve().relative_to(root).as_posix()
    except ValueError as exc:
        raise ExperimentError(f"{label} must live inside repository") from exc
    local = path.read_bytes()
    head = subprocess.run(
        ["git", "show", f"HEAD:{rel}"], cwd=root, stdout=subprocess.PIPE, stderr=subprocess.PIPE
    )
    if head.returncode or head.stdout != local:
        raise ExperimentError(f"{label} must match committed HEAD bytes")
    return local


def protected_globs(root: Path) -> list[str]:
    path = root / "configs" / "coordination" / "protected_paths.json"
    if not path.exists():
        return list(DEFAULT_PROTECTED)
    data = load_json(path)
    globs = data.get("protected_globs") if isinstance(data, dict) else None
    if not isinstance(globs, list) or not globs or not all(isinstance(x, str) and x for x in globs):
        raise ExperimentError("protected_paths.json must contain non-empty protected_globs")
    return globs


def require_git_contract(root: Path, declaration: dict[str, Any]) -> None:
    require_clean(root)
    branch = git(root, "branch", "--show-current")
    if branch != declaration["branch"]:
        raise ExperimentError(
            f"branch mismatch: declaration={declaration['branch']} current={branch}"
        )
    if not branch.startswith("codex/"):
        raise ExperimentError("sealed scoring requires a codex/ experiment branch")
    base = declaration["base_commit"]
    if subprocess.run(["git", "merge-base", "--is-ancestor", base, "HEAD"], cwd=root).returncode:
        raise ExperimentError("base_commit is not an ancestor of HEAD")
    changed = git(root, "diff", "--name-only", f"{base}..HEAD").splitlines()
    registry_rel = f"experiments/registry/{declaration['experiment_id']}.json"
    violations = [
        p
        for p in changed
        if p != registry_rel
        and any(fnmatch.fnmatchcase(p, pattern) for pattern in protected_globs(root))
    ]
    if violations:
        raise ExperimentError(
            "protected paths changed since base_commit: " + ", ".join(sorted(violations))
        )


def validate_candidate(root: Path, candidate: Any, experiment_id: str) -> dict[str, Any]:
    if not isinstance(candidate, dict):
        raise ExperimentError("candidate submission must be a JSON object")
    allowed = {
        "experiment_id",
        "git_commit",
        "git_status_clean",
        "manifests",
        "prediction_interface",
        "prediction_version",
        "eval_request_count",
        "timestamp",
    }
    if set(candidate) != allowed:
        raise ExperimentError("candidate manifest has unexpected or missing fields")
    if candidate["experiment_id"] != experiment_id:
        raise ExperimentError("candidate experiment_id mismatch")
    if candidate["git_status_clean"] is not True:
        raise ExperimentError("candidate must attest a clean git status")
    if type(candidate["eval_request_count"]) is not int or candidate["eval_request_count"] < 1:
        raise ExperimentError("candidate eval_request_count must be a positive integer")
    for key in ("prediction_interface", "prediction_version"):
        if not isinstance(candidate.get(key), str) or not candidate[key].strip():
            raise ExperimentError(f"candidate {key} must be a non-empty string")
    manifests = candidate.get("manifests")
    if not isinstance(manifests, dict):
        raise ExperimentError("candidate manifests object is required")
    for kind in MANIFEST_KINDS:
        entries = manifests.get(kind)
        if not isinstance(entries, list) or not entries:
            raise ExperimentError(f"candidate manifests.{kind} must be a non-empty list")
        for entry in entries:
            if not isinstance(entry, dict) or set(entry) != {"path", "sha256"}:
                raise ExperimentError(
                    f"each {kind} manifest binding must contain only path and sha256"
                )
            path = (root / entry["path"]).resolve()
            try:
                path.relative_to(root)
            except ValueError as exc:
                raise ExperimentError("manifest path escapes repository") from exc
            if not path.is_file():
                raise ExperimentError(f"manifest does not exist: {entry['path']}")
            actual = sha256_bytes(path.read_bytes())
            if actual != entry["sha256"]:
                raise ExperimentError(f"manifest sha256 mismatch: {entry['path']}")
            rel = path.relative_to(root).as_posix()
            if subprocess.run(["git", "cat-file", "-e", f"HEAD:{rel}"], cwd=root).returncode:
                raise ExperimentError(f"manifest must be committed at HEAD: {rel}")
    return candidate


def db_connect(root: Path) -> sqlite3.Connection:
    path = coordination_dir(root) / "ledger.sqlite3"
    conn = sqlite3.connect(path, timeout=30, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS experiments (
            experiment_id TEXT PRIMARY KEY, declaration_sha256 TEXT NOT NULL,
            request_count INTEGER NOT NULL, sealed_submission_budget INTEGER NOT NULL,
            last_submission_json TEXT
        );
        CREATE TABLE IF NOT EXISTS evaluator_versions (
            version TEXT PRIMARY KEY, retired INTEGER NOT NULL DEFAULT 0,
            exposures INTEGER NOT NULL DEFAULT 0, first_exposed_at TEXT
        );
        CREATE TABLE IF NOT EXISTS evaluator_state (
            singleton INTEGER PRIMARY KEY CHECK(singleton=1), active_version TEXT
        );
        INSERT OR IGNORE INTO evaluator_state(singleton, active_version) VALUES (1, NULL);
    """)
    return conn


def next_request_count(root: Path, experiment_id: str) -> int:
    with db_connect(root) as conn:
        row = conn.execute(
            "SELECT request_count FROM experiments WHERE experiment_id=?", (experiment_id,)
        ).fetchone()
        return (int(row[0]) if row else 0) + 1


def require_frozen_identity(root: Path, experiment_id: str, declaration_hash: str) -> None:
    with db_connect(root) as conn:
        row = conn.execute(
            "SELECT declaration_sha256 FROM experiments WHERE experiment_id=?", (experiment_id,)
        ).fetchone()
    if row and row[0] != declaration_hash:
        raise ExperimentError(
            "preregistration changed after scoring/freeze; use a new experiment_id"
        )


def freeze_declaration(root: Path, experiment_id: str) -> dict[str, Any]:
    path = declaration_path(root, experiment_id)
    declaration = validate_declaration(load_json(path), experiment_id)
    committed = require_committed_declaration(root, path)
    require_git_contract(root, declaration)
    declaration_hash = sha256_bytes(committed)
    with db_connect(root) as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT declaration_sha256 FROM experiments WHERE experiment_id=?", (experiment_id,)
        ).fetchone()
        if row and row[0] != declaration_hash:
            raise ExperimentError(
                "preregistration changed after scoring/freeze; use a new experiment_id"
            )
        conn.execute(
            """INSERT OR IGNORE INTO experiments
                        (experiment_id,declaration_sha256,request_count,sealed_submission_budget,last_submission_json)
                        VALUES(?,?,0,?,NULL)""",
            (experiment_id, declaration_hash, declaration["sealed_submission_budget"]),
        )
        conn.commit()
    return {"experiment_id": experiment_id, "frozen": True, "declaration_sha256": declaration_hash}


def prepare_candidate(
    root: Path,
    experiment_id: str,
    prediction_interface: str,
    prediction_version: str,
    paths_by_kind: dict[str, list[str]],
    output: Path | None = None,
) -> dict[str, Any]:
    decl_path = declaration_path(root, experiment_id)
    declaration = validate_declaration(load_json(decl_path), experiment_id)
    committed = require_committed_declaration(root, decl_path)
    require_git_contract(root, declaration)
    require_frozen_identity(root, experiment_id, sha256_bytes(committed))
    manifests: dict[str, list[dict[str, str]]] = {}
    for kind in MANIFEST_KINDS:
        paths = paths_by_kind.get(kind, [])
        if not paths:
            raise ExperimentError(f"at least one --{kind}-manifest is required")
        manifests[kind] = []
        for raw in paths:
            path = (root / raw).resolve()
            if not path.is_file():
                raise ExperimentError(f"manifest does not exist: {raw}")
            rel = path.relative_to(root).as_posix()
            require_committed_file(root, path, f"{kind} manifest")
            manifests[kind].append({"path": rel, "sha256": sha256_bytes(path.read_bytes())})
    commit = git(root, "rev-parse", "HEAD")
    request_count = next_request_count(root, experiment_id)
    candidate = {
        "experiment_id": experiment_id,
        "git_commit": commit,
        "git_status_clean": True,
        "manifests": manifests,
        "prediction_interface": prediction_interface,
        "prediction_version": prediction_version,
        "eval_request_count": request_count,
        "timestamp": git(root, "show", "-s", "--format=%cI", "HEAD"),
    }
    if output is None:
        output = coordination_dir(root) / "candidates" / f"{experiment_id}-{request_count}.json"
    atomic_json(output, candidate)
    return {"candidate_manifest": str(output), "candidate": candidate}


def activate_evaluator(root: Path, version: str) -> dict[str, Any]:
    with db_connect(root) as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT retired FROM evaluator_versions WHERE version=?", (version,)
        ).fetchone()
        if row and row[0]:
            raise ExperimentError("retired evaluator versions cannot be reactivated")
        conn.execute("INSERT OR IGNORE INTO evaluator_versions(version) VALUES (?)", (version,))
        conn.execute("UPDATE evaluator_state SET active_version=? WHERE singleton=1", (version,))
        conn.commit()
    return {"active_version": version}


def retire_evaluator(root: Path, version: str) -> dict[str, Any]:
    with db_connect(root) as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT 1 FROM evaluator_versions WHERE version=?", (version,)
        ).fetchone()
        if not row:
            raise ExperimentError("unknown evaluator version")
        conn.execute("UPDATE evaluator_versions SET retired=1 WHERE version=?", (version,))
        conn.execute(
            "UPDATE evaluator_state SET active_version=NULL WHERE singleton=1 AND active_version=?",
            (version,),
        )
        conn.commit()
    return {"retired_version": version}


def evaluator_exposure(root: Path) -> dict[str, Any]:
    with db_connect(root) as conn:
        active = conn.execute(
            "SELECT active_version FROM evaluator_state WHERE singleton=1"
        ).fetchone()[0]
        rows = conn.execute(
            "SELECT version, retired, exposures, first_exposed_at FROM evaluator_versions ORDER BY version"
        ).fetchall()
    return {
        "active_version": active,
        "versions": {
            row["version"]: {
                "retired": bool(row["retired"]),
                "exposures": row["exposures"],
                "first_exposed_at": row["first_exposed_at"],
            }
            for row in rows
        },
    }


def score(root: Path, experiment_id: str, candidate_path: Path) -> dict[str, Any]:
    decl_path = declaration_path(root, experiment_id)
    if not decl_path.is_file():
        raise ExperimentError(f"missing preregistration: {decl_path.relative_to(root)}")
    declaration = validate_declaration(load_json(decl_path), experiment_id)
    committed = require_committed_declaration(root, decl_path)
    require_git_contract(root, declaration)
    candidate = validate_candidate(root, load_json(candidate_path), experiment_id)
    declaration_hash = sha256_bytes(committed)
    commit = git(root, "rev-parse", "HEAD")
    timestamp = git(root, "show", "-s", "--format=%cI", "HEAD")
    if candidate["git_commit"] != commit or candidate["timestamp"] != timestamp:
        raise ExperimentError("candidate manifest is not bound to current HEAD identity")
    candidate_hash = sha256_bytes(canonical_bytes(candidate))
    with db_connect(root) as conn:
        conn.execute("BEGIN IMMEDIATE")
        entry = conn.execute(
            "SELECT * FROM experiments WHERE experiment_id=?", (experiment_id,)
        ).fetchone()
        if entry and entry["declaration_sha256"] != declaration_hash:
            raise ExperimentError("preregistration changed after first sealed score")
        request_count = int(entry["request_count"] if entry else 0)
        if request_count >= declaration["search_limit"]:
            raise ExperimentError("search/scoring attempt budget exhausted")
        if request_count >= declaration["sealed_submission_budget"]:
            raise ExperimentError("sealed submission budget exhausted")
        request_number = request_count + 1
        if candidate["eval_request_count"] != request_number:
            raise ExperimentError("candidate eval_request_count is stale or out of sequence")
        version = conn.execute(
            "SELECT active_version FROM evaluator_state WHERE singleton=1"
        ).fetchone()[0]
        version_state = (
            conn.execute("SELECT * FROM evaluator_versions WHERE version=?", (version,)).fetchone()
            if version
            else None
        )
        if not version_state or version_state["retired"]:
            raise ExperimentError("no active evaluator version")
        seed = sha256_bytes(f"{experiment_id}|{version}|{candidate_hash}".encode())
        aggregate_score = round(int(seed[:12], 16) / float(16**12 - 1), 6)
        submission = {"candidate_sha256": candidate_hash, "evaluator_version": version, **candidate}
        conn.execute(
            """INSERT INTO experiments(experiment_id,declaration_sha256,request_count,sealed_submission_budget,last_submission_json)
                        VALUES(?,?,?,?,?) ON CONFLICT(experiment_id) DO UPDATE SET request_count=excluded.request_count,
                        sealed_submission_budget=excluded.sealed_submission_budget,last_submission_json=excluded.last_submission_json""",
            (
                experiment_id,
                declaration_hash,
                request_number,
                declaration["sealed_submission_budget"],
                json.dumps(submission, sort_keys=True),
            ),
        )
        exposed_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        conn.execute(
            """UPDATE evaluator_versions SET exposures=exposures+1,
                        first_exposed_at=COALESCE(first_exposed_at, ?) WHERE version=?""",
            (exposed_at, version),
        )
        conn.commit()
    result = {
        "experiment_id": experiment_id,
        "evaluator_version": version,
        "request_number": request_number,
        "primary_metric": declaration["primary_metric"],
        "aggregate_score": aggregate_score,
        "output_type": declaration["output_type"],
    }
    return result


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-root", help="repository root (defaults to current repository)")
    sub = parser.add_subparsers(dest="command", required=True)
    validate = sub.add_parser("validate", help="validate a preregistration JSON")
    validate.add_argument("experiment_id")
    freeze = sub.add_parser(
        "freeze", help="anchor preregistration before the first visible development score"
    )
    freeze.add_argument("experiment_id")
    prepare = sub.add_parser("prepare", help="emit a deterministic standalone candidate manifest")
    prepare.add_argument("experiment_id")
    prepare.add_argument("--prediction-interface", required=True)
    prepare.add_argument("--prediction-version", required=True)
    for kind in MANIFEST_KINDS:
        prepare.add_argument(f"--{kind}-manifest", action="append", required=True)
    prepare.add_argument(
        "--output", help="output path; defaults under .git/coordination/candidates"
    )
    submit = sub.add_parser(
        "mock-evaluate",
        aliases=["submit", "score"],
        help="evaluate a prepared candidate with bounded mock aggregates",
    )
    submit.add_argument("experiment_id")
    submit.add_argument("candidate_json")
    evaluator = sub.add_parser("evaluator", help="manage mock evaluator versions")
    evaluator_sub = evaluator.add_subparsers(dest="evaluator_command", required=True)
    activate = evaluator_sub.add_parser("activate")
    activate.add_argument("version")
    retire = evaluator_sub.add_parser("retire")
    retire.add_argument("version")
    evaluator_sub.add_parser("exposure")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        root = repo_root(args.repo_root)
        if args.command == "validate":
            path = declaration_path(root, args.experiment_id)
            declaration = validate_declaration(load_json(path), args.experiment_id)
            result = {
                "valid": True,
                "experiment_id": declaration["experiment_id"],
                "path": path.relative_to(root).as_posix(),
            }
        elif args.command == "freeze":
            result = freeze_declaration(root, args.experiment_id)
        elif args.command == "prepare":
            result = prepare_candidate(
                root,
                args.experiment_id,
                args.prediction_interface,
                args.prediction_version,
                {kind: getattr(args, f"{kind}_manifest") for kind in MANIFEST_KINDS},
                Path(args.output).resolve() if args.output else None,
            )
        elif args.command in ("mock-evaluate", "submit", "score"):
            result = score(root, args.experiment_id, Path(args.candidate_json).resolve())
        elif args.evaluator_command == "activate":
            result = activate_evaluator(root, args.version)
        elif args.evaluator_command == "retire":
            result = retire_evaluator(root, args.version)
        else:
            result = evaluator_exposure(root)
        sys.stdout.buffer.write(canonical_bytes(result))
        return 0
    except (ExperimentError, OSError) as exc:
        sys.stderr.buffer.write(canonical_bytes({"valid": False, "error": str(exc)}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
