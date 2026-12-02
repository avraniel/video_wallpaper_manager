"""Windows per-user auto-start registration for Video Wallpaper Manager.

Uses HKCU Run; no elevated privileges or global Startup-folder changes.
Does not modify the registry until the user ticks the startup checkbox.
"""
import os
import subprocess
import sys

REGISTRY_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE_NAME = "VideoWallpaperManager"
STARTUP_FLAG = "--autostart"

def startup_command(*, executable=None, script=None, frozen=None):
    """Create a quoted command using the current installation paths."""
    executable = os.path.abspath(executable or sys.executable)
    if frozen is None:
        frozen = bool(getattr(sys, "frozen", False))
    if frozen:
        args = [executable, STARTUP_FLAG]
    else:
        pythonw = os.path.join(os.path.dirname(executable), "pythonw.exe")
        if os.path.isfile(pythonw):
            executable = pythonw
        script = os.path.abspath(script or os.path.join(os.path.dirname(__file__), "video_wallpaper_manager.py"))
        args = [executable, script, STARTUP_FLAG]
    return subprocess.list2cmdline(args)

def get_registered_command():
    if os.name != "nt":
        return None
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REGISTRY_PATH, 0, winreg.KEY_READ) as key:
            value, value_type = winreg.QueryValueEx(key, VALUE_NAME)
            return value if value_type == winreg.REG_SZ and isinstance(value, str) else None
    except FileNotFoundError:
        return None

def startup_enabled():
    cmd = get_registered_command()
    return cmd is not None and cmd.casefold() == startup_command().casefold()

def set_startup_enabled(enabled):
    if os.name != "nt":
        raise OSError("Windows startup is only supported on Windows")
    import winreg
    if enabled:
        # KEY_SET_VALUE avoids requiring write access to other key data.
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, REGISTRY_PATH, 0, winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, VALUE_NAME, 0, winreg.REG_SZ, startup_command())
    else:
        # Never delete another installation's Run entry accidentally.
        existing = get_registered_command()
        if existing is not None and existing.casefold() == startup_command().casefold():
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REGISTRY_PATH, 0, winreg.KEY_SET_VALUE) as key:
                winreg.DeleteValue(key, VALUE_NAME)
