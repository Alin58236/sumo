# -*- mode: python ; coding: utf-8 -*-
a = Analysis(
    ["sumo/__main__.py"],
    pathex=[SPECPATH],
    binaries=[],
    datas=[
        ("sumo/gui/style.qss", "sumo/gui"),
        ("sumo/gui/sumo.ico", "sumo/gui"),
        ("sumo/gui/wordmark.png", "sumo/gui"),
        ("sumo/gui/fonts", "sumo/gui/fonts"),
    ],
    hiddenimports=[],
    hookspath=[],
    runtime_hooks=[],
    excludes=[
        "tkinter",
        "PySide6.QtNetwork",
        "PySide6.QtSvg",
        "PySide6.QtOpenGL",
        "PySide6.QtQml",
        "PySide6.QtQuick",
        "PySide6.QtPdf",
    ],
    noarchive=False,
)
# Sumo uses only Qt widgets (raster); drop the 20 MB software OpenGL fallback.
a.binaries = [b for b in a.binaries if "opengl32sw" not in b[0].lower()]

pyz = PYZ(a.pure)

portable = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="Sumo-Portable",
    debug=False,
    strip=False,
    upx=False,
    console=False,
    icon="sumo/gui/sumo.ico",
)

# The installer ships this unpacked build: it starts faster than the single-file exe.
installed = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Sumo",
    debug=False,
    strip=False,
    upx=False,
    console=False,
    icon="sumo/gui/sumo.ico",
)
COLLECT(installed, a.binaries, a.datas, strip=False, upx=False, name="Sumo")
