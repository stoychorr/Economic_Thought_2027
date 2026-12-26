# -*- mode: python ; coding: utf-8 -*-
# Recipe for nacid_viewer.exe. build_viewer_exe.bat runs it, or by hand:  python -m PyInstaller nacid_viewer.spec
# No console window, the icon built into the exe and also unpacked for the title bar.
# Normally one single exe. With the environment variable NACID_VIEWER_FOLDER=1 it makes the folder
# nacid_viewer_app instead (exe plus its libraries), which antivirus programs accept more easily.
import os

FOLDER = os.environ.get("NACID_VIEWER_FOLDER") == "1"

# Never needed by the viewer. Listed so a big Anaconda installation does not end up inside the exe.
EXCLUDES = ["streamlit", "matplotlib", "scipy", "IPython", "ipykernel", "jupyter", "notebook", "jupyterlab", "PyQt5", "PyQt6",
            "PySide2", "PySide6", "pytest", "numba", "sklearn", "statsmodels", "torch", "tensorflow", "pyarrow", "sqlalchemy",
            "PIL", "bokeh", "plotly", "altair", "sympy", "dask", "zmq", "tornado", "docutils", "sphinx"]

a = Analysis(
    ["nacid_viewer_gui.py"],
    pathex=["."],
    datas=[("nacid_viewer.ico", "."), ("nacid_viewer.png", ".")],
    hiddenimports=["nacid_audit_app", "openpyxl"],          # pandas loads openpyxl by name, so it has to be named here
    excludes=EXCLUDES,
)
pyz = PYZ(a.pure)
common = dict(name="nacid_viewer", icon="nacid_viewer.ico", console=False,
              upx=False)                                    # compressed exes are flagged by antivirus more often
if FOLDER:
    exe = EXE(pyz, a.scripts, [], exclude_binaries=True, **common)
    COLLECT(exe, a.binaries, a.datas, name="nacid_viewer_app", upx=False)
else:
    exe = EXE(pyz, a.scripts, a.binaries, a.datas, [], **common)
