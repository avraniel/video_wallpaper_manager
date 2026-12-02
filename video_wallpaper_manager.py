#!/usr/bin/env python3
"""
Video Wallpaper Manager - Complete Version with Format Selection
- Choose between MP4 (smaller) and WebM (better quality)
- Fixed MoeWalls download links
- Fixed auto-change timer
- Fixed tab references
- Added manual download option
- Improved error handling
"""
import sys
import os
import requests
import subprocess
import threading
import time
import json
import random
import ctypes
import ctypes.wintypes
import atexit
import signal
import psutil
import shutil
import tempfile
import webbrowser
from datetime import datetime
from collections import deque
from urllib.parse import quote, urljoin
from io import BytesIO
from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLineEdit, QPushButton, QLabel, QMessageBox, QTabWidget, 
    QComboBox, QSlider, QCheckBox, QGroupBox, QGridLayout, 
    QSpinBox, QSystemTrayIcon, QMenu, QProgressBar, QFileDialog, 
    QFrame, QScrollArea, QRadioButton, QButtonGroup, QStyle,
    QListWidget, QKeySequenceEdit
)
from PyQt6.QtGui import QPixmap, QIcon, QAction, QColor, QKeySequence
from PyQt6.QtCore import Qt, QThread, pyqtSignal, QTimer, QAbstractNativeEventFilter
from PIL import Image
from bs4 import BeautifulSoup
import win32gui
import win32con
import win32process
import win32api
from screeninfo import get_monitors
from startup_manager import startup_enabled, set_startup_enabled, startup_command, get_registered_command

# ==================== PATH CONFIGURATION ====================
# Persist settings in a writable user profile folder for packaged Windows EXEs.
# Keep the original settings location when running the source script directly.
if getattr(sys, "frozen", False):
    _settings_dir = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "VideoWallpaperManager")
    os.makedirs(_settings_dir, exist_ok=True)
else:
    _settings_dir = os.path.dirname(os.path.abspath(__file__))
SETTINGS_FILE = os.path.join(_settings_dir, "settings.json")
DEFAULT_VIDEO_PATH = os.path.join(os.path.expanduser("~"), "Videos", "wallpapers")

def load_settings():
    """Load settings from JSON file"""
    default_settings = {
        "video_path": DEFAULT_VIDEO_PATH,
        "library_paths": [],
        "check_subfolders": False,
        "preferred_format": "mp4"  # Default format
    }
    
    if os.path.exists(SETTINGS_FILE):
        try:
            with open(SETTINGS_FILE, 'r', encoding='utf-8') as f:
                settings = json.load(f)
                for key in default_settings:
                    if key not in settings:
                        settings[key] = default_settings[key]
                return settings
        except (json.JSONDecodeError, IOError) as e:
            print(f"Error loading settings: {e}")
            return default_settings
    return default_settings

def save_settings(settings):
    """Save settings to JSON file"""
    try:
        with open(SETTINGS_FILE + ".tmp", "w", encoding="utf-8") as f:
            json.dump(settings, f, indent=2)
        os.replace(SETTINGS_FILE + ".tmp", SETTINGS_FILE)
        return True
    except Exception as e:
        print(f"Error saving settings: {e}")
        return False

def get_video_path():
    """Get the video storage path from settings"""
    settings = load_settings()
    path = settings.get("video_path", DEFAULT_VIDEO_PATH)
    
    if not os.path.exists(path):
        try:
            os.makedirs(path)
        except Exception as e:
            print(f"Error creating video directory: {e}")
            path = DEFAULT_VIDEO_PATH
            if not os.path.exists(path):
                os.makedirs(path, exist_ok=True)
    
    return path

def get_config_file():
    """Get the configuration file path"""
    return os.path.join(get_video_path(), "config.json")

def get_log_file():
    """Get the log file path"""
    return os.path.join(get_video_path(), "wallpaper.log")

# Set global paths
SAVE_DIR = get_video_path()
CONFIG_FILE = get_config_file()
LOG_FILE = get_log_file()

# ==================== CONFIGURATION ====================
BASE_URL = "https://moewalls.com"
VIDEO_EXTENSIONS = (".mp4", ".webm", ".mkv")
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
MAX_RETRIES = 3
RETRY_DELAY = 1
PROCESS_CLEANUP_TIMEOUT = 3
PROCESS_HEALTH_CHECK_INTERVAL = 5

# Global hotkeys. Ctrl+Alt+<letter> is AltGr+<letter> on many keyboard layouts
# (French, German, ...) and would block typing, so the defaults add Shift.
HOTKEY_ACTIONS = ("next", "prev", "random", "toggle")
HOTKEY_LABELS = {
    "next": "Next wallpaper",
    "prev": "Previous wallpaper",
    "random": "Random (shuffle) wallpaper",
    "toggle": "Stop / start wallpapers",
}
DEFAULT_SHORTCUTS = {
    "next": "Ctrl+Alt+Shift+N",
    "prev": "Ctrl+Alt+Shift+P",
    "random": "Ctrl+Alt+Shift+R",
    "toggle": "Ctrl+Alt+Shift+T",
}
LOGIN_RESTORE_MAX_ATTEMPTS = 5       # tries when restoring the wallpaper at Windows login
LOGIN_RESTORE_RETRY_MS = 8000        # wait between tries
LOGIN_RESTORE_VERIFY_MS = 15000      # how long to wait before checking it attached

DEFAULT_SETTINGS = {
    "mode": "individual",
    "transition_duration": 1.2,
    "transition_fps": 60,
    "auto_change_enabled": True,
    "auto_change_interval": 1800,
    "monitor_assignments": {},
    "theme": "Dark",
    "accent_color": "#00d4aa",
    "library_paths": [],
    "preferred_format": "mp4"
}

# Windows constants
WS_EX_NOACTIVATE = 0x08000000
WS_EX_TRANSPARENT = 0x00000020
WS_EX_LAYERED = 0x00080000
WS_EX_TOOLWINDOW = 0x00000080
LWA_ALPHA = 0x00000002
SW_HIDE = 0
SW_SHOW = 5
SetLayeredWindowAttributes = ctypes.windll.user32.SetLayeredWindowAttributes

# ==================== GLOBAL STATE ====================
class AppState:
    def __init__(self):
        self.videos = []
        self.video_paths = set()
        self.current_index = 0
        self.last_video_path = None
        self.processes = {}
        self.process_info = {}
        self.monitors = []
        self.current_mode = DEFAULT_SETTINGS["mode"]
        self.monitor_assignments = {}
        self.transition_duration = DEFAULT_SETTINGS["transition_duration"]
        self.auto_change_enabled = DEFAULT_SETTINGS["auto_change_enabled"]
        self.auto_change_interval = DEFAULT_SETTINGS["auto_change_interval"]
        self.theme = DEFAULT_SETTINGS["theme"]
        self.transition_active = False
        self.log_entries = deque(maxlen=1000)
        self.lock = threading.RLock()
        self.shutting_down = False
        self.mpv_path = None
        self.process_monitor_running = False
        self.library_paths = set()
        self.save_dir = SAVE_DIR
        self.check_subfolders = False
        self.settings_tab = None
        self.display_tab = None
        self.library_tab = None
        self.auto_change_thread = None
        self.preferred_format = "mp4"
        # Keyword auto-download + shuffle
        self.keywords = []
        self.keyword_auto_download = True
        self.keyword_per_run = 3
        self.keyword_max_gb = 20
        self.last_keyword_refresh = 0.0
        self.keyword_thread = None
        self.shuffle_queue = []
        # Global hotkeys
        self.shortcuts_enabled = True
        self.shortcuts = dict(DEFAULT_SHORTCUTS)
        self.hotkeys = None
        self.hotkey_status = {}

    def log(self, message, level="INFO"):
        if self.shutting_down:
            return
        timestamp = datetime.now().strftime("%H:%M:%S")
        entry = f"[{timestamp}] [{level}] {message}"
        self.log_entries.append(entry)
        try:
            with open(LOG_FILE, "a", encoding="utf-8") as f:
                f.write(entry + "\n")
        except (IOError, OSError) as e:
            print(f"Failed to write to log: {e}")
        print(entry)

state = AppState()

# ==================== VIDEO LIBRARY MANAGEMENT ====================
def scan_folder_for_videos(folder, recursive=False):
    """Scan a folder for video files"""
    videos = []
    try:
        if recursive:
            for root, dirs, files in os.walk(folder):
                for file in files:
                    if file.lower().endswith(VIDEO_EXTENSIONS):
                        videos.append(os.path.join(root, file))
        else:
            for file in os.listdir(folder):
                if file.lower().endswith(VIDEO_EXTENSIONS):
                    full_path = os.path.join(folder, file)
                    if os.path.isfile(full_path):
                        videos.append(full_path)
    except Exception as e:
        state.log(f"Error scanning folder {folder}: {e}", "ERROR")
    
    return videos

def load_videos():
    """Load videos from all library paths"""
    settings = load_settings()
    check_subfolders = settings.get("check_subfolders", False)
    auto_dir = get_auto_dir()
    library_paths = ([state.save_dir]
                     + ([auto_dir] if os.path.isdir(auto_dir) else [])
                     + list(state.library_paths))
    paths = set()

    for library_path in library_paths:
        if not os.path.exists(library_path):
            state.log(f"Library path does not exist: {library_path}", "WARNING")
            continue
        paths.update(scan_folder_for_videos(library_path, check_subfolders))

    videos = sorted(paths)
    migrated = False
    with state.lock:
        state.videos = videos
        state.video_paths = paths
        if videos:
            for monitor, assignment in state.monitor_assignments.items():
                if isinstance(assignment, int):
                    state.monitor_assignments[monitor] = videos[assignment % len(videos)]
                    migrated = True
        state.current_index = videos.index(state.last_video_path) if state.last_video_path in paths else 0
    if migrated:
        save_config()
    state.log(f"Loaded {len(videos)} videos from {len(library_paths)} location(s)")


def monitor_video_index(monitor, default):
    assignment = state.monitor_assignments.get(monitor)
    if assignment in state.video_paths:
        return state.videos.index(assignment)
    return default % len(state.videos)


def add_library_path(path):
    """Add a new library path and scan for videos"""
    if os.path.exists(path) and os.path.isdir(path):
        if path not in state.library_paths:
            state.library_paths.add(path)
            
            settings = load_settings()
            settings["library_paths"] = list(state.library_paths)
            save_settings(settings)
            
            load_videos()
            save_config()
            state.log(f"Added library path: {path}")
            return True
    return False

def remove_library_path(path):
    """Remove a library path"""
    if path in state.library_paths:
        state.library_paths.remove(path)
        
        settings = load_settings()
        settings["library_paths"] = list(state.library_paths)
        save_settings(settings)
        
        load_videos()
        save_config()
        state.log(f"Removed library path: {path}")
        return True
    return False

def add_video_to_library(source_path):
    """Add a video to the main library"""
    if not os.path.exists(source_path):
        return None
        
    filename = os.path.basename(source_path)
    dest_path = os.path.join(state.save_dir, filename)
    
    if os.path.exists(dest_path):
        base, ext = os.path.splitext(filename)
        counter = 1
        while os.path.exists(dest_path):
            new_filename = f"{base}_{counter}{ext}"
            dest_path = os.path.join(state.save_dir, new_filename)
            counter += 1
    
    try:
        shutil.copy2(source_path, dest_path)
        state.log(f"Added video to library: {os.path.basename(dest_path)}")
        load_videos()
        return dest_path
    except Exception as e:
        state.log(f"Error adding video: {e}", "ERROR")
        return None

def change_video_storage_location(new_path):
    """Copy requested videos before committing the new storage location."""
    global SAVE_DIR, CONFIG_FILE, LOG_FILE
    old_path = state.save_dir
    if os.path.normcase(os.path.realpath(old_path)) == os.path.normcase(os.path.realpath(new_path)):
        return True

    reply = QMessageBox.question(
        None, "Copy Videos",
        f"Copy existing videos from\n{old_path}\nto\n{new_path}?",
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
    )
    new_config = os.path.join(new_path, "config.json")
    copied_paths = {}
    try:
        os.makedirs(new_path, exist_ok=True)
        if reply == QMessageBox.StandardButton.Yes and os.path.isdir(old_path):
            for entry in os.scandir(old_path):
                if not entry.is_file() or not entry.name.lower().endswith(VIDEO_EXTENSIONS):
                    continue
                destination = os.path.join(new_path, entry.name)
                if os.path.exists(destination):
                    if os.path.isfile(destination):
                        copied_paths[entry.path] = destination
                    continue
                with tempfile.NamedTemporaryFile(dir=new_path, delete=False) as temporary:
                    temporary_path = temporary.name
                try:
                    shutil.copy2(entry.path, temporary_path)
                    os.rename(temporary_path, destination)
                    copied_paths[entry.path] = destination
                finally:
                    if os.path.exists(temporary_path):
                        os.unlink(temporary_path)

        if not save_config(new_config, copied_paths):
            raise OSError("Could not save configuration in the new folder.")
        settings = load_settings()
        settings["video_path"] = new_path
        if not save_settings(settings):
            raise OSError("Could not save the new storage location.")
    except OSError as exc:
        state.log(f"Error changing storage location: {exc}", "ERROR")
        QMessageBox.warning(None, "Storage Location", str(exc))
        return False

    SAVE_DIR = new_path
    CONFIG_FILE = new_config
    LOG_FILE = os.path.join(new_path, "wallpaper.log")
    state.save_dir = new_path
    with state.lock:
        state.last_video_path = copied_paths.get(state.last_video_path, state.last_video_path)
        state.monitor_assignments = {
            monitor: copied_paths.get(path, path)
            for monitor, path in state.monitor_assignments.items()
        }
    load_videos()
    return True


# ==================== CONFIG & DATA ====================
def load_config():
    """Load configuration with validation"""
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
                config = json.load(f)
            
            if not isinstance(config, dict):
                state.log("Invalid config format, using defaults", "WARNING")
                return
            
            if isinstance(config.get('last_video_path'), str):
                state.last_video_path = config['last_video_path']

            if 'mode' in config and config['mode'] in ["span", "duplicate", "individual"]:
                state.current_mode = config['mode']
            
            if 'assignments' in config and isinstance(config['assignments'], dict):
                state.monitor_assignments = {}
                for k, v in config['assignments'].items():
                    try:
                        assignment = int(v) if not isinstance(v, str) or v.lstrip("-").isdigit() else v
                        state.monitor_assignments[int(k)] = assignment
                    except (ValueError, TypeError):
                        continue
                    
            if 'transition_duration' in config:
                try:
                    duration = float(config['transition_duration'])
                    state.transition_duration = max(0.5, min(3.0, duration))
                except (ValueError, TypeError):
                    pass
            
            if 'auto_change_enabled' in config:
                state.auto_change_enabled = bool(config['auto_change_enabled'])
            
            if 'auto_change_interval' in config:
                try:
                    interval = int(config['auto_change_interval'])
                    state.auto_change_interval = max(60, min(7200, interval))
                except (ValueError, TypeError):
                    pass
            
            if 'theme' in config:
                state.theme = config['theme']
            
            if 'library_paths' in config and isinstance(config['library_paths'], list):
                for path in config['library_paths']:
                    if os.path.exists(path) and os.path.isdir(path):
                        state.library_paths.add(path)
            
            if 'preferred_format' in config:
                state.preferred_format = config['preferred_format']
            
            if isinstance(config.get('keywords'), list):
                cleaned = []
                for kw in config['keywords']:
                    kw = " ".join(str(kw).split())[:60]
                    if kw and kw.lower() not in [c.lower() for c in cleaned]:
                        cleaned.append(kw)
                state.keywords = cleaned[:20]
            
            if 'keyword_auto_download' in config:
                state.keyword_auto_download = bool(config['keyword_auto_download'])
            
            for key, attr, lo, hi in (('keyword_per_run', 'keyword_per_run', 1, 10),
                                      ('keyword_max_gb', 'keyword_max_gb', 1, 200)):
                if key in config:
                    try:
                        setattr(state, attr, max(lo, min(hi, int(config[key]))))
                    except (ValueError, TypeError):
                        pass
            
            if 'shortcuts_enabled' in config:
                state.shortcuts_enabled = bool(config['shortcuts_enabled'])
            
            if isinstance(config.get('shortcuts'), dict):
                for action in HOTKEY_ACTIONS:
                    value = config['shortcuts'].get(action)
                    if isinstance(value, str) and parse_shortcut(value):
                        state.shortcuts[action] = value
            
            if 'last_keyword_refresh' in config:
                try:
                    state.last_keyword_refresh = float(config['last_keyword_refresh'])
                except (ValueError, TypeError):
                    pass
            
            state.log("Configuration loaded")
            
        except Exception as e:
            state.log(f"Error loading config: {e}", "ERROR")
    
    if not os.path.exists(state.save_dir):
        try:
            os.makedirs(state.save_dir)
        except Exception as e:
            state.log(f"Error creating save directory: {e}", "ERROR")

def save_config(config_file=None, relocated_paths=None):
    """Save configuration safely"""
    relocated_paths = relocated_paths or {}
    config = {
        'mode': state.current_mode,
        'last_video_path': relocated_paths.get(state.last_video_path, state.last_video_path),
        'assignments': {
            monitor: relocated_paths.get(path, path)
            for monitor, path in state.monitor_assignments.items()
        },
        'transition_duration': state.transition_duration,
        'auto_change_enabled': state.auto_change_enabled,
        'auto_change_interval': state.auto_change_interval,
        'theme': state.theme,
        'library_paths': list(state.library_paths),
        'preferred_format': state.preferred_format,
        'keywords': list(state.keywords),
        'keyword_auto_download': state.keyword_auto_download,
        'keyword_per_run': state.keyword_per_run,
        'keyword_max_gb': state.keyword_max_gb,
        'last_keyword_refresh': state.last_keyword_refresh,
        'shortcuts_enabled': state.shortcuts_enabled,
        'shortcuts': dict(state.shortcuts)
    }
    
    config_file = config_file or CONFIG_FILE
    temp_file = config_file + ".tmp"
    try:
        with open(temp_file, 'w', encoding='utf-8') as f:
            json.dump(config, f, indent=2)
            f.flush()
            os.fsync(f.fileno())
        
        os.replace(temp_file, config_file)
        state.log("Configuration saved")
        return True
            
    except Exception as e:
        state.log(f"Error saving config: {e}", "ERROR")
        try:
            if os.path.exists(temp_file):
                os.remove(temp_file)
        except OSError:
            pass
        return False

# ==================== PROCESS MANAGEMENT ====================
class ProcessManager:
    """Dedicated process manager for handling MPV processes"""
    
    @staticmethod
    def get_process_info(pid):
        """Get detailed process information using psutil"""
        try:
            process = psutil.Process(pid)
            with process.oneshot():
                return {
                    'pid': pid,
                    'name': process.name(),
                    'exe': process.exe(),
                    'cmdline': process.cmdline(),
                    'status': process.status(),
                    'create_time': process.create_time(),
                    'cpu_percent': process.cpu_percent(),
                    'memory_percent': process.memory_percent(),
                    'connections': len(process.connections()),
                    'is_running': process.is_running()
                }
        except psutil.NoSuchProcess:
            return {'pid': pid, 'is_running': False}
        except (psutil.AccessDenied, psutil.ZombieProcess) as e:
            state.log(f"Access denied to process {pid}: {e}", "WARNING")
            return {'pid': pid, 'is_running': False, 'error': str(e)}
        except Exception as e:
            state.log(f"Unexpected error getting process info for {pid}: {e}", "ERROR")
            return {'pid': pid, 'is_running': False}

    @staticmethod
    def is_zombie_process(pid):
        """Check if a process is a zombie"""
        try:
            process = psutil.Process(pid)
            return process.status() == psutil.STATUS_ZOMBIE
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            return False
        except Exception:
            return False

    @staticmethod
    def graceful_terminate(pid, timeout=PROCESS_CLEANUP_TIMEOUT):
        """Gracefully terminate a process with proper cleanup"""
        try:
            process = psutil.Process(pid)
            
            if ProcessManager.is_zombie_process(pid):
                state.log(f"Process {pid} is a zombie, killing forcefully", "WARNING")
                process.kill()
                return True
            
            state.log(f"Attempting graceful termination of process {pid}")
            process.terminate()
            
            gone, alive = psutil.wait_procs([process], timeout=timeout)
            
            if process in alive:
                state.log(f"Process {pid} did not terminate gracefully, force killing", "WARNING")
                process.kill()
                
                gone, alive = psutil.wait_procs([process], timeout=timeout/2)
                
                if process in alive:
                    state.log(f"Process {pid} still alive after kill", "ERROR")
                    return False
            
            try:
                handle = win32api.OpenProcess(win32con.PROCESS_TERMINATE, False, pid)
                if handle:
                    win32api.CloseHandle(handle)
            except (win32api.error, Exception):
                pass
            
            state.log(f"Process {pid} successfully terminated")
            return True
            
        except psutil.NoSuchProcess:
            return True
        except psutil.AccessDenied as e:
            state.log(f"Access denied terminating process {pid}: {e}", "ERROR")
            return False
        except Exception as e:
            state.log(f"Unexpected error terminating process {pid}: {e}", "ERROR")
            return False

    @staticmethod
    def kill_process_tree(pid, include_parent=True):
        """Kill an entire process tree"""
        try:
            parent = psutil.Process(pid)
            children = parent.children(recursive=True)
            
            for child in children:
                try:
                    ProcessManager.graceful_terminate(child.pid)
                except Exception as e:
                    state.log(f"Error killing child process {child.pid}: {e}", "ERROR")
            
            if include_parent:
                ProcessManager.graceful_terminate(pid)
                
            return True
            
        except psutil.NoSuchProcess:
            return True
        except Exception as e:
            state.log(f"Error killing process tree for {pid}: {e}", "ERROR")
            return False

    @staticmethod
    def stop_wallpaper_process(process):
        """Stop a player launched by this instance and drop its tracking entry."""
        try:
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=PROCESS_CLEANUP_TIMEOUT)
        except (OSError, subprocess.TimeoutExpired) as exc:
            state.log(f"Could not stop wallpaper process {process.pid}: {exc}", "ERROR")
        if process.poll() is not None:
            with state.lock:
                info = state.process_info.get(process.pid)
                if info and info["process"] is process:
                    del state.process_info[process.pid]

    @staticmethod
    def cleanup_dead_processes():
        """Clean up dead processes from state"""
        with state.lock:
            dead_pids = []
            
            for pid, info in list(state.process_info.items()):
                try:
                    if info["process"].poll() is not None:
                        dead_pids.append(pid)
                        state.log(f"Found dead/zombie process {pid}, cleaning up")
                except psutil.NoSuchProcess:
                    dead_pids.append(pid)
                except Exception:
                    dead_pids.append(pid)
            
            for pid in dead_pids:
                if pid in state.process_info:
                    del state.process_info[pid]
                
                for monitor_idx, procs in list(state.processes.items()):
                    state.processes[monitor_idx] = [p for p in procs if p.pid != pid]
            
            return len(dead_pids)

# ==================== PROCESS MONITOR THREAD ====================
class ProcessMonitorThread(QThread):
    """Background thread to monitor process health"""
    
    def __init__(self):
        super().__init__()
        self.running = False
        
    def run(self):
        self.running = True
        state.process_monitor_running = True
        
        while self.running and not state.shutting_down:
            try:
                ProcessManager.cleanup_dead_processes()
                
                for _ in range(PROCESS_HEALTH_CHECK_INTERVAL):
                    if not self.running or state.shutting_down:
                        break
                    time.sleep(1)
                    
            except Exception as e:
                state.log(f"Process monitor error: {e}", "ERROR")
                time.sleep(5)
    
    def stop(self):
        self.running = False
        state.process_monitor_running = False

# ==================== KEYWORD AUTO-DOWNLOAD ====================
KEYWORD_REFRESH_SECONDS = 24 * 60 * 60

def get_auto_dir():
    """Folder that holds auto-downloaded (keyword) videos"""
    return os.path.join(state.save_dir, "keyword_downloads")

def _manifest_path():
    return os.path.join(state.save_dir, "keyword_downloads.json")

def load_keyword_manifest():
    try:
        with open(_manifest_path(), "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and isinstance(data.get("items"), dict):
            return data
    except (OSError, ValueError):
        pass
    return {"items": {}}

def save_keyword_manifest(data):
    tmp = _manifest_path() + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        os.replace(tmp, _manifest_path())
    except OSError as e:
        state.log(f"Could not save keyword manifest: {e}", "ERROR")

def _videos_in_use():
    """Paths currently assigned to a monitor (never delete these)"""
    in_use = set()
    if state.last_video_path:
        in_use.add(state.last_video_path)
    in_use.update(path for path in state.monitor_assignments.values() if isinstance(path, str))
    return in_use

def prune_keyword_downloads(max_gb):
    """Delete the oldest auto-downloaded videos until under the size cap"""
    cap = int(max_gb * 1024 ** 3)
    data = load_keyword_manifest()
    files, total = [], 0
    for page, item in data["items"].items():
        f = item.get("file")
        if f and os.path.isfile(f):
            try:
                size = os.path.getsize(f)
            except OSError:
                continue
            total += size
            files.append((item.get("time", 0), page, f, size))
    files.sort()
    in_use = _videos_in_use()
    removed = 0
    for _, page, f, size in files:
        if total <= cap:
            break
        if f in in_use:
            continue
        try:
            os.remove(f)
            total -= size
            data["items"][page]["file"] = None
            removed += 1
            state.log(f"Removed old auto-download: {os.path.basename(f)}")
        except OSError as e:
            state.log(f"Could not remove {os.path.basename(f)}: {e}", "WARNING")
    if removed:
        save_keyword_manifest(data)
    return removed

def update_download_progress(bar, percent):
    bar.setRange(0, 0 if percent < 0 else 100)
    if percent >= 0:
        bar.setValue(percent)


class KeywordDownloadThread(QThread):
    """Searches saved keywords and downloads a few new wallpapers for each"""
    status = pyqtSignal(str)
    progress = pyqtSignal(int)
    done = pyqtSignal(int)

    def __init__(self, keywords, per_keyword, max_gb):
        super().__init__()
        self.keywords = keywords
        self.per_keyword = per_keyword
        self.max_gb = max_gb
        self._stop = False
        # Connect to our own methods so they run on the main (GUI) thread
        self.status.connect(self._on_status)
        self.progress.connect(self._on_progress)
        self.done.connect(self._on_done)

    def stop(self):
        self._stop = True

    def _pause(self, seconds):
        end = time.time() + seconds
        while time.time() < end and not self._stop and not state.shutting_down:
            time.sleep(0.25)

    def _halted(self):
        return self._stop or state.shutting_down

    def run(self):
        downloaded = 0
        searches_ok = 0
        try:
            manifest = load_keyword_manifest()
            items = manifest["items"]
            auto_dir = get_auto_dir()
            os.makedirs(auto_dir, exist_ok=True)
            fmt = state.preferred_format
            
            for kw in self.keywords:
                if self._halted():
                    break
                self.status.emit(f"Searching: {kw}")
                try:
                    results = search_wallpapers(kw)
                except Exception as e:
                    state.log(f"Keyword '{kw}': search failed: {e}", "WARNING")
                    continue
                searches_ok += 1
                
                fresh = [r for r in results if r.get("page") and r["page"] not in items]
                random.shuffle(fresh)
                if not fresh:
                    state.log(f"Keyword '{kw}': nothing new")
                    continue
                
                got, failures = 0, 0
                for r in fresh:
                    if got >= self.per_keyword or failures >= 3 or self._halted():
                        break
                    self.status.emit(f"Downloading ({kw}): {r.get('title', 'wallpaper')[:40]}")
                    try:
                        path = download_wallpaper(r, fmt, self.progress.emit, dest_dir=auto_dir)
                    except Exception as e:
                        failures += 1
                        state.log(f"Keyword '{kw}': download failed: {e}", "WARNING")
                        continue
                    items[r["page"]] = {"title": r.get("title", ""), "keyword": kw,
                                        "file": path, "time": time.time()}
                    save_keyword_manifest(manifest)
                    got += 1
                    downloaded += 1
                    self._pause(2)  # be polite to the site
                self._pause(2)
            
            prune_keyword_downloads(self.max_gb)
        except Exception as e:
            state.log(f"Keyword refresh error: {e}", "ERROR")
        finally:
            if searches_ok == 0 and not self._halted():
                # Nothing could be searched (offline?) - retry in about an hour
                # instead of waiting a full day.
                state.last_keyword_refresh = time.time() - KEYWORD_REFRESH_SECONDS + 3600
            self.done.emit(downloaded)

    def _on_status(self, text):
        tab = state.display_tab
        if tab is not None:
            tab.kw_status.setText(text)
            tab.kw_progress.show()
            self._on_progress(-1)

    def _on_progress(self, percent):
        tab = state.display_tab
        if tab is not None:
            update_download_progress(tab.kw_progress, percent)

    def _on_done(self, count):
        state.log(f"Keyword refresh finished: {count} new video(s)")
        tab = state.display_tab
        if tab is not None:
            tab.kw_progress.hide()
            tab.kw_status.setText(f"Last refresh: {count} new video(s)")
            if count and not state.shutting_down:
                tab.window().notify_download(
                    f"Downloaded {count} new wallpaper{'s' if count != 1 else ''}."
                )
        save_config()
        try:
            load_videos()
            state.shuffle_queue = []
            if state.library_tab:
                state.library_tab.refresh_library()
            if state.settings_tab:
                state.settings_tab.update_statistics()
        except Exception as e:
            state.log(f"Error after keyword refresh: {e}", "ERROR")

def start_keyword_refresh(force=False):
    """Start a keyword refresh if one is due (or forced). Returns True if started."""
    if state.shutting_down or not state.keywords:
        return False
    if state.keyword_thread is not None and state.keyword_thread.isRunning():
        return False
    if not force:
        if not state.keyword_auto_download:
            return False
        if time.time() - state.last_keyword_refresh < KEYWORD_REFRESH_SECONDS:
            return False
    state.last_keyword_refresh = time.time()
    save_config()
    state.log(f"Keyword refresh started ({len(state.keywords)} keyword(s))")
    state.keyword_thread = KeywordDownloadThread(
        list(state.keywords), state.keyword_per_run, state.keyword_max_gb)
    state.keyword_thread.start()
    return True

# ==================== GLOBAL HOTKEYS ====================
MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN, MOD_NOREPEAT = 0x1, 0x2, 0x4, 0x8, 0x4000
WM_HOTKEY = 0x0312
ERROR_HOTKEY_ALREADY_REGISTERED = 1409
HOTKEY_ID_BASE = 0xB000
HOTKEY_DEBOUNCE_SECONDS = 0.35

_VK_NAMED = {
    "LEFT": 0x25, "UP": 0x26, "RIGHT": 0x27, "DOWN": 0x28,
    "HOME": 0x24, "END": 0x23, "PGUP": 0x21, "PGDOWN": 0x22,
    "PAGEUP": 0x21, "PAGEDOWN": 0x22, "INS": 0x2D, "INSERT": 0x2D,
    "DEL": 0x2E, "DELETE": 0x2E, "SPACE": 0x20,
}

def parse_shortcut(text):
    """'Ctrl+Alt+Shift+N' -> (modifiers, virtual_key), or None if invalid/unsafe.

    A shortcut needs at least one of Ctrl / Alt / Win, so a global hotkey can
    never swallow plain typing (or Shift+letter)."""
    parts = [p.strip() for p in str(text).split("+") if p.strip()]
    mods, key = 0, None
    for part in parts:
        up = part.upper()
        if up in ("CTRL", "CONTROL"):
            mods |= MOD_CONTROL
        elif up == "ALT":
            mods |= MOD_ALT
        elif up == "SHIFT":
            mods |= MOD_SHIFT
        elif up in ("WIN", "META", "SUPER"):
            mods |= MOD_WIN
        elif key is None:
            key = up
        else:
            return None
    if key is None or not (mods & (MOD_CONTROL | MOD_ALT | MOD_WIN)):
        return None
    if len(key) == 1 and key.isascii() and (key.isalpha() or key.isdigit()):
        return mods, ord(key)
    if key in _VK_NAMED:
        return mods, _VK_NAMED[key]
    if key.startswith("F") and key[1:].isdigit() and 1 <= int(key[1:]) <= 24:
        return mods, 0x6F + int(key[1:])
    return None

def shortcut_warning(text):
    """Return a warning string for risky-but-valid shortcuts, else ''."""
    parsed = parse_shortcut(text)
    if not parsed:
        return ""
    mods, vk = parsed
    is_char = (0x30 <= vk <= 0x39) or (0x41 <= vk <= 0x5A)
    if is_char and (mods & MOD_CONTROL) and (mods & MOD_ALT) and not (mods & (MOD_SHIFT | MOD_WIN)):
        return "Ctrl+Alt+letter is AltGr+letter on many keyboards; add Shift to be safe."
    return ""

_user32_hotkeys = None

def _get_user32():
    global _user32_hotkeys
    if _user32_hotkeys is None:
        u = ctypes.WinDLL("user32", use_last_error=True)
        u.RegisterHotKey.argtypes = [ctypes.wintypes.HWND, ctypes.c_int,
                                     ctypes.wintypes.UINT, ctypes.wintypes.UINT]
        u.RegisterHotKey.restype = ctypes.wintypes.BOOL
        u.UnregisterHotKey.argtypes = [ctypes.wintypes.HWND, ctypes.c_int]
        u.UnregisterHotKey.restype = ctypes.wintypes.BOOL
        _user32_hotkeys = u
    return _user32_hotkeys

def toggle_wallpapers():
    """Stop wallpapers if any are running, otherwise start them."""
    with state.lock:
        running = any(p is not None and p.poll() is None
                      for procs in state.processes.values() for p in procs)
    if running:
        stop_wallpapers()
    else:
        start_wallpaper()

class HotkeyManager(QAbstractNativeEventFilter):
    """System-wide hotkeys via Win32 RegisterHotKey (no extra dependencies).

    Registered on the GUI thread; Windows posts WM_HOTKEY to that thread's
    message queue, which Qt hands to this filter."""

    def __init__(self):
        super().__init__()
        self.ids = {}          # hotkey id -> action name
        self.last_fire = 0.0

    def unregister_all(self):
        if not self.ids:
            return
        try:
            user32 = _get_user32()
            for hk_id in list(self.ids):
                user32.UnregisterHotKey(None, hk_id)
        except Exception as e:
            state.log(f"Error unregistering hotkeys: {e}", "WARNING")
        self.ids = {}

    def register_all(self):
        """(Re)register every shortcut. Returns {action: 'ok' | reason}."""
        self.unregister_all()
        results = {}
        if not state.shortcuts_enabled:
            return results
        try:
            user32 = _get_user32()
        except Exception as e:
            state.log(f"Hotkeys unavailable: {e}", "ERROR")
            return {a: "unavailable" for a in HOTKEY_ACTIONS}
        for n, action in enumerate(HOTKEY_ACTIONS, start=1):
            parsed = parse_shortcut(state.shortcuts.get(action, ""))
            if not parsed:
                results[action] = "invalid shortcut"
                continue
            mods, vk = parsed
            hk_id = HOTKEY_ID_BASE + n
            if user32.RegisterHotKey(None, hk_id, mods | MOD_NOREPEAT, vk):
                self.ids[hk_id] = action
                results[action] = "ok"
            else:
                err = ctypes.get_last_error()
                results[action] = ("already used by another app"
                                   if err == ERROR_HOTKEY_ALREADY_REGISTERED
                                   else f"could not register (error {err})")
                state.log(f"Hotkey '{action}' ({state.shortcuts.get(action)}): {results[action]}", "WARNING")
        return results

    def nativeEventFilter(self, eventType, message):
        try:
            if bytes(eventType) == b"windows_generic_MSG":
                msg = ctypes.wintypes.MSG.from_address(int(message))
                if msg.message == WM_HOTKEY and msg.wParam in self.ids:
                    self.fire(self.ids[msg.wParam])
                    return True, 0
        except Exception as e:
            state.log(f"Hotkey event error: {e}", "ERROR")
        return False, 0

    def fire(self, action):
        now = time.time()
        if now - self.last_fire < HOTKEY_DEBOUNCE_SECONDS or state.shutting_down:
            return
        self.last_fire = now
        handlers = {
            "next": next_wallpaper,
            "prev": prev_wallpaper,
            "random": random_wallpaper,
            "toggle": toggle_wallpapers,
        }
        handler = handlers.get(action)
        if handler:
            state.log(f"Hotkey: {HOTKEY_LABELS.get(action, action)}")
            # Run after this event returns so the message loop is not blocked.
            QTimer.singleShot(0, handler)

# ==================== AUTO-CHANGE TIMER ====================
class AutoChangeThread(QThread):
    """Thread for auto-changing wallpapers"""
    change_signal = pyqtSignal()
    
    def __init__(self):
        super().__init__()
        self.running = False
        self.change_signal.connect(self.do_change)
        
    def do_change(self):
        """Safely trigger wallpaper change in main thread"""
        if state.auto_change_enabled and len(state.videos) > 1 and not state.shutting_down:
            state.log("Auto-change: Changing wallpaper")
            random_wallpaper()
        
    def run(self):
        self.running = True
        state.log("Auto-change thread started")
        
        while self.running and not state.shutting_down:
            try:
                if state.auto_change_enabled and len(state.videos) > 1:
                    interval = state.auto_change_interval
                    minutes = interval // 60
                    state.log(f"Auto-change: Next change in {minutes} minute(s)")
                    
                    for i in range(interval):
                        if not self.running or state.shutting_down or not state.auto_change_enabled:
                            break
                        time.sleep(1)
                        
                        if i > 0 and i % 60 == 0:
                            remaining = (interval - i) // 60
                            if remaining > 0:
                                state.log(f"Auto-change: {remaining} minute(s) remaining")
                    
                    if (self.running and not state.shutting_down and 
                        state.auto_change_enabled and len(state.videos) > 1):
                        self.change_signal.emit()
                else:
                    time.sleep(1)
                    
            except Exception as e:
                state.log(f"Auto-change thread error: {e}", "ERROR")
                time.sleep(5)
        
        state.log("Auto-change thread stopped")
                
    def stop(self):
        state.log("Stopping auto-change thread")
        self.running = False

# ==================== CLEANUP HANDLER ====================
def cleanup_handler():
    """Enhanced cleanup with specific exception handling"""
    state.shutting_down = True
    state.log("Application closing, performing graceful cleanup...")
    
    if hasattr(state, 'process_monitor') and state.process_monitor:
        try:
            state.process_monitor.stop()
            state.process_monitor.wait(2000)
        except Exception as e:
            state.log(f"Error stopping process monitor: {e}", "ERROR")
    
    if state.hotkeys is not None:
        try:
            state.hotkeys.unregister_all()
        except Exception as e:
            state.log(f"Error releasing hotkeys: {e}", "ERROR")
    
    if state.keyword_thread is not None:
        try:
            state.keyword_thread.stop()
            state.keyword_thread.wait(2000)
        except Exception as e:
            state.log(f"Error stopping keyword thread: {e}", "ERROR")
    
    if state.auto_change_thread:
        try:
            state.auto_change_thread.stop()
            state.auto_change_thread.wait(2000)
        except Exception as e:
            state.log(f"Error stopping auto-change thread: {e}", "ERROR")
    
    stop_wallpapers()
    
    state.log("Cleanup completed")

def signal_handler(signum, frame):
    """Handle termination signals"""
    state.log(f"Received signal {signum}, shutting down...")
    cleanup_handler()
    sys.exit(0)

signal.signal(signal.SIGINT, signal_handler)
signal.signal(signal.SIGTERM, signal_handler)
atexit.register(cleanup_handler)

# ==================== MPV MANAGEMENT ====================
def find_mpv():
    """Find mpv executable in common locations with caching"""
    if state.mpv_path:
        return state.mpv_path
    
    # Where a bundled copy of mpv would live relative to this app, covering
    # both PyInstaller layouts: onedir (exe + files side by side, or exe +
    # "_internal"/bundle dir when using the default contents_directory), and
    # onefile (files unpacked at runtime under sys._MEIPASS).
    exe_dir = os.path.dirname(sys.executable)
    bundle_dir = getattr(sys, '_MEIPASS', exe_dir)
    
    possible_paths = [
        "mpv",
        "mpv.exe",
        # Bundled directly beside the exe (flat layout / contents_directory='.')
        os.path.join(exe_dir, "mpv.exe"),
        os.path.join(exe_dir, "mpv", "mpv.exe"),
        # Bundled inside PyInstaller's internal/onefile extraction dir
        os.path.join(bundle_dir, "mpv.exe"),
        os.path.join(bundle_dir, "mpv", "mpv.exe"),
        os.path.join(os.environ.get('PROGRAMFILES', ''), "mpv", "mpv.exe"),
        os.path.join(os.environ.get('PROGRAMFILES', ''), "MPV Player", "mpv.exe"),
        os.path.join(os.environ.get('PROGRAMFILES(X86)', ''), "mpv", "mpv.exe"),
        os.path.join(os.path.expanduser("~"), "scoop", "apps", "mpv", "current", "mpv.exe"),
        os.path.join(os.path.expanduser("~"), "AppData", "Local", "Programs", "mpv", "mpv.exe"),
    ]
    
    for path in possible_paths:
        try:
            result = subprocess.run(
                [path, "--version"], 
                capture_output=True, 
                text=True, 
                timeout=2,
                creationflags=subprocess.CREATE_NO_WINDOW if hasattr(subprocess, 'CREATE_NO_WINDOW') else 0
            )
            if result.returncode == 0:
                state.mpv_path = path
                state.log(f"Found mpv at: {path}")
                return path
        except (subprocess.SubprocessError, FileNotFoundError, PermissionError):
            continue
        except Exception as e:
            state.log(f"Unexpected error checking mpv at {path}: {e}", "DEBUG")
            continue
    
    state.log("MPV not found in PATH or common locations", "ERROR")
    return None

def verify_mpv():
    """Verify mpv is available and show error if not"""
    mpv_path = find_mpv()
    if not mpv_path:
        QMessageBox.critical(
            None, 
            "MPV Not Found",
            "MPV player is required but not found.\n\n"
            "Please install mpv:\n"
            "1. Download from: https://mpv.io/installation/\n"
            "2. Add to PATH or install in default location\n"
            "3. Restart the application"
        )
        return False
    return True

# ==================== WINDOW MANAGEMENT ====================
def find_window(pid, timeout=15):
    """Find the real MPV video-rendering window for this process.

    Important on Windows 11 / MPV 0.41+: MPV can create BOTH a top-level
    ``mpv-smtc`` helper window and a top-level ``mpv`` renderer.  The first
    EnumWindows match is *not* necessarily the renderer.  Reparenting the
    SMTC helper leaves the real video window top-level; Win+D then minimizes
    it and desktop clicks can be intercepted.  Never use ``mpv-smtc`` as a
    fallback for wallpaper playback.
    """
    deadline = time.monotonic() + max(0, timeout)
    last_classes = []
    while not state.shutting_down:
        renderers = []
        matching_classes = []

        def callback(hwnd, _):
            try:
                _, found_pid = win32process.GetWindowThreadProcessId(hwnd)
                if found_pid != pid:
                    return
                cls = win32gui.GetClassName(hwnd)
                matching_classes.append((hwnd, cls))
                # Main MPV video HWND on the Windows builds used here.
                # Deliberately exclude the 'mpv-smtc' media-control helper.
                if cls.lower() == 'mpv' and win32gui.IsWindow(hwnd):
                    renderers.append(hwnd)
            except Exception:
                return

        try:
            win32gui.EnumWindows(callback, None)
        except win32gui.error as exc:
            state.log(f"MPV window enumeration failed for pid={pid}: {exc}", "WARNING")

        if renderers:
            # Prefer a visible video renderer when more than one is present.
            hwnd = next((h for h in renderers if win32gui.IsWindowVisible(h)), renderers[0])
            state.log(f"v9: selected MAIN MPV video window pid={pid} HWND={hwnd}, "
                      f"class={win32gui.GetClassName(hwnd)}, matches={matching_classes}")
            return hwnd
        last_classes = matching_classes
        if time.monotonic() >= deadline:
            break
        time.sleep(0.1)
    state.log(f"v9: no main MPV video window for pid={pid}; "
              f"seen={last_classes}. Refusing to attach mpv-smtc helper.", "ERROR")
    return None


def get_tracked_video_window(pid):
    """Use the previously attached HWND for active wallpapers.

    Attached MPV renderers are children of WorkerW and therefore don't show
    up in a top-level EnumWindows search.  This is important during fades.
    """
    with state.lock:
        info = state.process_info.get(pid, {})
        hwnd = info.get('hwnd')
    if hwnd and win32gui.IsWindow(hwnd):
        try:
            _, owner_pid = win32process.GetWindowThreadProcessId(hwnd)
            if owner_pid == pid and win32gui.GetClassName(hwnd).lower() == 'mpv':
                return hwnd
        except Exception:
            pass
    return None

def set_window_opacity(hwnd, opacity):
    """Set window opacity with validation"""
    try:
        if win32gui.IsWindow(hwnd):
            result = SetLayeredWindowAttributes(hwnd, 0, int(opacity), LWA_ALPHA)
            return result != 0
    except (ctypes.ArgumentError, OSError, Exception):
        pass
    return False

def prepare_window_styles(hwnd):
    """Prepare window styles for wallpaper"""
    try:
        if not win32gui.IsWindow(hwnd):
            return False
        
        try:
            style = win32gui.GetWindowLong(hwnd, win32con.GWL_STYLE)
            ex_style = win32gui.GetWindowLong(hwnd, win32con.GWL_EXSTYLE)
        except win32gui.error as e:
            state.log(f"Error getting window styles: {e}", "ERROR")
            return False
        
        style = win32con.WS_POPUP | win32con.WS_CLIPCHILDREN | win32con.WS_CLIPSIBLINGS
        try:
            win32gui.SetWindowLong(hwnd, win32con.GWL_STYLE, style)
        except win32gui.error as e:
            state.log(f"Error setting window style: {e}", "ERROR")
            return False
        
        ex_style |= (WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW)
        try:
            win32gui.SetWindowLong(hwnd, win32con.GWL_EXSTYLE, ex_style)
        except win32gui.error as e:
            state.log(f"Error setting extended style: {e}", "ERROR")
            return False
        
        return True
        
    except Exception as e:
        state.log(f"Unexpected error in prepare_window_styles: {e}", "ERROR")
        return False

# Windows Explorer desktop layouts vary between Windows 10 and 11.
# In particular, SHELLDLL_DefView may be hosted by Progman itself.
def _desktop_child_order(parent):
    """Read direct child window Z-order (top to bottom), without changing it."""
    children = []
    try:
        hwnd = win32gui.GetWindow(parent, win32con.GW_CHILD)
        seen = set()
        while hwnd and hwnd not in seen and len(children) < 256:
            seen.add(hwnd)
            children.append((hwnd, win32gui.GetClassName(hwnd)))
            hwnd = win32gui.GetWindow(hwnd, win32con.GW_HWNDNEXT)
    except Exception as exc:
        state.log(f"v8: cannot enumerate Progman children: {exc}", "WARNING")
    return children


def _initialize_explorer_wallpaper_host(progman):
    """Request the wallpaper layer for both modern and older Explorer layouts.

    0x052C is undocumented.  Newer Windows 11 configurations may create a
    WorkerW child of Progman for the wallpaper after the (0xD, 1) variant.
    """
    try:
        user32 = ctypes.windll.user32
        send = user32.SendMessageTimeoutW
        send.argtypes = [ctypes.wintypes.HWND, ctypes.wintypes.UINT,
                         ctypes.wintypes.WPARAM, ctypes.wintypes.LPARAM,
                         ctypes.wintypes.UINT, ctypes.wintypes.UINT,
                         ctypes.POINTER(ctypes.c_size_t)]
        send.restype = ctypes.c_void_p
        for wp, lp in ((0xD, 0), (0xD, 1)):
            result = ctypes.c_size_t(0)
            delivered = send(progman, 0x052C, wp, lp, 0x0002, 1200, ctypes.byref(result))
            state.log(f"v8: Explorer wallpaper init 0x052C wp={wp:#x} lp={lp} delivered={bool(delivered)}")
    except Exception as exc:
        state.log(f"v8: Explorer wallpaper init failed: {exc}", "WARNING")


def find_desktop_host():
    """Use modern Progman child WorkerW first; then classic sibling WorkerW.

    Avoid parenting MPV directly to Progman: previous builds blocked desktop
    right-click and were hidden by Win+D on this Windows 11 system.
    """
    progman = win32gui.FindWindow("Progman", None)
    if not progman or not win32gui.IsWindow(progman):
        state.log("v8: Explorer Progman unavailable", "ERROR")
        return None, None

    # Avoid repeatedly sending an undocumented shell command for each monitor.
    # Request the raised-desktop WorkerW only when it is not already present.
    existing = _desktop_child_order(progman)
    if not any(cls == "WorkerW" for _, cls in existing):
        _initialize_explorer_wallpaper_host(progman)
        # The shell may create WorkerW shortly after the message returns.
        time.sleep(0.15)

    order = []
    def collect(hwnd, _):
        try:
            cls = win32gui.GetClassName(hwnd)
            if cls in ("WorkerW", "Progman"):
                order.append((hwnd, cls))
        except Exception:
            pass
    win32gui.EnumWindows(collect, None)
    icon_hosts = [(hwnd, cls) for hwnd, cls in order
                  if win32gui.FindWindowEx(hwnd, 0, "SHELLDLL_DefView", None)]
    if len(icon_hosts) != 1:
        state.log(f"v8: unsafe icon hosts={icon_hosts}", "ERROR")
        return None, None
    icon_host, icon_class = icon_hosts[0]
    icon_index = next(i for i, (h, _) in enumerate(order) if h == icon_host)
    state.log(f"v8: Progman={progman}, icon_host={icon_host} ({icon_class}), "
              f"top_level_WorkerW={sum(c == 'WorkerW' for _, c in order)}, "
              f"icon_host_top_level_index={icon_index}")

    # New Windows 11 'raised desktop': icons (SHELLDLL_DefView) AND wallpaper
    # WorkerW can both be direct children of Progman.  WorkerW should appear
    # *after* SHELLDLL_DefView in child Z-order (top to bottom).
    if icon_host == progman:
        children = _desktop_child_order(progman)
        state.log(f"v8: Progman children top-to-bottom={children[:30]}")
        icons = [(i, h) for i, (h, cls) in enumerate(children)
                 if cls == "SHELLDLL_DefView"]
        if len(icons) == 1:
            icon_child_index = icons[0][0]
            for i, (hwnd, cls) in enumerate(children):
                if cls != "WorkerW" or i <= icon_child_index:
                    continue
                if win32gui.FindWindowEx(hwnd, 0, "SHELLDLL_DefView", None):
                    continue
                if not win32gui.IsWindowVisible(hwnd):
                    continue
                rect = win32gui.GetWindowRect(hwnd)
                width, height = rect[2] - rect[0], rect[3] - rect[1]
                if width < 200 or height < 200:
                    continue
                state.log(f"v8: selected nested WorkerW={hwnd}, rect={rect}, "
                          f"below_icon_child={icons[0][1]}")
                return hwnd, "ProgmanChildWorkerW"
        state.log("v8: no usable Progman child WorkerW below icons", "WARNING")

    # Older Explorer: a top-level empty WorkerW behind the icon host.
    for hwnd, cls in order[icon_index + 1:]:
        if cls != "WorkerW" or not win32gui.IsWindowVisible(hwnd):
            continue
        if win32gui.FindWindowEx(hwnd, 0, "SHELLDLL_DefView", None):
            continue
        rect = win32gui.GetWindowRect(hwnd)
        if rect[2] - rect[0] < 200 or rect[3] - rect[1] < 200:
            continue
        state.log(f"v8: selected classic background WorkerW={hwnd}, rect={rect}")
        return hwnd, "TopLevelWorkerW"

    state.log("v8: no verified wallpaper host. Safe failure: keeping desktop interactive.", "ERROR")
    return None, None


def enforce_wallpaper_click_through(hwnd):
    """Keep MPV out of activation and normal hit-testing after reparenting.

    This is a defensive style configuration, not a guarantee that an Explorer
    desktop host will forward every click on every Windows build.
    """
    try:
        flags = win32gui.GetWindowLong(hwnd, win32con.GWL_EXSTYLE)
        flags |= (WS_EX_NOACTIVATE | WS_EX_TRANSPARENT | WS_EX_LAYERED | WS_EX_TOOLWINDOW)
        win32gui.SetWindowLong(hwnd, win32con.GWL_EXSTYLE, flags)
        # Fully opaque video; layered style permits Windows to use transparent hit-testing.
        if not set_window_opacity(hwnd, 255):
            state.log(f"v7: layered-window opacity update failed for HWND={hwnd}", "WARNING")
        win32gui.SetWindowPos(hwnd, win32con.HWND_BOTTOM, 0, 0, 0, 0,
            win32con.SWP_NOMOVE | win32con.SWP_NOSIZE |
            win32con.SWP_NOACTIVATE | win32con.SWP_FRAMECHANGED)
        state.log(f"v8: click-through styles HWND={hwnd}: {hex(win32gui.GetWindowLong(hwnd, win32con.GWL_EXSTYLE))}")
    except Exception as exc:
        state.log(f"v7: click-through configuration failed: {exc}", "ERROR")


def watch_desktop_window(hwnd, host):
    """Monitor Show Desktop effects without manipulating the Explorer host.

    If Explorer hides an attached child, request nonactivating show. Never make
    the window topmost and never restore a foreground application window.
    """
    was_hidden = False
    while not state.shutting_down:
        time.sleep(1.5)
        try:
            if not win32gui.IsWindow(hwnd):
                return
            # Raised-desktop hosts may report a surprising GetParent() value.
            # Log the discrepancy rather than interrupting wallpaper playback.
            reported_parent = win32gui.GetParent(hwnd)
            if reported_parent != host and not getattr(state, '_v8_parent_warned', False):
                state.log(f"v8: watchdog parent report HWND={hwnd} expected={host} got={reported_parent}", "WARNING")
                state._v8_parent_warned = True
            minimized = bool(win32gui.IsIconic(hwnd))
            visible = bool(win32gui.IsWindowVisible(hwnd))
            if minimized or not visible:
                if not was_hidden:
                    state.log(f"v8: hidden wallpaper HWND={hwnd}, iconic={minimized}, visible={visible}; attempting nonactivating restore", "WARNING")
                    was_hidden = True
                if minimized:
                    win32gui.ShowWindow(hwnd, getattr(win32con, 'SW_SHOWNOACTIVATE', 4))
                else:
                    win32gui.ShowWindow(hwnd, getattr(win32con, 'SW_SHOWNA', 8))
                win32gui.SetWindowPos(hwnd, win32con.HWND_BOTTOM, 0, 0, 0, 0,
                    win32con.SWP_NOMOVE | win32con.SWP_NOSIZE | win32con.SWP_NOACTIVATE)
            elif was_hidden:
                state.log(f"v7: wallpaper HWND={hwnd} visible again")
                was_hidden = False
        except Exception as exc:
            state.log(f"v7: desktop visibility check failed: {exc}", "WARNING")
            return


def attach_to_desktop(hwnd, x, y, w, h):
    """Attach MPV below desktop icon layer, verifying parent and child order."""
    host, kind = find_desktop_host()
    if not host:
        return False
    try:
        style = win32gui.GetWindowLong(hwnd, win32con.GWL_STYLE)
        style = (style & ~win32con.WS_POPUP) | win32con.WS_CHILD | win32con.WS_VISIBLE
        win32gui.SetWindowLong(hwnd, win32con.GWL_STYLE, style)
        old_parent = win32gui.SetParent(hwnd, host)
        actual_parent = win32gui.GetParent(hwnd)
        if actual_parent != host:
            state.log(f"SetParent verification failed: expected={host} got={actual_parent}", "ERROR")
            return False
        # ScreenToClient handles nonzero desktop origins more consistently than
        # subtracting the host's outer (potentially DPI-adjusted) window rect.
        local_x, local_y = win32gui.ScreenToClient(host, (x, y))
        win32gui.SetWindowPos(
            hwnd, win32con.HWND_BOTTOM, local_x, local_y, w, h,
            win32con.SWP_NOACTIVATE | win32con.SWP_FRAMECHANGED | win32con.SWP_SHOWWINDOW)
        # Legacy Progman validation (v6 deliberately never selects this host).
        if kind == "Progman":
            icon_view = win32gui.FindWindowEx(host, 0, "SHELLDLL_DefView", None)
            if not icon_view:
                state.log("Desktop icons moved during attach; stopping playback", "ERROR")
                return False
            # A bottom sibling has no child below it in the Z-order.
            below = win32gui.GetWindow(hwnd, win32con.GW_HWNDNEXT)
            state.log(f"Progman bottom-child verification: mpv={hwnd}, "
                      f"icon_view={icon_view}, below_mp4={below}")
            if below:
                state.log("MPV was not placed at the bottom of Progman child order", "ERROR")
                return False
        enforce_wallpaper_click_through(hwnd)
        threading.Thread(target=watch_desktop_window, args=(hwnd, host), daemon=True).start()
        state.log(f"MPV desktop attachment verified: HWND={hwnd}, host={host} "
                  f"({kind}), old_parent={old_parent}, rect=({x},{y},{w},{h}), "
                  f"visible={win32gui.IsWindowVisible(hwnd)}, "
                  f"styles={hex(win32gui.GetWindowLong(hwnd, win32con.GWL_EXSTYLE))}")
        return True
    except Exception as exc:
        state.log(f"Desktop attachment failed ({kind} host {host}): {exc}", "ERROR")
        return False


def keep_at_bottom(hwnd):
    """Keep window at bottom with health checks"""
    check_interval = 2
    while not state.shutting_down:
        try:
            if not win32gui.IsWindow(hwnd):
                break
            
            try:
                current_z = win32gui.GetWindow(hwnd, win32con.GW_HWNDPREV)
                if current_z != 0:
                    win32gui.SetWindowPos(
                        hwnd, win32con.HWND_BOTTOM, 0, 0, 0, 0,
                        win32con.SWP_NOMOVE | win32con.SWP_NOSIZE |
                        win32con.SWP_NOACTIVATE | 0x0200
                    )
            except win32gui.error as e:
                if "invalid window handle" in str(e).lower():
                    break
                
        except Exception:
            break
            
        time.sleep(check_interval)

# ==================== MONITOR MANAGEMENT ====================
def detect_monitors():
    """Detect monitors with fallback"""
    try:
        monitors = []
        for m in get_monitors():
            monitors.append({
                'x': m.x, 'y': m.y, 
                'width': m.width, 'height': m.height, 
                'is_primary': m.is_primary
            })
        
        if not monitors:
            monitors.append({'x': 0, 'y': 0, 'width': 1920, 'height': 1080, 'is_primary': True})
            state.log("No monitors detected, using fallback resolution", "WARNING")
        
        monitors.sort(key=lambda x: x['x'])
        state.monitors = monitors
        state.log(f"Detected {len(monitors)} monitor(s)")
        return True
        
    except Exception as e:
        state.log(f"Monitor detection error: {e}", "ERROR")
        state.monitors = [{'x': 0, 'y': 0, 'width': 1920, 'height': 1080, 'is_primary': True}]
        return False

def get_monitor_geometry(monitor_idx=None):
    """Get geometry for specific monitor or combined span"""
    if not state.monitors:
        return (0, 0, 1920, 1080)
        
    if monitor_idx is not None and 0 <= monitor_idx < len(state.monitors):
        m = state.monitors[monitor_idx]
        return (m['x'], m['y'], m['width'], m['height'])
    
    try:
        min_x = min(m['x'] for m in state.monitors)
        min_y = min(m['y'] for m in state.monitors)
        max_x = max(m['x'] + m['width'] for m in state.monitors)
        max_y = max(m['y'] + m['height'] for m in state.monitors)
        return (min_x, min_y, max_x - min_x, max_y - min_y)
    except (KeyError, ValueError) as e:
        state.log(f"Error calculating monitor geometry: {e}", "ERROR")
        return (0, 0, 1920, 1080)

# ==================== WALLPAPER CONTROL ====================
def launch_mpv(video, x, y, width, height):
    """Launch mpv with retry logic and process tracking"""
    if not state.mpv_path and not find_mpv():
        return None
        
    geometry = f"{width}x{height}+{x}+{y}"
    args = [
        state.mpv_path, 
        "--loop-file=inf", 
        "--no-audio", 
        "--border=no", 
        "--force-window=immediate",
        "--keepaspect=no", 
        "--profile=fast", 
        "--hwdec=auto-safe", 
        "--framedrop=decoder+vo",
        "--no-input-default-bindings", 
        "--no-osc", 
        "--really-quiet", 
        "--ontop=no",
        "--input-cursor=no", 
        "--cursor-autohide=no", 
        "--geometry=" + geometry, 
        video
    ]
    
    for attempt in range(MAX_RETRIES):
        try:
            creationflags = subprocess.CREATE_NO_WINDOW if hasattr(subprocess, 'CREATE_NO_WINDOW') else 0
            p = subprocess.Popen(
                args, 
                creationflags=creationflags,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL
            )
            
            with state.lock:
                state.process_info[p.pid] = {
                    'process': p,
                    'start_time': time.time(),
                    'video': video,
                    'geometry': geometry
                }
            
            return p
            
        except (subprocess.SubprocessError, OSError) as e:
            state.log(f"Failed to launch mpv (attempt {attempt + 1}): {e}", "WARNING")
            if attempt < MAX_RETRIES - 1:
                time.sleep(RETRY_DELAY)
            else:
                state.log(f"Failed to launch mpv after {MAX_RETRIES} attempts", "ERROR")
                return None
        except Exception as e:
            state.log(f"Unexpected error launching mpv: {e}", "ERROR")
            return None

def setup_wallpaper_window(p, monitor_idx):
    """Setup wallpaper window with comprehensive error handling"""
    attached = False
    try:
        hwnd = find_window(p.pid, timeout=10)
        if not hwnd:
            state.log(f"Could not find window for process {p.pid}", "WARNING")
            return None
            
        x, y, w, h = get_monitor_geometry(monitor_idx)
        
        try:
            win32gui.ShowWindow(hwnd, SW_HIDE)
        except win32gui.error as e:
            state.log(f"Error hiding window: {e}", "ERROR")
            return None
        
        if not prepare_window_styles(hwnd):
            state.log("Failed to prepare window styles", "ERROR")
            return None
            
        time.sleep(0.4)
        
        if not win32gui.IsWindow(hwnd):
            state.log("Window destroyed during setup", "WARNING")
            return None
            
        try:
            if not attach_to_desktop(hwnd, x, y, w, h):
                return None
        except win32gui.error as e:
            state.log(f"Error positioning window: {e}", "ERROR")
            return None
        
        with state.lock:
            if p.pid in state.process_info:
                state.process_info[p.pid]['hwnd'] = hwnd
                state.process_info[p.pid]['monitor_idx'] = monitor_idx
        
        
        attached = True
        return hwnd
        
    except Exception as e:
        state.log(f"Unexpected error in setup_wallpaper_window: {e}", "ERROR")
        return None
    finally:
        if not attached:
            ProcessManager.stop_wallpaper_process(p)


def stop_wallpapers():
    """Stop all wallpaper processes gracefully"""
    state.log("Stopping all wallpapers...")
    
    with state.lock:
        processes = [info["process"] for info in state.process_info.values()]
        state.processes.clear()

    for process in processes:
        ProcessManager.stop_wallpaper_process(process)

    state.log("All wallpapers stopped")


def instant_switch_monitor(monitor_idx, new_video_idx):
    """Instant switch for a monitor"""
    if not state.videos or new_video_idx >= len(state.videos):
        return False
        
    new_video = state.videos[new_video_idx]
    
    with state.lock:
        old_procs = state.processes.get(monitor_idx, [])
        if monitor_idx in state.processes:
            del state.processes[monitor_idx]
    
    for p in old_procs:
        try:
            if p and p.pid:
                ProcessManager.stop_wallpaper_process(p)
        except Exception as e:
            state.log(f"Error terminating old process: {e}", "ERROR")
    
    try:
        x, y, w, h = get_monitor_geometry(monitor_idx)
        p = launch_mpv(new_video, x, y, w, h)
        if not p:
            return False
            
        hwnd = setup_wallpaper_window(p, monitor_idx)
        if hwnd:
            with state.lock:
                if monitor_idx not in state.processes:
                    state.processes[monitor_idx] = []
                state.processes[monitor_idx].append(p)
            return True
        return False
        
    except Exception as e:
        state.log(f"Instant switch error: {e}", "ERROR")
        return False

def crossfade_monitor(monitor_idx, new_video_idx):
    """Crossfade transition for a monitor"""
    with state.lock:
        if state.transition_active:
            return False
        state.transition_active = True
    
    try:
        if not state.videos or new_video_idx >= len(state.videos):
            return False
            
        new_video = state.videos[new_video_idx]
        state.log(f"Monitor {monitor_idx}: Crossfading to {os.path.basename(new_video)}")
        
        x, y, w, h = get_monitor_geometry(monitor_idx)
        
        with state.lock:
            old_procs = state.processes.get(monitor_idx, []).copy()
        
        new_p = launch_mpv(new_video, x, y, w, h)
        if not new_p:
            return False
            
        new_hwnd = find_window(new_p.pid, timeout=10)
        if not new_hwnd:
            ProcessManager.stop_wallpaper_process(new_p)
            return False
            
        try:
            win32gui.ShowWindow(new_hwnd, SW_HIDE)
        except win32gui.error as e:
            state.log(f"Error hiding new window: {e}", "ERROR")
            ProcessManager.stop_wallpaper_process(new_p)
            return False
            
        prepare_window_styles(new_hwnd)
        set_window_opacity(new_hwnd, 0)
        
        try:
            if not attach_to_desktop(new_hwnd, x, y, w, h):
                ProcessManager.stop_wallpaper_process(new_p)
                return False
            set_window_opacity(new_hwnd, 0)  # attachment initializes opaque styles; reset for crossfade
        except win32gui.error as e:
            state.log(f"Error positioning new window: {e}", "ERROR")
            ProcessManager.stop_wallpaper_process(new_p)
            return False
        
        with state.lock:
            if monitor_idx not in state.processes:
                state.processes[monitor_idx] = []
            state.processes[monitor_idx].append(new_p)
        
        
        steps = int(state.transition_duration * 60)
        step_duration = state.transition_duration / steps if steps > 0 else 0.01
        
        for i in range(steps + 1):
            if state.shutting_down:
                break
                
            progress = i / steps
            eased = progress * progress * (3 - 2 * progress)
            new_opacity = int(255 * eased)
            old_opacity = int(255 * (1 - eased))
            
            set_window_opacity(new_hwnd, new_opacity)
            
            for old_p in old_procs:
                try:
                    if old_p and old_p.pid:
                        old_hwnd = get_tracked_video_window(old_p.pid)
                        if old_hwnd:
                            set_window_opacity(old_hwnd, old_opacity)
                except Exception:
                    pass
                    
            time.sleep(step_duration)
        
        for old_p in old_procs:
            try:
                if old_p and old_p.pid:
                    ProcessManager.stop_wallpaper_process(old_p)
            except Exception as e:
                state.log(f"Error terminating old process: {e}", "ERROR")
        
        with state.lock:
            if monitor_idx in state.processes:
                state.processes[monitor_idx] = [
                    p for p in state.processes[monitor_idx] 
                    if p and p.poll() is None
                ]
        
        return True
        
    except Exception as e:
        state.log(f"Transition error: {e}", "ERROR")
        return False
        
    finally:
        with state.lock:
            state.transition_active = False

def start_wallpaper(video=None):
    """Start wallpaper on all monitors"""
    if not verify_mpv():
        return
        
    if not state.videos:
        state.log("No videos in library", "WARNING")
        return
    
    stop_wallpapers()
    time.sleep(0.2)
    
    if video is None:
        video = state.videos[state.current_index]
    
    if state.current_mode == "span":
        x, y, w, h = get_monitor_geometry()
        p = launch_mpv(video, x, y, w, h)
        if p:
            hwnd = setup_wallpaper_window(p, 0)
            if hwnd:
                with state.lock:
                    state.processes = {0: [p]}
                state.log(f"Started wallpaper: {os.path.basename(video)}")
    else:
        for i in range(len(state.monitors)):
            if state.current_mode == "individual":
                video_idx = monitor_video_index(i, i)
            else:
                video_idx = state.current_index
                
            threading.Thread(
                target=instant_switch_monitor, 
                args=(i, video_idx), 
                daemon=True
            ).start()
            time.sleep(0.2)

def next_wallpaper():
    """Switch to next wallpaper"""
    if not state.videos:
        return
        
    with state.lock:
        state.current_index = (state.current_index + 1) % len(state.videos)
        state.last_video_path = state.videos[state.current_index]
        
        if state.current_mode == "individual":
            for i in range(len(state.monitors)):
                new_idx = (monitor_video_index(i, 0) + 1) % len(state.videos)
                state.monitor_assignments[i] = state.videos[new_idx]
                threading.Thread(
                    target=crossfade_monitor, 
                    args=(i, new_idx), 
                    daemon=True
                ).start()
        else:
            QTimer.singleShot(0, lambda: start_wallpaper())

        save_config()

def prev_wallpaper():
    """Switch to previous wallpaper"""
    if not state.videos:
        return
        
    with state.lock:
        state.current_index = (state.current_index - 1) % len(state.videos)
        state.last_video_path = state.videos[state.current_index]
        
        if state.current_mode == "individual":
            for i in range(len(state.monitors)):
                new_idx = (monitor_video_index(i, 0) - 1) % len(state.videos)
                state.monitor_assignments[i] = state.videos[new_idx]
                threading.Thread(
                    target=crossfade_monitor, 
                    args=(i, new_idx), 
                    daemon=True
                ).start()
        else:
            QTimer.singleShot(0, lambda: start_wallpaper())

        save_config()

def pick_shuffled_index():
    """Shuffle-bag: every video plays once, in random order, before any repeat."""
    with state.lock:
        current = None
        if 0 <= state.current_index < len(state.videos):
            current = state.videos[state.current_index]
        for _ in range(2):
            while state.shuffle_queue:
                path = state.shuffle_queue.pop()
                if path in state.video_paths and path != current:
                    return state.videos.index(path)
            state.shuffle_queue = list(state.videos)
            random.shuffle(state.shuffle_queue)
        # Fallback (should not happen with 2+ videos)
        return random.randrange(len(state.videos))

def random_wallpaper():
    """Set random wallpaper (thread-safe)"""
    if not state.videos:
        state.log("No videos in library", "WARNING")
        return
    
    if len(state.videos) == 1:
        state.log("Only one video in library, cannot randomize", "WARNING")
        return
    
    with state.lock:
        new_index = pick_shuffled_index()

        state.current_index = new_index
        state.last_video_path = state.videos[new_index]
        video_name = os.path.basename(state.videos[new_index])
        state.log(f"Setting random wallpaper: {video_name}")
        
        if state.current_mode == "individual":
            for i in range(len(state.monitors)):
                state.monitor_assignments[i] = state.videos[new_index]
                threading.Thread(
                    target=crossfade_monitor, 
                    args=(i, new_index), 
                    daemon=True
                ).start()
        else:
            QTimer.singleShot(0, lambda: start_wallpaper(state.videos[new_index]))

        save_config()

# ==================== MOEWALLS SCRAPER WITH FORMAT SELECTION ====================
def extract_video_urls(page_url):
    """Extract all video URLs from the page (both MP4 and WebM)"""
    if not page_url:
        return [], []
    
    state.log(f"Extracting video URLs from: {page_url}")
    
    mp4_urls = []
    webm_urls = []
    
    for attempt in range(MAX_RETRIES):
        try:
            headers = {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            }
            r = requests.get(page_url, headers=headers, timeout=15)
            r.raise_for_status()
            
            soup = BeautifulSoup(r.text, "html.parser")
            
            # Method 1: Look for video source in video tags
            for video in soup.find_all("video"):
                for source in video.find_all("source", src=True):
                    src = source.get('src', '')
                    if src:
                        if src.startswith('http'):
                            full_url = src
                        else:
                            full_url = urljoin(page_url, src)
                        
                        if '.mp4' in src.lower():
                            mp4_urls.append(full_url)
                        elif '.webm' in src.lower():
                            webm_urls.append(full_url)
            
            # Method 2: Look for direct video links in the page
            for a in soup.find_all("a", href=True):
                href = a.get('href', '')
                if href:
                    if href.startswith('http'):
                        full_url = href
                    else:
                        full_url = urljoin(page_url, href)
                    
                    if '.mp4' in href.lower():
                        mp4_urls.append(full_url)
                    elif '.webm' in href.lower():
                        webm_urls.append(full_url)
            
            # Method 3: Look for resolution page links and follow them
            resolution_links = []
            for a in soup.find_all("a", href=True):
                href = a.get('href', '')
                text = a.text.lower()
                if 'resolution' in href.lower() or any(res in text for res in ['4k', '1080p', '2160p', '1440p']):
                    if href.startswith('http'):
                        resolution_links.append(href)
                    else:
                        resolution_links.append(urljoin(page_url, href))
            
            # Check resolution pages for videos
            if resolution_links:
                state.log(f"Found {len(resolution_links)} resolution pages, checking for videos...")
                for res_link in resolution_links[:3]:
                    res_mp4, res_webm = extract_video_from_resolution_page(res_link)
                    mp4_urls.extend(res_mp4)
                    webm_urls.extend(res_webm)
            
            # Remove duplicates while preserving order
            mp4_urls = list(dict.fromkeys(mp4_urls))
            webm_urls = list(dict.fromkeys(webm_urls))
            
            state.log(f"Found {len(mp4_urls)} MP4 and {len(webm_urls)} WebM links")
            return mp4_urls, webm_urls
            
        except Exception as e:
            state.log(f"Error extracting video URLs (attempt {attempt + 1}): {e}", "WARNING")
            if attempt < MAX_RETRIES - 1:
                time.sleep(RETRY_DELAY)
            else:
                return [], []

def extract_video_from_resolution_page(resolution_url):
    """Extract video URLs from a resolution page"""
    mp4_urls = []
    webm_urls = []
    
    try:
        state.log(f"Checking resolution page: {resolution_url}")
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        }
        r = requests.get(resolution_url, headers=headers, timeout=10)
        r.raise_for_status()
        
        soup = BeautifulSoup(r.text, "html.parser")
        
        # Look for video sources
        for video in soup.find_all("video"):
            for source in video.find_all("source", src=True):
                src = source.get('src', '')
                if src:
                    if src.startswith('http'):
                        full_url = src
                    else:
                        full_url = urljoin(resolution_url, src)
                    
                    if '.mp4' in src.lower():
                        mp4_urls.append(full_url)
                    elif '.webm' in src.lower():
                        webm_urls.append(full_url)
        
        # Look for direct download links
        for a in soup.find_all("a", href=True):
            href = a.get('href', '')
            if href:
                if href.startswith('http'):
                    full_url = href
                else:
                    full_url = urljoin(resolution_url, href)
                
                if '.mp4' in href.lower():
                    mp4_urls.append(full_url)
                elif '.webm' in href.lower():
                    webm_urls.append(full_url)
        
        return mp4_urls, webm_urls
        
    except Exception as e:
        state.log(f"Error extracting from resolution page: {e}", "DEBUG")
        return [], []

def download_wallpaper(wallpaper_data, preferred_format='mp4', progress_callback=None, dest_dir=None):
    """Download wallpaper with format selection"""
    page_url = wallpaper_data.get("page")
    if not page_url:
        raise ValueError("No page URL provided")
    
    state.log(f"Processing wallpaper: {wallpaper_data.get('title', 'Unknown')} (preferred format: {preferred_format})")
    
    # Get all available video URLs
    mp4_urls, webm_urls = extract_video_urls(page_url)
    
    # Select URL based on preference
    video_url = None
    actual_format = None
    
    if preferred_format.lower() == 'mp4' and mp4_urls:
        video_url = mp4_urls[0]
        actual_format = 'mp4'
        state.log(f"Found {len(mp4_urls)} MP4 links, using first one")
    elif preferred_format.lower() == 'webm' and webm_urls:
        video_url = webm_urls[0]
        actual_format = 'webm'
        state.log(f"Found {len(webm_urls)} WebM links, using first one")
    elif mp4_urls:
        video_url = mp4_urls[0]
        actual_format = 'mp4'
        state.log(f"Preferred format not available, falling back to MP4")
    elif webm_urls:
        video_url = webm_urls[0]
        actual_format = 'webm'
        state.log(f"Preferred format not available, falling back to WebM")
    
    if not video_url:
        # Try resolution pages directly as last resort
        if 'resolution' in page_url.lower():
            res_mp4, res_webm = extract_video_from_resolution_page(page_url)
            if preferred_format.lower() == 'mp4' and res_mp4:
                video_url = res_mp4[0]
                actual_format = 'mp4'
            elif preferred_format.lower() == 'webm' and res_webm:
                video_url = res_webm[0]
                actual_format = 'webm'
            elif res_mp4:
                video_url = res_mp4[0]
                actual_format = 'mp4'
            elif res_webm:
                video_url = res_webm[0]
                actual_format = 'webm'
    
    if not video_url:
        raise Exception("Could not find any video URL on the page")
    
    state.log(f"Downloading {actual_format.upper()} video from: {video_url}")
    
    target_dir = dest_dir or state.save_dir
    os.makedirs(target_dir, exist_ok=True)

    # Generate filename
    filename = video_url.split("/")[-1].split("?")[0]
    if not filename or '.' not in filename:
        safe_title = "".join(c for c in wallpaper_data.get('title', 'wallpaper') if c.isalnum() or c in ' ._-')[:50]
        filename = f"{safe_title}.{actual_format}".replace(' ', '_')
    elif not filename.lower().endswith((f'.{actual_format}', '.mp4', '.webm')):
        base = os.path.splitext(filename)[0]
        filename = f"{base}.{actual_format}"
    
    filepath = os.path.join(target_dir, filename)
    
    # Handle duplicates
    if os.path.exists(filepath):
        base, ext = os.path.splitext(filename)
        counter = 1
        while os.path.exists(filepath):
            new_filename = f"{base}_{counter}{ext}"
            filepath = os.path.join(target_dir, new_filename)
            counter += 1
    
    temp_path = filepath + ".tmp"
    
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Accept": f"video/{actual_format},video/*;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": "https://moewalls.com/",
    }
    
    if progress_callback:
        progress_callback(-1)
    for attempt in range(MAX_RETRIES):
        r = None
        try:
            r = requests.get(video_url, headers=headers, stream=True, timeout=30, allow_redirects=True)
            r.raise_for_status()
            
            content_type = r.headers.get('content-type', '')
            if 'text/html' in content_type:
                raise ValueError("Server returned HTML instead of video")
            
            length = r.headers.get('content-length', '')
            total = int(length) if length.isascii() and length.isdecimal() else 0
            downloaded = 0
            last_progress = 0
            if progress_callback:
                progress_callback(0 if total else -1)
            
            with open(temp_path, "wb") as f:
                for chunk in r.iter_content(chunk_size=8192):
                    if chunk:
                        f.write(chunk)
                        downloaded += len(chunk)
                        if progress_callback and total > 0:
                            progress = min(99, downloaded * 100 // total)
                            if progress != last_progress:
                                progress_callback(progress)
                                last_progress = progress
            
            if os.path.getsize(temp_path) == 0:
                raise Exception("Downloaded file is empty")
            
            os.rename(temp_path, filepath)
            if progress_callback:
                progress_callback(100)
            state.log(f"Download complete: {os.path.basename(filepath)}")
            return filepath
            
        except Exception as exc:
            state.log(f"Download attempt {attempt + 1} failed: {exc}", "WARNING")
            if attempt == MAX_RETRIES - 1:
                raise RuntimeError(f"Download failed: {exc}") from exc
        finally:
            if r is not None:
                r.close()
            try:
                os.unlink(temp_path)
            except FileNotFoundError:
                pass
            except OSError as exc:
                state.log(f"Could not remove incomplete download: {exc}", "WARNING")

        if progress_callback:
            progress_callback(-1)
        time.sleep(RETRY_DELAY)


def search_wallpapers(keyword):
    """Search MoeWalls for wallpapers"""
    if not keyword or not keyword.strip():
        return []
        
    url = f"{BASE_URL}/?s={quote(keyword)}"
    
    for attempt in range(MAX_RETRIES):
        try:
            r = requests.get(url, headers=HEADERS, timeout=10)
            r.raise_for_status()
            
            soup = BeautifulSoup(r.text, "html.parser")
            results = []
            
            for article in soup.find_all("article"):
                try:
                    link = article.find("a", href=True)
                    img = article.find("img")
                    if link and img and link.get('href') and img.get('src'):
                        results.append({
                            "title": img.get("alt", "Wallpaper"),
                            "page": link["href"],
                            "thumbnail": img.get("src")
                        })
                except Exception:
                    continue
                    
            return results
            
        except requests.Timeout as e:
            state.log(f"Search timeout (attempt {attempt + 1}): {e}", "WARNING")
            if attempt < MAX_RETRIES - 1:
                time.sleep(RETRY_DELAY)
            else:
                raise Exception("Search timed out after multiple attempts")
        except requests.ConnectionError as e:
            state.log(f"Connection error (attempt {attempt + 1}): {e}", "WARNING")
            if attempt < MAX_RETRIES - 1:
                time.sleep(RETRY_DELAY)
            else:
                raise Exception("Connection failed after multiple attempts")
        except requests.RequestException as e:
            state.log(f"Request error (attempt {attempt + 1}): {e}", "WARNING")
            if attempt < MAX_RETRIES - 1:
                time.sleep(RETRY_DELAY)
            else:
                raise Exception(f"Search failed: {e}")

# ==================== WORKER THREADS ====================
class SearchThread(QThread):
    finished = pyqtSignal(list)
    error = pyqtSignal(str)

    def __init__(self, keyword):
        super().__init__()
        self.keyword = keyword

    def run(self):
        try:
            results = search_wallpapers(self.keyword)
            self.finished.emit(results)
        except Exception as e:
            self.error.emit(str(e))

class DownloadThread(QThread):
    progress = pyqtSignal(int)
    downloaded = pyqtSignal(str)
    error = pyqtSignal(str)

    def __init__(self, wallpaper_data, preferred_format='mp4'):
        super().__init__()
        self.wallpaper_data = wallpaper_data
        self.preferred_format = preferred_format

    def run(self):
        try:
            state.log(f"Processing wallpaper: {self.wallpaper_data.get('title', 'Unknown')} (format: {self.preferred_format})")
            filepath = download_wallpaper(self.wallpaper_data, self.preferred_format, lambda p: self.progress.emit(p))
            self.downloaded.emit(filepath)
            
        except Exception as e:
            error_msg = str(e)
            state.log(f"Download error: {error_msg}", "ERROR")
            self.error.emit(error_msg)

# ==================== GUI COMPONENTS ====================
class WallpaperCard(QFrame):
    clicked = pyqtSignal(dict)
    download_clicked = pyqtSignal(dict)
    set_clicked = pyqtSignal(str)
    delete_clicked = pyqtSignal(str)

    def __init__(self, video_path, is_local=True, online_data=None):
        super().__init__()
        self.video_path = video_path
        self.is_local = is_local
        self.online_data = online_data
        self.setup_ui()

    def setup_ui(self):
        try:
            self.setFrameStyle(QFrame.Shape.StyledPanel | QFrame.Shadow.Raised)
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            
            layout = QVBoxLayout(self)
            layout.setContentsMargins(10, 10, 10, 10)
            layout.setSpacing(8)
            
            self.thumb_label = QLabel()
            self.thumb_label.setFixedSize(200, 120)
            self.thumb_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.thumb_label.setStyleSheet("background-color: #2d2d2d; border-radius: 4px;")
            
            if self.is_local:
                self.thumb_label.setText("🎬")
                font = self.thumb_label.font()
                font.setPointSize(32)
                self.thumb_label.setFont(font)
                
                # Show file format for local files
                ext = os.path.splitext(self.video_path)[1].upper()
                self.setToolTip(f"Format: {ext}")
            else:
                self.thumb_label.setText("⬇")
                font = self.thumb_label.font()
                font.setPointSize(32)
                self.thumb_label.setFont(font)
                self.load_thumbnail()
                
            layout.addWidget(self.thumb_label, alignment=Qt.AlignmentFlag.AlignCenter)
            
            if self.is_local:
                title = os.path.basename(self.video_path)
            else:
                title = self.online_data.get("title", "Unknown") if self.online_data else "Unknown"
                
            display_title = title[:25] + "..." if len(title) > 25 else title
            self.title_label = QLabel(display_title)
            self.title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.title_label.setWordWrap(True)
            self.title_label.setToolTip(title)
            layout.addWidget(self.title_label)
            
            btn_layout = QHBoxLayout()
            
            if self.is_local:
                set_btn = QPushButton("Set")
                set_btn.clicked.connect(lambda: self.set_clicked.emit(self.video_path))
                set_btn.setCursor(Qt.CursorShape.PointingHandCursor)
                btn_layout.addWidget(set_btn)
                
                delete_btn = QPushButton("🗑️")
                delete_btn.setMaximumWidth(30)
                delete_btn.clicked.connect(lambda: self.delete_clicked.emit(self.video_path))
                delete_btn.setCursor(Qt.CursorShape.PointingHandCursor)
                delete_btn.setToolTip("Delete from library")
                btn_layout.addWidget(delete_btn)
            else:
                dl_btn = QPushButton("Download")
                dl_btn.clicked.connect(lambda: self.download_clicked.emit(self.online_data))
                dl_btn.setCursor(Qt.CursorShape.PointingHandCursor)
                btn_layout.addWidget(dl_btn)
                
                manual_btn = QPushButton("🌐 Open")
                manual_btn.clicked.connect(lambda: webbrowser.open(self.online_data["page"]))
                manual_btn.setCursor(Qt.CursorShape.PointingHandCursor)
                manual_btn.setMaximumWidth(60)
                btn_layout.addWidget(manual_btn)
            
            layout.addLayout(btn_layout)
            
            self.setFixedWidth(240)
            
        except Exception as e:
            state.log(f"Error setting up wallpaper card: {e}", "ERROR")

    def load_thumbnail(self):
        def fetch():
            try:
                if not self.online_data:
                    return
                    
                url = self.online_data.get("thumbnail")
                if not url:
                    return
                    
                r = requests.get(url, headers=HEADERS, timeout=5)
                r.raise_for_status()
                
                img = Image.open(BytesIO(r.content))
                img = img.resize((200, 120), Image.Resampling.LANCZOS)
                
                img_bytes = BytesIO()
                img.save(img_bytes, format='PNG')
                pixmap = QPixmap()
                pixmap.loadFromData(img_bytes.getvalue())
                
                self.thumb_label.setPixmap(pixmap)
                
            except requests.RequestException:
                pass
            except Exception:
                pass
                
        threading.Thread(target=fetch, daemon=True).start()

    def mousePressEvent(self, event):
        try:
            self.clicked.emit({
                "path": self.video_path, 
                "is_local": self.is_local, 
                "data": self.online_data
            })
        except Exception as e:
            state.log(f"Error in mouse press event: {e}", "ERROR")

class SettingsTab(QWidget):
    """Settings tab for configuring application behavior"""
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setup_ui()
        self.load_settings()
        state.settings_tab = self
    
    def setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(20)
        
        storage_box = QGroupBox("Video Storage Location")
        storage_layout = QVBoxLayout(storage_box)
        
        self.path_label = QLabel(f"Current: {SAVE_DIR}")
        self.path_label.setWordWrap(True)
        self.path_label.setStyleSheet("padding: 5px; background-color: #2d2d2d; border-radius: 3px;")
        storage_layout.addWidget(self.path_label)
        
        change_btn = QPushButton("Change Location")
        change_btn.clicked.connect(self.change_location)
        change_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        storage_layout.addWidget(change_btn)
        
        info_label = QLabel(
            "Note: Changing location will:\n"
            "• Move configuration files to new location\n"
            "• Optionally copy existing videos\n"
            "• Require application restart"
        )
        info_label.setStyleSheet("color: #888; font-style: italic; padding: 5px;")
        storage_layout.addWidget(info_label)
        
        layout.addWidget(storage_box)

        startup_box = QGroupBox("Windows Startup")
        startup_layout = QVBoxLayout(startup_box)
        self.startup_check = QCheckBox("Start with Windows (play wallpaper automatically)")
        self.startup_check.setToolTip(
            "Launch the application quietly after Windows sign-in, then restore "
            "your last wallpaper after Explorer loads."
        )
        self.startup_check.toggled.connect(self.on_startup_toggled)
        startup_layout.addWidget(self.startup_check)
        startup_info = QLabel(
            "Starts minimized to the system tray after sign-in. "
            "Keep this application's folder in the same location. "
            "You can switch this off at any time."
        )
        startup_info.setWordWrap(True)
        startup_info.setStyleSheet("color: #999; padding: 4px;")
        startup_layout.addWidget(startup_info)
        self.startup_status = QLabel("")
        self.startup_status.setWordWrap(True)
        startup_layout.addWidget(self.startup_status)
        layout.addWidget(startup_box)

        paths_box = QGroupBox("Additional Library Folders")
        paths_layout = QVBoxLayout(paths_box)
        
        self.paths_list = QListWidget()
        self.paths_list.setMaximumHeight(150)
        paths_layout.addWidget(self.paths_list)
        
        path_buttons = QHBoxLayout()
        
        add_path_btn = QPushButton("Add Folder")
        add_path_btn.clicked.connect(self.add_library_path)
        add_path_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        path_buttons.addWidget(add_path_btn)
        
        remove_path_btn = QPushButton("Remove Selected")
        remove_path_btn.clicked.connect(self.remove_library_path)
        remove_path_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        path_buttons.addWidget(remove_path_btn)
        
        paths_layout.addLayout(path_buttons)
        
        self.subfolders_check = QCheckBox("Include videos from subfolders")
        self.subfolders_check.stateChanged.connect(self.toggle_subfolders)
        paths_layout.addWidget(self.subfolders_check)
        
        layout.addWidget(paths_box)
        
        stats_box = QGroupBox("Library Statistics")
        stats_layout = QVBoxLayout(stats_box)
        
        self.stats_label = QLabel("Loading statistics...")
        stats_layout.addWidget(self.stats_label)
        
        refresh_stats_btn = QPushButton("Refresh Statistics")
        refresh_stats_btn.clicked.connect(self.update_statistics)
        refresh_stats_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        stats_layout.addWidget(refresh_stats_btn)
        
        layout.addWidget(stats_box)
        
        about_box = QGroupBox("About")
        about_layout = QVBoxLayout(about_box)
        
        about_text = QLabel(
            "Video Wallpaper Manager v2.3\n"
            "Configurable storage location\n"
            "Supports multiple library folders\n"
            "MP4/WebM format selection\n"
            "MPV player required"
        )
        about_layout.addWidget(about_text)
        
        layout.addWidget(about_box)
        layout.addStretch()
    
    def load_settings(self):
        """Load settings into UI"""
        settings = load_settings()
        
        self.paths_list.clear()
        for path in state.library_paths:
            self.paths_list.addItem(path)
        
        self.subfolders_check.setChecked(settings.get("check_subfolders", False))
        self.startup_check.blockSignals(True)
        try:
            enabled = startup_enabled()
            self.startup_check.setChecked(enabled)
            existing = get_registered_command()
            if enabled:
                self.startup_status.setText("Enabled for your Windows user account")
            elif existing:
                self.startup_status.setText(
                    "An older/different installation is registered. Check this box "
                    "to replace its startup entry with the current app."
                )
            else:
                self.startup_status.setText("Disabled")
        finally:
            self.startup_check.blockSignals(False)
        self.update_statistics()
    
    def on_startup_toggled(self, checked):
        """Register or unregister Windows HKCU Run startup, no admin needed."""
        try:
            set_startup_enabled(checked)
            self.startup_status.setText(
                "Enabled for your Windows user account" if checked else "Disabled"
            )
            state.log("Windows startup " + ("enabled" if checked else "disabled"))
        except (OSError, ValueError) as exc:
            state.log(f"Windows startup setting failed: {exc}", "ERROR")
            self.startup_check.blockSignals(True)
            self.startup_check.setChecked(startup_enabled())
            self.startup_check.blockSignals(False)
            QMessageBox.warning(self, "Windows Startup", str(exc))

    def update_statistics(self):
        """Update library statistics"""
        total_size = 0
        video_count = len(state.videos)
        mp4_count = 0
        webm_count = 0
        other_count = 0
        
        for video in state.videos:
            try:
                total_size += os.path.getsize(video)
                ext = os.path.splitext(video)[1].lower()
                if ext == '.mp4':
                    mp4_count += 1
                elif ext == '.webm':
                    webm_count += 1
                else:
                    other_count += 1
            except:
                pass
        
        if total_size > 1024**3:
            size_str = f"{total_size / (1024**3):.2f} GB"
        elif total_size > 1024**2:
            size_str = f"{total_size / (1024**2):.2f} MB"
        else:
            size_str = f"{total_size / 1024:.2f} KB"
        
        stats_text = (
            f"Total videos: {video_count}\n"
            f"  MP4: {mp4_count}\n"
            f"  WebM: {webm_count}\n"
            f"  Other: {other_count}\n"
            f"Total size: {size_str}\n"
            f"Main folder: {state.save_dir}\n"
            f"Additional folders: {len(state.library_paths)}"
        )
        
        self.stats_label.setText(stats_text)
    
    def change_location(self):
        """Change video storage location"""
        folder = QFileDialog.getExistingDirectory(
            self,
            "Select Videos Folder",
            os.path.expanduser("~\\Videos"),
            QFileDialog.Option.ShowDirsOnly
        )
        
        if folder:
            reply = QMessageBox.question(
                self,
                "Change Storage Location",
                f"Change storage location to:\n{folder}\n\n"
                "This will move configuration files and optionally copy videos.\n"
                "The application will need to restart.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
            )
            
            if reply == QMessageBox.StandardButton.Yes:
                if change_video_storage_location(folder):
                    QMessageBox.information(
                        self,
                        "Restart Required",
                        "Storage location changed successfully.\nPlease restart the application."
                    )
                    self.path_label.setText(f"Current: {folder}")
                    self.update_statistics()
    
    def add_library_path(self):
        """Add additional library path"""
        folder = QFileDialog.getExistingDirectory(
            self,
            "Select Folder to Add to Library",
            os.path.expanduser("~"),
            QFileDialog.Option.ShowDirsOnly
        )
        
        if folder:
            if add_library_path(folder):
                self.paths_list.addItem(folder)
                self.update_statistics()
                if state.library_tab:
                    state.library_tab.refresh_library()
                QMessageBox.information(self, "Success", f"Added folder: {folder}")
            else:
                QMessageBox.warning(self, "Error", "Failed to add folder (already exists or invalid)")
    
    def remove_library_path(self):
        """Remove selected library path"""
        current_item = self.paths_list.currentItem()
        if current_item:
            path = current_item.text()
            reply = QMessageBox.question(
                self,
                "Remove Folder",
                f"Remove '{path}' from library?\n\nVideos will not be deleted, just removed from library.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
            )
            
            if reply == QMessageBox.StandardButton.Yes:
                if remove_library_path(path):
                    self.paths_list.takeItem(self.paths_list.row(current_item))
                    self.update_statistics()
                    if state.library_tab:
                        state.library_tab.refresh_library()
    
    def toggle_subfolders(self, state_val):
        """Toggle subfolder scanning"""
        settings = load_settings()
        settings["check_subfolders"] = bool(state_val)
        save_settings(settings)
        
        load_videos()
        if state.library_tab:
            state.library_tab.refresh_library()
        self.update_statistics()

class MoeWallsTab(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.search_results = []
        self.search_thread = None
        self.download_thread = None
        self.setup_ui()

    def setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(15)
        
        # Search row
        search_layout = QHBoxLayout()
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Search anime wallpapers...")
        self.search_input.returnPressed.connect(self.do_search)
        search_layout.addWidget(self.search_input)
        
        self.search_btn = QPushButton("🔍 Search")
        self.search_btn.clicked.connect(self.do_search)
        self.search_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        search_layout.addWidget(self.search_btn)
        
        layout.addLayout(search_layout)
        
        # Format selection row
        format_layout = QHBoxLayout()
        format_layout.addWidget(QLabel("Preferred format:"))
        
        self.format_combo = QComboBox()
        self.format_combo.addItems(["MP4 (Smaller file)", "WebM (Better quality)"])
        self.format_combo.setCurrentIndex(0)
        self.format_combo.setCursor(Qt.CursorShape.PointingHandCursor)
        format_layout.addWidget(self.format_combo)
        
        format_layout.addStretch()
        
        format_info = QLabel("MP4: Smaller size | WebM: Better quality")
        format_info.setStyleSheet("color: #888; font-size: 9pt;")
        format_layout.addWidget(format_info)
        
        layout.addLayout(format_layout)
        
        self.progress = QProgressBar()
        self.progress.setFormat("Downloading %p%")
        self.progress.setVisible(False)
        layout.addWidget(self.progress)
        
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameStyle(QFrame.Shape.NoFrame)
        
        self.results_container = QWidget()
        self.results_layout = QGridLayout(self.results_container)
        self.results_layout.setSpacing(15)
        self.results_layout.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        
        scroll.setWidget(self.results_container)
        layout.addWidget(scroll)
        
        self.status_label = QLabel("Enter a search term to find wallpapers")
        self.status_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status_label.setStyleSheet("color: #888; padding: 20px;")
        layout.addWidget(self.status_label)

    def get_preferred_format(self):
        """Get the preferred format from combo box"""
        return 'mp4' if self.format_combo.currentIndex() == 0 else 'webm'

    def do_search(self):
        keyword = self.search_input.text().strip()
        if not keyword:
            return
            
        self.status_label.setText(f"Searching for '{keyword}'...")
        self.search_btn.setEnabled(False)
        
        if self.search_thread and self.search_thread.isRunning():
            self.search_thread.terminate()
            self.search_thread.wait()
        
        self.search_thread = SearchThread(keyword)
        self.search_thread.finished.connect(self.on_search_finished)
        self.search_thread.error.connect(self.on_search_error)
        self.search_thread.start()

    def on_search_finished(self, results):
        self.search_btn.setEnabled(True)
        self.search_results = results
        
        try:
            while self.results_layout.count():
                item = self.results_layout.takeAt(0)
                if item and item.widget():
                    item.widget().deleteLater()
        except Exception as e:
            state.log(f"Error clearing results: {e}", "ERROR")
        
        if not results:
            self.status_label.setText("No results found.")
            return
            
        self.status_label.setText(f"Found {len(results)} wallpapers")
        
        for i, result in enumerate(results):
            try:
                card = WallpaperCard(video_path=result["page"], is_local=False, online_data=result)
                card.download_clicked.connect(self.start_download)
                self.results_layout.addWidget(card, i // 3, i % 3)
            except Exception as e:
                state.log(f"Error creating result card: {e}", "ERROR")

    def on_search_error(self, error):
        self.search_btn.setEnabled(True)
        self.status_label.setText(f"Error: {error}")
        QMessageBox.warning(self, "Search Error", str(error))

    def start_download(self, data):
        if self.download_thread and self.download_thread.isRunning():
            self.status_label.setText("A wallpaper is already downloading.")
            return
        self._start_download(data, self.get_preferred_format())

    def _start_download(self, data, preferred_format):
        update_download_progress(self.progress, -1)
        self.progress.setFormat("Downloading %p%")
        self.progress.show()
        self.status_label.setText("Downloading wallpaper...")
        thread = DownloadThread(data, preferred_format)
        thread.progress.connect(self._on_download_progress)
        thread.downloaded.connect(self.on_download_finished)
        thread.error.connect(self.on_download_error)
        self.download_thread = thread
        thread.start()

    def _on_download_progress(self, percent):
        update_download_progress(self.progress, percent)

    def on_download_finished(self, filepath):
        filename = os.path.basename(filepath)
        self.progress.setFormat("Download complete (%p%)")
        self.status_label.setText(f"Saved to your library: {filename}")
        self.window().notify_download(f"Saved to your library: {filename}")
        load_videos()
        if state.library_tab:
            state.library_tab.refresh_library()
        if state.settings_tab:
            state.settings_tab.update_statistics()

    def on_download_error(self, error):
        self.progress.hide()
        self.status_label.setText(f"Download failed: {error}")
        thread = self.download_thread
        preferred_format = thread.preferred_format
        reply = QMessageBox.question(
            self,
            "Download Failed",
            f"Failed to download {preferred_format.upper()} format: {error}\n\n"
            "Choose Yes to try the other format, or No to open the wallpaper page.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No | QMessageBox.StandardButton.Cancel
        )
        if reply == QMessageBox.StandardButton.Yes:
            thread.wait()
            other_format = 'webm' if preferred_format == 'mp4' else 'mp4'
            self._start_download(thread.wallpaper_data, other_format)
        elif reply == QMessageBox.StandardButton.No:
            webbrowser.open(thread.wallpaper_data["page"])


class LibraryTab(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setup_ui()
        self.refresh_library()
        state.library_tab = self

    def setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(15)
        
        controls = QHBoxLayout()
        
        self.info_label = QLabel("0 videos in library")
        self.info_label.setStyleSheet("font-weight: bold;")
        controls.addWidget(self.info_label)
        
        controls.addStretch()
        
        add_btn = QPushButton("+ Add Videos")
        add_btn.clicked.connect(self.add_videos)
        add_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        controls.addWidget(add_btn)
        
        open_btn = QPushButton("📁 Open Folder")
        open_btn.clicked.connect(self.open_folder)
        open_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        controls.addWidget(open_btn)
        
        layout.addLayout(controls)
        
        self.paths_info_label = QLabel(f"Main library: {SAVE_DIR}")
        self.paths_info_label.setWordWrap(True)
        self.paths_info_label.setStyleSheet("color: #888; font-size: 10pt; padding: 5px;")
        layout.addWidget(self.paths_info_label)
        
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameStyle(QFrame.Shape.NoFrame)
        
        self.library_container = QWidget()
        self.library_layout = QGridLayout(self.library_container)
        self.library_layout.setSpacing(15)
        self.library_layout.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        
        scroll.setWidget(self.library_container)
        layout.addWidget(scroll)
        
        actions_box = QGroupBox("Quick Actions")
        actions_layout = QHBoxLayout(actions_box)
        
        prev_btn = QPushButton("⏮ Previous")
        prev_btn.clicked.connect(prev_wallpaper)
        prev_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        actions_layout.addWidget(prev_btn)
        
        next_btn = QPushButton("▶ Next Wallpaper")
        next_btn.clicked.connect(next_wallpaper)
        next_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        actions_layout.addWidget(next_btn)
        
        random_btn = QPushButton("🔀 Random")
        random_btn.clicked.connect(random_wallpaper)
        random_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        actions_layout.addWidget(random_btn)
        
        stop_btn = QPushButton("⏹ Stop All")
        stop_btn.clicked.connect(stop_wallpapers)
        stop_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        actions_layout.addWidget(stop_btn)
        
        refresh_btn = QPushButton("🔄 Refresh")
        refresh_btn.clicked.connect(self.refresh_library)
        refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        actions_layout.addWidget(refresh_btn)
        
        layout.addWidget(actions_box)

    def refresh_library(self):
        """Refresh library display"""
        try:
            while self.library_layout.count():
                item = self.library_layout.takeAt(0)
                if item and item.widget():
                    item.widget().deleteLater()
        except Exception as e:
            state.log(f"Error clearing library: {e}", "ERROR")
        
        load_videos()
        self.info_label.setText(f"{len(state.videos)} video(s) in library")
        
        paths_text = f"Main library: {SAVE_DIR}"
        if state.library_paths:
            paths_text += f"\nAdditional folders: {len(state.library_paths)}"
        self.paths_info_label.setText(paths_text)
        
        if not state.videos:
            placeholder = QLabel("No videos in library.\nClick 'Add Videos' to add files.")
            placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
            placeholder.setStyleSheet("color: #888; padding: 50px;")
            self.library_layout.addWidget(placeholder, 0, 0)
            return
        
        for i, video_path in enumerate(state.videos):
            try:
                card = WallpaperCard(video_path, is_local=True)
                card.set_clicked.connect(self.set_wallpaper)
                card.delete_clicked.connect(self.delete_video)
                self.library_layout.addWidget(card, i // 3, i % 3)
            except Exception as e:
                state.log(f"Error creating library card: {e}", "ERROR")

    def set_wallpaper(self, video_path):
        """Set selected video as wallpaper"""
        try:
            idx = state.videos.index(video_path)
            state.current_index = idx
            state.last_video_path = video_path
            save_config()
            
            if state.current_mode == "individual":
                for i in range(len(state.monitors)):
                    state.monitor_assignments[i] = state.videos[idx]
                    threading.Thread(target=crossfade_monitor, args=(i, idx), daemon=True).start()
            else:
                start_wallpaper(video_path)
                
        except ValueError as e:
            state.log(f"Video not found in library: {e}", "ERROR")
            QMessageBox.warning(self, "Error", "Video not found in library")
        except Exception as e:
            state.log(f"Error setting wallpaper: {e}", "ERROR")
            QMessageBox.warning(self, "Error", f"Failed to set wallpaper: {e}")

    def delete_video(self, video_path):
        """Delete video from library"""
        reply = QMessageBox.question(
            self, 
            "Confirm Delete",
            f"Are you sure you want to delete '{os.path.basename(video_path)}'?\n\nThis will permanently remove the file.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        
        if reply == QMessageBox.StandardButton.Yes:
            try:
                if os.path.exists(video_path):
                    os.remove(video_path)
                    state.log(f"Deleted video: {os.path.basename(video_path)}")
                    self.refresh_library()
                    
                    if state.settings_tab:
                        state.settings_tab.update_statistics()
            except Exception as e:
                state.log(f"Error deleting video: {e}", "ERROR")
                QMessageBox.warning(self, "Error", f"Failed to delete video: {e}")

    def add_videos(self):
        """Add videos to library"""
        files, _ = QFileDialog.getOpenFileNames(
            self, 
            "Select Videos", 
            "", 
            "Videos (*.mp4 *.webm *.mkv)"
        )
        
        if files:
            added = 0
            failed = 0
            
            for f in files:
                result = add_video_to_library(f)
                if result:
                    added += 1
                else:
                    failed += 1
            
            if added > 0:
                self.refresh_library()
                
                if state.settings_tab:
                    state.settings_tab.update_statistics()
                
                msg = f"Added {added} video(s)"
                if failed > 0:
                    msg += f" ({failed} failed)"
                QMessageBox.information(self, "Success", msg)

    def open_folder(self):
        """Open videos folder"""
        try:
            if not os.path.exists(SAVE_DIR):
                os.makedirs(SAVE_DIR)
            os.startfile(SAVE_DIR)
        except Exception as e:
            state.log(f"Error opening folder: {e}", "ERROR")
            QMessageBox.warning(self, "Error", f"Failed to open folder: {e}")

class DisplayTab(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setup_ui()
        self.load_settings()
        state.display_tab = self

    def setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(20)

        theme_box = QGroupBox("Interface Theme")
        theme_layout = QHBoxLayout(theme_box)
        
        theme_label = QLabel("Select Theme:")
        theme_layout.addWidget(theme_label)
        
        self.theme_combo = QComboBox()
        self.theme_combo.addItems(["Dark", "Light", "Dracula", "Nord", "Midnight"])
        self.theme_combo.currentTextChanged.connect(self.on_theme_changed)
        theme_layout.addWidget(self.theme_combo)
        theme_layout.addStretch()
        
        layout.addWidget(theme_box)

        mode_box = QGroupBox("Display Mode")
        mode_layout = QVBoxLayout(mode_box)
        
        self.mode_group = QButtonGroup(self)
        modes = [
            ("span", "Span", "One video stretched across all monitors"),
            ("duplicate", "Duplicate", "Same video on all monitors"),
            ("individual", "Individual", "Different video per monitor")
        ]
        
        for value, name, desc in modes:
            row = QHBoxLayout()
            rb = QRadioButton(name)
            rb.mode_value = value
            self.mode_group.addButton(rb)
            row.addWidget(rb)
            
            lbl = QLabel(desc)
            lbl.setStyleSheet("color: #888;")
            row.addWidget(lbl)
            row.addStretch()
            
            mode_layout.addLayout(row)
            
        self.mode_group.buttonClicked.connect(self.on_mode_changed)
        layout.addWidget(mode_box)

        self.monitor_box = QGroupBox("Per-Monitor Assignment")
        self.monitor_layout = QVBoxLayout(self.monitor_box)
        self.monitor_box.setVisible(False)
        layout.addWidget(self.monitor_box)

        trans_box = QGroupBox("Transition Effects")
        trans_layout = QVBoxLayout(trans_box)
        
        duration_row = QHBoxLayout()
        duration_row.addWidget(QLabel("Duration:"))
        
        self.duration_slider = QSlider(Qt.Orientation.Horizontal)
        self.duration_slider.setRange(5, 30)
        self.duration_slider.setValue(12)
        self.duration_slider.valueChanged.connect(self.on_duration_changed)
        duration_row.addWidget(self.duration_slider)
        
        self.duration_label = QLabel("1.2s")
        self.duration_label.setMinimumWidth(40)
        duration_row.addWidget(self.duration_label)
        
        trans_layout.addLayout(duration_row)
        
        test_btn = QPushButton("▶ Test Transition")
        test_btn.clicked.connect(self.test_transition)
        test_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        trans_layout.addWidget(test_btn)
        
        layout.addWidget(trans_box)

        auto_box = QGroupBox("Auto-Change Timer")
        auto_layout = QVBoxLayout(auto_box)
        
        self.auto_check = QCheckBox("Enable Auto-Change")
        self.auto_check.stateChanged.connect(self.on_auto_changed)
        auto_layout.addWidget(self.auto_check)
        
        interval_row = QHBoxLayout()
        interval_row.addWidget(QLabel("Interval (minutes):"))
        
        self.interval_spin = QSpinBox()
        self.interval_spin.setRange(1, 120)
        self.interval_spin.setValue(30)
        self.interval_spin.valueChanged.connect(self.on_interval_changed)
        interval_row.addWidget(self.interval_spin)
        for preset in (5, 10, 15, 30, 60):
            preset_btn = QPushButton(f"{preset} min")
            preset_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            preset_btn.clicked.connect(lambda _checked=False, v=preset: self.interval_spin.setValue(v))
            interval_row.addWidget(preset_btn)
        interval_row.addStretch()
        
        auto_layout.addLayout(interval_row)
        layout.addWidget(auto_box)

        kw_box = QGroupBox("Auto Keywords")
        kw_layout = QVBoxLayout(kw_box)

        self.kw_check = QCheckBox("Download new wallpapers for my keywords (at most once a day)")
        self.kw_check.stateChanged.connect(self.on_kw_auto_changed)
        kw_layout.addWidget(self.kw_check)

        kw_add_row = QHBoxLayout()
        self.kw_input = QLineEdit()
        self.kw_input.setPlaceholderText("Add a keyword, e.g. cozy cabin")
        self.kw_input.returnPressed.connect(self.on_kw_add)
        kw_add_row.addWidget(self.kw_input)
        kw_add_btn = QPushButton("Add")
        kw_add_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        kw_add_btn.clicked.connect(self.on_kw_add)
        kw_add_row.addWidget(kw_add_btn)
        kw_layout.addLayout(kw_add_row)

        self.kw_list = QListWidget()
        self.kw_list.setMaximumHeight(110)
        kw_layout.addWidget(self.kw_list)

        kw_remove_btn = QPushButton("Remove selected keyword")
        kw_remove_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        kw_remove_btn.clicked.connect(self.on_kw_remove)
        kw_layout.addWidget(kw_remove_btn)

        kw_per_row = QHBoxLayout()
        kw_per_row.addWidget(QLabel("New videos per keyword per refresh:"))
        self.kw_per_spin = QSpinBox()
        self.kw_per_spin.setRange(1, 10)
        self.kw_per_spin.setValue(state.keyword_per_run)
        self.kw_per_spin.valueChanged.connect(self.on_kw_per_changed)
        kw_per_row.addWidget(self.kw_per_spin)
        kw_per_row.addStretch()
        kw_layout.addLayout(kw_per_row)

        kw_gb_row = QHBoxLayout()
        kw_gb_row.addWidget(QLabel("Max disk space for auto-downloads:"))
        self.kw_gb_spin = QSpinBox()
        self.kw_gb_spin.setRange(1, 200)
        self.kw_gb_spin.setSuffix(" GB")
        self.kw_gb_spin.setValue(state.keyword_max_gb)
        self.kw_gb_spin.valueChanged.connect(self.on_kw_gb_changed)
        kw_gb_row.addWidget(self.kw_gb_spin)
        kw_gb_row.addStretch()
        kw_layout.addLayout(kw_gb_row)

        self.kw_refresh_btn = QPushButton("⬇ Refresh now")
        self.kw_refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.kw_refresh_btn.clicked.connect(self.on_kw_refresh)
        kw_layout.addWidget(self.kw_refresh_btn)

        self.kw_status = QLabel("")
        self.kw_status.setWordWrap(True)
        kw_layout.addWidget(self.kw_status)

        self.kw_progress = QProgressBar()
        self.kw_progress.setFormat("Downloading %p%")
        self.kw_progress.hide()
        kw_layout.addWidget(self.kw_progress)

        layout.addWidget(kw_box)

        hk_box = QGroupBox("Keyboard Shortcuts (work from any app)")
        hk_layout = QVBoxLayout(hk_box)

        self.hk_check = QCheckBox("Enable global shortcuts")
        self.hk_check.stateChanged.connect(self.on_hk_enabled_changed)
        hk_layout.addWidget(self.hk_check)

        self.hk_edits = {}
        for action in HOTKEY_ACTIONS:
            row = QHBoxLayout()
            row.addWidget(QLabel(HOTKEY_LABELS[action]))
            row.addStretch()
            edit = QKeySequenceEdit()
            try:
                edit.setMaximumSequenceLength(1)
            except AttributeError:
                pass  # older Qt: only the first combination is used anyway
            edit.editingFinished.connect(lambda a=action: self.on_hk_edited(a))
            row.addWidget(edit)
            hk_layout.addLayout(row)
            self.hk_edits[action] = edit

        hk_reset_btn = QPushButton("Reset shortcuts to defaults")
        hk_reset_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        hk_reset_btn.clicked.connect(self.on_hk_reset)
        hk_layout.addWidget(hk_reset_btn)

        self.hk_status = QLabel("")
        self.hk_status.setWordWrap(True)
        hk_layout.addWidget(self.hk_status)

        layout.addWidget(hk_box)

        info_box = QGroupBox("Monitor Information")
        info_layout = QVBoxLayout(info_box)
        
        for i, m in enumerate(state.monitors):
            primary = " (Primary)" if m.get('is_primary', False) else ""
            info = f"Monitor {i+1}{primary}: {m['width']}x{m['height']} at ({m['x']}, {m['y']})"
            info_layout.addWidget(QLabel(info))
        
        layout.addWidget(info_box)
        layout.addStretch()

    def load_settings(self):
        """Load settings into UI"""
        try:
            idx = self.theme_combo.findText(state.theme)
            if idx >= 0:
                self.theme_combo.setCurrentIndex(idx)
            
            for btn in self.mode_group.buttons():
                if hasattr(btn, 'mode_value') and btn.mode_value == state.current_mode:
                    btn.setChecked(True)
                    break
            
            self.duration_slider.setValue(int(state.transition_duration * 10))
            
            self.auto_check.setChecked(state.auto_change_enabled)
            self.interval_spin.setValue(state.auto_change_interval // 60)
            
            self.kw_check.setChecked(state.keyword_auto_download)
            self.kw_per_spin.setValue(state.keyword_per_run)
            self.kw_gb_spin.setValue(state.keyword_max_gb)
            self.kw_list.clear()
            for kw in state.keywords:
                self.kw_list.addItem(kw)
            
            self.hk_check.setChecked(state.shortcuts_enabled)
            for action, edit in self.hk_edits.items():
                edit.setKeySequence(QKeySequence(state.shortcuts.get(action, "")))
            self.update_hotkey_status()
            
            self.refresh_monitor_assignment()
            
        except Exception as e:
            state.log(f"Error loading settings into UI: {e}", "ERROR")

    def refresh_monitor_assignment(self):
        """Refresh per-monitor assignment UI"""
        try:
            while self.monitor_layout.count():
                item = self.monitor_layout.takeAt(0)
                if item and item.widget():
                    item.widget().deleteLater()
        except Exception as e:
            state.log(f"Error clearing monitor layout: {e}", "ERROR")
        
        if state.current_mode != "individual" or len(state.monitors) <= 1:
            self.monitor_box.setVisible(False)
            return
            
        self.monitor_box.setVisible(True)
        
        for i, m in enumerate(state.monitors):
            try:
                row = QHBoxLayout()
                
                info = f"Monitor {i+1} - {m['width']}x{m['height']}"
                row.addWidget(QLabel(info))
                
                combo = QComboBox()
                for v in state.videos:
                    combo.addItem(os.path.basename(v))
                
                current = monitor_video_index(i, i) if state.videos else 0
                combo.setCurrentIndex(current)
                
                combo.currentIndexChanged.connect(
                    lambda idx, mon=i: self.on_monitor_video_changed(mon, idx)
                )
                
                row.addWidget(combo)
                self.monitor_layout.addLayout(row)
                
            except Exception as e:
                state.log(f"Error creating monitor control for monitor {i}: {e}", "ERROR")

    def on_theme_changed(self, theme_name):
        """Handle theme change"""
        try:
            state.theme = theme_name
            save_config()
            if self.window():
                self.window().apply_theme(theme_name)
        except Exception as e:
            state.log(f"Error changing theme: {e}", "ERROR")

    def on_mode_changed(self, btn):
        """Handle display mode change"""
        try:
            if hasattr(btn, 'mode_value'):
                state.current_mode = btn.mode_value
                save_config()
                self.refresh_monitor_assignment()
                start_wallpaper()
        except Exception as e:
            state.log(f"Error changing mode: {e}", "ERROR")

    def on_duration_changed(self, value):
        """Handle transition duration change"""
        try:
            seconds = value / 10.0
            state.transition_duration = seconds
            self.duration_label.setText(f"{seconds:.1f}s")
            save_config()
        except Exception as e:
            state.log(f"Error changing duration: {e}", "ERROR")

    def on_auto_changed(self, state_val):
        """Handle auto-change toggle"""
        try:
            enabled = bool(state_val)
            state.auto_change_enabled = enabled
            save_config()
            state.log(f"Auto-change {'enabled' if enabled else 'disabled'}")
        except Exception as e:
            state.log(f"Error toggling auto-change: {e}", "ERROR")

    def on_interval_changed(self, value):
        """Handle interval change"""
        try:
            value = max(1, min(120, value))
            state.auto_change_interval = value * 60
            save_config()
            state.log(f"Auto-change interval set to {value} minutes")
        except Exception as e:
            state.log(f"Error changing interval: {e}", "ERROR")

    def update_hotkey_status(self, note=""):
        if not state.shortcuts_enabled:
            text = "Shortcuts are off."
        else:
            problems = [f"{HOTKEY_LABELS[a]}: {r}" for a, r in state.hotkey_status.items() if r != "ok"]
            text = "All shortcuts active." if not problems else "Problem - " + "; ".join(problems)
        self.hk_status.setText((note + " " + text).strip())

    def _apply_hotkeys(self, note=""):
        if state.hotkeys is not None:
            state.hotkey_status = state.hotkeys.register_all()
        self.update_hotkey_status(note)

    def on_hk_enabled_changed(self, state_val):
        state.shortcuts_enabled = bool(state_val)
        save_config()
        self._apply_hotkeys()

    def on_hk_edited(self, action):
        edit = self.hk_edits[action]
        text = edit.keySequence().toString(QKeySequence.SequenceFormat.PortableText).split(",")[0].strip()
        if not text:
            edit.setKeySequence(QKeySequence(state.shortcuts.get(action, "")))
            return
        if not parse_shortcut(text):
            edit.setKeySequence(QKeySequence(state.shortcuts.get(action, "")))
            self.update_hotkey_status("Needs Ctrl, Alt or Win plus a letter, number, F-key or arrow.")
            return
        if any(a != action and state.shortcuts.get(a, "").lower() == text.lower() for a in HOTKEY_ACTIONS):
            edit.setKeySequence(QKeySequence(state.shortcuts.get(action, "")))
            self.update_hotkey_status("That shortcut is already used by another action.")
            return
        state.shortcuts[action] = text
        save_config()
        self._apply_hotkeys(shortcut_warning(text))

    def on_hk_reset(self):
        state.shortcuts = dict(DEFAULT_SHORTCUTS)
        for action, edit in self.hk_edits.items():
            edit.setKeySequence(QKeySequence(state.shortcuts[action]))
        save_config()
        self._apply_hotkeys()

    def on_kw_auto_changed(self, state_val):
        state.keyword_auto_download = bool(state_val)
        save_config()
        state.log(f"Keyword auto-download {'enabled' if state.keyword_auto_download else 'disabled'}")
        if state.keyword_auto_download and state.keywords:
            QTimer.singleShot(1000, start_keyword_refresh)

    def on_kw_add(self):
        kw = " ".join(self.kw_input.text().split())[:60]
        if not kw:
            return
        if len(state.keywords) >= 20:
            self.kw_status.setText("Keyword limit reached (20)")
            return
        if kw.lower() in [k.lower() for k in state.keywords]:
            self.kw_input.clear()
            return
        state.keywords.append(kw)
        self.kw_list.addItem(kw)
        self.kw_input.clear()
        save_config()

    def on_kw_remove(self):
        for item in self.kw_list.selectedItems():
            text = item.text()
            state.keywords = [k for k in state.keywords if k != text]
            self.kw_list.takeItem(self.kw_list.row(item))
        save_config()

    def on_kw_per_changed(self, value):
        state.keyword_per_run = max(1, min(10, value))
        save_config()

    def on_kw_gb_changed(self, value):
        state.keyword_max_gb = max(1, min(200, value))
        save_config()

    def on_kw_refresh(self):
        if not state.keywords:
            self.kw_status.setText("Add at least one keyword first")
            return
        if start_keyword_refresh(force=True):
            self.kw_status.setText("Refreshing...")
            update_download_progress(self.kw_progress, -1)
            self.kw_progress.show()
        else:
            self.kw_status.setText("A refresh is already running")

    def on_monitor_video_changed(self, monitor_idx, video_idx):
        """Handle per-monitor video selection"""
        try:
            if 0 <= video_idx < len(state.videos):
                state.monitor_assignments[monitor_idx] = state.videos[video_idx]
                save_config()
                threading.Thread(target=crossfade_monitor, args=(monitor_idx, video_idx), daemon=True).start()
        except Exception as e:
            state.log(f"Error changing monitor video: {e}", "ERROR")

    def test_transition(self):
        """Test transition effect"""
        try:
            if len(state.videos) < 2:
                QMessageBox.warning(
                    self, 
                    "Need More Videos", 
                    "Add at least 2 videos to test transitions"
                )
                return
                
            new_idx = (state.current_index + 1) % len(state.videos)
            threading.Thread(target=crossfade_monitor, args=(0, new_idx), daemon=True).start()
                
        except Exception as e:
            state.log(f"Error testing transition: {e}", "ERROR")

# ==================== MAIN WINDOW ====================
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Video Wallpaper Manager")
        self.resize(900, 750)
        self.autostart_mode = "--autostart" in sys.argv
        
        self.setup_icon()
        
        load_config()
        detect_monitors()
        load_videos()
        
        state.process_monitor = ProcessMonitorThread()
        state.process_monitor.start()
        
        state.auto_change_thread = AutoChangeThread()
        state.auto_change_thread.start()
        
        # Global hotkeys (registered before the Settings tab so it can show status)
        try:
            self.hotkeys = HotkeyManager()
            QApplication.instance().installNativeEventFilter(self.hotkeys)
            state.hotkeys = self.hotkeys
            state.hotkey_status = self.hotkeys.register_all()
        except Exception as e:
            state.log(f"Could not set up hotkeys: {e}", "ERROR")
        
        self.tabs = QTabWidget()
        self.tabs.addTab(LibraryTab(self), "📁 Library")
        self.tabs.addTab(MoeWallsTab(self), "🌐 MoeWalls")
        self.tabs.addTab(DisplayTab(self), "🖥 Display")
        self.tabs.addTab(SettingsTab(self), "⚙️ Settings")
        self.setCentralWidget(self.tabs)

        self.setup_tray()
        QTimer.singleShot(1000, self.check_mpv)

        # Keyword auto-download: check shortly after start, then every 30 min
        # (a refresh only actually runs when 24h have passed since the last one)
        self.keyword_timer = QTimer(self)
        self.keyword_timer.timeout.connect(start_keyword_refresh)
        self.keyword_timer.start(30 * 60 * 1000)
        QTimer.singleShot(20000, start_keyword_refresh)

    def _login_wallpaper_running(self):
        """True when every monitor we expect has a live wallpaper process."""
        expected = {0} if state.current_mode == "span" else set(range(len(state.monitors)))
        if not expected:
            return False
        with state.lock:
            for idx in expected:
                procs = state.processes.get(idx, [])
                if not any(p is not None and p.poll() is None for p in procs):
                    return False
        return True

    def _retry_login_wallpaper(self, attempt, reason):
        if state.shutting_down:
            return
        if attempt >= LOGIN_RESTORE_MAX_ATTEMPTS:
            state.log(f"Windows startup: giving up after {attempt} attempts ({reason})", "ERROR")
            return
        state.log(f"Windows startup: {reason}; retrying "
                  f"({attempt}/{LOGIN_RESTORE_MAX_ATTEMPTS})", "WARNING")
        QTimer.singleShot(LOGIN_RESTORE_RETRY_MS,
                          lambda: self.start_login_wallpaper(attempt + 1))

    def _verify_login_wallpaper(self, attempt):
        if state.shutting_down:
            return
        if self._login_wallpaper_running():
            state.log("Windows startup: wallpaper is running")
        else:
            self._retry_login_wallpaper(attempt, "wallpaper did not attach")

    def start_login_wallpaper(self, attempt=1):
        """Start saved wallpaper after Windows Explorer gets time to initialize.

        If the desktop (Explorer) is not ready, or the wallpaper fails to attach,
        retry every few seconds instead of giving up on the first try."""
        if not self.autostart_mode or state.shutting_down:
            return
        try:
            desktop_ready = bool(win32gui.FindWindow("Progman", None))
        except Exception:
            desktop_ready = False
        if not desktop_ready:
            self._retry_login_wallpaper(attempt, "desktop not ready")
            return
        if not state.videos:
            state.log("Windows startup: library empty; no wallpaper to restore", "WARNING")
            return
        if not find_mpv():
            state.log("Windows startup: MPV not found; no wallpaper started", "ERROR")
            return
        if state.last_video_path not in state.video_paths:
            state.log("Windows startup: last video unavailable; using first library item", "WARNING")
        state.log(f"Windows startup: restoring wallpaper in {state.current_mode} mode")
        # start_wallpaper launches each monitor on a separate daemon thread.
        # Run after Qt startup rather than during widget construction.
        start_wallpaper()
        QTimer.singleShot(LOGIN_RESTORE_VERIFY_MS,
                          lambda: self._verify_login_wallpaper(attempt))

    def setup_icon(self):
        """Setup window icon"""
        try:
            icon = QIcon()
            
            icon_paths = [
                os.path.join(os.path.dirname(sys.executable), 'icon.ico'),
                os.path.join(os.path.dirname(os.path.abspath(__file__)), 'icon.ico'),
                os.path.join(os.getcwd(), 'icon.ico'),
            ]
            
            for icon_path in icon_paths:
                if os.path.exists(icon_path):
                    icon = QIcon(icon_path)
                    break
            
            if icon.isNull():
                pixmap = QPixmap(64, 64)
                pixmap.fill(QColor('#00d4aa'))
                icon = QIcon(pixmap)
            
            self.setWindowIcon(icon)
            
        except Exception as e:
            state.log(f"Error setting up icon: {e}", "ERROR")

    def setup_tray(self):
        """Setup system tray icon and menu"""
        try:
            self.tray_icon = QSystemTrayIcon(self)
            self.tray_icon.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_ComputerIcon))
            
            tray_menu = QMenu()
            
            next_action = QAction("Next Wallpaper", self)
            next_action.triggered.connect(next_wallpaper)
            tray_menu.addAction(next_action)
            
            prev_action = QAction("Previous Wallpaper", self)
            prev_action.triggered.connect(prev_wallpaper)
            tray_menu.addAction(prev_action)
            
            random_action = QAction("Random Wallpaper", self)
            random_action.triggered.connect(random_wallpaper)
            tray_menu.addAction(random_action)
            
            tray_menu.addSeparator()
            
            stop_action = QAction("Stop Wallpapers", self)
            stop_action.triggered.connect(stop_wallpapers)
            tray_menu.addAction(stop_action)
            
            tray_menu.addSeparator()
            
            show_action = QAction("Show Window", self)
            show_action.triggered.connect(self.show)
            show_action.triggered.connect(self.activateWindow)
            tray_menu.addAction(show_action)
            
            hide_action = QAction("Hide to Tray", self)
            hide_action.triggered.connect(self.hide)
            tray_menu.addAction(hide_action)
            
            tray_menu.addSeparator()
            
            quit_action = QAction("Quit", self)
            quit_action.triggered.connect(self.quit_application)
            tray_menu.addAction(quit_action)
            
            self.tray_icon.setContextMenu(tray_menu)
            self.tray_icon.show()
            
        except Exception as e:
            state.log(f"Error setting up tray: {e}", "ERROR")

    def notify_download(self, message):
        tray = getattr(self, "tray_icon", None)
        if tray is not None and tray.isVisible() and QSystemTrayIcon.supportsMessages():
            tray.showMessage("Download Complete", message, QSystemTrayIcon.MessageIcon.Information, 5000)

    def check_mpv(self):
        """Check if mpv is available"""
        try:
            if not find_mpv():
                if self.autostart_mode:
                    state.log("MPV not found at login; wallpaper not started", "ERROR")
                    return
                QMessageBox.warning(
                    self,
                    "MPV Not Found",
                    "MPV player is not installed or not in PATH.\n\n"
                    "Please install mpv to use this application.\n"
                    "Download from: https://mpv.io/installation/"
                )
        except Exception as e:
            state.log(f"Error checking mpv: {e}", "ERROR")

    def quit_application(self):
        """Clean quit application"""
        try:
            state.log("Quitting application...")
            
            if state.auto_change_thread:
                state.auto_change_thread.stop()
                state.auto_change_thread.wait(2000)
            
            cleanup_handler()
            
            QApplication.quit()
            
        except Exception as e:
            state.log(f"Error during quit: {e}", "ERROR")
            QApplication.quit()

    def closeEvent(self, event):
        """Override close event to hide to tray"""
        try:
            event.ignore()
            self.hide()
            self.tray_icon.showMessage(
                "Video Wallpaper Manager",
                "Application minimized to system tray",
                QSystemTrayIcon.MessageIcon.Information,
                2000
            )
        except Exception as e:
            state.log(f"Error in close event: {e}", "ERROR")

    def apply_theme(self, theme_name):
        """Apply theme"""
        try:
            if theme_name == "Dark":
                self.setStyleSheet("""
                    QMainWindow { background-color: #1e1e1e; color: #ffffff; }
                    QGroupBox { color: #00d4aa; border: 1px solid #3d3d3d; }
                    QPushButton { background-color: #2d2d2d; color: #ffffff; border: 1px solid #3d3d3d; padding: 8px; border-radius: 4px; }
                    QPushButton:hover { background-color: #3d3d3d; }
                """)
            elif theme_name == "Light":
                self.setStyleSheet("""
                    QMainWindow { background-color: #f0f0f0; color: #000000; }
                    QGroupBox { color: #0078d4; border: 1px solid #d0d0d0; }
                    QPushButton { background-color: #ffffff; color: #000000; border: 1px solid #d0d0d0; padding: 8px; border-radius: 4px; }
                    QPushButton:hover { background-color: #e0e0e0; }
                """)
            elif theme_name == "Dracula":
                self.setStyleSheet("""
                    QMainWindow { background-color: #282a36; color: #f8f8f2; }
                    QGroupBox { color: #bd93f9; border: 1px solid #6272a4; }
                    QPushButton { background-color: #44475a; color: #f8f8f2; border: 1px solid #6272a4; padding: 8px; border-radius: 4px; }
                    QPushButton:hover { background-color: #6272a4; }
                """)
            elif theme_name == "Nord":
                self.setStyleSheet("""
                    QMainWindow { background-color: #2e3440; color: #eceff4; }
                    QGroupBox { color: #88c0d0; border: 1px solid #4c566a; }
                    QPushButton { background-color: #3b4252; color: #eceff4; border: 1px solid #4c566a; padding: 8px; border-radius: 4px; }
                    QPushButton:hover { background-color: #434c5e; }
                """)
            elif theme_name == "Midnight":
                self.setStyleSheet("""
                    QMainWindow { background-color: #0a0a0a; color: #e0e0e0; }
                    QGroupBox { color: #bb86fc; border: 1px solid #2e2e2e; }
                    QPushButton { background-color: #1e1e1e; color: #e0e0e0; border: 1px solid #2e2e2e; padding: 8px; border-radius: 4px; }
                    QPushButton:hover { background-color: #2e2e2e; }
                """)
        except Exception as e:
            state.log(f"Error applying theme: {e}", "ERROR")

# ==================== MAIN ====================
if __name__ == "__main__":
    try:
        if getattr(sys, 'frozen', False):
            myappid = 'VideoWallpaperManager.MainApp.2.3'
        else:
            myappid = 'com.videowallpaper.app.script.2.3'
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(myappid)
    except Exception as e:
        print(f"Failed to set AppUserModelID: {e}")

    app = QApplication(sys.argv)
    
    app.setApplicationName("Video Wallpaper Manager")
    app.setApplicationVersion("2.3")
    app.setQuitOnLastWindowClosed(False)
    app.setOrganizationName("VideoWallpaper")
    
    try:
        window = MainWindow()
        if window.autostart_mode:
            # Avoid flashing the main window at logon. Delay for Explorer/desktop readiness.
            window.hide()
            state.log("Windows startup: hidden in system tray; waiting 12 seconds for desktop")
            QTimer.singleShot(12000, window.start_login_wallpaper)
        else:
            window.show()
        sys.exit(app.exec())
    except Exception as e:
        print(f"Fatal error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
