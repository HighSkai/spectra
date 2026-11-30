"""Updates: checked automatically and from Help > Check for Updates.

The installed app (Spectra-win-Setup.exe) updates itself with Velopack from the GitHub releases of
HighSkai/spectra. Velopack downloads only what changed when it can (a delta package), keeps the
download until Spectra restarts or closes, and then swaps in the new version. Projects, preferences
and the training environment live outside the app folder, so an update never touches them.

A source checkout can't replace itself; it only reports that a newer release exists.

SPECTRA_UPDATE_URL points the updater at another feed (a folder or URL holding releases.win.json),
for testing a release before it is published.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
import urllib.request

from .. import __version__, runtime

REPO_URL = "https://github.com/HighSkai/spectra"
LATEST_API = "https://api.github.com/repos/HighSkai/spectra/releases/latest"
FIRST_CHECK_DELAY = 15        # seconds after start
CHECK_EVERY = 6 * 3600        # then every 6 hours while Spectra is open
SOURCE_HOW_TO = "This copy runs from source: update it with git pull, then run setup.ps1."
UNPACKED_HOW_TO = ("This copy wasn't installed with the Spectra installer, so it can't update itself: "
                   "install the new version from the releases page.")

_VERSION = re.compile(r"v?(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z.-]+))?")


def parse_version(text: str) -> tuple:
    """Sortable form of a semantic version: 0.5.0-beta.1 < 0.5.0 < 0.5.1."""
    m = _VERSION.match(text.strip())
    if not m:
        return (0, 0, 0, 0, "")
    major, minor, patch, pre = m.groups()
    return (int(major), int(minor), int(patch), 0 if pre else 1, pre or "")


def is_newer(candidate: str, current: str) -> bool:
    return parse_version(candidate) > parse_version(current)


def _percent(value) -> float:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return 0.0
    return max(0.0, min(1.0, v / 100 if v > 1 else v))


class Updater:
    """Update state for the UI, and the Velopack calls behind it.

    state: idle | checking | up-to-date | available | downloading | ready | error
    """

    def __init__(self, prefs=None, busy=None, source: str | None = None, manager=None) -> None:
        self.prefs = prefs or (lambda: {})       # callable -> the user's preferences
        self.busy = busy or (lambda: False)      # callable -> True while processing runs
        self.lock = threading.Lock()
        self.state = "idle"
        self.error: str | None = None
        self.latest: dict | None = None
        self.progress = 0.0
        self.checked_at: float | None = None
        self.scheduled = False                   # an apply is queued for when Spectra exits
        self._info = None                        # velopack UpdateInfo / VelopackAsset to apply
        self._stop = threading.Event()
        self._source = source if source is not None else os.environ.get("SPECTRA_UPDATE_URL") or None
        self.mgr = manager if manager is not None else self._make_manager()
        self.installed = self.mgr is not None
        self.current = __version__
        if self.mgr is not None:
            try:
                self.current = self.mgr.get_current_version() or __version__
                pending = self.mgr.get_update_pending_restart()
            except Exception:
                pending = None
            if pending is not None:  # downloaded last time, not applied yet
                self._info = pending
                self.latest = self._asset(pending, delta=False)
                self.state, self.progress = "ready", 1.0

    # ------------------------------------------------------------------ setup

    def _make_manager(self):
        """Velopack's UpdateManager, or None when this isn't an installed copy (source checkout)."""
        try:
            import velopack
        except ImportError:
            return None
        src = self._source or velopack.GithubSource(REPO_URL, None, False)
        try:
            return velopack.UpdateManager(src)
        except Exception:  # "not installed": running from source, or from an unpacked build folder
            return None

    @property
    def auto(self) -> bool:
        prefs = self.prefs() or {}
        return bool((prefs.get("updates") or {}).get("auto", True))

    # ------------------------------------------------------------------ state for the UI

    def status(self) -> dict:
        with self.lock:
            return {
                "installed": self.installed, "current": self.current, "state": self.state,
                "latest": self.latest, "progress": round(self.progress, 3), "error": self.error,
                "checkedAt": self.checked_at, "auto": self.auto, "scheduled": self.scheduled,
                "howTo": None if self.installed else how_to_update(),
            }

    @staticmethod
    def _asset(asset, delta: bool, size: int | None = None) -> dict:
        notes = getattr(asset, "NotesMarkdown", "") or ""
        return {"version": str(getattr(asset, "Version", "")), "notes": notes.strip(),
                "size": int(size if size is not None else getattr(asset, "Size", 0) or 0), "delta": delta}

    def _set(self, **kw) -> None:
        with self.lock:
            for k, v in kw.items():
                setattr(self, k, v)

    # ------------------------------------------------------------------ check

    def check(self, wait: bool = False) -> dict:
        """Look for a newer release (in the background unless wait=True)."""
        with self.lock:
            busy = self.state in ("checking", "downloading", "ready")
            if not busy:
                self.state, self.error = "checking", None
        if busy:
            return self.status()
        if wait:
            self._check()
        else:
            threading.Thread(target=self._check, name="spectra-update-check", daemon=True).start()
        return self.status()

    def _check(self) -> None:
        try:
            if self.mgr is not None:
                info = self.mgr.check_for_updates()
                if info is None:
                    return self._set(state="up-to-date", latest=None, checked_at=time.time())
                deltas = list(getattr(info, "DeltasToTarget", None) or [])
                size = sum(int(getattr(d, "Size", 0) or 0) for d in deltas) if deltas else None
                self._set(state="available", latest=self._asset(info.TargetFullRelease, bool(deltas), size),
                          checked_at=time.time())
                self._info = info
            else:
                latest = self._latest_release()
                if latest and is_newer(latest["version"], self.current):
                    self._set(state="available", latest=latest, checked_at=time.time())
                else:
                    self._set(state="up-to-date", latest=None, checked_at=time.time())
        except Exception as exc:
            self._set(state="error", error=f"Couldn't check for updates: {_short(exc)}", checked_at=time.time())

    @staticmethod
    def _latest_release() -> dict | None:
        """The newest published release on GitHub (for a source checkout)."""
        req = urllib.request.Request(LATEST_API, headers={
            "Accept": "application/vnd.github+json", "User-Agent": "Spectra-updater"})
        with urllib.request.urlopen(req, timeout=15) as res:
            data = json.loads(res.read().decode("utf-8"))
        tag = str(data.get("tag_name") or "")
        if not tag:
            return None
        return {"version": tag.lstrip("v"), "notes": (data.get("body") or "").strip(), "size": 0,
                "delta": False, "url": data.get("html_url")}

    # ------------------------------------------------------------------ download

    def download(self) -> dict:
        with self.lock:
            if self.mgr is None or self._info is None or self.state != "available":
                raise RuntimeError("there is no update to download" if self.mgr is not None else how_to_update())
            self.state, self.progress, self.error = "downloading", 0.0, None
        threading.Thread(target=self._download, name="spectra-update-download", daemon=True).start()
        return self.status()

    def _download(self) -> None:
        try:
            self.mgr.download_updates(self._info, lambda p: self._set(progress=_percent(p)))
            self._set(state="ready", progress=1.0)
        except Exception as exc:
            self._set(state="error", error=f"Couldn't download the update: {_short(exc)}")

    # ------------------------------------------------------------------ apply

    def _target(self):
        return getattr(self._info, "TargetFullRelease", None) or self._info

    def restart_to_update(self, args: list[str]) -> None:
        """Queue the update, to be applied as soon as Spectra exits, and restart into it."""
        with self.lock:
            if self.state != "ready" or self.mgr is None:
                raise RuntimeError("no update is ready to install")
        if self.busy():
            raise RuntimeError("processing is still running: let it finish or cancel it, then restart")
        self.mgr.wait_exit_then_apply_updates(self._target(), False, True, list(args))
        self._set(scheduled=True)

    def apply_on_exit(self) -> bool:
        """Spectra is closing with a downloaded update: install it quietly, without reopening."""
        with self.lock:
            if self.state != "ready" or self.mgr is None or self.scheduled:
                return False
            self.scheduled = True
        try:
            self.mgr.wait_exit_then_apply_updates(self._target(), True, False, [])
            return True
        except Exception:
            return False

    # ------------------------------------------------------------------ automatic checks

    def start_auto(self, first_delay: float = FIRST_CHECK_DELAY, every: float = CHECK_EVERY) -> threading.Thread:
        """Check (and, when installed, download) in the background while automatic updates are on."""
        def loop():
            if self._stop.wait(first_delay):
                return
            while True:
                if self.auto:
                    self.check(wait=True)
                    if self.installed and self.state == "available":
                        try:
                            self.download()
                        except RuntimeError:
                            pass
                if self._stop.wait(every):
                    return

        t = threading.Thread(target=loop, name="spectra-update-auto", daemon=True)
        t.start()
        return t

    def stop(self) -> None:
        self._stop.set()


def how_to_update() -> str:
    """For a copy that can't update itself."""
    return UNPACKED_HOW_TO if runtime.FROZEN else SOURCE_HOW_TO


def _short(exc: Exception) -> str:
    text = str(exc).strip().splitlines()[0] if str(exc).strip() else type(exc).__name__
    return text[:300]
