# Video Wallpaper Manager v9.4 - Windows build and startup

This ZIP contains Python source, a PyInstaller spec and the Windows build script. It is **not** an EXE until built on Windows.

1. Install Python 3.12 64-bit; extract into a stable directory.
2. Run `BUILD_WINDOWS.bat`.
3. For source testing, open PowerShell in the extracted folder and run:
   ` .\.venv\Scripts\python.exe .\video_wallpaper_manager.py`
4. For portable EXE testing, run `dist\VideoWallpaperManager\VideoWallpaperManager.exe` (if permitted by Smart App Control).
5. In the app, open Settings > Windows Startup > Start with Windows.
6. The startup registry entry is stored under `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` in value `VideoWallpaperManager`. It points to the current Python source interpreter and script, or the packaged EXE, with `--autostart`.
7. At login the UI stays in the tray. After 12 seconds, wallpapers are restored using the last selected video path and current display mode.

To disable, uncheck Start with Windows from the same installation. This does not need administrative privileges.

**For the EXE**: Use a stable directory in which all `.exe`, DLL, and bundled MPV files remain together. Do not create a shortcut to just the EXE extracted without dependencies.

**MPV**: The kit can detect MPV installed at `C:\Program Files\MPV Player\mpv.exe`. For a portable build place the whole legal MPV distribution into `mpv_bundle` before building.

**Security**: Do not disable Smart App Control to run an unsigned binary. Source testing is available.

**Regression tests**: Duplicate video, right-click, Win+D, multi-monitor, Next/Previous, last wallpaper restoration, startup checkbox disable.
