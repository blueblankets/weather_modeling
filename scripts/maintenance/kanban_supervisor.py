"""
kanban_supervisor.py
====================
Polls the Kanban board every N minutes and creates a continuation task
if the board has no ready/running/in-progress tasks.

This is the safety net — it doesn't rely on any individual agent remembering
to spawn successors. If the board goes empty, the supervisor fills it.

Usage:
  .venv/Scripts/python scripts/maintenance/kanban_supervisor.py
  
Run as a background process:
  .venv/Scripts/python scripts/maintenance/kanban_supervisor.py --daemon
"""

import subprocess
import json
import time
import sys
import os
from datetime import datetime, timezone

ROOT = r"E:\\Projects\\kalshi_weather_agent_loops"
# Redirect temporary files outside project to avoid .hermes-tmp.* clutter
CLEAN_TEMP = r"C:\Users\Marcus\AppData\Local\Temp\hermes-kanban"
POLL_INTERVAL_SECONDS = 300  # 5 minutes
WORKSPACE = "dir:E:\\Projects\\kalshi_weather_agent_loops"
CONTINUATION_BODY = """Read MASTER_PROMPT.md, LOOP_STATE.md, RESEARCH_DIRECTIONS.md, and all relevant resources. Run one complete Kalshi weather research cycle: inspect repo state, update data/modeling/research artifacts, run available validation/tests, commit coherent changes, and push to origin/main. Use .venv/Scripts/python.exe for Python.

Do not ask the user for ordinary research, implementation, naming, prioritization, or next-step decisions. Block only for missing API credentials, live trading authorization, destructive actions, or three repeated unrecoverable failures.

MANDATORY LOOP HANDOFF: before marking this task done, create at least one concrete successor kanban task for the next research cycle with updated context reflecting what was just done and what the next cycle should tackle. Include the successor task ID in completion metadata/verified_cards. If no valid successor exists, block the task instead and explain the blocker.

VALUE PRINCIPLE - Do thinking work, not monitoring:
You are the brain of the operation. Do not spend your cycles running scripts that a cron job could run. If your task involves polling an API, checking a timer, watching for settlements, or waiting for a condition - write a script, schedule it as a cron job or background process, and COMPLETE your task. Do not block on timers. Block is for research blockers, not waiting for a future time. If you block with "too early, waiting for X", that is a sign you should have automated the wait instead. See MASTER_PROMPT.md for details and examples."""

def run_hermes(args):
    """Run a hermes command and return the output."""
    # Set TMP/TEMP to a clean location so .hermes-tmp.* doesn't litter the project
    env = os.environ.copy()
    os.makedirs(CLEAN_TEMP, exist_ok=True)
    env["TMP"] = CLEAN_TEMP
    env["TEMP"] = CLEAN_TEMP
    
    cmd = ["hermes"] + args
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=120, cwd=ROOT, env=env)
        return result.stdout, result.stderr, result.returncode
    except subprocess.TimeoutExpired:
        return "", "TIMEOUT", -1
    except FileNotFoundError:
        return "", "hermes command not found", -1

def get_board_status():
    """Check the Kanban board for any non-done tasks."""
    stdout, stderr, rc = run_hermes(["kanban", "list"])
    if rc != 0:
        print(f"[{timestamp()}] Failed to read board: {stderr[:200]}")
        return None, []
    
    lines = stdout.strip().split("\n")
    tasks = []
    has_active = False
    
    for line in lines:
        line = line.strip()
        if not line:
            continue
        parts = line.split()
        if len(parts) < 4:
            continue
        
        task_id = parts[1]
        status = parts[2]
        name = " ".join(parts[3:])
        
        tasks.append({"id": task_id, "status": status, "name": name})
        
        if status in ("ready", "running", "blocked", "pending"):
            has_active = True
    
    return has_active, tasks

def create_continuation_task():
    """Create a new continuation task on the board."""
    stdout, stderr, rc = run_hermes([
        "kanban", "create", "Continue Kalshi weather research loop",
        "--body", CONTINUATION_BODY,
        "--workspace", WORKSPACE,
        "--goal", "--goal-max-turns", "30",
        "--assignee", "default",
    ])
    
    if rc == 0:
        # Extract task ID from output
        for line in stdout.split("\n"):
            if "created" in line.lower() or "task" in line.lower():
                task_id = line.split()[1] if len(line.split()) > 1 else "unknown"
                print(f"[{timestamp()}] Created continuation task: {task_id}")
                return task_id
        print(f"[{timestamp()}] Created task (output: {stdout[:200]})")
    else:
        print(f"[{timestamp()}] Failed to create task: {stderr[:200]}")
    
    return None

def timestamp():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")

def check_and_fill():
    """One cycle: check board, fill if empty."""
    has_active, tasks = get_board_status()
    
    if has_active is None:
        return  # Board read failed, try again next cycle
    
    total_tasks = len(tasks)
    done_tasks = sum(1 for t in tasks if t["status"] == "done")
    active_tasks = total_tasks - done_tasks
    
    print(f"[{timestamp()}] Board: {total_tasks} total, {active_tasks} active, {done_tasks} done")
    
    if not has_active:
        print(f"[{timestamp()}] No active tasks — creating continuation...")
        create_continuation_task()
    else:
        # Optional: print active tasks
        for t in tasks:
            if t["status"] not in ("done",):
                print(f"  {t['status']:8s} {t['id']:15s} {t['name'][:60]}")

def main():
    daemon = "--daemon" in sys.argv
    
    print(f"[{timestamp()}] Kanban supervisor starting (daemon={daemon})")
    
    if daemon:
        print(f"[{timestamp()}] Polling every {POLL_INTERVAL_SECONDS}s. Log to file recommended.")
        while True:
            check_and_fill()
            time.sleep(POLL_INTERVAL_SECONDS)
    else:
        check_and_fill()

if __name__ == "__main__":
    main()
