"""Tests for the Windows Task Scheduler plan/install helpers."""

from __future__ import annotations

from types import SimpleNamespace

from jobagent import scheduler


def test_task_name_never_contains_colon():
    # Task Scheduler rejects ':' in task names.
    assert scheduler._task_name("11:30") == "JobAgent 11-30"
    assert ":" not in scheduler._task_name("09:15")


def test_ps_quote_wraps_and_escapes():
    assert scheduler._ps_quote(r"C:\easy tool") == r"'C:\easy tool'"
    assert scheduler._ps_quote("a'b") == "'a''b'"


def test_wrapper_is_project_root_batch_file():
    wrapper = scheduler._wrapper()
    assert wrapper.name == "run_jobagent.cmd"
    assert wrapper.parent == scheduler.HOME


def test_install_uses_powershell_register_not_schtasks(monkeypatch):
    calls: list[list[str]] = []
    monkeypatch.setattr(
        scheduler, "load_config",
        lambda: SimpleNamespace(scheduler={"run_times": ["11:30"]}),
    )
    monkeypatch.setattr(
        scheduler.subprocess, "call",
        lambda cmd: calls.append(cmd) or 0,
    )

    rc = scheduler.install_tasks()

    assert rc == 0
    assert len(calls) == 1
    assert calls[0][0] == "powershell"
    script = calls[0][-1]
    assert "Register-ScheduledTask" in script
    assert "New-ScheduledTaskTrigger -Daily -At '11:30'" in script
    assert "JobAgent 11-30" in script
    assert "schtasks" not in script