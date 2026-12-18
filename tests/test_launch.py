"""Unit tests for Jack's detached app launcher."""

from types import SimpleNamespace
from unittest.mock import patch

from jack import launch


def test_open_app_spawns_breakaway_worker_and_succeeds():
    proc = SimpleNamespace(wait=lambda timeout=15: 0)
    with patch.object(launch.subprocess, "Popen", return_value=proc) as popen:
        ok, msg = launch.open_app("chrome", "--new-window")

    assert ok is True
    assert msg == "Opened chrome."
    cmd = popen.call_args.args[0]
    assert cmd[1:5] == ["-m", "jack.launch", "--_exec", "chrome"]
    assert cmd[5:] == ["--new-window"]
    flags = popen.call_args.kwargs["creationflags"]
    assert flags & launch.CREATE_BREAKAWAY_FROM_JOB
    assert flags & launch.CREATE_NO_WINDOW
    assert popen.call_args.kwargs["close_fds"] is True


def test_open_app_falls_back_to_wmi_when_breakaway_denied():
    err = PermissionError("denied")
    err.winerror = launch._WIN32_ACCESS_DENIED
    with (
        patch.object(launch.subprocess, "Popen", side_effect=err),
        patch.object(launch, "_spawn_wmi", return_value=0) as wmi,
    ):
        ok, msg = launch.open_app("calc")

    assert ok is True
    assert msg == "Opened calc."
    wmi.assert_called_once()


def test_open_app_reports_shell_error():
    proc = SimpleNamespace(wait=lambda timeout=15: 2)
    with patch.object(launch.subprocess, "Popen", return_value=proc):
        ok, msg = launch.open_app("missing-app")

    assert ok is False
    assert "file not found" in msg


def test_main_exec_passes_flags_verbatim_to_shell_execute():
    with patch.object(launch, "_shell_execute", return_value=0) as exec_fn:
        rc = launch.main(["--_exec", "chrome", "--new-window", "https://example.com"])

    assert rc == 0
    exec_fn.assert_called_once_with("chrome", ("--new-window", "https://example.com"))


def test_main_requires_target(capsys):
    assert launch.main([]) == 2
    assert "Usage:" in capsys.readouterr().err
