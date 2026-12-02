@echo off
setlocal EnableExtensions
cd /d "%~dp0"
echo ================================================
echo Video Wallpaper Manager - Windows Builder v9.5
 echo ================================================
 echo.
echo Preparing portable MPV...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0FETCH_PORTABLE_MPV.ps1"
if errorlevel 1 goto :fail
echo Detecting compatible 64-bit Python...
set "PYVER="
where py >nul 2>nul
if errorlevel 1 (
 echo Python launcher "py" not found.
 goto :no_python
)
for %%V in (3.12 3.13 3.11) do (
 if not defined PYVER (
   py -%%V-64 -c "import struct; assert struct.calcsize('P') * 8 == 64" >nul 2>nul
   if not errorlevel 1 set "PYVER=%%V"
 )
)
if not defined PYVER goto :no_python
echo Selected Python %PYVER% 64-bit
py -%PYVER%-64 --version
if exist ".venv" (
 echo Removing previous build environment...
 rmdir /s /q ".venv"
 if exist ".venv" (
   echo Could not remove .venv. Close running Python processes and try again.
   goto :fail
 )
)
py -%PYVER%-64 -m venv .venv
if errorlevel 1 goto :fail
".venv\Scripts\python.exe" -m pip install --upgrade pip setuptools wheel
if errorlevel 1 goto :fail
echo Installing binary wheels only (no Visual C++ compilation)...
".venv\Scripts\python.exe" -m pip install --only-binary=:all: -r requirements.txt
if errorlevel 1 goto :dependency_error
echo Checking required application imports...
".venv\Scripts\python.exe" -c "import psutil, requests, bs4, PIL, screeninfo, PyQt6, win32gui, win32con, win32process, win32api, startup_manager; print('All required imports: OK')"
if errorlevel 1 goto :dependency_error
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean VideoWallpaperManager.spec
if errorlevel 1 goto :fail
if not exist "dist\VideoWallpaperManager\VideoWallpaperManager.exe" goto :fail
if not exist "dist\VideoWallpaperManager\mpv\mpv.exe" (
 echo ERROR: Bundled MPV missing from output.
 goto :fail
)
powershell -NoProfile -ExecutionPolicy Bypass -Command "Compress-Archive -Path 'dist\VideoWallpaperManager' -DestinationPath 'VideoWallpaperManager-Windows-Portable.zip' -Force"
if errorlevel 1 goto :fail
echo.
echo BUILD SUCCESS!
echo Application: dist\VideoWallpaperManager\VideoWallpaperManager.exe
echo Portable ZIP: VideoWallpaperManager-Windows-Portable.zip
echo Share the full ZIP rather than only the EXE.
pause
exit /b 0
:no_python
echo ERROR: Python 3.12, 3.13 or 3.11 (64-bit) not found by py launcher.
echo Install Python 3.12 x64 from https://www.python.org/downloads/windows/
echo Then reopen this script. To inspect installed versions, use: py -0p
goto :fail
:dependency_error
echo.
echo ERROR: No compatible binary wheel for a package in requirements.txt.
echo This script intentionally avoids source compilation.
echo Check Python version and package error above.
goto :fail
:fail
echo.
echo BUILD FAILED. Check the message above.
pause
exit /b 1
