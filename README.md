<div align="center">

# 🎬 Video Wallpaper Manager

**Bring your Windows desktop to life.**

Discover, download and enjoy animated wallpapers across your monitors — powered by MPV.

![Windows](https://img.shields.io/badge/Windows-10%20%7C%2011-0078D4?style=for-the-badge&logo=windows)
![Python](https://img.shields.io/badge/Python-3776AB?style=for-the-badge&logo=python&logoColor=white)
![Source](https://img.shields.io/badge/Source-v9.5-E63946?style=for-the-badge)
[![License](https://img.shields.io/badge/License-MIT-2EA44F?style=for-the-badge)](LICENSE)

[Download releases](https://github.com/avraniel/video_wallpaper_manager/releases) · [Getting started](#getting-started) · [Features](#features) · [Report an issue](https://github.com/avraniel/video_wallpaper_manager/issues)

<img width="900" alt="Video Wallpaper Manager application screenshot" src="https://github.com/user-attachments/assets/959823df-a384-4904-8fd3-29a59218de51" />

</div>

---

## Features

| | Experience |
| :--- | :--- |
| 🎬 **Live wallpapers** | Play local videos as desktop backgrounds using MPV. |
| 🔎 **Online discovery** | Browse MoeWalls, preview thumbnails and download videos with progress indicators. |
| 🗂️ **Wallpaper library** | Manage local videos and quickly select, import or shuffle wallpapers. |
| 🖥️ **Multi-monitor support** | Span, duplicate or assign wallpapers individually. |
| ✨ **Smooth transitions** | Configurable crossfade duration and automatic wallpaper rotation. |
| ⌨️ **Global shortcuts** | Switch wallpapers or pause playback without opening the app. |
| 🔔 **System tray** | Keep the manager out of the way with quick playback controls. |
| 🚀 **Windows startup** | Restore your last wallpaper automatically when you sign in. |

## Screenshots

<div align="center">
<img width="900" alt="Additional Video Wallpaper Manager interface screenshot" src="https://github.com/user-attachments/assets/810cabd0-6512-4af2-a517-317138537510" />
</div>

## What's new in v9.5

- Automatic wallpaper rotation every 30 minutes on a fresh installation.
- Shuffle-bag playback avoids repeats until the cycle completes.
- Keyword-based auto-download with a 24-hour refresh guard.
- New 60-minute interval preset.
- Existing settings retained when upgrading.

Auto-download requires saved keywords under **Settings → Auto Keywords** and the application must be running. Windows runtime verification for v9.5 is still pending.

[Read the changelog](CHANGELOG_v9.5.txt) · [Testing checklist](TEST_V95.md)

## Getting started

### Option 1 — Download an executable

Visit the [Releases page](https://github.com/avraniel/video_wallpaper_manager/releases) to download the published executable.

> [!NOTE]
> The published release is tagged `version4`. The current source includes v9.5 changes; a v9.5 executable is not currently published.

### Option 2 — Run from source

**Requirements:** Windows 10/11, Python 3.12 (64-bit recommended by the build guide), Git and [MPV](https://mpv.io/installation/).

Run in PowerShell:

```powershell
git clone https://github.com/avraniel/video_wallpaper_manager.git
cd video_wallpaper_manager
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe video_wallpaper_manager.py
```

Install MPV in PATH or at `C:\Program Files\MPV Player\mpv.exe`.

### Option 3 — Build a portable Windows executable

Run `BUILD_WINDOWS.bat` on Windows. The packaged application is created at:

```text
dist/VideoWallpaperManager/VideoWallpaperManager.exe
```

Keep the entire output directory together. For portable MPV bundling, follow the guides below. Do not disable Windows Smart App Control to run unsigned binaries.

[Windows build guide](BUILD_GUIDE.md) · [MPV bundle guide](MPV_BUNDLE_GUIDE.md)

## How to use

| Section | Purpose |
| --- | --- |
| Discover | Browse and download video wallpapers. |
| Library | Import, organize and apply local videos. |
| Display | Select monitor layout, transitions and playback settings. |
| Settings | Configure shortcuts, automation and Windows startup. |

### Default keyboard shortcuts

| Shortcut | Action |
| --- | --- |
| `Ctrl + Shift + N` | Next wallpaper |
| `Ctrl + Shift + P` | Previous wallpaper |
| `Ctrl + Shift + R` | Random wallpaper |
| `Ctrl + Shift + T` | Pause / resume |

Shortcuts can be customized in Settings. Application preferences are stored in `config.json`.

## Technology

Built with Python, PyQt6, MPV, Requests, Beautiful Soup, Pillow, screeninfo, pywin32 and psutil. See [requirements.txt](requirements.txt) for dependencies. Windows packaging uses PyInstaller.

## Contributing

Suggestions, bug reports and pull requests are welcome. When reporting a problem, include your Windows version, monitor configuration, application version and steps to reproduce it.

## License & credits

The application source is licensed under the [MIT License](LICENSE). Third-party software and wallpapers retain their respective licenses. Download and use wallpapers only where permitted.

Thanks to [MPV](https://mpv.io/), [MoeWalls](https://moewalls.com/), [PyInstaller](https://pyinstaller.org/) and [UPX](https://upx.github.io/).

---

<div align="center">

**Made with ❤️ by Raniel**

If you enjoy the project, consider giving it a ⭐.

[![Buy me a coffee](https://img.shields.io/badge/Buy%20me%20a%20coffee-FFDD00?style=for-the-badge&logo=buymeacoffee&logoColor=black)](https://buymeacoffee.com/avraniel)

</div>
