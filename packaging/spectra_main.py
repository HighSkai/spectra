"""Entry point of the installed app. PyInstaller builds two programs from this file:

  Spectra.exe           the window (no console)
  spectra-capture.exe   the pipeline command line; Spectra runs each processing step with it
"""

import os
import subprocess
import sys
from pathlib import Path


def _quiet_streams() -> None:
    """A windowed program has no console: keep output in a log file instead of losing it (or failing)."""
    if sys.stdout is not None and sys.stderr is not None:
        return
    folder = Path(os.environ.get("APPDATA") or Path.home()) / "Spectra"
    try:
        folder.mkdir(parents=True, exist_ok=True)
        log = open(folder / "spectra.log", "w", encoding="utf-8", buffering=1)
    except OSError:
        log = open(os.devnull, "w", encoding="utf-8")
    sys.stdout = sys.stdout or log
    sys.stderr = sys.stderr or log


def _remove_training(*_args) -> None:
    """Uninstalling: also remove the default training environment (PyTorch, gsplat: several GB).

    Only the folder Spectra creates by default, never one chosen in Preferences (that may be a source
    checkout). A detached process deletes it, because Velopack waits only briefly for this hook.
    """
    from spectra_capture.runtime import default_training_home

    home = default_training_home()
    if home.name == "SpectraTraining" and home.is_dir():
        subprocess.Popen(["cmd", "/c", "rmdir", "/s", "/q", str(home)], cwd=str(home.parent),
                         creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NO_WINDOW)


def main() -> int:
    if Path(sys.executable).stem.lower() == "spectra-capture":
        from spectra_capture.cli import main as cli

        return cli()

    _quiet_streams()
    import velopack

    # Velopack's install / update / uninstall hooks run here and exit; on a normal start it returns at once.
    velopack.App().on_before_uninstall_fast_callback(_remove_training).run()

    from spectra_capture.app import main as app

    return app()


if __name__ == "__main__":
    sys.exit(main())
