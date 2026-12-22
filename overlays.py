"""
Native Win32 Pixel-Retro Always-On-Top Overlays for GrindOS.

Zero blur, zero transparency, zero glass, zero extra Chromium overhead:
1. MiniHudWidget — Toggleable, draggable compact corner HUD over all apps.
2. TrophyPopup   — Top-of-screen slide-in popup banner for Achievements & Level Ups.

Both use WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE so they never
steal keyboard focus while editing in Premiere Pro, coding, or gaming.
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

# Window styles
WS_POPUP = 0x80000000
WS_EX_TOPMOST = 0x00000008
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000

SW_HIDE = 0
SW_SHOWNOACTIVATE = 4

SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOACTIVATE = 0x0010
SWP_SHOWWINDOW = 0x0040
HWND_TOPMOST = -1

# Messages
WM_DESTROY = 0x0002
WM_CLOSE = 0x0010
WM_PAINT = 0x000F
WM_ERASEBKGND = 0x0014
WM_TIMER = 0x0113
WM_LBUTTONDOWN = 0x0201
WM_LBUTTONUP = 0x0202
WM_MOUSEMOVE = 0x0200
WM_LBUTTONDBLCLK = 0x0203
WM_USER = 0x0400
WM_UPDATE_WIDGET = WM_USER + 31
WM_SHOW_POPUP = WM_USER + 32
WM_TOGGLE_VIS = WM_USER + 33

# GDI constants
TRANSPARENT = 1
DT_LEFT = 0x00000000
DT_CENTER = 0x00000001
DT_RIGHT = 0x00000002
DT_VCENTER = 0x00000004
DT_SINGLELINE = 0x00000020
DT_END_ELLIPSIS = 0x00008000
FW_NORMAL = 400
FW_BOLD = 700
CLEARTYPE_QUALITY = 5
NONANTIALIASED_QUALITY = 3
PS_SOLID = 0

LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)


def rgb(hex_str: str) -> int:
    """Convert '#rrggbb' to Win32 COLORREF (0x00BBGGRR)."""
    h = hex_str.lstrip("#")
    if len(h) != 6:
        return 0x00FFFFFF
    r = int(h[0:2], 16)
    g = int(h[2:4], 16)
    b = int(h[4:6], 16)
    return r | (g << 8) | (b << 16)


# Solid indexed retro palettes matching ui/styles.css (zero transparency!)
PALETTES: Dict[str, Dict[str, int]] = {
    "arcade_16": {
        "bg": rgb("#181d2b"),
        "bg2": rgb("#10141f"),
        "header": rgb("#232b42"),
        "border": rgb("#4cc9f0"),
        "border_dim": rgb("#323d5c"),
        "shadow": rgb("#06080d"),
        "text": rgb("#f4f6fc"),
        "muted": rgb("#9aa6c7"),
        "accent": rgb("#4cc9f0"),
        "good": rgb("#52e06b"),
        "gold": rgb("#f5c542"),
        "danger": rgb("#f24c5c"),
        "chill": rgb("#b68aff"),
    },
    "famicom": {
        "bg": rgb("#1f1b1a"),
        "bg2": rgb("#141110"),
        "header": rgb("#342825"),
        "border": rgb("#f0dec0"),
        "border_dim": rgb("#5e4d45"),
        "shadow": rgb("#090707"),
        "text": rgb("#fbf2e2"),
        "muted": rgb("#b8a389"),
        "accent": rgb("#68b5e8"),
        "good": rgb("#74d46c"),
        "gold": rgb("#f5bd42"),
        "danger": rgb("#e3473b"),
        "chill": rgb("#d49be8"),
    },
    "pico8": {
        "bg": rgb("#1d2b53"),
        "bg2": rgb("#111936"),
        "header": rgb("#293b6e"),
        "border": rgb("#fff1e8"),
        "border_dim": rgb("#5f574f"),
        "shadow": rgb("#000000"),
        "text": rgb("#fff1e8"),
        "muted": rgb("#c2c3c7"),
        "accent": rgb("#29adff"),
        "good": rgb("#00e436"),
        "gold": rgb("#ffec27"),
        "danger": rgb("#ff004d"),
        "chill": rgb("#ff77a8"),
    },
    "gameboy_dmg": {
        "bg": rgb("#2b3e24"),
        "bg2": rgb("#1b2916"),
        "header": rgb("#3a5230"),
        "border": rgb("#9bbc0f"),
        "border_dim": rgb("#547040"),
        "shadow": rgb("#0f170c"),
        "text": rgb("#e2f0bc"),
        "muted": rgb("#9fb86e"),
        "accent": rgb("#9bbc0f"),
        "good": rgb("#cadc9f"),
        "gold": rgb("#e6cf5c"),
        "danger": rgb("#e86f68"),
        "chill": rgb("#8bac0f"),
    },
    "amber_term": {
        "bg": rgb("#1c150c"),
        "bg2": rgb("#120d07"),
        "header": rgb("#2b2011"),
        "border": rgb("#ffb000"),
        "border_dim": rgb("#694918"),
        "shadow": rgb("#080502"),
        "text": rgb("#ffdfa0"),
        "muted": rgb("#b5893d"),
        "accent": rgb("#ffb000"),
        "good": rgb("#ffd24c"),
        "gold": rgb("#ffe885"),
        "danger": rgb("#ff5533"),
        "chill": rgb("#d98b32"),
    },
}


class RECT(ctypes.Structure):
    _fields_ = [("left", wintypes.LONG), ("top", wintypes.LONG), ("right", wintypes.LONG), ("bottom", wintypes.LONG)]


class POINT(ctypes.Structure):
    _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]


class PAINTSTRUCT(ctypes.Structure):
    _fields_ = [
        ("hdc", wintypes.HDC),
        ("fErase", wintypes.BOOL),
        ("rcPaint", RECT),
        ("fRestore", wintypes.BOOL),
        ("fIncUpdate", wintypes.BOOL),
        ("rgbReserved", wintypes.BYTE * 32),
    ]


class WNDCLASSW(ctypes.Structure):
    _fields_ = [
        ("style", wintypes.UINT),
        ("lpfnWndProc", WNDPROC),
        ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int),
        ("hInstance", wintypes.HINSTANCE),
        ("hIcon", wintypes.HICON),
        ("hCursor", wintypes.HANDLE),
        ("hbrBackground", wintypes.HBRUSH),
        ("lpszMenuName", wintypes.LPCWSTR),
        ("lpszClassName", wintypes.LPCWSTR),
    ]


class MSG(ctypes.Structure):
    _fields_ = [
        ("hwnd", wintypes.HWND),
        ("message", wintypes.UINT),
        ("wParam", wintypes.WPARAM),
        ("lParam", wintypes.LPARAM),
        ("time", wintypes.DWORD),
        ("pt", POINT),
    ]


# 64-bit safe prototypes
user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.DefWindowProcW.restype = LRESULT
user32.RegisterClassW.argtypes = [ctypes.POINTER(WNDCLASSW)]
user32.RegisterClassW.restype = wintypes.ATOM
user32.CreateWindowExW.argtypes = [
    wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
    ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
    wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, ctypes.c_void_p,
]
user32.CreateWindowExW.restype = wintypes.HWND
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT]
user32.InvalidateRect.argtypes = [wintypes.HWND, ctypes.POINTER(RECT), wintypes.BOOL]
user32.BeginPaint.argtypes = [wintypes.HWND, ctypes.POINTER(PAINTSTRUCT)]
user32.BeginPaint.restype = wintypes.HDC
user32.EndPaint.argtypes = [wintypes.HWND, ctypes.POINTER(PAINTSTRUCT)]
user32.FillRect.argtypes = [wintypes.HDC, ctypes.POINTER(RECT), wintypes.HBRUSH]
user32.DrawTextW.argtypes = [wintypes.HDC, wintypes.LPCWSTR, ctypes.c_int, ctypes.POINTER(RECT), wintypes.UINT]
user32.SetTimer.argtypes = [wintypes.HWND, ctypes.c_size_t, wintypes.UINT, ctypes.c_void_p]
user32.KillTimer.argtypes = [wintypes.HWND, ctypes.c_size_t]
user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.DestroyWindow.argtypes = [wintypes.HWND]
user32.GetCursorPos.argtypes = [ctypes.POINTER(POINT)]
user32.SetCapture.argtypes = [wintypes.HWND]
user32.ReleaseCapture.restype = wintypes.BOOL
user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(RECT)]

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
    r = RECT(x, y, x + w, y + h)
    br = gdi32.CreateSolidBrush(color)
    user32.FillRect(hdc, ctypes.byref(r), br)
    gdi32.DeleteObject(br)


def _rect_border(hdc, x: int, y: int, w: int, h: int, t: int, color: int):
    _fill(hdc, x, y, w, t, color)
    _fill(hdc, x, y + h - t, w, t, color)
    _fill(hdc, x, y, t, h, color)
    _fill(hdc, x + w - t, y, t, h, color)


def _text(hdc, text: str, x: int, y: int, w: int, h: int, color: int, flags: int = DT_LEFT | DT_VCENTER | DT_SINGLELINE | DT_END_ELLIPSIS):
    r = RECT(x, y, x + w, y + h)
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
        sx = x + i * (seg_w + gap)
        _fill(hdc, sx, y, seg_w, h, fill_col if i < filled else empty_col)


def _fmt_clock(sec: float) -> str:
    s = max(0, int(sec or 0))
    return f"{s // 3600:02d}:{(s % 3600) // 60:02d}:{s % 60:02d}"


def _make_font(size: int, bold: bool = True, face: str = "Consolas"):
    return gdi32.CreateFontW(
        -size, 0, 0, 0, FW_BOLD if bold else FW_NORMAL,
        0, 0, 0, 0, 0, 0, CLEARTYPE_QUALITY, 0, face,
    )


class MiniHudWidget:
    """Compact, draggable, solid-retro always-on-top HUD widget with optional quote bar."""

    W = 286
    H_COMPACT = 112
    H_WITH_QUOTE = 140

    def __init__(
        self,
        initial_pos: Optional[Tuple[int, int]] = None,
        on_close: Optional[Callable[[], None]] = None,
        on_open_main: Optional[Callable[[], None]] = None,
        on_moved: Optional[Callable[[int, int], None]] = None,
    ):
        self.on_close = on_close
        self.on_open_main = on_open_main
        self.on_moved = on_moved
        self._initial_pos = initial_pos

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
            "quote": "Lock in on Monitor 1.",
        }
        self._last_render_key: Any = None
        self._cur_h = self.H_WITH_QUOTE
        self._visible = False
        self._hwnd: Optional[int] = None
        self._thread: Optional[threading.Thread] = None
        self._ready = threading.Event()
        self._wndproc_ref = None
        self._dragging = False
        self._drag_offset = (0, 0)

    @property
    def H(self) -> int:
        return self._cur_h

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
            show_q = bool(st.get("show_quote", True))
            # Dirty-check so we skip redundant GDI repaints (saves CPU!)
            render_key = (
                st.get("theme"),
                st.get("mode"),
                st.get("app_name"),
                st.get("category"),
                int(st.get("productive_sec", 0)),
                int(st.get("idle_seconds", 0)),
                int(st.get("idle_limit", 10)),
                bool(st.get("is_idle")),
                int(st.get("level", 1)),
                round(float(st.get("xp_progress", 0.0)), 2),
                round(float(st.get("combo_mult", 1.0)), 2),
                st.get("monitor_label"),
                show_q,
                st.get("quote") if show_q else "",
            )
            if render_key == self._last_render_key:
                return
            self._last_render_key = render_key
            desired_h = self.H_WITH_QUOTE if show_q else self.H_COMPACT
            resized = desired_h != self._cur_h
            self._cur_h = desired_h
        if self._hwnd and self._visible:
            if resized:
                user32.SetWindowPos(self._hwnd, HWND_TOPMOST, 0, 0, self.W, self._cur_h, SWP_NOMOVE | SWP_NOACTIVATE)
            user32.PostMessageW(self._hwnd, WM_UPDATE_WIDGET, 0, 0)

    def _paint(self, hwnd):
        ps = PAINTSTRUCT()
        hdc = user32.BeginPaint(hwnd, ctypes.byref(ps))
        mem = gdi32.CreateCompatibleDC(hdc)
        bmp = gdi32.CreateCompatibleBitmap(hdc, self.W, self.H)
        old_bmp = gdi32.SelectObject(mem, bmp)

        with self._lock:
            st = dict(self._state)

        pal = PALETTES.get(st.get("theme", "arcade_16"), PALETTES["arcade_16"])
        mode = st.get("mode", "work")
        is_idle = bool(st.get("is_idle"))
        cat = st.get("category", "neutral")

        # Solid outer drop border & main fill (ZERO transparency / blur!)
        _fill(mem, 0, 0, self.W, self.H, pal["shadow"])
        _fill(mem, 0, 0, self.W - 3, self.H - 3, pal["bg"])
        inner_w, inner_h = self.W - 3, self.H - 3

        border_col = pal["danger"] if is_idle else (pal["chill"] if mode == "chill" else pal["border"])
        _rect_border(mem, 0, 0, inner_w, inner_h, 2, border_col)
        _rect_border(mem, 2, 2, inner_w - 4, inner_h - 4, 1, pal["border_dim"])

        # Top header bar (chunky console title strip)
        _fill(mem, 3, 3, inner_w - 6, 24, pal["header"])
        _fill(mem, 3, 27, inner_w - 6, 2, pal["shadow"])

        f_sm = _make_font(11, True)
        f_md = _make_font(13, True)
        f_lg = _make_font(19, True)
        old_font = gdi32.SelectObject(mem, f_sm)
        gdi32.SetBkMode(mem, TRANSPARENT)

        # Status LED + text
        if mode == "chill":
            led_col, status_txt = pal["chill"], "CHILL"
        elif is_idle:
            led_col, status_txt = pal["danger"], "AFK!"
        else:
            led_col, status_txt = pal["good"], "LOCK"

        _fill(mem, 9, 11, 8, 8, led_col)
        _text(mem, status_txt, 22, 4, 48, 22, led_col)
        _text(mem, f"LV.{st.get('level', 1):02d}", 74, 4, 52, 22, pal["gold"])
        mult = float(st.get("combo_mult", 1.0))
        mult_col = pal["gold"] if mult >= 1.5 else pal["accent"]
        _text(mem, f"{mult:.1f}x", 128, 4, 42, 22, mult_col)
        _text(mem, str(st.get("monitor_label", "MON 1")), 172, 4, 56, 22, pal["muted"], DT_RIGHT | DT_VCENTER | DT_SINGLELINE)

        # Close X square button
        _fill(mem, inner_w - 22, 6, 16, 16, pal["bg2"])
        _rect_border(mem, inner_w - 22, 6, 16, 16, 1, pal["border_dim"])
        _text(mem, "X", inner_w - 22, 6, 16, 16, pal["muted"], DT_CENTER | DT_VCENTER | DT_SINGLELINE)

        # Tracked App row
        gdi32.SelectObject(mem, f_md)
        app_txt = "CHILL MODE" if mode == "chill" else ("IDLE / AFK" if is_idle else str(st.get("app_name", "DESKTOP")).upper())
        app_col = pal["chill"] if mode == "chill" else (pal["danger"] if is_idle else (pal["good"] if cat == "productive" else (pal["danger"] if cat == "unproductive" else pal["text"])))
        _text(mem, f"> {app_txt}", 10, 33, inner_w - 20, 20, app_col)

        # Productive Timer + XP percent
        gdi32.SelectObject(mem, f_lg)
        _text(mem, _fmt_clock(st.get("productive_sec", 0)), 10, 52, 132, 26, pal["text"])

        gdi32.SelectObject(mem, f_sm)
        xp_pct = float(st.get("xp_progress", 0.0))
        _text(mem, f"XP {int(xp_pct * 100):02d}%", 150, 53, inner_w - 160, 12, pal["gold"], DT_RIGHT | DT_VCENTER | DT_SINGLELINE)
        _segmented_bar(mem, 146, 67, inner_w - 156, 8, xp_pct, pal["gold"], pal["bg2"], 10)

        # Bottom AFK / Idle Sensor bar
        idle_s = float(st.get("idle_seconds", 0.0))
        idle_lim = max(1.0, float(st.get("idle_limit", 10)))
        idle_ratio = 0.0 if mode == "chill" else min(1.0, idle_s / idle_lim)
        idle_col = pal["danger"] if (is_idle or idle_ratio >= 0.65) else (pal["gold"] if idle_ratio >= 0.4 else pal["good"])
        _text(mem, f"AFK {idle_s:.0f}/{int(idle_lim)}s", 10, 84, 86, 16, idle_col if is_idle else pal["muted"])
        _segmented_bar(mem, 94, 88, inner_w - 104, 8, idle_ratio, idle_col, pal["bg2"], 13)

        # Optional RPG motivational quote footer strip
        if st.get("show_quote", True):
            _fill(mem, 4, 107, inner_w - 8, 25, pal["bg2"])
            _fill(mem, 4, 107, inner_w - 8, 1, pal["border_dim"])
            q_col = pal["danger"] if is_idle else (pal["chill"] if mode == "chill" else pal["gold"])
            _text(mem, f"» {st.get('quote', '')}", 9, 109, inner_w - 18, 21, q_col)

        # Present frame
        gdi32.BitBlt(hdc, 0, 0, self.W, self.H, mem, 0, 0, 0x00CC0020)  # SRCCOPY
        gdi32.SelectObject(mem, old_font)
        gdi32.DeleteObject(f_sm)
        gdi32.DeleteObject(f_md)
        gdi32.DeleteObject(f_lg)
        gdi32.SelectObject(mem, old_bmp)
        gdi32.DeleteObject(bmp)
        gdi32.DeleteDC(mem)
        user32.EndPaint(hwnd, ctypes.byref(ps))

    def _run(self):
        hinst = kernel32.GetModuleHandleW(None)
        cls_name = "GrindOSMiniHudClass"

        def wndproc(hwnd, msg, wparam, lparam):
            if msg == WM_ERASEBKGND:
                return 1
            if msg == WM_PAINT:
                self._paint(hwnd)
                return 0
            if msg == WM_UPDATE_WIDGET:
                user32.InvalidateRect(hwnd, None, False)
                return 0
            if msg == WM_TOGGLE_VIS:
                if wparam:
                    user32.ShowWindow(hwnd, SW_SHOWNOACTIVATE)
                    user32.SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_SHOWWINDOW)
                    user32.InvalidateRect(hwnd, None, False)
                else:
                    user32.ShowWindow(hwnd, SW_HIDE)
                return 0
            if msg == WM_LBUTTONDOWN:
                lx = ctypes.c_short(lparam & 0xFFFF).value
                ly = ctypes.c_short((lparam >> 16) & 0xFFFF).value
                # Check X button hit area
                inner_w = self.W - 3
                if (inner_w - 24) <= lx <= inner_w and 4 <= ly <= 24:
                    self._visible = False
                    user32.ShowWindow(hwnd, SW_HIDE)
                    if self.on_close:
                        self.on_close()
                    return 0
                # Start drag
                self._dragging = True
                pt = POINT()
                user32.GetCursorPos(ctypes.byref(pt))
                rc = RECT()
                user32.GetWindowRect(hwnd, ctypes.byref(rc))
                self._drag_offset = (pt.x - rc.left, pt.y - rc.top)
                user32.SetCapture(hwnd)
                return 0
            if msg == WM_MOUSEMOVE and self._dragging:
                pt = POINT()
                user32.GetCursorPos(ctypes.byref(pt))
                nx = pt.x - self._drag_offset[0]
                ny = pt.y - self._drag_offset[1]
                user32.SetWindowPos(hwnd, HWND_TOPMOST, nx, ny, self.W, self.H, SWP_NOSIZE | SWP_NOACTIVATE)
                return 0
            if msg == WM_LBUTTONUP and self._dragging:
                self._dragging = False
                user32.ReleaseCapture()
                rc = RECT()
                user32.GetWindowRect(hwnd, ctypes.byref(rc))
                if self.on_moved:
                    self.on_moved(int(rc.left), int(rc.top))
                return 0
            if msg == WM_LBUTTONDBLCLK:
                if self.on_open_main:
                    self.on_open_main()
                return 0
            if msg == WM_CLOSE:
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
        wc.lpszClassName = cls_name
        user32.RegisterClassW(ctypes.byref(wc))

        if self._initial_pos:
            sx, sy = self._initial_pos
        else:
            sw = user32.GetSystemMetrics(0)
            sx, sy = max(20, sw - self.W - 24), 24

        hwnd = user32.CreateWindowExW(
            WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE,
            cls_name,
            "GrindOS HUD",
            WS_POPUP,
            int(sx), int(sy), self.W, self.H,
            None, None, hinst, None,
        )
        self._hwnd = int(hwnd) if hwnd else None
        self._ready.set()
        if not self._hwnd:
            return

        if self._visible:
            user32.ShowWindow(hwnd, SW_SHOWNOACTIVATE)

        msg = MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))


class TrophyPopup:
    """Xbox / Steam-style solid retro banner sliding down at top-center of Monitor 1."""

    W = 410
    H = 78
    TIMER_ID = 77

    def __init__(self):
        self._hwnd: Optional[int] = None
        self._thread: Optional[threading.Thread] = None
        self._ready = threading.Event()
        self._queue: "queue.Queue[Dict[str, Any]]" = queue.Queue()
        self._current: Optional[Dict[str, Any]] = None
        self._anim_phase = "idle"  # 'in' | 'hold' | 'out' | 'idle'
        self._anim_start = 0.0
        self._theme = "arcade_16"
        self._wndproc_ref = None
        self._target_x = 0
        self._target_y = 18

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

    def show(self, kicker: str, title: str, subtitle: str = "", kind: str = "achievement", theme: str = ""):
        if theme:
            self._theme = theme
        self._queue.put({
            "kicker": kicker,
            "title": title,
            "subtitle": subtitle,
            "kind": kind,
            "theme": self._theme,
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
        self._anim_phase = "in"
        self._anim_start = time.monotonic()

        sw = user32.GetSystemMetrics(0)
        self._target_x = max(12, (sw - self.W) // 2)
        self._target_y = 18

        user32.SetWindowPos(hwnd, HWND_TOPMOST, self._target_x, -self.H, self.W, self.H, SWP_NOACTIVATE | SWP_SHOWWINDOW)
        user32.ShowWindow(hwnd, SW_SHOWNOACTIVATE)
        user32.InvalidateRect(hwnd, None, False)
        user32.SetTimer(hwnd, self.TIMER_ID, 16, None)

    def _paint(self, hwnd):
        if not self._current:
            return
        ps = PAINTSTRUCT()
        hdc = user32.BeginPaint(hwnd, ctypes.byref(ps))
        mem = gdi32.CreateCompatibleDC(hdc)
        bmp = gdi32.CreateCompatibleBitmap(hdc, self.W, self.H)
        old_bmp = gdi32.SelectObject(mem, bmp)

        item = self._current
        pal = PALETTES.get(item.get("theme", self._theme), PALETTES["arcade_16"])
        kind = item.get("kind", "achievement")
        accent = pal["gold"] if kind in ("achievement", "level_up") else (pal["danger"] if kind == "idle" else pal["good"])

        iw, ih = self.W - 4, self.H - 4
        # Solid chunky hard shadow + outer retro frame
        _fill(mem, 0, 0, self.W, self.H, pal["shadow"])
        _fill(mem, 0, 0, iw, ih, pal["bg"])
        _rect_border(mem, 0, 0, iw, ih, 3, accent)
        _rect_border(mem, 3, 3, iw - 6, ih - 6, 1, pal["bg2"])

        # Left trophy emblem tile (crisp solid pixel box)
        _fill(mem, 10, 10, 54, ih - 20, pal["header"])
        _rect_border(mem, 10, 10, 54, ih - 20, 2, accent)

        f_icon = _make_font(26, True, "Segoe UI Symbol")
        f_kick = _make_font(11, True)
        f_title = _make_font(17, True)
        f_sub = _make_font(11, False)

        gdi32.SetBkMode(mem, TRANSPARENT)
        old_font = gdi32.SelectObject(mem, f_icon)
        glyph = "▲" if kind == "level_up" else ("!" if kind == "idle" else "★")
        _text(mem, glyph, 10, 10, 54, ih - 20, accent, DT_CENTER | DT_VCENTER | DT_SINGLELINE)

        gdi32.SelectObject(mem, f_kick)
        _text(mem, item["kicker"].upper(), 76, 11, iw - 88, 16, accent)

        gdi32.SelectObject(mem, f_title)
        _text(mem, item["title"], 76, 28, iw - 88, 22, pal["text"])

        gdi32.SelectObject(mem, f_sub)
        _text(mem, item.get("subtitle", ""), 76, 50, iw - 88, 16, pal["muted"])

        gdi32.BitBlt(hdc, 0, 0, self.W, self.H, mem, 0, 0, 0x00CC0020)
        gdi32.SelectObject(mem, old_font)
        for f in (f_icon, f_kick, f_title, f_sub):
            gdi32.DeleteObject(f)
        gdi32.SelectObject(mem, old_bmp)
        gdi32.DeleteObject(bmp)
        gdi32.DeleteDC(mem)
        user32.EndPaint(hwnd, ctypes.byref(ps))

    def _run(self):
        hinst = kernel32.GetModuleHandleW(None)
        cls_name = "GrindOSTrophyPopupClass"

        def wndproc(hwnd, msg, wparam, lparam):
            if msg == WM_ERASEBKGND:
                return 1
            if msg == WM_PAINT:
                self._paint(hwnd)
                return 0
            if msg == WM_SHOW_POPUP:
                self._begin_next(hwnd)
                return 0
            if msg == WM_LBUTTONDOWN:
                # Click popup to dismiss immediately
                if self._current:
                    self._anim_phase = "out"
                    self._anim_start = time.monotonic()
                return 0
            if msg == WM_TIMER and wparam == self.TIMER_ID:
                now = time.monotonic()
                elapsed = now - self._anim_start
                if self._anim_phase == "in":
                    t = min(1.0, elapsed / 0.24)
                    # Crisp ease-out slide
                    ease = 1.0 - (1.0 - t) ** 3
                    y = int(-self.H + (self._target_y + self.H) * ease)
                    user32.SetWindowPos(hwnd, HWND_TOPMOST, self._target_x, y, self.W, self.H, SWP_NOSIZE | SWP_NOACTIVATE)
                    if t >= 1.0:
                        self._anim_phase = "hold"
                        self._anim_start = now
                elif self._anim_phase == "hold":
                    if elapsed >= 4.0:
                        self._anim_phase = "out"
                        self._anim_start = now
                elif self._anim_phase == "out":
                    t = min(1.0, elapsed / 0.22)
                    y = int(self._target_y - (self._target_y + self.H) * (t * t))
                    user32.SetWindowPos(hwnd, HWND_TOPMOST, self._target_x, y, self.W, self.H, SWP_NOSIZE | SWP_NOACTIVATE)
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
