"""
JV Switch Access - a one-switch scanning keyboard and mouse for Windows.

- Stays hidden until the switch is pressed. The switch can be any game controller's
  Button 1 (many USB switch interfaces show up that way) or the Pause/Break key.
- Scans row -> group -> key. Hides after every key, unless that is turned off in Settings.
- Pages: letters (with word prediction), mouse, numbers, Office shortcuts, settings, power.
- Makes no network connections. Settings and learned words stay on this computer, in the
  "JV Switch Access" folder in your user folder.

Copyright (C) 2026 Jonathan. MIT License; see LICENSE.
"""
import ctypes
import json
import math
import os
import queue
import re
import sys
import time
import tkinter as tk
from ctypes import wintypes

try:  # so helper files next to this one (mouse_icons.py) are always found
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
except Exception:
    pass

kernel32 = ctypes.windll.kernel32
user32 = ctypes.windll.user32
winmm = ctypes.windll.winmm


def open_normally(target):
    """Open a program, file or web page. When the keyboard runs as administrator (so it
    can type into Windows Security boxes), hand the job to Explorer so what opens runs
    with ordinary permission, not as administrator."""
    try:
        admin = bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        admin = False
    if admin:
        import subprocess, winreg
        explorer = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "explorer.exe")
        if target.lower() == "explorer.exe":
            subprocess.Popen([explorer], close_fds=True)
            return
        full = target
        if not os.path.isabs(target):  # "chrome.exe" -> its full path, as Windows' Run box finds it
            for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
                try:
                    with winreg.OpenKey(hive, r"Software\Microsoft\Windows\CurrentVersion\App Paths" + "\\" + target) as k:
                        full = os.path.expandvars(winreg.QueryValue(k, None)).strip('"')
                        break
                except OSError:
                    pass
        subprocess.Popen([explorer, full], close_fds=True)
    else:
        os.startfile(target)


# Window handles are 64-bit. Without these, "always on top" (-1) gets cut to 32 bits
# and Windows quietly ignores it.
user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                                ctypes.c_int, ctypes.c_int, wintypes.UINT]
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetParent.argtypes = [wintypes.HWND]
user32.GetParent.restype = wintypes.HWND
user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
user32.GetAncestor.restype = wintypes.HWND
user32.GetForegroundWindow.restype = wintypes.HWND
user32.FindWindowExW.argtypes = [wintypes.HWND, wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR]
user32.FindWindowExW.restype = wintypes.HWND
user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]

# ---- working in administrator programs (a choice in the installer) ----
ADMIN_TASK = "JV Switch Access"  # the sign-in task the installer makes; it starts this as administrator
SHOW_FLAG = os.path.join(os.environ.get("USERPROFILE", os.path.expanduser("~")), "JV Switch Access", "show_now.txt")


def hand_to_admin_task():
    """When set up to run as administrator but opened the ordinary way (from its icon), ask
    Windows to run the sign-in task instead. True if that worked and this copy can close."""
    here = os.path.dirname(sys.executable)
    if not getattr(sys, "frozen", False) or ctypes.windll.shell32.IsUserAnAdmin() \
            or not os.path.exists(os.path.join(here, "run-as-administrator.txt")):
        return False
    import subprocess
    try:
        if "--show" in sys.argv:  # a task can't be given "--show", so leave a note for it
            os.makedirs(os.path.dirname(SHOW_FLAG), exist_ok=True)
            with open(SHOW_FLAG, "w") as f:
                f.write("show")
        schtasks = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "schtasks.exe")
        return subprocess.run([schtasks, "/run", "/tn", ADMIN_TASK], capture_output=True, timeout=15,
                              stdin=subprocess.DEVNULL, creationflags=0x08000000).returncode == 0
    except Exception:
        return False


def show_asked():
    """True if the keyboard should show right away."""
    try:
        return "--show" in sys.argv or time.time() - os.path.getmtime(SHOW_FLAG) < 20
    except OSError:
        return False


if not os.environ.get("SWITCH_KEYBOARD_TEST") and hand_to_admin_task():
    sys.exit(0)

# ---- only one copy running at a time ----
if not os.environ.get("SWITCH_KEYBOARD_TEST"):  # tests run beside the real keyboard
    _mutex = kernel32.CreateMutexW(None, False, "SwitchKeyboard.SingleInstance")
    if kernel32.GetLastError() in (183, 5):  # already running (5: and running as administrator)
        sys.exit(0)

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
except Exception:
    pass

DATA_DIR = os.environ.get("SWITCH_KEYBOARD_DATA") or \
    os.path.join(os.environ.get("USERPROFILE", os.path.expanduser("~")), "JV Switch Access")
SETTINGS_FILE = os.path.join(DATA_DIR, "settings.json")
WORDS_FILE = os.path.join(DATA_DIR, "learned_words.json")

DEFAULTS = {"scan": 1.2, "size": 20, "mouse_size": 14, "position": "bottom center", "rounds": 3,
            "mouse_speed": 250, "spin": 0.6, "save_snips": True, "hide": True, "arrow_speed": 0.4,
            "scroll_speed": 0.8, "small_slow": True}
POSITIONS = ["bottom center", "bottom left", "bottom right", "middle",
             "top center", "top left", "top right"]

# id, title, value text, (left label, change), (right label, change), min, max
SETTING_ROWS = [
    ("scan", "Scan speed", lambda v: f"{v:.1f} sec", ("slower", +0.1), ("faster", -0.1), 0.4, 5.0),
    ("size", "Keyboard size", lambda v: f"{v}", ("smaller", -1), ("bigger", +1), 6, 48),
    ("mouse_size", "Mouse size", lambda v: f"{v}", ("smaller", -1), ("bigger", +1), 6, 48),
    ("position", "Position", lambda v: v, ("◀", -1), ("▶", +1), None, None),
    ("rounds", "Hide after", lambda v: f"{v} rounds", ("fewer", -1), ("more", +1), 1, 10),
    ("mouse_speed", "Mouse speed", lambda v: f"{v}", ("slower", -25), ("faster", +25), 25, 1500),
    ("spin", "Spin speed", lambda v: f"{v:.1f} sec", ("slower", +0.1), ("faster", -0.1), 0.2, 3.0),
    ("arrow_speed", "Arrow speed", lambda v: f"{v:.1f} sec", ("slower", +0.1), ("faster", -0.1), 0.1, 2.0),
    ("scroll_speed", "Scroll speed", lambda v: f"{v:.1f} sec", ("slower", +0.1), ("faster", -0.1), 0.1, 3.0),
    ("save_snips", "Save snips to Desktop", lambda v: "Yes" if v else "No", ("Yes", True), ("No", False),
     None, None),
    ("small_slow", "Slow on small buttons", lambda v: "On" if v else "Off", ("On", True), ("Off", False), None, None),
    ("hide", "Hide keyboard", lambda v: "On" if v else "Off", ("On", True), ("Off", False), None, None),
]

KEY_LOOPS = 2  # scans through groups/keys with no press before the keyboard hides


def load_json(path, default):
    try:
        with open(path, "r", encoding="utf-8-sig") as f:  # -sig: also reads files Notepad/PowerShell saved
            data = json.load(f)
        if isinstance(default, dict) and isinstance(data, dict):
            merged = dict(default)
            merged.update(data)
            return merged
        return data
    except Exception:
        return dict(default) if isinstance(default, dict) else default


def load_saved(path, default):
    """Read one of your saved files. If it can't be read, use yesterday's spare copy (in the
    "backup" folder) instead of starting over empty, and keep the unreadable one as .bad."""
    import shutil
    spare = os.path.join(DATA_DIR, "backup", os.path.basename(path))

    def merged(data):
        return {**default, **data}

    def read(p):
        with open(p, "r", encoding="utf-8-sig") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            raise ValueError("not a dictionary")
        return data

    if not os.path.exists(path) and not os.path.exists(spare):
        return dict(default)
    for attempt in range(4):  # another program (antivirus, a backup) may have it open for a moment
        try:
            data = read(path)
        except Exception:
            time.sleep(0.25)
            continue
        try:  # a spare copy, at most once a day
            if data and (not os.path.exists(spare) or time.time() - os.path.getmtime(spare) > 86400):
                os.makedirs(os.path.dirname(spare), exist_ok=True)
                shutil.copyfile(path, spare + ".tmp")
                os.replace(spare + ".tmp", spare)
        except Exception:
            pass
        return merged(data)
    try:
        if os.path.exists(path):
            shutil.copyfile(path, path + ".bad")
    except Exception:
        pass
    try:
        return merged(read(spare))
    except Exception:
        return dict(default)


def save_json(path, data):
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=1)
        os.replace(tmp, path)
    except Exception:
        pass


# =====================================================================
# Game controller (Swifty) via winmm
# =====================================================================
class JOYINFOEX(ctypes.Structure):
    _fields_ = [(n, wintypes.DWORD) for n in (
        "dwSize", "dwFlags", "dwXpos", "dwYpos", "dwZpos", "dwRpos", "dwUpos", "dwVpos",
        "dwButtons", "dwButtonNumber", "dwPOV", "dwReserved1", "dwReserved2")]


JOY_RETURNBUTTONS = 0x80
SWITCH_BUTTON = 1


def find_joystick():
    fallback = None
    for jid in range(16):
        info = JOYINFOEX(dwSize=ctypes.sizeof(JOYINFOEX), dwFlags=JOY_RETURNBUTTONS)
        if winmm.joyGetPosEx(jid, ctypes.byref(info)) != 0:
            continue
        caps = ctypes.create_string_buffer(1024)
        if winmm.joyGetDevCapsW(jid, caps, 728) == 0:
            if int.from_bytes(caps.raw[0:2], "little") == 0x0A95:  # Origin Instruments
                return jid
        if fallback is None:
            fallback = jid
    return fallback


def joy_button_down(jid):
    if jid is None:
        return None
    info = JOYINFOEX(dwSize=ctypes.sizeof(JOYINFOEX), dwFlags=JOY_RETURNBUTTONS)
    if winmm.joyGetPosEx(jid, ctypes.byref(info)) != 0:
        return None
    return bool(info.dwButtons & (1 << (SWITCH_BUTTON - 1)))


# =====================================================================
# Sending keys and mouse
# =====================================================================
ULONG_PTR = ctypes.c_size_t


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", _INPUTUNION)]


KEYUP, UNICODE, EXTENDED = 0x2, 0x4, 0x1
VK = {"shift": 0x10, "ctrl": 0x11, "alt": 0x12, "bksp": 0x08, "tab": 0x09, "enter": 0x0D,
      "esc": 0x1B, "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28, "f4": 0x73,
      "s": 0x53, "p": 0x50, "win": 0x5B, "del": 0x2E}
EXTENDED_KEYS = {"left", "up", "right", "down", "del"}
M_LEFTDOWN, M_LEFTUP, M_RIGHTDOWN, M_RIGHTUP, M_WHEEL = 0x2, 0x4, 0x8, 0x10, 0x800


def _send_keys(kis):
    _send_keys_here(kis)


def _send_keys_here(kis):
    arr = (INPUT * len(kis))(*[INPUT(type=1, u=_INPUTUNION(ki=k)) for k in kis])
    user32.SendInput(len(kis), arr, ctypes.sizeof(INPUT))


# Keys are sent as real key presses (virtual key + hardware scan code), like a physical
# keyboard. Remote-control programs such as Chrome Remote Desktop only pass those along;
# they ignore the "Unicode" typing shortcut.
SCANCODE = 0x0008
user32.VkKeyScanW.restype = ctypes.c_short
user32.MapVirtualKeyW.argtypes = [wintypes.UINT, wintypes.UINT]
user32.GetKeyState.restype = ctypes.c_short


def _key(vk, up=False, extended=False):
    scan = user32.MapVirtualKeyW(vk, 0)  # MAPVK_VK_TO_VSC
    flags = (KEYUP if up else 0) | (EXTENDED if extended else 0)
    if scan:
        flags |= SCANCODE
    return KEYBDINPUT(wVk=vk, wScan=scan, dwFlags=flags)


def press_vk(vk, mods=(), extended=False):
    seq = [_key(VK[m]) for m in mods]
    seq += [_key(vk, False, extended), _key(vk, True, extended)]
    seq += [_key(VK[m], True) for m in reversed(mods)]
    _send_keys(seq)


def type_text(text):
    seq = []
    caps = bool(user32.GetKeyState(0x14) & 1)  # Caps Lock on?
    for ch in text:
        r = user32.VkKeyScanW(ord(ch)) if ch not in "\r\n" else 0x0D
        vk, state = r & 0xFF, (r >> 8) & 0xFF
        if r == -1 or vk in (0, 0xFF) or state & 0b110:  # not on the keyboard, or needs Ctrl/Alt
            c = ord(ch)
            seq += [KEYBDINPUT(wScan=c, dwFlags=UNICODE), KEYBDINPUT(wScan=c, dwFlags=UNICODE | KEYUP)]
            continue
        shift = bool(state & 1)
        if caps and ch.isalpha():
            shift = not shift  # Caps Lock flips letters, so undo that
        if shift:
            seq.append(_key(VK["shift"]))
        seq += [_key(vk), _key(vk, True)]
        if shift:
            seq.append(_key(VK["shift"], True))
    if seq:
        _send_keys(seq)


def char_with_mods(ch, mods):
    r = user32.VkKeyScanW(ord(ch))
    if r == -1 or r == 0xFFFF:
        type_text(ch)
        return
    vk = r & 0xFF
    m = list(mods)
    if (r >> 8) & 1 and "shift" not in m:
        m.insert(0, "shift")
    press_vk(vk, m)


def mouse_event(flags, data=0):
    mi = MOUSEINPUT(mouseData=data & 0xFFFFFFFF, dwFlags=flags)
    arr = (INPUT * 1)(INPUT(type=0, u=_INPUTUNION(mi=mi)))
    user32.SendInput(1, arr, ctypes.sizeof(INPUT))


def cursor_pos():
    pt = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(pt))
    return pt.x, pt.y


# ---------------------------------------------------------------- magnet
# While the mouse moves, it slows to MAGNET_SLOW over links and buttons.
# Links: the pointer turns into a hand. Buttons etc.: asked through Windows
# accessibility (MSAA), using plain ctypes calls into the IAccessible object.
MAGNET_SLOW = 0.5
MAGNET_ROLES = {0x0C, 0x1E, 0x22, 0x24, 0x25, 0x2B, 0x2C, 0x2D, 0x2E, 0x38, 0x39, 0x3E}
# menu item, link, list item, tree item, tab, button, checkbox, radio, combo box,
# drop-down button, menu button, split button
# "Slow on small buttons": the less there is to cross, the slower (not in lists and menus,
# so passing through a long one isn't slow). BIG pixels or more to cross = MAGNET_SLOW.
SMALL_ROLES = MAGNET_ROLES - {0x0C, 0x22, 0x24}
SMALL_PX, BIG_PX = 16, 40
SMALL_SLOW = 1 / 7      # speed on the smallest buttons
AHEAD_SLOW = 0.3        # speed just before reaching a small button
AHEAD_PX = 18


def in_box(box, x, y):
    return box[0] <= x < box[0] + box[2] and box[1] <= y < box[1] + box[3]


def slow_factor(box, angle):
    """How much to slow for a button whose box is (left, top, w, h), moving at this angle (degrees)."""
    w, h = box[2:]
    if w <= 0 or h <= 0:
        return MAGNET_SLOW
    c, s = abs(math.cos(math.radians(angle))), abs(math.sin(math.radians(angle)))
    cross = min(w / c if c > 1e-6 else 1e9, h / s if s > 1e-6 else 1e9)  # pixels to cross it this way
    part = max(0.0, min(1.0, (cross - SMALL_PX) / (BIG_PX - SMALL_PX)))
    return SMALL_SLOW + part * (MAGNET_SLOW - SMALL_SLOW)


class _VARIANT(ctypes.Structure):
    _fields_ = [("vt", ctypes.c_ushort), ("r1", ctypes.c_ushort), ("r2", ctypes.c_ushort),
                ("r3", ctypes.c_ushort), ("val", ctypes.c_longlong), ("val2", ctypes.c_longlong)]


class _CURSORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("flags", wintypes.DWORD),
                ("hCursor", wintypes.HANDLE), ("pt", wintypes.POINT)]


_HAND = None
_IID_IAccessible = (ctypes.c_ubyte * 16)(*bytes.fromhex("e0368761" "3d3c" "cf11" "810c00aa00389b71"))
# {618736E0-3C3D-11CF-810C-00AA00389B71}
try:
    _oleacc = ctypes.WinDLL("oleacc")
    _ole32 = ctypes.WinDLL("ole32")
    _oleacc.AccessibleObjectFromPoint.argtypes = [wintypes.POINT, ctypes.POINTER(ctypes.c_void_p),
                                                  ctypes.POINTER(_VARIANT)]
except OSError:
    _oleacc = None


def _com(ptr, index, restype, *argtypes):
    """Get method number 'index' from a COM object's table."""
    vtbl = ctypes.cast(ctypes.c_void_p.from_address(ptr).value, ctypes.POINTER(ctypes.c_void_p))
    return ctypes.WINFUNCTYPE(restype, ctypes.c_void_p, *argtypes)(vtbl[index])


def _release(ptr):
    if ptr:
        _com(ptr, 2, ctypes.c_ulong)(ptr)


def _role(acc, child):
    out = _VARIANT()
    if _com(acc, 13, ctypes.HRESULT, _VARIANT, ctypes.POINTER(_VARIANT))(acc, child, ctypes.byref(out)) == 0 \
            and out.vt == 3:  # VT_I4
        return out.val & 0xFFFFFFFF
    return None


def _parent(acc):
    disp = ctypes.c_void_p()
    try:
        _com(acc, 7, ctypes.HRESULT, ctypes.POINTER(ctypes.c_void_p))(acc, ctypes.byref(disp))
    except OSError:
        return None
    if not disp.value:
        return None
    acc2 = ctypes.c_void_p()
    try:
        _com(disp.value, 0, ctypes.HRESULT, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))(
            disp.value, ctypes.addressof(_IID_IAccessible), ctypes.byref(acc2))
    except OSError:
        pass
    _release(disp.value)
    return acc2.value


class _ICONINFO(ctypes.Structure):
    _fields_ = [("fIcon", wintypes.BOOL), ("xHotspot", wintypes.DWORD), ("yHotspot", wintypes.DWORD),
                ("hbmMask", wintypes.HBITMAP), ("hbmColor", wintypes.HBITMAP)]


class _BITMAP(ctypes.Structure):
    _fields_ = [("bmType", ctypes.c_long), ("bmWidth", ctypes.c_long), ("bmHeight", ctypes.c_long),
                ("bmWidthBytes", ctypes.c_long), ("bmPlanes", ctypes.c_ushort),
                ("bmBitsPixel", ctypes.c_ushort), ("bmBits", ctypes.c_void_p)]


class _BMIH(ctypes.Structure):
    _fields_ = [("biSize", wintypes.DWORD), ("biWidth", ctypes.c_long), ("biHeight", ctypes.c_long),
                ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", ctypes.c_long),
                ("biYPelsPerMeter", ctypes.c_long), ("biClrUsed", wintypes.DWORD),
                ("biClrImportant", wintypes.DWORD)]


_gdi32 = ctypes.WinDLL("gdi32")
_gdi32.CreateCompatibleDC.restype = wintypes.HDC
_gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
_gdi32.CreateDIBSection.restype = wintypes.HBITMAP
_gdi32.CreateDIBSection.argtypes = [wintypes.HDC, ctypes.c_void_p, wintypes.UINT,
                                    ctypes.POINTER(ctypes.c_void_p), wintypes.HANDLE, wintypes.DWORD]
_gdi32.SelectObject.restype = wintypes.HGDIOBJ
_gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
_gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
_gdi32.DeleteDC.argtypes = [wintypes.HDC]
_gdi32.GetObjectW.argtypes = [wintypes.HGDIOBJ, ctypes.c_int, ctypes.c_void_p]
user32.LoadCursorW.restype = wintypes.HANDLE
user32.LoadCursorW.argtypes = [wintypes.HINSTANCE, ctypes.c_void_p]
user32.GetIconInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(_ICONINFO)]
user32.DrawIconEx.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int, wintypes.HANDLE, ctypes.c_int,
                              ctypes.c_int, wintypes.UINT, wintypes.HANDLE, wintypes.UINT]
user32.GetDC.restype = wintypes.HDC
user32.GetDC.argtypes = [wintypes.HWND]
user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]

GRID = 16
_STANDARD = None   # Windows' own cursors that are NOT a hand (arrow, I-beam, wait, ...)
_HAND_GRID = None  # the Windows hand, shrunk to a 16x16 picture
_shape_cache = {}


def cursor_grid(hcur):
    """Draw a cursor and shrink it to a GRID x GRID picture of where it has pixels,
    plus where its hot spot sits inside that picture (0..1, 0..1). None if it can't be read."""
    ii = _ICONINFO()
    if not user32.GetIconInfo(hcur, ctypes.byref(ii)):
        return None
    try:
        bm = _BITMAP()
        _gdi32.GetObjectW(ii.hbmMask, ctypes.sizeof(bm), ctypes.byref(bm))
        w, h = bm.bmWidth, bm.bmHeight if ii.hbmColor else bm.bmHeight // 2
    finally:
        for b in (ii.hbmMask, ii.hbmColor):
            if b:
                _gdi32.DeleteObject(b)
    if not (0 < w <= 256 and 0 < h <= 256):
        return None
    screen = user32.GetDC(None)
    mem = _gdi32.CreateCompatibleDC(screen)
    user32.ReleaseDC(None, screen)
    bmi = _BMIH(biSize=ctypes.sizeof(_BMIH), biWidth=w, biHeight=-h, biPlanes=1, biBitCount=32)
    bits = ctypes.c_void_p()
    dib = _gdi32.CreateDIBSection(mem, ctypes.byref(bmi), 0, ctypes.byref(bits), None, 0)
    if not dib:
        _gdi32.DeleteDC(mem)
        return None
    old = _gdi32.SelectObject(mem, dib)
    n = w * h * 4
    try:
        drawn = []
        for bg in (0x00, 0xFF):  # draw on black, then on white: a pixel that changes either is part of the cursor
            ctypes.memset(bits, bg, n)
            user32.DrawIconEx(mem, 0, 0, hcur, w, h, 0, None, 3)  # DI_NORMAL
            drawn.append(ctypes.string_at(bits, n))
    finally:
        _gdi32.SelectObject(mem, old)
        _gdi32.DeleteObject(dib)
        _gdi32.DeleteDC(mem)
    on_black, on_white = drawn
    solid = [on_black[i:i + 3] != b"\0\0\0" or on_white[i:i + 3] != b"\xff\xff\xff" for i in range(0, n, 4)]
    xs = [i % w for i, s in enumerate(solid) if s]
    ys = [i // w for i, s in enumerate(solid) if s]
    if not xs:
        return None
    x0, x1, y0, y1 = min(xs), max(xs) + 1, min(ys), max(ys) + 1
    side = max(x1 - x0, y1 - y0)  # keep the shape's proportions
    grid = set()
    for x, y in zip(xs, ys):
        grid.add((min(GRID - 1, (x - x0) * GRID // side), min(GRID - 1, (y - y0) * GRID // side)))
    hot = ((ii.xHotspot - x0) / side, (ii.yHotspot - y0) / side)
    return grid, hot


def looks_like_hand(hcur):
    """For cursors drawn by programs (like Chrome Remote Desktop showing the other computer's pointer):
    compare its shape to Windows' own hand."""
    global _HAND_GRID
    if hcur in _shape_cache:
        return _shape_cache[hcur]
    if _HAND_GRID is None:
        _HAND_GRID = cursor_grid(_HAND) or False
    result = False
    g = cursor_grid(hcur) if _HAND_GRID else None
    if g:
        (cells, hot), (hcells, hhot) = g, _HAND_GRID
        overlap = len(cells & hcells) / max(1, len(cells | hcells))
        near = abs(hot[0] - hhot[0]) < 0.2 and abs(hot[1] - hhot[1]) < 0.2  # pointing from the fingertip
        result = overlap >= 0.6 and near
    if len(_shape_cache) > 200:
        _shape_cache.clear()
    _shape_cache[hcur] = result
    return result


def pointer_is_hand():
    global _HAND, _STANDARD
    if _HAND is None:
        _HAND = user32.LoadCursorW(None, ctypes.c_void_p(32649))  # IDC_HAND
        _STANDARD = {user32.LoadCursorW(None, ctypes.c_void_p(i))
                     for i in (32512, 32513, 32514, 32515, 32516, 32642, 32643, 32644, 32645,
                               32646, 32648, 32650, 32651)} - {None}
    ci = _CURSORINFO(cbSize=ctypes.sizeof(_CURSORINFO))
    if not user32.GetCursorInfo(ctypes.byref(ci)) or not ci.hCursor:
        return False
    if ci.hCursor == _HAND:
        return True
    if ci.hCursor in _STANDARD:
        return False
    return looks_like_hand(ci.hCursor)


def _size(acc, child):
    """(left, top, width, height) on screen of an accessible object; zeros if it won't say."""
    v = [ctypes.c_long() for _ in range(4)]
    try:
        LP = ctypes.POINTER(ctypes.c_long)
        if _com(acc, 22, ctypes.HRESULT, LP, LP, LP, LP, _VARIANT)(acc, *[ctypes.byref(x) for x in v], child) == 0:
            return tuple(x.value for x in v)
    except OSError:
        pass
    return 0, 0, 0, 0


def clickable_box(x, y):
    """None when nothing clickable is at (x, y); else (left, top, width, height) of the link, button, tab,
    checkbox, etc. there. All zeros = clickable, but the size isn't known or it's in a list or menu."""
    if not _oleacc:
        return None
    acc, child = ctypes.c_void_p(), _VARIANT()
    try:
        if _oleacc.AccessibleObjectFromPoint(wintypes.POINT(x, y), ctypes.byref(acc), ctypes.byref(child)) != 0 \
                or not acc.value:
            return None
    except OSError:
        return None
    a = acc.value
    try:
        r = _role(a, child)
        if r in MAGNET_ROLES:
            return _size(a, child) if r in SMALL_ROLES else (0, 0, 0, 0)
        self_child = _VARIANT(vt=3, val=0)  # CHILDID_SELF
        for _ in range(3):  # text inside a link or button: check a few parents up
            r = _role(a, self_child)
            if r in MAGNET_ROLES:
                return _size(a, self_child) if r in SMALL_ROLES else (0, 0, 0, 0)
            p = _parent(a)
            _release(a)
            a = p
            if not a:
                return None
        return None
    except OSError:
        return None
    finally:
        _release(a)


def clickable_at(x, y):
    """True when a link, button, menu item, tab, checkbox, etc. is at (x, y)."""
    return clickable_box(x, y) is not None


# ---------------------------------------------------------------- password boxes
# What's typed in a password box is never remembered or used for guesses.
class _GUITHREADINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("flags", wintypes.DWORD), ("hwndActive", wintypes.HWND),
                ("hwndFocus", wintypes.HWND), ("hwndCapture", wintypes.HWND), ("hwndMenuOwner", wintypes.HWND),
                ("hwndMoveSize", wintypes.HWND), ("hwndCaret", wintypes.HWND), ("rcCaret", wintypes.RECT)]


def _protected(acc, child):
    """Does this accessible object say it's a password box?"""
    out = _VARIANT()
    return _com(acc, 14, ctypes.HRESULT, _VARIANT, ctypes.POINTER(_VARIANT))(acc, child, ctypes.byref(out)) == 0 \
        and out.vt == 3 and bool(out.val & 0x20000000)  # STATE_SYSTEM_PROTECTED


def window_has_password_focus(hwnd):
    """True when the box being typed in, inside this window, is a password box."""
    cls = ctypes.create_unicode_buffer(64)
    user32.GetClassNameW(wintypes.HWND(hwnd), cls, 64)
    if "edit" in cls.value.lower() and user32.GetWindowLongW(hwnd, -16) & 0x20:  # ES_PASSWORD
        return True
    if not _oleacc:
        return False
    acc = ctypes.c_void_p()
    if _oleacc.AccessibleObjectFromWindow(wintypes.HWND(hwnd), wintypes.DWORD(0xFFFFFFFC),  # OBJID_CLIENT
                                          ctypes.byref(_IID_IAccessible), ctypes.byref(acc)) != 0 or not acc.value:
        return False
    a, me = acc.value, _VARIANT(vt=3, val=0)
    try:
        for _ in range(8):  # follow the focus down to the box itself
            if _protected(a, me):
                return True
            out = _VARIANT()
            if _com(a, 18, ctypes.HRESULT, ctypes.POINTER(_VARIANT))(a, ctypes.byref(out)) != 0:
                return False
            if out.vt == 3:  # a simple child, or 0 for the object itself
                return out.val & 0xFFFFFFFF != 0 and _protected(a, _VARIANT(vt=3, val=out.val & 0xFFFFFFFF))
            if out.vt != 9 or not out.val:  # VT_DISPATCH
                return False
            nxt = ctypes.c_void_p()
            try:
                _com(out.val, 0, ctypes.HRESULT, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))(
                    out.val, ctypes.addressof(_IID_IAccessible), ctypes.byref(nxt))
            finally:
                _release(out.val)
            if not nxt.value:
                return False
            _release(a)
            a = nxt.value
        return False
    except OSError:
        return False
    finally:
        _release(a)


def typing_in_password_box():
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return False
    info = _GUITHREADINFO(cbSize=ctypes.sizeof(_GUITHREADINFO))
    user32.GetGUIThreadInfo(user32.GetWindowThreadProcessId(wintypes.HWND(hwnd), None), ctypes.byref(info))
    return in_password_box(info.hwndFocus or hwnd)


def in_password_box(hwnd):
    if window_has_password_focus(hwnd):
        return True
    cls = ctypes.create_unicode_buffer(64)
    user32.GetClassNameW(wintypes.HWND(hwnd), cls, 64)
    if cls.value.startswith("Chrome_WidgetWin"):  # Chrome and programs built on it: ask the web page itself
        page = None
        while True:
            page = user32.FindWindowExW(hwnd, page, "Chrome_RenderWidgetHostHWND", None)
            if not page:
                break
            if user32.IsWindowVisible(wintypes.HWND(page)) and window_has_password_focus(page):
                return True
    return False


class PasswordCheck:
    """Asks in the background, so a program that isn't answering can't freeze the keyboard."""
    def __init__(self):
        import threading
        self.want, self.done, self.busy, self.answer = threading.Event(), threading.Event(), False, None
        threading.Thread(target=self.work, daemon=True).start()

    def work(self):
        try:
            _ole32.CoInitialize(None)
        except Exception:
            pass
        while True:
            self.want.wait()
            self.want.clear()
            try:
                self.answer = typing_in_password_box()
            except Exception:
                self.answer = False
            self.busy = False
            self.done.set()

    def ask(self, wait=0.15):
        """True or False, or None if the program didn't answer in time."""
        if self.busy:
            return None
        self.busy = True
        self.done.clear()
        self.want.set()
        return self.answer if self.done.wait(wait) else None


def virtual_screen():
    return (user32.GetSystemMetrics(76), user32.GetSystemMetrics(77),
            user32.GetSystemMetrics(78), user32.GetSystemMetrics(79))


def work_area():
    r = wintypes.RECT()
    user32.SystemParametersInfoW(48, 0, ctypes.byref(r), 0)  # SPI_GETWORKAREA
    return r.left, r.top, r.right, r.bottom


APP_NAME = "JV Switch Access"
VERSION = "1.2"


# =====================================================================
# Snipping: grab the screen, save to Pictures\Screenshots, copy to the clipboard
# =====================================================================
class _GUID(ctypes.Structure):
    _fields_ = [("a", wintypes.DWORD), ("b", wintypes.WORD), ("c", wintypes.WORD), ("d", ctypes.c_ubyte * 8)]


def desktop_folder():
    """The real Desktop folder (it may live in OneDrive)."""
    try:
        import uuid
        g = uuid.UUID("{B4BFCC3A-DB2C-424C-B029-7FE99A87C641}")  # FOLDERID_Desktop
        guid = _GUID.from_buffer_copy(g.bytes_le)
        p = ctypes.c_wchar_p()
        if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(guid), 0, None, ctypes.byref(p)) == 0:
            path = p.value
            ctypes.windll.ole32.CoTaskMemFree(p)
            return path
    except Exception:
        pass
    return os.path.join(os.path.expanduser("~"), "Desktop")


def grab(box=None):
    """Picture of the screen. box = (left, top, right, bottom) in screen pixels; None = every screen."""
    from PIL import ImageGrab
    return ImageGrab.grab(bbox=box, all_screens=True)


def copy_image(img):
    """Put a picture on the clipboard so it can be pasted (Ctrl+V)."""
    import io
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "BMP")
    data = buf.getvalue()[14:]  # clipboard wants the bitmap without its file header
    k32 = ctypes.windll.kernel32
    k32.GlobalAlloc.restype = ctypes.c_void_p
    k32.GlobalLock.argtypes = [ctypes.c_void_p]
    k32.GlobalLock.restype = ctypes.c_void_p
    k32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    user32.SetClipboardData.argtypes = [wintypes.UINT, ctypes.c_void_p]
    h = k32.GlobalAlloc(0x0002, len(data))  # GMEM_MOVEABLE
    ctypes.memmove(k32.GlobalLock(h), data, len(data))
    k32.GlobalUnlock(h)
    if user32.OpenClipboard(None):
        user32.EmptyClipboard()
        user32.SetClipboardData(8, h)  # CF_DIB
        user32.CloseClipboard()


SNIP_LOG_ON = False  # set True to write Snip box notes for tracking down problems


def snip_log(msg):
    """Notes about Snip box, to help track down problems (SwitchKeyboard\\snip_log.txt)."""
    if not SNIP_LOG_ON:
        return
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
        with open(os.path.join(DATA_DIR, "snip_log.txt"), "a", encoding="utf-8") as f:
            f.write(time.strftime("%H:%M:%S ") + msg + "\n")
    except Exception:
        pass


def save_snip(img, save=True):
    """Always copies the snip; also saves it on the Desktop when save is on."""
    copy_image(img)
    if not save:
        return None
    folder = desktop_folder()
    path = os.path.join(folder, time.strftime("Snip %Y-%m-%d %H%M%S.png"))
    img.save(path)
    return path


def window_box(hwnd):
    """The visible edges of a window (without Windows 11's invisible borders)."""
    r = wintypes.RECT()
    if ctypes.windll.dwmapi.DwmGetWindowAttribute(wintypes.HWND(hwnd), 9, ctypes.byref(r), ctypes.sizeof(r)) != 0:
        user32.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(r))
    return r.left, r.top, r.right, r.bottom


def monitor_box_at_cursor():
    class MONITORINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                    ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]
    x, y = cursor_pos()
    user32.MonitorFromPoint.restype = ctypes.c_void_p
    mon = user32.MonitorFromPoint(wintypes.POINT(x, y), 2)  # nearest
    mi = MONITORINFO(cbSize=ctypes.sizeof(MONITORINFO))
    user32.GetMonitorInfoW.argtypes = [ctypes.c_void_p, ctypes.POINTER(MONITORINFO)]
    user32.GetMonitorInfoW(mon, ctypes.byref(mi))
    r = mi.rcMonitor
    return r.left, r.top, r.right, r.bottom


# =====================================================================
# Word prediction list (most common words first)
# =====================================================================
BASE_WORDS = """
the be to of and a in that have i it for not on with he as you do at this but his by from
they we say her she or an will my one all would there their what so up out if about who get
which go me when make can like time no just him know take people into year your good some
could them see other than then now look only come its over think also back after use two how
our work first well way even new want because any these give day most us is was are were
been has had did said made went got thing things very much more many such own same here
where why down off still should through never always really something nothing anything
everything someone anyone everyone home house today tomorrow yesterday night morning
afternoon evening week month help need feel try ask tell call keep let put mean seem leave
show begin start stop talk turn hear play run move live believe hold bring happen write sit
stand lose pay meet include continue set learn change lead understand watch follow create
speak read allow add spend grow open walk win offer remember love consider appear buy wait
serve send expect build stay fall cut reach remain suggest raise pass sell require report
decide pull email thanks thank please hello hi yes okay ok sorry great nice fine sure maybe
probably family friend friends mom dad brother sister wife husband son daughter kids child
children man woman men women life world school state country city place part case point
company number group problem fact hand eye head face car water food money book job word
words name side kind hour game line end member question area story lot study business issue
power room mother father information idea moment health computer phone program video
picture music movie camp doctor appointment therapy chair switch keyboard mouse screen
window message text sent reply meeting lunch dinner breakfast coffee weekend monday tuesday
wednesday thursday friday saturday sunday january february march april may june july august
september october november december better best bad worse worst big small little long short
high low old young important different large next early late hard easy right wrong real
true free full able last few whole another each every both those while since until before
during without again ago already almost enough least less often once soon together too yet
around against between under above below across along behind near inside outside
i'm i'll i've i'd don't can't won't didn't doesn't isn't it's that's there's what's let's
you're we're they're wasn't couldn't wouldn't shouldn't haven't hasn't aren't
""".split()
I_WORDS = {"i", "i'm", "i'll", "i've", "i'd"}
PUNCT = set(".,?!:;")
SENTENCE_END = set(".?!")
# words never offered as guesses, even if they are typed
BLOCKED_WORDS = re.compile(
    r"^(\w*fuck\w*|motherf\w*|mf|mofo|\w*shit\w*|bitch\w*|cunts?|asshole\w*|ass|asses|"
    r"bastard\w*|dick|dickhead\w*|cocks?|cocksuck\w*|whore\w*|slut\w*|twats?|wank\w*|"
    r"prick|pricks|pussy|pussies|tits?|titties|piss|pissed|pisses|pissing|pisser|"
    r"goddam\w*|crap|crappy|crapped|crapping|bollocks|bugger\w*|"
    r"jackass\w*|dumbass\w*|douche\w*|fag|fags|faggot\w*|nigg(er|a)\w*|retard|retards|retarded|"
    r"dildo\w*|porn|porno|boner\w*)('s)?$")

# Common next words: after the word on the left, these usually come next.
# "<s>" means the start of a sentence. Your own typing is learned on top of this.
BASE_PAIRS = {
    "<s>": "i the thank hi can how what we it please",
    "i": "am have will was would think can don't love need",
    "i'm": "going not so sure doing good",
    "you": "are can have for know want to will",
    "thank": "you",
    "thanks": "for so again",
    "how": "are is do about much many was",
    "are": "you we they there going",
    "is": "the it a not that",
    "it": "is was will would",
    "it's": "a not been the going",
    "what": "is are do time about",
    "can": "you i we be",
    "could": "you i we be",
    "would": "you like be have",
    "will": "be you have",
    "do": "you not it",
    "don't": "know have want think",
    "have": "a to been you the",
    "going": "to",
    "want": "to",
    "need": "to a",
    "have to": "",
    "to": "the be do go get see have",
    "of": "the my a",
    "in": "the a my",
    "on": "the my",
    "for": "the you a your",
    "at": "the home",
    "the": "same best first next",
    "a": "lot good little few",
    "my": "mom dad name computer",
    "see": "you",
    "talk": "to soon",
    "love": "you",
    "good": "morning night job",
    "hi": "mom dad",
    "hello": "mom dad",
    "let": "me",
    "let's": "go",
    "please": "let send call",
    "this": "is week morning",
    "that": "is was",
    "very": "much good",
    "so": "much",
    "and": "i the",
    "but": "i it",
    "we": "are can will have",
    "they": "are were will",
    "am": "going not",
    "was": "a the not",
}

NEW_WORD_TIMES = 3  # a word that isn't in the dictionary is offered after it's been typed this often
PAIRS_FILE = os.path.join(DATA_DIR, "learned_pairs.json")
NAMES_FILE = os.path.join(DATA_DIR, "names.json")  # {word: times typed with a capital mid-sentence}
NAME_FORMS_FILE = os.path.join(DATA_DIR, "name_forms.json")  # {"mcdonald": "McDonald"}: capitals inside a name


def inner_capitals(word):
    """True for names like McDonald (a capital after the first letter, not ALL CAPS)."""
    w = word.strip("'")
    return len(w) > 2 and any(c.isupper() for c in w[1:]) and not w.isupper()
ALWAYS_CAP = set("monday tuesday wednesday thursday friday saturday sunday january february march "
                 "april may june july august september october november december".split()) - {"may", "march"}
# ("may" and "march" are also everyday words, so they're left to what you type)


def nice_word(w, cap=False):
    if w in I_WORDS or cap:
        return w[0].upper() + w[1:]
    return w


# =====================================================================
# Pages
# =====================================================================
class Key:
    def __init__(self, label, action=None, kind="letter", pos=None, span=1, width=None, sid=None,
                 icon=None, iw=1.0, pic=None):
        self.label, self.action, self.kind = label, action, kind
        self.pos, self.span, self.width, self.sid = pos, span, width, sid
        self.icon, self.iw = icon, iw  # mouse picture (see mouse_icons.py) and how wide its key is
        self.pic = pic  # small picture the size of a word key ("gear")


def L(chars, kind="letter"):
    return [Key(c, ("char", c), kind) for c in chars]


def F(label, action, **kw):
    return Key(label, action, "func", **kw)


def P(label, page, **kw):
    return Key(label, ("page", page), "page", **kw)


def letters_page():
    words = [Key("", ("word", i), "word", width=9) for i in range(5)]
    return [
        [words],
        [[F("⇧", "shift"), *L("abcd")], L("efghi"), L("jklmn")],
        [[F("space", ("char", " "), width=5), *L("opq")], L("rstuv"), L("wxyz-")],
        [[F("↵", "enter"), *L(".,?!")], L("'\":\\/"),
         [F("↑", ("arrow", "up")), F("↓", ("arrow", "down")),
          F("←", ("arrow", "left")), F("→", ("arrow", "right"))]],
        [[F("⌫", "bksp"), F("Tab", "tab"), F("Esc", "esc")],
         [*L("|"), F("Save", "save"), F("Print", "print")],
         [Key("Close", "close", "func", pic="close"), F("Ctrl", "ctrl"), F("Alt", "alt")]],
        [[P("Mouse", "mouse"), P("123", "numbers"), P("Office", "office"), P("Settings", "settings", pic="gear")],
         L(";{}"), L("[]#@")],
    ]


def C(label, mods, key, **kw):
    """Shortcut key, like Ctrl+C."""
    return Key(label, ("keys", mods, key), "func", **kw)


def A(label, program):
    """Opens a program."""
    return Key(label, ("app", program), "app")


def office_page():
    return [
        [[C("Copy", ["ctrl"], "c"), C("Cut", ["ctrl"], "x"), C("Paste", ["ctrl"], "v")],
         [C("Undo", ["ctrl"], "z"), C("Redo", ["ctrl"], "y")],
         [C("Select all", ["ctrl"], "a"), C("Find", ["ctrl"], "f")]],
        [[C("Bold", ["ctrl"], "b"), C("Italic", ["ctrl"], "i"), C("Underline", ["ctrl"], "u")],
         [C("New", ["ctrl"], "n"), C("Open", ["ctrl"], "o"), C("Save", ["ctrl"], "s"),
          C("Print", ["ctrl"], "p")]],
        [[C("Reply", ["ctrl"], "r"), C("Send", ["alt"], "s")],
         [A("Word", "winword.exe"), A("Outlook", "outlook.exe"), A("Excel", "excel.exe")],
         [A("Chrome", "chrome.exe"), A("Files", "explorer.exe")]],
        [[F("Snip box", ("snip", "box"), width=8), F("Snip screen", ("snip", "screen"), width=9),
          F("Snip window", ("snip", "window"), width=10)]],
        [[F("Del", "del"), F("↑", ("arrow", "up")), F("↓", ("arrow", "down")),
          F("←", ("arrow", "left")), F("→", ("arrow", "right"))]],
        [[P("ABC", "letters"), P("Mouse", "mouse"), P("123", "numbers"), P("Settings", "settings", pic="gear")]],
    ]


def cross(drag):
    """A cross of white mouse-picture keys, for moving or dragging."""
    d = "d" if drag else ""
    return [
        Key("", ("move", -90, drag), "letter", pos=(0, 1), icon=d + "up"),
        Key("", ("move", 180, drag), "letter", pos=(1, 0), icon=d + "left"),
        Key("", ("spin", drag), "letter", pos=(1, 1), icon=d + "spin"),
        Key("", ("move", 0, drag), "letter", pos=(1, 2), icon=d + "right"),
        Key("", ("move", 90, drag), "letter", pos=(2, 1), icon=d + "down"),
    ]


def mouse_page():
    # move on the left, buttons in the middle, drag on the right
    buttons = [
        Key("", "click", "letter", pos=(0, 0), icon="click", iw=1.45),
        Key("", "double", "letter", pos=(0, 1), icon="double", iw=1.45),
        Key("", "hold", "letter", pos=(1, 0), icon="hold", iw=1.45),
        Key("", "letgo", "letter", pos=(1, 1), icon="letgo", iw=1.45),
        F("↵", "enter", pos=(2, 0)), F("Space", ("char", " "), pos=(2, 1)),
    ]
    return [
        [cross(False), buttons, cross(True)],
        [[F("Scroll ↑", ("scroll", 1)), F("Scroll ↓", ("scroll", -1))],
         [P("ABC", "letters"), P("123", "numbers"), P("Office", "office")],
         [Key("Settings", ("page", "settings"), "app", pic="gear"), Key("Power", ("page", "power"), "app", pic="power"),
          Key("R", "rclick", "num", width=2),  # "num" = white key that stays a capital R
          Key("Close", "close", "func", pic="close")],  # closes the window in use (Alt+F4)
         [F("End snip", "endsnip", width=8)]],
    ]


def numbers_page():
    return [
        [L("789", "num"), L("+-", "num"), L("()", "num")],
        [L("456", "num"), [Key("×", ("char", "*"), "num"), Key("÷", ("char", "/"), "num")], L("=%", "num")],
        [L("123", "num"), L(".,$", "num"), [F("⌫", "bksp")]],
        [[Key("0", ("char", "0"), "num", width=5), F("space", ("char", " "), width=5)], [F("↵", "enter"), F("Tab", "tab")],
         [P("ABC", "letters"), P("Mouse", "mouse"), P("Office", "office")]],
    ]


def settings_page():
    rows = []
    for sid, _title, _fmt, (a, _da), (b, _db), _lo, _hi in SETTING_ROWS:
        rows.append([[Key("", None, "info", width=24, sid=sid),
                      F(a, ("set", sid, 0), width=7), F(b, ("set", sid, 1), width=7)]])
    rows.append([[P("ABC", "letters"), P("Mouse", "mouse"), P("123", "numbers"), P("Office", "office")]])
    return rows


def power_page():
    return [
        [[F("Shut down", ("confirm", "shutdown"), width=10), F("Restart", ("confirm", "restart"), width=10)]],
        [[P("Back", "mouse")]],
    ]


def power_off(what):
    """Shut down ("shutdown") or restart ("restart") this computer right away."""
    import subprocess
    flag = "/s" if what == "shutdown" else "/r"
    subprocess.Popen(["shutdown", flag, "/t", "0"], creationflags=0x08000000)


CONFIRM_TEXT = {"close": "Close the keyboard?", "shutdown": "Shut down the computer?", "restart": "Restart the computer?"}
confirm_what = "shutdown"  # set before showing the Are-you-sure page


def confirm_page():
    return [
        [[Key(CONFIRM_TEXT[confirm_what], None, "info", width=24)]],
        [[F("Yes", ("power", "yes"), width=6), F("No", ("power", "no"), width=6)]],
    ]


PAGES = {"letters": letters_page, "mouse": mouse_page, "numbers": numbers_page,
         "office": office_page, "settings": settings_page, "power": power_page,
         "confirm": confirm_page}

# colors (light blue panel, white letters, blue function keys, green page keys)
BG = "#b9c6f0"
COLORS = {"letter": ("white", "black"), "num": ("white", "black"), "func": ("#4f63d2", "white"),
          "page": ("#86dc86", "black"), "app": ("#ffc873", "black"), "word": ("#fff4c2", "black"), "info": ("#e6eafb", "black"),
          "cancel": ("#e53935", "white")}
BOX = "#e00000"  # red box around whatever is lit
BOX_WIDTH = 5
SQUARE = "#e53935"      # little red cancel square
SQUARE_LIT = "#4a0000"  # dark when it's the one lit
ON = ("#ff8c1a", "black")  # Shift/Ctrl/Alt turned on

# window styles
GWL_EXSTYLE = -20
WS_EX_TOPMOST, WS_EX_TOOLWINDOW, WS_EX_TRANSPARENT, WS_EX_NOACTIVATE = 0x8, 0x80, 0x20, 0x08000000
SW_HIDE, SW_SHOWNOACTIVATE = 0, 4
SWP_FLAGS = 0x1 | 0x2 | 0x10  # NOSIZE | NOMOVE | NOACTIVATE


def no_activate(widget, click_through=False):
    widget.update_idletasks()
    hwnd = user32.GetParent(widget.winfo_id()) or widget.winfo_id()
    style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
    style |= WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE
    if click_through:
        style |= WS_EX_TRANSPARENT
    user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style)
    return hwnd


# =====================================================================
# The keyboard
# =====================================================================
class SwitchKeyboard:
    def __init__(self, start_page="letters", start_visible=False):
        self.settings = load_saved(SETTINGS_FILE, DEFAULTS)
        if self.settings.get("position") not in POSITIONS:
            self.settings["position"] = DEFAULTS["position"]
        self.learned = load_saved(WORDS_FILE, {})
        self.pairs = load_saved(PAIRS_FILE, {})  # {previous word: {next word: count}}
        self.names = load_saved(NAMES_FILE, {})  # words you write with a capital (names)
        self.name_forms = load_saved(NAME_FORMS_FILE, {})  # exact spellings like McDonald
        self.base_pairs = {p: {w: len(ws.split()) - i for i, w in enumerate(ws.split())}
                           for p, ws in BASE_PAIRS.items() if ws}
        self.prev_word = "<s>"  # the last finished word, for next-word guesses
        self.base_score = {}
        for i, w in enumerate(BASE_WORDS):
            self.base_score.setdefault(w, len(BASE_WORDS) - i)
        # big English word list (pyspellchecker) for guesses and spelling fixes
        self.spell, self.known, self.freq = None, {}, {}
        try:
            from spellchecker import SpellChecker
            self.spell = SpellChecker()
            self.known = self.spell.word_frequency.dictionary          # every real word
            self.freq = {w: c for w, c in self.known.items()            # common ones, for guesses
                         if c >= 100 and w.replace("'", "").isalpha()}
        except Exception:
            pass
        self.all_words = set(self.base_score) | set(self.freq)

        self.root = tk.Tk()
        self.root.title(APP_NAME)
        self.root.overrideredirect(True)
        self.root.configure(bg=BG)
        self.root.attributes("-topmost", True)
        self.body = tk.Frame(self.root, bg=BG)
        self.body.pack(padx=6, pady=6)

        # direction arrow shown at the mouse pointer while moving / spinning
        self.ov = tk.Toplevel(self.root)
        self.ov.title(f"{APP_NAME} Arrow")
        self.ov.overrideredirect(True)
        self.ov.attributes("-topmost", True)
        self.ov.attributes("-transparentcolor", "#ff00ff")
        self.ov.configure(bg="#ff00ff")
        # covers every screen so the direction line can reach the edge
        vx, vy, vw, vh = virtual_screen()
        self.ov_origin = (vx, vy)
        self.ov_size = (vw, vh)
        self.ov_canvas = tk.Canvas(self.ov, width=vw, height=vh, bg="#ff00ff", highlightthickness=0)
        self.ov_canvas.pack()
        self.ov.geometry(f"{vw}x{vh}+{vx}+{vy}")
        self.ov.update()
        self.ov_hwnd = no_activate(self.ov, click_through=True)
        user32.ShowWindow(self.ov_hwnd, SW_HIDE)

        # state
        self.page = start_page if start_page in PAGES else "letters"
        self.visible = False
        self.mode = "scan"  # scan / move / spin / scroll
        self.level, self.r, self.g, self.k, self.loops = "row", 0, 0, 0, 0
        self.shift = self.ctrl = self.alt = False
        self.auto_shift = False  # Shift came on by itself after . ? ! (only for the next letter or guess)
        self.sentence_ended = False  # . ? ! typed right after a word: Shift comes on at the next space
        self.password_check = PasswordCheck()
        self.skip_learn = False  # couldn't tell if it's a password box: don't remember this word
        self.fix_cache = {}      # spelling fixes already looked up: {typed letters: words}
        self.fix_q = None
        self.buffer = ""
        self.auto_space = False  # True right after a guessed word typed "word "
        self.last_word = None    # the word just finished, for ⌫ to pick back up
        self.last_prev = None
        self.fix_words = set()   # guesses that are spelling fixes (they replace the typed word)
        self.resting = False     # Hide Off: showing but not scanning, waiting for a press
        self.snipping = False    # True while Snip box has the screen frozen
        self.snip_win = None
        self.preds = []
        self.timer = None
        self.motion_timer = None
        self.last_press = 0.0
        self.was_down = False
        self.jid = find_joystick()
        self.last_find = time.time()

        self.build()
        self.root.update()
        self.hwnd = no_activate(self.root)
        user32.ShowWindow(self.hwnd, SW_HIDE)

        if start_visible:
            self.root.after(300, self.show)
        self.tray_jobs = queue.Queue()  # menu clicks from the taskbar icon, run on the main thread
        self.tray = None
        self.start_tray()
        self.poll()


    # ------------------------------------------------------------ taskbar icon (by the clock)
    def start_tray(self):
        """Keyboard icon in the right part of the taskbar. Left click shows the keyboard;
        right click opens the menu."""
        try:
            import pystray
            from mouse_icons import app_icon
        except Exception:
            return
        job = self.tray_jobs.put
        menu = pystray.Menu(
            pystray.MenuItem("Show keyboard", lambda: job(self.tray_show), default=True),
            pystray.MenuItem("Settings", lambda: job(self.tray_settings)),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Close keyboard", lambda: job(self.tray_close)),
        )
        try:
            self.tray = pystray.Icon("SwitchKeyboard", app_icon(64), f"{APP_NAME} is running", menu)
            self.tray.run_detached()
        except Exception:
            self.tray = None


    def tray_show(self):
        if self.mode == "scan":
            self.show()

    def tray_settings(self):
        if self.mode == "scan":
            self.page = "settings"
            self.build()
            self.show()

    def tray_close(self):
        """Ask on a page the switch can answer (a Windows question box would block the switch)."""
        global confirm_what
        if self.mode != "scan":
            return
        confirm_what = "close"
        self.page = "confirm"
        self.build()
        self.show()


    def quit_app(self):
        self.closing = True
        try:
            if self.tray:
                self.tray.stop()
        except Exception:
            pass
        self.end_snip_box()
        self.root.destroy()

    # ------------------------------------------------------------ layout
    def size(self):
        """The Mouse page (and its Power pages) has its own size; every other page uses Keyboard size."""
        sid = "mouse_size" if self.page in ("mouse", "power", "confirm") else "size"
        return int(self.settings.get(sid, self.settings["size"]))

    def font(self):
        return ("Segoe UI", self.size(), "bold")

    def build(self):
        for child in self.body.winfo_children():
            child.destroy()
        self.rows = PAGES[self.page]()
        self.cells = []
        font = self.font()
        from tkinter import font as tkfont
        from PIL import ImageTk
        ik = int(tkfont.Font(root=self.root, font=font).metrics("linespace") * 1.9)  # picture key size
        self.icon_refs = []  # keep the pictures alive
        # spacing shrinks and grows with the keyboard size (20 = the original look)
        f = self.size() / 20
        bw = max(2, round(BOX_WIDTH * f))      # red box thickness
        gap = max(1, round(2 * f))             # between keys
        self.body.pack_configure(padx=max(2, round(6 * f)), pady=max(2, round(6 * f)))
        for row in self.rows:
            rframe = tk.Frame(self.body, bg=BG)
            rframe.pack(anchor="w", pady=max(1, round(3 * f)))
            row_cells = []
            for group in row:
                if not self.snipping and all(k.action == "endsnip" for k in group):
                    continue  # End snip only takes up room while snipping
                gframe = tk.Frame(rframe, bg=BG)
                gframe.pack(side="left", padx=(0, max(3, round(12 * f))), anchor="n")
                # little red square on the left: lights first inside the group, cancels and hides
                square = tk.Label(gframe, text="", font=("Segoe UI", max(4, self.size() // 2)),
                                  width=2, bd=0, highlightthickness=bw)
                square.pack(side="left", anchor="n", padx=(0, max(1, round(4 * f))), pady=gap)
                group_cells = [(Key("", "cancel", "cancel"), square)]
                kframe = tk.Frame(gframe, bg=BG)
                kframe.pack(side="left", anchor="n")
                use_grid = any(k.pos for k in group)
                if any(k.icon for k in group):
                    # mouse-picture groups: every cell the same size
                    for i in range(max(k.pos[0] for k in group if k.pos) + 1):
                        kframe.grid_rowconfigure(i, minsize=ik + 2 * bw + 2 * gap)
                for key in group:
                    if key.icon:
                        from mouse_icons import mouse_icon
                        pic = ImageTk.PhotoImage(mouse_icon(key.icon, int(ik * 0.88)), master=self.root)
                        self.icon_refs.append(pic)
                        lab = tk.Label(kframe, image=pic, width=int(ik * key.iw), height=ik,
                                       bd=0, highlightthickness=bw)
                    elif key.pic:
                        # small picture, same height as the word keys beside it
                        from mouse_icons import small_icon
                        kh = int(ik / 1.9) + 2 * max(0, round(2 * f))
                        pic = ImageTk.PhotoImage(small_icon(key.pic, int(kh * 0.9)), master=self.root)
                        self.icon_refs.append(pic)
                        lab = tk.Label(kframe, image=pic, width=int(kh * 1.4), height=kh,
                                       bd=0, highlightthickness=bw)
                    else:
                        width = key.width or max(2, len(key.label))
                        lab = tk.Label(kframe, text=key.label, font=font, width=width,
                                       padx=max(1, round(4 * f)), pady=max(0, round(2 * f)),
                                       bd=0, highlightthickness=bw)
                    if use_grid:
                        lab.grid(row=key.pos[0], column=key.pos[1], columnspan=key.span,
                                 padx=gap, pady=gap, sticky="nsew")
                    else:
                        lab.pack(side="left", padx=gap, fill="y")
                    group_cells.append((key, lab))
                row_cells.append(group_cells)
            self.cells.append(row_cells)
        self.paint()
        self.place()

    def place(self):
        self.root.update_idletasks()
        w, h = self.root.winfo_reqwidth(), self.root.winfo_reqheight()
        left, top, right, bottom = work_area()
        pos = self.settings["position"]
        m = 10
        x = {"left": left + m, "right": right - w - m}.get(pos.split()[-1], left + (right - left - w) // 2)
        if pos.startswith("top"):
            y = top + m
        elif pos == "middle":
            y = top + (bottom - top - h) // 2
        else:
            y = bottom - h - m
        self.root.geometry(f"{w}x{h}+{x}+{y}")

    # ------------------------------------------------------------ what can be picked
    def selectable(self, key):
        if key.kind == "info" or key.action is None:
            return False
        if key.action == "endsnip":
            return self.snipping  # only while snipping
        if key.kind == "word":
            return key.action[1] < len(self.preds)
        return True

    def sel_keys(self, r, g):
        cells = self.cells[r][g]
        real = [k for k, (key, _) in enumerate(cells) if key.kind != "cancel" and self.selectable(key)]
        if len(real) <= 1:
            return real  # one key: picked right away, no cancel needed
        return [k for k, (key, _) in enumerate(cells) if key.kind == "cancel"] + real

    def sel_groups(self, r):
        return [g for g in range(len(self.cells[r])) if self.sel_keys(r, g)]

    def sel_rows(self):
        return [r for r in range(len(self.cells)) if self.sel_groups(r)]

    # ------------------------------------------------------------ drawing
    def wrap_word(self, word, chars):
        """A guess too long for its key goes onto two (or more) lines, split with a hyphen."""
        from tkinter import font as tkfont
        if getattr(self, "_wrap_font", (None,))[0] != self.font():  # made once per size
            self._wrap_font = (self.font(), tkfont.Font(root=self.root, font=self.font()))
        f = self._wrap_font[1]
        room = f.measure("0") * chars  # a Label's width counts in "0"s
        if not word or f.measure(word) <= room:
            return word
        lines, rest = [], word
        while f.measure(rest) > room and len(rest) > 2:
            cut = len(rest) - 1
            while cut > 1 and f.measure(rest[:cut] + "-") > room:
                cut -= 1
            lines.append(rest[:cut] + "-")
            rest = rest[cut:]
        return "\n".join(lines + [rest])

    def paint(self):
        word_lines = 1
        for r, row in enumerate(self.cells):
            for g, group in enumerate(row):
                for k, (key, lab) in enumerate(group):
                    bg, fg = COLORS[key.kind]
                    text = key.label
                    if key.kind == "letter" and key.label.isalpha():
                        text = key.label.upper() if self.shift else key.label
                    elif key.kind == "word":
                        i = key.action[1]
                        text = self.wrap_word(self.preds[i] if i < len(self.preds) else "", key.width)
                        word_lines = max(word_lines, text.count("\n") + 1)
                    elif key.sid:
                        row_def = next(s for s in SETTING_ROWS if s[0] == key.sid)
                        text = f"{row_def[1]}: {row_def[2](self.settings[key.sid])}"
                    if key.action in ("shift", "ctrl", "alt") and getattr(self, key.action):
                        bg, fg = ON
                    if key.action == "endsnip" and not self.snipping:
                        text, bg, fg = "", BG, BG  # blank until snipping
                    lit = False
                    if key.kind == "cancel":
                        # the square is only picked while scanning keys inside its group
                        lit = (self.mode == "scan" and self.level == "key" and
                               (r, g, k) == (self.r, self.g, self.k))
                        sq_bg = SQUARE_LIT if lit else SQUARE
                        if not any(self.selectable(gk) for gk, _ in group if gk.kind != "cancel"):
                            sq_bg = BG  # nothing to pick in this group right now (End snip): hide the square
                        lab.configure(bg=sq_bg, highlightbackground=BOX if lit else BG,
                                      highlightcolor=BOX if lit else BG)
                        continue
                    if self.selectable(key) and r == self.r:
                        if self.mode != "scan":
                            lit = (g, k) == (self.g, self.k)
                        elif self.level == "row":
                            lit = True
                        elif self.level == "group":
                            lit = g == self.g
                        else:
                            lit = (g, k) == (self.g, self.k)
                    lab.configure(text=text, bg=bg, fg=fg,
                                  highlightbackground=BOX if lit else BG,
                                  highlightcolor=BOX if lit else BG)
        # a long guess made the row taller (or it's short again): resize the keyboard to fit
        if word_lines != getattr(self, "word_lines", 1):
            self.word_lines = word_lines
            if getattr(self, "visible", False):
                self.place()

    # ------------------------------------------------------------ show / hide
    def show(self):
        self.visible = True
        self.update_predictions()
        self.place()
        user32.ShowWindow(self.hwnd, SW_SHOWNOACTIVATE)
        user32.SetWindowPos(self.hwnd, -1, 0, 0, 0, 0, SWP_FLAGS)
        self.start_scan()

    def hide(self):
        self.visible = False
        self.resting = False
        self.cancel_timer()
        user32.ShowWindow(self.hwnd, SW_HIDE)

    def hiding_on(self):
        return bool(self.settings.get("hide", True))

    def after_key(self):
        """After a key: hide (Hide On), or stay up and wait for the next press (Hide Off).
        """
        if self.hiding_on():
            self.hide()
        else:
            self.show()
            self.stop_scan()

    def stop_scan(self):
        """No press for a while, or the red square: hide (Hide On), or stay up
        and wait without scanning until the next press (Hide Off)."""
        if self.hiding_on():
            self.hide()
        else:
            self.cancel_timer()
            self.mode = "scan"
            self.resting = True
            self.r = -1  # nothing lit
            self.paint()

    def come_back(self, delay=250):
        """With Hide Off, bring the keyboard back after it stepped aside (mouse moves, clicks, snips)."""
        if not self.hiding_on():
            self.root.after(delay, lambda: (not self.visible and self.mode == "scan") and self.after_key())

    # ------------------------------------------------------------ scanning
    def cancel_timer(self):
        if self.timer:
            self.root.after_cancel(self.timer)
            self.timer = None

    def schedule(self, first=False):
        self.cancel_timer()
        secs = float(self.settings["scan"]) * (1.5 if first else 1.0)
        self.timer = self.root.after(int(secs * 1000), self.tick)

    def start_scan(self):
        self.mode = "scan"
        self.resting = False
        rows = self.sel_rows()
        self.level, self.r, self.loops = "row", rows[0] if rows else 0, 0
        self.paint()
        self.schedule(first=True)

    @staticmethod
    def step(lst, cur):
        i = lst.index(cur) + 1 if cur in lst else 0
        if i >= len(lst):
            return lst[0], True
        return lst[i], False

    def tick(self):
        self.timer = None
        if not self.visible or self.mode != "scan":
            return
        if self.level == "row":
            self.r, wrapped = self.step(self.sel_rows(), self.r)
            if wrapped:
                self.loops += 1
                if self.loops >= int(self.settings["rounds"]):
                    self.stop_scan()
                    return
        elif self.level == "group":
            self.g, wrapped = self.step(self.sel_groups(self.r), self.g)
            if wrapped:
                self.loops += 1
                if self.loops >= KEY_LOOPS:  # 2 scans with no press: hide / stop
                    self.stop_scan()
                    return
        else:
            self.k, wrapped = self.step(self.sel_keys(self.r, self.g), self.k)
            if wrapped:
                self.loops += 1
                if self.loops >= KEY_LOOPS:  # 2 scans with no press: hide / stop
                    self.stop_scan()
                    return
        self.paint()
        self.schedule()

    def enter_row(self):
        groups = self.sel_groups(self.r)
        if not groups:
            return self.start_scan()
        self.g = groups[0]
        if len(groups) == 1:
            return self.enter_group()
        self.level, self.loops = "group", 0
        self.paint()
        self.schedule(first=True)

    def enter_group(self):
        keys = self.sel_keys(self.r, self.g)
        if not keys:
            return self.start_scan()
        self.k = keys[0]
        if len(keys) == 1:
            return self.activate()
        self.level, self.loops = "key", 0
        self.paint()
        self.schedule(first=True)

    # ------------------------------------------------------------ switch press
    def press(self):
        # mouse moves / spin / scroll / repeating arrows run with the keyboard hidden
        if self.mode in ("move", "scroll", "repeat"):
            self.stop_motion()
            return
        if self.mode == "spin":
            self.start_move(self.angle, self.spin_drag)
            return
        if not self.visible:
            self.show()
            return
        if self.resting:  # Hide Off and waiting: start scanning again
            self.start_scan()
            return
        self.cancel_timer()
        if self.level == "row":
            self.enter_row()
        elif self.level == "group":
            self.enter_group()
        else:
            self.activate()

    def activate(self):
        self.cancel_timer()
        key = self.cells[self.r][self.g][self.k][0]
        result = self.do(key.action)
        # Every button hides the keyboard. Mouse moves, spin and scroll
        # ("busy") keep going until the next press, then hide.
        if result in ("hide", "restart", "same"):
            self.after_key()
        elif result == "stop":
            self.stop_scan()
        elif result == "stay":
            self.start_scan()  # the one exception: the Are-you-sure page stays up

    # ------------------------------------------------------------ actions
    def mods(self):
        return [m for m in ("ctrl", "alt") if getattr(self, m)]

    def key_mods(self):
        """Ctrl, Alt and Shift for a key press. A Shift that came on by itself doesn't count."""
        return self.mods() + (["shift"] if self.shift and not self.auto_shift else [])

    def clear_mods(self):
        self.shift = self.ctrl = self.alt = self.auto_shift = False

    def secret(self):
        """True in a password box; None if there was no answer in time."""
        return self.password_check.ask()

    def do(self, action):
        name = action if isinstance(action, str) else action[0]
        # ⌫ right after a finished word ("computer |") removes the space and picks the
        # word back up, so the guesses can help finish it ("computers")
        resume = (name == "bksp" and not self.buffer and self.auto_space
                  and self.last_word and not self.mods() and not self.shift)
        if name not in ("char", "word", "shift", "ctrl", "alt", "page", "set", "cancel"):
            self.auto_space = False  # cursor moved or text changed some other way
        if name not in ("char", "shift", "ctrl", "alt", "page", "set", "cancel"):
            self.sentence_ended = False
        if name in ("arrow", "esc", "keys", "app", "close", "click", "double", "hold",
                    "letgo", "rclick", "move", "spin", "scroll"):
            self.prev_word = None  # moved somewhere else: the last word no longer applies
        if name == "bksp" and not self.buffer and not resume:
            self.prev_word = None  # deleting back into the last word

        if name == "char":
            ch = action[1]
            mods = self.mods()
            secret = False if mods else self.secret()
            if secret and self.auto_shift:
                self.shift = self.auto_shift = False
            if ch.isalpha() and self.shift:
                ch = ch.upper()
            if secret:  # password box: type it plainly and remember nothing
                type_text(ch)
                if ch.isalpha():
                    self.shift = False
                self.buffer, self.last_word, self.prev_word, self.auto_space = "", None, None, False
                self.sentence_ended = False
                self.update_predictions()
                return "hide"
            if secret is None:
                self.skip_learn = True
            if mods:
                self.sentence_ended = False
                char_with_mods(ch.lower() if ch.isalpha() else ch, self.key_mods())
                self.buffer = ""
                self.clear_mods()
                self.auto_space = False
            elif ch in PUNCT and self.auto_space:
                # "hello |" + "." -> "hello. " (drop the word's extra space, add one after)
                press_vk(VK["bksp"])
                type_text(ch + " ")
                self.track_char(ch)
                self.last_word = None  # ⌫ now would remove the space after the mark
                if ch in SENTENCE_END:
                    self.shift = self.auto_shift = True  # next word starts with a capital
            else:
                if not ch.isalpha() and ch != "'" and self.buffer in I_WORDS:
                    # "i " -> "I ", "i'm " -> "I'm ": swap the small i for a capital
                    for _ in self.buffer:
                        press_vk(VK["bksp"])
                    self.buffer = "I" + self.buffer[1:]
                    type_text(self.buffer)
                type_text(ch)
                if ch.isalpha():
                    self.shift = self.auto_shift = False
                self.track_char(ch)
                # a space from the space key counts too: "hello " + "." -> "hello. "
                self.auto_space = ch == " "
                # "hello." + space: next word starts with a capital (but not in google.com or 3.5)
                if ch in SENTENCE_END:
                    self.sentence_ended = True
                elif ch == " " and self.sentence_ended:
                    self.shift = self.auto_shift = True
                    self.sentence_ended = False
                elif ch not in "'\")":  # a closing quote or ) may come before the space
                    self.sentence_ended = False
            self.update_predictions()
            return "hide"

        if name == "cancel":
            # wrong group: back out (hide, or with Hide Off stop and wait)
            return "stop"

        if name == "word":
            self.pick_word(action[1])
            return "hide"

        if name in ("shift", "ctrl", "alt"):
            setattr(self, name, not getattr(self, name))
            if name == "shift":
                self.auto_shift = False  # this one was chosen
            return "restart"

        if name == "arrow":
            # arrows keep going until the next switch press
            mods = self.key_mods()
            self.buffer = ""
            self.start_repeat(VK[action[1]], mods)
            return "busy"

        if name in ("enter", "tab", "bksp", "esc", "del"):
            vkname = name
            mods = self.key_mods()
            press_vk(VK[vkname], mods, vkname in EXTENDED_KEYS)
            if resume:
                self.buffer, self.prev_word = self.last_word, self.last_prev
                self.last_word = None
            elif name == "bksp" and not mods:
                self.buffer = self.buffer[:-1]
            elif name in ("enter", "tab") and not mods:
                self.learn(self.buffer)
                self.buffer = ""
                if name == "enter":
                    self.prev_word = "<s>"  # new line: start-of-sentence guesses
            else:
                self.buffer = ""
            self.clear_mods()
            self.update_predictions()
            return "hide"

        if name == "save":
            press_vk(VK["s"], ["ctrl"])
            return "hide"
        if name == "print":
            press_vk(VK["p"], ["ctrl"])
            return "hide"
        if name == "close":
            press_vk(VK["f4"], ["alt"])
            self.buffer = ""
            return "hide"

        if name == "keys":
            key = action[2]
            press_vk(VK.get(key, ord(key.upper())), action[1])
            self.buffer = ""
            self.clear_mods()
            self.update_predictions()
            return "hide"

        if name == "app":
            try:
                open_normally(action[1])
            except Exception:
                pass
            self.buffer = ""
            return "hide"


        if name == "page":
            target = action[1]
            self.page = target
            self.build()
            return "restart"

        if name == "snip":
            # hide first so the keyboard isn't in the picture
            self.hide()
            self.buffer = ""
            if action[1] == "box":
                self.root.after(250, self.start_snip_box)
            else:
                self.root.after(250, lambda: self.snip_now(action[1]))
            return "done"


        if name == "endsnip":
            self.end_snip_box()
            return "hide"

        if name == "confirm":
            # Shut down / Restart: ask "Are you sure?" and keep the keyboard showing for the answer
            global confirm_what
            confirm_what = action[1]
            self.page = "confirm"
            self.build()
            return "stay"

        if name == "power":
            what = confirm_what
            self.page = "mouse"
            self.build()
            if action[1] == "yes":
                if what == "close":
                    self.root.after(50, self.quit_app)
                else:
                    power_off(what)
            return "hide"

        if name == "move":
            self.start_move(action[1], action[2])
            return "busy"
        if name == "spin":
            self.start_spin(action[1])
            return "busy"
        if name == "scroll":
            self.start_scroll(action[1])
            return "busy"

        if name in ("click", "double", "hold", "letgo", "rclick"):
            self.hide()
            self.buffer = ""
            self.root.after(80, lambda: self.mouse_button(name))
            self.come_back(350)  # Hide Off: back on screen after the click
            return "done"

        if name == "set":
            self.change_setting(action[1], action[2])
            return "same"

        return "restart"

    def mouse_button(self, name):
        if self.snipping:
            u = user32.WindowFromPoint
            u.argtypes = [wintypes.POINT]
            x, y = cursor_pos()
            b = ctypes.create_unicode_buffer(120)
            user32.GetWindowTextW(user32.GetAncestor(u(wintypes.POINT(x, y)), 2), b, 120)
            snip_log(f"mouse {name} at {x},{y}, window under mouse: {b.value!r}")
        if name == "click":
            mouse_event(M_LEFTDOWN); mouse_event(M_LEFTUP)
        elif name == "double":
            mouse_event(M_LEFTDOWN); mouse_event(M_LEFTUP)
            time.sleep(0.05)
            mouse_event(M_LEFTDOWN); mouse_event(M_LEFTUP)
        elif name == "hold":
            mouse_event(M_LEFTDOWN)
        elif name == "letgo":
            mouse_event(M_LEFTUP)
        elif name == "rclick":
            mouse_event(M_RIGHTDOWN); mouse_event(M_RIGHTUP)

    # ------------------------------------------------------------ snipping
    def toast(self, message):
        """A small note near the bottom of the screen for a couple of seconds."""
        t = tk.Toplevel(self.root)
        t.title(f"{APP_NAME} Note")
        t.overrideredirect(True)
        t.attributes("-topmost", True)
        tk.Label(t, text=message, font=("Segoe UI", 18, "bold"), bg="#202020", fg="white",
                 padx=18, pady=10).pack()
        t.update_idletasks()
        left, top, right, bottom = work_area()
        w, h = t.winfo_reqwidth(), t.winfo_reqheight()
        t.geometry(f"+{left + (right - left - w) // 2}+{bottom - h - 40}")
        no_activate(t, click_through=True)
        self.root.after(2500, t.destroy)

    def snip_now(self, kind):
        """Snip the whole screen (where the mouse is) or the window being used."""
        try:
            box = monitor_box_at_cursor() if kind == "screen" else window_box(user32.GetForegroundWindow())
            self.finish_snip(grab(box))
        except Exception:
            self.toast("Couldn't take the snip")
        self.come_back(100)  # Hide Off: back on screen after the snip

    def finish_snip(self, img):
        save = bool(self.settings.get("save_snips", True))
        save_snip(img, save)
        self.toast("Snip copied and saved on the Desktop" if save else "Snip copied")

    def start_snip_box(self):
        """Freeze the screen in a window of our own, so the keyboard can stay on top of it
        while a box is dragged with the Mouse page (Hold, move, Let go)."""
        from PIL import ImageTk
        self.end_snip_box()
        vx, vy, vw, vh = virtual_screen()
        self.snip_origin = (vx, vy)
        self.snip_img = grab((vx, vy, vx + vw, vy + vh))
        w = tk.Toplevel(self.root)
        w.title(f"{APP_NAME} Snip")
        w.overrideredirect(True)  # not "always on top", so the keyboard can stay above it
        w.geometry(f"{vw}x{vh}+{vx}+{vy}")
        c = tk.Canvas(w, width=vw, height=vh, highlightthickness=0, cursor="crosshair")
        c.pack()
        self.snip_photo = ImageTk.PhotoImage(self.snip_img, master=w)
        c.create_image(0, 0, image=self.snip_photo, anchor="nw")
        left, top, right, _ = work_area()
        c.create_text((left + right) // 2 - vx, top - vy + 30,
                      text="Snip: use Hold, move the mouse, then Let go.   To stop, pick End snip.",
                      font=("Segoe UI", 20, "bold"), fill="white")
        self.snip_rect = None
        self.snip_start = None

        def press(e):
            snip_log(f"press at {e.x},{e.y}")
            self.snip_start = (e.x, e.y)
            if self.snip_rect:
                c.delete(self.snip_rect)
            self.snip_rect = c.create_rectangle(e.x, e.y, e.x, e.y, outline="#e00000", width=4)

        def motion(e):
            if self.snip_start and self.snip_rect:
                c.coords(self.snip_rect, *self.snip_start, e.x, e.y)

        def release(e):
            snip_log(f"release at {e.x},{e.y} (started at {self.snip_start})")
            if not self.snip_start:
                return
            x0, y0 = self.snip_start
            x1, y1 = e.x, e.y
            self.snip_start = None
            box = (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))
            if box[2] - box[0] < 8 or box[3] - box[1] < 8:
                return  # too small: probably a stray click, keep snipping
            img = self.snip_img.crop(box)
            self.end_snip_box()
            try:
                self.finish_snip(img)
            except Exception:
                self.toast("Couldn't save the snip")
            self.come_back(400)  # Hide Off: back on screen after the snip

        c.bind("<ButtonPress-1>", press)
        c.bind("<B1-Motion>", motion)
        c.bind("<ButtonRelease-1>", release)
        w.update()
        snip_hwnd = user32.GetParent(w.winfo_id()) or w.winfo_id()
        style = user32.GetWindowLongW(snip_hwnd, GWL_EXSTYLE)
        user32.SetWindowLongW(snip_hwnd, GWL_EXSTYLE, style | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE)
        self.snip_hwnd = snip_hwnd
        self.snip_win = w
        self.root.after(50, self.keep_snip_order)
        self.snipping = True
        snip_log(f"Snip box started, frozen screen {vw}x{vh} at {vx},{vy}")
        # bring up the Mouse page on top of the frozen screen (a moment later, after the
        # frozen screen has finished appearing, so the keyboard lands above it)
        self.page = "mouse"
        self.build()
        self.root.after(200, self.show)
        self.root.after(600, lambda: user32.SetWindowPos(self.hwnd, -1, 0, 0, 0, 0, SWP_FLAGS))

    def keep_snip_order(self):
        """While snipping, keep the frozen screen always on top (so Chrome or other windows
        can't come in front of it), with the keyboard and the red arrow above it."""
        if not self.snipping or getattr(self, "snip_win", None) is None:
            return
        user32.SetWindowPos(self.snip_hwnd, -1, 0, 0, 0, 0, SWP_FLAGS)
        if self.visible:
            user32.SetWindowPos(self.hwnd, -1, 0, 0, 0, 0, SWP_FLAGS)
        if self.mode in ("move", "spin"):
            user32.SetWindowPos(self.ov_hwnd, -1, 0, 0, 0, 0, SWP_FLAGS)
        self.root.after(300, self.keep_snip_order)

    def end_snip_box(self):
        if getattr(self, "snip_win", None) is not None:
            snip_log("Snip box ended")
            try:
                self.snip_win.destroy()
            except Exception:
                pass
        self.snip_win = None
        self.snipping = False
        self.snip_img = None
        if self.page == "mouse" and hasattr(self, "cells"):
            self.build()  # take the End snip key away again

    # ------------------------------------------------------------ settings
    def change_setting(self, sid, which):
        row = next(s for s in SETTING_ROWS if s[0] == sid)
        delta = row[3][1] if which == 0 else row[4][1]
        if sid == "position":
            i = POSITIONS.index(self.settings["position"])
            self.settings["position"] = POSITIONS[(i + delta) % len(POSITIONS)]
        elif sid in ("save_snips", "hide", "small_slow"):
            self.settings[sid] = delta  # the Yes/On key sets True, the No/Off key sets False
        else:
            lo, hi = row[5], row[6]
            v = self.settings[sid] + delta
            v = max(lo, min(hi, v))
            self.settings[sid] = round(v, 1) if isinstance(delta, float) else int(v)
        self.settings["changed_at"] = time.time()  # for sync: the newest settings win
        save_json(SETTINGS_FILE, self.settings)
        if sid in ("size", "mouse_size", "position"):
            self.build()
        else:
            self.paint()

    # ------------------------------------------------------------ word prediction
    def track_char(self, ch):
        if ch.isalpha() or (ch == "'" and self.buffer):
            self.buffer += ch
        else:
            if ch == " " and self.buffer:
                # remember the word so ⌫ right away can pick it back up
                self.last_word, self.last_prev = self.buffer, self.prev_word
            else:
                self.last_word = None
            self.learn(self.buffer)
            self.buffer = ""
            if ch in SENTENCE_END:
                self.prev_word = "<s>"  # new sentence

    def learn(self, word):
        if self.skip_learn:
            self.skip_learn, self.prev_word = False, None
            return
        w = word.lower().strip("'")
        if len(w) < 2 and w not in ("a", "i"):
            return
        if not all(c.isalpha() or c == "'" for c in w):
            return
        self.learned[w] = self.learned.get(w, 0) + 1
        save_json(WORDS_FILE, self.learned)
        # a capital in the middle of a sentence means it's a name: remember to capitalize it
        if word.strip("'")[:1].isupper() and self.prev_word not in ("<s>", None) and w not in I_WORDS:
            self.names[w] = self.names.get(w, 0) + 1
            save_json(NAMES_FILE, self.names)
        # a capital inside the name (McDonald): remember the exact spelling
        if inner_capitals(word) and self.name_forms.get(w) != word.strip("'"):
            self.name_forms[w] = word.strip("'")
            save_json(NAME_FORMS_FILE, self.name_forms)
        # remember which word came after which, for next-word guesses
        if self.prev_word:
            nxt = self.pairs.setdefault(self.prev_word, {})
            nxt[w] = nxt.get(w, 0) + 1
            save_json(PAIRS_FILE, self.pairs)
        self.prev_word = w

    def start_scoring(self):
        """Totals that score() needs, worked out once for each new set of guesses."""
        p = self.prev_word
        self.after_prev = self.pairs.get(p, {}) if p else {}
        self.after_base = self.base_pairs.get(p, {}) if p else {}
        self.after_total = sum(self.after_prev.values()) + 0.3 * sum(self.after_base.values())
        self.words_total = sum(self.learned.values()) + 1000

    def score(self, w):
        """How likely this word is next: how often it's used in general (your own words, names,
        the starter list, then how common it is), mixed with how often it follows the last word.
        The more often the last word has been typed, the more the second part counts."""
        general = (self.learned.get(w, 0) + self.base_score.get(w, 0) / len(BASE_WORDS) * 2
                   + min(self.names.get(w, 0), 50) * 0.02  # names (contacts) come up easily
                   + math.log10(self.freq.get(w, 0) + 1) * 0.05) / self.words_total
        after = self.after_prev.get(w, 0) + 0.3 * self.after_base.get(w, 0)
        return (after + 2 * general) / (self.after_total + 2)

    def is_known(self, w):
        """A real word, a name, or one you've typed at least NEW_WORD_TIMES times (so not just a typo)."""
        return w in self.known or w in self.base_score or w in self.names or w in self.name_forms \
            or self.learned.get(w, 0) >= NEW_WORD_TIMES

    def is_name(self, w):
        """Show this word with a capital? Days, months, contacts, and words you capitalize."""
        if w in ALWAYS_CAP:
            return True
        caps = self.names.get(w, 0)
        return caps > 0 and caps >= self.learned.get(w, 0) - caps  # capital at least half the time

    def show_word(self, w, cap=False):
        if not (cap or w in I_WORDS or self.is_name(w)):
            return w
        return self.name_forms.get(w) or w[0].upper() + w[1:]  # McDonald keeps its inside capital

    def update_predictions(self):
        b = self.buffer.lower()
        # before any letters, only the starter list and your words (fast); after, the big list
        pool = (self.all_words if b else set(self.base_score)) | set(self.learned)
        if b:
            pool = pool | set(self.names)  # names from contacts, even ones not in the dictionary
        if self.prev_word:
            pool = pool | set(self.pairs.get(self.prev_word, {})) | set(self.base_pairs.get(self.prev_word, {}))
        if b:
            pool = [w for w in pool if w.startswith(b) and w != b]
        pool = [w for w in pool if self.is_known(w) and not BLOCKED_WORDS.match(w)]
        self.start_scoring()
        best = sorted(pool, key=self.score, reverse=True)[:5]
        # spell check: few or no real words start with these letters -> offer the closest words
        fixes = []
        if self.spell and len(b) >= 3 and len(best) < 5 and not self.is_known(b):
            cands = self.fix_cache.get(b)
            if cands is None:  # look them up in the background; found_fixes() adds them
                cands = ()
                self.look_up_fixes(b)
            cands = [w for w in cands if w != b and w not in best and not BLOCKED_WORDS.match(w)]
            fixes = sorted(cands, key=lambda w: (self.learned.get(w, 0), self.known.get(w, 0)),
                           reverse=True)[:5 - len(best)]
        self.fix_words = set(fixes)
        # capitalize guesses if the word was started with a capital, or Shift is on
        cap = (bool(self.buffer) and self.buffer[0].isupper()) or (not self.buffer and self.shift)
        self.preds = [self.show_word(w, cap) for w in fixes + best]

    def spelling_fixes(self, word):
        """Real words one change away, or if there are none, two changes away. Same answers as the
        spell checker's own candidates(), but in small steps, so the switch never has to wait."""
        near = self.spell.edit_distance_1(word)
        found = self.spell.known(near)
        if not found:
            for w in near:
                if self.fix_q is not None and not self.fix_q.empty():
                    return None  # you typed on: stop, and look up the newer word
                found |= {x for x in self.spell.edit_distance_1(w) if x in self.known}
                time.sleep(0.001)  # let the keyboard go first
        return self.spell.known(found)

    def look_up_fixes(self, b):
        """Find spelling fixes in the background: a long word can take a second, and the
        switch has to keep working meanwhile."""
        if self.fix_q is None:
            import threading
            self.fix_q = queue.Queue()

            def work():
                while True:
                    word = self.fix_q.get()
                    while not self.fix_q.empty():  # typed on already: only the newest matters
                        word = self.fix_q.get()
                    try:
                        found = self.spelling_fixes(word)
                    except Exception:
                        found = ()
                    if found is None:
                        continue
                    self.tray_jobs.put(lambda w=word, f=tuple(found): self.found_fixes(w, f))
            threading.Thread(target=work, daemon=True).start()
        self.fix_q.put(b)

    def found_fixes(self, b, found):
        if len(self.fix_cache) > 500:
            self.fix_cache.clear()
        self.fix_cache[b] = found
        if not found or self.buffer.lower() != b:
            return
        if self.visible and self.page == "letters" and self.mode == "scan" and self.level == "key" and self.r == 0 \
                and not self.resting:
            return  # a guess is being picked right now: don't change the words now
        self.update_predictions()
        if self.visible:
            self.paint()

    def pick_word(self, i):
        if i >= len(self.preds):
            return
        word = self.preds[i]
        typed = self.buffer
        self.clear_mods()
        if self.secret() is not False:
            self.skip_learn = True
        if word.lower() in self.fix_words or not word.startswith(typed):
            # spelling fix, or a name that needs its capital: erase what was typed and put in the word
            for _ in typed:
                press_vk(VK["bksp"])
            type_text(word + " ")
        else:
            type_text(word[len(typed):] + " ")
        self.last_word, self.last_prev = word, self.prev_word  # for ⌫ to pick it back up
        self.learn(word)
        self.buffer = ""
        self.auto_space = True  # a following . , ? ! : ; will remove this space
        self.update_predictions()

    # ------------------------------------------------------------ mouse moving
    def show_arrow(self):
        # long red line from the pointer to the edge of the screen
        cx, cy = cursor_pos()
        x, y = cx - self.ov_origin[0], cy - self.ov_origin[1]
        w, h = self.ov_size
        a = math.radians(self.angle)
        dx, dy = math.cos(a), math.sin(a)
        ts = []
        if dx > 1e-6: ts.append((w - 1 - x) / dx)
        if dx < -1e-6: ts.append(-x / dx)
        if dy > 1e-6: ts.append((h - 1 - y) / dy)
        if dy < -1e-6: ts.append(-y / dy)
        t = max(0, min(ts)) if ts else 0
        ex, ey = x + dx * t, y + dy * t
        c = self.ov_canvas
        c.delete("all")
        c.create_line(x, y, ex, ey, fill="white", width=10)
        c.create_line(x, y, ex, ey, fill="#e00000", width=5)
        c.create_oval(x - 12, y - 12, x + 12, y + 12, outline="white", width=7)
        c.create_oval(x - 12, y - 12, x + 12, y + 12, outline="#e00000", width=4)
        user32.ShowWindow(self.ov_hwnd, SW_SHOWNOACTIVATE)
        user32.SetWindowPos(self.ov_hwnd, -1, 0, 0, 0, 0, SWP_FLAGS)

    def hide_arrow(self):
        user32.ShowWindow(self.ov_hwnd, SW_HIDE)

    def cancel_motion(self):
        if self.motion_timer:
            self.root.after_cancel(self.motion_timer)
            self.motion_timer = None

    def start_move(self, angle, drag):
        self.hide()
        self.cancel_motion()
        self.mode, self.angle, self.drag = "move", angle, drag
        if self.snipping:
            snip_log(f"move {'drag ' if drag else ''}angle {angle} from {cursor_pos()}")
        if drag:
            mouse_event(M_LEFTDOWN)
        self.fx, self.fy = cursor_pos()
        self.last_t = time.time()
        self.magnet, self.near_box = False, None
        self.start_magnet()
        self.paint()
        self.show_arrow()
        self.move_tick()

    def start_magnet(self):
        """Watch what's under the pointer while it moves (in the background, so a slow app can't stall the mouse)."""
        import threading
        t = getattr(self, "magnet_thread", None)
        if t and t.is_alive():
            return

        def watch():
            try:
                _ole32.CoInitialize(None)
            except Exception:
                pass
            while self.mode == "move":
                try:
                    x, y = cursor_pos()
                    if self.settings.get("small_slow", True):
                        near = self.near_box
                        if near and in_box(near[0], x, y):  # already know this button; no need to ask again
                            self.magnet = near[1]
                            time.sleep(0.02)
                            continue
                        box = clickable_box(x, y)
                        if box is not None:
                            self.magnet = slow_factor(box, self.angle)
                        elif pointer_is_hand():
                            self.magnet = MAGNET_SLOW
                        else:  # a small button just ahead: start slowing before it
                            g = math.radians(self.angle)
                            box = clickable_box(int(x + AHEAD_PX * math.cos(g)), int(y + AHEAD_PX * math.sin(g)))
                            f = slow_factor(box, self.angle) if box is not None else MAGNET_SLOW
                            self.near_box = (box, f) if f < MAGNET_SLOW else None
                            self.magnet = AHEAD_SLOW if f < MAGNET_SLOW else False
                    else:
                        self.magnet = MAGNET_SLOW if pointer_is_hand() or clickable_at(x, y) else False
                except Exception:
                    self.magnet = False
                time.sleep(0.04)
            self.magnet = False

        self.magnet_thread = threading.Thread(target=watch, daemon=True)
        self.magnet_thread.start()

    def move_tick(self):
        if self.mode != "move":
            return
        now = time.time()
        dt, self.last_t = now - self.last_t, now
        speed = float(self.settings["mouse_speed"])
        slow = getattr(self, "magnet", False)  # read once: the watcher changes it
        near = getattr(self, "near_box", None)
        if near and in_box(near[0], self.fx, self.fy):
            slow = near[1]  # just reached the small button that was ahead
        if slow:
            speed *= slow  # over a link or button: slow down so it's easy to stop on
        a = math.radians(self.angle)
        vx, vy, vw, vh = virtual_screen()
        self.fx = max(vx, min(vx + vw - 1, self.fx + math.cos(a) * speed * dt))
        self.fy = max(vy, min(vy + vh - 1, self.fy + math.sin(a) * speed * dt))
        ok = user32.SetCursorPos(int(round(self.fx)), int(round(self.fy)))
        self.last_setpos = (bool(ok), kernel32.GetLastError() if not ok else 0)
        self.show_arrow()
        self.motion_timer = self.root.after(16, self.move_tick)

    def start_spin(self, drag):
        self.hide()
        self.cancel_motion()
        self.mode, self.angle, self.spin_drag, self.spin_steps = "spin", -90, drag, 0
        self.paint()
        self.show_arrow()
        self.motion_timer = self.root.after(int(float(self.settings["spin"]) * 1000), self.spin_tick)

    def spin_tick(self):
        if self.mode != "spin":
            return
        self.angle = (self.angle + 22.5) % 360
        self.spin_steps += 1
        if self.spin_steps >= 16 * 3:  # 3 full turns with no press: give up
            self.hide_arrow()
            self.mode = "scan"
            if self.hiding_on():
                self.hide()
            else:
                self.show()
                self.stop_scan()  # Hide Off: back on screen, waiting
            return
        self.show_arrow()
        self.motion_timer = self.root.after(int(float(self.settings["spin"]) * 1000), self.spin_tick)

    def typing_window_middle(self):
        """Middle of the window you're typing in, or None if there isn't a normal one."""
        hwnd = user32.GetForegroundWindow()
        if not hwnd or user32.IsIconic(wintypes.HWND(hwnd)):
            return None
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
        if pid.value == os.getpid():
            return None
        cls = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(wintypes.HWND(hwnd), cls, 64)
        if cls.value in ("Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd"):
            return None  # the desktop or taskbar
        l, t, r, b = window_box(hwnd)
        if r - l < 50 or b - t < 50:
            return None
        return (l + r) // 2, (t + b) // 2

    def start_scroll(self, direction):
        self.hide()
        self.cancel_motion()
        # scroll the window you're typing in: put the pointer in its middle while scrolling, then put it back
        self.scroll_home = None
        mid = self.typing_window_middle()
        if mid:
            self.scroll_home = cursor_pos()
            user32.SetCursorPos(*mid)
        self.mode, self.scroll_dir = "scroll", direction
        self.paint()
        self.scroll_tick()

    def scroll_tick(self):
        if self.mode != "scroll":
            return
        mouse_event(M_WHEEL, 120 * self.scroll_dir)
        secs = float(self.settings.get("scroll_speed", 0.8))  # "Scroll speed": seconds between steps
        self.motion_timer = self.root.after(int(secs * 1000), self.scroll_tick)

    def start_repeat(self, vk, mods):
        """Press an arrow key now, then again every 'Arrow speed' seconds until the switch is pressed."""
        self.hide()
        self.cancel_motion()
        self.mode, self.repeat_vk, self.repeat_mods = "repeat", vk, list(mods)
        self.repeat_tick()

    def repeat_tick(self):
        if self.mode != "repeat":
            return
        press_vk(self.repeat_vk, self.repeat_mods, True)  # arrows are extended keys
        secs = float(self.settings.get("arrow_speed", 0.4))
        self.motion_timer = self.root.after(int(secs * 1000), self.repeat_tick)

    def stop_motion(self):
        self.cancel_motion()
        if self.mode == "repeat":
            self.clear_mods()  # Shift/Ctrl/Alt were used for the whole run of arrows
        if self.mode == "move" and self.drag:
            mouse_event(M_LEFTUP)
        if self.mode == "scroll" and getattr(self, "scroll_home", None):
            user32.SetCursorPos(*self.scroll_home)  # pointer back where it was
            self.scroll_home = None
        self.hide_arrow()
        self.mode = "scan"
        self.after_key()  # hide, or with Hide Off come back and scan

    # ------------------------------------------------------------ switch polling
    def poll(self):
        while not self.tray_jobs.empty():  # taskbar icon menu clicks
            try:
                self.tray_jobs.get_nowait()()
            except Exception:
                pass
        if getattr(self, "closing", False):
            return
        down = joy_button_down(self.jid)
        if down is None:
            if time.time() - self.last_find > 3:
                self.jid = find_joystick()
                self.last_find = time.time()
            down = False
        down = down or bool(user32.GetAsyncKeyState(0x13) & 0x8000)  # Pause/Break = test switch
        if os.environ.get("SWITCH_KEYBOARD_TEST"):
            down = False  # a test copy ignores the switch, so it never acts beside the real keyboard
        now = time.time()
        if down and not self.was_down and now - self.last_press > 0.25:
            self.last_press = now
            try:
                self.press()
            except Exception:
                self.mode = "scan"
        self.was_down = down
        self.root.after(20, self.poll)

    def run(self):
        self.root.mainloop()


if __name__ == "__main__":
    page = "mouse"  # starts on the Mouse page; after that it opens on the last page used
    if "--page" in sys.argv:
        page = sys.argv[sys.argv.index("--page") + 1]
    SwitchKeyboard(start_page=page, start_visible=show_asked()).run()
