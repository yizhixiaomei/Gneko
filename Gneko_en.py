#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Gneko Desktop Pet — v2
======================
A pixel cat that lives on your desktop.

Changes since v1:
  * Real transparency: colour-key transparency (transparentcolor), no black box any more
  * Crisp pixels: integer nearest-neighbour upscaling, 1x-6x zoom, DPI aware so it stays sharp
  * 8-direction walking: reuses the upleft/upright/dwleft/dwright sprites
  * Adaptive refresh rate: 24 ms while walking, 55 ms while idling/sleeping, saves power
  * Positioned precisely with Win32 SetWindowPos, staying clear of the taskbar
  * Mouse buttons are polled, so clicks register even when the window is unfocused
  * Adds the 'sit on the cursor' and 'play (jare)' behaviours
  * Right-click menu: scale / speed / follow toggle / sleep / come to cursor / reload sprites
  * Config and sprite paths resolve relative to the script folder, so double-clicking always works
"""

from __future__ import annotations

import argparse
import atexit
import ctypes
import ctypes.wintypes as wt
import importlib.util
import json
import math
import os
import random
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from PIL import Image, ImageDraw, ImageTk

# When frozen into an exe, PyInstaller unpacks assets into a temp dir
# (sys._MEIPASS), while files we must write (config, log) belong next to the exe.
IS_FROZEN = bool(getattr(sys, "frozen", False))
APP_DIR = Path(sys.executable).resolve().parent if IS_FROZEN else Path(__file__).resolve().parent
ASSET_ROOT = Path(getattr(sys, "_MEIPASS", APP_DIR)) if IS_FROZEN else APP_DIR
IS_WIN = sys.platform == "win32"
IS_LINUX = sys.platform.startswith("linux")


def _xdg_dir(env_var: str, fallback: str) -> Path:
    """On Linux, config and logs follow the XDG spec instead of the source dir."""
    base = os.environ.get(env_var)
    root = Path(base) if base else (Path.home() / fallback)
    return root / "gneko"


CONFIG_DIR = _xdg_dir("XDG_CONFIG_HOME", ".config") if IS_LINUX else APP_DIR
STATE_DIR = _xdg_dir("XDG_STATE_HOME", ".local/state") if IS_LINUX else APP_DIR
LOG_FILE = STATE_DIR / "Gneko.log"
CRASH_FILE = STATE_DIR / "Gneko_crash.log"
APP_VERSION = "2.0.7"
UI_LANG = "en"


def default_config_path() -> Path:
    return CONFIG_DIR / "Gneko_config.json"


# ---------------------------------------------------------------- Logging

def log(msg: str) -> None:
    """pythonw has no console, so key information goes to disk for later debugging."""
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {msg}\n"
    try:
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        if LOG_FILE.exists() and LOG_FILE.stat().st_size > 512 * 1024:
            LOG_FILE.write_text(line, encoding="utf-8")
        else:
            with open(LOG_FILE, "a", encoding="utf-8") as f:
                f.write(line)
    except Exception:
        pass


def _write_crash(where: str, text: str) -> None:
    """Keep a separate crash file: version and environment included, easy to report."""
    try:
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        head = (f"==== {time.strftime('%Y-%m-%d %H:%M:%S')}  v{APP_VERSION}"
                f"  {where or '-'} ====\n"
                f"python {sys.version.split()[0]}  platform {sys.platform}\n")
        mode = "a" if CRASH_FILE.exists() and CRASH_FILE.stat().st_size < 256 * 1024 else "w"
        with open(CRASH_FILE, mode, encoding="utf-8") as f:
            f.write(head + text + "\n")
    except Exception:
        pass


def log_exception(where: str = "") -> None:
    try:
        import traceback
        text = traceback.format_exc()
        log(f"[ERROR]{(' ' + where) if where else ''}\n{text}")
        _write_crash(where, text)
    except Exception:
        pass


# Tk callback handler needs the app instance to speak: main() sets it after creation
_APP_HOLDER: Dict[str, Any] = {}


def install_exception_hooks() -> None:
    """Both main-thread and worker-thread crashes must land on disk."""
    def _hook(exc_type, exc, tb):
        if issubclass(exc_type, KeyboardInterrupt):
            return
        try:
            import traceback
            text = "".join(traceback.format_exception(exc_type, exc, tb))
            log("[FATAL]\n" + text)
            _write_crash("fatal", text)
        except Exception:
            pass

    sys.excepthook = _hook
    try:
        def _thread_hook(args):
            if args.exc_type is SystemExit:
                return
            try:
                import traceback
                text = "".join(traceback.format_exception(
                    args.exc_type, args.exc_value, args.exc_traceback))
                name = args.thread.name if args.thread else "-"
                log(f"[FATAL][thread {name}]\n" + text)
                _write_crash(f"thread {name}", text)
            except Exception:
                pass
        threading.excepthook = _thread_hook
    except Exception:
        pass


def is_key_down(vk: int) -> bool:
    if IS_LINUX:
        s = x11()
        name = {0x11: "ctrl", 0x12: "alt", 0x1B: "esc", 0x47: "g"}.get(int(vk))
        return bool(s and name and s.key_down(name))
    if not IS_WIN:
        return False
    try:
        return bool(ctypes.windll.user32.GetAsyncKeyState(vk) & 0x8000)
    except Exception:
        return False


class _NullStream:
    def write(self, *args):
        return 0

    def flush(self):
        pass


def ensure_std_streams() -> None:
    """Launched by pythonw, stdout/stderr are None and print would blow up."""
    if sys.stdout is None:
        sys.stdout = _NullStream()  # type: ignore[assignment]
    if sys.stderr is None:
        sys.stderr = _NullStream()  # type: ignore[assignment]

# ---------------------------------------------------------------- Default config

DEFAULT_CONFIG: Dict[str, Any] = {
    # Sprites and appearance
    # SKIN: "classic" uses the original sprites from SPRITE_FOLDER;
    # any other value looks for sprites in SKINS_DIR/<SKIN>/, falling back to classic
    "SKIN": "classic",
    "SKINS_DIR": "skins",
    "SPRITE_FOLDER": "Gneko_png",
    "PET_WIDTH": 32,
    "PET_HEIGHT": 32,
    "SCALE": 2,
    "KEY_COLOR": "#ff00ff",
    "AUTO_SCALE_HIDPI": False,
    "ALWAYS_ON_TOP": True,
    "FALLBACK_COLOR": "#4488ff",
    "CANVAS_BG_COLOR": "black",
    "BG_COLOR_PRESETS": [
        "black", "#222222", "#102040", "#201020",
        "#003322", "#552222", "white", "#dddddd"
    ],
    # Timing
    "BASE_SPEED": 1.4,
    "SPD_VARIATION": 0.6,
    "STUCK_SPEED_THRESHOLD": 0.3,
    "ANIM_DELAY": 130,
    "ANIM_SPEED_MULT": 1.0,
    "LOOP_INTERVAL": 24,
    "LOOP_INTERVAL_IDLE": 55,
    "IDLE_TIME_MIN": 1600,
    "IDLE_TIME_MAX": 5200,
    "SCRATCH_DELAY": 1800,
    "GROOM_DURATION": 1600,
    "SLEEP_DURATION": 2800,
    "GROOM_CHANCE": 0.09,
    "SLEEP_CHANCE": 0.05,
    "PLAY_CHANCE": 0.06,
    "PLAY_DURATION": 900,
    "IDLE_START_WALK_CHANCE": 0.75,
    # Behaviour
    "EDGE_MARGIN": 12,
    "DIAGONAL_SPRITES": True,
    "CHASE_TRIGGER_DIST": 220,
    "ROAM_TRIGGER_DIST": 450,
    "CHASE_DIST_STOP": 40,
    "INTEREST_MAX": 100,
    "INTEREST_PER_CLICK": 18,
    "INTEREST_DECAY_PER_TICK": 0.25,
    # While you are nearby interest never drops below this floor - the cat keeps wanting to chase
    "INTEREST_FLOOR": 45,
    "INTEREST_FLOOR_HOLD_MS": 3000,
    "CHASE_BORED_INTEREST": 12,
    "CHASE_BORED_STILL_MS": 6000,
    "CHASE_TRIGGER_BOOST_MAX": 260,
    "SLEEP_SCARE_IDLE_TIME": 1400,
    "CHASE_SMOOTH_FACTOR": 0.18,
    "CHASE_SLOW_DOWN_DIST": 70,
    "CHASE_MIN_SPEED": 0.6,
    "CHASE_HYSTERESIS_GAP": 80,
    "CHASE_BRAKE_SCALE": 0.35,
    "ENERGY_MAX": 100.0,
    "ENERGY_DRAIN_PER_TICK": 0.12,
    "ENERGY_REGEN_IDLE": 0.07,
    "ENERGY_REGEN_SLEEP": 0.22,
    "ENERGY_TIRED_THRESHOLD": 30.0,
    "TIRED_SLEEP_BOOST": 0.25,
    "AVOID_TRIGGER_SPEED": 220,
    "AVOID_TRIGGER_MAX_DIST": 130,
    "AVOID_DURATION": 420,
    "AVOID_SPEED_MULT": 1.6,
    "SIT_ON_CURSOR_CHANCE": 0.10,
    "SIT_OFFSET_X": -12,
    "SIT_OFFSET_Y": -30,
    "SIT_BREAKAWAY_SPEED": 380,
    "SIT_MAX_DURATION": 12000,
    "SIT_MOVE_SPEED": 2.2,
    "IDLE_STATIC_SWAP_MIN": 700,
    "IDLE_STATIC_SWAP_MAX": 2400,
    "PROB_IDLE_STATIC": 0.60,
    "PROB_IDLE_LOOK": 0.40,
    "MEANDER_MODE": True,
    "MEANDER_MAX_TARGET_DIST": 180,
    "MEANDER_PAUSE_CHANCE": 0.22,
    "WALK_PAUSE_CHANCE": 0.08,
    "EDGE_SCRATCH_CHANCE": 0.65,
    "DRAG_AFTER_IDLE_TIME": 1200,
    # Fling: a fast release sends it flying with inertia, bouncing off the edges
    "FLING_ENABLE": True,
    "FLING_MIN_SPEED": 900.0,
    "FLING_MAX_SPEED": 2600.0,
    "FLING_FRICTION": 0.94,
    "FLING_BOUNCE": 0.55,
    "FLING_STOP_SPEED": 260.0,
    "FLING_STUN_MS": 600.0,
    "CHASE_MODE_FOLLOW_DIST_MIN": 90,
    "CHASE_MODE_FOLLOW_DIST_MAX": 140,
    "CHASE_MODE_SHY_BACKOFF_DIST": 65,
    "CHASE_MODE_POUNCE_TRIGGER_INTEREST": 65,
    "CHASE_MODE_POUNCE_SPEED_MULT": 1.6,
    "CHASE_MODE_POUNCE_DURATION": 420,
    # -- stronger chase: farther means faster, it really pounces on the cursor, sub-modes stay sticky
    "CHASE_MAX_SPEED_MULT": 2.6,
    "CHASE_SPEED_RAMP_DIST": 280,
    "CHASE_CATCH_DIST": 16,
    "CHASE_MODE_HOLD_MIN": 900,
    "CHASE_MODE_HOLD_MAX": 2600,
    "CHASE_MOUSE_VEL_TRIGGER_GAIN": 0.35,
    "CHASE_MOUSE_VEL_INTEREST_GAIN": 1.6,
    "CHASE_CATCH_COOLDOWN": 2200,
    "SPIN_ACTION_RADIUS": 45.0,
    "SPIN_ACTION_DURATION_SEC": 3.0,
    "SPIN_ACTION_ANGULAR_SPEED": 2.2,
    "SPIN_ACTION_RANDOM_CHANCE": 0.015,
    "SPIN_ACTION_COOLDOWN_MS": 8000,
    # little actions: flip / hop / stretch / dizzy
    "FLIP_DURATION_MS": 720,
    "FLIP_CHANCE": 0.03,
    "JUMP_DURATION_MS": 620,
    "JUMP_HEIGHT": 22,
    "JUMP_CHANCE": 0.04,
    "STRETCH_DURATION_MS": 1400,
    "STRETCH_CHANCE": 0.03,
    "DIZZY_DURATION_MS": 1200,
    "DIZZY_AFTER_FLING_CHANCE": 0.65,
    # Laser pointer (the dot follows the mouse; your mouse is the pen)
    "LASER_ENABLE": True,
    "LASER_DOT_SIZE": 18,
    "LASER_FOLLOW_SPEED": 1600.0,
    "LASER_OFFSET": 12,
    "LASER_LIFETIME_SEC": 20.0,
    "LASER_MAX_CATCH": 6,
    "LASER_CHASE_SPEED_MULT": 3.0,
    # Multi-cat networking
    "ENABLE_MULTICAT_NET": True,
    "MULTICAT_PORT": 58231,
    "MULTICAT_SEE_DIST": 180,
    "MULTICAT_INTEREST_DIST": 100,
    "MULTICAT_CHASE_ENABLE": True,
    "MULTICAT_FLEE_DIST": 60,
    # UI
    "WORKAREA_AWARE": True,
    "SAVE_SETTINGS": True,
    "BUBBLE_ENABLE": True,
    "MOUSE_CURSOR_ENABLE": True,
    "MOUSE_CURSOR_SCALE": 2,
    "BUBBLE_DURATION": 1700,
    "BUBBLE_LINES": [
        "meow~", "stop poking me", "play with me", "sleepy...", "following you",
        "can't catch me", "hungry...", "zZ", "work hard again today"
    ],
    "PET_ON_HOVER": True,
    # Petting: hold the mouse still on the cat to start a purr, hold longer for a meow
    "PET_PURR_MS": 600,
    "PET_POKE_MS": 220,
    "PET_HAPPY_MS": 3800,
    # Feeding and hunger: hunger runs 0-100 and drains over time; low hunger means begging
    # and weak legs, and a little fish brings it back up
    "FEED_ENABLE": True,
    "HUNGER_MAX": 100.0,
    "HUNGER_START": 100.0,
    "HUNGER_DECAY_PER_MIN": 4.0,
    "HUNGER_LOW": 30.0,
    "HUNGER_WEAK": 5.0,
    "FEED_HUNGER_GAIN": 30.0,
    "FEED_FULL_LINE": 95.0,
    "FEED_CHASE_SPEED_MULT": 1.9,
    "FEED_EAT_DIST": 16.0,
    "FEED_LIFETIME_SEC": 30.0,
    "HUNGER": 100.0,
    "HUNGER_TS": 0,
    # Intimacy: feeding, purring and catching the red dot raise it; neglect slowly lowers it.
    # 20 gets clingier / 50 watches your windows / 80 brings you little trinkets
    "INTIMACY_ENABLE": True,
    "INTIMACY_MAX": 100.0,
    "INTIMACY": 0.0,
    "INTIMACY_TS": 0,
    "INTIMACY_DECAY_PER_DAY": 5.0,
    "INTIMACY_PER_FEED": 3.0,
    "INTIMACY_PER_PURR": 2.0,
    "INTIMACY_PER_CATCH": 1.0,
    "INTIMACY_PER_FOLLOW": 0.5,
    "INTIMACY_PER_TRINKET": 1.5,
    "INTIMACY_TIER_1": 20.0,
    "INTIMACY_TIER_2": 50.0,
    "INTIMACY_TIER_3": 80.0,
    "TRINKET_COOLDOWN_MS": 120000.0,
    "TRINKET_LIFETIME_SEC": 9.0,
    # Plugins: plugins/<name>/plugin.json + plugin.py; read state, allowlisted actions only
    "PLUGINS_ENABLE": True,
    "PLUGIN_DIR": "plugins",
    "PLUGINS_DISABLED": [],
    "PLUGIN_FAIL_LIMIT": 5,
    "REMEMBER_POSITION": True,
    "LAST_X": -1,
    "LAST_Y": -1,
    "CLICK_THROUGH": False,
    # how long without input counts as "away"; past this the cat naps
    "IDLE_AWARE_ENABLE": True,
    "IDLE_SLEEP_SEC": 180,
    # Windows tray icon
    "TRAY_ENABLE": True,
    # climbing: now and then it perches on the foreground window title bar
    "WINDOW_PERCH_ENABLE": True,
    "WINDOW_PERCH_CHANCE": 0.12,
    "WINDOW_PERCH_SPEED_MULT": 1.4,
    "WINDOW_PERCH_SIT_MIN_MS": 4000,
    "WINDOW_PERCH_SIT_MAX_MS": 11000,
    "WINDOW_PERCH_COOLDOWN_MS": 25000,
    "WINDOW_PERCH_GRAVITY": 1600.0,
    # single instance: only one cat runs at a time (--allow-multi bypasses it)
    "SINGLE_INSTANCE": True,
    # Debug
    "DEBUG_MODE": False,
    "SHOW_DEST_MARKER": False,
}

STATE_WALK = "walk"
STATE_IDLE = "idle"
STATE_PET = "pet"
STATE_SCRATCH = "scratch"
STATE_GROOM = "groom"
STATE_SLEEP = "sleep"
STATE_PLAY = "play"
STATE_AVOID = "avoid"
STATE_SIT_ON_CURSOR = "sit_cursor"
STATE_SIT_APPROACH = "sit_approach"
STATE_SPIN_ACTION = "spin_action"
STATE_FLUNG = "flung"
STATE_FLIP = "flip"
STATE_JUMP = "jump"
STATE_STRETCH = "stretch"
STATE_DIZZY = "dizzy"
STATE_PERCH = "perch"                 # sitting on a window title bar
STATE_PERCH_FALL = "perch_fall"       # dropping off that title bar

IDLE_SUB_STATIC = "idle_static"
IDLE_SUB_LOOK = "idle_look"

CHASE_SUB_NORMAL = "chase_normal"
CHASE_SUB_FOLLOW = "chase_follow"
CHASE_SUB_SHY = "chase_shy"
CHASE_SUB_POUNCE = "chase_pounce"

DIR_DEAD_ZONE = 3.0
DIR8 = ["right", "dwright", "down", "dwleft", "left", "upleft", "up", "upright"]
DIR_FALLBACK = {
    "dwright": ["dwright", "right"],
    "dwleft": ["dwleft", "left"],
    "upleft": ["upleft", "left"],
    "upright": ["upright", "right"],
}
QUIET_STATES = (STATE_SLEEP, STATE_IDLE, STATE_PET, STATE_SCRATCH,
                STATE_GROOM, STATE_PLAY, STATE_SPIN_ACTION)
ACTION_STATES = (STATE_FLIP, STATE_JUMP, STATE_STRETCH, STATE_DIZZY)
ACTION_MODE = {STATE_FLIP: "flip", STATE_JUMP: "jump",
               STATE_STRETCH: "stretch", STATE_DIZZY: "dizzy"}


# ---------------------------------------------------------------- Win32 helpers

class RECT(ctypes.Structure):
    _fields_ = [("left", wt.LONG), ("top", wt.LONG),
                ("right", wt.LONG), ("bottom", wt.LONG)]


def enable_dpi_awareness() -> None:
    """Make Tk draw in physical pixels on scaled displays so pixel art stays sharp."""
    if not IS_WIN:
        return
    for attempt in ("shcore", "user32"):
        try:
            if attempt == "shcore":
                ctypes.windll.shcore.SetProcessDpiAwareness(1)
            else:
                ctypes.windll.user32.SetProcessDPIAware()
            return
        except Exception:
            continue


def get_cursor_pos() -> Tuple[int, int]:
    if IS_WIN:
        try:
            pt = wt.POINT()
            ctypes.windll.user32.GetCursorPos(ctypes.byref(pt))
            return int(pt.x), int(pt.y)
        except Exception:
            pass
    if IS_LINUX:
        s = x11()
        if s is not None:
            ox, oy, _ = s.pointer()
            if ox or oy:
                return ox, oy
    try:
        return tk._default_root.winfo_pointerx(), tk._default_root.winfo_pointery()
    except Exception:
        return 0, 0


def is_left_button_down() -> bool:
    if IS_LINUX:
        s = x11()
        return bool(s and s.button1_down())
    if not IS_WIN:
        return False
    try:
        return bool(ctypes.windll.user32.GetAsyncKeyState(0x01) & 0x8000)
    except Exception:
        return False


def is_right_button_down() -> bool:
    """Whether the right button is held (used by the popup menu)."""
    if IS_LINUX:
        s = x11()
        try:
            return bool(s and s.button3_down())
        except Exception:
            return False
    if not IS_WIN:
        return False
    try:
        return bool(ctypes.windll.user32.GetAsyncKeyState(0x02) & 0x8000)
    except Exception:
        return False


def virtual_screen() -> Tuple[int, int, int, int]:
    """Origin and size of the virtual desktop (multi-monitor aware)."""
    if IS_WIN:
        try:
            u = ctypes.windll.user32
            return (u.GetSystemMetrics(76), u.GetSystemMetrics(77),
                    u.GetSystemMetrics(78), u.GetSystemMetrics(79))
        except Exception:
            pass
    try:
        r = tk._default_root
        if r is not None:
            return 0, 0, int(r.winfo_screenwidth()), int(r.winfo_screenheight())
    except Exception:
        pass
    return 0, 0, 1920, 1080


def primary_workarea() -> Tuple[int, int, int, int]:
    """Usable area of the primary screen (taskbar excluded)."""
    if IS_WIN:
        try:
            r = RECT()
            ctypes.windll.user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(r), 0)
            if r.right > r.left and r.bottom > r.top:
                return r.left, r.top, r.right, r.bottom
        except Exception:
            pass
    # No _NET_WORKAREA on Linux: desktop environments differ too much, so we use
    # the whole screen. The cat may brush against a dock at the edges — known quirk.
    vx, vy, vw, vh = virtual_screen()
    return vx, vy, vx + vw, vy + vh


# ---------------------------------------------------------------- Linux / X11
#
# Windows relies on colour-key transparency plus SetSystemCursor, neither of
# which exists on Linux:
#   * transparency is done with the SHAPE extension, clipping the window to the
#     outline of the current frame;
#   * the system cursor cannot be swapped (no cross-desktop API), so we skip it.
# Global mouse buttons, Ctrl+Alt+G and Esc are read via XQueryPointer /
# XQueryKeymap: no key grabbing, no focus stealing.

class X11State:
    """Minimal libX11 wrapper: pointer/keyboard state plus SHAPE clipping."""

    BUTTON1 = 1 << 8
    SHAPE_BOUNDING = 0
    SHAPE_INPUT = 2
    SHAPE_SET = 0

    def __init__(self) -> None:
        self.ok = False
        self.dpy = None          # type: Optional[int]
        self.root = 0
        self.keycodes: Dict[str, int] = {}
        if not IS_LINUX:
            return
        try:
            self.x11 = ctypes.CDLL("libX11.so.6")
            self.xext = ctypes.CDLL("libXext.so.6")

            self.x11.XOpenDisplay.restype = ctypes.c_void_p
            self.x11.XOpenDisplay.argtypes = [ctypes.c_char_p]
            self.dpy = self.x11.XOpenDisplay(None)
            if not self.dpy:
                raise RuntimeError("XOpenDisplay returned NULL (no graphical session?)")

            self.x11.XDefaultRootWindow.restype = ctypes.c_ulong
            self.x11.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
            self.root = int(self.x11.XDefaultRootWindow(ctypes.c_void_p(self.dpy)))

            self.x11.XKeysymToKeycode.restype = ctypes.c_ubyte
            self.x11.XKeysymToKeycode.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
            for name, sym in (("esc", 0xFF1B), ("ctrl", 0xFFE3), ("alt", 0xFFE9), ("g", 0x67)):
                self.keycodes[name] = int(self.x11.XKeysymToKeycode(ctypes.c_void_p(self.dpy), sym))

            ul = ctypes.c_ulong
            pi = ctypes.POINTER(ctypes.c_int)
            self.x11.XQueryPointer.restype = ctypes.c_int
            self.x11.XQueryPointer.argtypes = [ctypes.c_void_p, ul, ctypes.POINTER(ul),
                                               ctypes.POINTER(ul), pi, pi, pi, pi,
                                               ctypes.POINTER(ctypes.c_uint)]
            self.x11.XQueryKeymap.restype = ctypes.c_int
            self.x11.XQueryKeymap.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ubyte)]

            self.x11.XQueryTree.restype = ctypes.c_int
            self.x11.XQueryTree.argtypes = [ctypes.c_void_p, ul, ctypes.POINTER(ul),
                                             ctypes.POINTER(ul),
                                             ctypes.POINTER(ctypes.POINTER(ul)),
                                             ctypes.POINTER(ctypes.c_uint)]
            self.x11.XCreateBitmapFromData.restype = ul
            self.x11.XCreateBitmapFromData.argtypes = [ctypes.c_void_p, ul, ctypes.c_char_p,
                                                       ctypes.c_uint, ctypes.c_uint]
            self.x11.XFreePixmap.argtypes = [ctypes.c_void_p, ul]
            self.x11.XFree.restype = ctypes.c_int
            self.x11.XFree.argtypes = [ctypes.c_void_p]
            self.x11.XFlush.argtypes = [ctypes.c_void_p]

            self.xext.XShapeCombineMask.restype = None
            self.xext.XShapeCombineMask.argtypes = [ctypes.c_void_p, ul, ctypes.c_int,
                                                    ctypes.c_int, ctypes.c_int, ul, ctypes.c_int]
            self.xext.XShapeCombineRectangles.restype = None
            self.xext.XShapeCombineRectangles.argtypes = [ctypes.c_void_p, ul, ctypes.c_int,
                                                          ctypes.c_int, ctypes.c_int,
                                                          ctypes.c_void_p, ctypes.c_int,
                                                          ctypes.c_int, ctypes.c_int]
            self.ok = True
            log("[Gneko] X11 connected, SHAPE and global input available")
        except Exception as e:
            print(f"[WARN] X11 init failed, Linux features degraded: {e}")

    # ---------- input ----------
    def pointer(self) -> Tuple[int, int, int]:
        """Return (screen x, screen y, button mask)."""
        if not self.ok or not self.dpy:
            return 0, 0, 0
        rx, ry = ctypes.c_int(), ctypes.c_int()
        wx, wy = ctypes.c_int(), ctypes.c_int()
        ret_root, ret_child = ctypes.c_ulong(), ctypes.c_ulong()
        mask = ctypes.c_uint()
        try:
            self.x11.XQueryPointer(ctypes.c_void_p(self.dpy), ctypes.c_ulong(self.root),
                                   ctypes.byref(ret_root), ctypes.byref(ret_child),
                                   ctypes.byref(rx), ctypes.byref(ry),
                                   ctypes.byref(wx), ctypes.byref(wy), ctypes.byref(mask))
            return int(rx.value), int(ry.value), int(mask.value)
        except Exception:
            return 0, 0, 0

    def button1_down(self) -> bool:
        return bool(self.pointer()[2] & self.BUTTON1)

    def key_down(self, name: str) -> bool:
        if not self.ok or not self.dpy:
            return False
        code = self.keycodes.get(name, 0)
        if not code:
            return False
        buf = (ctypes.c_ubyte * 32)()
        try:
            self.x11.XQueryKeymap(ctypes.c_void_p(self.dpy), buf)
        except Exception:
            return False
        return bool(buf[code // 8] & (1 << (code % 8)))

    def toplevel(self, win_id: int) -> int:
        """winfo_id() gives Tk's inner window; the window X actually maps is its parent chain."""
        if not self.ok or not self.dpy or not win_id:
            return win_id
        w = int(win_id)
        try:
            for _ in range(8):
                ret_root, parent = ctypes.c_ulong(), ctypes.c_ulong()
                n = ctypes.c_uint()
                # Xlib dereferences children_return unconditionally: passing NULL segfaults
                children = ctypes.POINTER(ctypes.c_ulong)()
                ok = self.x11.XQueryTree(ctypes.c_void_p(self.dpy), ctypes.c_ulong(w),
                                         ctypes.byref(ret_root), ctypes.byref(parent),
                                         ctypes.byref(children), ctypes.byref(n))
                if children:
                    self.x11.XFree(children)
                if not ok:
                    break
                if not parent.value or int(parent.value) == self.root:
                    break
                w = int(parent.value)
        except Exception:
            return int(win_id)
        return w

    # ---------- SHAPE ----------
    def shape(self, win_id: int, data: bytes, w: int, h: int, click_through: bool) -> bool:
        """Clip the window to `data` (1-bit mask, 1 = visible); clicks pass through gaps."""
        if not self.ok or not self.dpy or not win_id:
            return False
        win_id = self.toplevel(win_id)
        try:
            win = ctypes.c_ulong(int(win_id))
            need = ((int(w) + 7) // 8) * int(h)
            if len(data) != need:
                # The mask is built from square frames; pad it when PET_HEIGHT != PET_WIDTH,
                # otherwise XCreateBitmapFromData reads out of bounds
                data = (data + b"\x00" * need)[:need]
            pix = self.x11.XCreateBitmapFromData(ctypes.c_void_p(self.dpy), win,
                                                 ctypes.c_char_p(data), int(w), int(h))
            if not pix:
                return False
            self.xext.XShapeCombineMask(ctypes.c_void_p(self.dpy), win, self.SHAPE_BOUNDING,
                                        0, 0, ctypes.c_ulong(pix), self.SHAPE_SET)
            if click_through:
                # An empty input region makes the whole window ignore the mouse.
                self.xext.XShapeCombineRectangles(ctypes.c_void_p(self.dpy), win, self.SHAPE_INPUT,
                                                  0, 0, None, 0, self.SHAPE_SET, 0)
            else:
                self.xext.XShapeCombineMask(ctypes.c_void_p(self.dpy), win, self.SHAPE_INPUT,
                                            0, 0, ctypes.c_ulong(pix), self.SHAPE_SET)
            self.x11.XFreePixmap(ctypes.c_void_p(self.dpy), ctypes.c_ulong(pix))
            self.x11.XFlush(ctypes.c_void_p(self.dpy))
            return True
        except Exception as e:
            print(f"[WARN] X11 SHAPE failed: {e}")
            return False


_X11: Optional[X11State] = None


def x11() -> Optional[X11State]:
    """Connect lazily: pure CLI commands like --list-skins never touch X."""
    global _X11
    if not IS_LINUX:
        return None
    if _X11 is None:
        _X11 = X11State()
    return _X11 if _X11.ok else None


def setup_fonts() -> None:
    """Tk's default font often lacks CJK glyphs on Linux, turning menus into boxes."""
    if not IS_LINUX:
        return
    try:
        import tkinter.font as tkfont
        families = set(tkfont.families())
        for cand in ("Noto Sans CJK SC", "Noto Sans SC", "Source Han Sans SC",
                     "WenQuanYi Micro Hei", "WenQuanYi Zen Hei", "Droid Sans Fallback"):
            if cand in families:
                for name in ("TkDefaultFont", "TkTextFont", "TkMenuFont", "TkHeadingFont"):
                    tkfont.nametofont(name).configure(family=cand)
                log(f"[Gneko] UI font: {cand}")
                return
        log("[Gneko] no CJK font found, menus may show boxes (install fonts-noto-cjk)")
    except Exception as e:
        log(f"[WARN] font setup failed: {e}")



# ---------------------------------------------------------------- Config I/O

def save_config(config_path: Path, cfg: Dict[str, Any]) -> None:
    try:
        config_path.parent.mkdir(parents=True, exist_ok=True)
        with open(config_path, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=4, ensure_ascii=False)
    except Exception as e:
        print(f"[WARN] failed to write config: {e}")


def migrate_legacy_names() -> None:
    """Rename legacy lowercase file/folder names to the Gneko-prefixed forms."""
    pairs = [("neko_png", "Gneko_png"),
             ("gneko_config.json", "Gneko_config.json"),
             ("gneko.log", "Gneko.log")]
    for old, new in pairs:
        src, dst = APP_DIR / old, APP_DIR / new
        try:
            if src.exists() and not dst.exists():
                src.rename(dst)
        except Exception as e:
            print(f"[Gneko] failed to rename {old}: {e}")


def load_or_create_config(config_path: Path) -> Dict[str, Any]:
    config_path.parent.mkdir(parents=True, exist_ok=True)
    merged = json.loads(json.dumps(DEFAULT_CONFIG))  # deep copy
    if not config_path.exists():
        print(f"[Config] no config found, wrote a default template: {config_path}")
        save_config(config_path, merged)
        return merged
    try:
        with open(config_path, "r", encoding="utf-8-sig") as f:
            user_cfg = json.load(f)
    except Exception as e:
        print(f"[WARN] failed to read the config ({e}), using built-in defaults")
        return merged
    if not isinstance(user_cfg, dict):
        print("[WARN] config file is corrupt (not an object), using built-in defaults")
        return merged
    unknown = []
    for k, v in user_cfg.items():
        if k in merged:
            merged[k] = v
        else:
            unknown.append(k)
    if unknown:
        print(f"[Config] ignoring unknown keys: {', '.join(unknown)}")
    return merged


SKIN_CLASSIC = "classic"
SKIN_CLASSIC_ALIASES = ("classic", "default", "base", "orig", "original")

# Display names for the preset skins, used in the menu and speech bubbles
SKIN_LABELS = {
    "orange": "Orange tabby",
    "gray": "Silver",
    "pink": "Pink",
    "mint": "Mint",
    "sky": "Sky",
    "lavender": "Lavender",
    "coffee": "Coffee",
    "snow": "Snow",
    "black": "Ink",
}


def skins_root(cfg: Dict[str, Any]) -> Path:
    folder = Path(str(cfg.get("SKINS_DIR") or "skins"))
    return folder if folder.is_absolute() else (ASSET_ROOT / folder)


def available_skins(cfg: Dict[str, Any]) -> List[str]:
    """List every usable skin under the skins folder (needs at least one PNG)."""
    root = skins_root(cfg)
    if not root.exists():
        return []
    out = []
    try:
        for p in sorted(root.iterdir()):
            if p.is_dir() and next(p.glob("*.png"), None) is not None:
                out.append(p.name)
    except Exception:
        pass
    return out


def skin_label(name: str) -> str:
    return SKIN_LABELS.get(name, name)


def resolve_asset_dir(cfg: Dict[str, Any]) -> Path:
    skin = str(cfg.get("SKIN") or SKIN_CLASSIC).strip()
    if skin and skin.lower() not in SKIN_CLASSIC_ALIASES:
        d = skins_root(cfg) / skin
        if d.exists() and next(d.glob("*.png"), None) is not None:
            return d
        print(f"[WARN] skin {skin} is missing or has no sprites, falling back to classic")

    folder = Path(str(cfg.get("SPRITE_FOLDER") or "Gneko_png"))
    if folder.name in ("neko_png", "Neko_png"):
        folder = folder.with_name("Gneko_png")
    return folder if folder.is_absolute() else (ASSET_ROOT / folder)


# ---------------------------------------------------------------- Sprite bank

class SpriteBank:
    """Load, scale, key out the backdrop and cache every frame once; runtime decoding is free."""

    NAME_RE = re.compile(r"^(.*?)(\d*)$")

    def __init__(self, folder: Path, scale: int, key_color: str, cell: int = 32):
        self.folder = folder
        self.scale = max(1, int(scale))
        self.cell = cell
        self.key_rgb = tuple(int(key_color[i:i + 2], 16) for i in (1, 3, 5))
        self.walk: Dict[str, List[ImageTk.PhotoImage]] = {}
        self.togi: Dict[str, ImageTk.PhotoImage] = {}
        self.sleep: List[ImageTk.PhotoImage] = []
        self.groom: List[ImageTk.PhotoImage] = []
        self.play: List[ImageTk.PhotoImage] = []
        self.extra_idle: List[ImageTk.PhotoImage] = []
        self.special: Dict[str, ImageTk.PhotoImage] = {}
        self.masks: Dict[int, Tuple[bytes, int, int]] = {}   # PhotoImage id -> 1-bit outline (Linux SHAPE)
        self.raw: Dict[str, List[Image.Image]] = {}   # raw frames, used to build morph frames on the fly
        self.variants: Dict[tuple, List[ImageTk.PhotoImage]] = {}   # morph frame cache
        self.count = 0
        self._load()

    # ---------- internals ----------
    @staticmethod
    def _fix_white_backdrop(im: Image.Image) -> Image.Image:
        """The original mati / pet sprites have a white backdrop while the body is white too,
        so only the white connected to the edges is removed - the inner belly stays,
        otherwise the cat would be hollowed out or show a white box while idling."""
        if im.getpixel((0, 0))[3] < 250:
            return im
        rgb = im.convert("RGB")
        if rgb.getpixel((0, 0)) != (255, 255, 255):
            return im
        w, h = im.size
        marker = (255, 0, 255, 0)
        work = im.copy()
        # flood in from the four corners: only white connected to the edges is the outer backdrop
        for xy in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)):
            if work.getpixel(xy) == (255, 255, 255, 255):
                ImageDraw.floodfill(work, xy, marker, thresh=0)
        px = work.load()
        for y in range(h):
            for x in range(w):
                if px[x, y] == marker:
                    px[x, y] = (0, 0, 0, 0)
        return work

    def _prepare(self, im: Image.Image) -> ImageTk.PhotoImage:
        w = self.cell * self.scale
        im = im.resize((w, w), Image.NEAREST)
        alpha = im.getchannel("A").point(lambda v: 255 if v >= 128 else 0)
        bg = Image.new("RGBA", im.size, self.key_rgb + (255,))
        bg.paste(im, (0, 0), alpha)
        photo = ImageTk.PhotoImage(bg.convert("RGB"))
        # Keep the outline: Linux uses it to clip the whole window to the cat shape
        # (1-bit mask, 1 = visible).
        self.masks[id(photo)] = (alpha.convert("1").tobytes(), w, w)
        return photo

    def mask_of(self, photo: Optional[ImageTk.PhotoImage]) -> Optional[Tuple[bytes, int, int]]:
        return self.masks.get(id(photo)) if photo is not None else None

    def variant(self, key: str, mode: str, steps: int = 9) -> List[ImageTk.PhotoImage]:
        """Build morph frames from existing art (flip/hop/stretch/dizzy) on the fly."""
        ck = (key, mode, int(steps))
        cached = self.variants.get(ck)
        if cached is not None:
            return cached
        src = self.raw.get(key) or []
        if not src:
            self.variants[ck] = []
            return []
        base = src[0]
        # sample t in [0,1) so the first and last frame never repeat
        out: List[ImageTk.PhotoImage] = [
            self._prepare(self._morph(base, mode, i / float(steps))) for i in range(steps)]
        self.variants[ck] = out
        return out

    @staticmethod
    def _morph(base: Image.Image, mode: str, t: float) -> Image.Image:
        """Morph one frame. Canvas size stays the same; feet stay on the ground."""
        w, h = base.size
        if mode == "flip":
            # rotating pixel art a full turn just smears it; squash, flip over, spring back instead.
            # every step is a plain pixel-exact resize/flip of the source, so the outline stays sharp.
            phase = min(0.999, max(0.0, t)) * 2.0 * math.pi
            flat = abs(math.cos(phase))                     # 1 -> 0 -> 1
            body = base.transpose(Image.FLIP_TOP_BOTTOM) if t >= 0.5 else base
            nh = max(2, int(round(h * flat)))
            shrunk = body.resize((w, nh), Image.NEAREST)
            canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            canvas.paste(shrunk, (0, (h - nh) // 2), shrunk)
            return canvas
        if mode == "purr":
            # being petted: a small side-to-side rub, rotation only so the pixels stay crisp
            return base.rotate(math.sin(t * math.tau) * 5.0, resample=Image.NEAREST,
                               expand=False)
        if mode == "dizzy":
            return base.rotate(math.sin(t * math.tau) * 18.0, resample=Image.NEAREST, expand=False)
        if mode == "stretch":
            s = math.sin(t * math.pi)
            nw, nh = int(round(w * (1.0 + 0.34 * s))), int(round(h * (1.0 - 0.24 * s)))
        elif mode == "jump":
            s = math.sin(t * math.pi)
            nw, nh = int(round(w * (1.0 + 0.16 * s))), int(round(h * (1.0 - 0.18 * s)))
        else:
            return base
        nw, nh = max(1, min(w, nw)), max(1, min(h, nh))
        canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        shrunk = base.resize((nw, nh), Image.NEAREST)
        canvas.paste(shrunk, ((w - nw) // 2, h - nh), shrunk)
        return canvas

    def _load(self) -> None:
        if not self.folder.exists():
            print(f"[WARN] sprite folder not found: {self.folder}")
            return
        files = sorted(self.folder.glob("*.png"))
        raw: Dict[str, List[Tuple[int, Image.Image]]] = {}
        for png in files:
            name = png.stem.lower().strip()
            base, idx = self.NAME_RE.match(name).groups()
            try:
                im = Image.open(png).convert("RGBA")
            except Exception as e:
                print(f"[WARN] failed to load sprite {png.name}: {e}")
                continue
            im = self._fix_white_backdrop(im)
            raw.setdefault(base, []).append((int(idx or 0), im))
        for key in raw:
            raw[key].sort(key=lambda t: t[0])

        self.raw = {k: [im for _, im in v] for k, v in raw.items()}
        for base, items in raw.items():
            if base in ("text", "no", "mouse"):
                continue          # icons from the cursor pack, not cat animation frames
            frames = [self._prepare(im) for _, im in items]
            if not frames:
                continue
            if base == "awake":
                self.special["awake"] = frames[0]
            elif base == "pet":
                self.special["pet"] = frames[0]          # merge pet / pet-copy into one
            elif base.startswith("mati"):
                self.special.setdefault("mati", frames[0])
                if len(frames) > 1:
                    self.extra_idle.extend(frames[1:])
            elif base.startswith("kaki"):
                self.groom.extend(frames)
            elif base.startswith("sleep"):
                self.sleep.extend(frames)
            elif base.startswith("jare"):
                self.play.extend(frames)
            elif base.endswith("togi"):
                short = base[:-4]
                d = {"u": "up", "d": "down", "l": "left", "r": "right"}.get(short)
                if d:
                    self.togi[d] = frames[0]
            elif base in DIR8:
                self.walk[base] = frames
            self.count += len(frames)

    def walk_frames(self, direction: str) -> List[ImageTk.PhotoImage]:
        for cand in DIR_FALLBACK.get(direction, [direction]):
            if cand in self.walk:
                return self.walk[cand]
        if "right" in self.walk:
            return self.walk["right"]
        return next(iter(self.walk.values()), [])

    def togi_frame(self, direction: str) -> Optional[ImageTk.PhotoImage]:
        for cand in DIR_FALLBACK.get(direction, [direction]):
            if cand in self.togi:
                return self.togi[cand]
        if self.togi:
            return next(iter(self.togi.values()))
        return None


# ---------------------------------------------------------------- Multi-cat networking

class MultiCatNet:
    """Broadcast positions over LAN UDP; two running cats chase each other."""

    PEER_TTL = 2.5  # seconds: no broadcast this long means that cat is gone

    def __init__(self, port: int):
        self.port = port
        self.running = False
        self.peers: Dict[int, Tuple[float, float, float]] = {}
        self.my_id = random.getrandbits(31)
        self.sock: Optional[socket.socket] = None
        self._last_send = 0.0
        self._lock = threading.Lock()
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.bind(("0.0.0.0", self.port))
            s.settimeout(0.25)
            self.sock = s
            self.running = True
            threading.Thread(target=self._recv_loop, daemon=True,
                             name="GnekoMultiCatRecv").start()
        except Exception as e:
            print(f"[WARN][MultiCat] network init failed ({e}), multi-cat disabled")

    def _recv_loop(self) -> None:
        while self.running and self.sock is not None:
            try:
                data, _ = self.sock.recvfrom(1024)
                msg = json.loads(data.decode("utf-8"))
                pid = int(msg["id"])
                if pid == self.my_id:
                    continue
                with self._lock:
                    self.peers[pid] = (float(msg["x"]), float(msg["y"]), time.monotonic())
            except socket.timeout:
                continue
            except Exception:
                continue

    def send(self, x: float, y: float) -> None:
        if not self.running or self.sock is None:
            return
        now = time.monotonic()
        if now - self._last_send < 0.1:
            return
        self._last_send = now
        try:
            payload = json.dumps({"id": self.my_id, "x": round(x, 1),
                                  "y": round(y, 1)}).encode("utf-8")
            self.sock.sendto(payload, ("127.255.255.255", self.port))
        except Exception:
            pass

    def peers_list(self) -> List[Tuple[float, float]]:
        now = time.monotonic()
        with self._lock:
            # drop vanished cats, otherwise the cat keeps dodging a shadow that is not there
            dead = [pid for pid, v in self.peers.items() if now - v[2] > self.PEER_TTL]
            for pid in dead:
                self.peers.pop(pid, None)
            return [(v[0], v[1]) for v in self.peers.values()]

    def close(self) -> None:
        self.running = False
        if self.sock:
            try:
                self.sock.close()
            except Exception:
                pass
            self.sock = None
        with self._lock:
            self.peers.clear()


# ---------------------------------------------------------------- Speech bubble

class Bubble:
    """A small bubble that occasionally pops a line above the cat."""

    def __init__(self, root: tk.Tk, cfg: Dict[str, Any]):
        self.cfg = cfg
        self.win = tk.Toplevel(root)
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        self.win.configure(bg="#2b2b2b")
        self.label = tk.Label(
            self.win, text="", bg="#fffbe6", fg="#333333",
            font=("Microsoft YaHei UI", 9), padx=8, pady=3,
            justify="center", bd=0,
        )
        self.label.pack(padx=1, pady=1)
        self.win.withdraw()
        self._hide_at = 0.0
        self.visible = False

    def show(self, text: str, pet_x: int, pet_y: int, pet_size: int) -> None:
        if not self.cfg.get("BUBBLE_ENABLE", True) or not text:
            return
        self.label.config(text=text)
        self.win.update_idletasks()
        bw = max(self.win.winfo_reqwidth(), 40)
        bh = self.win.winfo_reqheight()
        vx, vy, vw, vh = virtual_screen()
        bx = int(pet_x + pet_size / 2 - bw / 2)
        by = int(pet_y - bh - 4)
        bx = max(vx + 4, min(bx, vx + vw - bw - 4))
        if by < vy + 4:
            by = int(pet_y + pet_size + 4)
        self.win.geometry(f"+{bx}+{by}")
        self.win.deiconify()
        self.win.lift()
        self.visible = True
        self._hide_at = time.monotonic() + max(0.4, self.cfg.get("BUBBLE_DURATION", 1700) / 1000.0)

    def tick(self) -> None:
        if self.visible and time.monotonic() >= self._hide_at:
            self.win.withdraw()
            self.visible = False

    def move_with(self, pet_x: int, pet_y: int, pet_size: int) -> None:
        if not self.visible:
            return
        bw = self.win.winfo_width()
        bh = self.win.winfo_height()
        self.win.geometry(f"+{int(pet_x + pet_size / 2 - bw / 2)}+{int(pet_y - bh - 4)}")

    def destroy(self) -> None:
        try:
            self.win.destroy()
        except Exception:
            pass


# ---------------------------------------------------------------- laser pointer

class LaserDot:
    """A laser pointer dot: the red dot follows the mouse, wobbles when the cat bats it
    and bounces off the screen edges."""

    def __init__(self, root: tk.Tk, cfg: Dict[str, Any]):
        self.cfg = cfg
        self.key = str(cfg.get("KEY_COLOR", "#ff00ff"))
        self.size = int(cfg.get("LASER_DOT_SIZE", 18))
        self.off = int(cfg.get("LASER_OFFSET", 12))
        self.win = tk.Toplevel(root)
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        try:
            self.win.attributes("-toolwindow", True)      # Windows: keep it out of the taskbar
        except Exception:
            pass
        if not IS_LINUX:
            try:
                self.win.attributes("-transparentcolor", self.key)
            except Exception:
                pass
        self.win.configure(bg=self.key)
        self.canvas = tk.Canvas(self.win, width=self.size, height=self.size,
                                bg=self.key, highlightthickness=0, bd=0)
        self.canvas.pack()
        self._draw()
        self.win.withdraw()

        self.active = False
        self.x = 0.0
        self.y = 0.0
        self.vx = 0.0
        self.vy = 0.0
        self.life = 0.0
        self.catches = 0

    # ---------------- Looks ----------------
    def _draw(self) -> None:
        s = self.size
        pad = max(1, s // 9)
        self.canvas.create_oval(0, 0, s - 1, s - 1, fill="#c1121f", outline="")
        self.canvas.create_oval(pad, pad, s - 1 - pad, s - 1 - pad, fill="#ff2d2d", outline="")
        mid = pad + max(1, s // 8)
        self.canvas.create_oval(mid, mid, s - 1 - mid, s - 1 - mid, fill="#ffd6d6", outline="")

    def _circle_mask(self) -> bytes:
        n = self.size
        radius = n / 2.0 - 0.5
        rows = []
        for y in range(n):
            row = bytearray((n + 7) // 8)
            for x in range(n):
                dx, dy = x + 0.5 - n / 2.0, y + 0.5 - n / 2.0
                if dx * dx + dy * dy <= radius * radius:
                    row[x >> 3] |= 0x80 >> (x & 7)
            rows.append(bytes(row))
        return b"".join(rows)

    def _apply_shape(self) -> None:
        if not IS_LINUX:
            return
        s = x11()
        if s is None:
            return
        try:
            s.shape(int(self.win.winfo_id()), self._circle_mask(),
                    self.size, self.size, True)
        except Exception:
            pass

    # ---------------- Motion ----------------
    @property
    def speed(self) -> float:
        return math.hypot(self.vx, self.vy)

    def centre(self) -> Tuple[int, int]:
        return (int(self.x + self.size / 2.0), int(self.y + self.size / 2.0))

    def _place(self) -> None:
        try:
            self.win.geometry(f"+{int(round(self.x))}+{int(round(self.y))}")
        except Exception:
            pass

    def start(self, px: float, py: float) -> None:
        vx0, vy0, vw, vh = virtual_screen()
        self.size = int(self.cfg.get("LASER_DOT_SIZE", 18))
        self.off = int(self.cfg.get("LASER_OFFSET", 12))
        self.x = max(float(vx0), min(px + self.off - self.size / 2.0,
                                    float(vx0 + vw - self.size)))
        self.y = max(float(vy0), min(py + self.off - self.size / 2.0,
                                    float(vy0 + vh - self.size)))
        self.vx = 0.0
        self.vy = 0.0
        self.life = float(self.cfg.get("LASER_LIFETIME_SEC", 20.0))
        self.catches = 0
        self.active = True
        self.win.deiconify()
        self.win.lift()
        self.win.update_idletasks()
        self._place()
        self._apply_shape()
        # the dot must not steal clicks: make the whole window click-through and always on top
        if IS_WIN:
            try:
                u = ctypes.windll.user32
                hwnd = int(u.GetParent(self.win.winfo_id())) or int(self.win.winfo_id())
                GWL_EXSTYLE = -20
                ex = u.GetWindowLongW(hwnd, GWL_EXSTYLE)
                u.SetWindowLongW(hwnd, GWL_EXSTYLE, ex | 0x00000020 | 0x00000008)
                u.SetWindowPos(hwnd, -1, 0, 0, 0, 0, 0x0010 | 0x0002)
            except Exception:
                pass

    def _target(self, cx: float, cy: float) -> Tuple[float, float]:
        """Where the dot wants to be: slightly below-right of the cursor so the arrow
        does not cover it."""
        return (cx + self.off - self.size / 2.0, cy + self.off - self.size / 2.0)

    def update(self, dt_ms: float, bounds: Tuple[int, int, int, int],
               cursor: Optional[Tuple[float, float]] = None) -> bool:
        """Follow the mouse: a spring pulls the dot over, with a bit of inertia, so it
        feels like a real pen in your hand."""
        if not self.active:
            return False
        if cursor is None:
            cursor = get_cursor_pos()
        dt_s = min(0.05, max(0.0, float(dt_ms)) / 1000.0)
        self.life -= dt_s
        x0, y0, x1, y1 = bounds
        tx, ty = self._target(float(cursor[0]), float(cursor[1]))
        # under-damped spring: tracks tightly, yet overshoots a little like a real light dot
        stiff = 130.0
        damp = 15.0
        self.vx += ((tx - self.x) * stiff - self.vx * damp) * dt_s
        self.vy += ((ty - self.y) * stiff - self.vy * damp) * dt_s
        cap = float(self.cfg.get("LASER_FOLLOW_SPEED", 1600.0))
        sp = math.hypot(self.vx, self.vy)
        if sp > cap:
            self.vx *= cap / sp
            self.vy *= cap / sp
        self.x += self.vx * dt_s
        self.y += self.vy * dt_s
        # bounce off the screen / work-area edge
        if self.x <= x0:
            self.x = float(x0)
            self.vx = abs(self.vx) * 0.55
        elif self.x >= x1 - self.size:
            self.x = float(x1 - self.size)
            self.vx = -abs(self.vx) * 0.55
        if self.y <= y0:
            self.y = float(y0)
            self.vy = abs(self.vy) * 0.55
        elif self.y >= y1 - self.size:
            self.y = float(y1 - self.size)
            self.vy = -abs(self.vy) * 0.55
        self._place()
        if self.life <= 0:
            self.stop()
            return False
        return True

    def knock(self, from_x: float, from_y: float) -> None:
        """The cat batted it: the dot gets knocked away, then the mouse pulls it back."""
        dx, dy = self.centre()[0] - from_x, self.centre()[1] - from_y
        ln = math.hypot(dx, dy)
        if ln < 0.001:
            dx, dy = random.choice([(1, 0), (-1, 0), (0, 1), (0, -1)])
            ln = 1.0
        kick = 900.0
        self.vx += dx / ln * kick
        self.vy += dy / ln * kick
        self.win.lift()

    def stop(self) -> None:
        self.active = False
        try:
            self.win.withdraw()
        except Exception:
            pass

    def destroy(self) -> None:
        try:
            self.win.destroy()
        except Exception:
            pass


# ---------------------------------------------------------------- Fish snack

class Snack:
    """A little dried fish dropped on the desktop; the cat walks over and eats it."""

    W, H = 32, 20

    def __init__(self, root: tk.Tk, cfg: Dict[str, Any]):
        self.cfg = cfg
        self.key = str(cfg.get("KEY_COLOR", "#ff00ff"))
        self.win = tk.Toplevel(root)
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        try:
            self.win.attributes("-toolwindow", True)
        except Exception:
            pass
        if not IS_LINUX:
            try:
                self.win.attributes("-transparentcolor", self.key)
            except Exception:
                pass
        self.win.configure(bg=self.key)
        self.canvas = tk.Canvas(self.win, width=self.W, height=self.H,
                                bg=self.key, highlightthickness=0, bd=0)
        self.canvas.pack()
        self._draw()
        self.win.withdraw()

        self.active = False
        self.x = 0.0
        self.y = 0.0
        self.life = 0.0

    # ---------------- Looks ----------------
    def _draw(self) -> None:
        w, h = self.W, self.H
        # tail
        self.canvas.create_polygon(0, h * 0.5, 8, h * 0.16, 8, h * 0.84,
                                   fill="#e8942e", outline="#a8620f")
        # body
        self.canvas.create_oval(6, 2, w - 2, h - 3, fill="#ffb84d", outline="#b26a12")
        # lateral line
        self.canvas.create_line(w * 0.42, h * 0.28, w * 0.42, h * 0.72, fill="#e8942e")
        # eye
        self.canvas.create_oval(w - 13, h * 0.42, w - 9, h * 0.42 + 4,
                                fill="#3a2410", outline="")

    def _mask(self) -> Optional[bytes]:
        """Linux outline mask: the very same fish as above (flat colours, no AA)."""
        try:
            img = Image.new("L", (self.W, self.H), 0)
            d = ImageDraw.Draw(img)
            w, h = self.W, self.H
            d.polygon([(0, h * 0.5), (8, h * 0.16), (8, h * 0.84)], fill=255)
            d.ellipse([6, 2, w - 2, h - 3], fill=255)
            return img.convert("1").tobytes()
        except Exception:
            return None

    def _apply_shape(self) -> None:
        if not IS_LINUX:
            return
        s = x11()
        m = self._mask()
        if s is None or m is None:
            return
        try:
            s.shape(int(self.win.winfo_id()), m, self.W, self.H, True)
        except Exception:
            pass

    # ---------------- Motion ----------------
    def centre(self) -> Tuple[int, int]:
        return (int(self.x + self.W / 2.0), int(self.y + self.H / 2.0))

    def _place(self) -> None:
        try:
            self.win.geometry(f"+{int(round(self.x))}+{int(round(self.y))}")
        except Exception:
            pass

    def start(self, px: float, py: float) -> None:
        vx0, vy0, vw, vh = virtual_screen()
        self.x = max(float(vx0), min(px - self.W / 2.0, float(vx0 + vw - self.W)))
        self.y = max(float(vy0), min(py + 16.0 - self.H / 2.0, float(vy0 + vh - self.H)))
        self.life = float(self.cfg.get("FEED_LIFETIME_SEC", 30.0))
        self.active = True
        self.win.deiconify()
        self.win.lift()
        self.win.update_idletasks()
        self._place()
        self._apply_shape()
        if IS_WIN:
            try:
                u = ctypes.windll.user32
                hwnd = int(u.GetParent(self.win.winfo_id())) or int(self.win.winfo_id())
                GWL_EXSTYLE = -20
                ex = u.GetWindowLongW(hwnd, GWL_EXSTYLE)
                u.SetWindowLongW(hwnd, GWL_EXSTYLE, ex | 0x00000020 | 0x00000008)
                u.SetWindowPos(hwnd, -1, 0, 0, 0, 0, 0x0010 | 0x0002)
            except Exception:
                pass

    def update(self, dt_ms: float, bounds: Tuple[int, int, int, int]) -> bool:
        if not self.active:
            return False
        self.life -= max(0.0, float(dt_ms)) / 1000.0
        x0, y0, x1, y1 = bounds
        self.x = max(float(x0), min(self.x, float(x1 - self.W)))
        self.y = max(float(y0), min(self.y, float(y1 - self.H)))
        self._place()
        if self.life <= 0:
            self.stop()
            return False
        return True

    def stop(self) -> None:
        self.active = False
        try:
            self.win.withdraw()
        except Exception:
            pass

    def destroy(self) -> None:
        try:
            self.win.destroy()
        except Exception:
            pass


class Trinket(Snack):
    """A little bead the cat fetches back once intimacy is high enough."""

    W, H = 16, 16

    def _draw(self) -> None:
        w = h = 16
        self.canvas.create_oval(2, 2, w - 2, h - 2, fill="#4aa3ff", outline="#1f5f9e")
        self.canvas.create_oval(5, 4, 8, 7, fill="#cfe8ff", outline="")

    def _mask(self) -> Optional[bytes]:
        try:
            img = Image.new("L", (self.W, self.H), 0)
            ImageDraw.Draw(img).ellipse([2, 2, self.W - 2, self.H - 2], fill=255)
            return img.convert("1").tobytes()
        except Exception:
            return None


# ---------------------------------------------------------------- idle and autostart

def get_idle_seconds() -> Optional[float]:
    """Seconds since the last keyboard/mouse input; None when unavailable (non-Windows)."""
    if not IS_WIN:
        return None
    try:
        class LASTINPUTINFO(ctypes.Structure):
            _fields_ = [("cbSize", wt.UINT), ("dwTime", wt.DWORD)]

        info = LASTINPUTINFO()
        info.cbSize = ctypes.sizeof(LASTINPUTINFO)
        if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
            return None
        now = ctypes.windll.kernel32.GetTickCount()
        # both counters are 32-bit and wrap around; use the unsigned difference
        return ((now - info.dwTime) & 0xFFFFFFFF) / 1000.0
    except Exception:
        return None


AUTOSTART_NAME = "Gneko"
AUTOSTART_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def autostart_supported() -> bool:
    return IS_WIN


def _autostart_command() -> str:
    """Command used at login: the exe once frozen, pythonw + script when run from source."""
    exe = Path(sys.executable)
    if getattr(sys, "frozen", False):
        return f'"{exe}"'
    runner = exe.with_name("pythonw.exe")
    if not runner.exists():
        runner = exe
    return f'"{runner}" "{Path(__file__).resolve()}"'


def autostart_enabled() -> bool:
    if not IS_WIN:
        return False
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, AUTOSTART_KEY) as key:
            value, _ = winreg.QueryValueEx(key, AUTOSTART_NAME)
        return bool(str(value).strip())
    except Exception:
        return False


def set_autostart(on: bool) -> bool:
    """Create/remove the HKCU Run value; per-user only, no admin needed."""
    if not IS_WIN:
        return False
    try:
        import winreg
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, AUTOSTART_KEY, 0,
                                winreg.KEY_SET_VALUE) as key:
            if on:
                winreg.SetValueEx(key, AUTOSTART_NAME, 0, winreg.REG_SZ,
                                  _autostart_command())
            else:
                try:
                    winreg.DeleteValue(key, AUTOSTART_NAME)
                except FileNotFoundError:
                    pass
        return True
    except Exception as e:
        log(f"[WARN] failed to change autostart: {e}")
        return False


def foreground_hwnd() -> int:
    """Handle of the current foreground window (Windows only), 0 if unavailable."""
    if not IS_WIN:
        return 0
    try:
        return int(ctypes.windll.user32.GetForegroundWindow() or 0)
    except Exception:
        return 0


def window_rect(hwnd: int) -> Optional[Tuple[int, int, int, int]]:
    """Screen rectangle of a window; None when it is gone, minimised or hidden."""
    if not IS_WIN or not hwnd:
        return None
    try:
        from ctypes import wintypes
        u = ctypes.windll.user32
        if not u.IsWindow(hwnd) or u.IsIconic(hwnd) or not u.IsWindowVisible(hwnd):
            return None
        rect = wintypes.RECT()
        if not u.GetWindowRect(hwnd, ctypes.byref(rect)):
            return None
        return (int(rect.left), int(rect.top), int(rect.right), int(rect.bottom))
    except Exception:
        return None


def foreground_window_rect(exclude_hwnd: int = 0) -> Optional[Tuple[int, int, int, int]]:
    """Screen rect of the foreground window (Windows only), used to watch you work."""
    if not IS_WIN:
        return None
    try:
        from ctypes import wintypes
        u = ctypes.windll.user32
        hwnd = int(u.GetForegroundWindow() or 0)
        if not hwnd or hwnd == int(exclude_hwnd or 0):
            return None
        rect = wintypes.RECT()
        if not u.GetWindowRect(hwnd, ctypes.byref(rect)):
            return None
        if rect.right - rect.left < 220 or rect.bottom - rect.top < 140:
            return None
        return (int(rect.left), int(rect.top), int(rect.right), int(rect.bottom))
    except Exception:
        return None


# ---------------------------------------------------------------- Plugins

def plugins_root(cfg: Dict[str, Any]) -> Path:
    p = Path(str(cfg.get("PLUGIN_DIR") or "plugins"))
    if not p.is_absolute():
        p = APP_DIR / p
    return p


class PetAPI:
    """The only surface a plugin gets: read state freely, change behaviour only through here.

    The pet object itself is deliberately not handed out - plugins cannot reach
    rendering, windows or the save format.
    """

    def __init__(self, pet: "GnekoPet", settings_path: Optional[Path] = None):
        self._pet = pet
        self._settings_path = Path(settings_path) if settings_path else None
        self._settings: Optional[Dict[str, Any]] = None

    # ---------------- read-only state ----------------
    @property
    def lang(self) -> str:
        return UI_LANG

    @property
    def state(self) -> str:
        return self._pet.state

    @property
    def idle_sub_state(self) -> str:
        return self._pet.idle_sub_state

    @property
    def pos(self) -> Tuple[float, float]:
        return (self._pet.x, self._pet.y)

    @property
    def size(self) -> Tuple[int, int]:
        return (self._pet.pet_w, self._pet.pet_h)

    @property
    def scale(self) -> int:
        return int(self._pet.scale)

    @property
    def hunger(self) -> float:
        return float(self._pet.hunger)

    @property
    def intimacy(self) -> float:
        return float(self._pet.intimacy)

    @property
    def energy(self) -> float:
        return float(self._pet.energy)

    @property
    def counters(self) -> Dict[str, int]:
        p = self._pet
        return {"catch": p.catch_count, "pet": p.pet_count, "feed": p.feed_count}

    @property
    def chasing(self) -> bool:
        return bool(self._pet.is_chase_mode)

    @property
    def laser_on(self) -> bool:
        return bool(self._pet.laser.active)

    @property
    def snack_on(self) -> bool:
        return bool(self._pet.snack.active)

    @property
    def cursor(self) -> Tuple[int, int]:
        return get_cursor_pos()

    @property
    def bounds(self) -> Tuple[int, int, int, int]:
        return self._pet.bounds

    @property
    def uptime(self) -> float:
        """Milliseconds since the app started."""
        return (time.monotonic() - self._pet._t0) * 1000.0

    @property
    def idle(self) -> float:
        """Seconds since the user last touched the keyboard or mouse (0 if unknown)."""
        return float(getattr(self._pet, "_idle_sec", 0.0))

    def config(self, key: str, default: Any = None) -> Any:
        """Peek at the main config read-only; do not touch pet.cfg directly."""
        return self._pet.cfg.get(key, default)

    def log(self, msg: str) -> None:
        log(f"[plugin] {msg}")

    # ---------------- plugin's own storage ----------------
    @property
    def settings(self) -> Dict[str, Any]:
        """settings.json inside the plugin folder ({} if absent); call save_settings() after editing."""
        if self._settings is None:
            data: Dict[str, Any] = {}
            try:
                if self._settings_path and self._settings_path.is_file():
                    raw = json.loads(self._settings_path.read_text(encoding="utf-8"))
                    if isinstance(raw, dict):
                        data = raw
            except Exception:
                log_exception("plugin-settings")
            self._settings = data
        return self._settings

    def save_settings(self) -> bool:
        try:
            if not self._settings_path:
                return False
            self._settings_path.parent.mkdir(parents=True, exist_ok=True)
            self._settings_path.write_text(
                json.dumps(self.settings, ensure_ascii=False, indent=2), encoding="utf-8")
            return True
        except Exception:
            log_exception("plugin-settings-save")
            return False

    # ---------------- allowed actions ----------------
    def say(self, text: str) -> None:
        self._pet.say(str(text))

    def jump_to(self, x: float, y: float) -> None:
        """Walk there - only a target point, never a teleport or a window move."""
        self._pet.target_x = float(x)
        self._pet.target_y = float(y)
        if self._pet.state in (STATE_IDLE, STATE_SLEEP, STATE_PET,
                               STATE_SCRATCH, STATE_GROOM):
            self._pet.state = STATE_WALK
            self._pet.idle_sub_state = IDLE_SUB_LOOK

    def do_action(self, name: str) -> bool:
        """flip / jump / stretch / spin; returns whether it happened."""
        table = {
            "flip": self._pet.trigger_flip,
            "jump": self._pet.trigger_jump,
            "stretch": self._pet.trigger_stretch,
            "spin": self._pet.trigger_spin_action,
        }
        fn = table.get(str(name))
        if not fn:
            return False
        fn()
        return True

    def go_sleep(self) -> None:
        self._pet.go_sleep()

    def wake_up(self) -> None:
        self._pet.wake_up()

    def feed_at(self, x: Optional[float] = None, y: Optional[float] = None) -> bool:
        """Drop a fish at the given place (cursor by default)."""
        if float(self._pet.hunger) >= float(self._pet.cfg.get("FEED_FULL_LINE", 95.0)):
            return False
        mx, my = get_cursor_pos() if x is None or y is None else (x, y)
        self._pet.snack.start(float(mx), float(my))
        self._pet.seeking_food = True
        self._pet.state = STATE_WALK
        return True

    def add_intimacy(self, amount: float) -> None:
        self._pet._gain_intimacy(float(amount), quiet=True)


class Plugin:
    def __init__(self, name: str, path: Path, meta: Dict[str, Any], module) -> None:
        self.name = name
        self.path = path
        self.meta = meta
        self.module = module
        self.api: Optional[PetAPI] = None
        self.errors = 0
        self.disabled = False
        self.off = False
        self.reason = ""

    def label(self) -> str:
        return str(self.meta.get("title") or self.name)

    def on(self) -> bool:
        return not self.disabled and not self.off


class PluginHost:
    """Scan plugins/, load them, call hooks; count failures and auto-disable on repeats."""

    def __init__(self, pet: "GnekoPet"):
        self.pet = pet
        self.cfg = pet.cfg
        self.items: List[Plugin] = []
        self.root = plugins_root(self.cfg)
        self.enabled = bool(self.cfg.get("PLUGINS_ENABLE", True))
        self._busy = False          # emit inside emit would loop forever; block it here
        self._seed_builtin()
        if self.enabled:
            self.load_all()

    # ---------------- loading ----------------
    def _seed_builtin(self) -> None:
        """A packaged build keeps the sample plugins in ASSET_ROOT; copy once to a writable dir."""
        try:
            src = ASSET_ROOT / "plugins"
            if src.is_dir() and not self.root.exists():
                shutil.copytree(src, self.root)
                log(f"[Gneko] plugin folder created: {self.root}")
        except Exception:
            log_exception("plugin-seed")

    def load_all(self) -> None:
        self.items.clear()
        if not self.root.is_dir():
            try:
                self.root.mkdir(parents=True, exist_ok=True)
            except Exception:
                return
        off_list = [str(x) for x in (self.cfg.get("PLUGINS_DISABLED") or [])]
        for d in sorted(self.root.iterdir()):
            if not d.is_dir():
                continue
            plug = self._load_one(d)
            if plug is None:
                continue
            if plug.name in off_list:
                plug.off = True
            self.items.append(plug)
        log(f"[Gneko] plugins {len([p for p in self.items if p.on()])}/{len(self.items)} enabled")

    def _load_one(self, d: Path) -> Optional[Plugin]:
        meta_path = d / "plugin.json"
        py_path = d / "plugin.py"
        if not (meta_path.is_file() and py_path.is_file()):
            return None
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            if not isinstance(meta, dict):
                raise ValueError("plugin.json must be an object")
        except Exception:
            log(f"[Gneko] bad plugin metadata, skipped: {d.name}")
            log_exception("plugin-meta")
            return None
        name = str(meta.get("name") or d.name)
        try:
            spec = importlib.util.spec_from_file_location(f"gneko_plugin_{name}", py_path)
            if spec is None or spec.loader is None:
                return None
            module = importlib.util.module_from_spec(spec)
            sys.modules[spec.name] = module
            spec.loader.exec_module(module)
        except Exception:
            log(f"[Gneko] plugin failed to load, skipped: {name}")
            log_exception(f"plugin-load {name}")
            return None
        plug = Plugin(name, d, meta, module)
        plug.api = PetAPI(self.pet, plug.path / "settings.json")
        self._call(plug, "on_load")
        if plug.disabled:
            log(f"[Gneko] plugin {name} failed on load, disabled")
        return plug

    # ---------------- dispatch ----------------
    def _call(self, plug: Plugin, hook: str, *args) -> None:
        if not self.enabled or not plug.on():
            return
        fn = getattr(plug.module, hook, None)
        if not callable(fn):
            return
        try:
            fn(plug.api, *args)
            plug.errors = 0
        except Exception:
            plug.errors += 1
            log_exception(f"plugin {plug.name}.{hook}")
            if plug.errors >= int(self.cfg.get("PLUGIN_FAIL_LIMIT", 5)):
                plug.disabled = True
                plug.reason = hook
                log(f"[Gneko] plugin {plug.name} failed {plug.errors} times, disabled")
                try:
                    self.pet.say("a plugin gave up")
                except Exception:
                    pass

    def tick(self, dt_ms: float) -> None:
        for plug in list(self.items):
            self._call(plug, "on_tick", float(dt_ms))

    def emit(self, event: str, **payload: Any) -> None:
        if not self.enabled or self._busy:
            return
        self._busy = True
        try:
            for plug in list(self.items):
                self._call(plug, "on_event", str(event), payload)
        finally:
            self._busy = False

    # ---------------- menu ----------------
    def menu_items(self) -> List[tuple]:
        rows: List[tuple] = []
        for plug in self.items:
            fn = getattr(plug.module, "menu_items", None)
            if not callable(fn) or not plug.on():
                continue
            try:
                items = fn(plug.api) or []
            except Exception:
                log_exception(f"plugin {plug.name}.menu_items")
                continue
            for it in items:
                try:
                    label, cb = it[0], it[1]
                except Exception:
                    continue
                if callable(cb):
                    rows.append((str(label), cb))
        return rows

    def toggle(self, plug: Plugin) -> None:
        plug.off = not plug.off
        if plug.off:
            plug.disabled = False
        off_list = [str(x) for x in (self.cfg.get("PLUGINS_DISABLED") or [])]
        if plug.off:
            if plug.name not in off_list:
                off_list.append(plug.name)
        else:
            off_list = [x for x in off_list if x != plug.name]
        self.cfg["PLUGINS_DISABLED"] = off_list
        try:
            save_config(self.pet.config_path, self.cfg)
        except Exception:
            pass
        self.pet.say(self.pet_text(plug.on()))

    @staticmethod
    def pet_text(on: bool) -> str:
        return "plugin on" if on else "plugin off"


# ---------------------------------------------------------------- Mouse cursor

class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG),
                ("biPlanes", wt.WORD), ("biBitCount", wt.WORD), ("biCompression", wt.DWORD),
                ("biSizeImage", wt.DWORD), ("biXPelsPerMeter", wt.LONG),
                ("biYPelsPerMeter", wt.LONG), ("biClrUsed", wt.DWORD),
                ("biClrImportant", wt.DWORD)]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", wt.DWORD * 3)]


class ICONINFO(ctypes.Structure):
    _fields_ = [("fIcon", wt.BOOL), ("xHotspot", wt.DWORD), ("yHotspot", wt.DWORD),
                ("hbmMask", wt.HBITMAP), ("hbmColor", wt.HBITMAP)]


class MouseCursor:
    """While being chased, swap the system cursor for oneko's little mouse icon."""

    HOTSPOT = (8, 7)  # x_hot / y_hot from oneko's mouse_cursor
    IDC_ARROW = 32512
    SPI_SETCURSORS = 0x0057

    def __init__(self, png_path: Path, scale: int = 2):
        self.path = Path(png_path)
        self.scale = max(1, int(scale))
        self.hcursor = 0
        self.active = False
        self.ok = self._build()
        if self.ok:
            atexit.register(MouseCursor.restore_system)

    # ---- build the HCURSOR ----
    def _build(self) -> bool:
        if not IS_WIN or not self.path.exists():
            return False
        try:
            u = ctypes.windll.user32
            g = ctypes.windll.gdi32
            g.CreateDIBSection.restype = wt.HBITMAP
            g.CreateDIBSection.argtypes = [wt.HDC, ctypes.POINTER(BITMAPINFO), wt.DWORD,
                                           ctypes.POINTER(ctypes.c_void_p), wt.HANDLE,
                                           wt.DWORD]
            g.DeleteObject.argtypes = [wt.HANDLE]
            g.CreateBitmap.restype = wt.HBITMAP
            u.GetDC.restype = wt.HDC
            u.ReleaseDC.argtypes = [wt.HWND, wt.HDC]
            u.CreateIconIndirect.restype = wt.HANDLE
            u.CreateIconIndirect.argtypes = [ctypes.POINTER(ICONINFO)]

            im = Image.open(self.path).convert("RGBA")
            im = im.resize((im.width * self.scale, im.height * self.scale), Image.NEAREST)
            w, h = im.size
            bgra = im.tobytes("raw", "BGRA")
            alpha = im.getchannel("A").tobytes()

            hdr = BITMAPINFOHEADER()
            hdr.biSize = ctypes.sizeof(BITMAPINFOHEADER)
            hdr.biWidth = w
            hdr.biHeight = -h        # top-down DIB
            hdr.biPlanes = 1
            hdr.biBitCount = 32
            hdr.biCompression = 0    # BI_RGB
            bmi = BITMAPINFO()
            bmi.bmiHeader = hdr

            bits = ctypes.c_void_p()
            hdc = u.GetDC(0)
            hbm_color = g.CreateDIBSection(hdc, ctypes.byref(bmi), 0,
                                           ctypes.byref(bits), None, 0)
            if not hbm_color:
                raise RuntimeError("CreateDIBSection failed")
            ctypes.memmove(bits, bgra, len(bgra))

            # 1bpp mask: 1 where transparent, rows padded to 4 bytes, bottom-up
            stride = ((w + 31) // 32) * 4
            buf = bytearray(stride * h)
            for row in range(h):
                y = h - 1 - row
                base = row * stride
                for x in range(w):
                    if alpha[y * w + x] == 0:
                        buf[base + (x // 8)] |= 1 << (x % 8)
            hbm_mask = g.CreateBitmap(w, h, 1, 1, ctypes.c_char_p(bytes(buf)))

            info = ICONINFO(0, self.HOTSPOT[0] * self.scale, self.HOTSPOT[1] * self.scale,
                            hbm_mask, hbm_color)
            self.hcursor = int(u.CreateIconIndirect(ctypes.byref(info)) or 0)
            g.DeleteObject(hbm_color)
            g.DeleteObject(hbm_mask)
            u.ReleaseDC(0, hdc)
            return bool(self.hcursor)
        except Exception as e:
            log(f"[WARN] failed to build the mouse cursor: {e}")
            return False

    # ---- swap the cursor: replace the system arrow, applies to the whole desktop ----
    @staticmethod
    def restore_system() -> None:
        """Restore the Windows default system cursors."""
        if not IS_WIN:
            return
        try:
            ctypes.windll.user32.SystemParametersInfoW(MouseCursor.SPI_SETCURSORS, 0, None, 0)
        except Exception:
            pass

    def _apply(self) -> bool:
        try:
            u = ctypes.windll.user32
            u.CopyIcon.restype = wt.HANDLE
            u.SetSystemCursor.argtypes = [wt.HANDLE, wt.DWORD]
            h = u.CopyIcon(self.hcursor)
            if not h:
                return False
            # SetSystemCursor takes the handle over and destroys it on success
            return bool(u.SetSystemCursor(h, self.IDC_ARROW))
        except Exception as e:
            log(f"[WARN] failed to replace the system cursor: {e}")
            return False

    # ---- public API ----
    def set_active(self, on: bool) -> None:
        on = bool(on) and self.ok
        if on == self.active:
            return
        if on and self._apply():
            self.active = True
        elif not on:
            self.active = False
            self.restore_system()


# ---------------------------------------------------------------- Main actor

if IS_WIN:
    TRAY_PROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wt.HWND, wt.UINT,
                                   wt.WPARAM, wt.LPARAM)

    class _GUID(ctypes.Structure):
        _fields_ = [("d", ctypes.c_byte * 16)]

    class NOTIFYICONDATAW(ctypes.Structure):
        """shell32 tray structure; field order must match the Windows SDK."""
        _fields_ = [
            ("cbSize", wt.DWORD),
            ("hWnd", wt.HWND),
            ("uID", wt.UINT),
            ("uFlags", wt.UINT),
            ("uCallbackMessage", wt.UINT),
            ("hIcon", wt.HICON),
            ("szTip", wt.WCHAR * 128),
            ("dwState", wt.DWORD),
            ("dwStateMask", wt.DWORD),
            ("szInfo", wt.WCHAR * 256),
            ("uVersion", wt.UINT),
            ("szInfoTitle", wt.WCHAR * 64),
            ("dwInfoFlags", wt.DWORD),
            ("guidItem", _GUID),
            ("hBalloonIcon", wt.HICON),
        ]

    class WNDCLASSW(ctypes.Structure):
        _fields_ = [
            ("style", wt.UINT),
            ("lpfnWndProc", TRAY_PROC),
            ("cbClsExtra", ctypes.c_int),
            ("cbWndExtra", ctypes.c_int),
            ("hInstance", wt.HINSTANCE),
            ("hIcon", wt.HICON),
            ("hCursor", wt.HANDLE),
            ("hbrBackground", wt.HBRUSH),
            ("lpszMenuName", wt.LPCWSTR),
            ("lpszClassName", wt.LPCWSTR),
        ]
else:
    TRAY_PROC = None


class TrayIcon:
    """Windows tray icon: left click calls the cat over, right click opens the same menu.

    No third-party library: shell32.Shell_NotifyIconW with a hidden window whose
    messages are dispatched by the Tk main loop; the callback hops back onto the
    UI thread with root.after before doing anything.
    """

    WM_APP = 0x8000
    NIM_ADD, NIM_DELETE = 0, 2
    NIF_MESSAGE, NIF_ICON, NIF_TIP = 0x1, 0x2, 0x4
    IMAGE_ICON, LR_LOADFROMFILE = 1, 0x10
    WM_LBUTTONUP, WM_LBUTTONDBLCLK, WM_RBUTTONUP = 0x0202, 0x0203, 0x0205

    def __init__(self, app) -> None:
        self.app = app
        self.ok = False
        self.hwnd = 0
        self._icon = 0
        self._nid = None
        self._proc = None
        self._cls_name = f"GnekoTray{os.getpid()}"
        self.msg_id = self.WM_APP + 21
        self.icon_path = ASSET_ROOT / "docs" / "gneko.ico"

    # -- the callback runs on the UI thread via Tk, so it only forwards
    def _wnd_proc(self, hwnd, msg, wp, lp):
        try:
            if msg == self.msg_id:
                self._on_msg(int(lp))
        except Exception:
            pass
        return ctypes.windll.user32.DefWindowProcW(hwnd, msg, wp, lp)

    def _on_msg(self, lp: int) -> None:
        if lp == self.WM_RBUTTONUP:
            self._ui(self.app.open_menu_at_cursor)
        elif lp in (self.WM_LBUTTONUP, self.WM_LBUTTONDBLCLK):
            self._ui(self.app.on_tray_left_click)

    def _ui(self, fn) -> None:
        try:
            self.app.root.after(0, fn)
        except Exception:
            pass

    def start(self) -> bool:
        if not IS_WIN:
            return False
        if not self.icon_path.is_file():
            log(f"[WARN] tray icon file missing: {self.icon_path}")
            return False
        try:
            u = ctypes.windll.user32
            s = ctypes.windll.shell32
            u.DefWindowProcW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
            u.DefWindowProcW.restype = ctypes.c_ssize_t
            self._proc = TRAY_PROC(self._wnd_proc)     # keep it alive or the callback dies
            hinst = ctypes.windll.kernel32.GetModuleHandleW(None)
            wc = WNDCLASSW()
            wc.lpfnWndProc = self._proc
            wc.hInstance = hinst
            wc.lpszClassName = self._cls_name
            u.RegisterClassW(ctypes.byref(wc))         # may already exist; ignore failure
            self.hwnd = u.CreateWindowExW(0, self._cls_name, "GnekoTray", 0,
                                          0, 0, 0, 0, None, None, hinst, None)
            if not self.hwnd:
                log("[WARN] could not create the tray helper window")
                return False
            self._icon = u.LoadImageW(None, str(self.icon_path), self.IMAGE_ICON,
                                      16, 16, self.LR_LOADFROMFILE)
            nid = NOTIFYICONDATAW()
            nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
            nid.hWnd = self.hwnd
            nid.uID = 1
            nid.uFlags = self.NIF_MESSAGE | self.NIF_ICON | self.NIF_TIP
            nid.uCallbackMessage = self.msg_id
            nid.hIcon = self._icon
            nid.szTip = self.app.tray_tip()
            self._nid = nid
            if not s.Shell_NotifyIconW(self.NIM_ADD, ctypes.byref(nid)):
                log("[WARN] Shell_NotifyIcon failed (is explorer running?)")
                return False
            self.ok = True
            log("[Gneko] tray icon ready")
            return True
        except Exception as e:
            log(f"[WARN] tray setup failed: {e}")
            return False

    def stop(self) -> None:
        try:
            if self._nid is not None:
                ctypes.windll.shell32.Shell_NotifyIconW(self.NIM_DELETE,
                                                        ctypes.byref(self._nid))
        except Exception:
            pass
        try:
            if self._icon:
                ctypes.windll.user32.DestroyIcon(self._icon)
        except Exception:
            pass
        try:
            if self.hwnd:
                ctypes.windll.user32.DestroyWindow(self.hwnd)
        except Exception:
            pass
        self._nid = None
        self._icon = 0
        self.hwnd = 0
        self.ok = False


class PopMenu:
    """A hand-drawn popup menu.

    On this machine the native tk.Menu (vista theme) paints as a plain white
    rectangle with no items at all. Rather than fight Tk's themed drawing, the
    menu is a Toplevel full of plain Labels: same palette as the pet, and it
    closes itself when you click anywhere outside.
    """

    BG = "#fbfbfd"
    EDGE = "#c9ced8"
    FG = "#1c1e24"
    MUTE = "#8a8f9a"
    HOVER = "#e7efff"
    CHIP = "#eef1f6"
    CHIP_HOVER = "#dfe6f3"
    CHIP_ON = "#ffcf87"
    SEP = "#e4e7ee"
    FONT = ("Microsoft YaHei UI", 9)
    SMALL = ("Microsoft YaHei UI", 8)

    def __init__(self, root: tk.Tk, cfg: Dict[str, Any]):
        self.root = root
        self.cfg = cfg
        self.win = tk.Toplevel(root)
        self.win.withdraw()
        self.win.overrideredirect(True)
        try:
            self.win.attributes("-topmost", True)
        except tk.TclError:
            pass
        self.win.configure(bg=self.EDGE)
        self.body = tk.Frame(self.win, bg=self.BG)
        self.body.pack(padx=1, pady=1)
        self.open_flag = False
        self._poll_id: Optional[str] = None
        self._geom = (0, 0, 0, 0)
        self.win.bind("<FocusOut>", lambda _e: self.close())

    # ---------------- public interface ----------------
    def is_open(self) -> bool:
        return self.open_flag

    def show(self, x: int, y: int, rows: List[tuple]) -> None:
        self._fill(rows)
        self.win.update_idletasks()
        w = max(190, self.body.winfo_reqwidth())
        h = self.body.winfo_reqheight()
        vx, vy, vw, vh = virtual_screen()
        x = max(vx, min(int(x), vx + vw - w - 4))
        y = max(vy, min(int(y), vy + vh - h - 8))
        self.win.geometry(f"{w}x{h}+{x}+{y}")
        self._geom = (x, y, w, h)
        self.win.deiconify()
        self.win.lift()
        self.open_flag = True
        if self._poll_id:
            try:
                self.win.after_cancel(self._poll_id)
            except Exception:
                pass
        self._poll_id = self.win.after(90, self._poll)

    def close(self) -> None:
        if not self.open_flag:
            return
        self.open_flag = False
        if self._poll_id:
            try:
                self.win.after_cancel(self._poll_id)
            except Exception:
                pass
            self._poll_id = None
        try:
            self.win.withdraw()
        except tk.TclError:
            pass

    def destroy(self) -> None:
        try:
            self.win.destroy()
        except tk.TclError:
            pass

    # ---------------- internals ----------------
    def _fire(self, cb) -> None:
        """Hide the menu first, then run the callback."""
        self.close()
        try:
            self.win.after(10, cb)
        except Exception:
            pass

    def _poll(self) -> None:
        self._poll_id = None
        if not self.open_flag:
            return
        x, y = get_cursor_pos()
        gx, gy, gw, gh = self._geom
        inside = gx <= x < gx + gw and gy <= y < gy + gh
        if not inside and (is_left_button_down() or is_right_button_down()):
            self.close()
            return
        self._poll_id = self.win.after(90, self._poll)

    def _fill(self, rows: List[tuple]) -> None:
        for w in self.body.winfo_children():
            w.destroy()
        for row in rows:
            kind = row[0]
            if kind == "sep":
                tk.Frame(self.body, bg=self.SEP, height=1).pack(fill="x", padx=10, pady=3)
            elif kind == "title":
                tk.Label(self.body, text=row[1], bg=self.BG, fg=self.MUTE,
                         font=self.SMALL, anchor="w").pack(fill="x", padx=14, pady=(6, 0))
            elif kind == "cmd":
                self._row(row[1], row[2])
            elif kind == "check":
                on = bool(row[2]())
                self._row(("\u2713 " if on else "   ") + row[1], row[3],
                          fg=self.FG if on else self.MUTE)
            elif kind == "chips":
                self._chips(row[1], row[2], row[3] if len(row) > 3 else 4)
            elif kind == "meter":
                self._meter(row[1], float(row[2]), float(row[3]),
                            row[4] if len(row) > 4 else "")

    def _row(self, text: str, cb, fg: Optional[str] = None) -> None:
        lbl = tk.Label(self.body, text=text, bg=self.BG, fg=fg or self.FG,
                       font=self.FONT, anchor="w", padx=12, pady=3, cursor="hand2")
        lbl.pack(fill="x")
        lbl.bind("<Enter>", lambda _e, w=lbl: w.configure(bg=self.HOVER))
        lbl.bind("<Leave>", lambda _e, w=lbl: w.configure(bg=self.BG))
        lbl.bind("<ButtonRelease-1>", lambda _e, c=cb: self._fire(c))

    def _meter(self, label: str, value: float, vmax: float, note: str = "") -> None:
        """Thin progress bar for slow-moving values such as intimacy."""
        wrap = tk.Frame(self.body, bg=self.BG)
        wrap.pack(fill="x", padx=12, pady=(5, 1))
        head = tk.Frame(wrap, bg=self.BG)
        head.pack(fill="x")
        tk.Label(head, text=label, bg=self.BG, fg=self.MUTE, font=self.SMALL).pack(side="left")
        tk.Label(head, text=f"{value:.0f} / {vmax:.0f}", bg=self.BG, fg=self.FG,
                 font=self.SMALL).pack(side="right")
        bar = tk.Canvas(wrap, height=6, width=250, bg="#e9ecf2",
                        highlightthickness=0, bd=0)
        bar.pack(fill="x", pady=(3, 0))
        frac = 0.0 if vmax <= 0 else max(0.0, min(1.0, value / vmax))
        if frac > 0:
            bar.create_rectangle(0, 0, int(250 * frac), 6, fill="#ffb84d", width=0)
        if note:
            tk.Label(wrap, text=note, bg=self.BG, fg=self.MUTE, font=self.SMALL,
                     anchor="w", justify="left", wraplength=248).pack(fill="x", pady=(2, 0))

    def _chips(self, title: str, options: List[tuple], per_line: int = 4) -> None:
        wrap = tk.Frame(self.body, bg=self.BG)
        wrap.pack(fill="x", padx=10, pady=(5, 1))
        tk.Label(wrap, text=title, bg=self.BG, fg=self.MUTE, font=self.SMALL,
                 anchor="w").pack(fill="x")
        line = None
        for i, (text, active, cb) in enumerate(options):
            if i % per_line == 0:
                line = tk.Frame(wrap, bg=self.BG)
                line.pack(anchor="w", pady=(1, 0))
            chip = tk.Label(line, text=text, font=self.FONT, padx=6, pady=1, cursor="hand2",
                            bg=self.CHIP_ON if active else self.CHIP,
                            fg="#1c1e24")
            chip.pack(side="left", padx=(0, 5))
            chip.bind("<ButtonRelease-1>", lambda _e, c=cb: self._fire(c))
            if not active:
                chip.bind("<Enter>", lambda _e, w=chip: w.configure(bg=self.CHIP_HOVER))
                chip.bind("<Leave>", lambda _e, w=chip: w.configure(bg=self.CHIP))


class GnekoPet:
    def __init__(self, root: tk.Tk, cfg: Dict[str, Any], config_path: Path,
                 tray: bool = True):
        self.cfg = cfg
        self.root = root
        self.config_path = config_path
        self.asset_dir = resolve_asset_dir(cfg)

        # window
        self.pet_w = int(cfg["PET_WIDTH"])
        self.pet_h = int(cfg["PET_HEIGHT"])
        self.root.overrideredirect(True)
        self.root.configure(bg=cfg["KEY_COLOR"])
        self.key_color = cfg["KEY_COLOR"]
        if cfg["ALWAYS_ON_TOP"]:
            self.root.attributes("-topmost", True)
        self.transparent_ok = self._setup_transparency()
        self._last_mask: Optional[Tuple[bytes, int, int]] = None   # current outline used by Linux SHAPE
        self._shape_win = 0

        # DPI and scaling
        self.dpi_factor = 1.0
        try:
            self.dpi_factor = max(1.0, self.root.winfo_fpixels("1i") / 96.0)
        except Exception:
            self.dpi_factor = 1.0
        self._resolve_scale(int(cfg["SCALE"]))

        self.bank = SpriteBank(self.asset_dir, self.scale, self.key_color, self.pet_w)
        self.mouse_cursor: Optional[MouseCursor] = None
        if cfg.get("MOUSE_CURSOR_ENABLE", True):
            png = self.asset_dir / "mouse.png"
            if png.exists():
                self.mouse_cursor = MouseCursor(png, int(cfg.get("MOUSE_CURSOR_SCALE", 2)))
                if not self.mouse_cursor.ok:
                    log("[Gneko] mouse cursor unavailable, skipping that feature")
        self.canvas = tk.Canvas(root, width=self.pet_w, height=self.pet_h,
                                bg=self.key_color, highlightthickness=0, bd=0)
        self.canvas.pack()
        self.image_item = self.canvas.create_image(0, 0, anchor=tk.NW)
        self.fallback_rect: Optional[int] = None
        self.target_box: Optional[int] = None
        self._last_img: Optional[ImageTk.PhotoImage] = None

        # screen bounds
        self.bounds = self._compute_bounds()
        if cfg.get("REMEMBER_POSITION", True) and int(cfg.get("LAST_X", -1)) >= 0:
            self.x = float(cfg["LAST_X"])
            self.y = float(cfg["LAST_Y"])
        else:
            self.x = float(random.randint(self.bounds[0],
                                          max(self.bounds[0], self.bounds[2] - self.pet_w)))
            self.y = float(random.randint(self.bounds[1],
                                          max(self.bounds[1], self.bounds[3] - self.pet_h)))
        self.clamp_position()
        self._last_win_pos: Optional[Tuple[int, int]] = None
        # let Tk actually create the window before grabbing the top-level handle
        self.root.update_idletasks()
        self.hwnd = self._get_hwnd()
        self._apply_window_flags()
        if IS_LINUX:
            self._apply_shape()   # clip to a full rect first so nothing flashes before frame 1

        # motion state
        self.target_x = self.x
        self.target_y = self.y
        self.vx = 0.0
        self.vy = 0.0
        self.spd_now = float(cfg["BASE_SPEED"])
        self.walk_dir = "right"
        self.frame_idx = 0
        self.anim_tick = 0.0
        self.k = 1.0
        self.dt = float(cfg["LOOP_INTERVAL"])

        # behaviour state
        self.state = STATE_IDLE
        self.idle_sub_state = IDLE_SUB_STATIC
        self.idle_timer = self._rand_idle()
        self.idle_static_timer = 0.0
        self.idle_static_swap = random.randint(cfg["IDLE_STATIC_SWAP_MIN"], cfg["IDLE_STATIC_SWAP_MAX"])
        self.idle_use_awake = True
        self.scratch_timer = 0.0
        self.groom_timer = 0.0
        self.sleep_timer = 0.0
        self.play_timer = 0.0
        self.energy = float(cfg["ENERGY_MAX"])

        # hunger: 0-100 and draining; time spent with the app closed also counts
        self.hunger = float(cfg.get("HUNGER", cfg.get("HUNGER_MAX", 100.0)))
        self._hunger_base_ts = float(cfg.get("HUNGER_TS") or 0.0)
        self.hunger = max(0.0, min(float(cfg["HUNGER_MAX"]), self.hunger))
        if self._hunger_base_ts > 0:
            idle_min = max(0.0, (time.time() - self._hunger_base_ts) / 60.0)
            self.hunger = max(0.0, self.hunger
                              - float(cfg["HUNGER_DECAY_PER_MIN"]) * idle_min)
        self.seeking_food = False
        self.feed_count = 0
        self._hunger_say = 0.0
        # Intimacy: 0-100, raised by feeding, purring and catching the dot; decays per day offline.
        self.intimacy = float(cfg.get("INTIMACY") or 0.0)
        self._intimacy_ts = float(cfg.get("INTIMACY_TS") or 0.0)
        self.intimacy = max(0.0, min(float(cfg["INTIMACY_MAX"]), self.intimacy))
        if self._intimacy_ts > 0:
            idle_day = max(0.0, (time.time() - self._intimacy_ts) / 86400.0)
            self.intimacy = max(0.0, self.intimacy
                                - float(cfg["INTIMACY_DECAY_PER_DAY"]) * idle_day)
        self._fg_timer = 0.0
        self._fg_rect = None
        self.trinket_phase = "none"
        self.carrying = False
        self.trinket_cd = float(cfg.get("TRINKET_COOLDOWN_MS", 120000.0)) * 0.5
        # Apply click-through only after hunger exists: set_click_through saves,
        # and saving earlier would wipe the timestamp used to catch up offline time
        if bool(self.cfg.get("CLICK_THROUGH", False)):
            self.set_click_through(True, silent=True)
        self.chase_interest = float(cfg["INTEREST_FLOOR"])
        self.is_chase_mode = False
        self.chase_sub_mode = CHASE_SUB_NORMAL
        self.chase_mode_timer = 0.0
        self.mouse_vel = 0.0
        self.mouse_still = 0.0
        self.catch_cooldown = 0.0
        self.catch_count = 0
        self._dbg_dist = 0.0
        self.pounce_timer = 0.0
        self.avoid_timer = 0.0
        self.avoid_dir_x = 0.0
        self.avoid_dir_y = 0.0
        self.sit_timer = 0.0
        self.last_mx, self.last_my = get_cursor_pos()

        # spin action
        self.spin_cx = 0.0
        self.spin_cy = 0.0
        self.spin_angle = 0.0
        self.spin_timer = 0.0
        self.spin_cooldown = 0.0
        self._laser_prev = False
        self._feed_prev = False
        # little actions
        self.action_t = 0.0
        self.action_dur = 1.0
        self.action_mode = ""
        self.jump_base_y = 0.0
        self.jump_active = False
        self._dizzy_after_stun = False

        # dragging
        self.is_dragging = False
        self.drag_after_timer = 0.0
        self.drag_start = (0, 0)
        self.win_start = (0.0, 0.0)
        self.fling_vx = 0.0
        self.fling_vy = 0.0
        self.stun_timer = 0.0
        self._bounds_timer = 0.0
        self._drag_samples: List[Tuple[float, float, float]] = []

        # click detection
        self._left_prev = False
        self._last_say = 0.0
        self._hotkey_prev = False
        self._esc_prev = False
        self.click_through = bool(cfg.get("CLICK_THROUGH", False))

        # tray + away detection
        self.tray: Optional[TrayIcon] = None
        self._tray_wanted = bool(tray)
        self._idle_probe = 0.0
        self._idle_sec = 0.0
        self._away = False

        # window perching
        self.perch_hwnd = 0
        self.perch_rect: Optional[Tuple[int, int, int, int]] = None
        self.perch_sitting = False
        self.perch_timer = 0.0
        self.perch_probe = 0.0
        self.perch_cd = 0.0
        self.perch_shuffle = 0.0
        self.fall_vy = 0.0

        # petting: hold the mouse still on the cat and it starts purring
        self.purring = False
        self.pet_hold = 0.0
        self.pet_happy = False
        self.pet_count = 0

        # multi-cat
        self.net = MultiCatNet(int(cfg["MULTICAT_PORT"])) if cfg["ENABLE_MULTICAT_NET"] else None

        # bubble and menu
        self.bubble = Bubble(root, cfg)
        self.laser = LaserDot(root, cfg)
        self.snack = Snack(root, cfg)
        self.trinket = Trinket(root, cfg)
        self.plugins = PluginHost(self)
        self._build_menu()
        self._bind_events()

        if self._tray_wanted:
            self._ensure_tray()

        self._last_tick = time.perf_counter()
        self._last_err_log = 0.0
        # Crash guard: consecutive error count + halted flag
        self._tick_errors = 0
        self._tick_halted = False
        self._after_id: Optional[str] = None
        self._alive = True
        self._t0 = time.monotonic()
        root.after(1, self._tick)

    # ---------------- size ----------------
    def _resolve_scale(self, base: int) -> None:
        s = max(1, base)
        if self.cfg.get("AUTO_SCALE_HIDPI", True):
            s = max(1, int(round(base * self.dpi_factor)))
        self.scale = s
        self.cell = int(self.cfg["PET_WIDTH"])
        self.pet_w = self.cell * s
        self.pet_h = int(self.cfg["PET_HEIGHT"]) * s

    # ---------------- window ----------------
    def _setup_transparency(self) -> bool:
        if IS_LINUX:
            # No colour-key transparency on Linux: each frame clips the window to
            # the cat's outline via SHAPE (see _apply_shape), applied once frame 1 renders.
            if x11() is None:
                print("[WARN] no X11/SHAPE available, the window will be a solid box")
                return False
            return True
        if not IS_WIN:
            return False
        try:
            self.root.attributes("-transparentcolor", self.key_color)
            return True
        except Exception:
            print("[WARN] colour-key transparency unavailable, falling back to a plain window")
            return False

    def _apply_shape(self, mask: Optional[Tuple[bytes, int, int]] = None) -> None:
        """Linux: clip the window to the 1-bit mask; in click-through mode clear the input region."""
        if not IS_LINUX:
            return
        s = x11()
        if s is None:
            return
        if mask:
            self._last_mask = mask
        item = self._last_mask
        if item:
            data, mw, mh = item
            if (int(mw), int(mh)) != (self.pet_w, self.pet_h):
                # Sprites are pre-rendered at cell*scale, which differs from the real
                # window size; the mask must be rescaled or it gets truncated to nothing.
                data = Image.frombytes("1", (int(mw), int(mh)), data).resize(
                    (self.pet_w, self.pet_h), Image.NEAREST).tobytes()
        else:
            # Nothing rendered yet: keep the window fully visible.
            data = b"\xff" * (((self.pet_w + 7) // 8) * self.pet_h)
        win = int(self.root.winfo_id())
        if s.shape(win, data, self.pet_w, self.pet_h, bool(getattr(self, "click_through", False))):
            self.transparent_ok = True
            self._shape_win = win

    def _get_hwnd(self) -> int:
        if not IS_WIN:
            return 0
        try:
            u = ctypes.windll.user32
            u.GetParent.argtypes = [wt.HWND]
            u.GetParent.restype = wt.HWND
            u.GetDesktopWindow.restype = wt.HWND
            h = u.GetParent(self.root.winfo_id())
            desktop = u.GetDesktopWindow()
            for _ in range(8):
                parent = u.GetParent(h) if h else None
                if not parent or parent == desktop:
                    break
                h = parent
            return int(h or 0) or int(self.root.winfo_id())
        except Exception:
            return 0

    def _apply_window_flags(self) -> None:
        """Colour-key transparency + tool window + topmost, applied to the real top-level handle."""
        if not self.hwnd:
            return
        u = ctypes.windll.user32
        GWL_EXSTYLE = -20
        WS_EX_LAYERED = 0x00080000
        WS_EX_TOOLWINDOW = 0x00000080
        LWA_COLORKEY = 0x00000001
        try:
            ex = u.GetWindowLongW(self.hwnd, GWL_EXSTYLE)
            u.SetWindowLongW(self.hwnd, GWL_EXSTYLE, ex | WS_EX_LAYERED | WS_EX_TOOLWINDOW)
            r = int(self.key_color[1:3], 16)
            g = int(self.key_color[3:5], 16)
            b = int(self.key_color[5:7], 16)
            colorref = (b << 16) | (g << 8) | r
            ok = bool(u.SetLayeredWindowAttributes(self.hwnd, colorref, 0, LWA_COLORKEY))
            self.transparent_ok = ok
        except Exception as e:
            print(f"[WARN] failed to set up window transparency: {e}")
            self.transparent_ok = False
        self._force_topmost()

    def _force_topmost(self) -> None:
        if not self.hwnd:
            return
        try:
            # HWND_TOPMOST=-1, NOSIZE|NOMOVE|NOACTIVATE
            ctypes.windll.user32.SetWindowPos(self.hwnd, -1, 0, 0, 0, 0,
                                              0x0001 | 0x0002 | 0x0010)
        except Exception:
            pass

    def _compute_bounds(self) -> Tuple[int, int, int, int]:
        vx, vy, vw, vh = virtual_screen()
        x0, y0, x1, y1 = vx, vy, vx + vw, vy + vh
        if self.cfg.get("WORKAREA_AWARE", True):
            wx0, wy0, wx1, wy1 = primary_workarea()
            margin = int(self.cfg["EDGE_MARGIN"])
            # use the work area only when the primary screen fills the virtual desktop, so multi-monitor setups are not clipped
            if wx0 <= x0 + margin and wx1 >= x1 - margin:
                y1 = min(y1, wy1)
        return x0, y0, x1, y1

    def _set_win_pos(self, x: int, y: int) -> None:
        """Leave geometry to Tk so we do not fight its geometry manager."""
        self.root.geometry(f"+{int(x)}+{int(y)}")

    def _apply_window_size(self) -> None:
        self.canvas.config(width=self.pet_w, height=self.pet_h)
        self.root.geometry(f"{self.pet_w}x{self.pet_h}+{int(self.x)}+{int(self.y)}")
        self._last_win_pos = None

    # ---------------- menu ----------------
    def _build_menu(self) -> None:
        self.follow_var = tk.BooleanVar(value=bool(self.cfg["MULTICAT_CHASE_ENABLE"]))
        self.bubble_var = tk.BooleanVar(value=bool(self.cfg.get("BUBBLE_ENABLE", True)))
        self.remember_var = tk.BooleanVar(value=bool(self.cfg.get("REMEMBER_POSITION", True)))
        self.through_var = tk.BooleanVar(value=self.click_through)
        self.mouse_var = tk.BooleanVar(value=self.mouse_cursor is not None)
        cur_skin = str(self.cfg.get("SKIN") or SKIN_CLASSIC).strip()
        if cur_skin.lower() in SKIN_CLASSIC_ALIASES:
            cur_skin = SKIN_CLASSIC
        self.skin_var = tk.StringVar(value=cur_skin)
        self.popmenu = PopMenu(self.root, self.cfg)

    def _menu_rows(self) -> List[tuple]:
        rows: List[tuple] = []
        rows.append(("chips", "Size", [
            (f"{s}x", int(self.cfg["SCALE"]) == s, (lambda v=s: self.set_scale(v)))
            for s in (1, 2, 3, 4, 5, 6)], 6))
        cur_mult = float(self.cfg["BASE_SPEED"]) / 1.4
        rows.append(("chips", "Speed", [
            (label, abs(cur_mult - m) < 0.08, (lambda v=m: self.set_speed(v)))
            for label, m in (("slow 0.7x", 0.7), ("normal 1.0x", 1.0), ("snappy 1.4x", 1.4))], 3))
        rows.append(("sep",))
        def flip(var, after) -> None:
            var.set(not var.get())
            after()

        def mark(on: bool) -> str:
            return "\u2713 " if on else ""

        rows.append(("chips", "Toggles", [
            (mark(self.follow_var.get()) + "Follow mouse", self.follow_var.get(),
             lambda: flip(self.follow_var, self._toggle_follow)),
            (mark(self.bubble_var.get()) + "Talk", self.bubble_var.get(),
             lambda: flip(self.bubble_var, lambda: self._toggle_bubble(self.bubble_var.get()))),
            (mark(self.remember_var.get()) + "Remember pos", self.remember_var.get(),
             lambda: flip(self.remember_var, self._toggle_remember)),
            (mark(self.through_var.get()) + "Click-through", self.through_var.get(),
             lambda: flip(self.through_var, lambda: self.set_click_through(self.through_var.get()))),
            (mark(self.mouse_var.get()) + "Mouse cursor", self.mouse_var.get(),
             lambda: flip(self.mouse_var, self._toggle_mouse_cursor)),
        ], 2))
        rows.append(("check", "Climb windows", self.perch_enabled, self.toggle_perch))
        rows.append(("check", "Tray icon", self.tray_running, self.toggle_tray))
        if autostart_supported():
            rows.append(("check", "Start with Windows", autostart_enabled, self.toggle_autostart))
        rows.append(("sep",))
        rows.append(("meter", "Intimacy", float(self.intimacy),
                      float(self.cfg["INTIMACY_MAX"]), self._intimacy_note()))
        rows.append(("sep",))
        rows.append(("cmd", "Take a nap", self.go_sleep))
        rows.append(("cmd", "Wake up", self.wake_up))
        rows.append(("cmd", "Come to the cursor", self.jump_to_cursor))
        rows.append(("chips", "Actions", [
            ("Spin", False, self.trigger_spin_action),
            ("Flip", False, self.trigger_flip),
            ("Hop", False, self.trigger_jump),
            ("Stretch", False, self.trigger_stretch)], 4))
        rows.append(("cmd", "Laser pointer  Ctrl+Alt+L", self.toggle_laser))
        rows.append(("cmd", "Feed it a fish  Ctrl+Alt+F", self.feed))
        rows.append(("sep",))
        if self.plugins.items:
            rows.append(("sep",))
            rows.append(("title", "Plugins (toggles apply at once)"))
            for plug in self.plugins.items:
                rows.append(("check", plug.label(),
                             (lambda p=plug: p.on()),
                             (lambda p=plug: self.plugins.toggle(p))))
            for label, cb in self.plugins.menu_items():
                rows.append(("cmd", label, cb))
            rows.append(("cmd", "Open plugins folder", self.open_plugins_folder))
            rows.append(("cmd", "Reload plugins", self.reload_plugins))
        cur_skin = self.skin_var.get()
        skins = [("Classic", cur_skin == SKIN_CLASSIC,
                  (lambda: self.set_skin(SKIN_CLASSIC)))]
        for name in available_skins(self.cfg):
            skins.append((skin_label(name), cur_skin == name,
                          (lambda n=name: self.set_skin(n))))
        rows.append(("chips", "Skin", skins, 4))
        rows.append(("cmd", "Reload sprites", self.reload_sprites))
        rows.append(("cmd", "Open asset folder", self.open_asset_folder))
        cur_bg = str(self.cfg.get("CANVAS_BG_COLOR") or "")
        rows.append(("chips", "Background (no transparency)", [
            (c, cur_bg.lower() == c.lower(), (lambda v=c: self.set_bg_color(v)))
            for c in self.cfg["BG_COLOR_PRESETS"]], 4))
        rows.append(("sep",))
        rows.append(("cmd", "Quit", self.quit))
        return rows

    def _bind_events(self) -> None:
        self.canvas.bind("<ButtonPress-1>", self.on_drag_start)
        self.canvas.bind("<B1-Motion>", self.on_drag_move)
        self.canvas.bind("<ButtonRelease-1>", self.on_drag_end)
        self.canvas.bind("<Double-Button-1>", lambda _: self.trigger_spin_action())
        self.canvas.bind("<Button-3>", self.on_right_click)
        self.canvas.bind("<Enter>", self.on_pointer_enter)
        self.canvas.bind("<Leave>", self.on_pointer_leave)
        self.root.bind("<Escape>", lambda _: self._on_escape())

    # ---------------- settings ----------------
    def set_scale(self, new_scale: int) -> None:
        self.cfg["SCALE"] = int(new_scale)
        self.cfg["AUTO_SCALE_HIDPI"] = False
        self._resolve_scale(int(new_scale))
        self.bank = SpriteBank(self.asset_dir, self.scale, self.key_color, self.cell)
        self.bounds = self._compute_bounds()
        self._apply_window_size()
        self._last_img = None
        self.clamp_position()
        self.save()

    def set_speed(self, mult: float) -> None:
        self.cfg["BASE_SPEED"] = round(1.4 * mult, 3)
        self.save()

    def _toggle_follow(self) -> None:
        self.cfg["MULTICAT_CHASE_ENABLE"] = bool(self.follow_var.get())
        if not self.follow_var.get():
            self.is_chase_mode = False
        self.save()

    def _toggle_bubble(self, on: bool) -> None:
        self.cfg["BUBBLE_ENABLE"] = bool(on)
        if not on:
            self.bubble.win.withdraw()
            self.bubble.visible = False
        self.save()

    def _toggle_remember(self) -> None:
        self.cfg["REMEMBER_POSITION"] = bool(self.remember_var.get())
        if self.remember_var.get():
            self.cfg["LAST_X"] = int(self.x)
            self.cfg["LAST_Y"] = int(self.y)
        self.save()

    def _toggle_mouse_cursor(self) -> None:
        on = bool(self.mouse_var.get())
        if on and self.mouse_cursor is None:
            png = self.asset_dir / "mouse.png"
            if png.exists():
                self.mouse_cursor = MouseCursor(png, int(self.cfg.get("MOUSE_CURSOR_SCALE", 2)))
            if self.mouse_cursor is None or not self.mouse_cursor.ok:
                self.mouse_var.set(False)
                self.say("no mouse icon")
                return
        if self.mouse_cursor is not None:
            self.mouse_cursor.set_active(False)
        self.cfg["MOUSE_CURSOR_ENABLE"] = on
        self.save()

    def _update_mouse_cursor(self) -> None:
        if self.mouse_cursor is None:
            return
        # swap the mouse cursor only while actually chasing and closing in, so it does not flicker all day
        chase = (self.is_chase_mode and not self.is_dragging
                 and self.state == STATE_WALK and self._dbg_dist < 300)
        self.mouse_cursor.set_active(chase)

    def set_bg_color(self, color: str) -> None:
        """Only takes effect when colour-key transparency is unsupported; handy for display debugging."""
        self.cfg["CANVAS_BG_COLOR"] = color
        if not self.transparent_ok:
            self.canvas.config(bg=color)
            self.root.configure(bg=color)
        self.save()

    def reload_sprites(self) -> None:
        self.bank = SpriteBank(self.asset_dir, self.scale, self.key_color, self.cell)
        self._last_img = None
        self.say("new outfit")

    def set_skin(self, name: str) -> None:
        """Switch skins: swap the sprite folder, rebuild the frame cache and sync the mouse cursor."""
        name = str(name or SKIN_CLASSIC).strip() or SKIN_CLASSIC
        if name.lower() in SKIN_CLASSIC_ALIASES:
            name = SKIN_CLASSIC
        if name != SKIN_CLASSIC:
            cand = skins_root(self.cfg) / name
            if not cand.exists() or next(cand.glob("*.png"), None) is None:
                name = SKIN_CLASSIC      # a missing folder means classic, no dead name left in the config
        self.cfg["SKIN"] = name
        self.asset_dir = resolve_asset_dir(self.cfg)
        self.bank = SpriteBank(self.asset_dir, self.scale, self.key_color, self.cell)
        self._last_img = None
        if self.bank.count == 0:
            # if every sprite failed, fall back to classic so the cat does not vanish
            self.cfg["SKIN"] = SKIN_CLASSIC
            self.asset_dir = resolve_asset_dir(self.cfg)
            self.bank = SpriteBank(self.asset_dir, self.scale, self.key_color, self.cell)
            self.say("this skin has no sprites")
        else:
            self.say(f"wearing {skin_label(name)}")
        if hasattr(self, "skin_var"):
            self.skin_var.set(str(self.cfg.get("SKIN") or SKIN_CLASSIC))
        # the mouse cursor follows the skin folder
        if self.mouse_cursor is not None:
            self.mouse_cursor.set_active(False)
            self.mouse_cursor = None
        if self.cfg.get("MOUSE_CURSOR_ENABLE", True):
            png = self.asset_dir / "mouse.png"
            if png.exists():
                mc = MouseCursor(png, int(self.cfg.get("MOUSE_CURSOR_SCALE", 2)))
                self.mouse_cursor = mc if mc.ok else None
        self.save()

    def set_click_through(self, on: bool, silent: bool = False) -> None:
        """Click-through: the cat stops blocking windows underneath; Ctrl+Alt+G brings it back."""
        if IS_LINUX:
            self.click_through = bool(on)
            self.cfg["CLICK_THROUGH"] = self.click_through
            if hasattr(self, "through_var"):
                self.through_var.set(self.click_through)
            self._apply_shape()
            if on:
                self.state = STATE_IDLE
                self.is_chase_mode = False
                if not silent:
                    self.say("click-through on")
            elif not silent:
                self.say("back again")
            self.save()
            return
        if not self.hwnd:
            return
        u = ctypes.windll.user32
        GWL_EXSTYLE = -20
        WS_EX_TRANSPARENT = 0x00000020
        try:
            ex = u.GetWindowLongW(self.hwnd, GWL_EXSTYLE)
            ex = (ex | WS_EX_TRANSPARENT) if on else (ex & ~WS_EX_TRANSPARENT)
            u.SetWindowLongW(self.hwnd, GWL_EXSTYLE, ex)
            u.SetWindowPos(self.hwnd, -1, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)
        except Exception as e:
            log(f"[WARN] failed to toggle click-through: {e}")
            return
        self.click_through = bool(on)
        self.cfg["CLICK_THROUGH"] = self.click_through
        if hasattr(self, "through_var"):
            self.through_var.set(self.click_through)
        if on:
            self.state = STATE_IDLE
            self.is_chase_mode = False
            if not silent:
                self.say("click-through on")
        elif not silent:
            self.say("back again")
        self.save()

    def _poll_hotkey(self) -> None:
        # Ctrl + Alt + G toggles click-through (the only way back while it is on)
        combo = is_key_down(0x11) and is_key_down(0x12) and is_key_down(0x47)
        if combo and not self._hotkey_prev:
            self.set_click_through(not self.click_through)
        self._hotkey_prev = combo
        # Ctrl + Alt + L: show / hide the laser pointer
        lcombo = is_key_down(0x11) and is_key_down(0x12) and is_key_down(0x4C)
        if lcombo and not self._laser_prev:
            self.toggle_laser()
        self._laser_prev = lcombo
        # Ctrl + Alt + F: drop a fish
        fcombo = is_key_down(0x11) and is_key_down(0x12) and is_key_down(0x46)
        if fcombo and not self._feed_prev:
            self.feed()
        self._feed_prev = fcombo
        if IS_LINUX:
            # A borderless window rarely gets focus, so Esc has to be polled globally.
            esc = is_key_down(0x1B)
            if esc and not self._esc_prev:
                self.quit()
            self._esc_prev = esc

    # ---------------- tray icon / autostart ----------------
    def tray_tip(self) -> str:
        return f"Gneko desktop pet v{APP_VERSION}"

    def tray_running(self) -> bool:
        return bool(self.tray is not None and self.tray.ok)

    def open_menu_at_cursor(self) -> None:
        """Tray right click: pop the same menu the cat itself opens."""
        if not self._alive:
            return
        mx, my = get_cursor_pos()
        try:
            self.popmenu.show(mx, my, self._menu_rows())
        except tk.TclError:
            pass

    def on_tray_left_click(self) -> None:
        """Tray left click: call the cat over to the cursor."""
        if not self._alive:
            return
        self.jump_to_cursor()

    def _ensure_tray(self, force: bool = False) -> None:
        if not IS_WIN or not self.cfg.get("TRAY_ENABLE", True):
            return
        if self.tray is not None and self.tray.ok and not force:
            return
        if self.tray is not None:
            self.tray.stop()
            self.tray = None
        tray = TrayIcon(self)
        self.tray = tray if tray.start() else None

    def toggle_tray(self) -> None:
        on = not self.tray_running()
        self.cfg["TRAY_ENABLE"] = on
        if on:
            self._ensure_tray(force=True)
        elif self.tray is not None:
            self.tray.stop()
            self.tray = None
        self.say("Tray icon on" if on else "Tray icon off")
        self.save()

    def toggle_autostart(self) -> None:
        want = not autostart_enabled()
        if not set_autostart(want):
            self.say("Cannot change autostart")
            return
        self.say("See you at login" if want else "Autostart off")

    def open_plugins_folder(self) -> None:
        try:
            self.plugins.root.mkdir(parents=True, exist_ok=True)
            if IS_LINUX:
                subprocess.Popen(["xdg-open", str(self.plugins.root)])
            else:
                os.startfile(str(self.plugins.root))
        except Exception:
            log_exception("open-plugins")
            self.say("cannot open plugins folder")

    def reload_plugins(self) -> None:
        try:
            self.plugins.load_all()
            self.say(f"{len([p for p in self.plugins.items if p.on()])} plugins")
        except Exception:
            log_exception("reload-plugins")
            self.say("reload failed")

    def open_asset_folder(self) -> None:
        try:
            if IS_LINUX:
                subprocess.Popen(["xdg-open", str(self.asset_dir)])
            else:
                os.startfile(str(self.asset_dir))  # type: ignore[attr-defined]
        except Exception as e:
            print(f"[WARN] cannot open the sprite folder: {e}")

    def jump_to_cursor(self) -> None:
        mx, my = get_cursor_pos()
        self.x = float(mx - self.pet_w / 2)
        self.y = float(my - self.pet_h / 2)
        self.target_x, self.target_y = self.x, self.y
        self.clamp_position()
        self.state = STATE_IDLE
        self.idle_sub_state = IDLE_SUB_LOOK
        self.idle_timer = 900
        self.is_chase_mode = False

    def save(self) -> None:
        # Hunger is stored with its timestamp so the next launch can catch up.
        # During __init__ with CLICK_THROUGH=true, set_click_through() saves before
        # hunger exists (this blew up after a force-kill), so stay defensive here.
        hunger = getattr(self, "hunger", self.cfg.get("HUNGER", self.cfg.get("HUNGER_MAX", 100.0)))
        self.cfg["HUNGER"] = round(float(hunger), 1)
        self.cfg["HUNGER_TS"] = time.time()
        # Same for intimacy: value plus timestamp, so offline decay can be applied.
        self.cfg["INTIMACY"] = round(float(getattr(self, "intimacy", 0.0)), 1)
        self.cfg["INTIMACY_TS"] = time.time()
        if self.cfg.get("SAVE_SETTINGS", True):
            save_config(self.config_path, self.cfg)

    # ---------------- interaction ----------------
    def on_pointer_enter(self, _event=None) -> None:
        if not self.cfg.get("PET_ON_HOVER", True) or self.is_dragging:
            return
        if self.state in (STATE_WALK, STATE_IDLE):
            self.state = STATE_PET
            # stay quiet for now: holding still starts the purr, a quick poke complains
            self.pet_hold = 0.0
            self.purring = False
            self.pet_happy = False

    def on_pointer_leave(self, _event=None) -> None:
        if self.state == STATE_PET and not self.is_dragging:
            if not self.purring and self.pet_hold < float(self.cfg.get("PET_POKE_MS", 220)):
                self.say("stop poking me")
            self.purring = False
            self.pet_hold = 0.0
            self.pet_happy = False
            self.state = STATE_IDLE
            self.idle_sub_state = IDLE_SUB_LOOK
            self.idle_timer = random.randint(600, 1400)

    def on_drag_start(self, event) -> None:
        self.is_dragging = True
        self._cancel_actions()
        self.state = STATE_PET
        self.drag_start = (event.x_root, event.y_root)
        self.win_start = (self.x, self.y)
        self.target_x, self.target_y = self.x, self.y
        self.spin_cooldown = float(self.cfg["SPIN_ACTION_COOLDOWN_MS"])
        self._drag_samples = [(time.perf_counter(), event.x_root, event.y_root)]

    def on_drag_move(self, event) -> None:
        if not self.is_dragging:
            return
        dx = event.x_root - self.drag_start[0]
        dy = event.y_root - self.drag_start[1]
        self.x = self.win_start[0] + dx
        self.y = self.win_start[1] + dy
        self.clamp_position()
        self.target_x, self.target_y = self.x, self.y
        now = time.perf_counter()
        self._drag_samples.append((now, event.x_root, event.y_root))
        # keep only the last 0.3 s of samples, enough to work out the release speed
        self._drag_samples = [s for s in self._drag_samples if now - s[0] < 0.3][-8:]

    def _drag_velocity(self) -> Tuple[float, float]:
        """Estimate the release speed in pixels per second from the recent samples."""
        samples = getattr(self, "_drag_samples", None)
        if not samples or len(samples) < 2:
            return 0.0, 0.0
        t0, x0, y0 = samples[0]
        t1, x1, y1 = samples[-1]
        dt = t1 - t0
        if dt <= 0.001:
            return 0.0, 0.0
        return (x1 - x0) / dt, (y1 - y0) / dt

    def on_drag_end(self, _event=None) -> None:
        self.is_dragging = False
        self.plugins.emit("drag_end", pos=(self.x, self.y))
        self.drag_after_timer = float(self.cfg["DRAG_AFTER_IDLE_TIME"])
        vx, vy = self._drag_velocity()
        speed = math.hypot(vx, vy)
        if self.cfg.get("FLING_ENABLE", True) and speed >= self.cfg["FLING_MIN_SPEED"]:
            # fling: fly on with inertia and bounce off the screen edges
            limit = float(self.cfg["FLING_MAX_SPEED"])
            if speed > limit:
                vx, vy = vx / speed * limit, vy / speed * limit
            self.fling_vx, self.fling_vy = vx, vy
            self.state = STATE_FLUNG
            self.say("whoa--")
            return
        edge = self.edge_direction()
        if edge and random.random() < self.cfg["EDGE_SCRATCH_CHANCE"]:
            self.state = STATE_SCRATCH
            self.scratch_timer = float(self.cfg["SCRATCH_DELAY"])
        else:
            self.state = STATE_IDLE
            self.idle_sub_state = IDLE_SUB_LOOK
            self.idle_timer = random.randint(600, 1400)

    def _update_fling(self) -> None:
        """Inertial flight: friction slows it down, edges bounce it back, and it gets up once slow enough."""
        dt_s = self.dt / 1000.0
        self.x += self.fling_vx * dt_s
        self.y += self.fling_vy * dt_s
        # friction: exponential decay based on the real frame delta
        decay = self.cfg["FLING_FRICTION"] ** (self.dt / 24.0)
        self.fling_vx *= decay
        self.fling_vy *= decay

        x0, y0, x1, y1 = self.bounds
        bounce = self.cfg["FLING_BOUNCE"]
        if self.x < x0:
            self.x = x0
            self.fling_vx = abs(self.fling_vx) * bounce
        elif self.x > x1 - self.pet_w:
            self.x = x1 - self.pet_w
            self.fling_vx = -abs(self.fling_vx) * bounce
        if self.y < y0:
            self.y = y0
            self.fling_vy = abs(self.fling_vy) * bounce
        elif self.y > y1 - self.pet_h:
            self.y = y1 - self.pet_h
            self.fling_vy = -abs(self.fling_vy) * bounce

        self._face(self.fling_vx, self.fling_vy)
        if math.hypot(self.fling_vx, self.fling_vy) < self.cfg["FLING_STOP_SPEED"]:
            self.fling_vx = self.fling_vy = 0.0
            # dazed for a moment after landing, then it gets up
            self.state = STATE_PET
            self.stun_timer = float(self.cfg["FLING_STUN_MS"])
            self._dizzy_after_stun = True
            self.say("ouch")

    def on_right_click(self, event) -> None:
        if not self._alive:
            return
        if self.state in (STATE_SIT_ON_CURSOR, STATE_SIT_APPROACH):
            self.state = STATE_IDLE
            self.idle_timer = 800
        try:
            self.popmenu.show(event.x_root, event.y_root, self._menu_rows())
        except tk.TclError:
            pass

    def say(self, text: Optional[str] = None) -> None:
        now = time.monotonic()
        if now - self._last_say < 3.0:
            return
        lines = self.cfg.get("BUBBLE_LINES") or []
        if text is None and lines:
            text = random.choice(lines)
        if text:
            self._last_say = now
            self.bubble.show(text, int(self.x), int(self.y), self.pet_w)

    # ---------------- behaviour ----------------
    def _rand_idle(self) -> float:
        return float(random.randint(self.cfg["IDLE_TIME_MIN"], self.cfg["IDLE_TIME_MAX"]))

    def go_sleep(self) -> None:
        if not self.bank.sleep:
            return
        self.state = STATE_SLEEP
        self.sleep_timer = float(self.cfg["SLEEP_DURATION"])
        self.say("zZ")
        self.plugins.emit("sleep")

    def wake_up(self) -> None:
        if self.state != STATE_SLEEP:
            return
        self.state = STATE_IDLE
        self.idle_sub_state = IDLE_SUB_LOOK
        self.idle_timer = float(self.cfg["SLEEP_SCARE_IDLE_TIME"])
        self.idle_static_timer = 0.0
        self.say("meow")

    def trigger_spin_action(self) -> None:
        if self.state == STATE_SPIN_ACTION:
            return
        self.spin_cx, self.spin_cy = self.x, self.y
        self.spin_angle = 0.0
        self.spin_timer = float(self.cfg["SPIN_ACTION_DURATION_SEC"]) * 1000.0
        self.state = STATE_SPIN_ACTION
        self.say("spinning")

    def clamp_position(self) -> None:
        x0, y0, x1, y1 = self.bounds
        self.x = max(x0, min(self.x, x1 - self.pet_w))
        self.y = max(y0, min(self.y, y1 - self.pet_h))

    def edge_direction(self) -> Optional[str]:
        x0, y0, x1, y1 = self.bounds
        em = float(self.cfg["EDGE_MARGIN"])
        near_l = self.x <= x0 + em
        near_r = self.x + self.pet_w >= x1 - em
        near_t = self.y <= y0 + em
        near_b = self.y + self.pet_h >= y1 - em
        if near_l and near_t:
            return "upleft"
        if near_l and near_b:
            return "dwleft"
        if near_r and near_t:
            return "upright"
        if near_r and near_b:
            return "dwright"
        if near_l:
            return "left"
        if near_r:
            return "right"
        if near_t:
            return "up"
        if near_b:
            return "down"
        return None

    def _face(self, dx: float, dy: float) -> None:
        if abs(dx) < DIR_DEAD_ZONE and abs(dy) < DIR_DEAD_ZONE:
            return
        ang = math.degrees(math.atan2(dy, dx))  # screen coordinates: y grows downwards
        sector = int(((ang + 22.5) % 360) // 45)
        cand = DIR8[sector]
        if not self.cfg.get("DIAGONAL_SPRITES", True):
            cand = {"dwright": "right", "dwleft": "left",
                    "upleft": "left", "upright": "right"}.get(cand, cand)
        if self.bank.walk_frames(cand):
            self.walk_dir = cand

    # ---------------- main loop ----------------
    def _tick(self) -> None:
        if not self._alive:
            return
        try:
            self._step()
            if self._tick_errors:
                log(f"[Gneko] recovered (after {self._tick_errors} consecutive failures)")
            self._tick_errors = 0
        except Exception:
            self._on_tick_error()
        if not self._alive or self._tick_halted:
            return
        try:
            self._after_id = self.root.after(self._next_interval(), self._tick)
        except Exception:
            pass

    def _on_tick_error(self) -> None:
        """One bad frame must not crash: log it, reset to a safe state; halt only if it never recovers."""
        self._tick_errors += 1
        try:
            import traceback
            text = traceback.format_exc()
        except Exception:
            text = ""
        now = time.monotonic()
        if now - self._last_err_log > 5:
            self._last_err_log = now
            log(f"[ERROR] tick\n{text}")
            try:
                _write_crash("tick", text)
            except Exception:
                pass
        # half-updated state is what breaks the next frame, so clear it first
        try:
            self.is_dragging = False
            self.is_chase_mode = False
            self.seeking_food = False
            self.trinket_phase = "none"
            self.perch_sitting = False
            self.carrying = False
            self.target_x = self.x
            self.target_y = self.y
            if self.state not in ACTION_STATES and self.state != STATE_FLUNG:
                self.state = STATE_IDLE
                self.idle_sub_state = IDLE_SUB_STATIC
                self.idle_timer = self._rand_idle()
        except Exception:
            pass
        if self._tick_errors >= 15:
            self._tick_halted = True
            try:
                self.say("something feels off...")
            except Exception:
                pass
            log("[FATAL] tick failed %d times in a row, animation loop halted; menu stays usable" % self._tick_errors)
            try:
                _write_crash("tick-halted", text)
            except Exception:
                pass

    def _step(self) -> None:
        now = time.perf_counter()
        dt = (now - self._last_tick) * 1000.0
        self._last_tick = now
        self.dt = max(1.0, min(dt, 140.0))
        self.k = self.dt / 30.0

        # track resolution and taskbar changes so the cat never gets stuck off-screen
        self._bounds_timer += self.dt
        if self._bounds_timer >= 2000:
            self._bounds_timer = 0.0
            try:
                nb = self._compute_bounds()
                if nb != self.bounds:
                    self.bounds = nb
                    self.clamp_position()
            except Exception:
                pass

        if self.spin_cooldown > 0:
            self.spin_cooldown = max(0.0, self.spin_cooldown - self.dt)
        if self.perch_cd > 0:
            self.perch_cd = max(0.0, self.perch_cd - self.dt)

        self._update_hunger()
        self._update_intimacy()
        self._update_away()

        mx, my = get_cursor_pos()
        laser_live = self.laser.update(self.dt, self.bounds, (mx, my))
        if laser_live:
            # in laser mode the prey in the cat's eyes is the red dot, not the cursor
            mx, my = self.laser.centre()
            if self.snack.active:
                # no time to eat while chasing the dot: put the fish away
                self.snack.stop()
                self.seeking_food = False
        else:
            food_live = self.snack.update(self.dt, self.bounds)
            # the dropped bead also has a lifetime and fades away on its own
            if self.trinket_phase == "none" and self.trinket.active:
                self.trinket.update(self.dt, self.bounds)
            if food_live:
                mx, my = self.snack.centre()
            elif self.seeking_food:
                self.seeking_food = False
        if self.last_mx is not None:
            moved = math.hypot(mx - self.last_mx, my - self.last_my)
            # instantaneous cursor speed (px/s), used to scale how eager the chase is
            self.mouse_vel = moved * 1000.0 / max(1.0, self.dt)
            # how long the cursor has been still: the cat slowly loses interest
            self.mouse_still = 0.0 if moved > 2 else self.mouse_still + self.dt
        if laser_live:
            self.mouse_vel = self.laser.speed
            self.mouse_still = 0.0
        self._dbg_dist = math.hypot(mx - self.x, my - self.y)
        self._poll_clicks()
        self._poll_hotkey()
        if self.net:
            self.net.send(self.x, self.y)
        self.bubble.tick()

        if self.state in ACTION_STATES:
            self._update_action()
        elif self.state == STATE_SPIN_ACTION:
            self._update_spin()
        elif self.state == STATE_FLUNG:
            self._update_fling()
        else:
            self._update_energy()
            self.chase_interest = max(0.0, self.chase_interest - self.cfg["INTEREST_DECAY_PER_TICK"] * self.k)
            # interest has a floor while you are nearby, so the cat does not give up after two steps
            if (self._dbg_dist < self.cfg["ROAM_TRIGGER_DIST"]
                    and self.energy > self.cfg["ENERGY_TIRED_THRESHOLD"]
                    and self.mouse_still < self.cfg["INTEREST_FLOOR_HOLD_MS"]):
                self.chase_interest = max(self.chase_interest,
                                          float(self.cfg["INTEREST_FLOOR"]))
            if laser_live:
                self._update_laser_chase(mx, my)
            elif self.snack.active:
                self._update_food_chase(mx, my)
            elif self.trinket_phase == "fetch":
                self._update_trinket_chase()
            elif self.trinket_phase == "carry":
                self._update_trinket_carry(mx, my)
            else:
                self._update_pet()
                self._update_perch(mx, my)
                self._update_avoid(mx, my)
                self._maybe_fetch_trinket()
                self._watch_foreground()
                self._update_sit(mx, my)
                self._check_mouse_nearby(mx, my)
            self._update_state_timers()
            if self.state == STATE_WALK:
                self._update_physics(mx, my)

        self.plugins.tick(self.dt)
        self._advance_animation()
        self._update_mouse_cursor()
        if self.drag_after_timer > 0:
            self.drag_after_timer = max(0.0, self.drag_after_timer - self.dt)

        self._render()
        if self.cfg["DEBUG_MODE"]:
            try:
                chase_tag = self.chase_sub_mode if self.is_chase_mode else "none"
                print(f"[Gneko] state={self.state}/{self.idle_sub_state} chase={chase_tag} "
                      f"d={self._dbg_dist:.0f} mvel={self.mouse_vel:.0f} still={self.mouse_still:.0f} catch={self.catch_count} "
                      f"interest={self.chase_interest:.0f} energy={self.energy:.0f} "
                      f"hunger={self.hunger:.0f} food={self.snack.active} "
                      f"intimacy={self.intimacy:.0f} trinket={self.trinket_phase} "
                      f"pos=({self.x:.0f},{self.y:.0f}) scale={self.scale}x fps~{1000 / max(self.dt, 1):.0f}")
            except Exception:
                pass
        self.last_mx, self.last_my = mx, my

    def _next_interval(self) -> int:
        if self.state in QUIET_STATES and not self.is_dragging:
            return int(self.cfg["LOOP_INTERVAL_IDLE"])
        return int(self.cfg["LOOP_INTERVAL"])

    def _poll_clicks(self) -> None:
        down = is_left_button_down()
        if down and not self._left_prev:
            self._on_click()
        self._left_prev = down

    def _on_click(self) -> None:
        if self.state == STATE_SLEEP:
            self.wake_up()
            return
        if not self.is_dragging:
            self.chase_interest = min(self.cfg["INTEREST_MAX"],
                                      self.chase_interest + self.cfg["INTEREST_PER_CLICK"])

    def _update_energy(self) -> None:
        if self.state == STATE_WALK and self.is_chase_mode:
            drain = self.cfg["ENERGY_DRAIN_PER_TICK"] * (2.2 if self.chase_sub_mode == CHASE_SUB_POUNCE else 1.0)
            self.energy -= drain * self.k
        elif self.state == STATE_SLEEP:
            self.energy += self.cfg["ENERGY_REGEN_SLEEP"] * self.k
        else:
            self.energy += self.cfg["ENERGY_REGEN_IDLE"] * self.k
        self.energy = max(0.0, min(float(self.cfg["ENERGY_MAX"]), self.energy))

    # ---------------- Little actions: flip / hop / stretch / dizzy ----------------
    def _action_progress(self) -> float:
        return max(0.0, min(1.0, self.action_t / max(1.0, self.action_dur)))

    def _start_action(self, state: str, duration_ms: float) -> None:
        self.state = state
        self.action_t = 0.0
        self.action_dur = max(1.0, float(duration_ms))
        self.action_mode = ACTION_MODE.get(state, "")
        self.frame_idx = 0
        self.anim_tick = 0.0
        self.is_chase_mode = False            # busy playing, ignore the cursor for now
        self.chase_sub_mode = CHASE_SUB_NORMAL

    def _end_action(self) -> None:
        if self.jump_active:
            self.y = self.jump_base_y
            self.jump_active = False
            self.clamp_position()
        self.state = STATE_IDLE
        self.idle_sub_state = IDLE_SUB_LOOK
        self.idle_timer = self._rand_idle()
        self.action_t = 0.0

    def _cancel_actions(self) -> None:
        """Clean up an action when it gets interrupted, so the window is never left floating."""
        self.perch_sitting = False
        if self.state in ACTION_STATES:
            self.state = STATE_IDLE
            self.idle_sub_state = IDLE_SUB_STATIC
            self.idle_timer = self._rand_idle()
        if self.jump_active:
            self.y = self.jump_base_y
            self.jump_active = False
            self.clamp_position()

    def _busy_with_action(self) -> bool:
        return (self.is_dragging or self.state in ACTION_STATES
                or self.state == STATE_SPIN_ACTION or self.state == STATE_FLUNG)

    def trigger_flip(self) -> None:
        if self._busy_with_action():
            return
        self._start_action(STATE_FLIP, self.cfg["FLIP_DURATION_MS"])
        self.say("Do a flip")

    def trigger_jump(self) -> None:
        if self._busy_with_action():
            return
        self.jump_base_y = self.y
        self.jump_active = True
        self._start_action(STATE_JUMP, self.cfg["JUMP_DURATION_MS"])
        self.say("Hop")

    def trigger_stretch(self) -> None:
        if self._busy_with_action():
            return
        self._start_action(STATE_STRETCH, self.cfg["STRETCH_DURATION_MS"])
        self.say("Streeetch")

    def trigger_dizzy(self) -> None:
        if self.is_dragging or self.state in ACTION_STATES:
            return
        self.jump_active = False
        self._start_action(STATE_DIZZY, self.cfg["DIZZY_DURATION_MS"])
        self.say("Dizzy...")

    def _try_random_action(self) -> bool:
        """Random little action while idling. True means this turn is taken."""
        flip = float(self.cfg["FLIP_CHANCE"])
        jump = flip + float(self.cfg["JUMP_CHANCE"])
        stretch = jump + float(self.cfg["STRETCH_CHANCE"])
        roll = random.random()
        if roll < flip:
            self.trigger_flip()
        elif roll < jump:
            self.trigger_jump()
        elif roll < stretch:
            self.trigger_stretch()
        else:
            return False
        return self.state in ACTION_STATES

    def _update_action(self) -> None:
        self.action_t += self.dt
        if self.state == STATE_JUMP:
            # parabola: takeoff -> apex -> back to the same spot
            hop = math.sin(self._action_progress() * math.pi) * float(self.cfg["JUMP_HEIGHT"])
            self.y = self.jump_base_y - hop
            self.clamp_position()
        if self.action_t >= self.action_dur:
            self._end_action()

    # ---------------- Laser pointer ----------------
    def toggle_laser(self) -> None:
        if not self.cfg.get("LASER_ENABLE", True):
            return
        if self.laser.active:
            self.stop_laser()
            return
        mx, my = get_cursor_pos()
        self.laser.start(float(mx), float(my))
        self.state = STATE_WALK
        self.is_chase_mode = True
        self.chase_sub_mode = CHASE_SUB_NORMAL
        self.chase_interest = float(self.cfg["INTEREST_MAX"])
        self.say("Laser pointer!")

    def stop_laser(self) -> None:
        if not self.laser.active:
            return
        self.laser.stop()
        self.is_chase_mode = False
        if self.state == STATE_WALK:
            self.state = STATE_IDLE
            self.idle_sub_state = IDLE_SUB_LOOK
            self.idle_timer = self._rand_idle()
        self.say("Aww, done")

    def _update_pet(self) -> None:
        """Mouse held still on the cat: first a purr, then a meow if you keep at it."""
        if self.state != STATE_PET or self.is_dragging:
            return
        self.pet_hold += self.dt
        if not self.purring:
            if self.pet_hold >= float(self.cfg.get("PET_PURR_MS", 600)):
                self.purring = True
                self.pet_count += 1
                self.chase_interest = min(float(self.cfg["INTEREST_MAX"]),
                                          self.chase_interest
                                          + float(self.cfg["INTEREST_PER_CLICK"]))
                self.say("purrr~")
                self._gain_intimacy(float(self.cfg["INTIMACY_PER_PURR"]), quiet=True)
                self.plugins.emit("pet")
        elif not self.pet_happy:
            if self.pet_hold >= float(self.cfg.get("PET_HAPPY_MS", 3800)):
                self.pet_happy = True
                self.say("meow~")

    # ---------------- feeding ----------------
    def feed(self) -> None:
        """Drop a little fish at the cursor; the cat walks over and eats it."""
        if not self.cfg.get("FEED_ENABLE", True):
            return
        if self.snack.active:
            self.snack.stop()
            self.seeking_food = False
        if self.hunger >= float(self.cfg.get("FEED_FULL_LINE", 95.0)):
            self.say("too full")
            return
        mx, my = get_cursor_pos()
        self.snack.start(float(mx), float(my))
        self.plugins.emit("feed", x=float(mx), y=float(my), hunger=self.hunger)

    # ---------------- Intimacy ----------------
    def _update_intimacy(self) -> None:
        """It fades when neglected, but slowly (default 5 per day)."""
        if not self.cfg.get("INTIMACY_ENABLE", True):
            return
        rate = float(self.cfg["INTIMACY_DECAY_PER_DAY"]) / 86400.0
        self.intimacy = max(0.0, self.intimacy - rate * (self.dt / 1000.0))

    def _gain_intimacy(self, amount: float, quiet: bool = False) -> None:
        if not self.cfg.get("INTIMACY_ENABLE", True) or amount <= 0:
            return
        before = self.intimacy
        self.intimacy = min(float(self.cfg["INTIMACY_MAX"]), before + float(amount))
        for key, msg in (("INTIMACY_TIER_1", "I like you more now"),
                         ("INTIMACY_TIER_2", "I will watch you work"),
                         ("INTIMACY_TIER_3", "I will bring you little things")):
            t = float(self.cfg[key])
            if before < t <= self.intimacy and not quiet:
                self.say(msg)
                log(f"[Gneko] intimacy unlocked {key}: {self.intimacy:.1f}")
                self.plugins.emit("tier_up", tier=key, value=self.intimacy)

    def _sit_chance(self) -> float:
        """The closer you are, the more often it curls up next to the cursor (was fixed 10%)."""
        base = float(self.cfg["SIT_ON_CURSOR_CHANCE"])
        if self.intimacy >= float(self.cfg["INTIMACY_TIER_1"]):
            base = max(base, 0.10 + 0.25 * self.intimacy / max(1.0, float(self.cfg["INTIMACY_MAX"])))
        return base

    def _watch_foreground(self) -> None:
        """Above 50: when you switch windows it walks over for a look."""
        if not self.cfg.get("INTIMACY_ENABLE", True):
            return
        if self.intimacy < float(self.cfg["INTIMACY_TIER_2"]):
            return
        self._fg_timer += self.dt
        if self._fg_timer < 900:
            return
        self._fg_timer = 0.0
        try:
            rect = foreground_window_rect(int(getattr(self, "hwnd", 0) or 0))
        except Exception:
            rect = None
        if not rect or rect == self._fg_rect:
            return
        self._fg_rect = rect
        if self.state not in (STATE_IDLE, STATE_WALK) or self.is_chase_mode or self.is_dragging:
            return
        if self.snack.active or self.laser.active or self.trinket_phase != "none":
            return
        x0, y0, x1, y1 = rect
        bx0, by0, bx1, by1 = self.bounds
        tx = max(float(bx0 + 4), min(float(x1 - 45), float(bx1 - self.pet_w - 4)))
        ty = max(float(by0 + 4), min(float(y1 - 50), float(by1 - self.pet_h - 4)))
        if math.hypot(tx - self.x, ty - self.y) < 40:
            return
        self.target_x, self.target_y = tx, ty
        self.state = STATE_WALK

    def _maybe_fetch_trinket(self) -> None:
        """Above 80: now and then it fetches a little bead from the screen edge."""
        if self.trinket_cd > 0:
            self.trinket_cd = max(0.0, self.trinket_cd - self.dt)
            return
        if not self.cfg.get("INTIMACY_ENABLE", True):
            return
        if self.intimacy < float(self.cfg["INTIMACY_TIER_3"]):
            return
        if self.state != STATE_IDLE or self.is_chase_mode or self.is_dragging:
            return
        if self.snack.active or self.laser.active or self.trinket.active:
            return
        if random.random() > 0.08 * (self.dt / 1000.0):     # roughly once a minute
            return
        x0, y0, x1, y1 = self.bounds
        side_x = x0 + 10 if random.random() < 0.5 else x1 - 26
        py = random.randint(y0 + 40, max(y0 + 41, y1 - 70))
        self.trinket.start(float(side_x), float(py))
        self.trinket.life = float(self.cfg.get("TRINKET_LIFETIME_SEC", 9.0)) * 6
        self.trinket_phase = "fetch"
        self.state = STATE_WALK
        self.say("Off to grab something")

    def _update_trinket_chase(self) -> None:
        tx, ty = self.trinket.centre()
        self._break_sit()
        if self.state in (STATE_IDLE, STATE_PET, STATE_SCRATCH, STATE_GROOM):
            self.state = STATE_WALK
        self.target_x, self.target_y = float(tx), float(ty)
        if math.hypot(tx - self.x, ty - self.y) <= 16.0:
            self.trinket.stop()
            self.trinket_phase = "carry"
            self.carrying = True
            self.say("Got it")

    def _update_trinket_carry(self, mx: int, my: int) -> None:
        self._break_sit()
        if self.state in (STATE_IDLE, STATE_PET, STATE_SCRATCH, STATE_GROOM):
            self.state = STATE_WALK
        self.target_x, self.target_y = float(mx) + 10.0, float(my) + 22.0
        if math.hypot(mx - self.x, my - self.y) <= 36.0:
            self.carrying = False
            self.trinket_phase = "none"
            self.trinket.start(float(mx) + 14.0, float(my) + 18.0)
            self.trinket.life = float(self.cfg.get("TRINKET_LIFETIME_SEC", 9.0))
            self.trinket_cd = float(self.cfg["TRINKET_COOLDOWN_MS"])
            self._gain_intimacy(float(self.cfg["INTIMACY_PER_TRINKET"]), quiet=True)
            self.say("For you")
            if self.state == STATE_WALK:
                self.state = STATE_IDLE
                self.idle_sub_state = IDLE_SUB_LOOK
                self.idle_timer = 900
            self.save()

    def _intimacy_note(self) -> str:
        if not self.cfg.get("INTIMACY_ENABLE", True):
            return "disabled (INTIMACY_ENABLE=false)"
        got: List[str] = []
        nxt = None
        for key, name in (("INTIMACY_TIER_1", "clingy"), ("INTIMACY_TIER_2", "watches you"),
                          ("INTIMACY_TIER_3", "brings trinkets")):
            t = float(self.cfg[key])
            if self.intimacy >= t:
                got.append(name)
            elif nxt is None:
                nxt = (t, name)
        if nxt is None:
            return "all unlocked: " + " · ".join(got)
        gap = nxt[0] - self.intimacy
        if got:
            return "unlocked: " + " · ".join(got) + f"   next <{nxt[1]}> in {gap:.0f}"
        return f"{gap:.0f} more to unlock <{nxt[1]}>"

    def _update_hunger(self) -> None:
        """Hunger drains slowly; a very hungry cat starts begging."""
        rate = float(self.cfg["HUNGER_DECAY_PER_MIN"]) / 60.0
        self.hunger = max(0.0, min(float(self.cfg["HUNGER_MAX"]),
                                   self.hunger - rate * (self.dt / 1000.0)))
        if self.hunger < float(self.cfg["HUNGER_LOW"]):
            self._hunger_say += self.dt
            if self._hunger_say >= float(self.cfg.get("HUNGER_SAY_MS", 9000)):
                self._hunger_say = 0.0
                self.say("hungry...")
        else:
            self._hunger_say = 0.0

    def _break_sit(self) -> None:
        """Get up first: a cat pinned beside the cursor would never reach dinner."""
        if self.state in (STATE_SIT_ON_CURSOR, STATE_SIT_APPROACH):
            self.sit_timer = 0.0
            self.state = STATE_WALK
            self.idle_sub_state = IDLE_SUB_LOOK

    def _update_food_chase(self, fx: int, fy: int) -> None:
        """Spot the fish and head straight for it; the speed boost lives in _update_physics."""
        if self.state == STATE_SLEEP:
            self.state = STATE_IDLE
            self.idle_sub_state = IDLE_SUB_LOOK
        self.seeking_food = True
        self._break_sit()
        if self.state in (STATE_IDLE, STATE_PET, STATE_SCRATCH, STATE_GROOM):
            self.state = STATE_WALK
        self.target_x, self.target_y = float(fx), float(fy)
        if math.hypot(fx - self.x, fy - self.y) <= float(self.cfg["FEED_EAT_DIST"]):
            self._on_eat()

    def _on_eat(self) -> None:
        if not self.snack.active:
            return
        self.snack.stop()
        self.seeking_food = False
        gain = float(self.cfg["FEED_HUNGER_GAIN"])
        if self.hunger <= float(self.cfg["HUNGER_LOW"]):
            gain *= 1.2          # a starving cat enjoys it a bit more
        self.hunger = min(float(self.cfg["HUNGER_MAX"]), self.hunger + gain)
        self.feed_count += 1
        self.chase_interest = min(float(self.cfg["INTEREST_MAX"]),
                                  self.chase_interest + float(self.cfg["INTEREST_PER_CLICK"]))
        self.say("yum!")
        if self.state == STATE_WALK:
            self.state = STATE_IDLE
            self.idle_sub_state = IDLE_SUB_LOOK
            self.idle_timer = 700
        self.trigger_jump()
        self._gain_intimacy(float(self.cfg["INTIMACY_PER_FEED"]))
        self.plugins.emit("eat", hunger=self.hunger, feed_count=self.feed_count)
        self.save()

    def _update_laser_chase(self, mx: int, my: int) -> None:
        """The dot is the prey: ignore energy and interest decay, just chase it."""
        self.chase_interest = float(self.cfg["INTEREST_MAX"])
        # the catch cooldown is only decremented in _check_mouse_nearby, which laser mode skips
        if self.catch_cooldown > 0:
            self.catch_cooldown = max(0.0, self.catch_cooldown - self.dt)
        if self.state == STATE_SLEEP:
            self.state = STATE_IDLE
            self.idle_sub_state = IDLE_SUB_LOOK
        self._break_sit()
        if self.state in (STATE_IDLE, STATE_PET, STATE_SCRATCH):
            self.state = STATE_WALK
        if self.state == STATE_WALK:
            self.is_chase_mode = True
            # no coy behaviour here: SHY backs off and FOLLOW trails, so it would never catch
            self.chase_sub_mode = CHASE_SUB_NORMAL

    def _update_spin(self) -> None:
        self.spin_timer -= self.dt
        self.spin_angle += self.cfg["SPIN_ACTION_ANGULAR_SPEED"] * (self.dt / 1000.0)
        r = float(self.cfg["SPIN_ACTION_RADIUS"])
        self.x = self.spin_cx + r * math.cos(self.spin_angle)
        self.y = self.spin_cy + r * math.sin(self.spin_angle)
        self.clamp_position()
        self._face(-math.sin(self.spin_angle), math.cos(self.spin_angle))
        if self.spin_timer <= 0:
            self.state = STATE_IDLE
            self.idle_sub_state = IDLE_SUB_STATIC
            self.idle_timer = self._rand_idle()
            self.spin_cooldown = float(self.cfg["SPIN_ACTION_COOLDOWN_MS"])

    def _update_avoid(self, mx: int, my: int) -> None:
        if self.state in (STATE_SLEEP, STATE_PET, STATE_SCRATCH, STATE_AVOID,
                          STATE_SIT_ON_CURSOR, STATE_SIT_APPROACH, STATE_SPIN_ACTION,
                          STATE_PLAY) or self.is_dragging:
            return
        d = math.hypot(mx - self.x, my - self.y)
        if d > self.cfg["AVOID_TRIGGER_MAX_DIST"]:
            return
        speed = math.hypot(mx - self.last_mx, my - self.last_my)
        if speed < self.cfg["AVOID_TRIGGER_SPEED"]:
            return
        nx, ny = -(my - self.y), (mx - self.x)
        ln = math.hypot(nx, ny)
        if ln < 0.01:
            nx, ny = random.choice([(1, 0), (-1, 0), (0, 1), (0, -1)])
        else:
            nx, ny = nx / ln, ny / ln
        if random.random() > 0.5:
            nx, ny = -nx, -ny
        self.state = STATE_AVOID
        self.avoid_timer = float(self.cfg["AVOID_DURATION"])
        self.avoid_dir_x, self.avoid_dir_y = nx, ny

    def _update_sit(self, mx: int, my: int) -> None:
        tx = mx + self.cfg["SIT_OFFSET_X"]
        ty = my + self.cfg["SIT_OFFSET_Y"]
        if self.state == STATE_SIT_APPROACH:
            dx, dy = tx - self.x, ty - self.y
            dist = math.hypot(dx, dy)
            self._face(dx, dy)
            if dist < 6.0:
                self.state = STATE_SIT_ON_CURSOR
                self.sit_timer = float(self.cfg["SIT_MAX_DURATION"])
                self.say("sitting down")
            elif dist > 0.1:
                step = float(self.cfg["SIT_MOVE_SPEED"]) * self.k
                self.x += dx / dist * step
                self.y += dy / dist * step
                self.clamp_position()
        elif self.state == STATE_SIT_ON_CURSOR:
            self.sit_timer -= self.dt
            cursor_speed = math.hypot(mx - self.last_mx, my - self.last_my)
            if cursor_speed > self.cfg["SIT_BREAKAWAY_SPEED"] or self.sit_timer <= 0:
                self.state = STATE_IDLE
                self.idle_sub_state = IDLE_SUB_LOOK
                self.idle_timer = random.randint(800, 1600)
            else:
                self.x = float(tx)
                self.y = float(ty)
                self.clamp_position()
        elif self.state == STATE_AVOID:
            self.avoid_timer -= self.dt
            spd = self.cfg["BASE_SPEED"] * self.cfg["AVOID_SPEED_MULT"] * self.k
            self.x += self.avoid_dir_x * spd
            self.y += self.avoid_dir_y * spd
            self._face(self.avoid_dir_x, self.avoid_dir_y)
            self.clamp_position()
            if self.avoid_timer <= 0:
                self.state = STATE_IDLE
                self.idle_sub_state = IDLE_SUB_LOOK
                self.idle_timer = random.randint(700, 1400)

    def _check_mouse_nearby(self, mx: int, my: int) -> None:
        if self.state in (STATE_SLEEP, STATE_PET, STATE_SCRATCH, STATE_AVOID,
                          STATE_SIT_ON_CURSOR, STATE_SIT_APPROACH, STATE_SPIN_ACTION,
                          STATE_PLAY, STATE_FLUNG, STATE_PERCH,
                          STATE_PERCH_FALL) or self.is_dragging:
            self.is_chase_mode = False
            return
        if not self.cfg["MULTICAT_CHASE_ENABLE"]:
            self.is_chase_mode = False
            return
        if self.catch_cooldown > 0:
            self.catch_cooldown = max(0.0, self.catch_cooldown - self.dt)

        dist = math.hypot(mx - self.x, my - self.y)
        ratio = self.chase_interest / max(1, self.cfg["INTEREST_MAX"])
        trigger = self.cfg["CHASE_TRIGGER_DIST"] + ratio * self.cfg["CHASE_TRIGGER_BOOST_MAX"]
        # a cursor flicking past makes the cat want to chase more (capped, it does not grow forever)
        vel_gain = min(self.mouse_vel / 1200.0, 1.0) * self.cfg["CHASE_MOUSE_VEL_TRIGGER_GAIN"]
        trigger *= 1.0 + vel_gain
        if dist < self.cfg["ROAM_TRIGGER_DIST"] and self.mouse_vel > 400:
            self.chase_interest = min(
                float(self.cfg["INTEREST_MAX"]),
                self.chase_interest + self.cfg["CHASE_MOUSE_VEL_INTEREST_GAIN"] * self.k)
        exit_dist = trigger + self.cfg["CHASE_HYSTERESIS_GAP"]
        if self.energy <= self.cfg["ENERGY_TIRED_THRESHOLD"]:
            self.is_chase_mode = False
            return
        if not self.is_chase_mode and dist < trigger:
            self.is_chase_mode = True
            self.state = STATE_WALK
            self.chase_sub_mode = self._select_chase_sub()
            self.chase_mode_timer = random.randint(self.cfg["CHASE_MODE_HOLD_MIN"],
                                                   self.cfg["CHASE_MODE_HOLD_MAX"])
            if self.chase_sub_mode == CHASE_SUB_POUNCE:
                self.pounce_timer = float(self.cfg["CHASE_MODE_POUNCE_DURATION"])
        elif self.is_chase_mode and dist > exit_dist:
            # when it cannot catch up, stare for a while instead of turning away
            self.is_chase_mode = False
            self.state = STATE_IDLE
            self.idle_sub_state = IDLE_SUB_LOOK
            self.idle_timer = random.randint(500, 1100)
        elif (self.is_chase_mode
              and self.chase_interest < self.cfg["CHASE_BORED_INTEREST"]
              and self.mouse_still > self.cfg["CHASE_BORED_STILL_MS"]):
            # if the cursor never moves and interest is gone, stop staring
            self.is_chase_mode = False
            self.state = STATE_IDLE
            self.idle_sub_state = IDLE_SUB_STATIC
            self.idle_timer = self._rand_idle()
            self._pick_dest()

    def _select_chase_sub(self) -> str:
        # only right after a catch, or when tired, does it keep a coy distance
        if self.catch_cooldown > 0 or self.energy < self.cfg["ENERGY_TIRED_THRESHOLD"] * 1.8:
            return CHASE_SUB_SHY
        interest = self.chase_interest
        if interest >= self.cfg["CHASE_MODE_POUNCE_TRIGGER_INTEREST"]:
            roll = random.random()
            return CHASE_SUB_POUNCE if roll < 0.35 else (CHASE_SUB_NORMAL if roll < 0.65 else CHASE_SUB_FOLLOW)
        if interest >= 35:
            return CHASE_SUB_NORMAL if random.random() < 0.5 else CHASE_SUB_FOLLOW
        return CHASE_SUB_SHY

    def _on_catch(self) -> None:
        if self.laser.active:
            # laser: the dot gets knocked away and dragged back by the mouse, the cat keeps
            # chasing; after enough catches the round is over and the cat rests
            self.catch_count += 1
            self.laser.catches += 1
            self.chase_mode_timer = 0.0
            self._gain_intimacy(float(self.cfg["INTIMACY_PER_CATCH"]), quiet=True)
            self.plugins.emit("catch", kind="laser")
            self.say("Got it")
            if self.laser.catches >= max(1, int(self.cfg.get("LASER_MAX_CATCH", 6))):
                self.stop_laser()
                self.catch_cooldown = float(self.cfg["CHASE_CATCH_COOLDOWN"])
                if self.bank.play:
                    self.state = STATE_PLAY
                    self.play_timer = 620.0
                else:
                    self.state = STATE_IDLE
                    self.idle_sub_state = IDLE_SUB_STATIC
                    self.idle_timer = 600
                return
            self.catch_cooldown = float(self.cfg["CHASE_CATCH_COOLDOWN"])
            self.laser.knock(self.x + self.pet_w / 2.0, self.y + self.pet_h / 2.0)
            self.state = STATE_WALK
            self.is_chase_mode = True
            return
        """Caught up with the cursor - celebrate for a moment."""
        self.catch_cooldown = float(self.cfg["CHASE_CATCH_COOLDOWN"])
        self.catch_count += 1
        self.chase_interest = min(self.chase_interest,
                                  float(self.cfg["INTEREST_MAX"]) * 0.55)
        self.chase_mode_timer = 0.0
        if self.bank.play:
            self.state = STATE_PLAY
            self.play_timer = 620.0
        else:
            self.state = STATE_IDLE
            self.idle_sub_state = IDLE_SUB_STATIC
            self.idle_timer = 600
        self.say("got you")
        self._gain_intimacy(float(self.cfg["INTIMACY_PER_FOLLOW"]), quiet=True)
        self.plugins.emit("catch", kind="cursor")

    def _update_state_timers(self) -> None:
        if self.state == STATE_PET and self.stun_timer > 0:
            self.stun_timer -= self.dt
            if self.stun_timer <= 0:
                self.stun_timer = 0.0
                self.state = STATE_IDLE
                self.idle_sub_state = IDLE_SUB_LOOK
                self.idle_timer = self._rand_idle()
                if self._dizzy_after_stun:
                    self._dizzy_after_stun = False
                    if random.random() < float(self.cfg["DIZZY_AFTER_FLING_CHANCE"]):
                        self.trigger_dizzy()
        if self.state == STATE_IDLE:
            self._tick_idle()
        elif self.state == STATE_GROOM:
            self.groom_timer -= self.dt
            if self.groom_timer <= 0:
                self.state = STATE_IDLE
                self.idle_sub_state = IDLE_SUB_STATIC
                self.idle_timer = self._rand_idle()
        elif self.state == STATE_SLEEP:
            self.sleep_timer -= self.dt
            if self.sleep_timer <= 0:
                self.state = STATE_IDLE
                self.idle_sub_state = IDLE_SUB_STATIC
                self.idle_timer = self._rand_idle()
        elif self.state == STATE_PLAY:
            self.play_timer -= self.dt
            if self.play_timer <= 0:
                self.state = STATE_IDLE
                self.idle_sub_state = IDLE_SUB_LOOK
                self.idle_timer = random.randint(800, 1600)
        elif self.state == STATE_SCRATCH:
            self.scratch_timer -= self.dt
            if self.scratch_timer <= 0:
                self.state = STATE_WALK
                if not self.is_chase_mode:
                    self._pick_dest()

    def _update_away(self) -> None:
        """When you step away the cat naps; when you come back it wakes and stretches."""
        if not IS_WIN or not self.cfg.get("IDLE_AWARE_ENABLE", True):
            return
        self._idle_probe += self.dt
        if self._idle_probe < 1000.0:
            return
        self._idle_probe = 0.0
        sec = get_idle_seconds()
        if sec is None:
            return
        self._idle_sec = sec
        away = sec >= float(self.cfg["IDLE_SLEEP_SEC"])
        if away and not self._away:
            self._away = True
            log(f"[Gneko] no input for {sec:.0f}s, the cat goes to sleep")
            self.plugins.emit("away")
            if self.state == STATE_PERCH:
                self._perch_leave()
        elif not away and self._away:
            self._away = False
            log("[Gneko] user is back, waking the cat")
            self.plugins.emit("back")
            if self.state == STATE_SLEEP:
                self.state = STATE_IDLE
                self.idle_sub_state = IDLE_SUB_LOOK
                self.idle_timer = float(self.cfg["SLEEP_SCARE_IDLE_TIME"])
                self.idle_static_timer = 0.0
                self.say("You are back")
                self.trigger_stretch()
            return
        # still away: it may have woken up on its own timers, tuck it back in
        if self._away and self.state in (STATE_IDLE, STATE_GROOM, STATE_WALK):
            if self.bank.sleep:
                self.is_chase_mode = False
                self.state = STATE_SLEEP
                self.sleep_timer = float(self.cfg["SLEEP_DURATION"]) * 4

    def _tick_idle(self) -> None:
        # while idling, alternate between awake / mati and occasionally mati3
        if self.idle_sub_state in (IDLE_SUB_STATIC, IDLE_SUB_LOOK):
            self.idle_static_timer += self.dt
            if self.idle_static_timer >= self.idle_static_swap:
                self.idle_static_timer = 0.0
                self.idle_use_awake = not self.idle_use_awake
                self.idle_static_swap = random.randint(self.cfg["IDLE_STATIC_SWAP_MIN"],
                                                       self.cfg["IDLE_STATIC_SWAP_MAX"])
        self.idle_timer -= self.dt
        if self.idle_timer > 0:
            return

        roll = random.random()
        sleep_bonus = self.cfg["TIRED_SLEEP_BOOST"] if self.energy <= self.cfg["ENERGY_TIRED_THRESHOLD"] else 0.0
        if self.bank.groom and roll < self.cfg["GROOM_CHANCE"]:
            self.state = STATE_GROOM
            self.groom_timer = float(self.cfg["GROOM_DURATION"])
            return
        if self.bank.sleep and roll < self.cfg["GROOM_CHANCE"] + self.cfg["SLEEP_CHANCE"] + sleep_bonus:
            self.state = STATE_SLEEP
            self.sleep_timer = float(self.cfg["SLEEP_DURATION"])
            self.say("zZ")
            return
        if self.bank.play and random.random() < self.cfg["PLAY_CHANCE"]:
            self.state = STATE_PLAY
            self.play_timer = float(self.cfg["PLAY_DURATION"])
            self.say("can't catch me")
            return
        if self.spin_cooldown <= 0 and random.random() < self.cfg["SPIN_ACTION_RANDOM_CHANCE"]:
            self.trigger_spin_action()
            return
        if self._try_random_action():
            return
        if self._maybe_perch():
            return

        mx, my = get_cursor_pos()
        dist = math.hypot(mx - self.x, my - self.y)
        if dist < 240 and random.random() < self._sit_chance():
            self.state = STATE_SIT_APPROACH
            return

        self.idle_sub_state = IDLE_SUB_STATIC if random.random() < self.cfg["PROB_IDLE_STATIC"] else IDLE_SUB_LOOK
        self.idle_timer = self._rand_idle()
        self._pick_dest()
        if random.random() < float(self.cfg["IDLE_START_WALK_CHANCE"]):
            self.state = STATE_WALK

    def perch_enabled(self) -> bool:
        return bool(self.cfg.get("WINDOW_PERCH_ENABLE", True))

    def toggle_perch(self) -> None:
        on = not self.perch_enabled()
        self.cfg["WINDOW_PERCH_ENABLE"] = on
        if not on and self.state in (STATE_PERCH, STATE_PERCH_FALL):
            self._perch_leave()
        self.say("Climbing windows" if on else "No window climbing")
        self.save()

    def _perch_candidate(self):
        """Pick a window to stand on: the foreground one, big enough, not hugging the screen edge."""
        if not IS_WIN:
            return 0, None
        hwnd = foreground_hwnd()
        if not hwnd or hwnd == int(getattr(self, "hwnd", 0) or 0):
            return 0, None
        rect = window_rect(hwnd)
        if not rect:
            return 0, None
        x0, y0, x1, y1 = rect
        bx0, by0, bx1, by1 = self.bounds
        if x1 - x0 < self.pet_w * 2 or y1 - y0 < 120:
            return 0, None
        # the title bar is the strip the cat stands on; skip it if there is no room above
        if y0 <= by0 + 4 or y0 >= by1 - self.pet_h * 2:
            return 0, None
        return hwnd, rect

    def _maybe_perch(self) -> bool:
        """Sometimes climb onto the window you are working in; True means it took over this beat."""
        if not self.perch_enabled() or not IS_WIN or self.perch_cd > 0:
            return False
        if random.random() >= float(self.cfg["WINDOW_PERCH_CHANCE"]):
            return False
        if self.is_dragging or self.is_chase_mode or self.laser.active or self.snack.active:
            return False
        hwnd, rect = self._perch_candidate()
        if not rect:
            self.perch_cd = 6000.0          # nothing to climb on: try again later
            return False
        x0, y0, x1, y1 = rect
        tx = max(float(x0) + 4, min(float(x1 - self.pet_w - 4), self.x))
        ty = max(float(self.bounds[1]), float(y0) - self.pet_h)
        self.perch_hwnd = hwnd
        self.perch_rect = rect
        self.perch_sitting = False
        self.perch_timer = 0.0
        self.perch_probe = 0.0
        self.perch_shuffle = 0.0
        self.target_x, self.target_y = tx, ty
        self.state = STATE_PERCH
        return True

    def _perch_arrive(self) -> None:
        self.perch_sitting = True
        self.perch_timer = random.randint(int(self.cfg["WINDOW_PERCH_SIT_MIN_MS"]),
                                          int(self.cfg["WINDOW_PERCH_SIT_MAX_MS"]))
        self.perch_shuffle = float(random.randint(1200, 3200))
        self.x, self.y = self.target_x, self.target_y
        self.say("Up here")
        self.plugins.emit("perch", hwnd=int(self.perch_hwnd or 0))

    def _perch_leave(self) -> None:
        """Step off the bar: fall down with gravity, land with a bump."""
        self.perch_sitting = False
        self.perch_hwnd = 0
        self.perch_rect = None
        self.perch_cd = float(self.cfg["WINDOW_PERCH_COOLDOWN_MS"])
        self.fall_vy = 0.0
        if self.state in (STATE_PERCH,):
            self.state = STATE_PERCH_FALL

    def _update_perch(self, mx: int, my: int) -> None:
        if self.state == STATE_PERCH_FALL:
            self.fall_vy += float(self.cfg["WINDOW_PERCH_GRAVITY"]) * self.dt / 1000.0
            self.y += self.fall_vy * self.dt / 1000.0
            self._face(0.0, 1.0)
            x0, y0, x1, y1 = self.bounds
            if self.y >= y1 - self.pet_h:
                self.y = float(y1 - self.pet_h)
                self.fall_vy = 0.0
                self.state = STATE_PET
                self.stun_timer = float(self.cfg["FLING_STUN_MS"])
                self._dizzy_after_stun = True
                self.say("Ouch")
            return
        if self.state != STATE_PERCH:
            return

        self.perch_probe += self.dt
        if self.perch_probe >= 400.0:
            self.perch_probe = 0.0
            # the window has to stay foreground: switch windows and the cat hops off
            if foreground_hwnd() != self.perch_hwnd:
                self._perch_leave()
                return
            rect = window_rect(self.perch_hwnd)
            if not rect:
                self._perch_leave()
                return
            self.perch_rect = rect

        if not self.perch_rect:
            self._perch_leave()
            return
        x0, y0, x1, y1 = self.perch_rect
        self.target_x = max(float(x0) + 4, min(float(x1 - self.pet_w - 4), self.target_x))
        self.target_y = max(float(self.bounds[1]), float(y0) - self.pet_h)

        if self.perch_sitting:
            # ride the window: snap to the bar, the window may be dragged around
            self.x, self.y = self.target_x, self.target_y
            self.perch_shuffle -= self.dt
            if self.perch_shuffle <= 0:
                self.perch_shuffle = float(random.randint(1600, 3600))
                self.target_x = float(random.randint(int(x0) + 4,
                                                     max(int(x0) + 4, int(x1 - self.pet_w - 4))))
            self.perch_timer -= self.dt
            if self.perch_timer <= 0:
                self._perch_leave()
            return

        dx, dy = self.target_x - self.x, self.target_y - self.y
        dist = math.hypot(dx, dy)
        if dist <= 2.0:
            self._perch_arrive()
            return
        step = float(self.cfg["BASE_SPEED"]) * float(self.cfg["WINDOW_PERCH_SPEED_MULT"]) * self.k
        step = min(step, dist)
        self._face(dx, dy)
        self.x += dx / dist * step
        self.y += dy / dist * step

    def _pick_dest(self) -> None:
        x0, y0, x1, y1 = self.bounds
        if self.cfg.get("MEANDER_MODE", True):
            md = int(self.cfg["MEANDER_MAX_TARGET_DIST"])
            tx = self.x + random.randint(-md, md)
            ty = self.y + random.randint(-md, md)
        else:
            tx = random.randint(x0, max(x0, x1 - self.pet_w))
            ty = random.randint(y0, max(y0, y1 - self.pet_h))
        self.target_x = float(max(x0, min(tx, x1 - self.pet_w)))
        self.target_y = float(max(y0, min(ty, y1 - self.pet_h)))

    # ---------------- movement ----------------
    def _update_physics(self, mx: int, my: int) -> None:
        k = self.k
        if self._avoid_peer_cat():
            return

        if self.is_chase_mode:
            self._erase_dest_marker()
            dist_m = math.hypot(mx - self.x, my - self.y)
            # sub-modes are sticky: re-rolled only every so often, so the path does not jitter
            self.chase_mode_timer -= self.dt
            if self.chase_mode_timer <= 0:
                self.chase_sub_mode = self._select_chase_sub()
                self.chase_mode_timer = random.randint(self.cfg["CHASE_MODE_HOLD_MIN"],
                                                       self.cfg["CHASE_MODE_HOLD_MAX"])
                if self.chase_sub_mode == CHASE_SUB_POUNCE:
                    self.pounce_timer = float(self.cfg["CHASE_MODE_POUNCE_DURATION"])
            # distance drives speed: the farther away, the harder it chases
            ramp = max(1.0, float(self.cfg["CHASE_SPEED_RAMP_DIST"]))
            speed_mult = 1.0 + min(dist_m / ramp, 1.0) * (self.cfg["CHASE_MAX_SPEED_MULT"] - 1.0)
            if self.chase_sub_mode == CHASE_SUB_POUNCE:
                self.pounce_timer -= self.dt
                speed_mult = min(self.cfg["CHASE_MAX_SPEED_MULT"] * 1.2, speed_mult * 1.25)
                self.target_x, self.target_y = float(mx), float(my)
                if self.pounce_timer <= 0:
                    self.chase_sub_mode = CHASE_SUB_NORMAL
            elif self.chase_sub_mode == CHASE_SUB_FOLLOW:
                min_d = self.cfg["CHASE_MODE_FOLLOW_DIST_MIN"]
                max_d = self.cfg["CHASE_MODE_FOLLOW_DIST_MAX"]
                if dist_m > 0.1:
                    hold = min_d * 0.8
                    if dist_m > hold:
                        # close in to `hold` and stay there
                        self.target_x = mx - (mx - self.x) / dist_m * hold
                        self.target_y = my - (my - self.y) / dist_m * hold
                    else:
                        # close enough: stand and wait instead of bouncing back
                        self.target_x, self.target_y = self.x, self.y
                speed_mult *= 0.85
            elif self.chase_sub_mode == CHASE_SUB_SHY:
                shy = self.cfg["CHASE_MODE_SHY_BACKOFF_DIST"]
                if 0.1 < dist_m < shy:
                    # back off to the shy ring and stop there instead of bouncing
                    self.target_x = mx + (self.x - mx) / dist_m * shy
                    self.target_y = my + (self.y - my) / dist_m * shy
                else:
                    self.target_x, self.target_y = float(mx), float(my)
                speed_mult *= 0.7
            else:
                # the dot moves fast, so no target smoothing here: aim straight at it
                smooth = 1.0 if self.laser.active else self.cfg["CHASE_SMOOTH_FACTOR"]
                self.target_x += (mx - self.target_x) * smooth
                self.target_y += (my - self.target_y) * smooth

            dist = math.hypot(self.target_x - self.x, self.target_y - self.y)
            slow = max(0.05, dist / self.cfg["CHASE_SLOW_DOWN_DIST"]) if dist < self.cfg["CHASE_SLOW_DOWN_DIST"] else 1.0
            if self.laser.active:
                # chasing the dot: no slow-down, plus a boost, otherwise it never gets caught
                speed_mult *= float(self.cfg.get("LASER_CHASE_SPEED_MULT", 3.0))
                slow = 1.0
            # pounce: once it reaches the cursor it 'catches' it, celebrates briefly, then chases on
            # a dot outrunning the cat can never be caught: use a wider catch radius here
            catch_dist = max(float(self.cfg["CHASE_CATCH_DIST"]),
                             26.0 if self.laser.active else 0.0)
            if (self.chase_sub_mode != CHASE_SUB_SHY and self.catch_cooldown <= 0
                    and dist_m <= catch_dist):
                self._on_catch()
                return
        else:
            self._draw_dest_marker()
            slow = 1.0
            speed_mult = 1.0
            if self.seeking_food:
                # a fish on the floor: trot over, no idle stops on the way
                speed_mult = float(self.cfg["FEED_CHASE_SPEED_MULT"])

        if self.hunger <= float(self.cfg["HUNGER_WEAK"]):
            speed_mult *= 0.6          # starving: weak legs

        dx = self.target_x - self.x
        dy = self.target_y - self.y
        dist = math.hypot(dx, dy)
        self._face(dx, dy)

        if dist > 2.0:
            base = self.cfg["BASE_SPEED"] + random.uniform(-self.cfg["SPD_VARIATION"], self.cfg["SPD_VARIATION"])
            base = max(self.cfg["CHASE_MIN_SPEED"], min(base, 3.2))
            self.spd_now = base * slow * speed_mult * k
            self.x += dx / dist * self.spd_now
            self.y += dy / dist * self.spd_now
            if not self.is_chase_mode and not self.seeking_food:
                if random.random() < self.cfg["MEANDER_PAUSE_CHANCE"]:
                    if random.random() < 0.45:
                        self.state = STATE_IDLE
                        self.idle_timer = random.randint(500, 1300)
                        self.idle_sub_state = IDLE_SUB_LOOK
                    else:
                        self._pick_dest()
                elif random.random() < self.cfg["WALK_PAUSE_CHANCE"]:
                    self.state = STATE_IDLE
                    self.idle_timer = random.randint(600, 1400)
                    self.idle_sub_state = IDLE_SUB_LOOK
        else:
            self.state = STATE_IDLE
            self.idle_sub_state = IDLE_SUB_STATIC
            self.idle_timer = self._rand_idle()

        self.clamp_position()
        edge = self.edge_direction()
        if edge and random.random() < self.cfg["EDGE_SCRATCH_CHANCE"] * 0.02 * k:
            self.state = STATE_SCRATCH
            self.scratch_timer = float(self.cfg["SCRATCH_DELAY"])

    def _avoid_peer_cat(self) -> bool:
        """Return True when another cat took over the target, so this frame skips normal pathing."""
        if not self.net or not self.cfg["MULTICAT_CHASE_ENABLE"]:
            return False
        peers = self.net.peers_list()
        if not peers:
            return False
        best, best_d = None, float("inf")
        for ox, oy in peers:
            d = math.hypot(ox - self.x, oy - self.y)
            if d < best_d:
                best_d, best = d, (ox, oy)
        if best is None or best_d > self.cfg["MULTICAT_SEE_DIST"]:
            return False
        ox, oy = best
        if 0.1 < best_d < self.cfg["MULTICAT_FLEE_DIST"]:
            self.target_x = self.x + (self.x - ox) / best_d * 70
            self.target_y = self.y + (self.y - oy) / best_d * 70
            self._face(self.target_x - self.x, self.target_y - self.y)
            return True
        if best_d < self.cfg["MULTICAT_INTEREST_DIST"]:
            if best_d < 35:
                self.state = STATE_IDLE
                self.idle_timer = random.randint(self.cfg["IDLE_TIME_MIN"] // 2,
                                                 self.cfg["IDLE_TIME_MAX"] // 2)
                self.idle_sub_state = IDLE_SUB_STATIC
                self._erase_dest_marker()
                return True
            self.target_x, self.target_y = ox, oy
            self._face(ox - self.x, oy - self.y)
            return True
        return False

    # ---------------- debug markers ----------------
    def _draw_dest_marker(self) -> None:
        if not self.cfg.get("SHOW_DEST_MARKER") or self.target_box is not None:
            return
        size = 14
        x1 = (self.pet_w - size) / 2
        y1 = (self.pet_h - size) / 2
        self.target_box = self.canvas.create_rectangle(x1, y1, x1 + size, y1 + size,
                                                       outline="#ff3333", width=1, dash=(3, 3))

    def _erase_dest_marker(self) -> None:
        if self.target_box is not None:
            self.canvas.delete(self.target_box)
            self.target_box = None

    # ---------------- rendering ----------------
    def _advance_animation(self) -> None:
        self.anim_tick += self.dt
        interval = max(30.0, float(self.cfg["ANIM_DELAY"]) / max(0.1, self.cfg["ANIM_SPEED_MULT"]))
        if self.anim_tick >= interval:
            self.anim_tick = 0.0
            self.frame_idx = (self.frame_idx + 1) % 32

    def _select_frame(self) -> Optional[ImageTk.PhotoImage]:
        if self.state in ACTION_STATES:
            frames = self.bank.variant("awake", self.action_mode or "flip", 9)
            if frames:
                idx = min(len(frames) - 1,
                          max(0, int(self._action_progress() * len(frames))))
                return frames[idx]
        if self.state == STATE_PET and self.purring:
            frames = self.bank.variant("awake", "purr", 14)
            if frames:
                return frames[int(self.pet_hold / 90.0) % len(frames)]
        if self.state == STATE_PET:
            return self.bank.special.get("pet") or self._walk_frame()
        if self.state == STATE_SPIN_ACTION:
            return self._walk_frame()
        if self.state == STATE_PERCH and not self.perch_sitting:
            return self._walk_frame()
        if self.state in (STATE_IDLE, STATE_SIT_ON_CURSOR, STATE_SIT_APPROACH,
                          STATE_PERCH):
            awake = self.bank.special.get("awake")
            mati = self.bank.special.get("mati")
            if awake and mati:
                return awake if self.idle_use_awake else mati
            return awake or self._walk_frame()
        if self.state == STATE_GROOM and self.bank.groom:
            return self.bank.groom[self.frame_idx % len(self.bank.groom)]
        if self.state == STATE_SLEEP and self.bank.sleep:
            return self.bank.sleep[self.frame_idx % len(self.bank.sleep)]
        if self.state == STATE_PLAY and self.bank.play:
            return self.bank.play[self.frame_idx % len(self.bank.play)]
        if self.state == STATE_SCRATCH:
            edge = self.edge_direction()
            if edge:
                frame = self.bank.togi_frame(edge)
                if frame:
                    return frame
        return self._walk_frame()

    def _walk_frame(self) -> Optional[ImageTk.PhotoImage]:
        frames = self.bank.walk_frames(self.walk_dir)
        if not frames:
            return None
        return frames[self.frame_idx % len(frames)]

    def _render(self) -> None:
        img = self._select_frame()
        if img is not None:
            if self.fallback_rect is not None:
                self.canvas.delete(self.fallback_rect)
                self.fallback_rect = None
            if img is not self._last_img:
                self.canvas.itemconfig(self.image_item, image=img)
                self._last_img = img
                if IS_LINUX:
                    # Follow the frame with its outline: a shaped cat, not a box.
                    self._apply_shape(self.bank.mask_of(img))
        elif self.fallback_rect is None:
            self.fallback_rect = self.canvas.create_rectangle(
                1, 1, self.pet_w - 2, self.pet_h - 2, fill=self.cfg["FALLBACK_COLOR"])
        pos = (int(round(self.x)), int(round(self.y)))
        if pos != self._last_win_pos:
            self._set_win_pos(*pos)
            self._last_win_pos = pos
        if self.bubble.visible:
            self.bubble.move_with(pos[0], pos[1], self.pet_w)

    # ---------------- shutdown ----------------
    def shutdown(self) -> None:
        if getattr(self, "_shut", False):
            return
        self._shut = True
        self._alive = False
        try:
            self.plugins.emit("shutdown")
        except Exception:
            pass
        if self.mouse_cursor is not None:
            self.mouse_cursor.set_active(False)
        if self._after_id:
            try:
                self.root.after_cancel(self._after_id)
            except Exception:
                pass
            self._after_id = None
        if self.cfg.get("REMEMBER_POSITION", True):
            self.cfg["LAST_X"] = int(self.x)
            self.cfg["LAST_Y"] = int(self.y)
        self.save()
        log("[Gneko] exiting")
        if self.net:
            self.net.close()
        if self.tray is not None:
            try:
                self.tray.stop()
            except Exception:
                pass
            self.tray = None
        self.bubble.destroy()
        self.laser.destroy()
        self.popmenu.destroy()
        self.snack.destroy()
        try:
            self.root.destroy()
        except Exception:
            pass

    def _on_escape(self) -> None:
        """Esc closes the menu first, and only quits when nothing is open."""
        if self.popmenu.is_open():
            self.popmenu.close()
            return
        self.quit()

    def quit(self) -> None:
        self.shutdown()
        raise SystemExit(0)


# ---------------------------------------------------------------- Entry point

# ---------------------------------------------------------------- Single instance

_INSTANCE_LOCK: List[Any] = []


def acquire_single_instance(name: str = "GnekoPet.v2") -> bool:
    """Only one cat at a time: two processes would fight over one config and one system cursor.

    True means the lock is ours (or the platform does not support it);
    False means another instance is already running.
    """
    if IS_WIN:
        try:
            k32 = ctypes.windll.kernel32
            handle = k32.CreateMutexW(None, False, name)
            if not handle:
                return True
            if k32.GetLastError() == 183:          # ERROR_ALREADY_EXISTS
                k32.CloseHandle(handle)
                return False
            _INSTANCE_LOCK.append(handle)           # keep the handle, keep the lock
            return True
        except Exception:
            return True
    if IS_LINUX:
        try:
            import fcntl
            STATE_DIR.mkdir(parents=True, exist_ok=True)
            fh = open(STATE_DIR / "gneko.lock", "w")
            try:
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                fh.close()
                return False
            fh.write(str(os.getpid()))
            fh.flush()
            _INSTANCE_LOCK.append(fh)
            return True
        except Exception:
            return True
    return True


def warn_already_running() -> None:
    """Show a 2.5-second hint when a second cat starts, then quit (no modal dialog)."""
    msg = ("Gneko is already running on the desktop.\n"
           "To run another one, add --allow-multi "
           "or set SINGLE_INSTANCE to false in the config.")
    log("[Gneko] another instance is running, this start-up gives up")
    try:
        print(msg)
    except Exception:
        pass
    try:
        toast = tk.Tk()
        toast.withdraw()
        win = tk.Toplevel(toast)
        win.overrideredirect(True)
        try:
            win.attributes("-topmost", True)
        except Exception:
            pass
        bg = "#1c1c22"
        win.configure(bg=bg)
        tk.Label(win, text=msg, bg=bg, fg="#e8e3d8", justify="left",
                 font=("Segoe UI", 10), padx=14, pady=10).pack()
        win.update_idletasks()
        w = win.winfo_width()
        h = win.winfo_height()
        sx = win.winfo_screenwidth()
        sy = win.winfo_screenheight()
        win.geometry(f"{w}x{h}+{max(0, (sx - w) // 2)}+{max(0, (sy - h) // 3)}")
        toast.after(2500, lambda: (toast.destroy()))
        toast.mainloop()
    except Exception:
        pass


def main() -> None:
    ensure_std_streams()
    enable_dpi_awareness()
    install_exception_hooks()
    migrate_legacy_names()
    parser = argparse.ArgumentParser(description="Gneko desktop cat")
    parser.add_argument("--config", "-c", default=None, help="path to the config file")
    parser.add_argument("--scale", "-s", type=int, default=None, help="temporarily override the scale factor")
    parser.add_argument("--skin", default=None, help="temporarily override the skin (classic, or a folder under skins)")
    parser.add_argument("--list-skins", action="store_true", help="list the available skins and exit")
    parser.add_argument("--selftest", type=float, default=0, help="run for N seconds, then exit automatically")
    parser.add_argument("--debug", action="store_true", help="print state logs")
    parser.add_argument("--restore-cursor", action="store_true",
                        help="only restore the default system cursor, then exit")
    parser.add_argument("--allow-multi", action="store_true",
                        help="allow several instances at once (single instance by default)")
    args = parser.parse_args()

    if args.restore_cursor:
        MouseCursor.restore_system()
        print("System cursor restored to default.")
        return

    config_path = Path(args.config) if args.config else default_config_path()
    cfg = load_or_create_config(config_path)

    if args.list_skins:
        names = available_skins(cfg)
        print(f"Available skins ({skins_root(cfg)}):")
        print("  classic  Classic (B&W)")
        for n in names:
            print(f"  {n:9s}{skin_label(n)}")
        return

    if not args.allow_multi and bool(cfg.get("SINGLE_INSTANCE", True)):
        if not acquire_single_instance():
            warn_already_running()
            return

    if args.skin:
        cfg["SKIN"] = args.skin
    if args.scale:
        cfg["SCALE"] = args.scale
        cfg["AUTO_SCALE_HIDPI"] = False
    if args.debug:
        cfg["DEBUG_MODE"] = True
    save_config(config_path, cfg)

    print(f"==== Gneko desktop pet v{APP_VERSION} starting ====")
    print(f"[Gneko] config: {config_path}")
    print(f"[Gneko] sprites: {resolve_asset_dir(cfg)} (skin {cfg.get('SKIN') or SKIN_CLASSIC})")

    root = tk.Tk()
    setup_fonts()
    def _tk_crash(*_args):
        """Exceptions inside Tk callbacks: log them, warn once, never spam the loop."""
        _tk_crash.count += 1
        log_exception("tk-callback")
        if _tk_crash.count >= 12 and not _tk_crash.warned:
            _tk_crash.warned = True
            log("[WARN] too many Tk callback errors, UI may be incomplete")
            try:
                _APP_HOLDER["app"].say("something feels off...")
            except Exception:
                pass
    _tk_crash.count = 0
    _tk_crash.warned = False
    root.report_callback_exception = _tk_crash
    app = GnekoPet(root, cfg, config_path, tray=not args.selftest)
    _APP_HOLDER["app"] = app
    log(f"[Gneko] started: {app.scale}x {app.pet_w}x{app.pet_h} transparent={app.transparent_ok} "
        f"frames={app.bank.count} pos=({app.x:.0f},{app.y:.0f})")
    print(f"[Gneko] {app.bank.count} sprite frames, scale {app.scale}x, "
          f"window {app.pet_w}x{app.pet_h}, transparent={'on' if app.transparent_ok else 'off'}")

    if args.selftest > 0:
        def _auto_quit():
            print(f"[Selftest] exiting after {args.selftest}s, final state={app.state} "
                  f"pos=({app.x:.0f},{app.y:.0f})")
            app.shutdown()
            root.quit()
        root.after(int(args.selftest * 1000), _auto_quit)

    try:
        root.mainloop()
    except SystemExit:
        pass


if __name__ == "__main__":
    main()

