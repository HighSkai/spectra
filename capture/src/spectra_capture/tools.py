"""Locating and running external tools (ffmpeg, COLMAP, gltfpack, splat-transform, trainer)."""

from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import sys
from collections import deque
from pathlib import Path

from . import log
from .runtime import CAPTURE_DIR, IS_WINDOWS, REPO_DIR, node_command


class ToolError(RuntimeError):
    pass


def which(*names: str, env: str | None = None, extra_dirs: tuple[str | Path, ...] = ()) -> str | None:
    """First match from an env var, then extra dirs, then PATH."""
    if env and os.environ.get(env):
        p = Path(os.environ[env]).expanduser()
        if p.exists():
            return str(p)
    for d in extra_dirs:
        for n in names:
            cand = Path(d) / n
            if cand.exists():
                return str(cand)
    for n in names:
        found = shutil.which(n)
        if found:
            return found
    return None


def node_tool(name: str) -> list[str]:
    """Command prefix for a Node CLI: bundled with the installed app, or from `npm install` in capture/."""
    bundled = node_command(name)
    if bundled:
        return bundled
    exe = CAPTURE_DIR / "node_modules" / ".bin" / (name + (".cmd" if IS_WINDOWS else ""))
    if exe.exists():
        return [str(exe)]
    found = shutil.which(name)
    if found:
        return [found]
    raise ToolError(f"'{name}' not found - run `npm install` in {CAPTURE_DIR}")


def kill_tree(proc: subprocess.Popen) -> None:
    """Stop a process and everything it started."""
    if proc.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True)
    else:
        import signal

        try:
            os.killpg(proc.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass


def _fmt(cmd: list) -> str:
    parts = [str(c) for c in cmd]
    return subprocess.list2cmdline(parts) if IS_WINDOWS else shlex.join(parts)


def run(cmd: list, *, cwd: str | Path | None = None, env: dict | None = None,
        log_path: str | Path | None = None, dry_run: bool = False, quiet: bool = False,
        inherit: bool = False, check: bool = True) -> int:
    """Run a command, echoing it first.

    inherit=True passes the console straight through (progress bars render properly);
    otherwise output is captured line by line, optionally appended to log_path, and the
    tail is shown on failure when quiet=True.
    """
    log.info(f"$ {_fmt(cmd)}")
    if dry_run:
        return 0
    args = [str(c) for c in cmd]
    if inherit:
        rc = subprocess.call(args, cwd=cwd, env=env)
    else:
        tail: deque[str] = deque(maxlen=40)
        lf = open(log_path, "a", encoding="utf-8") if log_path else None
        try:
            if lf:
                lf.write(f"\n$ {_fmt(cmd)}\n")
            proc = subprocess.Popen(args, cwd=cwd, env=env, stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                                    errors="replace", bufsize=1)
            assert proc.stdout is not None
            for line in proc.stdout:
                tail.append(line)
                if lf:
                    lf.write(line)
                if not quiet:
                    sys.stdout.write("      " + line)
            rc = proc.wait()
        finally:
            if lf:
                lf.close()
        if rc != 0 and quiet:
            for line in tail:
                sys.stdout.write("      " + line)
    if check and rc != 0:
        raise ToolError(f"command failed (exit {rc}): {_fmt(cmd)}")
    return rc


def capture_output(cmd: list, *, env: dict | None = None, timeout: float = 120) -> tuple[int, str]:
    try:
        res = subprocess.run([str(c) for c in cmd], capture_output=True, text=True,
                             encoding="utf-8", errors="replace", env=env, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 1, str(exc)
    return res.returncode, (res.stdout or "") + (res.stderr or "")
