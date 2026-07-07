"""
Create a Hermes cron job for daily settlement checking.
Run this to register the cron job.

This runs after 05:00 UTC each day when Kalshi weather events close.
Checks every 30 min from 05:00-14:00 UTC until all positions settle.
"""
import json

ROOT = "E:\\Projects\\kalshi_weather_agent_loops"

cron_config = {
    "name": "daily-settlement-watch-2026",
    "schedule": "*/30 5-14 * * *",
    "command": (
        f'cd "{ROOT}" && .venv/Scripts/python.exe '
        f'scripts/execution/settlement_watch.py'
    ),
    "description": (
        "Daily settlement watch for Kalshi weather events. "
        "Runs every 30 min from 05:00-14:00 UTC checking if positions settled. "
        "Records realized PnL when settlement occurs."
    ),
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
print(f'    --command \'{cron_config["command"]}\'')
print()
print("Alternative: Windows Task Scheduler command:")
print(
    f'  schtasks /create /tn "HermesAgent\\DailySettlementWatch" '
    f'/tr "{ROOT}\\.venv\\Scripts\\python.exe {ROOT}\\scripts\\execution\\settlement_watch.py" '
    f'/sc hourly /mo 1 /st 05:00 /et 14:00 /f'
)
