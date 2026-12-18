"""Helpers for opening Windows apps, Jack's window, and sign-in shortcuts.

Apps launched via `python -m jack.launch <target> [args...]` break out of the
parent tool runner's Windows Job Object (`JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`)
before calling ShellExecuteW with SW_SHOWNORMAL, so they stay open visibly
after `run_command` exits.
"""

import ctypes
import os
import subprocess
import sys
import webbrowser
from pathlib import Path

STARTUP_DIR = Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs/Startup"

CREATE_BREAKAWAY_FROM_JOB = 0x01000000
CREATE_NO_WINDOW = 0x08000000
SW_SHOWNORMAL = 1
_WIN32_ACCESS_DENIED = 5

_SHELL_ERRORS = {
    0: "out of memory or resources",
    2: "file not found",
    3: "path not found",
    5: "access denied",
    8: "not enough memory",
    26: "sharing violation",
    27: "incomplete file association",
    31: "no application associated with this target",
}

APP_BROWSERS = [
    Path("C:/Program Files/Google/Chrome/Application/chrome.exe"),
    Path("C:/Program Files (x86)/Google/Chrome/Application/chrome.exe"),
    Path("C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe"),
    Path("C:/Program Files/Microsoft/Edge/Application/msedge.exe"),
]


def open_app_window(url: str) -> None:
    exe = next((p for p in APP_BROWSERS if p.exists()), None)
    if exe:
        subprocess.Popen([str(exe), f"--app={url}", "--window-size=1280,800"])
    else:
        webbrowser.open(url)


def add_startup_shortcut(link: Path, pythonw: Path, module: str, workdir: Path, description: str) -> None:
    q = lambda s: str(s).replace("'", "''")  # noqa: E731
    ps = (
        f"$s = (New-Object -ComObject WScript.Shell).CreateShortcut('{q(link)}');"
        f"$s.TargetPath = '{q(pythonw)}'; $s.Arguments = '-m {module}';"
        f"$s.WorkingDirectory = '{q(workdir)}'; $s.Description = '{q(description)}'; $s.Save()"
    )
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=True)


def _shell_execute(target: str, args: tuple[str, ...]) -> int:
    params = subprocess.list2cmdline(args) if args else None
    rc = int(ctypes.windll.shell32.ShellExecuteW(None, "open", target, params, None, SW_SHOWNORMAL))
    return 0 if rc > 32 else (rc or 1)


def _spawn_wmi(worker_cmd: list[str]) -> int:
    cmdline = subprocess.list2cmdline(worker_cmd).replace("'", "''")
    ps = (
        f"$r = Invoke-CimMethod -ClassName Win32_Process -MethodName Create "
        f"-Arguments @{{ CommandLine = '{cmdline}' }}; exit $r.ReturnValue"
    )
    proc = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, timeout=15)
    return 0 if proc.returncode == 0 else (proc.returncode or 1)


def _spawn_detached(target: str, args: tuple[str, ...]) -> int:
    worker_cmd = [sys.executable, "-m", "jack.launch", "--_exec", target, *args]
    try:
        proc = subprocess.Popen(
            worker_cmd,
            creationflags=CREATE_BREAKAWAY_FROM_JOB | CREATE_NO_WINDOW,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            close_fds=True,
        )
    except OSError as e:
        if getattr(e, "winerror", None) == _WIN32_ACCESS_DENIED:
            return _spawn_wmi(worker_cmd)
        raise
    return proc.wait(timeout=15)


def open_app(target: str, *args: str) -> tuple[bool, str]:
    """Launch an app, file, or URL detached from the caller's Job Object."""
    try:
        rc = _spawn_detached(target, args)
    except Exception as e:
        return False, f"Failed to open {target}: {e}"
    if rc == 0:
        return True, f"Opened {target}."
    detail = _SHELL_ERRORS.get(rc, f"error code {rc}")
    return False, f"Failed to open {target}: {detail}."


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if not args:
        print("Usage: python -m jack.launch <app|path|url> [args...]", file=sys.stderr)
        return 2
    if args[0] == "--_exec":
        if len(args) < 2:
            return 2
        return _shell_execute(args[1], tuple(args[2:]))
    ok, msg = open_app(args[0], *args[1:])
    print(msg, file=sys.stdout if ok else sys.stderr)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
