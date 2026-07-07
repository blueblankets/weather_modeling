"""
kanban_supervisor.py
====================
Polls the Kanban board and creates one research-arc task only when the board
has no active work.

Important: workers must not create successor tasks. The supervisor is the only
component allowed to seed a new autonomous research task, and it does so only
when the board is empty. Time-gated operational work belongs in cron/Task
Scheduler, not in ready Kanban tasks with natural-language "run later" text.

Usage:
  .venv/Scripts/python scripts/maintenance/kanban_supervisor.py

Run as a background process:
  .venv/Scripts/python scripts/maintenance/kanban_supervisor.py --daemon
"""

import os
import subprocess
import sys
import time
from datetime import datetime

ROOT = r"E:\Projects\kalshi_weather_agent_loops"
CLEAN_TEMP = r"C:\Users\Marcus\AppData\Local\Temp\hermes-kanban"
POLL_INTERVAL_SECONDS = 600  # 10 minutes
WORKSPACE = r"dir:E:\Projects\kalshi_weather_agent_loops"
ACTIVE_STATUSES = {"todo", "ready", "running", "pending", "scheduled", "blocked"}

RESEARCH_ARC_BODY = """Read MASTER_PROMPT.md, LOOP_STATE.md, RESEARCH_DIRECTIONS.md, and NEXT_ACTIONS.md before doing anything else.

You are a single-agent Kalshi weather research-arc worker. Your job is NOT to run a short status cycle. Your job is to carry one coherent research arc as far as possible inside this one task: choose a research mode, write a research brief, inspect prior work, design or refine the experiment, implement the analysis, run validation/tests, document results, update strategy/resource notes, commit coherent changes, and push to origin/main. Use .venv/Scripts/python.exe for Python.

ABSOLUTE LOOP RULES:
1. Do not create successor Kanban tasks. No handoff task, no vNext task, no "run after" task.
2. Do not use natural-language scheduling. Text like "run after 05:30 UTC" does not schedule anything. If something truly must happen later, put it in Windows Task Scheduler/cron or use Hermes kanban schedule explicitly, then continue with research or complete.
3. Operational monitoring is not a research arc. Settlement checks, fresh EV scans, price monitoring, event-availability checks, paper-trade status checks, and peak-heating watches are context only unless they directly support a new hypothesis test.
4. Default to a NEW DIRECTION from NEXT_ACTIONS.md. Only refine or revive a prior strategy after naming the new evidence, mechanism, dataset, market regime, or failed assumption that justifies returning to it.
5. Before coding, backtesting, refreshing live EV, or checking paper-trade status, create/update a research brief and source_register.md in the relevant strategy/report/resource path. You may start from resources/research_brief_template.md.
6. Source-register quota: New Direction requires at least 15 substantive sources and should target 25-30 for broad topics; Prior Strategy Refinement requires at least 8; Strategy Revival requires at least 10 including the old strategy notes and the new evidence trigger. Each source entry must include URL/path, source type, why it matters, extracted claim/fact, reliability caveat, and implication for the hypothesis. At least five sources must be mechanism/settlement/meteorology/microstructure/data-generation sources, and at least three must challenge or complicate the hypothesis.
7. Do not count duplicate pages, search snippets, generic landing pages, raw price checks, unchanged EV scans, or sources that do not change the brief. If the quota cannot be met, explicitly justify the shortfall and deepen local repo/data review instead.
8. A completed task must contain a real research result: new hypothesis tested, existing strategy materially improved, strategy rejected with evidence, or durable research artifact created. "Fresh EV scan unchanged" is not completion.
9. Block only for missing credentials, live trading authorization, destructive action approval, or three repeated unrecoverable failures. Do not block because a timer has not fired.

Completion checklist before marking done:
- State the selected mode: New Direction, Prior Strategy Refinement, or Strategy Revival.
- Identify the hypothesis/research question pursued.
- Link or name the research brief created/updated.
- Link or name the source_register.md created/updated and report source counts by category.
- Record what prior strategy/resource files were read.
- Save analysis outputs in the appropriate strategy/report/resource path.
- Update status.md / experiment_log.md / LOOP_STATE.md / NEXT_ACTIONS.md as applicable.
- Run relevant validation or explain why no validation was possible.
- Commit and push coherent changes.
- Do NOT create a successor task.
"""


def run_hermes(args):
    """Run a Hermes command and return stdout, stderr, returncode."""
    env = os.environ.copy()
    os.makedirs(CLEAN_TEMP, exist_ok=True)
    env["TMP"] = CLEAN_TEMP
    env["TEMP"] = CLEAN_TEMP

    cmd = ["hermes"] + args
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=120,
            cwd=ROOT,
            env=env,
        )
        return result.stdout, result.stderr, result.returncode
    except subprocess.TimeoutExpired:
        return "", "TIMEOUT", -1
    except FileNotFoundError:
        return "", "hermes command not found", -1


def get_board_status():
    """Check the Kanban board for active work."""
    stdout, stderr, rc = run_hermes(["kanban", "list"])
    if rc != 0:
        print(f"[{timestamp()}] Failed to read board: {stderr[:200]}")
        return None, []

    tasks = []
    has_active = False
    for raw_line in stdout.strip().split("\n"):
        line = raw_line.strip()
        if not line:
            continue
        parts = line.split()
        if len(parts) < 4:
            continue

        task_id = parts[1]
        status = parts[2]
        name = " ".join(parts[3:])
        tasks.append({"id": task_id, "status": status, "name": name})

        if status in ACTIVE_STATUSES:
            has_active = True

    return has_active, tasks


def create_research_arc_task():
    """Create one long-running research-arc task."""
    stdout, stderr, rc = run_hermes([
        "kanban", "create", "Full Kalshi weather research arc (no successor handoff)",
        "--body", RESEARCH_ARC_BODY,
        "--workspace", WORKSPACE,
        "--goal", "--goal-max-turns", "200",
        "--assignee", "default",
    ])

    if rc == 0:
        for line in stdout.split("\n"):
            if "created" in line.lower() or "task" in line.lower():
                task_id = line.split()[1] if len(line.split()) > 1 else "unknown"
                print(f"[{timestamp()}] Created research-arc task: {task_id}")
                return task_id
        print(f"[{timestamp()}] Created task (output: {stdout[:200]})")
    else:
        print(f"[{timestamp()}] Failed to create task: {stderr[:200]}")

    return None


def timestamp():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def check_and_fill():
    """One supervisor tick: create a research task only if the board is empty."""
    has_active, tasks = get_board_status()
    if has_active is None:
        return

    total_tasks = len(tasks)
    done_tasks = sum(1 for t in tasks if t["status"] == "done")
    active_tasks = sum(1 for t in tasks if t["status"] in ACTIVE_STATUSES)

    print(f"[{timestamp()}] Board: {total_tasks} total, {active_tasks} active, {done_tasks} done")

    if not has_active:
        print(f"[{timestamp()}] No active tasks - creating one research-arc task...")
        create_research_arc_task()
    else:
        for task in tasks:
            if task["status"] in ACTIVE_STATUSES:
                print(f"  {task['status']:9s} {task['id']:15s} {task['name'][:80]}")


def main():
    daemon = "--daemon" in sys.argv
    print(f"[{timestamp()}] Kanban supervisor starting (daemon={daemon})")

    if daemon:
        print(f"[{timestamp()}] Polling every {POLL_INTERVAL_SECONDS}s.")
        while True:
            check_and_fill()
            time.sleep(POLL_INTERVAL_SECONDS)
    else:
        check_and_fill()


if __name__ == "__main__":
    main()
