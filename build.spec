# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包配置：将 FastAPI 服务 + web 页面打包为单文件 exe。"""
from PyInstaller.utils.hooks import collect_submodules, collect_data_files

datas = [
    ("web", "web"),
]
datas += collect_data_files("scipy")
try:
    datas += collect_data_files("webview")
except Exception:
    pass

hiddenimports = []
# pywebview 平台后端（Windows 走 pythonnet/Edge WebView2），需显式收集
for _pkg in (
    "webview",
    "webview.platforms",
    "webview.platforms.win32",
    "webview.platforms.edgechromium",
    "clr_loader",
    "pythonnet",
    "uvicorn",
    "uvicorn.loops",
    "uvicorn.loops.auto",
    "uvicorn.protocols",
    "uvicorn.protocols.http",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.http.h11_impl",
    "uvicorn.protocols.websockets",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan",
    "uvicorn.lifespan.on",
    "starlette",
    "anyio",
    "numpy",
    "scipy",
    "scipy.fft",
    "scipy.signal",
    "scipy.spatial",
):
    hiddenimports += collect_submodules(_pkg)


a = Analysis(
    ["launcher.py"],
    pathex=["."],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["matplotlib", "tkinter", "pytest"],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="声纹巡检",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
