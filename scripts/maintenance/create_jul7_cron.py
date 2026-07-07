"""
Create a Hermes cron job for Jul 7 peak heating checks.
Run this to register the cron job.

This script is a workaround for the scheduler limitations.
"""

import json, sys, subprocess, datetime
from pathlib import Path

ROOT = Path(__file__).parent.parent.parent

cron_config = {
    "name": "jul7-peak-heating-07-2026",
    "schedule": "*/30 9-15 7 7 *",
    "command": f'cd "{ROOT}" && .venv/Scripts/python.exe scripts/research/jul7_peak_heating_check.py',
    "description": "Jul 7 peak heating temp check during 09:00-15:00 UTC peak window, every 30 min",
    "enabled": True,
    "deliver": "origin",
}

print("Cron job configuration:")
print(json.dumps(cron_config, indent=2))
print()
print("To register this cron job, run:")
print(f'  hermes cron create \\')
print(f'    --name "{cron_config["name"]}" \\')
print(f'    --schedule "{cron_config["schedule"]}" \\')
print(f'    --cmd \'{cron_config["command"]}\'')
print()
print("Note: cron output is saved locally but NOT delivered back to this terminal session.")
print("The deliver field is 'origin' which means output stays local.")
print()
print("Alternative: schedule via Windows Task Scheduler for guaranteed execution:")
print(f"  schtasks /create /tn \"HermesAgent\\Jul7PeakHeating\" /tr \"{ROOT}\\.venv\\Scripts\\python.exe {ROOT}\\scripts\\research\\jul7_peak_heating_check.py\" /sc hourly /mo 1 /st 09:00 /et 15:00 /f")
