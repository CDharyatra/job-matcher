"""Windows Task Scheduler plan (free OS scheduler). Prints or installs tasks."""

from __future__ import annotations

import subprocess
from pathlib import Path

from .config import load_config
from .paths import HOME


def _wrapper() -> Path:
    """Batch wrapper that cds to the project and runs the venv Python.

    Task Scheduler starts tasks in C:\\Windows\\System32; a wrapper avoids the
    quoting problems of embedding a spaced interpreter path plus arguments.
    """
    return HOME / "run_jobagent.cmd"


def _task_name(time_str: str) -> str:
    """Task names cannot contain ':', so 11:30 becomes 'JobAgent 11-30'."""
    return f"JobAgent {time_str.replace(':', '-')}"


def _ps_quote(text: str) -> str:
    """Single-quote a string for PowerShell, escaping embedded single quotes."""
    return "'" + str(text).replace("'", "''") + "'"


def print_plan() -> None:
    cfg = load_config()
    times = cfg.scheduler.get("run_times", ["09:15", "14:15", "20:15"])
    print("Task Scheduler plan (run in an elevated or normal PowerShell):")
    for t in times:
        print(
            f"  Register-ScheduledTask -TaskName {_ps_quote(_task_name(t))} "
            f"-Action (New-ScheduledTaskAction -Execute {_ps_quote(_wrapper())}) "
            f"-Trigger (New-ScheduledTaskTrigger -Daily -At {_ps_quote(t)}) -Force"
        )
    print(f'\nRun once now:  Start-ScheduledTask -TaskName "{_task_name(times[0])}"')


def install_tasks() -> int:
    cfg = load_config()
    times = cfg.scheduler.get("run_times", [])
    rc = 0
    for t in times:
        script = (
            "$ErrorActionPreference='Stop'; "
            f"$a = New-ScheduledTaskAction -Execute {_ps_quote(_wrapper())}; "
            f"$g = New-ScheduledTaskTrigger -Daily -At {_ps_quote(t)}; "
            "$s = New-ScheduledTaskSettingsSet -StartWhenAvailable "
            "-AllowStartIfOnBatteries -DontStopIfGoingOnBatteries; "
            f"Register-ScheduledTask -TaskName {_ps_quote(_task_name(t))} "
            "-Action $a -Trigger $g -Settings $s -Force | Out-Null"
        )
        cmd = ["powershell", "-NoProfile", "-NonInteractive", "-Command", script]
        print(f"Registering {_task_name(t)} at {t} -> {_wrapper()}")
        rc |= subprocess.call(cmd)
    return rc