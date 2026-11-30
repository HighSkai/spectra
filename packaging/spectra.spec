# PyInstaller spec for the installed app. Build with packaging\build.ps1, which also adds the
# viewer, Node and uv to the result and wraps it in Spectra-win-Setup.exe with Velopack.
#
#   dist\Spectra\Spectra.exe            the window (no console)
#   dist\Spectra\spectra-capture.exe    the pipeline command line (console; runs the processing steps)
#   dist\Spectra\_internal\             Python, the libraries and Spectra's own files

import re
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules
from PyInstaller.utils.win32.versioninfo import (FixedFileInfo, StringFileInfo, StringStruct, StringTable,
                                                  VarFileInfo, VarStruct, VSVersionInfo)

ROOT = Path(SPECPATH).parent  # noqa: F821 (defined by PyInstaller)
SRC = ROOT / "capture" / "src"
ICON = str(ROOT / "docs" / "assets" / "spectra.ico")
VERSION = re.search(r'__version__ = "([^"]+)"', (SRC / "spectra_capture" / "__init__.py").read_text()).group(1)
NUMS = tuple(int(x) for x in re.findall(r"\d+", VERSION)[:3]) + (0,)


def version_info(name: str, description: str) -> VSVersionInfo:
    return VSVersionInfo(
        ffi=FixedFileInfo(filevers=NUMS, prodvers=NUMS),
        kids=[StringFileInfo([StringTable("040904B0", [
            StringStruct("CompanyName", "HighSkai"),
            StringStruct("FileDescription", description),
            StringStruct("FileVersion", VERSION),
            StringStruct("InternalName", name),
            StringStruct("OriginalFilename", f"{name}.exe"),
            StringStruct("ProductName", "Spectra"),
            StringStruct("ProductVersion", VERSION),
            StringStruct("LegalCopyright", "Copyright HighSkai. All rights reserved."),
        ])]), VarFileInfo([VarStruct("Translation", [1033, 1200])])],
    )


a = Analysis(  # noqa: F821
    [str(ROOT / "packaging" / "spectra_main.py")],
    pathex=[str(SRC)],
    datas=collect_data_files("trimesh") + [
        (str(ROOT / "capture" / "scripts" / "setup-train.ps1"), "scripts"),
        (str(ROOT / "capture" / "scripts" / "gsplat_smoke.py"), "scripts"),
    ],
    hiddenimports=collect_submodules("spectra_capture"),
    excludes=["tkinter", "pytest", "_pytest", "matplotlib", "IPython", "notebook", "PyQt5", "PyQt6", "PySide6"],
)
pyz = PYZ(a.pure)  # noqa: F821

gui = EXE(  # noqa: F821
    pyz, a.scripts, [], exclude_binaries=True, name="Spectra", console=False, icon=ICON,
    version=version_info("Spectra", "Spectra"),
)
cli = EXE(  # noqa: F821
    pyz, a.scripts, [("u", None, "OPTION")], exclude_binaries=True, name="spectra-capture", console=True,
    icon=ICON, version=version_info("spectra-capture", "Spectra processing pipeline"),
)
COLLECT(gui, cli, a.binaries, a.datas, name="Spectra")  # noqa: F821
