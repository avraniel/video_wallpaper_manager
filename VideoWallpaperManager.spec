# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path

project = Path(SPECPATH)
mpv_dir = project / 'mpv_bundle'
mpv_files = []
if (mpv_dir / 'mpv.exe').is_file():
    for file in mpv_dir.rglob('*'):
        if file.is_file():
            destination = str(Path('mpv') / file.relative_to(mpv_dir).parent)
            mpv_files.append((str(file), destination))
else:
    raise RuntimeError('Bundled MPV missing. Run FETCH_PORTABLE_MPV.ps1 first.')

icon = str(project / 'icon.ico') if (project / 'icon.ico').is_file() else None

a = Analysis(
    [str(project / 'video_wallpaper_manager.py')],
    pathex=[str(project)], binaries=[], datas=mpv_files,
    hiddenimports=['win32timezone'], hookspath=[], hooksconfig={},
    runtime_hooks=[], excludes=[], noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [], exclude_binaries=True,
    name='VideoWallpaperManager', debug=False,
    bootloader_ignore_signals=False, strip=False, upx=False,
    console=False, icon=icon, contents_directory='.',
)
coll = COLLECT(
    exe, a.binaries, a.datas,
    strip=False, upx=False, name='VideoWallpaperManager',
)
