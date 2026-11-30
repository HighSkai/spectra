"""The native window (pywebview on Edge WebView2) and its file dialogs."""

from __future__ import annotations

from pathlib import Path

DIALOGS = {
    # kind: (dialog type name, allow multiple, file types)
    "capture-folder": ("FOLDER", False, ()),
    "training-folder": ("FOLDER", False, ()),
    "capture-zip": ("OPEN", False, ("Zip archives (*.zip)",)),
    "mesh": ("OPEN", False, ("Meshes (*.obj;*.glb;*.gltf;*.ply)", "All files (*.*)")),
    "videos": ("OPEN", True, ("Videos (*.mp4;*.mov;*.m4v)", "All files (*.*)")),
    "save-csv": ("SAVE", False, ("CSV (*.csv)",)),
    "save-json": ("SAVE", False, ("JSON (*.json)",)),
    "save-png": ("SAVE", False, ("PNG image (*.png)",)),
}


class Dialogs:
    def __init__(self, window) -> None:
        self.window = window

    def ask(self, kind: str, name: str | None = None) -> list[str]:
        import webview

        if kind not in DIALOGS:
            raise ValueError(f"unknown dialog {kind!r}")
        dtype, multiple, types = DIALOGS[kind]
        fd = webview.FileDialog
        value = {"FOLDER": fd.FOLDER, "OPEN": fd.OPEN, "SAVE": fd.SAVE}[dtype]
        kw = {"allow_multiple": multiple, "file_types": types}
        if dtype == "SAVE":
            kw["save_filename"] = name or ""
        res = self.window.create_file_dialog(value, **kw)
        if not res:
            return []
        return [res] if isinstance(res, str) else [str(r) for r in res]


def run_window(state, url: str, *, debug: bool = False, storage: Path | None = None) -> None:
    import webview

    win = webview.create_window("Spectra", url, width=1600, height=960, min_size=(1100, 700),
                                background_color="#1e1e1e", text_select=False)
    state.dialogs = Dialogs(win)
    state.quit = win.destroy

    def on_closing():
        busy = any(j.state == "running" for j in state.jobs.jobs.values())
        if busy and not win.create_confirmation_dialog(
                "Quit Spectra?", "Processing is still running. Quitting stops it; you can resume it later."):
            return False
        return True

    win.events.closing += on_closing
    if storage:
        storage.mkdir(parents=True, exist_ok=True)
    webview.start(debug=debug, private_mode=False, storage_path=str(storage) if storage else None)
