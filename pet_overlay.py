"""
Separate Roaming Interactive Desktop Pet Overlay for GrindOS v1.4.0.

Crisp 1-bit chroma-key transparency (WS_EX_LAYERED + LWA_COLORKEY magenta #ff00ff):
- NO ugly window rectangle, NO blur, NO glass — just the cute pixel pet,
  clothes, toys, hearts & treats floating directly over your desktop!
- Species:
    * 'cat'   — Mochi, fluffy peach-cream pixel cat with sparkly eyes
    * 'shiro' — Shiro (Shinchan's iconic fluffy white cloud dog!)
- Talking-Tom-style interactions:
    * Single-click      -> PET / CUDDLE (hearts, happy squish, +happiness)
    * Double-click      -> FEED SNACK (pixel treat + chomp, +happiness)
    * Mouse wheel scroll-> BELLY RUB (happy wiggle + sparkles, +happiness)
    * Drag              -> Pick up & place anywhere on any monitor
- Plays around with equipped shop toys & roams smoothly across your screen!
"""

from __future__ import annotations

import ctypes
import math
import random
import threading
import time
from ctypes import wintypes
from typing import Any, Callable, Dict, List, Optional

user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32
kernel32 = ctypes.windll.kernel32

WS_POPUP = 0x80000000
WS_EX_TOPMOST = 0x00000008
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000
WS_EX_LAYERED = 0x00080000
LWA_COLORKEY = 0x00000001

SW_HIDE = 0
SW_SHOWNOACTIVATE = 4
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOACTIVATE = 0x0010
SWP_SHOWWINDOW = 0x0040
HWND_TOPMOST = -1

WM_DESTROY = 0x0002
WM_CLOSE = 0x0010
WM_PAINT = 0x000F
WM_ERASEBKGND = 0x0014
WM_SETCURSOR = 0x0020
WM_TIMER = 0x0113
WM_LBUTTONDOWN = 0x0201
WM_LBUTTONUP = 0x0202
WM_LBUTTONDBLCLK = 0x0203
WM_MOUSEMOVE = 0x0200
WM_MOUSEWHEEL = 0x020A
WM_USER = 0x0400
WM_PET_UPDATE = WM_USER + 51
WM_PET_VIS = WM_USER + 52

IDC_HAND = 32649
IDC_ARROW = 32512

LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)


def rgb(hex_str: str) -> int:
    h = hex_str.lstrip("#")
    return int(h[0:2], 16) | (int(h[2:4], 16) << 8) | (int(h[4:6], 16) << 16)


CHROMA = rgb("#ff00ff")  # Magic transparent key (never used in sprite art!)

# Shared crisp pixel colors
OUT = rgb("#2b1e2e")       # Warm plum-ink outline (way cuter than pure harsh black!)
WHITE = rgb("#ffffff")
CREAM = rgb("#fff8ec")
FUR_MAIN = rgb("#ffc38b")  # Soft pastel ginger-peach
FUR_SHAD = rgb("#e89a65")
FUR_STRIPE = rgb("#cc7447")
PINK = rgb("#ff85a2")
PINK_SOFT = rgb("#ffb8c9")
GOLD = rgb("#ffd43b")
GOLD_DK = rgb("#e6a800")
RED = rgb("#ef3e36")
BLUE = rgb("#45b7e8")
MINT = rgb("#52d1a0")
LAV = rgb("#b388eb")
DARK = rgb("#2b2d42")
GREY = rgb("#b0b7c3")
GREY_DK = rgb("#7d8594")
COOKIE = rgb("#c9884a")
COOKIE_DK = rgb("#6e4320")
SHIRO_WHITE = rgb("#fafaff")
SHIRO_SHAD = rgb("#d9e2f2")


class RECT(ctypes.Structure):
    _fields_ = [("left", wintypes.LONG), ("top", wintypes.LONG), ("right", wintypes.LONG), ("bottom", wintypes.LONG)]


class POINT(ctypes.Structure):
    _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]


class PAINTSTRUCT(ctypes.Structure):
    _fields_ = [
        ("hdc", wintypes.HDC), ("fErase", wintypes.BOOL), ("rcPaint", RECT),
        ("fRestore", wintypes.BOOL), ("fIncUpdate", wintypes.BOOL), ("rgbReserved", wintypes.BYTE * 32),
    ]


class WNDCLASSW(ctypes.Structure):
    _fields_ = [
        ("style", wintypes.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int), ("hInstance", wintypes.HINSTANCE), ("hIcon", wintypes.HICON),
        ("hCursor", wintypes.HANDLE), ("hbrBackground", wintypes.HBRUSH),
        ("lpszMenuName", wintypes.LPCWSTR), ("lpszClassName", wintypes.LPCWSTR),
    ]


class MSG(ctypes.Structure):
    _fields_ = [
        ("hwnd", wintypes.HWND), ("message", wintypes.UINT), ("wParam", wintypes.WPARAM),
        ("lParam", wintypes.LPARAM), ("time", wintypes.DWORD), ("pt", POINT),
    ]


# 64-bit safe prototypes using c_void_p for struct pointers (zero collisions!)
user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.DefWindowProcW.restype = LRESULT
user32.RegisterClassW.argtypes = [ctypes.c_void_p]
user32.RegisterClassW.restype = wintypes.ATOM
user32.CreateWindowExW.argtypes = [
    wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
    ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
    wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, ctypes.c_void_p,
]
user32.CreateWindowExW.restype = wintypes.HWND
user32.SetLayeredWindowAttributes.argtypes = [wintypes.HWND, wintypes.COLORREF, wintypes.BYTE, wintypes.DWORD]
user32.SetLayeredWindowAttributes.restype = wintypes.BOOL
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT]
user32.InvalidateRect.argtypes = [wintypes.HWND, ctypes.c_void_p, wintypes.BOOL]
user32.BeginPaint.argtypes = [wintypes.HWND, ctypes.c_void_p]
user32.BeginPaint.restype = wintypes.HDC
user32.EndPaint.argtypes = [wintypes.HWND, ctypes.c_void_p]
user32.FillRect.argtypes = [wintypes.HDC, ctypes.c_void_p, wintypes.HBRUSH]
user32.SetTimer.argtypes = [wintypes.HWND, ctypes.c_size_t, wintypes.UINT, ctypes.c_void_p]
user32.KillTimer.argtypes = [wintypes.HWND, ctypes.c_size_t]
user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.DestroyWindow.argtypes = [wintypes.HWND]
user32.GetCursorPos.argtypes = [ctypes.c_void_p]
user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.c_void_p]
user32.SetCapture.argtypes = [wintypes.HWND]
user32.ReleaseCapture.restype = wintypes.BOOL
user32.LoadCursorW.argtypes = [wintypes.HINSTANCE, ctypes.c_void_p]
user32.LoadCursorW.restype = wintypes.HANDLE
user32.SetCursor.argtypes = [wintypes.HANDLE]

gdi32.CreateSolidBrush.argtypes = [wintypes.COLORREF]
gdi32.CreateSolidBrush.restype = wintypes.HBRUSH
gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
gdi32.CreateCompatibleDC.restype = wintypes.HDC
gdi32.CreateCompatibleBitmap.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int]
gdi32.CreateCompatibleBitmap.restype = wintypes.HBITMAP
gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
gdi32.SelectObject.restype = wintypes.HGDIOBJ
gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
gdi32.DeleteDC.argtypes = [wintypes.HDC]
gdi32.BitBlt.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HDC, ctypes.c_int, ctypes.c_int, wintypes.DWORD]
kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
kernel32.GetModuleHandleW.restype = wintypes.HMODULE


def _fill(hdc, x: int, y: int, w: int, h: int, col: int):
    r = RECT(int(x), int(y), int(x + w), int(y + h))
    br = gdi32.CreateSolidBrush(col)
    user32.FillRect(hdc, ctypes.byref(r), br)
    gdi32.DeleteObject(br)


class PetOverlay:
    """Floating pixel-art interactive companion (Mochi Cat / Shiro Dog)."""

    CELL = 4
    W = 160
    H = 140
    TIMER_ID = 99

    def __init__(self, on_interact: Optional[Callable[[str], None]] = None):
        self.on_interact = on_interact
        self._lock = threading.RLock()
        self._state: Dict[str, Any] = {
            "species": "cat",       # 'cat' | 'shiro'
            "cloth": "",            # equipped accessory ID
            "toy": "",              # equipped toy ID
            "mode": "work",         # 'work' | 'chill'
            "is_idle": False,
            "combo_mult": 1.0,
        }
        self._visible = False
        self._hwnd: Optional[int] = None
        self._thread: Optional[threading.Thread] = None
        self._ready = threading.Event()
        self._wndproc_ref = None

        # Animation & roaming state
        self._frame = 0
        self._facing = 1  # 1 right, -1 left
        self._pos_x = 900.0
        self._pos_y = 820.0
        self._vx = 1.6
        self._roam_pause = 0
        self._action = "idle"  # 'idle' | 'pet' | 'snack' | 'rub'
        self._action_ticks = 0
        self._particles: List[Dict[str, Any]] = []
        self._dragging = False
        self._drag_off = (0, 0)
        self._drag_moved = False
        self._last_click_t = 0.0

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._run, daemon=True, name="GrindPetOverlay")
        self._thread.start()
        self._ready.wait(timeout=2.0)

    def stop(self):
        if self._hwnd:
            user32.PostMessageW(self._hwnd, WM_CLOSE, 0, 0)

    def set_visible(self, visible: bool):
        self._visible = bool(visible)
        if self._hwnd:
            user32.PostMessageW(self._hwnd, WM_PET_VIS, 1 if visible else 0, 0)

    def is_visible(self) -> bool:
        return self._visible

    def update(self, payload: Dict[str, Any]):
        with self._lock:
            self._state.update(payload)

    def _spawn_fx(self, kind: str, count: int = 5):
        for _ in range(count):
            self._particles.append({
                "kind": kind,
                "x": random.randint(46, 114),
                "y": random.randint(24, 58),
                "vx": random.uniform(-1.4, 1.4),
                "vy": random.uniform(-3.0, -1.2),
                "life": random.randint(10, 18),
            })

    def _trigger_action(self, action: str):
        self._action = action
        self._action_ticks = 14 if action != "snack" else 18
        self._roam_pause = 26
        if action == "pet":
            self._spawn_fx("heart", 5)
        elif action == "snack":
            self._spawn_fx("crumb", 7)
        elif action == "rub":
            self._spawn_fx("sparkle", 6)
        if self.on_interact:
            threading.Thread(target=self.on_interact, args=(action,), daemon=True).start()

    def _draw_px(self, hdc, ox: int, oy: int, gx: int, gy: int, gw: int, gh: int, col: int, flip: bool = False, span: int = 24):
        c = self.CELL
        if flip:
            gx = span - gx - gw
        _fill(hdc, ox + gx * c, oy + gy * c, gw * c, gh * c, col)

    def _draw_cat(self, hdc, ox: int, oy: int, flip: bool, st: dict):
        px = lambda gx, gy, gw, gh, col: self._draw_px(hdc, ox, oy, gx, gy, gw, gh, col, flip, 24)
        frame = self._frame
        act = self._action
        is_idle = bool(st.get("is_idle"))
        mode = st.get("mode", "work")
        fast = float(st.get("combo_mult", 1.0)) >= 1.5 and mode == "work" and not is_idle

        bob = 0 if is_idle else (1 if (act in ("pet", "rub") and frame % 2 == 0) else (1 if (frame % 6 == 3 and not fast) else 0))
        ear_tw = 1 if (frame % 11 == 0 and not is_idle) else 0
        tail_sw = -1 if (frame % 6) < 3 else 1
        blink = (frame % 14 == 0) or is_idle
        oy_b = oy + bob * 3

        # Swishing fluffy tail
        tx = 17
        self._draw_px(hdc, ox, oy_b, tx, 14, 4, 2, OUT, flip, 24)
        self._draw_px(hdc, ox, oy_b, tx, 14, 3, 2, FUR_MAIN, flip, 24)
        self._draw_px(hdc, ox, oy_b, tx + 2 + (1 if tail_sw > 0 else 0), 9, 3, 6, OUT, flip, 24)
        self._draw_px(hdc, ox, oy_b, tx + 3 + (1 if tail_sw > 0 else 0), 10, 2, 4, FUR_STRIPE, flip, 24)
        self._draw_px(hdc, ox, oy_b, tx + 3 + (1 if tail_sw > 0 else 0), 8, 2, 2, CREAM, flip, 24)

        # Ears (warm outlined pastel cat!)
        px(5, 3 + ear_tw, 4, 5, OUT); px(6, 4 + ear_tw, 2, 4, FUR_MAIN); px(6, 5 + ear_tw, 1, 2, PINK)
        px(13, 3, 4, 5, OUT); px(14, 4, 2, 4, FUR_MAIN); px(15, 5, 1, 2, PINK)

        # Round fluffy head outline + fill
        px(4, 6, 14, 9, OUT)
        px(3, 8, 16, 6, OUT)
        px(5, 7, 12, 7, FUR_MAIN)
        px(4, 8, 14, 5, FUR_MAIN)
        # Cute cheek fluff & tabby forehead stripes
        px(4, 11, 14, 3, CREAM)
        px(9, 7, 1, 2, FUR_STRIPE); px(11, 7, 1, 2, FUR_STRIPE); px(13, 7, 1, 2, FUR_STRIPE)
        px(4, 10, 2, 1, PINK_SOFT); px(16, 10, 2, 1, PINK_SOFT)  # blush!

        # Sparkly expressive eyes!
        if mode == "chill" or st.get("cloth") == "cool_shades":
            px(5, 9, 5, 3, DARK); px(12, 9, 5, 3, DARK)
            px(10, 10, 2, 1, DARK)
            px(6, 9, 1, 1, WHITE); px(13, 9, 1, 1, WHITE)
        elif act in ("pet", "rub"):
            # Ecstatic ^^ eyes
            px(6, 10, 1, 1, OUT); px(7, 9, 2, 1, OUT); px(9, 10, 1, 1, OUT)
            px(13, 10, 1, 1, OUT); px(14, 9, 2, 1, OUT); px(16, 10, 1, 1, OUT)
        elif blink:
            px(6, 10, 3, 1, OUT); px(13, 10, 3, 1, OUT)
        else:
            # Big shiny dark eyes with sparkling white eye-glint!
            px(6, 9, 3, 3, OUT); px(6, 9, 1, 1, WHITE); px(8, 11, 1, 1, PINK_SOFT)
            px(13, 9, 3, 3, OUT); px(13, 9, 1, 1, WHITE); px(15, 11, 1, 1, PINK_SOFT)

        # Cute nose & mouth
        px(10, 11, 2, 1, PINK)
        if act == "snack":
            px(10, 12, 2, 2, PINK)  # open chomp mouth!
        else:
            px(9, 12, 1, 1, OUT); px(12, 12, 1, 1, OUT)

        # Plump cozy body
        px(5, 14, 12, 7, OUT)
        px(6, 14, 10, 6, FUR_MAIN)
        px(8, 15, 6, 5, CREAM)
        # Cute tapping paws
        pl = 1 if (frame % 4 == 0 and not is_idle and self._roam_pause == 0) else 0
        pr = 1 if (frame % 4 == 2 and not is_idle and self._roam_pause == 0) else 0
        px(6, 20 - pl, 3, 2, OUT); px(7, 20 - pl, 2, 1, WHITE)
        px(13, 20 - pr, 3, 2, OUT); px(13, 20 - pr, 2, 1, WHITE)

        self._draw_clothes(hdc, ox, oy_b, flip, st.get("cloth", ""))

    def _draw_shiro(self, hdc, ox: int, oy: int, flip: bool, st: dict):
        """Shiro — Shinchan's iconic fluffy round cloud-white dog!"""
        px = lambda gx, gy, gw, gh, col: self._draw_px(hdc, ox, oy, gx, gy, gw, gh, col, flip, 24)
        frame = self._frame
        act = self._action
        is_idle = bool(st.get("is_idle"))
        mode = st.get("mode", "work")

        bob = 0 if is_idle else (1 if (act in ("pet", "rub") and frame % 2 == 0) else (1 if frame % 5 == 2 else 0))
        oy_b = oy + bob * 3
        tail_w = 1 if (frame % 4 < 2) else 0
        blink = (frame % 15 == 0) or is_idle

        # Cotton puff wagging tail
        self._draw_px(hdc, ox, oy_b, 18, 12 - tail_w, 4, 4, OUT, flip, 24)
        self._draw_px(hdc, ox, oy_b, 19, 13 - tail_w, 2, 2, SHIRO_WHITE, flip, 24)

        # Fluffy cloud ears (floppy rounded sides!)
        px(2, 9, 4, 5, OUT); px(3, 10, 2, 3, SHIRO_WHITE)
        px(16, 9, 4, 5, OUT); px(17, 10, 2, 3, SHIRO_WHITE)

        # Big fluffy marshmallow head!
        px(5, 5, 12, 10, OUT)
        px(4, 7, 14, 7, OUT)
        px(6, 6, 10, 8, SHIRO_WHITE)
        px(5, 7, 12, 6, SHIRO_WHITE)
        px(5, 12, 12, 2, SHIRO_SHAD)  # soft cloud shading
        px(5, 10, 2, 1, PINK_SOFT); px(15, 10, 2, 1, PINK_SOFT)

        # Eyes with white sparkle!
        if mode == "chill" or st.get("cloth") == "cool_shades":
            px(6, 9, 4, 3, DARK); px(12, 9, 4, 3, DARK)
            px(10, 10, 2, 1, DARK); px(7, 9, 1, 1, WHITE); px(13, 9, 1, 1, WHITE)
        elif act in ("pet", "rub"):
            px(7, 10, 1, 1, OUT); px(8, 9, 1, 1, OUT); px(9, 10, 1, 1, OUT)
            px(13, 10, 1, 1, OUT); px(14, 9, 1, 1, OUT); px(15, 10, 1, 1, OUT)
        elif blink:
            px(7, 10, 2, 1, OUT); px(13, 10, 2, 1, OUT)
        else:
            px(7, 9, 2, 2, OUT); px(7, 9, 1, 1, WHITE)
            px(13, 9, 2, 2, OUT); px(13, 9, 1, 1, WHITE)

        # Cute nose + happy pink tongue
        px(10, 11, 2, 1, OUT)
        if act in ("pet", "rub", "snack") or (frame % 8 < 4 and not is_idle):
            px(10, 12, 2, 2, PINK)

        # Classic Shiro red collar + fluffy round body
        px(5, 14, 12, 7, OUT)
        px(6, 15, 10, 5, SHIRO_WHITE)
        px(7, 14, 8, 2, RED)  # Shiro's collar!
        px(10, 15, 2, 1, GOLD)

        # Little cloud legs
        pl = 1 if (frame % 4 == 0 and not is_idle and self._roam_pause == 0) else 0
        pr = 1 if (frame % 4 == 2 and not is_idle and self._roam_pause == 0) else 0
        px(6, 20 - pl, 3, 2, OUT); px(7, 20 - pl, 2, 1, SHIRO_WHITE)
        px(13, 20 - pr, 3, 2, OUT); px(13, 20 - pr, 2, 1, SHIRO_WHITE)

        self._draw_clothes(hdc, ox, oy_b, flip, st.get("cloth", ""))

    def _draw_clothes(self, hdc, ox: int, oy: int, flip: bool, cloth: str):
        if not cloth:
            return
        px = lambda gx, gy, gw, gh, col: self._draw_px(hdc, ox, oy, gx, gy, gw, gh, col, flip, 24)
        if cloth == "bell_collar":
            px(6, 14, 10, 2, RED)
            px(10, 15, 2, 2, GOLD); px(10, 15, 1, 1, WHITE)
        elif cloth == "strawberry_bow":
            px(5, 5, 2, 2, PINK); px(8, 5, 2, 2, PINK); px(7, 5, 1, 2, RED)
        elif cloth == "cozy_scarf":
            px(5, 14, 12, 2, RED)
            px(6, 14, 2, 2, CREAM); px(10, 14, 2, 2, CREAM); px(14, 14, 2, 2, CREAM)
            px(13, 16, 2, 3, RED)
        elif cloth == "wizard_hat":
            px(5, 6, 12, 2, LAV)
            px(7, 4, 8, 2, LAV)
            px(9, 2, 4, 2, LAV)
            px(10, 1, 2, 1, LAV)
            px(10, 4, 2, 2, GOLD)
        elif cloth == "action_mask":
            px(4, 8, 14, 4, MINT)
            px(6, 9, 3, 2, WHITE); px(13, 9, 3, 2, WHITE)
            px(7, 9, 1, 2, OUT); px(14, 9, 1, 2, OUT)
        elif cloth == "mini_crown":
            px(8, 3, 6, 3, OUT)
            px(8, 3, 1, 2, GOLD); px(10, 2, 2, 3, GOLD); px(13, 3, 1, 2, GOLD)
            px(9, 4, 4, 2, GOLD)
            px(10, 4, 1, 1, RED); px(12, 4, 1, 1, BLUE)
        elif cloth == "angel_halo":
            px(7, 1, 8, 2, GOLD)
            px(8, 1, 6, 1, WHITE)

    def _draw_toy(self, hdc, tx: int, ty: int, toy: str):
        if not toy:
            return
        hop = int(abs(math.sin(self._frame * 0.45)) * 5) if self._roam_pause == 0 else 0
        y = ty - hop
        c = 3
        def tp(gx, gy, gw, gh, col):
            _fill(hdc, tx + gx * c, y + gy * c, gw * c, gh * c, col)

        if toy == "wool_ball":
            tp(1, 0, 4, 6, OUT); tp(0, 1, 6, 4, OUT)
            tp(1, 1, 4, 4, PINK); tp(2, 1, 2, 1, PINK_SOFT)
            tp(1, 3, 4, 1, RED); tp(3, 1, 1, 4, RED)
            tp(6, 5, 3, 1, PINK)  # trailing yarn string
        elif toy == "windup_mouse":
            tp(1, 2, 5, 3, OUT); tp(2, 2, 3, 2, GREY)
            tp(1, 1, 2, 2, PINK); tp(5, 3, 3, 1, PINK_SOFT)
            tp(2, 2, 1, 1, OUT)
        elif toy == "fish_plush":
            tp(1, 1, 6, 4, OUT); tp(2, 2, 4, 2, BLUE)
            tp(7, 1, 2, 4, BLUE); tp(3, 2, 1, 1, WHITE)
        elif toy == "mini_bone":
            tp(0, 2, 8, 2, OUT); tp(1, 2, 6, 2, CREAM)
            tp(0, 1, 2, 4, CREAM); tp(6, 1, 2, 4, CREAM)
        elif toy == "star_ball":
            tp(2, 0, 2, 6, GOLD); tp(0, 2, 6, 2, GOLD); tp(2, 2, 2, 2, WHITE)

    def _draw_particles(self, hdc):
        for p in self._particles:
            x, y = int(p["x"]), int(p["y"])
            k = p["kind"]
            if k == "heart":
                _fill(hdc, x, y, 4, 4, PINK)
                _fill(hdc, x + 5, y, 4, 4, PINK)
                _fill(hdc, x + 1, y + 3, 7, 4, PINK)
                _fill(hdc, x + 3, y + 6, 3, 3, PINK)
            elif k == "crumb":
                _fill(hdc, x, y, 5, 5, COOKIE)
                _fill(hdc, x + 1, y + 1, 2, 2, COOKIE_DK)
            else:
                _fill(hdc, x + 2, y, 2, 6, GOLD)
                _fill(hdc, x, y + 2, 6, 2, GOLD)

    def _paint(self, hwnd):
        ps = PAINTSTRUCT()
        hdc = user32.BeginPaint(hwnd, ctypes.byref(ps))
        mem = gdi32.CreateCompatibleDC(hdc)
        bmp = gdi32.CreateCompatibleBitmap(hdc, self.W, self.H)
        old_bmp = gdi32.SelectObject(mem, bmp)

        # Fill chroma key (becomes 100% crisp transparent!)
        _fill(mem, 0, 0, self.W, self.H, CHROMA)

        with self._lock:
            st = dict(self._state)

        flip = self._facing < 0
        # Draw mascot centered
        if st.get("species") == "shiro":
            self._draw_shiro(mem, 30, 34, flip, st)
        else:
            self._draw_cat(mem, 30, 34, flip, st)

        # Draw equipped toy beside mascot
        toy = st.get("toy", "")
        if toy:
            tx = 122 if not flip else 10
            self._draw_toy(mem, tx, 102, toy)

        # Draw floating snack treat during double-click snack animation
        if self._action == "snack" and self._action_ticks > 6:
            sy = 68 - int((self._action_ticks - 6) * 2.5)
            sx = 70
            _fill(mem, sx, sy, 16, 16, OUT)
            _fill(mem, sx + 2, sy + 2, 12, 12, COOKIE)
            _fill(mem, sx + 4, sy + 5, 3, 3, COOKIE_DK)
            _fill(mem, sx + 9, sy + 8, 3, 3, COOKIE_DK)

        # Sleepy Z when AFK
        if st.get("is_idle") and (self._frame % 4 < 2):
            _fill(mem, 114, 24, 12, 3, RED)
            _fill(mem, 118, 27, 4, 3, RED)
            _fill(mem, 114, 30, 12, 3, RED)

        self._draw_particles(mem)

        gdi32.BitBlt(hdc, 0, 0, self.W, self.H, mem, 0, 0, 0x00CC0020)
        gdi32.SelectObject(mem, old_bmp)
        gdi32.DeleteObject(bmp)
        gdi32.DeleteDC(mem)
        user32.EndPaint(hwnd, ctypes.byref(ps))

    def _step(self, hwnd):
        self._frame = (self._frame + 1) % 36000
        if self._action_ticks > 0:
            self._action_ticks -= 1
            if self._action_ticks == 0:
                self._action = "idle"

        # Update particles
        for p in self._particles:
            p["x"] += p["vx"]
            p["y"] += p["vy"]
            p["vy"] += 0.25
            p["life"] -= 1
        self._particles = [p for p in self._particles if p["life"] > 0]

        # Gentle playful roaming when not dragging / idle / napping
        if not self._dragging and not self._state.get("is_idle") and self._state.get("mode") != "chill":
            if self._roam_pause > 0:
                self._roam_pause -= 1
            else:
                sw = user32.GetSystemMetrics(0)
                self._pos_x += self._vx
                if self._pos_x < 10:
                    self._pos_x = 10
                    self._vx = abs(self._vx)
                    self._facing = 1
                elif self._pos_x > max(40, sw - self.W - 10):
                    self._pos_x = float(max(40, sw - self.W - 10))
                    self._vx = -abs(self._vx)
                    self._facing = -1
                if random.random() < 0.014:
                    self._roam_pause = random.randint(25, 65)
                elif random.random() < 0.008:
                    self._vx = -self._vx
                    self._facing = 1 if self._vx > 0 else -1
                user32.SetWindowPos(hwnd, HWND_TOPMOST, int(self._pos_x), int(self._pos_y), self.W, self.H, SWP_NOSIZE | SWP_NOACTIVATE)

        user32.InvalidateRect(hwnd, None, False)

    def _run(self):
        hinst = kernel32.GetModuleHandleW(None)
        cls_name = "GrindOSPetOverlayClass"
        hand = user32.LoadCursorW(None, ctypes.c_void_p(IDC_HAND))

        def wndproc(hwnd, msg, wparam, lparam):
            if msg == WM_ERASEBKGND:
                return 1
            if msg == WM_SETCURSOR:
                user32.SetCursor(hand)
                return 1
            if msg == WM_PAINT:
                self._paint(hwnd)
                return 0
            if msg == WM_TIMER and wparam == self.TIMER_ID:
                if self._visible:
                    self._step(hwnd)
                return 0
            if msg == WM_PET_VIS:
                if wparam:
                    user32.ShowWindow(hwnd, SW_SHOWNOACTIVATE)
                    user32.SetWindowPos(hwnd, HWND_TOPMOST, int(self._pos_x), int(self._pos_y), self.W, self.H, SWP_NOACTIVATE | SWP_SHOWWINDOW)
                    user32.SetTimer(hwnd, self.TIMER_ID, 120, None)
                else:
                    user32.KillTimer(hwnd, self.TIMER_ID)
                    user32.ShowWindow(hwnd, SW_HIDE)
                return 0
            if msg == WM_LBUTTONDOWN:
                pt = POINT()
                user32.GetCursorPos(ctypes.byref(pt))
                rc = RECT()
                user32.GetWindowRect(hwnd, ctypes.byref(rc))
                self._drag_off = (pt.x - rc.left, pt.y - rc.top)
                self._dragging = True
                self._drag_moved = False
                user32.SetCapture(hwnd)
                return 0
            if msg == WM_MOUSEMOVE and self._dragging:
                pt = POINT()
                user32.GetCursorPos(ctypes.byref(pt))
                nx = pt.x - self._drag_off[0]
                ny = pt.y - self._drag_off[1]
                if abs(nx - self._pos_x) > 4 or abs(ny - self._pos_y) > 4:
                    self._drag_moved = True
                self._pos_x, self._pos_y = float(nx), float(ny)
                user32.SetWindowPos(hwnd, HWND_TOPMOST, nx, ny, self.W, self.H, SWP_NOSIZE | SWP_NOACTIVATE)
                return 0
            if msg == WM_LBUTTONUP and self._dragging:
                self._dragging = False
                user32.ReleaseCapture()
                if not self._drag_moved:
                    # Single-click = Pet / Cuddle!
                    self._trigger_action("pet")
                return 0
            if msg == WM_LBUTTONDBLCLK:
                # Double-click = Feed Snack!
                self._trigger_action("snack")
                return 0
            if msg == WM_MOUSEWHEEL:
                # Scroll = Belly Rub!
                self._trigger_action("rub")
                return 0
            if msg == WM_CLOSE:
                user32.KillTimer(hwnd, self.TIMER_ID)
                user32.DestroyWindow(hwnd)
                return 0
            if msg == WM_DESTROY:
                user32.PostQuitMessage(0)
                return 0
            return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

        self._wndproc_ref = WNDPROC(wndproc)
        wc = WNDCLASSW()
        wc.style = 0x0008  # CS_DBLCLKS
        wc.lpfnWndProc = self._wndproc_ref
        wc.hInstance = hinst
        wc.hCursor = hand
        wc.lpszClassName = cls_name
        user32.RegisterClassW(ctypes.byref(wc))

        sw = user32.GetSystemMetrics(0)
        sh = user32.GetSystemMetrics(1)
        self._pos_x = float(max(40, sw - 260))
        self._pos_y = float(max(80, sh - self.H - 64))

        hwnd = user32.CreateWindowExW(
            WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE | WS_EX_LAYERED,
            cls_name,
            "GrindOS Pet",
            WS_POPUP,
            int(self._pos_x), int(self._pos_y), self.W, self.H,
            None, None, hinst, None,
        )
        self._hwnd = int(hwnd) if hwnd else None
        if self._hwnd:
            user32.SetLayeredWindowAttributes(self._hwnd, CHROMA, 0, LWA_COLORKEY)
        self._ready.set()
        if not self._hwnd:
            return

        if self._visible:
            user32.ShowWindow(hwnd, SW_SHOWNOACTIVATE)
            user32.SetTimer(hwnd, self.TIMER_ID, 120, None)

        msg = MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))
