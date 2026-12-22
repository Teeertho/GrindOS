"""
High-Resolution Interactive Desktop Pet Overlay for GrindOS v1.5.0.

Crisp 1-bit chroma-key transparency (WS_EX_LAYERED + LWA_COLORKEY #ff00ff):
- 32x28 detailed pixel sprites (wide-forehead chubby KITTEN, fluffy SHIRO pup, void KURO kitten)
- Real dynamic poses: stand/walk, sit, loaf, stretch, nap, and LYING ON BACK (belly_up!)
- Talking-Tom-style interactions:
    * Single-click       -> PET / CUDDLE (hearts, ^^ eyes, happy bounce)
    * Double-click       -> FEED SNACK (cookie drop + chomp + crumbs)
    * Mouse wheel scroll -> BELLY RUB (LIES DOWN ON BACK wiggling paws in the air!)
    * Drag               -> Move & set new play-area anchor center!
- Autonomous playful activities strictly bounded to `roam_pct`% around the anchor!
"""

from __future__ import annotations

import ctypes
import math
import random
import threading
from ctypes import wintypes
from typing import Any, Callable, Dict, List, Optional, Tuple

from pet_sfx import PetSoundBank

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
WM_PET_VIS = WM_USER + 52

IDC_HAND = 32649
LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)


def rgb(hex_str: str) -> int:
    h = hex_str.lstrip("#")
    return int(h[0:2], 16) | (int(h[2:4], 16) << 8) | (int(h[4:6], 16) << 16)


CHROMA = rgb("#ff00ff")
WHITE = rgb("#ffffff")
CREAM = rgb("#fff8ee")
OUT_WARM = rgb("#3a2433")
PINK = rgb("#ff85a2")
PINK_DK = rgb("#e65b7d")
PINK_SOFT = rgb("#ffc4d4")
GOLD = rgb("#ffd43b")
RED = rgb("#ef3e36")
BLUE = rgb("#4cc9f0")
MINT = rgb("#52d1a0")
LAV = rgb("#b388eb")
DARK = rgb("#242038")
GREY = rgb("#b0b7c3")
COOKIE = rgb("#cc894b")
COOKIE_DK = rgb("#6e411e")

# Species color palettes
SPECIES_COLORS = {
    "cat": {
        "out": OUT_WARM, "fur": rgb("#ffc794"), "shad": rgb("#eb9f67"),
        "stripe": rgb("#cc7042"), "belly": CREAM, "ear_in": PINK,
        "eye": rgb("#2b1c26"), "glint2": rgb("#99f0ff"), "nose": PINK,
        "whisker": rgb("#704758"),
    },
    "kuro": {
        "out": rgb("#14111c"), "fur": rgb("#2d273d"), "shad": rgb("#1f1a2c"),
        "stripe": rgb("#463d5e"), "belly": rgb("#3d3552"), "ear_in": rgb("#d486a8"),
        "eye": GOLD, "glint2": rgb("#fff6b3"), "nose": rgb("#f29cb5"),
        "whisker": rgb("#7d7399"),
    },
    "shiro": {
        "out": rgb("#3d3c4e"), "fur": rgb("#fafbff"), "shad": rgb("#dce4f5"),
        "stripe": rgb("#e5ecfa"), "belly": WHITE, "ear_in": PINK_SOFT,
        "eye": rgb("#232230"), "glint2": rgb("#ffe0ea"), "nose": rgb("#2f2c3d"),
        "whisker": rgb("#9ba4ba"),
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


# 64-bit safe prototypes using c_void_p for struct pointers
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
gdi32.StretchBlt.argtypes = [
    wintypes.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
    wintypes.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.DWORD,
]
gdi32.StretchBlt.restype = wintypes.BOOL
kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
kernel32.GetModuleHandleW.restype = wintypes.HMODULE


def _fill(hdc, x: int, y: int, w: int, h: int, col: int):
    r = RECT(int(x), int(y), int(x + w), int(y + h))
    br = gdi32.CreateSolidBrush(col)
    user32.FillRect(hdc, ctypes.byref(r), br)
    gdi32.DeleteObject(br)


class PetOverlay:
    """High-res pixel desktop pet with real poses, lying belly rubs, & play radius."""

    CELL = 4
    W = 200
    H = 160
    TIMER_ID = 99

    def __init__(
        self,
        initial_anchor: Optional[Tuple[int, int]] = None,
        on_interact: Optional[Callable[[str], None]] = None,
        on_anchor_changed: Optional[Callable[[int, int], None]] = None,
        sound_bank: Optional[PetSoundBank] = None,
    ):
        self.on_interact = on_interact
        self.on_anchor_changed = on_anchor_changed
        self.sfx = sound_bank or PetSoundBank()
        self._lock = threading.RLock()
        self._state: Dict[str, Any] = {
            "species": "cat",
            "cloth": "",
            "toy": "",
            "mode": "work",
            "is_idle": False,
            "combo_mult": 1.0,
            "roam_pct": 20,
            "pet_sound_enabled": True,
            "pet_ambient_sound": True,
            "pet_volume": 75,
            "pomo_phase": "work",
        }
        self._visible = False
        self._ambient_cooldown = random.randint(170, 320)  # ~21-40s
        self._snore_cooldown = random.randint(75, 125)     # ~9-16s
        self._hwnd: Optional[int] = None
        self._thread: Optional[threading.Thread] = None
        self._ready = threading.Event()
        self._wndproc_ref = None

        self._initial_anchor = initial_anchor
        self._anchor_x = 1200.0
        self._anchor_y = 820.0
        self._pos_x = 1200.0
        self._pos_y = 820.0
        self._vx = 1.6
        self._facing = 1
        self._frame = 0

        # Dynamic poses: 'walk' | 'sit' | 'loaf' | 'stretch' | 'belly_up' | 'nap' | 'bleeh' | 'spin'
        self._pose = "sit"
        self._pose_timer = 30
        self._action = "none"  # 'none' | 'pet' | 'snack' | 'rub'
        self._action_ticks = 0
        self._spin_total = 24
        self._particles: List[Dict[str, Any]] = []
        self._dragging = False
        self._drag_off = (0, 0)
        self._drag_moved = False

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
            if "pet_sound_enabled" in payload:
                self.sfx.enabled = bool(payload["pet_sound_enabled"])
            if "pet_volume" in payload:
                self.sfx.volume = int(payload["pet_volume"])

    def celebrate(self):
        """Happy celebration dance when a Pomodoro sprint completes!"""
        species = self._state.get("species", "cat")
        self.sfx.play_for(species, "rub" if species == "kuromi" else "pet")
        if species == "kuromi":
            self._spin_total = 24
            self._action = "rub"
            self._action_ticks = 24
            self._pose = "spin"
            self._pose_timer = 32
        else:
            self._action = "pet"
            self._action_ticks = 28
            self._pose = "sit"
            self._pose_timer = 36
        self._spawn_fx("sparkle", 8)
        self._spawn_fx("heart", 5)

    def _spawn_fx(self, kind: str, count: int = 5):
        for _ in range(count):
            self._particles.append({
                "kind": kind,
                "x": random.randint(56, 144),
                "y": random.randint(24, 68),
                "vx": random.uniform(-1.5, 1.5),
                "vy": random.uniform(-3.0, -1.1),
                "life": random.randint(12, 20),
            })

    def _trigger_action(self, action: str):
        species = self._state.get("species", "cat")
        self._action = action
        self.sfx.play_for(species, action)
        if species == "kuromi":
            # Kuromi-specific playful gestures:
            #   single-click (pet)   -> hello.wav + happy smile & wave
            #   double-click (snack) -> bleeh.wav + cute trolling tongue out!
            #   mouse wheel (rub)    -> tuturu.wav + 360° ballet pirouette spin!
            if action == "pet":
                self._action_ticks = 18
                self._pose = "sit"
                self._pose_timer = 30
                self._spawn_fx("heart", 4)
            elif action == "snack":
                self._action_ticks = 28
                self._pose = "bleeh"
                self._pose_timer = 28
                self._spawn_fx("sparkle", 5)
            elif action == "rub":
                self._spin_total = 24
                self._action_ticks = 24
                self._pose = "spin"
                self._pose_timer = 26
                self._spawn_fx("sparkle", 6)
                self._spawn_fx("note", 4)
        else:
            if action == "pet":
                self._action_ticks = 16
                self._pose = "sit"
                self._pose_timer = 30
                self._spawn_fx("heart", 5)
            elif action == "snack":
                self._action_ticks = 20
                self._pose = "sit"
                self._pose_timer = 36
                self._spawn_fx("crumb", 7)
            elif action == "rub":
                # TRUE 180-degree UPSIDE-DOWN belly rub!
                self._action_ticks = 32
                self._pose = "belly_up"
                self._pose_timer = 36
                self._spawn_fx("heart", 4)
                self._spawn_fx("sparkle", 5)
        if self.on_interact:
            threading.Thread(target=self.on_interact, args=(action,), daemon=True).start()

    def _px(self, hdc, ox: int, oy: int, gx: int, gy: int, gw: int, gh: int, col: int, flip: bool = False, span: int = 32):
        c = self.CELL
        if flip:
            gx = span - gx - gw
        _fill(hdc, ox + gx * c, oy + gy * c, gw * c, gh * c, col)

    def _draw_kitten_head(self, hdc, ox: int, oy: int, flip: bool, sp: dict, species: str, st: dict, wide_happy: bool = False):
        px = lambda gx, gy, gw, gh, col: self._px(hdc, ox, oy, gx, gy, gw, gh, col, flip, 32)
        f = self._frame
        blink = (f % 18 == 0) or st.get("is_idle") or (self._pose == "nap")
        act = self._action
        mode = st.get("mode", "work")

        if species == "shiro":
            # Fluffy cloud-white SHIRO head + soft floppy ears!
            px(3, 8, 4, 7, sp["out"]); px(4, 9, 2, 5, sp["fur"])  # floppy left ear
            px(23, 8, 4, 7, sp["out"]); px(24, 9, 2, 5, sp["fur"])  # floppy right ear
            # Scalloped cloud puff top forehead
            px(7, 3, 16, 12, sp["out"])
            px(6, 5, 18, 9, sp["out"])
            px(5, 7, 20, 6, sp["out"])
            px(8, 4, 14, 10, sp["fur"])
            px(7, 6, 16, 7, sp["fur"])
            px(6, 8, 18, 4, sp["fur"])
            px(7, 12, 16, 2, sp["shad"])
            px(7, 10, 2, 1, PINK_SOFT); px(21, 10, 2, 1, PINK_SOFT)
            # Eyes
            if mode == "chill" or st.get("cloth") == "cool_shades":
                px(8, 8, 5, 3, DARK); px(17, 8, 5, 3, DARK); px(13, 9, 4, 1, DARK)
                px(9, 8, 1, 1, WHITE); px(18, 8, 1, 1, WHITE)
            elif act in ("pet", "rub") or wide_happy:
                px(9, 9, 1, 1, sp["out"]); px(10, 8, 2, 1, sp["out"]); px(12, 9, 1, 1, sp["out"])
                px(18, 9, 1, 1, sp["out"]); px(19, 8, 2, 1, sp["out"]); px(21, 9, 1, 1, sp["out"])
            elif blink:
                px(9, 9, 3, 1, sp["out"]); px(18, 9, 3, 1, sp["out"])
            else:
                px(9, 8, 3, 3, sp["eye"]); px(9, 8, 1, 1, WHITE)
                px(18, 8, 3, 3, sp["eye"]); px(18, 8, 1, 1, WHITE)
            # Button nose + happy tongue
            px(14, 10, 2, 2, sp["nose"])
            if act in ("pet", "rub", "snack") or f % 10 < 4:
                px(14, 12, 2, 2, PINK)
        else:
            # WIDE-FOREHEAD CHUBBY KITTEN (short wide triangular kitten ears, NOT rabbit!)
            # Left ear (wide base 5px, short height 4px!)
            px(6, 4, 4, 1, sp["out"])
            px(5, 5, 6, 3, sp["out"])
            px(6, 5, 4, 3, sp["fur"])
            px(7, 6, 2, 2, sp["ear_in"])
            # Right ear (wide-set, short triangular!)
            px(20, 4, 4, 1, sp["out"])
            px(19, 5, 6, 3, sp["out"])
            px(20, 5, 4, 3, sp["fur"])
            px(21, 6, 2, 2, sp["ear_in"])

            # Big wide round chubby kitten head (1.4x wider than body!)
            px(7, 6, 16, 10, sp["out"])
            px(5, 7, 20, 8, sp["out"])
            px(4, 9, 22, 5, sp["out"])
            px(7, 7, 16, 8, sp["fur"])
            px(6, 8, 18, 6, sp["fur"])
            px(5, 9, 20, 4, sp["fur"])
            # Soft cream lower muzzle cheeks
            px(6, 12, 18, 3, sp["belly"])
            px(5, 11, 2, 2, sp["belly"]); px(23, 11, 2, 2, sp["belly"])
            # Cute tabby forehead stripes (wide forehead!)
            px(12, 7, 1, 2, sp["stripe"]); px(14, 7, 2, 3, sp["stripe"]); px(17, 7, 1, 2, sp["stripe"])
            # Whiskers (tiny cute horizontal pixel lines)
            px(2, 11, 3, 1, sp["whisker"]); px(2, 13, 3, 1, sp["whisker"])
            px(25, 11, 3, 1, sp["whisker"]); px(25, 13, 3, 1, sp["whisker"])
            # Rosy blush
            px(6, 12, 2, 1, PINK_SOFT); px(22, 12, 2, 1, PINK_SOFT)

            # HUGE adorable sparkling kitten eyes!
            if mode == "chill" or st.get("cloth") == "cool_shades":
                px(7, 9, 6, 4, DARK); px(17, 9, 6, 4, DARK); px(13, 10, 4, 1, DARK)
                px(8, 9, 2, 1, WHITE); px(18, 9, 2, 1, WHITE)
            elif act in ("pet", "rub") or wide_happy:
                px(8, 11, 1, 1, sp["out"]); px(9, 10, 2, 1, sp["out"]); px(11, 11, 1, 1, sp["out"])
                px(18, 11, 1, 1, sp["out"]); px(19, 10, 2, 1, sp["out"]); px(21, 11, 1, 1, sp["out"])
            elif blink:
                px(8, 11, 4, 1, sp["out"]); px(18, 11, 4, 1, sp["out"])
            else:
                # Left eye (4x4 sparkly!)
                px(8, 9, 4, 4, sp["eye"])
                px(8, 9, 2, 2, WHITE)        # main starlight glint!
                px(11, 12, 1, 1, sp["glint2"])  # bottom sparkle!
                # Right eye (4x4 sparkly!)
                px(18, 9, 4, 4, sp["eye"])
                px(18, 9, 2, 2, WHITE)
                px(21, 12, 1, 1, sp["glint2"])

            # Tiny pink nose + sweet 'w' mouth
            px(14, 12, 2, 1, sp["nose"])
            if act == "snack":
                px(14, 13, 2, 2, PINK_DK)
            else:
                px(13, 13, 1, 1, sp["out"]); px(15, 13, 1, 1, sp["out"]); px(16, 13, 1, 1, sp["out"])

        # Draw hat / crown / mask clothes on head
        self._draw_head_clothes(hdc, ox, oy, flip, st.get("cloth", ""))

    def _draw_head_clothes(self, hdc, ox: int, oy: int, flip: bool, cloth: str):
        px = lambda gx, gy, gw, gh, col: self._px(hdc, ox, oy, gx, gy, gw, gh, col, flip, 32)
        if cloth == "strawberry_bow":
            px(4, 3, 9, 4, OUT_WARM)
            px(5, 4, 3, 2, PINK); px(9, 4, 3, 2, PINK); px(8, 4, 1, 2, RED)
            px(6, 4, 1, 1, WHITE); px(10, 4, 1, 1, WHITE)
        elif cloth == "cool_shades":
            px(6, 9, 18, 4, rgb("#171522"))
            px(7, 9, 6, 3, rgb("#2b2d42")); px(17, 9, 6, 3, rgb("#2b2d42"))
            px(8, 9, 2, 1, BLUE); px(18, 9, 2, 1, BLUE)
            px(13, 10, 4, 1, GOLD)
        elif cloth == "wizard_hat":
            px(7, 5, 16, 2, LAV); px(9, 3, 12, 2, LAV); px(11, 1, 8, 2, LAV); px(13, 0, 4, 1, LAV)
            px(14, 3, 2, 2, GOLD)
        elif cloth == "action_mask":
            px(6, 9, 18, 4, MINT)
            px(8, 9, 4, 3, WHITE); px(18, 9, 4, 3, WHITE)
            px(9, 10, 2, 2, DARK); px(19, 10, 2, 2, DARK)
        elif cloth == "mini_crown":
            px(10, 2, 10, 4, OUT_WARM)
            px(11, 2, 2, 3, GOLD); px(14, 1, 2, 4, GOLD); px(17, 2, 2, 3, GOLD)
            px(11, 4, 8, 2, GOLD); px(14, 4, 2, 1, RED)
        elif cloth == "angel_halo":
            px(10, 1, 10, 2, GOLD); px(11, 1, 8, 1, WHITE)

    def _draw_neck_clothes(self, hdc, ox: int, oy: int, flip: bool, cloth: str, species: str):
        px = lambda gx, gy, gw, gh, col: self._px(hdc, ox, oy, gx, gy, gw, gh, col, flip, 32)
        if cloth == "bell_collar" or (species == "shiro" and not cloth):
            px(9, 15, 12, 2, RED)
            px(14, 16, 2, 2, GOLD); px(14, 16, 1, 1, WHITE)
        elif cloth == "cozy_scarf":
            px(8, 15, 14, 2, RED)
            px(10, 15, 2, 2, CREAM); px(14, 15, 2, 2, CREAM); px(18, 15, 2, 2, CREAM)
            px(18, 17, 3, 4, RED)

    def _draw_kuromi_sprite(self, hdc, ox: int, oy: int, flip: bool, st: dict, back_view: bool = False, ballet: bool = False):
        """Draw crisp pixel-art KUROMI (front view w/ bleeh tongue, or back view for 360° ballet spin!)."""
        px = lambda gx, gy, gw, gh, col: self._px(hdc, ox, oy, gx, gy, gw, gh, col, flip, 32)
        f = self._frame
        pose = self._pose
        hood = rgb("#211b2b")
        hood_hi = rgb("#382f4a")
        lilac = rgb("#d896ff")
        kpink = rgb("#ff85c0")
        eye_c = rgb("#1a1426")
        is_bleeh = (pose == "bleeh" or self._action == "snack")
        blink = (f % 18 == 0) or st.get("is_idle") or (pose == "nap")
        dance_sw = (2 if (f % 4 < 2) else -2) if pose in ("dance", "bleeh") else 0
        dance_hop = -4 if (pose == "dance" and f % 2 == 0) else (-2 if (is_bleeh and f % 3 == 0) else 0)
        oy_b = oy + dance_hop

        # Pointed mischievous devil tail (front shows off to side; back shows centered!)
        tw = 1 if (f % 4 < 2) else -1
        if not back_view:
            self._px(hdc, ox, oy_b, 21, 17, 4, 2, hood, flip, 32)
            self._px(hdc, ox, oy_b, 24, 14 + tw, 2, 4, hood, flip, 32)
            self._px(hdc, ox, oy_b, 23, 12 + tw, 4, 2, hood, flip, 32)

        # Jester hood ear-flaps (bounce happily during dance/ballet!)
        eb = 1 if (pose in ("dance", "spin", "bleeh") and f % 4 < 2) else 0
        # Left jester ear + bobble
        px(5, 3 - eb, 5, 6, hood); px(3, 1 - eb, 4, 4, hood); px(1, 0 - eb, 3, 3, lilac)
        # Right jester ear + bobble
        px(20, 3 + eb, 5, 6, hood); px(23, 1 + eb, 4, 4, hood); px(26, 0 + eb, 3, 3, lilac)

        # Round jester hood
        px(7, 5, 16, 11, hood); px(5, 7, 20, 8, hood)
        px(9, 6, 12, 1, hood_hi)

        if back_view:
            # Back of Kuromi's cute black hood + lavender seam + body + centered devil tail!
            px(7, 9, 16, 6, hood)
            px(10, 8, 10, 1, hood_hi)
            # Cute white back of head/body + lavender jester collar!
            px(10, 15, 10, 7, WHITE); px(9, 16, 12, 5, WHITE)
            px(8, 15, 14, 2, lilac)
            px(10, 17, 2, 1, lilac); px(14, 17, 2, 1, lilac); px(18, 17, 2, 1, lilac)
            # Graceful raised ballet arms
            px(7, 10, 2, 6, WHITE); px(21, 10, 2, 6, WHITE)
            px(9, 7, 3, 3, WHITE); px(18, 7, 3, 3, WHITE)
            # Centered devil tail wagging in the back!
            self._px(hdc, ox, oy_b, 14, 18, 3, 3, hood, flip, 32)
            self._px(hdc, ox, oy_b, 14 + tw, 16, 2, 3, hood, flip, 32)
            self._px(hdc, ox, oy_b, 13 + tw, 14, 4, 2, hood, flip, 32)
            # Tippy-toe ballet feet!
            px(11, 21, 3, 2, WHITE); px(16, 21, 3, 2, WHITE)
            if st.get("cloth") in ("bell_collar", "cozy_scarf"):
                self._draw_neck_clothes(hdc, ox, oy_b, flip, st.get("cloth", ""), "kuromi")
            self._draw_head_clothes(hdc, ox, oy_b, flip, st.get("cloth", ""))
            return

        # Iconic pastel lilac/pink skull emblem on forehead!
        px(13, 6, 4, 3, kpink); px(14, 9, 2, 1, kpink)
        px(13, 7, 1, 1, hood); px(16, 7, 1, 1, hood)

        # Snow-white cute round face
        px(8, 9, 14, 6, WHITE); px(7, 10, 16, 4, WHITE)
        px(8, 12, 2, 1, PINK_SOFT); px(20, 12, 2, 1, PINK_SOFT)  # blush!

        # Expressive eyes (bleeh trolling wink / ballet ^^ / smile / cheeky!)
        if is_bleeh:
            # Classic cute trolling face: left eye bright & cheeky, right eye squeezed shut '>'!
            px(9, 10, 3, 3, eye_c); px(9, 10, 1, 1, WHITE); px(11, 12, 1, 1, lilac)
            px(18, 10, 2, 1, eye_c); px(19, 11, 2, 1, eye_c); px(18, 12, 2, 1, eye_c)
        elif ballet or pose == "dance" or self._action == "pet":
            px(9, 11, 1, 1, eye_c); px(10, 10, 1, 1, eye_c); px(11, 11, 1, 1, eye_c)
            px(18, 11, 1, 1, eye_c); px(19, 10, 1, 1, eye_c); px(20, 11, 1, 1, eye_c)
        elif pose == "wink":
            px(9, 10, 3, 3, eye_c); px(9, 10, 1, 1, WHITE)
            px(18, 11, 1, 1, eye_c); px(19, 10, 2, 1, eye_c); px(21, 11, 1, 1, eye_c)
        elif blink:
            px(9, 11, 3, 1, eye_c); px(18, 11, 3, 1, eye_c)
        else:
            px(9, 10, 3, 3, eye_c); px(9, 10, 1, 1, WHITE); px(11, 12, 1, 1, lilac)
            px(18, 10, 3, 3, eye_c); px(18, 10, 1, 1, WHITE); px(20, 12, 1, 1, lilac)

        # Mouth (BLEEH sticking-out pink tongue vs cute smile!)
        if is_bleeh:
            px(12, 13, 6, 1, eye_c)      # cheeky grin line
            px(14, 13, 3, 2, kpink)      # bright pink tongue sticking out!
            px(15, 14, 1, 1, PINK_SOFT)  # wet highlight on tongue!
            px(14, 15, 3, 1, kpink)      # rounded tongue tip hanging down!
            px(15, 16, 1, 1, kpink)
        else:
            px(13, 13, 4, 1, kpink)
            if self._action == "pet" or pose == "dance" or ballet:
                px(14, 13, 2, 2, kpink)

        # Cute white body + lavender jester collar!
        px(10, 15, 10, 7, WHITE); px(9, 16, 12, 5, WHITE)
        px(8, 15, 14, 2, lilac)  # jagged jester collar!
        px(9, 17, 2, 1, lilac); px(14, 17, 2, 1, lilac); px(19, 17, 2, 1, lilac)

        # Little arms (ballet crown / bleeh cheeky pose / dancing / waving!)
        if ballet:
            px(7, 10, 2, 6, WHITE); px(21, 10, 2, 6, WHITE)
            px(9, 7, 3, 3, WHITE); px(18, 7, 3, 3, WHITE)
        elif is_bleeh:
            # Playful cheeky arms raised near cheeks!
            wob = 1 if (f % 4 < 2) else 0
            px(5, 13 + wob, 3, 3, WHITE)
            px(22, 13 - wob, 3, 3, WHITE)
        elif pose == "dance":
            px(5 + (1 if dance_sw > 0 else 0), 13, 4, 3, WHITE)
            px(21 + (1 if dance_sw < 0 else 0), 13, 4, 3, WHITE)
        elif self._action == "pet":
            px(21, 12, 3, 4, WHITE)  # happy wave!
        else:
            px(7, 17, 2, 3, WHITE); px(21, 17, 2, 3, WHITE)

        # Cute feet (tippy-toe during ballet spin!)
        if ballet:
            px(11, 21, 3, 2, WHITE)
            px(16, 21, 3, 2, WHITE)
        else:
            fl = 1 if (pose in ("walk", "dance") and f % 4 == 0) else 0
            fr = 1 if (pose in ("walk", "dance") and f % 4 == 2) else 0
            px(10, 21 - fl, 3, 2, WHITE)
            px(17, 21 - fr, 3, 2, WHITE)

        if st.get("cloth") in ("bell_collar", "cozy_scarf"):
            self._draw_neck_clothes(hdc, ox, oy_b, flip, st.get("cloth", ""), "kuromi")
        self._draw_head_clothes(hdc, ox, oy_b, flip, st.get("cloth", ""))

    def _draw_kuromi(self, hdc, ox: int, oy: int, flip: bool, st: dict):
        """Render Kuromi normally OR with a crisp 360° ballet pirouette spin!"""
        if self._pose != "spin" or self._action_ticks <= 0:
            self._draw_kuromi_sprite(hdc, ox, oy, flip, st, back_view=False, ballet=False)
            return

        total = max(1, self._spin_total)
        progress = 1.0 - (self._action_ticks / float(total))  # 0.0 -> 1.0
        angle = progress * 2.0 * math.pi  # full 360° turn!
        c_ang = math.cos(angle)
        show_back = c_ang < 0.0
        width_scale = max(0.14, abs(c_ang))
        # Graceful ballet pirouette lift!
        lift = int(math.sin(progress * math.pi) * 18.0)

        # Render full sprite to a small temporary offscreen bitmap (chroma-filled)
        sw = 32 * self.CELL  # 128px
        sh = 28 * self.CELL  # 112px
        tmp_dc = gdi32.CreateCompatibleDC(hdc)
        tmp_bmp = gdi32.CreateCompatibleBitmap(hdc, sw, sh)
        old_tmp = gdi32.SelectObject(tmp_dc, tmp_bmp)
        _fill(tmp_dc, 0, 0, sw, sh, CHROMA)
        self._draw_kuromi_sprite(tmp_dc, 0, 4, flip if not show_back else not flip, st, back_view=show_back, ballet=True)

        dst_w = max(12, int(sw * width_scale))
        dst_x = ox + (sw - dst_w) // 2
        dst_y = oy - lift
        gdi32.StretchBlt(hdc, dst_x, dst_y, dst_w, sh, tmp_dc, 0, 0, sw, sh, 0x00CC0020)

        # Orbiting golden ballet sparkles around her spinning skirt!
        for k in range(3):
            a = angle + k * (2.0 * math.pi / 3.0)
            sx = ox + sw // 2 + int(math.cos(a) * 52)
            sy = oy + 52 - lift + int(math.sin(a) * 14)
            col = GOLD if k != 1 else rgb("#d896ff")
            _fill(hdc, sx + 2, sy, 2, 6, col)
            _fill(hdc, sx, sy + 2, 6, 2, col)

        gdi32.SelectObject(tmp_dc, old_tmp)
        gdi32.DeleteObject(tmp_bmp)
        gdi32.DeleteDC(tmp_dc)

    def _draw_pet(self, hdc, ox: int, oy: int, flip: bool, st: dict):
        species = st.get("species", "cat")
        if species == "kuromi":
            self._draw_kuromi(hdc, ox, oy, flip, st)
            return
        sp = SPECIES_COLORS.get(species, SPECIES_COLORS["cat"])
        px = lambda gx, gy, gw, gh, col: self._px(hdc, ox, oy, gx, gy, gw, gh, col, flip, 32)
        f = self._frame
        pose = self._pose

        # Cozy Neko-Atsume style RECLINING BELLY-RUB pose (head right-side-up, tummy exposed, toe-beans kicking!)
        if pose == "belly_up":
            kick = 1 if (f % 4 < 2) else 0
            oy_r = oy + 12
            # Soft shadow cushion underneath
            px(3, 21, 26, 2, rgb("#2b1e2e"))

            # Cozy lounging round body on right side (big exposed cream tummy!)
            px(10, 12, 16, 9, sp["out"])
            px(11, 13, 14, 7, sp["fur"])
            # Plump exposed soft belly facing forward/up!
            px(12, 12, 11, 6, sp["belly"])
            px(13, 11, 9, 2, sp["belly"])
            # Subtle tabby/fluff stripes along lower back
            px(15, 18, 2, 2, sp["stripe"])
            px(19, 18, 2, 2, sp["stripe"])

            # Cute happy swishing tail curled up on the right!
            tw = 1 if (f % 6 < 3) else 0
            px(25, 14 - tw, 4, 3, sp["out"])
            px(26, 15 - tw, 2, 1, sp["fur"])
            px(27, 11 - tw, 3, 4, sp["out"])
            px(28, 12 - tw, 1, 2, sp["stripe"])

            # Adorable tiny paws curled up in the air with PINK toe beans kicking!
            px(13, 8 + kick, 3, 4, sp["out"])
            px(14, 9 + kick, 1, 3, sp["belly"])
            px(14, 8 + kick, 1, 1, PINK)  # toe bean!
            px(19, 9 - kick, 3, 4, sp["out"])
            px(20, 10 - kick, 1, 3, sp["belly"])
            px(20, 9 - kick, 1, 1, PINK)  # toe bean!

            # Head resting RIGHT-SIDE-UP on the left with blissful ^^ closed eyes!
            self._draw_kitten_head(hdc, ox - 20, oy_r - 12, flip, sp, species, st, wide_happy=True)
            self._draw_neck_clothes(hdc, ox - 12, oy_r - 12, flip, st.get("cloth", ""), species)
            return

        # 1. LOAF / NAP POSE (tucked cozy rounded bun!)
        if pose in ("loaf", "nap"):
            breath = 1 if (f % 10 < 5) else 0
            oy_l = oy + 14 + breath
            # Curled cozy loaf body
            px(5, 13, 20, 9, sp["out"])
            px(6, 14, 18, 7, sp["fur"])
            px(9, 17, 12, 4, sp["belly"])
            # Curled tail hugging the side
            px(23, 15, 3, 6, sp["out"]); px(24, 16, 1, 4, sp["stripe"])
            self._draw_kitten_head(hdc, ox, oy_l - 8, flip, sp, species, st)
            self._draw_neck_clothes(hdc, ox, oy_l - 8, flip, st.get("cloth", ""), species)
            return

        # 3. STRETCH POSE
        if pose == "stretch":
            oy_s = oy + 8
            px(4, 14, 22, 6, sp["out"])
            px(5, 15, 20, 4, sp["fur"])
            px(10, 17, 10, 2, sp["belly"])
            # Extended front paws!
            px(4, 19, 5, 3, sp["out"]); px(5, 20, 3, 1, WHITE)
            px(21, 19, 5, 3, sp["out"]); px(22, 20, 3, 1, WHITE)
            # High happy tail!
            px(24, 7, 3, 8, sp["out"]); px(25, 8, 1, 7, sp["stripe"])
            self._draw_kitten_head(hdc, ox - 8, oy_s - 4, flip, sp, species, st)
            return

        # 4. STAND / WALK / SIT POSE (chubby small kitten body under big cute head!)
        bob = 2 if (pose == "walk" and f % 4 == 2) else (0 if pose == "sit" else (1 if f % 6 == 3 else 0))
        if self._action in ("pet", "snack") and f % 2 == 0:
            bob -= 3
        oy_b = oy + bob

        # Cute expressive curved tail
        tw = 1 if (f % 6 < 3) else -1
        px(20, 17, 5, 2, sp["out"]); px(20, 17, 4, 2, sp["fur"])
        px(23 + (1 if tw > 0 else 0), 11, 3, 7, sp["out"])
        px(24 + (1 if tw > 0 else 0), 12, 1, 5, sp["stripe"])
        px(24 + (1 if tw > 0 else 0), 10, 2, 2, sp["belly"])

        # Small chubby kitten body (under wide forehead head!)
        px(8, 15, 14, 8, sp["out"])
        px(9, 15, 12, 7, sp["fur"])
        px(11, 16, 8, 6, sp["belly"])
        # Cute little paws (step during walk!)
        pl = 1 if (pose == "walk" and f % 4 == 0) else 0
        pr = 1 if (pose == "walk" and f % 4 == 2) else 0
        px(9, 22 - pl, 4, 3, sp["out"]); px(10, 22 - pl, 2, 2, WHITE)
        px(17, 22 - pr, 4, 3, sp["out"]); px(18, 22 - pr, 2, 2, WHITE)

        self._draw_kitten_head(hdc, ox, oy_b, flip, sp, species, st)
        self._draw_neck_clothes(hdc, ox, oy_b, flip, st.get("cloth", ""), species)

    def _draw_toy(self, hdc, tx: int, ty: int, toy: str):
        if not toy:
            return
        hop = int(abs(math.sin(self._frame * 0.4)) * 5) if self._pose == "walk" else 0
        y = ty - hop
        c = 3
        def tp(gx, gy, gw, gh, col):
            _fill(hdc, tx + gx * c, y + gy * c, gw * c, gh * c, col)

        if toy == "wool_ball":
            tp(1, 0, 5, 7, OUT_WARM); tp(0, 1, 7, 5, OUT_WARM)
            tp(1, 1, 5, 5, PINK); tp(2, 1, 2, 1, PINK_SOFT)
            tp(1, 3, 5, 1, RED); tp(3, 1, 1, 5, RED)
            tp(7, 6, 3, 1, PINK)
        elif toy == "windup_mouse":
            tp(1, 2, 6, 3, OUT_WARM); tp(2, 2, 4, 2, GREY)
            tp(1, 1, 2, 2, PINK); tp(6, 3, 3, 1, PINK_SOFT)
            tp(2, 2, 1, 1, OUT_WARM)
        elif toy == "fish_plush":
            tp(1, 1, 7, 4, OUT_WARM); tp(2, 2, 5, 2, BLUE)
            tp(8, 1, 2, 4, BLUE); tp(3, 2, 1, 1, WHITE)
        elif toy == "mini_bone":
            tp(0, 2, 9, 2, OUT_WARM); tp(1, 2, 7, 2, CREAM)
            tp(0, 1, 2, 4, CREAM); tp(7, 1, 2, 4, CREAM)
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
            elif k == "note":
                _fill(hdc, x + 4, y, 2, 9, LAV)
                _fill(hdc, x + 4, y, 6, 3, LAV)
                _fill(hdc, x, y + 7, 5, 4, PINK)
            else:
                _fill(hdc, x + 2, y, 2, 6, GOLD)
                _fill(hdc, x, y + 2, 6, 2, GOLD)

    def _paint(self, hwnd):
        ps = PAINTSTRUCT()
        hdc = user32.BeginPaint(hwnd, ctypes.byref(ps))
        mem = gdi32.CreateCompatibleDC(hdc)
        bmp = gdi32.CreateCompatibleBitmap(hdc, self.W, self.H)
        old_bmp = gdi32.SelectObject(mem, bmp)

        _fill(mem, 0, 0, self.W, self.H, CHROMA)

        with self._lock:
            st = dict(self._state)

        flip = self._facing < 0
        self._draw_pet(mem, 24, 34, flip, st)

        toy = st.get("toy", "")
        if toy:
            tx = 152 if not flip else 12
            self._draw_toy(mem, tx, 114, toy)

        if self._action == "snack" and self._action_ticks > 6 and st.get("species") != "kuromi":
            sy = 78 - int((self._action_ticks - 6) * 2.2)
            sx = 82
            _fill(mem, sx, sy, 18, 18, OUT_WARM)
            _fill(mem, sx + 2, sy + 2, 14, 14, COOKIE)
            _fill(mem, sx + 5, sy + 6, 3, 3, COOKIE_DK)
            _fill(mem, sx + 10, sy + 9, 3, 3, COOKIE_DK)

        if (st.get("is_idle") or self._pose == "nap") and (self._frame % 6 < 3):
            _fill(mem, 134, 24, 12, 3, RED)
            _fill(mem, 138, 27, 4, 3, RED)
            _fill(mem, 134, 30, 12, 3, RED)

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
                self._action = "none"

        for p in self._particles:
            p["x"] += p["vx"]; p["y"] += p["vy"]; p["vy"] += 0.25; p["life"] -= 1
        self._particles = [p for p in self._particles if p["life"] > 0]

        is_idle = bool(self._state.get("is_idle"))
        chill = self._state.get("mode") == "chill"
        species = self._state.get("species", "cat")

        # Gentle cute ambient sounds & sleepy snores!
        if self._action == "none":
            if is_idle or self._pose == "nap":
                if self.sfx.has_sound(species, "snore"):
                    self._snore_cooldown -= 1
                    if self._snore_cooldown <= 0:
                        self.sfx.play_for(species, "snore")
                        self._snore_cooldown = random.randint(85, 130)
            else:
                if self._state.get("pet_ambient_sound", True):
                    self._ambient_cooldown -= 1
                    if self._ambient_cooldown <= 0:
                        self.sfx.play_for(species, "ambient")
                        self._ambient_cooldown = random.randint(180, 340)

        if is_idle and self._action == "none":
            self._pose = "nap"
        elif not self._dragging and self._action == "none":
            self._pose_timer -= 1
            if self._pose_timer <= 0:
                if chill or self._state.get("pomo_phase") == "break":
                    self._pose = random.choice(["loaf", "sit", "nap"])
                    self._pose_timer = random.randint(40, 80)
                else:
                    roam_pct = max(0, min(100, int(self._state.get("roam_pct", 20))))
                    if species == "kuromi":
                        choices = ["sit", "dance", "wink"] if roam_pct == 0 else ["walk", "sit", "dance", "wink"]
                    else:
                        choices = ["sit", "loaf", "stretch"] if roam_pct == 0 else ["walk", "walk", "sit", "loaf", "stretch"]
                    self._pose = random.choice(choices)
                    self._pose_timer = random.randint(24, 58)
                    if self._pose == "walk":
                        self._vx = random.choice([-1.5, 1.5])
                        self._facing = 1 if self._vx > 0 else -1

            # Keep walking strictly inside anchor ± play radius!
            if self._pose == "walk":
                sw = user32.GetSystemMetrics(0)
                roam_pct = max(0, min(100, int(self._state.get("roam_pct", 20))))
                half_range = (sw * (roam_pct / 100.0)) / 2.0
                min_x = max(4.0, self._anchor_x - half_range)
                max_x = min(float(max(40, sw - self.W - 4)), self._anchor_x + half_range)
                if max_x > min_x + 4:
                    self._pos_x += self._vx
                    if self._pos_x <= min_x:
                        self._pos_x = min_x; self._vx = abs(self._vx); self._facing = 1
                    elif self._pos_x >= max_x:
                        self._pos_x = max_x; self._vx = -abs(self._vx); self._facing = -1
                    user32.SetWindowPos(hwnd, HWND_TOPMOST, int(self._pos_x), int(self._pos_y), self.W, self.H, SWP_NOSIZE | SWP_NOACTIVATE)

        user32.InvalidateRect(hwnd, None, False)

    def _run(self):
        hinst = kernel32.GetModuleHandleW(None)
        cls_name = "GrindOSPetOverlayV2Class"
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
                    user32.SetTimer(hwnd, self.TIMER_ID, 125, None)
                else:
                    user32.KillTimer(hwnd, self.TIMER_ID)
                    user32.ShowWindow(hwnd, SW_HIDE)
                return 0
            if msg == WM_LBUTTONDOWN:
                pt = POINT(); user32.GetCursorPos(ctypes.byref(pt))
                rc = RECT(); user32.GetWindowRect(hwnd, ctypes.byref(rc))
                self._drag_off = (pt.x - rc.left, pt.y - rc.top)
                self._dragging = True; self._drag_moved = False
                user32.SetCapture(hwnd)
                return 0
            if msg == WM_MOUSEMOVE and self._dragging:
                pt = POINT(); user32.GetCursorPos(ctypes.byref(pt))
                nx, ny = pt.x - self._drag_off[0], pt.y - self._drag_off[1]
                if abs(nx - self._pos_x) > 4 or abs(ny - self._pos_y) > 4:
                    self._drag_moved = True
                self._pos_x, self._pos_y = float(nx), float(ny)
                user32.SetWindowPos(hwnd, HWND_TOPMOST, nx, ny, self.W, self.H, SWP_NOSIZE | SWP_NOACTIVATE)
                return 0
            if msg == WM_LBUTTONUP and self._dragging:
                self._dragging = False
                user32.ReleaseCapture()
                if self._drag_moved:
                    # Update play-area anchor center to where the user dropped the pet!
                    self._anchor_x, self._anchor_y = self._pos_x, self._pos_y
                    if self.on_anchor_changed:
                        self.on_anchor_changed(int(self._anchor_x), int(self._anchor_y))
                else:
                    self._trigger_action("pet")
                return 0
            if msg == WM_LBUTTONDBLCLK:
                self._trigger_action("snack")
                return 0
            if msg == WM_MOUSEWHEEL:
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
        wc.style = 0x0008
        wc.lpfnWndProc = self._wndproc_ref
        wc.hInstance = hinst
        wc.hCursor = hand
        wc.lpszClassName = cls_name
        user32.RegisterClassW(ctypes.byref(wc))

        if self._initial_anchor:
            self._anchor_x, self._anchor_y = float(self._initial_anchor[0]), float(self._initial_anchor[1])
        else:
            sw = user32.GetSystemMetrics(0)
            sh = user32.GetSystemMetrics(1)
            self._anchor_x = float(max(40, sw - 280))
            self._anchor_y = float(max(80, sh - self.H - 64))
        self._pos_x, self._pos_y = self._anchor_x, self._anchor_y

        hwnd = user32.CreateWindowExW(
            WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE | WS_EX_LAYERED,
            cls_name, "GrindOS Pet", WS_POPUP,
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
            user32.SetTimer(hwnd, self.TIMER_ID, 125, None)

        msg = MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))
