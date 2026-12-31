# -*- mode: python ; coding: utf-8 -*-
"""Audited one-directory Windows build for ProjektKraken."""

import os
import subprocess
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules, copy_metadata

from scripts.build_sample_world import DEFAULT_OUTPUT, build_sample_archive
from scripts.markdown_licenses import collect_markdown_licenses

ROOT = Path(SPECPATH)

# Generate with build-only docs tooling, including for direct spec invocations.
subprocess.run(
    [os.environ.get("PK_HELP_PYTHON", sys.executable), "-m", "scripts.build_help"],
    cwd=ROOT,
    check=True,
)

datas = [
    (str(ROOT / "LICENSE"), "."),
    (str(ROOT / "Kraken.webp"), "."),
    (str(ROOT / "default_assets"), "default_assets"),
    (str(ROOT / "themes.json"), "."),
    (str(ROOT / "src" / "resources"), "src/resources"),
    (str(ROOT / "src" / "webserver" / "static"), "src/webserver/static"),
    (str(ROOT / "src" / "webserver" / "templates"), "src/webserver/templates"),
    (str(ROOT / "lib"), "lib"),
    (str(ROOT / "packaging" / "windows" / "package-contract.json"), "."),
]
datas += collect_data_files("pyvis", includes=["templates/**"])
datas.append((str(ROOT / "docs" / "_build" / "help"), "help"))
# An archive, so the package still holds no live world folder of its own.
datas.append((str(build_sample_archive(DEFAULT_OUTPUT)), "sample_world"))
datas += copy_metadata("keyring")
datas += copy_metadata("shapely")
datas += collect_data_files("docx")
markdown_notices = collect_markdown_licenses(ROOT / "build" / "markdown-licenses")
datas.append((str(markdown_notices), "third_party_licenses"))

hiddenimports = [
    "PySide6.QtSvg",
    "src.services.providers.anthropic_provider",
    "src.services.providers.google_provider",
    "src.services.providers.lmstudio_provider",
    "src.services.providers.openai_provider",
]
hiddenimports += collect_submodules("keyring.backends")
hiddenimports += [
    "win32security", "win32api", "win32file", "win32crypt", "win32com.shell.shell",
]
# SciPy's array compatibility layer resolves these modules dynamically. The
# installed SciPy hook misses them when freezing the offline embedding helper.
semantic_hiddenimports = collect_submodules("scipy._external.array_api_compat")
hiddenimports += semantic_hiddenimports
datas += copy_metadata("mcp")

excluded_modules = [
    "_pytest",
    "docutils",
    "mypy",
    "pytest",
    "ruff",
    "sphinx",
]

icon_path = os.environ.get("PK_WINDOWS_ICON")
version_file = os.environ.get("PK_WINDOWS_VERSION_FILE")

a = Analysis(
    [str(ROOT / "launcher.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excluded_modules,
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="ProjektKraken",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    icon=icon_path,
    version=version_file,
)
connector_analysis = Analysis(
    [str(ROOT / "mcp_launcher.py")], pathex=[str(ROOT)],
    hiddenimports=[
        "win32security", "win32api", "win32file", "win32crypt", "win32com.shell.shell",
    ] + semantic_hiddenimports + collect_submodules("keyring.backends"),
    excludes=excluded_modules + [
        "PySide6", "IPython",
    ],
    noarchive=False,
)
connector_pyz = PYZ(connector_analysis.pure)
connector_exe = EXE(
    connector_pyz, connector_analysis.scripts, [], exclude_binaries=True,
    name="KrakenMCP", console=True, strip=False, upx=False,
)
coll = COLLECT(
    exe,
    connector_exe,
    a.binaries,
    a.datas,
    connector_analysis.binaries,
    connector_analysis.datas,
    strip=False,
    upx=False,
    name="ProjektKraken",
)
