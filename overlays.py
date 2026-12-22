"""
Native Win32 Pixel-Retro Always-On-Top Overlays for GrindOS v1.3.0.

Zero blur, zero transparency, zero glass, zero extra Chromium overhead:
1. MiniHudWidget — Toggleable, draggable, RESIZABLE corner HUD with:
   - Proper IDC_ARROW / IDC_SIZENWSE cursors (fixes busy/loading cursor!)
   - Cute toggleable fidgeting pixel CAT mascot (ADHD-friendly cozy loop)
   - Multi-line wrapped BIG quote panel (speaker + full wrapped quote!)
   - Live Spotify track strip when playing
   - Chunky segmented XP & AFK bars
2. TrophyPopup   — Top-of-screen slide-in banner for Achievements & Level Ups.
"""

from __future__ import annotations

import ctypes
import queue
import threading
import time
from ctypes import wintypes
from typing import Any, Callable, Dict, Optional, Tuple

user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32
kernel32 = ctypes.windll.kernel32

WS_POPUP = 0x80000000
WS_EX_TOPMOST = 0x00000008
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000
WS_EX_TRANSPARENT = 0x00000020
WS_EX_LAYERED = 0x00080000
GWL_EXSTYLE = -20
LWA_ALPHA = 0x00000002
SWP_FRAMECHANGED = 0x0020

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
WM_MOUSEMOVE = 0x0200
WM_LBUTTONDBLCLK = 0x0203
WM_USER = 0x0400
WM_UPDATE_WIDGET = WM_USER + 31
WM_SHOW_POPUP = WM_USER + 32
WM_TOGGLE_VIS = WM_USER + 33

IDC_ARROW = 32512
IDC_SIZENWSE = 32642
HTCLIENT = 1

TRANSPARENT = 1
DT_LEFT = 0x00000000
DT_CENTER = 0x00000001
DT_RIGHT = 0x00000002
DT_VCENTER = 0x00000004
DT_WORDBREAK = 0x00000010
DT_SINGLELINE = 0x00000020
DT_END_ELLIPSIS = 0x00008000
FW_NORMAL = 400
FW_BOLD = 700
CLEARTYPE_QUALITY = 5

LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)


def rgb(hex_str: str) -> int:
    h = hex_str.lstrip("#")
    if len(h) != 6:
        return 0x00FFFFFF
    return int(h[0:2], 16) | (int(h[2:4], 16) << 8) | (int(h[4:6], 16) << 16)


# Punchy solid pastel & cartoon palettes matching ui/styles.css (ZERO transparency / blur!)
PALETTES: Dict[str, Dict[str, int]] = {
    "pastel_pop": {
        "bg": rgb("#fff5eb"), "bg2": rgb("#ffe8d6"), "header": rgb("#ffd6e0"),
        "border": rgb("#5c4033"), "border_dim": rgb("#c9a992"), "shadow": rgb("#8a6856"),
        "text": rgb("#3d2b24"), "muted": rgb("#7a5c50"), "accent": rgb("#ff5c8a"),
        "good": rgb("#2fbf8f"), "gold": rgb("#f4a226"), "danger": rgb("#e63946"),
        "chill": rgb("#9b72cf"), "spotify": rgb("#1db954"),
        "cat_fur": rgb("#ffc38b"), "cat_belly": rgb("#ffffff"), "cat_stripe": rgb("#d9822b"), "cat_pink": rgb("#ff85a2"),
    },
    "shinchan": {
        "bg": rgb("#fff8dc"), "bg2": rgb("#ffefb3"), "header": rgb("#ffd23f"),
        "border": rgb("#ef3e36"), "border_dim": rgb("#c97a3a"), "shadow": rgb("#7a2a24"),
        "text": rgb("#2b1e16"), "muted": rgb("#6e4b36"), "accent": rgb("#45b7e8"),
        "good": rgb("#3db85e"), "gold": rgb("#e69f00"), "danger": rgb("#ef3e36"),
        "chill": rgb("#9b72cf"), "spotify": rgb("#1db954"),
        "cat_fur": rgb("#ffffff"), "cat_belly": rgb("#f4f6fc"), "cat_stripe": rgb("#e0e6f2"), "cat_pink": rgb("#ff85a2"),
    },
    "doraemon": {
        "bg": rgb("#f0f9ff"), "bg2": rgb("#dbeafe"), "header": rgb("#00a0e9"),
        "border": rgb("#0077b6"), "border_dim": rgb("#7dd3fc"), "shadow": rgb("#023e8a"),
        "text": rgb("#0f2a43"), "muted": rgb("#3b6485"), "accent": rgb("#e60033"),
        "good": rgb("#16a34a"), "gold": rgb("#f59e0b"), "danger": rgb("#e60033"),
        "chill": rgb("#8b5cf6"), "spotify": rgb("#1db954"),
        "cat_fur": rgb("#00a0e9"), "cat_belly": rgb("#ffffff"), "cat_stripe": rgb("#0077b6"), "cat_pink": rgb("#ff6b8b"),
    },
    "lofi_berry": {
        "bg": rgb("#2a1e38"), "bg2": rgb("#1d1429"), "header": rgb("#3d2c52"),
        "border": rgb("#ff9ebb"), "border_dim": rgb("#654980"), "shadow": rgb("#100918"),
        "text": rgb("#fff0f6"), "muted": rgb("#cfb7e6"), "accent": rgb("#ff9ebb"),
        "good": rgb("#8ce99a"), "gold": rgb("#ffe08a"), "danger": rgb("#ff6b81"),
        "chill": rgb("#c084fc"), "spotify": rgb("#1ed760"),
        "cat_fur": rgb("#ffc38b"), "cat_belly": rgb("#fff5eb"), "cat_stripe": rgb("#d9822b"), "cat_pink": rgb("#ff9ebb"),
    },
    "pokemon_gb": {
        "bg": rgb("#eef4d4"), "bg2": rgb("#dde8b5"), "header": rgb("#e53935"),
        "border": rgb("#2f4024"), "border_dim": rgb("#88a164"), "shadow": rgb("#1d2916"),
        "text": rgb("#1d2b16"), "muted": rgb("#4d6636"), "accent": rgb("#e53935"),
        "good": rgb("#43a047"), "gold": rgb("#d99b00"), "danger": rgb("#c62828"),
        "chill": rgb("#3b82f6"), "spotify": rgb("#2e7d32"),
        "cat_fur": rgb("#ffcc80"), "cat_belly": rgb("#fff8e1"), "cat_stripe": rgb("#ef6c00"), "cat_pink": rgb("#ff8a80"),
    },
    "arcade_16": {
        "bg": rgb("#182240"), "bg2": rgb("#0e1428"), "header": rgb("#263561"),
        "border": rgb("#00e5ff"), "border_dim": rgb("#3c528f"), "shadow": rgb("#050812"),
        "text": rgb("#ffffff"), "muted": rgb("#b3c2eb"), "accent": rgb("#00e5ff"),
        "good": rgb("#38f274"), "gold": rgb("#ffd43b"), "danger": rgb("#ff4757"),
        "chill": rgb("#c084fc"), "spotify": rgb("#1ed760"),
        "cat_fur": rgb("#ffbe6b"), "cat_belly": rgb("#fff3de"), "cat_stripe": rgb("#d9822b"), "cat_pink": rgb("#ff8fb1"),
    },
    "midnight_matcha": {
        "bg": rgb("#141c18"), "bg2": rgb("#0e1411"), "header": rgb("#223029"),
        "border": rgb("#95d5b2"), "border_dim": rgb("#40594c"), "shadow": rgb("#070a08"),
        "text": rgb("#f7ede2"), "muted": rgb("#b7cfb9"), "accent": rgb("#95d5b2"),
        "good": rgb("#b7e4c7"), "gold": rgb("#f6bd60"), "danger": rgb("#f28482"),
        "chill": rgb("#c8b6ff"), "spotify": rgb("#74c69d"),
        "cat_fur": rgb("#ffbe6b"), "cat_belly": rgb("#f7ede2"), "cat_stripe": rgb("#d9822b"), "cat_pink": rgb("#f5cac3"),
    },
    "sakura_night": {
        "bg": rgb("#181426"), "bg2": rgb("#100d1a"), "header": rgb("#2c2242"),
        "border": rgb("#ffacc5"), "border_dim": rgb("#574378"), "shadow": rgb("#08060e"),
        "text": rgb("#fff0f5"), "muted": rgb("#d1bede"), "accent": rgb("#ffacc5"),
        "good": rgb("#72efdd"), "gold": rgb("#ffd6a5"), "danger": rgb("#ff758f"),
        "chill": rgb("#c8b6ff"), "spotify": rgb("#72efdd"),
        "cat_fur": rgb("#ffbe6b"), "cat_belly": rgb("#fff0f5"), "cat_stripe": rgb("#d9822b"), "cat_pink": rgb("#ffacc5"),
    },
    "taro_milk": {
        "bg": rgb("#1d1729"), "bg2": rgb("#130f1c"), "header": rgb("#322747"),
        "border": rgb("#c8b6ff"), "border_dim": rgb("#5d4b80"), "shadow": rgb("#0a070f"),
        "text": rgb("#fcf5ff"), "muted": rgb("#cec0e8"), "accent": rgb("#c8b6ff"),
        "good": rgb("#b8f2e6"), "gold": rgb("#ffe599"), "danger": rgb("#ff8fab"),
        "chill": rgb("#ffd6ff"), "spotify": rgb("#b8f2e6"),
        "cat_fur": rgb("#ffd6a5"), "cat_belly": rgb("#fff5eb"), "cat_stripe": rgb("#d9822b"), "cat_pink": rgb("#ffadd2"),
    },
    "peach_noir": {
        "bg": rgb("#1f1716"), "bg2": rgb("#140f0e"), "header": rgb("#362624"),
        "border": rgb("#ffb5a7"), "border_dim": rgb("#6b4f4b"), "shadow": rgb("#0a0706"),
        "text": rgb("#fff3ed"), "muted": rgb("#d9bbb5"), "accent": rgb("#ffb5a7"),
        "good": rgb("#a8dadc"), "gold": rgb("#f4d35e"), "danger": rgb("#f28482"),
        "chill": rgb("#cdb4db"), "spotify": rgb("#a8dadc"),
        "cat_fur": rgb("#ffc794"), "cat_belly": rgb("#fff5eb"), "cat_stripe": rgb("#d9822b"), "cat_pink": rgb("#ffb5a7"),
    },
    "tirtho_edition": {
        "bg": rgb("#0e0f1c"), "bg2": rgb("#080912"), "header": rgb("#1b1d36"),
        "border": rgb("#ff4d6d"), "border_dim": rgb("#463963"), "shadow": rgb("#04040a"),
        "text": rgb("#ffffff"), "muted": rgb("#b6b8db"), "accent": rgb("#00e5ff"),
        "good": rgb("#38f274"), "gold": rgb("#ffd43b"), "danger": rgb("#ff4d6d"),
        "chill": rgb("#c77dff"), "spotify": rgb("#1ed760"),
        "cat_fur": rgb("#ffc794"), "cat_belly": rgb("#fff5eb"), "cat_stripe": rgb("#d9822b"), "cat_pink": rgb("#ff85a2"),
    },
    "souryo_edition": {
        "bg": rgb("#0f1b17"), "bg2": rgb("#08100d"), "header": rgb("#193028"),
        "border": rgb("#38f29e"), "border_dim": rgb("#356150"), "shadow": rgb("#040806"),
        "text": rgb("#f2fff7"), "muted": rgb("#a7dbc0"), "accent": rgb("#38f29e"),
        "good": rgb("#a3e635"), "gold": rgb("#fef08a"), "danger": rgb("#fb7185"),
        "chill": rgb("#67e8f9"), "spotify": rgb("#38f29e"),
        "cat_fur": rgb("#ffc794"), "cat_belly": rgb("#fff5eb"), "cat_stripe": rgb("#d9822b"), "cat_pink": rgb("#ff9ebb"),
    },
    "shounak_edition": {
        "bg": rgb("#1a120b"), "bg2": rgb("#100b06"), "header": rgb("#2e2014"),
        "border": rgb("#ff8c42"), "border_dim": rgb("#6e4c30"), "shadow": rgb("#080503"),
        "text": rgb("#fff1e6"), "muted": rgb("#d9b99e"), "accent": rgb("#ff8c42"),
        "good": rgb("#a8dadc"), "gold": rgb("#ffd166"), "danger": rgb("#ef476f"),
        "chill": rgb("#cdb4db"), "spotify": rgb("#ffd166"),
        "cat_fur": rgb("#ffc794"), "cat_belly": rgb("#fff5eb"), "cat_stripe": rgb("#d9822b"), "cat_pink": rgb("#ff9ebb"),
    },
    "kuromi_night": {
        "bg": rgb("#16111f"), "bg2": rgb("#0d0914"), "header": rgb("#281e38"),
        "border": rgb("#e0aaff"), "border_dim": rgb("#5b4078"), "shadow": rgb("#06030a"),
        "text": rgb("#ffffff"), "muted": rgb("#dfc7f5"), "accent": rgb("#ff85c0"),
        "good": rgb("#b8f2e6"), "gold": rgb("#ffe066"), "danger": rgb("#ff5c8a"),
        "chill": rgb("#e0aaff"), "spotify": rgb("#b8f2e6"),
        "cat_fur": rgb("#fafbff"), "cat_belly": rgb("#ffffff"), "cat_stripe": rgb("#e0aaff"), "cat_pink": rgb("#ff85c0"),
    },
}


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


# 64-bit safe prototypes using c_void_p for struct pointers (zero cross-module collisions!)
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
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetWindowLongW.restype = wintypes.LONG
user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.LONG]
user32.SetWindowLongW.restype = wintypes.LONG
user32.SetLayeredWindowAttributes.argtypes = [wintypes.HWND, wintypes.COLORREF, wintypes.BYTE, wintypes.DWORD]
user32.SetLayeredWindowAttributes.restype = wintypes.BOOL
user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT]
user32.InvalidateRect.argtypes = [wintypes.HWND, ctypes.c_void_p, wintypes.BOOL]
user32.BeginPaint.argtypes = [wintypes.HWND, ctypes.c_void_p]
user32.BeginPaint.restype = wintypes.HDC
user32.EndPaint.argtypes = [wintypes.HWND, ctypes.c_void_p]
user32.FillRect.argtypes = [wintypes.HDC, ctypes.c_void_p, wintypes.HBRUSH]
user32.DrawTextW.argtypes = [wintypes.HDC, wintypes.LPCWSTR, ctypes.c_int, ctypes.c_void_p, wintypes.UINT]
user32.SetTimer.argtypes = [wintypes.HWND, ctypes.c_size_t, wintypes.UINT, ctypes.c_void_p]
user32.KillTimer.argtypes = [wintypes.HWND, ctypes.c_size_t]
user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.DestroyWindow.argtypes = [wintypes.HWND]
user32.GetCursorPos.argtypes = [ctypes.c_void_p]
user32.SetCapture.argtypes = [wintypes.HWND]
user32.ReleaseCapture.restype = wintypes.BOOL
user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.c_void_p]
user32.LoadCursorW.argtypes = [wintypes.HINSTANCE, ctypes.c_void_p]
user32.LoadCursorW.restype = wintypes.HANDLE
user32.SetCursor.argtypes = [wintypes.HANDLE]
user32.SetCursor.restype = wintypes.HANDLE
user32.ScreenToClient.argtypes = [wintypes.HWND, ctypes.c_void_p]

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
gdi32.SetBkMode.argtypes = [wintypes.HDC, ctypes.c_int]
gdi32.SetTextColor.argtypes = [wintypes.HDC, wintypes.COLORREF]
gdi32.CreateFontW.argtypes = [
    ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
    wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD,
    wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, wintypes.LPCWSTR,
]
gdi32.CreateFontW.restype = wintypes.HFONT
kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
kernel32.GetModuleHandleW.restype = wintypes.HMODULE


def _fill(hdc, x: int, y: int, w: int, h: int, color: int):
    if w <= 0 or h <= 0:
        return
    r = RECT(int(x), int(y), int(x + w), int(y + h))
    br = gdi32.CreateSolidBrush(color)
    user32.FillRect(hdc, ctypes.byref(r), br)
    gdi32.DeleteObject(br)


def _rect_border(hdc, x: int, y: int, w: int, h: int, t: int, color: int):
    _fill(hdc, x, y, w, t, color)
    _fill(hdc, x, y + h - t, w, t, color)
    _fill(hdc, x, y, t, h, color)
    _fill(hdc, x + w - t, y, t, h, color)


def _text(hdc, text: str, x: int, y: int, w: int, h: int, color: int, flags: int = DT_LEFT | DT_VCENTER | DT_SINGLELINE | DT_END_ELLIPSIS):
    if w <= 0 or h <= 0:
        return
    r = RECT(int(x), int(y), int(x + w), int(y + h))
    gdi32.SetTextColor(hdc, color)
    user32.DrawTextW(hdc, str(text), -1, ctypes.byref(r), flags)


def _segmented_bar(hdc, x: int, y: int, w: int, h: int, ratio: float, fill_col: int, empty_col: int, segments: int = 14):
    ratio = max(0.0, min(1.0, ratio))
    gap = 2
    seg_w = max(2, (w - gap * (segments - 1)) // segments)
    filled = int(round(ratio * segments))
    if ratio > 0 and filled == 0:
        filled = 1
    for i in range(segments):
        _fill(hdc, x + i * (seg_w + gap), y, seg_w, h, fill_col if i < filled else empty_col)


def _fmt_clock(sec: float) -> str:
    s = max(0, int(sec or 0))
    return f"{s // 3600:02d}:{(s % 3600) // 60:02d}:{s % 60:02d}"


def _make_font(size: int, bold: bool = True, face: str = "Consolas"):
    return gdi32.CreateFontW(
        -int(size), 0, 0, 0, FW_BOLD if bold else FW_NORMAL,
        0, 0, 0, 0, 0, 0, CLEARTYPE_QUALITY, 0, face,
    )


def _draw_pixel_cat(hdc, x: int, y: int, pal: dict, frame: int, mode: str, is_idle: bool, combo_mult: float):
    """Cute fidgeting 16x16 pixel cat drawn at 3px per cell (48x48)."""
    p = 3
    fur = pal["cat_fur"]
    belly = pal["cat_belly"]
    stripe = pal["cat_stripe"]
    pink = pal["cat_pink"]
    dark = pal["shadow"]

    def px(gx: int, gy: int, gw: int = 1, gh: int = 1, col: int = fur):
        _fill(hdc, x + gx * p, y + gy * p, gw * p, gh * p, col)

    # Cozy frame box behind cat
    _fill(hdc, x, y, 18 * p, 17 * p, pal["bg2"])
    _rect_border(hdc, x, y, 18 * p, 17 * p, 2, pal["gold"] if combo_mult >= 1.5 else pal["border_dim"])

    # Gentle bob / ear twitch / tail swish / paw fidget
    fast = combo_mult >= 1.5 and mode == "work" and not is_idle
    bob = 1 if (frame % (2 if fast else 4)) == 1 and not is_idle else 0
    tail_dir = -1 if (frame % 4) < 2 else 1
    ear_twitch = 1 if (frame % 7) == 0 and not is_idle else 0
    blink = (frame % 9) == 0

    ox, oy = 1, 1 + bob

    # Tail (swishing!)
    tx = ox + 12
    px(tx, oy + 11, 2, 1, fur)
    px(tx + (1 if tail_dir > 0 else 0), oy + 10, 2, 1, fur)
    px(tx + (2 if tail_dir > 0 else 1), oy + 8, 1, 2, stripe)
    px(tx + (2 if tail_dir > 0 else 1), oy + 7, 1, 1, fur)

    # Ears
    px(ox + 2, oy + 1 + ear_twitch, 2, 3, fur)
    px(ox + 3, oy + 2 + ear_twitch, 1, 1, pink)
    px(ox + 9, oy + 1, 2, 3, fur)
    px(ox + 9, oy + 2, 1, 1, pink)

    # Head + stripes
    px(ox + 2, oy + 3, 9, 5, fur)
    px(ox + 5, oy + 3, 1, 2, stripe)
    px(ox + 7, oy + 3, 1, 2, stripe)
    # Cheeks
    px(ox + 1, oy + 5, 1, 2, fur)
    px(ox + 11, oy + 5, 1, 2, fur)

    # Eyes based on state
    if mode == "chill":
        # Tiny cool sunglasses
        px(ox + 3, oy + 4, 3, 2, dark)
        px(ox + 7, oy + 4, 3, 2, dark)
        px(ox + 6, oy + 4, 1, 1, pal["accent"])
        px(ox + 4, oy + 4, 1, 1, pal["text"])
    elif is_idle or blink:
        px(ox + 3, oy + 5, 2, 1, dark)
        px(ox + 8, oy + 5, 2, 1, dark)
    elif fast:
        # Happy bouncing ^^ eyes
        px(ox + 3, oy + 5, 1, 1, dark); px(ox + 4, oy + 4, 1, 1, dark); px(ox + 5, oy + 5, 1, 1, dark)
        px(ox + 7, oy + 5, 1, 1, dark); px(ox + 8, oy + 4, 1, 1, dark); px(ox + 9, oy + 5, 1, 1, dark)
    else:
        px(ox + 4, oy + 5, 1, 1, dark)
        px(ox + 8, oy + 5, 1, 1, dark)

    # Tiny pink nose + blush
    px(ox + 6, oy + 6, 1, 1, pink)
    px(ox + 3, oy + 6, 1, 1, pink)
    px(ox + 9, oy + 6, 1, 1, pink)

    # Body + cream belly
    px(ox + 3, oy + 8, 7, 5, fur)
    px(ox + 5, oy + 9, 3, 3, belly)
    # Fidgeting tapping paws!
    paw_l = 1 if (frame % 2) == 0 and not is_idle else 0
    paw_r = 1 if (frame % 2) == 1 and not is_idle else 0
    px(ox + 3, oy + 12 + paw_l, 2, 1, belly)
    px(ox + 8, oy + 12 + paw_r, 2, 1, belly)

    # Sleepy Z when AFK
    if is_idle and (frame % 2 == 0):
        px(ox + 12, oy + 1, 2, 1, pal["danger"])
        px(ox + 12, oy + 2, 1, 1, pal["danger"])
        px(ox + 12, oy + 3, 2, 1, pal["danger"])


class MiniHudWidget:
    """Draggable, RESIZABLE solid-retro always-on-top HUD widget with fidgeting pixel cat."""

    MIN_W, MIN_H = 300, 156
    MAX_W, MAX_H = 720, 460
    GRIP_SZ = 18
    CAT_TIMER_ID = 42

    def __init__(
        self,
        initial_pos: Optional[Tuple[int, int]] = None,
        initial_size: Tuple[int, int] = (390, 212),
        on_close: Optional[Callable[[], None]] = None,
        on_open_main: Optional[Callable[[], None]] = None,
        on_moved: Optional[Callable[[int, int], None]] = None,
        on_resized: Optional[Callable[[int, int], None]] = None,
    ):
        self.on_close = on_close
        self.on_open_main = on_open_main
        self.on_moved = on_moved
        self.on_resized = on_resized
        self._initial_pos = initial_pos
        self._w = max(self.MIN_W, min(self.MAX_W, int(initial_size[0])))
        self._h = max(self.MIN_H, min(self.MAX_H, int(initial_size[1])))

        self._lock = threading.RLock()
        self._state: Dict[str, Any] = {
            "theme": "arcade_16",
            "mode": "work",
            "app_name": "SCANNING...",
            "category": "neutral",
            "productive_sec": 0,
            "idle_seconds": 0.0,
            "idle_limit": 10,
            "is_idle": False,
            "level": 1,
            "xp_progress": 0.0,
            "combo_mult": 1.0,
            "monitor_label": "MON 1",
            "show_quote": True,
            "show_cat": True,
            "show_spotify": True,
            "quote": "Lock in on Monitor 1.",
            "quote_speaker": "COACH",
            "spotify_playing": False,
            "spotify_display": "",
        }
        self._last_render_key: Any = None
        self._cat_frame = 0
        self._visible = False
        self._hwnd: Optional[int] = None
        self._thread: Optional[threading.Thread] = None
        self._ready = threading.Event()
        self._wndproc_ref = None
        self._drag_mode: Optional[str] = None  # 'move' | 'resize' | None
        self._drag_start_cursor = (0, 0)
        self._drag_start_rect = (0, 0, 0, 0)
        self._cursor_arrow = None
        self._cursor_resize = None
        self._click_through = False

    def set_click_through(self, enabled: bool):
        self._click_through = bool(enabled)
        if not self._hwnd:
            return
        try:
            ex = user32.GetWindowLongW(self._hwnd, GWL_EXSTYLE)
            if self._click_through:
                ex |= (WS_EX_TRANSPARENT | WS_EX_LAYERED)
                user32.SetWindowLongW(self._hwnd, GWL_EXSTYLE, ex)
                user32.SetLayeredWindowAttributes(self._hwnd, 0, 232, LWA_ALPHA)
            else:
                ex &= ~WS_EX_TRANSPARENT
                user32.SetWindowLongW(self._hwnd, GWL_EXSTYLE, ex)
                user32.SetLayeredWindowAttributes(self._hwnd, 0, 255, LWA_ALPHA)
            user32.SetWindowPos(self._hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_FRAMECHANGED)
        except Exception:
            pass
        self._last_render_key = None
        user32.InvalidateRect(self._hwnd, None, False)

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._run, daemon=True, name="GrindMiniHud")
        self._thread.start()
        self._ready.wait(timeout=2.0)

    def stop(self):
        if self._hwnd:
            user32.PostMessageW(self._hwnd, WM_CLOSE, 0, 0)

    def set_visible(self, visible: bool):
        self._visible = bool(visible)
        self._last_render_key = None
        if self._hwnd:
            user32.PostMessageW(self._hwnd, WM_TOGGLE_VIS, 1 if visible else 0, 0)

    def is_visible(self) -> bool:
        return self._visible

    def update(self, payload: Dict[str, Any]):
        with self._lock:
            self._state.update(payload)
            st = self._state
            render_key = (
                st.get("theme"), st.get("mode"), st.get("app_name"), st.get("category"),
                int(st.get("productive_sec", 0)), int(st.get("wasted_sec", 0)),
                bool(st.get("is_idle")), bool(self._click_through),
                int(st.get("level", 1)), round(float(st.get("combo_mult", 1.0)), 2),
                st.get("monitor_label"),
                int(st.get("pomo_completed", 0)), st.get("pomo_phase", "work"),
                bool(st.get("pomo_running", True)),
                int(st.get("pomo_remaining_sec", 0)), int(st.get("pomo_total_sec", 1)),
                bool(st.get("show_quote", True)), int(st.get("quote_scale", 100)),
                bool(st.get("show_cat", True)), bool(st.get("show_spotify", True)),
                st.get("quote"), st.get("quote_speaker"),
                bool(st.get("spotify_playing")), st.get("spotify_display"),
                self._w, self._h,
            )
            if render_key == self._last_render_key:
                return
            self._last_render_key = render_key
        if self._hwnd and self._visible:
            user32.PostMessageW(self._hwnd, WM_UPDATE_WIDGET, 0, 0)

    def _in_resize_grip(self, lx: int, ly: int) -> bool:
        return lx >= (self._w - self.GRIP_SZ) and ly >= (self._h - self.GRIP_SZ)

    def _paint(self, hwnd):
        W, H = self._w, self._h
        ps = PAINTSTRUCT()
        hdc = user32.BeginPaint(hwnd, ctypes.byref(ps))
        mem = gdi32.CreateCompatibleDC(hdc)
        bmp = gdi32.CreateCompatibleBitmap(hdc, W, H)
        old_bmp = gdi32.SelectObject(mem, bmp)

        with self._lock:
            st = dict(self._state)

        pal = PALETTES.get(st.get("theme", "arcade_16"), PALETTES["arcade_16"])
        mode = st.get("mode", "work")
        is_idle = bool(st.get("is_idle"))
        cat = st.get("category", "neutral")
        is_waste_view = bool(is_idle or mode in ("private", "blacklist", "unproductive") or cat == "unproductive")
        show_cat = bool(st.get("show_cat", True))
        show_quote = bool(st.get("show_quote", True))
        show_sp = bool(st.get("show_spotify", True)) and bool(st.get("spotify_playing")) and bool(st.get("spotify_display"))

        try:
            dpi_scale = max(1.0, min(2.0, float(user32.GetDpiForSystem()) / 96.0))
        except Exception:
            dpi_scale = 1.0

        iw, ih = W - 4, H - 4
        _fill(mem, 0, 0, W, H, pal["shadow"])
        _fill(mem, 0, 0, iw, ih, pal["bg"])

        border_col = pal["danger"] if is_waste_view else (pal["chill"] if mode == "chill" else pal["border"])
        _rect_border(mem, 0, 0, iw, ih, 3, border_col)
        _rect_border(mem, 3, 3, iw - 6, ih - 6, 1, pal["border_dim"])
        # Bold left accent rail signals FOCUS vs WASTE at a glance!
        _fill(mem, 0, 0, 5, ih, border_col)

        # Clean header bar
        _fill(mem, 5, 4, iw - 9, 28, pal["header"])
        _fill(mem, 5, 32, iw - 9, 2, pal["shadow"])

        q_scale = max(60, min(220, int(st.get("quote_scale", 100)))) / 100.0
        q_px = max(11, min(44, int(round((20 if W < 460 else 23) * q_scale))))

        f_sm = _make_font(12, True)
        f_xs = _make_font(10, True)
        f_md = _make_font(14, True)
        f_lg = _make_font(26, True)
        f_q = _make_font(q_px, True)

        gdi32.SetBkMode(mem, TRANSPARENT)
        old_font = gdi32.SelectObject(mem, f_sm)

        if mode == "chill":
            led_col, status_txt = pal["chill"], "CHILL"
        elif mode == "private":
            led_col, status_txt = pal["danger"], "PRIVATE"
        elif mode == "blacklist":
            led_col, status_txt = pal["danger"], "BLOCKED"
        elif is_idle:
            led_col, status_txt = pal["danger"], "AFK!"
        elif cat == "unproductive":
            led_col, status_txt = pal["danger"], "WASTE!"
        else:
            led_col, status_txt = pal["good"], "FOCUS"

        # Solid status pill badge
        pill_w = 66 if len(status_txt) > 5 else 54
        _fill(mem, 10, 8, pill_w, 20, led_col)
        _text(mem, status_txt, 10, 8, pill_w, 20, pal["bg"] if mode != "chill" else pal["text"], DT_CENTER | DT_VCENTER | DT_SINGLELINE)

        _text(mem, f"LV.{st.get('level', 1):02d}", 10 + pill_w + 8, 4, 52, 28, pal["gold"])
        mult = float(st.get("combo_mult", 1.0))
        _text(mem, f"{mult:.1f}x", 10 + pill_w + 62, 4, 44, 28, pal["gold"] if mult >= 1.5 else pal["accent"])
        ct_tag = " [CT]" if self._click_through else ""
        _text(mem, f"{st.get('monitor_label', 'MON 1')}{ct_tag}", 10 + pill_w + 106, 4, max(40, iw - (10 + pill_w + 138)), 28, pal["muted"], DT_RIGHT | DT_VCENTER | DT_SINGLELINE)

        # Close X square
        _fill(mem, iw - 26, 8, 19, 19, pal["bg2"])
        _rect_border(mem, iw - 26, 8, 19, 19, 1, pal["border_dim"])
        _text(mem, "X", iw - 26, 8, 19, 19, pal["text"], DT_CENTER | DT_VCENTER | DT_SINGLELINE)

        # Main Hero Row (ADAPTIVE: FOCUS/POMODORO vs UNPRODUCTIVE/WASTE TRACKER!)
        cat_w = 60 if show_cat else 0
        body_y = 39
        content_w = iw - 22 - cat_w

        if show_cat:
            _draw_pixel_cat(mem, iw - 64, body_y + 4, pal, self._cat_frame, "work" if not is_waste_view else "chill", is_idle, mult)

        gdi32.SelectObject(mem, f_xs)
        sub_lbl = "UNPRODUCTIVE / WASTED TODAY" if is_waste_view else "PRODUCTIVE FOCUS TODAY"
        sub_col = pal["danger"] if is_waste_view else pal["muted"]
        _text(mem, sub_lbl, 12, body_y, max(120, content_w - 110), 14, sub_col)

        pomo_done = int(st.get("pomo_completed", 0))
        _text(mem, f"POMO DONE: {pomo_done}", 12, body_y, content_w, 14, pal["gold"], DT_RIGHT | DT_VCENTER | DT_SINGLELINE)

        # Big Crisp Hero Clock (switches to LIVE WASTED TIME in waste/incognito/blacklist mode!)
        hero_sec = st.get("wasted_sec", 0) if is_waste_view else st.get("productive_sec", 0)
        gdi32.SelectObject(mem, f_lg)
        _text(mem, _fmt_clock(hero_sec), 11, body_y + 13, 170, 32, pal["danger"] if is_waste_view else pal["text"])

        # App chip right beside clock when wide enough
        if content_w > 220:
            gdi32.SelectObject(mem, f_md)
            app_txt = (
                "PRIVATE TAB" if mode == "private"
                else "BLOCKED APP" if mode == "blacklist"
                else "CHILL MODE" if mode == "chill"
                else "IDLE / AFK" if is_idle
                else str(st.get("app_name", "DESKTOP")).upper()
            )
            _text(mem, f"> {app_txt}", 174, body_y + 19, max(40, content_w - 162), 22, pal["danger"] if is_waste_view else pal["good"], DT_RIGHT | DT_VCENTER | DT_SINGLELINE | DT_END_ELLIPSIS)

        # Bottom Progress Strip:
        #   - Waste Mode: Red Waste Ratio Bar ("WASTE 24%")
        #   - Focus Mode: Pomodoro Countdown Bar ("POMO 24:15" / "BRK 04:30")
        bar_y = body_y + 51
        gdi32.SelectObject(mem, f_sm)
        if is_waste_view:
            prod_s = float(st.get("productive_sec", 0))
            waste_s = float(st.get("wasted_sec", 0))
            w_ratio = waste_s / max(1.0, prod_s + waste_s)
            _text(mem, f"WASTE {int(w_ratio * 100)}%", 12, bar_y - 2, 102, 18, pal["danger"])
            _segmented_bar(mem, 114, bar_y + 2, max(40, iw - 128), 10, w_ratio, pal["danger"], pal["bg2"], 16)
        else:
            pomo_phase = str(st.get("pomo_phase", "work"))
            pomo_rem = max(0, int(st.get("pomo_remaining_sec", 0)))
            pomo_tot = max(1, int(st.get("pomo_total_sec", 3000)))
            pomo_pct = max(0.0, min(1.0, 1.0 - (pomo_rem / float(pomo_tot))))
            pomo_col = pal["good"] if pomo_phase == "break" else pal["accent"]
            pm, ps_sec = divmod(pomo_rem, 60)
            p_lbl = f"{'BRK' if pomo_phase == 'break' else 'POMO'} {pm:02d}:{ps_sec:02d}"
            _text(mem, p_lbl, 12, bar_y - 2, 102, 18, pomo_col)
            _segmented_bar(mem, 114, bar_y + 2, max(40, iw - 128), 10, pomo_pct, pomo_col, pal["bg2"], 16)

        cur_y = bar_y + 21

        # Optional Spotify Now-Playing strip
        if show_sp and cur_y + 24 < ih - 12:
            _fill(mem, 8, cur_y, iw - 16, 23, pal["bg2"])
            _rect_border(mem, 8, cur_y, iw - 16, 23, 1, pal["spotify"])
            _text(mem, f"♪ {st.get('spotify_display', '')}", 15, cur_y, iw - 30, 23, pal["spotify"])
            cur_y += 28

        # Optional LARGE Scalable Multi-Line Quote Box (fills remaining height!)
        if show_quote and cur_y + 34 < ih - 4:
            q_h = ih - cur_y - 7
            _fill(mem, 8, cur_y, iw - 16, q_h, pal["bg2"])
            _rect_border(mem, 8, cur_y, iw - 16, q_h, 2, pal["border_dim"])
            _fill(mem, 8, cur_y, 5, q_h, pal["gold"])
            speaker = str(st.get("quote_speaker", "COACH")).upper()
            gdi32.SelectObject(mem, f_xs)
            _text(mem, f"[{speaker}]", 18, cur_y + 5, iw - 38, 15, pal["gold"])
            gdi32.SelectObject(mem, f_q)
            _text(
                mem,
                str(st.get("quote", "")),
                18, cur_y + 21, iw - 36, max(20, q_h - 26),
                pal["text"],
                DT_LEFT | DT_WORDBREAK | DT_END_ELLIPSIS,
            )

        # Diagonal pixel resize grip in bottom-right corner
        gx, gy = iw - 14, ih - 14
        for i in range(3):
            d = i * 4
            _fill(mem, gx + d + 2, gy + 10, 2, 2, pal["accent"])
            _fill(mem, gx + 10, gy + d + 2, 2, 2, pal["accent"])
        _fill(mem, gx + 6, gy + 6, 2, 2, pal["accent"])

        gdi32.BitBlt(hdc, 0, 0, W, H, mem, 0, 0, 0x00CC0020)
        gdi32.SelectObject(mem, old_font)
        for f in (f_sm, f_xs, f_md, f_lg, f_q):
            gdi32.DeleteObject(f)
        gdi32.SelectObject(mem, old_bmp)
        gdi32.DeleteObject(bmp)
        gdi32.DeleteDC(mem)
        user32.EndPaint(hwnd, ctypes.byref(ps))

    def _run(self):
        hinst = kernel32.GetModuleHandleW(None)
        cls_name = "GrindOSMiniHudClass"
        self._cursor_arrow = user32.LoadCursorW(None, ctypes.c_void_p(IDC_ARROW))
        self._cursor_resize = user32.LoadCursorW(None, ctypes.c_void_p(IDC_SIZENWSE))

        def wndproc(hwnd, msg, wparam, lparam):
            if msg == WM_ERASEBKGND:
                return 1
            if msg == WM_SETCURSOR:
                if (lparam & 0xFFFF) == HTCLIENT:
                    pt = POINT()
                    user32.GetCursorPos(ctypes.byref(pt))
                    user32.ScreenToClient(hwnd, ctypes.byref(pt))
                    cur = self._cursor_resize if self._in_resize_grip(pt.x, pt.y) else self._cursor_arrow
                    user32.SetCursor(cur)
                    return 1
            if msg == WM_PAINT:
                self._paint(hwnd)
                return 0
            if msg == WM_TIMER and wparam == self.CAT_TIMER_ID:
                if self._visible and self._state.get("show_cat", True):
                    self._cat_frame = (self._cat_frame + 1) % 3600
                    user32.InvalidateRect(hwnd, None, False)
                return 0
            if msg == WM_UPDATE_WIDGET:
                user32.InvalidateRect(hwnd, None, False)
                return 0
            if msg == WM_TOGGLE_VIS:
                if wparam:
                    user32.ShowWindow(hwnd, SW_SHOWNOACTIVATE)
                    user32.SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, self._w, self._h, SWP_NOMOVE | SWP_NOACTIVATE | SWP_SHOWWINDOW)
                    user32.SetTimer(hwnd, self.CAT_TIMER_ID, 260, None)
                    user32.InvalidateRect(hwnd, None, False)
                else:
                    user32.KillTimer(hwnd, self.CAT_TIMER_ID)
                    user32.ShowWindow(hwnd, SW_HIDE)
                return 0
            if msg == WM_LBUTTONDOWN:
                lx = ctypes.c_short(lparam & 0xFFFF).value
                ly = ctypes.c_short((lparam >> 16) & 0xFFFF).value
                iw = self._w - 4
                # Close X button
                if (iw - 26) <= lx <= iw and 4 <= ly <= 28:
                    self._visible = False
                    user32.KillTimer(hwnd, self.CAT_TIMER_ID)
                    user32.ShowWindow(hwnd, SW_HIDE)
                    if self.on_close:
                        self.on_close()
                    return 0
                pt = POINT()
                user32.GetCursorPos(ctypes.byref(pt))
                rc = RECT()
                user32.GetWindowRect(hwnd, ctypes.byref(rc))
                self._drag_start_cursor = (pt.x, pt.y)
                self._drag_start_rect = (rc.left, rc.top, rc.right - rc.left, rc.bottom - rc.top)
                self._drag_mode = "resize" if self._in_resize_grip(lx, ly) else "move"
                user32.SetCapture(hwnd)
                return 0
            if msg == WM_MOUSEMOVE and self._drag_mode:
                pt = POINT()
                user32.GetCursorPos(ctypes.byref(pt))
                dx = pt.x - self._drag_start_cursor[0]
                dy = pt.y - self._drag_start_cursor[1]
                sx, sy, sw, sh = self._drag_start_rect
                if self._drag_mode == "move":
                    user32.SetWindowPos(hwnd, HWND_TOPMOST, sx + dx, sy + dy, self._w, self._h, SWP_NOSIZE | SWP_NOACTIVATE)
                else:
                    nw = max(self.MIN_W, min(self.MAX_W, sw + dx))
                    nh = max(self.MIN_H, min(self.MAX_H, sh + dy))
                    if nw != self._w or nh != self._h:
                        self._w, self._h = int(nw), int(nh)
                        user32.SetWindowPos(hwnd, HWND_TOPMOST, sx, sy, self._w, self._h, SWP_NOMOVE | SWP_NOACTIVATE)
                        user32.InvalidateRect(hwnd, None, False)
                return 0
            if msg == WM_LBUTTONUP and self._drag_mode:
                dm = self._drag_mode
                self._drag_mode = None
                user32.ReleaseCapture()
                rc = RECT()
                user32.GetWindowRect(hwnd, ctypes.byref(rc))
                if dm == "move" and self.on_moved:
                    self.on_moved(int(rc.left), int(rc.top))
                elif dm == "resize" and self.on_resized:
                    self.on_resized(int(self._w), int(self._h))
                return 0
            if msg == WM_LBUTTONDBLCLK:
                if self.on_open_main:
                    self.on_open_main()
                return 0
            if msg == WM_CLOSE:
                user32.KillTimer(hwnd, self.CAT_TIMER_ID)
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
        wc.hCursor = self._cursor_arrow
        wc.lpszClassName = cls_name
        user32.RegisterClassW(ctypes.byref(wc))

        if self._initial_pos:
            sx, sy = self._initial_pos
        else:
            screen_w = user32.GetSystemMetrics(0)
            sx, sy = max(20, screen_w - self._w - 24), 24

        hwnd = user32.CreateWindowExW(
            WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE,
            cls_name,
            "GrindOS HUD",
            WS_POPUP,
            int(sx), int(sy), self._w, self._h,
            None, None, hinst, None,
        )
        self._hwnd = int(hwnd) if hwnd else None
        self._ready.set()
        if not self._hwnd:
            return

        if self._visible:
            user32.ShowWindow(hwnd, SW_SHOWNOACTIVATE)
            user32.SetTimer(hwnd, self.CAT_TIMER_ID, 260, None)

        msg = MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))


class TrophyPopup:
    """Xbox / Steam-style solid retro banner sliding down at top-center of Monitor 1."""

    W = 440
    H = 84
    TIMER_ID = 77

    def __init__(self):
        self._hwnd: Optional[int] = None
        self._thread: Optional[threading.Thread] = None
        self._ready = threading.Event()
        self._queue: "queue.Queue[Dict[str, Any]]" = queue.Queue()
        self._current: Optional[Dict[str, Any]] = None
        self._anim_phase = "idle"
        self._anim_start = 0.0
        self._theme = "arcade_16"
        self._position = "top_center"
        self._wndproc_ref = None
        self._target_x = 0
        self._target_y = 18
        self._off_y = -self.H
        self._cur_w = self.W
        self._cur_h = self.H
        self._cur_hold = 4.0

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._run, daemon=True, name="GrindTrophyPopup")
        self._thread.start()
        self._ready.wait(timeout=2.0)

    def stop(self):
        if self._hwnd:
            user32.PostMessageW(self._hwnd, WM_CLOSE, 0, 0)

    def set_theme(self, theme: str):
        self._theme = theme

    def set_position(self, pos: str):
        if pos in ("top_center", "top_right", "bottom_right"):
            self._position = pos

    def show(self, kicker: str, title: str, subtitle: str = "", kind: str = "achievement", theme: str = "", size: str = "full"):
        if theme:
            self._theme = theme
        compact = (size == "compact") or (kind in ("combo", "boost", "bonus", "powerup", "info", "pet"))
        self._queue.put({
            "kicker": kicker, "title": title, "subtitle": subtitle,
            "kind": kind, "theme": self._theme, "compact": bool(compact),
            "w": 310 if compact else self.W,
            "h": 54 if compact else self.H,
            "hold": 2.4 if compact else 4.2,
        })
        if self._hwnd:
            user32.PostMessageW(self._hwnd, WM_SHOW_POPUP, 0, 0)

    def _begin_next(self, hwnd):
        if self._current is not None:
            return
        try:
            item = self._queue.get_nowait()
        except queue.Empty:
            return
        self._current = item
        self._cur_w = int(item.get("w", self.W))
        self._cur_h = int(item.get("h", self.H))
        self._cur_hold = float(item.get("hold", 4.0))
        self._anim_phase = "in"
        self._anim_start = time.monotonic()

        sw = user32.GetSystemMetrics(0)
        sh = user32.GetSystemMetrics(1)
        pos = self._position
        if pos == "top_right":
            self._target_x = max(12, sw - self._cur_w - 20)
            self._target_y = 18
            self._off_y = -self._cur_h
        elif pos == "bottom_right":
            self._target_x = max(12, sw - self._cur_w - 20)
            self._target_y = max(18, sh - self._cur_h - 56)
            self._off_y = sh + 10
        else:
            self._target_x = max(12, (sw - self._cur_w) // 2)
            self._target_y = 18
            self._off_y = -self._cur_h

        user32.SetWindowPos(hwnd, HWND_TOPMOST, self._target_x, self._off_y, self._cur_w, self._cur_h, SWP_NOACTIVATE | SWP_SHOWWINDOW)
        user32.ShowWindow(hwnd, SW_SHOWNOACTIVATE)
        user32.InvalidateRect(hwnd, None, False)
        user32.SetTimer(hwnd, self.TIMER_ID, 16, None)

    def _paint(self, hwnd):
        if not self._current:
            return
        item = self._current
        CW = int(item.get("w", self.W))
        CH = int(item.get("h", self.H))
        compact = bool(item.get("compact", False))
        ps = PAINTSTRUCT()
        hdc = user32.BeginPaint(hwnd, ctypes.byref(ps))
        mem = gdi32.CreateCompatibleDC(hdc)
        bmp = gdi32.CreateCompatibleBitmap(hdc, CW, CH)
        old_bmp = gdi32.SelectObject(mem, bmp)

        pal = PALETTES.get(item.get("theme", self._theme), PALETTES["arcade_16"])
        kind = item.get("kind", "achievement")
        accent = (
            pal["gold"] if kind in ("achievement", "level_up", "pomodoro", "bonus")
            else pal["danger"] if kind in ("idle", "penalty", "blacklist")
            else pal["accent"] if kind in ("combo", "boost", "powerup")
            else pal["chill"] if kind == "private"
            else pal["good"]
        )

        iw, ih = CW - 4, CH - 4
        _fill(mem, 0, 0, CW, CH, pal["shadow"])
        _fill(mem, 0, 0, iw, ih, pal["bg"])
        _rect_border(mem, 0, 0, iw, ih, 3 if not compact else 2, accent)

        glyph = (
            "▲" if kind == "level_up"
            else "⚡" if kind in ("combo", "boost", "powerup")
            else "!" if kind in ("idle", "penalty", "blacklist")
            else "●" if kind == "private"
            else "★"
        )
        gdi32.SetBkMode(mem, TRANSPARENT)

        if compact:
            _fill(mem, 6, 6, 36, ih - 12, pal["header"])
            _rect_border(mem, 6, 6, 36, ih - 12, 2, accent)
            f_icon = _make_font(18, True, "Segoe UI Symbol")
            f_kick = _make_font(10, True)
            f_title = _make_font(14, True)
            old_font = gdi32.SelectObject(mem, f_icon)
            _text(mem, glyph, 6, 6, 36, ih - 12, accent, DT_CENTER | DT_VCENTER | DT_SINGLELINE)
            gdi32.SelectObject(mem, f_kick)
            _text(mem, item["kicker"].upper(), 50, 7, iw - 58, 14, accent)
            gdi32.SelectObject(mem, f_title)
            _text(mem, item["title"], 50, 22, iw - 58, 22, pal["text"])
            fonts = (f_icon, f_kick, f_title)
        else:
            _fill(mem, 10, 10, 58, ih - 20, pal["header"])
            _rect_border(mem, 10, 10, 58, ih - 20, 2, accent)
            f_icon = _make_font(28, True, "Segoe UI Symbol")
            f_kick = _make_font(12, True)
            f_title = _make_font(19, True)
            f_sub = _make_font(12, False)
            old_font = gdi32.SelectObject(mem, f_icon)
            _text(mem, glyph, 10, 10, 58, ih - 20, accent, DT_CENTER | DT_VCENTER | DT_SINGLELINE)
            gdi32.SelectObject(mem, f_kick)
            _text(mem, item["kicker"].upper(), 80, 11, iw - 92, 18, accent)
            gdi32.SelectObject(mem, f_title)
            _text(mem, item["title"], 80, 30, iw - 92, 24, pal["text"])
            gdi32.SelectObject(mem, f_sub)
            _text(mem, item.get("subtitle", ""), 80, 54, iw - 92, 18, pal["muted"])
            fonts = (f_icon, f_kick, f_title, f_sub)

        gdi32.BitBlt(hdc, 0, 0, CW, CH, mem, 0, 0, 0x00CC0020)
        gdi32.SelectObject(mem, old_font)
        for f in fonts:
            gdi32.DeleteObject(f)
        gdi32.SelectObject(mem, old_bmp)
        gdi32.DeleteObject(bmp)
        gdi32.DeleteDC(mem)
        user32.EndPaint(hwnd, ctypes.byref(ps))

    def _run(self):
        hinst = kernel32.GetModuleHandleW(None)
        cls_name = "GrindOSTrophyPopupClass"
        arrow = user32.LoadCursorW(None, ctypes.c_void_p(IDC_ARROW))

        def wndproc(hwnd, msg, wparam, lparam):
            if msg == WM_ERASEBKGND:
                return 1
            if msg == WM_SETCURSOR:
                user32.SetCursor(arrow)
                return 1
            if msg == WM_PAINT:
                self._paint(hwnd)
                return 0
            if msg == WM_SHOW_POPUP:
                self._begin_next(hwnd)
                return 0
            if msg == WM_LBUTTONDOWN:
                if self._current:
                    self._anim_phase = "out"
                    self._anim_start = time.monotonic()
                return 0
            if msg == WM_TIMER and wparam == self.TIMER_ID:
                now = time.monotonic()
                elapsed = now - self._anim_start
                if self._anim_phase == "in":
                    t = min(1.0, elapsed / 0.22)
                    ease = 1.0 - (1.0 - t) ** 3
                    y = int(self._off_y + (self._target_y - self._off_y) * ease)
                    user32.SetWindowPos(hwnd, HWND_TOPMOST, self._target_x, y, self._cur_w, self._cur_h, SWP_NOSIZE | SWP_NOACTIVATE)
                    if t >= 1.0:
                        self._anim_phase = "hold"
                        self._anim_start = now
                elif self._anim_phase == "hold":
                    if elapsed >= self._cur_hold:
                        self._anim_phase = "out"
                        self._anim_start = now
                elif self._anim_phase == "out":
                    t = min(1.0, elapsed / 0.20)
                    y = int(self._target_y + (self._off_y - self._target_y) * (t * t))
                    user32.SetWindowPos(hwnd, HWND_TOPMOST, self._target_x, y, self._cur_w, self._cur_h, SWP_NOSIZE | SWP_NOACTIVATE)
                    if t >= 1.0:
                        user32.KillTimer(hwnd, self.TIMER_ID)
                        user32.ShowWindow(hwnd, SW_HIDE)
                        self._current = None
                        self._anim_phase = "idle"
                        self._begin_next(hwnd)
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
        wc.lpfnWndProc = self._wndproc_ref
        wc.hInstance = hinst
        wc.hCursor = arrow
        wc.lpszClassName = cls_name
        user32.RegisterClassW(ctypes.byref(wc))

        hwnd = user32.CreateWindowExW(
            WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE,
            cls_name,
            "GrindOS Trophy",
            WS_POPUP,
            0, -self.H, self.W, self.H,
            None, None, hinst, None,
        )
        self._hwnd = int(hwnd) if hwnd else None
        self._ready.set()
        if not self._hwnd:
            return

        msg = MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))
