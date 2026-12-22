"""
Win32 Multi-Monitor & Idle Tracking Engine for GrindOS.

Features:
- Accurate DPI-aware monitor enumeration (handles negative virtual coords).
- Primary monitor (Monitor 1) priority: if Premiere Pro is visible on Monitor 1
  and a browser is focused on Monitor 2, Monitor 1's topmost real app window
  remains the tracked main task.
- System-wide idle detection using GetLastInputInfo + cursor position fallback.
- Browser tab/site extraction from window titles.
- Live monitor radar geometry snapshot (all visible app windows mapped to monitors).
- Optional on-demand ephemeral Monitor 1 screen peek (never saved to disk).
"""

from __future__ import annotations

import base64
import ctypes
import io
import os
import re
from ctypes import wintypes
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32
dwmapi = ctypes.windll.dwmapi
psapi = ctypes.windll.psapi

# Explicit 64-bit safe Win32 signatures (prevents HWND/HANDLE truncation on x64 Python)
user32.GetForegroundWindow.restype = wintypes.HWND
user32.IsWindow.argtypes = [wintypes.HWND]
user32.IsWindow.restype = wintypes.BOOL
user32.IsWindowVisible.argtypes = [wintypes.HWND]
user32.IsWindowVisible.restype = wintypes.BOOL
user32.IsIconic.argtypes = [wintypes.HWND]
user32.IsIconic.restype = wintypes.BOOL
user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetWindowLongW.restype = wintypes.LONG
user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
user32.GetWindowTextLengthW.restype = ctypes.c_int
user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetWindowTextW.restype = ctypes.c_int
user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetClassNameW.restype = ctypes.c_int
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.c_void_p]
user32.GetWindowThreadProcessId.restype = wintypes.DWORD
user32.GetCursorPos.argtypes = [ctypes.c_void_p]
user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.c_void_p]
user32.GetLastInputInfo.argtypes = [ctypes.c_void_p]
user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.c_void_p]
user32.GetMonitorInfoW.restype = wintypes.BOOL
user32.EnumDisplayMonitors.argtypes = [wintypes.HDC, ctypes.c_void_p, ctypes.c_void_p, wintypes.LPARAM]
user32.EnumDisplayMonitors.restype = wintypes.BOOL
user32.EnumWindows.argtypes = [ctypes.c_void_p, wintypes.LPARAM]
user32.EnumWindows.restype = wintypes.BOOL
kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.c_void_p]
kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.CloseHandle.restype = wintypes.BOOL
kernel32.GetTickCount.restype = wintypes.DWORD
dwmapi.DwmGetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
dwmapi.DwmGetWindowAttribute.restype = ctypes.HRESULT

# Enable Per-Monitor DPI awareness so coordinates match physical screens cleanly
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    try:
        user32.SetProcessDPIAware()
    except Exception:
        pass

MONITORINFOF_PRIMARY = 0x00000001
DWMWA_EXTENDED_FRAME_BOUNDS = 9
DWMWA_CLOAKED = 14
GWL_EXSTYLE = -20
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000
WS_EX_APPWINDOW = 0x00040000
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000

IGNORED_CLASSES = {
    "Progman",
    "WorkerW",
    "Shell_TrayWnd",
    "Shell_SecondaryTrayWnd",
    "NotifyIconOverflowWindow",
    "Windows.UI.Core.CoreWindow",
    "ApplicationFrameWindow",  # handled carefully below
    "TaskListThumbnailWnd",
    "MultitaskingViewFrame",
    "ForegroundStaging",
    "EdgeUiInputTopWndClass",
    "EdgeUiInputWndClass",
    "TopLevelWindowForOverflowXamlIsland",
    "XamlExplorerHostIslandWindow",
    "NarratorHelperWindow",
}

IGNORED_PROCESSES = {
    "searchhost.exe",
    "startmenuexperiencehost.exe",
    "shellexperiencehost.exe",
    "textinputhost.exe",
    "lockapp.exe",
    "dwm.exe",
    "applicationframehost.exe",
    "systemsettings.exe",
}

BROWSER_PROCESSES = {
    "chrome.exe": "Google Chrome",
    "msedge.exe": "Microsoft Edge",
    "brave.exe": "Brave Browser",
    "firefox.exe": "Firefox",
    "opera.exe": "Opera",
    "opera_gx.exe": "Opera GX",
    "vivaldi.exe": "Vivaldi",
    "arc.exe": "Arc Browser",
    "zen.exe": "Zen Browser",
    "chromium.exe": "Chromium",
}

FRIENDLY_APP_NAMES = {
    "adobe premiere pro.exe": "Premiere Pro",
    "afterfx.exe": "After Effects",
    "photoshop.exe": "Photoshop",
    "illustrator.exe": "Illustrator",
    "adobe audition.exe": "Audition",
    "adobe media encoder.exe": "Media Encoder",
    "resolve.exe": "DaVinci Resolve",
    "blender.exe": "Blender",
    "code.exe": "VS Code",
    "cursor.exe": "Cursor IDE",
    "antigravity.exe": "Antigravity",
    "antigravity ide.exe": "Antigravity IDE",
    "windsurf.exe": "Windsurf",
    "zed.exe": "Zed Editor",
    "warp.exe": "Warp Terminal",
    "pycharm64.exe": "PyCharm",
    "idea64.exe": "IntelliJ IDEA",
    "webstorm64.exe": "WebStorm",
    "rider64.exe": "Rider",
    "devenv.exe": "Visual Studio",
    "windowsterminal.exe": "Windows Terminal",
    "powershell.exe": "PowerShell",
    "pwsh.exe": "PowerShell",
    "cmd.exe": "Command Prompt",
    "figma.exe": "Figma",
    "notion.exe": "Notion",
    "obsidian.exe": "Obsidian",
    "winword.exe": "Microsoft Word",
    "excel.exe": "Microsoft Excel",
    "powerpnt.exe": "PowerPoint",
    "onenote.exe": "OneNote",
    "discord.exe": "Discord",
    "spotify.exe": "Spotify",
    "spotifast.exe": "SpotiFast",
    "vlc.exe": "VLC Player",
    "steam.exe": "Steam",
    "steamwebhelper.exe": "Steam",
    "epicgameslauncher.exe": "Epic Games",
    "explorer.exe": "File Explorer",
    "notepad.exe": "Notepad",
    "notepad++.exe": "Notepad++",
    "slack.exe": "Slack",
    "teams.exe": "Microsoft Teams",
    "ms-teams.exe": "Microsoft Teams",
    "zoom.exe": "Zoom",
    "whatsapp.exe": "WhatsApp",
    "telegram.exe": "Telegram",
    "obs64.exe": "OBS Studio",
    "capcut.exe": "CapCut",
    "affinityphoto2.exe": "Affinity Photo",
    "affinitydesigner2.exe": "Affinity Designer",
    "sublime_text.exe": "Sublime Text",
    "taskmgr.exe": "Task Manager",
    "calc.exe": "Calculator",
    "calculatorapp.exe": "Calculator",
    "chrome.exe": "Google Chrome",
    "msedge.exe": "Microsoft Edge",
    "brave.exe": "Brave Browser",
    "firefox.exe": "Firefox",
    "opera.exe": "Opera",
    "vivaldi.exe": "Vivaldi",
    "arc.exe": "Arc Browser",
}

SITE_PATTERNS: List[Tuple[str, str]] = [
    (r"\byoutube\b", "YouTube"),
    (r"\bgithub\b", "GitHub"),
    (r"\bgitlab\b", "GitLab"),
    (r"\bstack ?overflow\b", "Stack Overflow"),
    (r"\breddit\b", "Reddit"),
    (r"\bchatgpt\b|\bopenai\b", "ChatGPT"),
    (r"\bclaude\b", "Claude"),
    (r"\bgemini\b", "Gemini"),
    (r"\bfigma\b", "Figma"),
    (r"\bnotion\b", "Notion"),
    (r"\bnetflix\b", "Netflix"),
    (r"\btwitch\b", "Twitch"),
    (r"\binstagram\b", "Instagram"),
    (r"\btiktok\b", "TikTok"),
    (r"\bfacebook\b", "Facebook"),
    (r"\bx\.com\b|\btwitter\b|\b/ x$", "X / Twitter"),
    (r"\blinkedin\b", "LinkedIn"),
    (r"\bgoogle docs\b", "Google Docs"),
    (r"\bgoogle sheets\b", "Google Sheets"),
    (r"\bgoogle slides\b", "Google Slides"),
    (r"\bgoogle drive\b", "Google Drive"),
    (r"\bgmail\b", "Gmail"),
    (r"\bcanva\b", "Canva"),
    (r"\blocalhost\b|127\.0\.0\.1", "Localhost"),
    (r"\bmdn\b", "MDN Docs"),
    (r"\bdocumentation\b|\bdocs\b", "Docs"),
    (r"\bspotify\b", "Spotify Web"),
    (r"\bdiscord\b", "Discord Web"),
    (r"\bwhatsapp\b", "WhatsApp Web"),
    (r"\bprime video\b", "Prime Video"),
    (r"\bcrunchyroll\b", "Crunchyroll"),
    (r"\bpinterest\b", "Pinterest"),
    (r"\bmedium\b", "Medium"),
    (r"\bwikipedia\b", "Wikipedia"),
    (r"\bamazon\b", "Amazon"),
    (r"\benvato\b|\bartlist\b|\bstoryblocks\b|\bmotion array\b", "Stock Media"),
    (r"\bframe\.io\b", "Frame.io"),
    (r"\bvimeo\b", "Vimeo"),
    (r"\bbehance\b|\bdribbble\b", "Design Inspo"),
]


class RECT(ctypes.Structure):
    _fields_ = [
        ("left", wintypes.LONG),
        ("top", wintypes.LONG),
        ("right", wintypes.LONG),
        ("bottom", wintypes.LONG),
    ]


class POINT(ctypes.Structure):
    _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]


class MONITORINFOEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", RECT),
        ("rcWork", RECT),
        ("dwFlags", wintypes.DWORD),
        ("szDevice", wintypes.WCHAR * 32),
    ]


class LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]


MonitorEnumProc = ctypes.WINFUNCTYPE(
    wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC, ctypes.POINTER(RECT), wintypes.LPARAM
)
WndEnumProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)


@dataclass
class MonitorInfo:
    device: str
    index: int  # 1-based, primary is always 1
    is_primary: bool
    left: int
    top: int
    right: int
    bottom: int

    @property
    def width(self) -> int:
        return self.right - self.left

    @property
    def height(self) -> int:
        return self.bottom - self.top

    @property
    def label(self) -> str:
        return f"MON {self.index}"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "device": self.device,
            "index": self.index,
            "label": self.label,
            "is_primary": self.is_primary,
            "left": self.left,
            "top": self.top,
            "right": self.right,
            "bottom": self.bottom,
            "width": self.width,
            "height": self.height,
        }


@dataclass
class WindowInfo:
    hwnd: int
    pid: int
    process_name: str
    app_name: str
    title: str
    site_label: str
    class_name: str
    left: int
    top: int
    right: int
    bottom: int
    monitor_device: str
    monitor_label: str
    is_foreground: bool
    is_self: bool
    z_index: int
    coverage_ratio: float = 0.0

    @property
    def display_key(self) -> str:
        if self.site_label:
            return f"{self.process_name.lower()}::{self.site_label.lower()}"
        return self.process_name.lower()

    @property
    def display_name(self) -> str:
        if self.site_label:
            return f"{self.app_name} · {self.site_label}"
        return self.app_name

    def to_dict(self) -> Dict[str, Any]:
        return {
            "hwnd": self.hwnd,
            "pid": self.pid,
            "process_name": self.process_name,
            "app_name": self.app_name,
            "display_name": self.display_name,
            "display_key": self.display_key,
            "site_label": self.site_label,
            "title": self.title[:160],
            "left": self.left,
            "top": self.top,
            "right": self.right,
            "bottom": self.bottom,
            "monitor_device": self.monitor_device,
            "monitor_label": self.monitor_label,
            "is_foreground": self.is_foreground,
            "is_self": self.is_self,
            "z_index": self.z_index,
            "coverage_ratio": round(self.coverage_ratio, 3),
        }


def _rect_intersection_area(a: Tuple[int, int, int, int], b: Tuple[int, int, int, int]) -> int:
    ix0 = max(a[0], b[0])
    iy0 = max(a[1], b[1])
    ix1 = min(a[2], b[2])
    iy1 = min(a[3], b[3])
    if ix1 <= ix0 or iy1 <= iy0:
        return 0
    return (ix1 - ix0) * (iy1 - iy0)


def _get_window_rect(hwnd: int) -> Tuple[int, int, int, int]:
    rect = RECT()
    hr = dwmapi.DwmGetWindowAttribute(
        wintypes.HWND(hwnd),
        wintypes.DWORD(DWMWA_EXTENDED_FRAME_BOUNDS),
        ctypes.byref(rect),
        ctypes.sizeof(rect),
    )
    if hr != 0:
        user32.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(rect))
    return (rect.left, rect.top, rect.right, rect.bottom)


def _is_window_cloaked(hwnd: int) -> bool:
    cloaked = wintypes.DWORD(0)
    hr = dwmapi.DwmGetWindowAttribute(
        wintypes.HWND(hwnd),
        wintypes.DWORD(DWMWA_CLOAKED),
        ctypes.byref(cloaked),
        ctypes.sizeof(cloaked),
    )
    return hr == 0 and cloaked.value != 0


def _get_window_title(hwnd: int) -> str:
    length = user32.GetWindowTextLengthW(wintypes.HWND(hwnd))
    if length <= 0:
        return ""
    buf = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(wintypes.HWND(hwnd), buf, length + 1)
    return buf.value.strip()


def _get_class_name(hwnd: int) -> str:
    buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(wintypes.HWND(hwnd), buf, 256)
    return buf.value


def _get_process_name(pid: int) -> str:
    if pid <= 0:
        return ""
    hproc = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not hproc:
        return ""
    try:
        size = wintypes.DWORD(512)
        buf = ctypes.create_unicode_buffer(size.value)
        if kernel32.QueryFullProcessImageNameW(hproc, 0, buf, ctypes.byref(size)):
            return os.path.basename(buf.value)
    finally:
        kernel32.CloseHandle(hproc)
    return ""


def _friendly_app_name(process_name: str, title: str = "") -> str:
    low = process_name.lower()
    if low in FRIENDLY_APP_NAMES:
        return FRIENDLY_APP_NAMES[low]
    if not low:
        return title[:28] if title else "Desktop"
    stem = os.path.splitext(process_name)[0]
    stem = re.sub(r"[_\-.]+", " ", stem).strip()
    if stem.lower() == stem:
        stem = stem.title()
    return stem or process_name


INCOGNITO_TITLE_RE = re.compile(
    r"("
    r"\bincognito\b"
    r"|\binprivate\b"
    r"|\bprivate browsing\b"
    r"|\bprivate window\b"
    r"|\bprivate tab\b"
    r"|\bnew private\b"
    r"|\btor window\b"
    r"|\bwith tor\b"
    r"|\(private\)"
    r"|\[private\]"
    r"|^\s*private\s*[-—–|]"
    r"|[-—–|]\s*private\s*(?:[-—–|]|$)"
    r")",
    flags=re.IGNORECASE,
)

_PRIVATE_BTN_RE = re.compile(
    r"^(incognito|inprivate|private|private window|private mode|private tab|tor|tor window|new private window|you've gone incognito)(\s*\(\d+\)|\s*[-—].*)?$",
    flags=re.IGNORECASE,
)

_UIA_DOCUMENT = 50030
_UIA_BUTTON = 50000
_UIA_IMAGE = 50006
_UIA_MENUITEM = 50011
_UIA_TEXT = 50020
_UIA_GROUP = 50026
_UIA_TITLEBAR = 50037


class _UIAInspector:
    """Zero-dependency pure-ctypes Windows UI Automation inspector for Chromium Incognito/Private buttons."""

    def __init__(self):
        self._ready = False
        self._failed = False
        self._uia = None
        self._walker = None
        self._tid = None
        self._ole32 = None
        self._oleaut32 = None

    def _ensure_init(self) -> bool:
        import threading
        cur_tid = threading.get_ident()
        if self._ready and self._tid == cur_tid:
            return True
        if self._failed and self._tid == cur_tid:
            return False
        self._tid = cur_tid
        self._ready = False
        self._failed = False
        try:
            import uuid
            ole32 = ctypes.windll.ole32
            oleaut32 = ctypes.windll.oleaut32

            class GUID(ctypes.Structure):
                _fields_ = [
                    ("Data1", wintypes.DWORD),
                    ("Data2", wintypes.WORD),
                    ("Data3", wintypes.WORD),
                    ("Data4", ctypes.c_ubyte * 8),
                ]

            def make_guid(s: str) -> GUID:
                g = GUID()
                ctypes.memmove(ctypes.byref(g), uuid.UUID(s).bytes_le, 16)
                return g

            ole32.CoInitializeEx.argtypes = [ctypes.c_void_p, wintypes.DWORD]
            ole32.CoInitializeEx.restype = ctypes.c_long
            ole32.CoCreateInstance.argtypes = [
                ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD,
                ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p),
            ]
            ole32.CoCreateInstance.restype = ctypes.c_long
            oleaut32.SysFreeString.argtypes = [ctypes.c_void_p]

            # COINIT_MULTITHREADED (0); ignore RPC_E_CHANGED_MODE (0x80010106) if STA already set
            ole32.CoInitializeEx(None, 0)
            clsid = make_guid("{FF48DBA4-60EF-4201-AA87-54103EEF594E}")
            iid = make_guid("{30CBE57D-D9D0-452A-AB13-7AC5AC4825EE}")
            uia = ctypes.c_void_p()
            hr = ole32.CoCreateInstance(ctypes.byref(clsid), None, 1, ctypes.byref(iid), ctypes.byref(uia))
            if hr != 0 or not uia.value:
                self._failed = True
                return False
            walker = ctypes.c_void_p()
            hr_w = self._vcall(uia, 14, ctypes.c_long, [ctypes.POINTER(ctypes.c_void_p)], ctypes.byref(walker))
            if hr_w != 0 or not walker.value:
                self._vcall(uia, 2, wintypes.ULONG, [])
                self._failed = True
                return False
            self._ole32 = ole32
            self._oleaut32 = oleaut32
            self._uia = uia
            self._walker = walker
            self._ready = True
            return True
        except Exception:
            self._failed = True
            return False

    @staticmethod
    def _vcall(obj_ptr, idx, restype, argtypes, *args):
        vtbl = ctypes.cast(obj_ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        return ctypes.WINFUNCTYPE(restype, ctypes.c_void_p, *argtypes)(vtbl[idx])(obj_ptr, *args)

    def _el_name(self, el) -> str:
        bstr = ctypes.c_void_p()
        hr = self._vcall(el, 23, ctypes.c_long, [ctypes.POINTER(ctypes.c_void_p)], ctypes.byref(bstr))
        if hr != 0 or not bstr.value:
            return ""
        try:
            return ctypes.wstring_at(bstr.value)
        finally:
            self._oleaut32.SysFreeString(bstr)

    def _el_type(self, el) -> int:
        ct = ctypes.c_int(0)
        hr = self._vcall(el, 21, ctypes.c_long, [ctypes.POINTER(ctypes.c_int)], ctypes.byref(ct))
        return ct.value if hr == 0 else 0

    def _release(self, ptr):
        if ptr and ptr.value:
            try:
                self._vcall(ptr, 2, wintypes.ULONG, [])
            except Exception:
                pass

    def is_private_browser_hwnd(self, hwnd: int, max_nodes: int = 350, max_depth: int = 10) -> bool:
        """Inspect browser chrome (skipping webpage Document!) for Incognito/Private/InPrivate buttons or name."""
        if not self._ensure_init():
            return False
        root = ctypes.c_void_p()
        try:
            hr = self._vcall(
                self._uia, 6, ctypes.c_long,
                [wintypes.HWND, ctypes.POINTER(ctypes.c_void_p)],
                wintypes.HWND(hwnd), ctypes.byref(root),
            )
            if hr != 0 or not root.value:
                return False

            root_name = self._el_name(root)
            if root_name and INCOGNITO_TITLE_RE.search(root_name):
                self._release(root)
                return True

            # Fast shallow BFS strictly across browser UI chrome (skips webpage Document nodes!)
            queue: List[Tuple[ctypes.c_void_p, int]] = [(root, 0)]
            visited = 0
            found = False
            while queue and visited < max_nodes:
                cur, depth = queue.pop(0)
                visited += 1
                try:
                    ctype = self._el_type(cur)
                    if depth > 0 and ctype == _UIA_DOCUMENT:
                        continue
                    if depth > 0 and ctype in (_UIA_BUTTON, _UIA_MENUITEM, _UIA_TEXT, _UIA_IMAGE, _UIA_TITLEBAR):
                        nm = (self._el_name(cur) or "").strip()
                        if nm and _PRIVATE_BTN_RE.match(nm):
                            found = True
                            break
                    if depth < max_depth:
                        child = ctypes.c_void_p()
                        hr_c = self._vcall(
                            self._walker, 4, ctypes.c_long,
                            [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)],
                            cur, ctypes.byref(child),
                        )
                        while hr_c == 0 and child.value and (visited + len(queue)) < max_nodes:
                            queue.append((child, depth + 1))
                            nxt = ctypes.c_void_p()
                            hr_n = self._vcall(
                                self._walker, 6, ctypes.c_long,
                                [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)],
                                child, ctypes.byref(nxt),
                            )
                            if hr_n != 0 or not nxt.value:
                                break
                            child = nxt
                finally:
                    self._release(cur)
            for rem, _ in queue:
                self._release(rem)
            return found
        except Exception:
            self._release(root)
            return False


def is_incognito_window(process_name: str, title: str) -> bool:
    """Return True if this browser window title indicates an Incognito / InPrivate / Private tab."""
    low_proc = (process_name or "").lower()
    if low_proc not in BROWSER_PROCESSES:
        return False
    return bool(INCOGNITO_TITLE_RE.search((title or "").strip()))


def extract_site_label(process_name: str, title: str) -> str:
    """If the window belongs to a browser, identify the active site/tab cleanly."""
    low_proc = process_name.lower()
    if low_proc not in BROWSER_PROCESSES:
        return ""
    if not title or is_incognito_window(process_name, title):
        return ""

    # Strip trailing browser name (" - Google Chrome", " — Mozilla Firefox", etc.)
    cleaned = re.sub(
        r"\s*[-—–]\s*(Google Chrome|Microsoft Edge|Brave|Mozilla Firefox|Firefox|Opera GX|Opera|Vivaldi|Arc|Chromium).*$",
        "",
        title,
        flags=re.IGNORECASE,
    ).strip()

    low_title = cleaned.lower()
    # Ignore empty/new tab labels
    if low_title in ("new tab", "untitled", "start page", "home", ""):
        return "New Tab"

    for pattern, label in SITE_PATTERNS:
        if re.search(pattern, low_title, flags=re.IGNORECASE):
            return label

    # Fallback: take short meaningful suffix after last separator if any
    parts = re.split(r"\s[-—|•·]\s", cleaned)
    if len(parts) > 1 and 2 <= len(parts[-1].strip()) <= 24:
        return parts[-1].strip()
    return cleaned[:24].strip() if len(cleaned) > 24 else cleaned


class Win32Tracker:
    """Tracks monitors, active windows (with Monitor 1 priority), and idle state."""

    def __init__(self, self_title_marker: str = "GrindOS"):
        self.self_pid = os.getpid()
        self.self_title_marker = self_title_marker
        self._last_cursor: Optional[Tuple[int, int]] = None
        self._last_cursor_move_tick: int = kernel32.GetTickCount()
        self._proc_cache: Dict[int, str] = {}
        self.last_incognito_detected: bool = False
        self._private_hwnds: set = set()
        self._uia_check_cache: Dict[int, Tuple[float, bool]] = {}
        self._uia = _UIAInspector()

    def _is_private_hwnd(self, hwnd: int, low_proc: str, title: str) -> bool:
        """
        3-layer Incognito / Private detection for Chrome, Brave, Edge, Firefox, Opera, etc.:
          1. Sticky HWND memory (once a window is seen as Private/Incognito, navigating to e.g.
             'CarWale - Brave' NEVER leaks tracking for that window!)
          2. Comprehensive title regex ('New Private Tab - Brave', '- Private -', 'Incognito', etc.)
          3. Fast UI Automation chrome inspection (finds Chrome 'Incognito' / Brave 'Private' /
             Edge 'InPrivate' toolbar pill button even if GrindOS started AFTER opening the site!)
        """
        if low_proc not in BROWSER_PROCESSES:
            return False
        if hwnd in self._private_hwnds:
            return True
        if is_incognito_window(low_proc, title):
            self._private_hwnds.add(hwnd)
            return True
        import time as _time
        now = _time.monotonic()
        cached = self._uia_check_cache.get(hwnd)
        if cached and (now - cached[0]) < 2.5:
            return cached[1]
        is_priv = self._uia.is_private_browser_hwnd(hwnd)
        self._uia_check_cache[hwnd] = (now, is_priv)
        if is_priv:
            self._private_hwnds.add(hwnd)
        return is_priv

    def get_monitors(self) -> List[MonitorInfo]:
        raw: List[Tuple[str, bool, int, int, int, int]] = []

        def callback(hmon, hdc, lprect, lparam):
            try:
                mi = MONITORINFOEXW()
                mi.cbSize = ctypes.sizeof(MONITORINFOEXW)
                if user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
                    r = mi.rcMonitor
                    raw.append(
                        (
                            mi.szDevice,
                            bool(mi.dwFlags & MONITORINFOF_PRIMARY),
                            int(r.left),
                            int(r.top),
                            int(r.right),
                            int(r.bottom),
                        )
                    )
            except Exception:
                pass
            return True

        cb_ref = MonitorEnumProc(callback)
        user32.EnumDisplayMonitors(None, None, cb_ref, 0)

        # Sort so Primary is always Monitor 1, then left-to-right, top-to-bottom
        raw.sort(key=lambda m: (not m[1], m[2], m[3]))

        monitors = [
            MonitorInfo(
                device=dev,
                index=idx + 1,
                is_primary=is_prim,
                left=left,
                top=top,
                right=right,
                bottom=bottom,
            )
            for idx, (dev, is_prim, left, top, right, bottom) in enumerate(raw)
        ]
        if not monitors:
            # Fallback if Win32 returns empty
            monitors.append(MonitorInfo("\\\\.\\DISPLAY1", 1, True, 0, 0, 1920, 1080))
        return monitors

    def get_idle_seconds(self) -> float:
        """
        Return seconds since last keyboard/mouse input using GetLastInputInfo,
        cross-checked with live cursor position delta.
        """
        now_tick = kernel32.GetTickCount() & 0xFFFFFFFF

        # Check cursor movement explicitly
        pt = POINT()
        if user32.GetCursorPos(ctypes.byref(pt)):
            cur = (pt.x, pt.y)
            if self._last_cursor is None or cur != self._last_cursor:
                self._last_cursor = cur
                self._last_cursor_move_tick = now_tick

        cursor_idle_ms = (now_tick - self._last_cursor_move_tick) & 0xFFFFFFFF

        # Check system-wide last input (keyboard + mouse buttons + wheel + move)
        lii = LASTINPUTINFO()
        lii.cbSize = ctypes.sizeof(LASTINPUTINFO)
        input_idle_ms = cursor_idle_ms
        if user32.GetLastInputInfo(ctypes.byref(lii)):
            input_idle_ms = (now_tick - (lii.dwTime & 0xFFFFFFFF)) & 0xFFFFFFFF

        # Use the smaller idle time so either keyboard typing OR cursor moving resets idle
        idle_ms = min(input_idle_ms, cursor_idle_ms)
        return max(0.0, idle_ms / 1000.0)

    def _get_cached_proc_name(self, pid: int) -> str:
        name = self._proc_cache.get(pid)
        if name is not None:
            return name
        name = _get_process_name(pid)
        if len(self._proc_cache) > 512:
            self._proc_cache.clear()
        if name:
            self._proc_cache[pid] = name
        return name

    def _pick_monitor(self, rect: Tuple[int, int, int, int], monitors: List[MonitorInfo]) -> Tuple[MonitorInfo, float]:
        best_mon = monitors[0]
        best_area = 0
        for m in monitors:
            area = _rect_intersection_area(rect, (m.left, m.top, m.right, m.bottom))
            if area > best_area:
                best_area = area
                best_mon = m
        mon_area = max(1, best_mon.width * best_mon.height)
        coverage = min(1.0, best_area / mon_area)
        return best_mon, coverage

    def list_visible_windows(self, monitors: List[MonitorInfo]) -> List[WindowInfo]:
        fg_hwnd = int(user32.GetForegroundWindow() or 0)
        windows: List[WindowInfo] = []
        incognito_found = False
        z = 0

        def callback(hwnd, lparam):
            nonlocal z, incognito_found
            ihwnd = int(hwnd)
            if not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
                return True

            cls = _get_class_name(ihwnd)
            if cls in IGNORED_CLASSES and cls != "ApplicationFrameWindow":
                return True

            exstyle = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
            if (exstyle & WS_EX_TOOLWINDOW) and not (exstyle & WS_EX_APPWINDOW):
                return True

            if _is_window_cloaked(ihwnd):
                return True

            rect = _get_window_rect(ihwnd)
            w = rect[2] - rect[0]
            h = rect[3] - rect[1]
            if w < 120 or h < 90:
                return True

            title = _get_window_title(ihwnd)
            if not title:
                return True

            pid_dword = wintypes.DWORD(0)
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid_dword))
            pid = int(pid_dword.value)
            is_self = pid == self.self_pid

            proc_name = self._get_cached_proc_name(pid)
            low_proc = proc_name.lower()

            # Privacy: NEVER track Incognito / InPrivate / Private browsing windows,
            # and flag that an open private window was detected so the productivity timer pauses!
            if not is_self and self._is_private_hwnd(ihwnd, low_proc, title):
                incognito_found = True
                return True

            # Skip installer/setup temp stubs (e.g. GrindOS-Setup-v1.6.4.tmp)
            if not is_self and (low_proc.endswith(".tmp") or "grindos-setup-" in low_proc):
                return True

            # Skip Windows shell chrome / settings overlay processes
            if not is_self and low_proc in IGNORED_PROCESSES and cls != "ApplicationFrameWindow":
                return True
            if cls == "ApplicationFrameWindow" and low_proc == "applicationframehost.exe":
                # Keep UWP apps only if they have real titles
                if title in ("Settings", "Microsoft Store"):
                    return True

            mon, coverage = self._pick_monitor(rect, monitors)
            app_name = "GrindOS" if is_self else _friendly_app_name(proc_name, title)
            site_label = "" if is_self else extract_site_label(proc_name, title)

            windows.append(
                WindowInfo(
                    hwnd=ihwnd,
                    pid=pid,
                    process_name="GrindOS.exe" if is_self else proc_name,
                    app_name=app_name,
                    title=title,
                    site_label=site_label,
                    class_name=cls,
                    left=rect[0],
                    top=rect[1],
                    right=rect[2],
                    bottom=rect[3],
                    monitor_device=mon.device,
                    monitor_label=mon.label,
                    is_foreground=(ihwnd == fg_hwnd),
                    is_self=is_self,
                    z_index=z,
                    coverage_ratio=coverage,
                )
            )
            z += 1
            return True

        cb_ref = WndEnumProc(callback)
        user32.EnumWindows(cb_ref, 0)
        # Prune closed window handles so memory stays tiny
        if self._private_hwnds:
            self._private_hwnds = {h for h in self._private_hwnds if user32.IsWindow(h)}
        if len(self._uia_check_cache) > 64:
            self._uia_check_cache = {h: v for h, v in self._uia_check_cache.items() if user32.IsWindow(h)}
        self.last_incognito_detected = incognito_found
        return windows

    @staticmethod
    def _is_blacklisted(w: WindowInfo, blacklisted_apps: Optional[List[str]]) -> bool:
        if not blacklisted_apps:
            return False
        low_proc = (w.process_name or "").lower()
        low_name = (w.app_name or "").lower()
        low_disp = (w.display_name or "").lower()
        for entry in blacklisted_apps:
            pat = str(entry or "").strip().lower()
            if not pat:
                continue
            if pat == low_proc or pat in low_proc or pat == low_name or pat in low_name or pat in low_disp:
                return True
        return False

    def snapshot(
        self,
        primary_monitor_device: str = "",
        monitor_mode: str = "primary_only",
        track_self: bool = False,
        blacklisted_apps: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """
        Capture current multi-monitor window state + idle seconds.

        In `primary_only` mode:
        - Always prefer the topmost real app window on the designated Main Monitor (Monitor 1).
        - If the user clicks on Chrome/Discord on Monitor 2 while Premiere Pro is visible on Monitor 1,
          Premiere Pro remains `tracked_window`, while Chrome appears in `secondary_windows` as ignored!
        - Any app matching `blacklisted_apps` is completely skipped from tracking so GrindOS
          falls through to the next visible window underneath (e.g. a PDF reader behind a browser).
        """
        monitors = self.get_monitors()
        idle_sec = self.get_idle_seconds()
        windows = self.list_visible_windows(monitors)
        incognito_active = bool(self.last_incognito_detected)

        # Resolve target main monitor
        target_mon = monitors[0]
        if primary_monitor_device:
            for m in monitors:
                if m.device == primary_monitor_device:
                    target_mon = m
                    break

        fg_window = next((w for w in windows if w.is_foreground), None)
        is_viewing_tracker = bool(fg_window and fg_window.is_self)

        # Filter candidates (exclude self unless enabled)
        bl_set = [str(x).strip().lower() for x in (blacklisted_apps or []) if str(x).strip()]
        non_self = [w for w in windows if (track_self or not w.is_self)]

        # Check if a BLACKLISTED app is currently ON TOP of the tracked screen!
        # If so, STOP productive timer/XP/Pomodoro while returning its identity so it's tracked as UNPRODUCTIVE!
        blacklist_paused = False
        blacklisted_app_name = ""
        blacklisted_proc_name = ""
        blacklisted_key = ""
        if bl_set and non_self:
            if monitor_mode == "primary_only":
                raw_primary = [w for w in non_self if w.monitor_device == target_mon.device]
                if raw_primary:
                    top_primary = next((w for w in raw_primary if w.is_foreground), raw_primary[0])
                    if self._is_blacklisted(top_primary, bl_set):
                        blacklist_paused = True
                        blacklisted_app_name = top_primary.display_name
                        blacklisted_proc_name = top_primary.process_name
                        blacklisted_key = top_primary.display_key
            else:
                top_fg = next((w for w in non_self if w.is_foreground), non_self[0])
                if self._is_blacklisted(top_fg, bl_set):
                    blacklist_paused = True
                    blacklisted_app_name = top_fg.display_name
                    blacklisted_proc_name = top_fg.process_name
                    blacklisted_key = top_fg.display_key

        candidates = [w for w in non_self if not self._is_blacklisted(w, bl_set)]

        primary_windows = [w for w in candidates if w.monitor_device == target_mon.device]
        other_windows = [w for w in candidates if w.monitor_device != target_mon.device]

        tracked: Optional[WindowInfo] = None
        secondary_focus: Optional[WindowInfo] = None

        if incognito_active or blacklist_paused:
            # Stop tracking completely while an Incognito/Private window or main-screen Blacklisted app is open!
            tracked = None
            secondary_focus = None
        elif monitor_mode == "primary_only":
            # If the foreground real window is on Monitor 1, track it.
            # Otherwise (even if foreground is on Monitor 2!), track the topmost window on Monitor 1.
            if primary_windows:
                fg_on_primary = next((w for w in primary_windows if w.is_foreground), None)
                tracked = fg_on_primary if fg_on_primary else primary_windows[0]
            # Show what's active/topmost on secondary monitor for transparency
            if other_windows:
                fg_on_other = next((w for w in other_windows if w.is_foreground), None)
                secondary_focus = fg_on_other if fg_on_other else other_windows[0]
        else:
            # Track active foreground window across any monitor
            fg_real = next((w for w in candidates if w.is_foreground), None)
            tracked = fg_real if fg_real else (candidates[0] if candidates else None)
            if other_windows and tracked and tracked.monitor_device == target_mon.device:
                secondary_focus = other_windows[0]

        # Build compact radar representation (top 3 windows per monitor)
        radar_windows: List[Dict[str, Any]] = []
        per_mon_counts: Dict[str, int] = {}
        for w in windows:
            cnt = per_mon_counts.get(w.monitor_device, 0)
            if cnt >= 4:
                continue
            per_mon_counts[w.monitor_device] = cnt + 1
            wd = w.to_dict()
            wd["is_tracked"] = bool(tracked and w.hwnd == tracked.hwnd)
            wd["is_blacklisted"] = bool(self._is_blacklisted(w, bl_set))
            wd["is_ignored"] = bool(
                wd["is_blacklisted"]
                or (
                    monitor_mode == "primary_only"
                    and not w.is_self
                    and w.monitor_device != target_mon.device
                )
            )
            radar_windows.append(wd)

        return {
            "monitors": [m.to_dict() for m in monitors],
            "target_monitor": target_mon.to_dict(),
            "idle_seconds": round(idle_sec, 2),
            "tracked_window": tracked.to_dict() if tracked else None,
            "secondary_window": secondary_focus.to_dict() if secondary_focus else None,
            "foreground_on_secondary": bool(
                fg_window
                and not fg_window.is_self
                and fg_window.monitor_device != target_mon.device
            ),
            "is_viewing_tracker": is_viewing_tracker,
            "incognito_active": incognito_active,
            "blacklist_paused": blacklist_paused,
            "blacklisted_app_name": blacklisted_app_name,
            "blacklisted_proc_name": blacklisted_proc_name,
            "blacklisted_key": blacklisted_key,
            "radar_windows": radar_windows,
            "monitor_mode": monitor_mode,
        }

    def get_spotify_status(self) -> Dict[str, Any]:
        """
        Zero-dependency Spotify & SpotiFast now-playing detector via Win32 window title.
        Supports both official `Spotify.exe` and lightweight `SpotiFast.exe`.
        """
        result: Dict[str, Any] = {
            "running": False,
            "playing": False,
            "source": "",
            "artist": "",
            "title": "",
            "display": "",
        }
        found: List[Tuple[str, str]] = []

        def cb(hwnd, lparam):
            if not user32.IsWindowVisible(hwnd):
                return True
            title = _get_window_title(int(hwnd))
            if not title:
                return True
            pid_dw = wintypes.DWORD(0)
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid_dw))
            pname = self._get_cached_proc_name(int(pid_dw.value)).lower()
            tlow = title.lower()
            if pname == "spotify.exe":
                found.append(("Spotify", title))
            elif "spotifast" in pname or "spotifast" in tlow:
                found.append(("SpotiFast", title))
            return True

        try:
            cb_ref = WndEnumProc(cb)
            user32.EnumWindows(cb_ref, 0)
        except Exception:
            return result

        if not found:
            return result

        result["running"] = True
        result["source"] = found[0][0]
        idle_titles = {"spotify", "spotify free", "spotify premium", "spotifast", "drag", "advertisement", "paused", "nothing playing"}
        for src, t in found:
            cleaned = t.replace(" - SpotiFast", "").replace(" | SpotiFast", "").replace(" — SpotiFast", "").strip()
            low = cleaned.lower()
            if not cleaned or low in idle_titles:
                continue
            if " - " in cleaned:
                artist, song = cleaned.split(" - ", 1)
                result["playing"] = True
                result["source"] = src
                result["artist"] = artist.strip()
                result["title"] = song.strip()
                result["display"] = cleaned
                return result
            if src == "SpotiFast":
                result["playing"] = True
                result["source"] = src
                result["artist"] = "SpotiFast"
                result["title"] = cleaned
                result["display"] = cleaned
                return result
        return result

    def media_control(self, action: str) -> bool:
        """Send global media key for Spotify / Windows media control."""
        VK_MAP = {
            "prev": 0xB1,      # VK_MEDIA_PREV_TRACK
            "play_pause": 0xB3,  # VK_MEDIA_PLAY_PAUSE
            "next": 0xB0,      # VK_MEDIA_NEXT_TRACK
        }
        vk = VK_MAP.get(action)
        if not vk:
            return False
        KEYEVENTF_KEYUP = 0x0002
        try:
            user32.keybd_event(vk, 0, 0, 0)
            user32.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)
            return True
        except Exception:
            return False

    def capture_monitor_preview(self, monitor_device: str = "", max_width: int = 480) -> Optional[str]:
        """On-demand ephemeral Monitor 1 snapshot as JPEG data URL (never written to disk)."""
        try:
            from PIL import ImageGrab
        except Exception:
            return None

        monitors = self.get_monitors()
        target = monitors[0]
        if monitor_device:
            for m in monitors:
                if m.device == monitor_device:
                    target = m
                    break

        try:
            img = ImageGrab.grab(
                bbox=(target.left, target.top, target.right, target.bottom),
                all_screens=True,
            )
            w, h = img.size
            if w > max_width:
                ratio = max_width / float(w)
                img = img.resize((max_width, max(1, int(h * ratio))))
            buf = io.BytesIO()
            img.convert("RGB").save(buf, format="JPEG", quality=62)
            encoded = base64.b64encode(buf.getvalue()).decode("ascii")
            return f"data:image/jpeg;base64,{encoded}"
        except Exception:
            return None
