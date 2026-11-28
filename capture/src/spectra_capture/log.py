"""Tiny console logger (ASCII only so it works in any Windows code page)."""

from __future__ import annotations

import os
import sys

_COLOR = sys.stdout.isatty() and os.environ.get("NO_COLOR") is None


def _c(code: str, text: str) -> str:
    return f"\033[{code}m{text}\033[0m" if _COLOR else text


def step(msg: str) -> None:
    print(_c("1;36", f"==> {msg}"), flush=True)


def info(msg: str) -> None:
    print(f"    {msg}", flush=True)


def ok(msg: str) -> None:
    print(_c("32", f"  ok {msg}"), flush=True)


def warn(msg: str) -> None:
    print(_c("33", f"  !! {msg}"), flush=True)


def error(msg: str) -> None:
    print(_c("31", f"  xx {msg}"), file=sys.stderr, flush=True)
