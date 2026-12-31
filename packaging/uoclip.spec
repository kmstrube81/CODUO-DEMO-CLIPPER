# PyInstaller recipe, used by build.py: one folder holding two programs.
import os

root = os.path.dirname(SPECPATH)
here = SPECPATH


def analyse(script):
    return Analysis(
        [os.path.join(here, script)], pathex=[root],
        datas=[(os.path.join(root, "uoclip", "data"), "uoclip/data")],
        excludes=["ssl", "_ssl", "sqlite3", "unittest", "pydoc", "test", "setuptools"])


def program(analysis, name, console):
    return EXE(PYZ(analysis.pure), analysis.scripts, exclude_binaries=True, name=name,
               console=console, upx=False)


window, console = analyse("window.py"), analyse("console.py")
COLLECT(program(window, "UO Demo Clipper", False), program(console, "uoclip", True),
        window.binaries, window.datas, console.binaries, console.datas,
        upx=False, name="UO Demo Clipper")
