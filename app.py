"""
GrindOS — Retro-Modern Gamified PC Productivity Tracker
Main desktop entry point powered by pywebview (WebView2) + Win32 ctypes engine.
"""

from __future__ import annotations

import datetime as dt
import os
import sys
import threading
import time
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional

import webview

APP_VERSION = "2.2.2"
BASE_DIR = Path(__file__).parent
BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", BASE_DIR))
EXPORT_DIR = (
    Path(os.environ.get("APPDATA") or Path.home()) / "GrindOS" / "data"
    if getattr(sys, "frozen", False)
    else BASE_DIR / "data"
)
sys.path.insert(0, str(BASE_DIR))

from database import GrindDatabase, combo_info, level_progress
from logger import GrindLogger
from overlays import MiniHudWidget, TrophyPopup
from pet_overlay import PetOverlay
from quotes import QuoteManager
from tracker import Win32Tracker
from tray import SystemTray


class SessionStats:
    """Tracks the current active work session for the Chill Mode RPG summary."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.started_at = dt.datetime.now().isoformat(timespec="seconds")
        self.productive_sec = 0.0
        self.neutral_sec = 0.0
        self.unproductive_sec = 0.0
        self.idle_sec = 0.0
        self.xp_earned = 0.0
        self.coins_earned = 0.0
        self.best_combo_sec = 0.0
        self.app_times: Counter = Counter()

    def record(self, state: str, category: str, app_name: str, dt_sec: float, xp: float, coins: float, combo_s: float):
        if state == "idle":
            self.idle_sec += dt_sec
        elif state == "active":
            self.app_times[app_name] += dt_sec
            if category == "productive":
                self.productive_sec += dt_sec
            elif category == "neutral":
                self.neutral_sec += dt_sec
            else:
                self.unproductive_sec += dt_sec
        self.xp_earned += xp
        self.coins_earned += coins
        self.best_combo_sec = max(self.best_combo_sec, combo_s)

    def to_summary(self) -> Dict[str, Any]:
        total = self.productive_sec + self.neutral_sec + self.unproductive_sec + self.idle_sec
        ratio = (self.productive_sec / total) if total > 0 else 0.0
        if ratio >= 0.88 and self.productive_sec >= 300:
            grade = "S+"
        elif ratio >= 0.78:
            grade = "S"
        elif ratio >= 0.65:
            grade = "A"
        elif ratio >= 0.50:
            grade = "B"
        elif ratio >= 0.30:
            grade = "C"
        else:
            grade = "D"
        top_app = self.app_times.most_common(1)[0][0] if self.app_times else "None"
        return {
            "started_at": self.started_at,
            "ended_at": dt.datetime.now().isoformat(timespec="seconds"),
            "productive_sec": round(self.productive_sec, 1),
            "neutral_sec": round(self.neutral_sec, 1),
            "unproductive_sec": round(self.unproductive_sec, 1),
            "idle_sec": round(self.idle_sec, 1),
            "xp_earned": round(self.xp_earned, 1),
            "coins_earned": round(self.coins_earned, 1),
            "best_combo_sec": round(self.best_combo_sec, 1),
            "focus_pct": round(ratio * 100),
            "grade": grade,
            "top_app": top_app,
        }


class GrindEngine:
    """Coordinates background Win32 polling, idle threshold logic, and DB persistence."""

    def __init__(self, db: GrindDatabase, tracker: Win32Tracker, widget: Optional[MiniHudWidget] = None, popup: Optional[TrophyPopup] = None, quotes: Optional[QuoteManager] = None, pet: Optional[PetOverlay] = None, logger: Optional[GrindLogger] = None):
        self.db = db
        self.tracker = tracker
        self.widget = widget
        self.popup = popup
        self.pet = pet
        self.logger = logger or GrindLogger()
        self.quotes = quotes or QuoteManager(EXPORT_DIR / "quotes_cache.json")
        self._lock = threading.RLock()
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None

        settings = self.db.get_settings()
        self.work_mode: bool = bool(settings.get("start_in_work_mode", True))
        self.is_idle: bool = False
        self.focus_streak_sec: float = 0.0
        self.last_combo_mult: float = 1.0
        self.last_level: int = self.db.get_hud_quick_stats()["level"]
        self.last_active_app: Optional[Dict[str, Any]] = None
        self._idle_retro_applied: bool = False
        self._active_buffer: List[Dict[str, Any]] = []
        self._tick_count: int = 0
        self._quote_idx: int = 0
        self._last_quote_swap: float = time.monotonic()
        self._spotify_cache: Dict[str, Any] = {"running": False, "playing": False, "artist": "", "title": "", "display": ""}
        self._last_logged_state: str = ""
        self._last_logged_app: str = ""
        self._last_incognito_flag: bool = False
        self._last_blacklist_flag: bool = False
        # Customizable Pomodoro state machine (RESTORED from SQLite so restarts never lose a sprint!)
        pomo_w = max(25, min(120, int(settings.get("pomo_work_min", 50)))) * 60
        saved_phase = str(settings.get("pomo_saved_phase", "work"))
        saved_tot = settings.get("pomo_saved_total")
        saved_rem = settings.get("pomo_saved_remaining")
        self.pomo_phase: str = saved_phase if saved_phase in ("work", "break") else "work"
        self.pomo_running: bool = bool(settings.get("pomo_saved_running", self.work_mode))
        self.pomo_total_sec: float = float(saved_tot) if saved_tot else float(pomo_w)
        self.pomo_remaining_sec: float = float(saved_rem) if (saved_rem is not None and 0 < float(saved_rem) <= self.pomo_total_sec) else float(self.pomo_total_sec)
        self.pomo_idle_sec: float = 0.0
        self.pomo_warned: bool = False
        self.pomo_penalty_applied: bool = False
        self.update_info: Dict[str, Any] = {
            "available": False,
            "current_version": APP_VERSION,
            "version": APP_VERSION,
            "url": "https://github.com/Teeertho/GrindOS/releases/latest",
            "asset_url": "",
            "asset_name": "",
            "asset_size": 0,
            "notes": "",
        }
        self.update_state: Dict[str, Any] = {
            "status": "idle",  # 'idle' | 'checking' | 'downloading' | 'installing' | 'error'
            "progress": 0,
            "downloaded_mb": 0.0,
            "total_mb": 0.0,
            "error": "",
        }
        self.session = SessionStats()

        self._live_state: Dict[str, Any] = {}
        self._events: List[Dict[str, Any]] = []
        self.logger.log("SESSION", f"GrindOS v{APP_VERSION} engine initialized (work_mode={self.work_mode}, pomo={self.pomo_phase} {int(self.pomo_remaining_sec)}/{int(self.pomo_total_sec)}s)")
        threading.Thread(target=self._check_github_update, daemon=True, name="GrindUpdateCheck").start()

    @staticmethod
    def _ver_tuple(v: str):
        nums = []
        for p in str(v or "").lstrip("vV").strip().split("."):
            try:
                nums.append(int("".join(ch for ch in p if ch.isdigit()) or "0"))
            except Exception:
                nums.append(0)
        return tuple((nums + [0, 0, 0])[:3])

    def _check_github_update(self) -> Dict[str, Any]:
        self.update_state["status"] = "checking"
        self.update_state["error"] = ""
        try:
            import urllib.request, json as _json
            req = urllib.request.Request(
                "https://api.github.com/repos/Teeertho/GrindOS/releases/latest",
                headers={"User-Agent": f"GrindOS/{APP_VERSION}"},
            )
            with urllib.request.urlopen(req, timeout=8) as resp:
                data = _json.loads(resp.read().decode("utf-8"))
            tag = str(data.get("tag_name", "")).lstrip("vV").strip()
            url = str(data.get("html_url", "https://github.com/Teeertho/GrindOS/releases/latest"))
            notes = str(data.get("body", "") or "").strip()[:1800]
            asset_url, asset_name, asset_size = "", "", 0
            for a in (data.get("assets") or []):
                nm = str(a.get("name", ""))
                if nm.lower().endswith(".exe"):
                    asset_url = str(a.get("browser_download_url", ""))
                    asset_name = nm
                    asset_size = int(a.get("size", 0) or 0)
                    break
            is_newer = bool(tag and self._ver_tuple(tag) > self._ver_tuple(APP_VERSION))
            self.update_info = {
                "available": is_newer,
                "current_version": APP_VERSION,
                "version": tag or APP_VERSION,
                "url": url,
                "asset_url": asset_url,
                "asset_name": asset_name,
                "asset_size": asset_size,
                "notes": notes,
            }
            if is_newer:
                self.logger.log("UPDATE", f"New version available: v{tag} ({asset_name})")
                self._fire_popup("UPDATE AVAILABLE", f"GrindOS v{tag} ready!", "Open GrindOS to install", "boost", "compact")
            self.update_state["status"] = "idle"
            return dict(self.update_info)
        except Exception as exc:
            self.update_state["status"] = "idle"
            self.update_state["error"] = str(exc)
            return dict(self.update_info)

    def _build_updater_script(self, installer_path: Path, exe_path: Path) -> Path:
        import tempfile
        script_path = Path(tempfile.gettempdir()) / "grindos_apply_update.cmd"
        script = (
            "@echo off\r\n"
            "title GrindOS Auto-Updater\r\n"
            "ping -n 3 127.0.0.1 >nul\r\n"
            "taskkill /f /im GrindOS.exe >nul 2>&1\r\n"
            "ping -n 2 127.0.0.1 >nul\r\n"
            f'"{installer_path}" /SILENT /NORESTART /CLOSEAPPLICATIONS /SUPPRESSMSGBOXES\r\n'
            "ping -n 2 127.0.0.1 >nul\r\n"
            f'if exist "{exe_path}" start "" "{exe_path}"\r\n'
            f'del /f /q "{installer_path}" >nul 2>&1\r\n'
            '(goto) 2>nul & del "%~f0"\r\n'
        )
        script_path.write_text(script, encoding="utf-8")
        return script_path

    def start_seamless_update(self, quit_cb=None) -> Dict[str, Any]:
        if self.update_state.get("status") in ("downloading", "installing"):
            return {"ok": True, "state": dict(self.update_state)}
        info = dict(self.update_info)
        asset_url = info.get("asset_url", "")
        ver = info.get("version", "latest")
        if not info.get("available") or not asset_url:
            return {"ok": False, "error": "No installer asset found for this release."}

        def _worker():
            import subprocess, tempfile, urllib.request
            try:
                self.update_state.update({"status": "downloading", "progress": 0, "downloaded_mb": 0.0, "total_mb": round(info.get("asset_size", 0) / 1048576.0, 2), "error": ""})
                self.logger.log("UPDATE", f"Downloading {info.get('asset_name') or asset_url}...")
                dest = Path(tempfile.gettempdir()) / f"GrindOS-Update-v{ver}.exe"
                req = urllib.request.Request(asset_url, headers={"User-Agent": f"GrindOS/{APP_VERSION}"})
                with urllib.request.urlopen(req, timeout=30) as resp:
                    total = int(resp.headers.get("Content-Length") or info.get("asset_size") or 0)
                    done = 0
                    with open(dest, "wb") as out:
                        while True:
                            chunk = resp.read(131072)
                            if not chunk:
                                break
                            out.write(chunk)
                            done += len(chunk)
                            pct = int(min(99, (done / total) * 100)) if total > 0 else 50
                            self.update_state.update({
                                "progress": pct,
                                "downloaded_mb": round(done / 1048576.0, 2),
                                "total_mb": round(total / 1048576.0, 2) if total else 0.0,
                            })
                if not dest.exists() or dest.stat().st_size < 1_000_000:
                    raise RuntimeError("Downloaded installer file looks incomplete.")
                self.update_state.update({"status": "installing", "progress": 100})
                exe_path = Path(sys.executable) if getattr(sys, "frozen", False) else Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "GrindOS" / "GrindOS.exe"
                script_path = self._build_updater_script(dest, exe_path)
                self.logger.log("UPDATE", f"Download complete ({round(dest.stat().st_size / 1048576.0, 2)} MB). Launching updater & restarting...")
                CREATE_NEW_PROCESS_GROUP = 0x00000200
                DETACHED_PROCESS = 0x00000008
                subprocess.Popen(
                    ["cmd.exe", "/c", str(script_path)],
                    creationflags=CREATE_NEW_PROCESS_GROUP | DETACHED_PROCESS,
                    close_fds=True,
                )
                time.sleep(0.4)
                if quit_cb:
                    quit_cb()
                else:
                    os._exit(0)
            except Exception as exc:
                self.logger.log("UPDATE", f"Update failed: {exc}", level="ERROR")
                self.update_state.update({"status": "error", "error": str(exc)})

        threading.Thread(target=_worker, daemon=True, name="GrindSeamlessUpdate").start()
        return {"ok": True, "state": dict(self.update_state)}

    def save_pomo_state(self):
        try:
            self.db.update_settings({
                "pomo_saved_phase": self.pomo_phase,
                "pomo_saved_remaining": round(self.pomo_remaining_sec, 1),
                "pomo_saved_total": round(self.pomo_total_sec, 1),
                "pomo_saved_running": bool(self.pomo_running),
            })
        except Exception:
            pass

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        try:
            self._tick(0.0, time.time())
        except Exception:
            pass
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True, name="GrindTrackerLoop")
        self._thread.start()

    def stop(self):
        self._stop_event.set()
        if self._thread:
            self._thread.join(timeout=2.0)

    def _push_event(self, ev_type: str, payload: Dict[str, Any]):
        self._events.append({"type": ev_type, "ts": time.time(), **payload})
        if len(self._events) > 40:
            self._events = self._events[-40:]

    def drain_events(self) -> List[Dict[str, Any]]:
        with self._lock:
            evs = list(self._events)
            self._events.clear()
            return evs

    def get_pomo_live(self) -> Dict[str, Any]:
        stats = self.db.get_pomodoro_stats_today()
        return {
            **stats,
            "phase": self.pomo_phase,
            "running": self.pomo_running,
            "remaining_sec": int(max(0, round(self.pomo_remaining_sec))),
            "total_sec": int(max(1, round(self.pomo_total_sec))),
            "afk_sec": int(max(0, round(self.pomo_idle_sec))),
        }

    def sync_pomo_settings(self, settings: Dict[str, Any]) -> None:
        with self._lock:
            target = max(5, min(30, int(settings.get("pomo_break_min", 10)))) * 60 if self.pomo_phase == "break" else max(25, min(120, int(settings.get("pomo_work_min", 50)))) * 60
            if int(self.pomo_total_sec) != target:
                self.pomo_total_sec = float(target)
                self.pomo_remaining_sec = float(target)
                self.pomo_idle_sec = 0.0
                self.pomo_penalty_applied = False
                self.logger.log("POMO", f"Updated {self.pomo_phase} duration to {target // 60}m")

    def pomo_control(self, action: str) -> Dict[str, Any]:
        settings = self.db.get_settings()
        work_s = max(25, min(120, int(settings.get("pomo_work_min", 50)))) * 60
        brk_s = max(5, min(30, int(settings.get("pomo_break_min", 10)))) * 60
        with self._lock:
            if action == "toggle":
                self.pomo_running = not self.pomo_running
            elif action == "start":
                self.pomo_running = True
            elif action == "pause":
                self.pomo_running = False
            elif action == "reset":
                self.pomo_phase = "work"
                self.pomo_total_sec = float(work_s)
                self.pomo_remaining_sec = float(work_s)
                self.pomo_idle_sec = 0.0
                self.pomo_penalty_applied = False
                self.pomo_running = self.work_mode
            elif action == "skip_break":
                self.pomo_phase = "work"
                self.pomo_total_sec = float(work_s)
                self.pomo_remaining_sec = float(work_s)
                self.pomo_idle_sec = 0.0
                self.pomo_penalty_applied = False
                self.pomo_running = True
            self.logger.log("POMO", f"Action={action} phase={self.pomo_phase} running={self.pomo_running} rem={int(self.pomo_remaining_sec)}s")
            return self.get_pomo_live()

    def _fire_popup(self, kicker: str, title: str, subtitle: str = "", kind: str = "achievement", size: str = "full", theme: str = ""):
        if self.popup and self.db.get_settings().get("desktop_popups", True):
            th = theme or str(self.db.get_settings().get("active_theme", "pastel_pop"))
            self.popup.show(kicker=kicker, title=title, subtitle=subtitle, kind=kind, theme=th, size=size)

    def _loop(self):
        last_t = time.monotonic()
        # Run one immediate tick so UI starts populated
        while not self._stop_event.is_set():
            now_m = time.monotonic()
            dt_sec = now_m - last_t
            last_t = now_m
            # Clamp delta so PC sleep / wake never adds fake hours
            dt_sec = max(0.0, min(3.0, dt_sec))

            try:
                self._tick(dt_sec, time.time())
            except Exception as exc:
                import traceback
                err_txt = traceback.format_exc()
                try:
                    log_path = EXPORT_DIR / "grindos.log"
                    log_path.parent.mkdir(parents=True, exist_ok=True)
                    with open(log_path, "a", encoding="utf-8") as lf:
                        lf.write(f"\n[{dt.datetime.now().isoformat()}] TICK ERROR:\n{err_txt}")
                except Exception:
                    pass
                self.logger.log("TICK", f"Error: {exc}", level="ERROR")
                with self._lock:
                    self._live_state["error"] = str(exc)

            self._stop_event.wait(1.0)

    def next_quote(self) -> Dict[str, str]:
        with self._lock:
            self._quote_idx += 1
            self._last_quote_swap = time.monotonic()
            return self._current_quote_locked()

    def _current_quote_locked(self) -> Dict[str, str]:
        mode = "chill" if not self.work_mode else "work"
        return self.quotes.get_quote(self._quote_idx, mode=mode, is_idle=self.is_idle)

    def _tick(self, dt_sec: float, now_ts: float):
        self._tick_count += 1
        should_check_ach = (self._tick_count % 5 == 0)
        if self._tick_count == 1 or (self._tick_count % 2 == 0):
            self._spotify_cache = self.tracker.get_spotify_status()
        settings = self.db.get_settings()
        quote_interval = max(8.0, float(settings.get("quote_interval_sec", 25)))
        if (time.monotonic() - self._last_quote_swap) >= quote_interval:
            self._quote_idx += 1
            self._last_quote_swap = time.monotonic()
        idle_limit = max(3.0, float(settings.get("idle_threshold_sec", 10)))
        monitor_mode = str(settings.get("monitor_mode", "primary_only"))
        primary_dev = str(settings.get("primary_monitor_device", ""))
        track_self = bool(settings.get("track_self", False))
        blacklisted_apps = list(settings.get("blacklisted_apps") or [])
        pause_on_incognito = bool(settings.get("pause_on_incognito", True))
        retro_idle = bool(settings.get("retroactive_idle", True))

        snap = self.tracker.snapshot(
            primary_monitor_device=primary_dev,
            monitor_mode=monitor_mode,
            track_self=track_self,
            blacklisted_apps=blacklisted_apps,
            pause_on_incognito=pause_on_incognito,
        )
        idle_sec = float(snap["idle_seconds"])
        incognito_paused = bool(snap.get("incognito_active"))
        blacklist_paused = bool(snap.get("blacklist_paused"))
        blacklisted_app_name = str(snap.get("blacklisted_app_name", ""))
        tracked_win = snap["tracked_window"]

        # Log privacy / blacklist state transitions (ZERO private URL/title leaked!)
        if incognito_paused != self._last_incognito_flag:
            self._last_incognito_flag = incognito_paused
            if incognito_paused:
                self.logger.log("PRIVATE", "Incognito / Private window detected — timer paused")
                self._fire_popup("PRIVACY PAUSE", "Private window open — timer paused", "", "private", "compact", settings.get("active_theme", "pastel_pop"))
            else:
                self.logger.log("PRIVATE", "Private window closed — tracking resumed")
        if blacklist_paused != self._last_blacklist_flag:
            self._last_blacklist_flag = blacklist_paused
            if blacklist_paused:
                self.logger.log("BLACKLIST", f"Blacklisted app on main screen ({blacklisted_app_name}) — timer paused")
                self._fire_popup("BLACKLISTED", f"{blacklisted_app_name} — timer paused", "", "blacklist", "compact", settings.get("active_theme", "pastel_pop"))
            else:
                self.logger.log("BLACKLIST", "Blacklisted app closed/hidden — tracking resumed")

        # Classify tracked app on Monitor 1 (never store anything for Incognito or Blacklisted!)
        if incognito_paused:
            app_key = "__private__"
            app_name = "Private Window (Paused)"
            proc_name = ""
            site_label = ""
            mon_label = snap["target_monitor"]["label"]
            cat = "neutral"
        elif blacklist_paused:
            app_key = "__blacklist__"
            app_name = f"{blacklisted_app_name or 'Blacklisted'} (Paused)"
            proc_name = ""
            site_label = ""
            mon_label = snap["target_monitor"]["label"]
            cat = "unproductive"
        elif tracked_win:
            app_key = tracked_win["display_key"]
            app_name = tracked_win["display_name"]
            proc_name = tracked_win["process_name"]
            site_label = tracked_win["site_label"]
            mon_label = tracked_win["monitor_label"]
            cat = self.db.classify(proc_name, site_label, tracked_win["title"])
        else:
            app_key = "__desktop__"
            app_name = "Desktop / Empty"
            proc_name = ""
            site_label = ""
            mon_label = snap["target_monitor"]["label"]
            cat = "neutral"

        # Determine secondary monitor app category for display
        sec_win = snap["secondary_window"]
        sec_cat = (
            self.db.classify(sec_win["process_name"], sec_win["site_label"], sec_win["title"])
            if sec_win
            else None
        )

        with self._lock:
            xp_gain = 0.0
            coin_gain = 0.0

            if not self.work_mode:
                state = "chill"
                self.is_idle = False
                self._idle_retro_applied = False
                self._active_buffer.clear()
                if dt_sec > 0.05:
                    self.db.record_tick(
                        dt_sec=dt_sec,
                        state="chill",
                        app_key="__chill__",
                        app_name="Chill Mode",
                        process_name="",
                        site_label="",
                        category="neutral",
                        monitor_label=mon_label,
                        combo_mult=1.0,
                        focus_streak_sec=0.0,
                        now_ts=now_ts,
                    )
            elif incognito_paused:
                # Privacy pause: STOP productive timer, XP, and Pomodoro — but track generic time as UNPRODUCTIVE
                # (ZERO tab title, URL, or site name EVER saved!).
                state = "paused"
                self.is_idle = False
                self._idle_retro_applied = False
                self._active_buffer.clear()
                self.focus_streak_sec = 0.0
                self.last_combo_mult = 1.0
                if dt_sec > 0.05:
                    self.db.record_tick(
                        dt_sec=dt_sec,
                        state="active",
                        app_key="__private__",
                        app_name="Private Window (Unproductive)",
                        process_name="",
                        site_label="",
                        category="unproductive",
                        monitor_label=mon_label,
                        combo_mult=1.0,
                        focus_streak_sec=0.0,
                        now_ts=now_ts,
                        check_achievements=False,
                    )
                    self.session.record("active", "unproductive", "Private Window", dt_sec, 0.0, 0.0, 0.0)
            elif blacklist_paused:
                # Blacklist pause: STOP productive timer, XP, and Pomodoro — keep tracking in background as UNPRODUCTIVE!
                state = "blacklisted"
                self.is_idle = False
                self._idle_retro_applied = False
                self._active_buffer.clear()
                self.focus_streak_sec = 0.0
                self.last_combo_mult = 1.0
                if dt_sec > 0.05:
                    bl_key = str(snap.get("blacklisted_key") or f"__bl__::{blacklisted_app_name.lower()}")
                    bl_proc = str(snap.get("blacklisted_proc_name") or "")
                    self.db.record_tick(
                        dt_sec=dt_sec,
                        state="active",
                        app_key=bl_key,
                        app_name=f"{blacklisted_app_name or 'Blacklisted'} (Blocked)",
                        process_name=bl_proc,
                        site_label="",
                        category="unproductive",
                        monitor_label=mon_label,
                        combo_mult=1.0,
                        focus_streak_sec=0.0,
                        now_ts=now_ts,
                        check_achievements=False,
                    )
                    self.session.record("active", "unproductive", blacklisted_app_name or "Blacklisted", dt_sec, 0.0, 0.0, 0.0)
            else:
                was_idle = self.is_idle
                now_idle = idle_sec >= idle_limit

                if now_idle:
                    state = "idle"
                    self.is_idle = True
                    # Break focus combo on idle trigger!
                    if not was_idle:
                        lost_streak = int(self.focus_streak_sec)
                        self.focus_streak_sec = 0.0
                        self.last_combo_mult = 1.0
                        self._push_event(
                            "idle_triggered",
                            {
                                "idle_limit": int(idle_limit),
                                "lost_streak_sec": lost_streak,
                            },
                        )
                        # Retroactively pull those N idle seconds back out of the active app
                        if retro_idle and not self._idle_retro_applied and self._active_buffer:
                            remaining = idle_limit
                            for item in reversed(self._active_buffer):
                                if remaining <= 0:
                                    break
                                take = min(item["dt"], remaining)
                                self.db.reclassify_retroactive_idle(
                                    item["app_key"], item["cat"], take, item["mon_label"]
                                )
                                # Keep current session summary math aligned with DB
                                if item["cat"] == "productive":
                                    self.session.productive_sec = max(0.0, self.session.productive_sec - take)
                                elif item["cat"] == "neutral":
                                    self.session.neutral_sec = max(0.0, self.session.neutral_sec - take)
                                else:
                                    self.session.unproductive_sec = max(0.0, self.session.unproductive_sec - take)
                                self.session.idle_sec += take
                                remaining -= take
                            self._idle_retro_applied = True
                            self._active_buffer.clear()
                    else:
                        self.focus_streak_sec = 0.0
                        self.last_combo_mult = 1.0

                    if dt_sec > 0.05:
                        self.db.record_tick(
                            dt_sec=dt_sec,
                            state="idle",
                            app_key="__idle__",
                            app_name="Idle / AFK",
                            process_name="",
                            site_label="",
                            category="unproductive",
                            monitor_label=mon_label,
                            combo_mult=1.0,
                            focus_streak_sec=0.0,
                            now_ts=now_ts,
                        )
                        self.session.record("idle", "unproductive", "Idle / AFK", dt_sec, 0.0, 0.0, 0.0)
                else:
                    state = "active"
                    self.is_idle = False
                    self._idle_retro_applied = False

                    if was_idle:
                        self._push_event("resumed", {"app_name": app_name})

                    # Maintain combo streak during productive work; hold softly on neutral; pause on unproductive
                    if cat == "productive":
                        self.focus_streak_sec += dt_sec
                    elif cat == "unproductive":
                        self.focus_streak_sec = max(0.0, self.focus_streak_sec - dt_sec * 1.5)

                    cinfo = combo_info(self.focus_streak_sec)
                    if cinfo["multiplier"] > self.last_combo_mult and cat == "productive":
                        self._push_event(
                            "combo_up",
                            {"multiplier": cinfo["multiplier"], "label": cinfo["label"]},
                        )
                        self._fire_popup(
                            "COMBO BOOST!",
                            f"{cinfo['multiplier']}x XP · {cinfo['label']}",
                            "", "combo", "compact", settings.get("active_theme", "pastel_pop"),
                        )
                        self.logger.log("COMBO", f"Reached {cinfo['multiplier']}x ({cinfo['label']})")
                    self.last_combo_mult = cinfo["multiplier"]

                    if dt_sec > 0.05:
                        res = self.db.record_tick(
                            dt_sec=dt_sec,
                            state="active",
                            app_key=app_key,
                            app_name=app_name,
                            process_name=proc_name,
                            site_label=site_label,
                            category=cat,
                            monitor_label=mon_label,
                            combo_mult=cinfo["multiplier"],
                            focus_streak_sec=self.focus_streak_sec,
                            now_ts=now_ts,
                            check_achievements=should_check_ach,
                        )
                        xp_gain = res["xp_gain"]
                        coin_gain = res["coin_gain"]
                        self.session.record(
                            "active", cat, app_name, dt_sec, xp_gain, coin_gain, self.focus_streak_sec
                        )

                        # Keep rolling buffer of recent active ticks for clean retroactive idle math
                        self._active_buffer.append(
                            {"app_key": app_key, "cat": cat, "dt": dt_sec, "mon_label": mon_label}
                        )
                        # Trim buffer to slightly above idle_limit
                        total_buf = sum(x["dt"] for x in self._active_buffer)
                        while total_buf > idle_limit + 5.0 and self._active_buffer:
                            dropped = self._active_buffer.pop(0)
                            total_buf -= dropped["dt"]

                        for ach in res["new_achievements"]:
                            self._push_event("achievement", {"achievement": ach})
                            if self.popup and settings.get("desktop_popups", True):
                                self.popup.show(
                                    kicker=f"ACHIEVEMENT UNLOCKED · {ach['rarity']}",
                                    title=ach["name"],
                                    subtitle=f"+{ach['xp']} XP  •  +{ach['coins']} GOLD",
                                    kind="achievement",
                                    theme=settings.get("active_theme", "arcade_16"),
                                )

                        cur_quick = self.db.get_hud_quick_stats()
                        cur_lvl = cur_quick["level"]
                        if cur_lvl > self.last_level:
                            self.last_level = cur_lvl
                            self._push_event("level_up", {"level": cur_lvl})
                            if self.popup and settings.get("desktop_popups", True):
                                self.popup.show(
                                    kicker="LEVEL UP!",
                                    title=f"NOW LEVEL {cur_lvl}",
                                    subtitle=f"RANK: {cur_quick['rank']}",
                                    kind="level_up",
                                    theme=settings.get("active_theme", "arcade_16"),
                                )

                    self.last_active_app = {
                        "app_name": app_name,
                        "process_name": proc_name,
                        "category": cat,
                    }

            # Customizable Pomodoro Countdown + Pre-Penalty Warning + AFK Penalty (default 1 min!) + Pet Reaction!
            pomo_work_min = max(25, min(120, int(settings.get("pomo_work_min", 50))))
            pomo_break_min = max(5, min(30, int(settings.get("pomo_break_min", 10))))
            pomo_pen_sec = max(60, int(settings.get("pomo_afk_penalty_min", 1)) * 60)
            pomo_warn_sec = max(45, pomo_pen_sec - 60) if pomo_pen_sec > 60 else 45
            pomo_count_neutral = bool(settings.get("pomo_count_neutral", False))
            if self.pomo_running and dt_sec > 0.05 and self.work_mode and not incognito_paused and not blacklist_paused:
                if self.pomo_phase == "work":
                    if self.is_idle:
                        self.pomo_idle_sec += dt_sec
                        if self.pomo_idle_sec >= pomo_warn_sec and not self.pomo_warned and not self.pomo_penalty_applied:
                            self.pomo_warned = True
                            rem_s = max(5, int(pomo_pen_sec - self.pomo_idle_sec))
                            self._fire_popup(
                                "AFK PENALTY WARNING!",
                                "Move mouse to save sprint!",
                                f"XP penalty in {rem_s}s",
                                "idle", "compact", settings.get("active_theme", "pastel_pop"),
                            )
                            self.logger.log("POMO", f"AFK warning at {int(self.pomo_idle_sec)}s (penalty in {rem_s}s)", level="WARN")
                        if self.pomo_idle_sec >= pomo_pen_sec and not self.pomo_penalty_applied:
                            self.pomo_penalty_applied = True
                            pen = self.db.apply_pomodoro_afk_penalty(pomo_work_min, self.pomo_idle_sec)
                            self.logger.log(
                                "POMO",
                                f"AFK penalty after {int(self.pomo_idle_sec)}s away: -{pen['xp_penalty']} XP, -{pen['gold_penalty']} G",
                                level="WARN",
                            )
                            self._push_event("pomodoro_penalty", pen)
                            self._fire_popup(
                                "POMODORO AFK PENALTY!",
                                f"-{pen['xp_penalty']} XP  •  -{pen['gold_penalty']} GOLD",
                                f"Idle > {pomo_pen_sec // 60}m — Sprint reset!",
                                "penalty", "full", settings.get("active_theme", "pastel_pop"),
                            )
                            self.pomo_total_sec = float(pomo_work_min * 60)
                            self.pomo_remaining_sec = float(pomo_work_min * 60)
                            self.pomo_idle_sec = 0.0
                            self.pomo_warned = False
                            self.pomo_penalty_applied = False
                            self.save_pomo_state()
                    else:
                        self.pomo_idle_sec = 0.0
                        self.pomo_warned = False
                        self.pomo_penalty_applied = False
                        eligible = (cat == "productive") or (pomo_count_neutral and cat == "neutral")
                        if eligible:
                            self.pomo_remaining_sec = max(0.0, self.pomo_remaining_sec - dt_sec)
                            if self.pomo_remaining_sec <= 0.0:
                                rew = self.db.complete_pomodoro(pomo_work_min, pomo_break_min)
                                self.logger.log(
                                    "POMO",
                                    f"Completed {pomo_work_min}m Pomodoro (#{rew['completed_today']}): +{rew['xp']} XP, +{rew['coins']} G ({rew['chain_mult']}x chain)",
                                )
                                self._push_event("pomodoro_complete", rew)
                                if self.pet:
                                    try: self.pet.celebrate()
                                    except Exception: pass
                                self._fire_popup(
                                    f"POMODORO #{rew['completed_today']} COMPLETE!",
                                    f"+{rew['xp']} XP  •  +{rew['coins']} GOLD",
                                    f"{pomo_work_min}m sprint · {rew['chain_mult']}x chain bonus!",
                                    "pomodoro", "full", settings.get("active_theme", "pastel_pop"),
                                )
                                for ach in rew.get("new_achievements", []):
                                    self._push_event("achievement", {"achievement": ach})
                                    self._fire_popup(
                                        f"ACHIEVEMENT · {ach['rarity']}",
                                        ach["name"],
                                        f"+{ach['xp']} XP  •  +{ach['coins']} GOLD",
                                        "achievement", "full", settings.get("active_theme", "pastel_pop"),
                                    )
                                cur_lvl = self.db.get_hud_quick_stats()["level"]
                                if cur_lvl > self.last_level:
                                    self.last_level = cur_lvl
                                    self._push_event("level_up", {"level": cur_lvl})
                                    self._fire_popup(
                                        "LEVEL UP!",
                                        f"NOW LEVEL {cur_lvl}",
                                        "Keep chaining Pomodoros!",
                                        "level_up", "full", settings.get("active_theme", "pastel_pop"),
                                    )
                                # Switch cleanly to break phase!
                                self.pomo_phase = "break"
                                self.pomo_total_sec = float(pomo_break_min * 60)
                                self.pomo_remaining_sec = float(pomo_break_min * 60)
                                self.save_pomo_state()
                else:
                    self.pomo_remaining_sec = max(0.0, self.pomo_remaining_sec - dt_sec)
                    if self.pomo_remaining_sec <= 0.0:
                        self.logger.log("POMO", f"Break ({pomo_break_min}m) finished — next sprint ready!")
                        self._fire_popup(
                            "BREAK COMPLETE!",
                            f"Next {pomo_work_min}m sprint ready",
                            "", "boost", "compact", settings.get("active_theme", "pastel_pop"),
                        )
                        self.pomo_phase = "work"
                        self.pomo_total_sec = float(pomo_work_min * 60)
                        self.pomo_remaining_sec = float(pomo_work_min * 60)
                        self.save_pomo_state()
            if self._tick_count % 15 == 0:
                self.save_pomo_state()
            # Re-check GitHub releases every 30 minutes automatically
            if self._tick_count > 0 and self._tick_count % 1800 == 0:
                threading.Thread(target=self._check_github_update, daemon=True, name="GrindUpdatePoll").start()

            pomo_live = self.get_pomo_live()
            if state != self._last_logged_state or app_name != self._last_logged_app:
                if state not in ("paused", "blacklisted") and app_name != self._last_logged_app:
                    self.logger.log("TRACK", f"{state.upper()} | {mon_label} | {app_name} [{cat}]")
                self._last_logged_state = state
                self._last_logged_app = app_name

            cinfo_now = combo_info(self.focus_streak_sec)
            quote_now = self._current_quote_locked()
            self._live_state = {
                "work_mode": self.work_mode,
                "state": state,  # 'active' | 'idle' | 'chill' | 'paused' | 'blacklisted'
                "idle_seconds": round(idle_sec, 1),
                "idle_limit": int(idle_limit),
                "idle_pct": round(min(100.0, (idle_sec / idle_limit) * 100.0), 1) if self.work_mode else 0.0,
                "is_idle": self.is_idle,
                "incognito_paused": incognito_paused,
                "blacklist_paused": blacklist_paused,
                "blacklisted_app_name": blacklisted_app_name,
                "pomodoro": pomo_live,
                "update_info": dict(self.update_info),
                "update_state": dict(self.update_state),
                "app_version": APP_VERSION,
                "xp_tick": round(xp_gain, 2),
                "combo": cinfo_now,
                "quote": quote_now,
                "quote_pool_size": len(self.quotes._pool),
                "spotify": dict(self._spotify_cache),
                "tracked": {
                    "app_key": app_key,
                    "app_name": app_name,
                    "process_name": proc_name,
                    "site_label": site_label,
                    "category": cat,
                    "monitor_label": mon_label,
                    "title": "Timer paused while private window is open" if incognito_paused else (tracked_win["title"] if tracked_win else "No active window on Monitor 1"),
                },
                "secondary": (
                    {
                        "app_name": sec_win["display_name"],
                        "monitor_label": sec_win["monitor_label"],
                        "category": sec_cat,
                        "is_foreground": sec_win["is_foreground"],
                    }
                    if sec_win
                    else None
                ),
                "foreground_on_secondary": snap["foreground_on_secondary"],
                "is_viewing_tracker": snap["is_viewing_tracker"],
                "monitors": snap["monitors"],
                "target_monitor": snap["target_monitor"],
                "radar_windows": snap["radar_windows"],
                "monitor_mode": monitor_mode,
                "session_live": self.session.to_summary(),
            }

            if self.widget and self.widget.is_visible():
                qs = self.db.get_hud_quick_stats()
                self.widget.update({
                    "theme": settings.get("active_theme", "arcade_16"),
                    "mode": (
                        "chill" if not self.work_mode
                        else "private" if incognito_paused
                        else "blacklist" if blacklist_paused
                        else "unproductive" if cat == "unproductive"
                        else "work"
                    ),
                    "app_name": (
                        "PRIVATE · UNPROD" if incognito_paused
                        else f"{blacklisted_app_name or 'BLOCKED'}" if blacklist_paused
                        else app_name
                    ),
                    "category": cat,
                    "productive_sec": qs["productive_sec"],
                    "wasted_sec": qs["wasted_sec"],
                    "is_idle": self.is_idle,
                    "level": qs["level"],
                    "combo_mult": cinfo_now["multiplier"],
                    "monitor_label": mon_label,
                    "pomo_completed": pomo_live["completed_today"],
                    "pomo_phase": pomo_live["phase"],
                    "pomo_running": pomo_live["running"],
                    "pomo_remaining_sec": pomo_live["remaining_sec"],
                    "pomo_total_sec": pomo_live["total_sec"],
                    "show_quote": bool(settings.get("widget_quotes", True)),
                    "quote_scale": int(settings.get("widget_quote_scale", 100)),
                    "show_cat": bool(settings.get("widget_cat", True)) and not bool(settings.get("pet_enabled", True)),
                    "show_spotify": bool(settings.get("widget_spotify", True)),
                    "quote": quote_now["text"],
                    "quote_speaker": quote_now["speaker"],
                    "spotify_playing": bool(self._spotify_cache.get("playing")),
                    "spotify_display": str(self._spotify_cache.get("display", "")),
                })

            if self.pet and self.pet.is_visible():
                ps = self.db.get_pet_state()
                self.pet.update({
                    "species": ps["species"],
                    "cloth": ps["equipped_cloth"],
                    "toy": ps["equipped_toy"],
                    "mode": "work" if self.work_mode else "chill",
                    "is_idle": self.is_idle,
                    "combo_mult": cinfo_now["multiplier"],
                    "roam_pct": int(settings.get("pet_roam_pct", 20)),
                    "pet_sound_enabled": bool(settings.get("pet_sound_enabled", True)),
                    "pet_ambient_sound": bool(settings.get("pet_ambient_sound", True)),
                    "pet_volume": int(settings.get("pet_volume", 75)),
                    "pomo_phase": pomo_live["phase"],
                })

    def toggle_work_mode(self, target: Optional[bool] = None) -> Dict[str, Any]:
        with self._lock:
            new_mode = (not self.work_mode) if target is None else bool(target)
            if new_mode == self.work_mode:
                return {"work_mode": self.work_mode, "summary": None}

            summary = None
            new_achievements = []
            if self.work_mode and not new_mode:
                # Turning OFF / Entering Chill Mode
                summary = self.session.to_summary()
                if summary["productive_sec"] + summary["idle_sec"] + summary["unproductive_sec"] >= 5:
                    new_achievements = self.db.complete_session(summary)
                self.focus_streak_sec = 0.0
                self.last_combo_mult = 1.0
                self.is_idle = False
                self._active_buffer.clear()
                self._idle_retro_applied = False
                for ach in new_achievements:
                    self._push_event("achievement", {"achievement": ach})
            elif not self.work_mode and new_mode:
                # Starting fresh Work Session
                self.session.reset()
                self.focus_streak_sec = 0.0
                self.last_combo_mult = 1.0
                self.is_idle = False
                self._idle_retro_applied = False

            self.work_mode = new_mode
            return {
                "work_mode": self.work_mode,
                "summary": summary,
                "new_achievements": new_achievements,
            }

    def get_live_state(self) -> Dict[str, Any]:
        with self._lock:
            return dict(self._live_state)


class GrindAPI:
    """Exposed to JavaScript as `window.pywebview.api`."""

    def __init__(
        self,
        db: GrindDatabase,
        engine: GrindEngine,
        tracker: Win32Tracker,
        window_ref: Dict[str, Any],
        widget: Optional[MiniHudWidget] = None,
        popup: Optional[TrophyPopup] = None,
        tray: Optional[SystemTray] = None,
        pet: Optional[PetOverlay] = None,
        quit_cb: Optional[Any] = None,
    ):
        self.db = db
        self.engine = engine
        self.tracker = tracker
        self.window_ref = window_ref
        self.widget = widget
        self.popup = popup
        self.tray = tray
        self.pet = pet
        self.quit_cb = quit_cb

    def get_state(self) -> Dict[str, Any]:
        dash = self.db.get_dashboard_data()
        live = self.engine.get_live_state()
        events = self.engine.drain_events()
        return {**dash, "live": live, "events": events}

    def toggle_work_mode(self, target: Optional[bool] = None) -> Dict[str, Any]:
        return self.engine.toggle_work_mode(target)

    def update_settings(self, updates: Dict[str, Any]) -> Dict[str, Any]:
        new_settings = self.db.update_settings(updates or {})
        if any(k in (updates or {}) for k in ("pomo_work_min", "pomo_break_min")):
            self.engine.sync_pomo_settings(new_settings)
        if self.widget and "widget_enabled" in (updates or {}):
            self.widget.set_visible(bool(new_settings.get("widget_enabled")))
        if self.widget and self.widget.is_visible() and any(k in (updates or {}) for k in ("widget_quotes", "widget_quote_scale", "widget_cat", "widget_spotify", "active_theme", "idle_threshold_sec", "pet_enabled", "pomo_work_min", "pomo_break_min")):
            pl = self.engine.get_pomo_live()
            self.widget.update({
                "show_quote": bool(new_settings.get("widget_quotes", True)),
                "quote_scale": int(new_settings.get("widget_quote_scale", 100)),
                "show_cat": bool(new_settings.get("widget_cat", True)) and not bool(new_settings.get("pet_enabled", True)),
                "show_spotify": bool(new_settings.get("widget_spotify", True)),
                "theme": new_settings.get("active_theme", "pastel_pop"),
                "pomo_completed": pl["completed_today"],
                "pomo_phase": pl["phase"],
                "pomo_remaining_sec": pl["remaining_sec"],
                "pomo_total_sec": pl["total_sec"],
            })
        if self.popup and "active_theme" in (updates or {}):
            self.popup.set_theme(str(new_settings.get("active_theme", "pastel_pop")))
        if self.popup and "popup_position" in (updates or {}):
            self.popup.set_position(str(new_settings.get("popup_position", "top_center")))
        if self.widget and "widget_click_through" in (updates or {}):
            self.widget.set_click_through(bool(new_settings.get("widget_click_through", False)))
        if self.pet and any(k in (updates or {}) for k in ("pet_enabled", "pet_species", "pet_equipped_cloth", "pet_equipped_toy", "pet_roam_pct", "active_theme", "pet_sound_enabled", "pet_ambient_sound", "pet_volume")):
            ps = self.db.get_pet_state()
            self.pet.update({
                "species": ps["species"],
                "cloth": ps["equipped_cloth"],
                "toy": ps["equipped_toy"],
                "roam_pct": int(new_settings.get("pet_roam_pct", 20)),
                "pet_sound_enabled": bool(new_settings.get("pet_sound_enabled", True)),
                "pet_ambient_sound": bool(new_settings.get("pet_ambient_sound", True)),
                "pet_volume": int(new_settings.get("pet_volume", 75)),
            })
            if "pet_enabled" in (updates or {}):
                self.pet.set_visible(bool(new_settings.get("pet_enabled", True)))
        return {"ok": True, "settings": new_settings}

    def test_pet_sound(self, event: str = "pet") -> Dict[str, Any]:
        ps = self.db.get_pet_state()
        s = self.db.get_settings()
        if self.pet:
            prev_en = self.pet.sfx.enabled
            prev_vol = self.pet.sfx.volume
            self.pet.sfx.enabled = True
            self.pet.sfx.volume = int(s.get("pet_volume", 75))
            self.pet.sfx.play_for(ps["species"], event if event in ("pet", "snack", "rub", "ambient") else "pet")
            self.pet.sfx.enabled = prev_en
            self.pet.sfx.volume = prev_vol
        return {"ok": True}

    def toggle_pet(self, target: Optional[bool] = None) -> Dict[str, Any]:
        cur = bool(self.db.get_settings().get("pet_enabled", True))
        nxt = (not cur) if target is None else bool(target)
        s = self.db.update_settings({"pet_enabled": nxt})
        if self.pet:
            ps = self.db.get_pet_state()
            self.pet.update({"species": ps["species"], "cloth": ps["equipped_cloth"], "toy": ps["equipped_toy"], "roam_pct": int(s.get("pet_roam_pct", 20))})
            self.pet.set_visible(nxt)
        if self.widget and self.widget.is_visible():
            self.widget.update({"show_cat": bool(s.get("widget_cat", True)) and not nxt})
        return {"ok": True, "pet_enabled": nxt}

    def unlock_or_equip_pet_species(self, species_id: str) -> Dict[str, Any]:
        res = self.db.unlock_or_equip_pet_species(species_id)
        if res.get("ok") and self.pet:
            ps = self.db.get_pet_state()
            self.pet.update({"species": ps["species"], "cloth": ps["equipped_cloth"], "toy": ps["equipped_toy"]})
        return res

    def unlock_dev_mode(self, password: str) -> Dict[str, Any]:
        res = self.db.verify_dev_password(password)
        if res.get("ok"):
            ps = self.db.get_pet_state()
            if self.pet:
                self.pet.update({"species": ps["species"], "cloth": ps["equipped_cloth"], "toy": ps["equipped_toy"]})
            if self.popup:
                self.popup.set_theme(str(res.get("theme", "pastel_pop")))
                if res.get("user") == "adrija":
                    self.popup.show("SECRET UNLOCKED!", "KUROMI MODE", "Welcome Adrija!", "achievement", "kuromi_night")
        return res

    def dev_action(self, action: str) -> Dict[str, Any]:
        if action == "test_level_up":
            if not self.db.get_settings().get("dev_mode"):
                return {"ok": False, "error": "Dev mode is locked."}
            lvl = self.db.get_hud_quick_stats()
            self.engine._push_event("level_up", {"level": lvl["level"]})
            if self.popup:
                self.popup.show("LEVEL UP!", f"NOW LEVEL {lvl['level']}", f"RANK: {lvl['rank']}", "level_up", str(self.db.get_settings().get("active_theme", "pastel_pop")))
            return {"ok": True, "msg": "Level-up popup triggered!"}
        res = self.db.dev_action(action)
        if res.get("ok") and self.pet:
            ps = self.db.get_pet_state()
            self.pet.update({"species": ps["species"], "cloth": ps["equipped_cloth"], "toy": ps["equipped_toy"]})
        return res

    def buy_or_equip_pet_item(self, item_id: str) -> Dict[str, Any]:
        res = self.db.buy_or_equip_pet_item(item_id)
        if res.get("ok") and self.pet:
            ps = self.db.get_pet_state()
            self.pet.update({"species": ps["species"], "cloth": ps["equipped_cloth"], "toy": ps["equipped_toy"]})
        return res

    def interact_pet(self, action: str) -> Dict[str, Any]:
        res = self.db.interact_pet(action)
        if res.get("ok") and self.pet:
            self.pet._trigger_action(action)
        return res

    def save_custom_colors(self, colors: Dict[str, str]) -> Dict[str, Any]:
        clean = {k: str(v) for k, v in (colors or {}).items() if isinstance(v, str) and v.startswith("#") and len(v) == 7}
        self.db.update_settings({"custom_colors": clean, "active_theme": "custom"})
        return {"ok": True, "custom_colors": clean}

    def toggle_widget(self, target: Optional[bool] = None) -> Dict[str, Any]:
        cur = bool(self.db.get_settings().get("widget_enabled", False))
        nxt = (not cur) if target is None else bool(target)
        self.db.update_settings({"widget_enabled": nxt})
        if self.widget:
            self.widget.set_visible(nxt)
            if nxt:
                # Immediately push fresh state so it doesn't wait 1s
                live = self.engine.get_live_state()
                qs = self.db.get_hud_quick_stats()
                s = self.db.get_settings()
                pl = self.engine.get_pomo_live()
                self.widget.update({
                    "theme": s.get("active_theme", "arcade_16"),
                    "mode": "work" if self.engine.work_mode else "chill",
                    "app_name": live.get("tracked", {}).get("app_name", "SCANNING..."),
                    "category": live.get("tracked", {}).get("category", "neutral"),
                    "productive_sec": qs["productive_sec"],
                    "is_idle": live.get("is_idle", False),
                    "level": qs["level"],
                    "combo_mult": live.get("combo", {}).get("multiplier", 1.0),
                    "monitor_label": live.get("tracked", {}).get("monitor_label", "MON 1"),
                    "pomo_completed": pl["completed_today"],
                    "pomo_phase": pl["phase"],
                    "pomo_running": pl["running"],
                    "pomo_remaining_sec": pl["remaining_sec"],
                    "pomo_total_sec": pl["total_sec"],
                    "show_quote": bool(s.get("widget_quotes", True)),
                    "quote_scale": int(s.get("widget_quote_scale", 100)),
                    "show_cat": bool(s.get("widget_cat", True)) and not bool(s.get("pet_enabled", True)),
                    "show_spotify": bool(s.get("widget_spotify", True)),
                    "quote": live.get("quote", {}).get("text", ""),
                    "quote_speaker": live.get("quote", {}).get("speaker", "COACH"),
                    "spotify_playing": bool(live.get("spotify", {}).get("playing")),
                    "spotify_display": str(live.get("spotify", {}).get("display", "")),
                })
        return {"ok": True, "widget_enabled": nxt}

    def media_control(self, action: str) -> Dict[str, Any]:
        ok = self.tracker.media_control(action)
        return {"ok": ok}

    def fetch_quotes(self) -> Dict[str, Any]:
        self.engine.quotes.fetch_online_async()
        return {"ok": True}

    def next_quote(self) -> Dict[str, str]:
        return self.engine.next_quote()

    def pomo_control(self, action: str) -> Dict[str, Any]:
        return {"ok": True, "pomodoro": self.engine.pomo_control(action)}

    def toggle_blacklist_app(self, proc_or_name: str) -> Dict[str, Any]:
        pat = str(proc_or_name or "").strip().lower()
        if not pat:
            return {"ok": False}
        cur = list(self.db.get_settings().get("blacklisted_apps") or [])
        if pat in cur:
            nxt = [x for x in cur if x != pat]
            action = "removed"
        else:
            nxt = [*cur, pat]
            action = "added"
        s = self.db.update_settings({"blacklisted_apps": nxt})
        self.engine.logger.log("BLACKLIST", f"Radar quick-toggle {action}: {pat}")
        return {"ok": True, "action": action, "target": pat, "settings": s}

    def open_url(self, url: str) -> Dict[str, Any]:
        import webbrowser
        if str(url).startswith("https://"):
            webbrowser.open(str(url))
            return {"ok": True}
        return {"ok": False}

    def check_update_now(self) -> Dict[str, Any]:
        info = self.engine._check_github_update()
        return {"ok": True, "update_info": info}

    def start_update(self) -> Dict[str, Any]:
        return self.engine.start_seamless_update(quit_cb=self.quit_cb)

    def get_logs(self) -> Dict[str, Any]:
        return {
            "ok": True,
            "count": self.engine.logger.count(),
            "text": self.engine.logger.get_text(limit=600),
        }

    def clear_logs(self) -> Dict[str, Any]:
        self.engine.logger.clear()
        self.engine.logger.log("SESSION", "Logs cleared by user")
        return {"ok": True, "count": self.engine.logger.count()}

    def export_logs(self) -> Dict[str, Any]:
        p = self.engine.logger.export_txt(EXPORT_DIR)
        return {"ok": True, "path": str(p)}

    def test_popup(self) -> Dict[str, Any]:
        if self.popup:
            th = str(self.db.get_settings().get("active_theme", "arcade_16"))
            self.popup.show(
                kicker="ACHIEVEMENT UNLOCKED · EPIC",
                title="TEST TROPHY POPUP",
                subtitle="+250 XP  •  +65 GOLD",
                kind="achievement",
                theme=th,
            )
            return {"ok": True}
        return {"ok": False}

    def set_app_category(
        self, app_key: str, process_name: str, site_label: str, app_name: str, category: str
    ) -> Dict[str, Any]:
        self.db.set_app_category(app_key, process_name, site_label, app_name, category)
        return {"ok": True}

    def claim_quest(self, quest_id: str) -> Dict[str, Any]:
        res = self.db.claim_quest(quest_id)
        if res.get("ok"):
            self.engine.logger.log("QUEST", f"Claimed quest {quest_id}: +{res.get('xp', 0)} XP, +{res.get('coins', 0)} G")
            self.engine._fire_popup(
                "QUEST BONUS!",
                f"+{res.get('xp', 0)} XP  •  +{res.get('coins', 0)} GOLD",
                "", "bonus", "compact",
            )
            settings = self.db.get_settings()
            for ach in res.get("new_achievements", []):
                self.engine._push_event("achievement", {"achievement": ach})
                if self.popup and settings.get("desktop_popups", True):
                    self.popup.show(
                        kicker=f"ACHIEVEMENT UNLOCKED · {ach['rarity']}",
                        title=ach["name"],
                        subtitle=f"+{ach['xp']} XP  •  +{ach['coins']} GOLD",
                        kind="achievement",
                        theme=settings.get("active_theme", "arcade_16"),
                    )
        return res

    def redeem_reward(self, reward_id: str) -> Dict[str, Any]:
        res = self.db.redeem_reward(reward_id)
        if res.get("ok"):
            self.engine.logger.log("SHOP", f"Redeemed reward: {res.get('name')} (-{res.get('cost')} G)")
            self.engine._fire_popup("POWERUP REDEEMED", str(res.get("name", "")), "", "powerup", "compact")
        return res

    def add_custom_reward(self, name: str, description: str, cost: int, icon: str = "gift") -> Dict[str, Any]:
        return self.db.add_custom_reward(name, description, cost, icon)

    def delete_custom_reward(self, reward_id: str) -> Dict[str, Any]:
        ok = self.db.delete_custom_reward(reward_id)
        return {"ok": ok}

    def select_theme(self, theme_id: str) -> Dict[str, Any]:
        res = self.db.unlock_or_equip_theme(theme_id)
        if res.get("ok") and self.pet:
            ps = self.db.get_pet_state()
            self.pet.update({"species": ps["species"], "cloth": ps["equipped_cloth"], "toy": ps["equipped_toy"]})
        if res.get("ok") and self.popup:
            self.popup.set_theme(str(res["theme_id"]))
        return res

    def peek_monitor(self) -> Dict[str, Any]:
        settings = self.db.get_settings()
        img = self.tracker.capture_monitor_preview(settings.get("primary_monitor_device", ""), max_width=640)
        return {"ok": bool(img), "image": img}

    def export_csv(self) -> Dict[str, Any]:
        csv_text = self.db.export_csv()
        out_path = EXPORT_DIR / f"grindos_export_{dt.date.today().isoformat()}.csv"
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(csv_text, encoding="utf-8")
        return {"ok": True, "path": str(out_path)}

    def reset_today(self) -> Dict[str, Any]:
        self.db.reset_today()
        self.engine.session.reset()
        self.engine.focus_streak_sec = 0.0
        return {"ok": True}

    def refresh_monitors(self) -> Dict[str, Any]:
        mons = self.tracker.get_monitors()
        return {"monitors": [m.to_dict() for m in mons]}

    def quit_app(self) -> Dict[str, Any]:
        if self.quit_cb:
            self.quit_cb()
            return {"ok": True}
        if self.engine.work_mode:
            summary = self.engine.session.to_summary()
            if summary["productive_sec"] + summary["idle_sec"] + summary["unproductive_sec"] >= 5:
                self.db.complete_session(summary)
        self.engine.stop()
        win = self.window_ref.get("window")
        if win:
            try:
                win.destroy()
            except Exception:
                os._exit(0)
        return {"ok": True}


def _acquire_single_instance():
    """Ensure only ONE GrindOS instance runs at a time (prevents duplicate pets/trays & SQLite contention)."""
    import ctypes
    try:
        kernel32 = ctypes.windll.kernel32
        kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p]
        kernel32.CreateMutexW.restype = ctypes.c_void_p
        hmutex = kernel32.CreateMutexW(None, False, "Local\\GrindOS_SingleInstance_v2")
        if hmutex and kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
            try:
                ctypes.windll.user32.MessageBoxW(
                    None,
                    "GrindOS is already running!\n\nCheck your system tray (bottom-right) to open it.",
                    "GrindOS Already Running",
                    0x40,
                )
            except Exception:
                pass
            return None
        return hmutex
    except Exception:
        return True


def _start_hotkey_thread(on_toggle):
    """Global Ctrl+Shift+P hotkey to pause/resume Work/Chill mode from any app!"""
    def _run():
        import ctypes
        from ctypes import wintypes
        u32 = ctypes.windll.user32
        MOD_CONTROL, MOD_SHIFT, VK_P, WM_HOTKEY = 0x0002, 0x0004, 0x50, 0x0312
        try:
            if not u32.RegisterHotKey(None, 42, MOD_CONTROL | MOD_SHIFT, VK_P):
                return
            msg = wintypes.MSG()
            while u32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == WM_HOTKEY and msg.wParam == 42:
                    try: on_toggle()
                    except Exception: pass
            u32.UnregisterHotKey(None, 42)
        except Exception:
            pass
    threading.Thread(target=_run, daemon=True, name="GrindHotkey").start()


def main():
    _mutex = _acquire_single_instance()
    if _mutex is None:
        return
    icon_path = BUNDLE_DIR / "assets" / "grindos.ico"
    if not icon_path.exists() and not getattr(sys, "frozen", False):
        try:
            import make_icon
            make_icon.main()
        except Exception:
            pass

    db = GrindDatabase()
    logger = GrindLogger()
    logger.log("SESSION", f"=== GrindOS v{APP_VERSION} Started ===")
    settings = db.get_settings()
    tracker = Win32Tracker(self_title_marker="GrindOS")
    window_ref: Dict[str, Any] = {}
    lifecycle = {"force_quit": False, "tray_tip_shown": False}

    init_pos = None
    if settings.get("widget_x") is not None and settings.get("widget_y") is not None:
        init_pos = (int(settings["widget_x"]), int(settings["widget_y"]))

    def restore_main():
        win = window_ref.get("window")
        if win:
            try:
                win.show()
                win.restore()
            except Exception:
                pass

    def on_widget_closed():
        db.update_settings({"widget_enabled": False})

    def on_widget_moved(x: int, y: int):
        db.update_settings({"widget_x": int(x), "widget_y": int(y)})

    def on_widget_resized(w: int, h: int):
        db.update_settings({"widget_w": int(w), "widget_h": int(h)})

    init_size = (int(settings.get("widget_w") or 390), int(settings.get("widget_h") or 212))
    widget = MiniHudWidget(
        initial_pos=init_pos,
        initial_size=init_size,
        on_close=on_widget_closed,
        on_open_main=restore_main,
        on_moved=on_widget_moved,
        on_resized=on_widget_resized,
    )
    popup = TrophyPopup()
    popup.set_theme(str(settings.get("active_theme", "arcade_16")))
    popup.set_position(str(settings.get("popup_position", "top_center")))
    widget.set_visible(bool(settings.get("widget_enabled", False)))
    if bool(settings.get("widget_click_through", False)):
        widget.set_click_through(True)

    def on_pet_interact(action: str):
        db.interact_pet(action)
        engine._push_event("pet_interact", {"action": action})

    def on_pet_anchor(ax: int, ay: int):
        db.update_settings({"pet_anchor_x": int(ax), "pet_anchor_y": int(ay)})

    pet_anchor = None
    if settings.get("pet_anchor_x") is not None and settings.get("pet_anchor_y") is not None:
        pet_anchor = (int(settings["pet_anchor_x"]), int(settings["pet_anchor_y"]))

    pet = PetOverlay(initial_anchor=pet_anchor, on_interact=on_pet_interact, on_anchor_changed=on_pet_anchor)
    ps_init = db.get_pet_state()
    pet.update({
        "species": ps_init["species"],
        "cloth": ps_init["equipped_cloth"],
        "toy": ps_init["equipped_toy"],
        "roam_pct": int(settings.get("pet_roam_pct", 20)),
        "pet_sound_enabled": bool(settings.get("pet_sound_enabled", True)),
        "pet_volume": int(settings.get("pet_volume", 75)),
    })
    pet.set_visible(bool(settings.get("pet_enabled", True)))

    quotes_mgr = QuoteManager(EXPORT_DIR / "quotes_cache.json")
    if settings.get("fetch_online_quotes", True):
        quotes_mgr.fetch_online_async()

    engine = GrindEngine(db, tracker, widget=widget, popup=popup, quotes=quotes_mgr, pet=pet, logger=logger)

    def full_quit():
        lifecycle["force_quit"] = True
        logger.log("SESSION", "=== GrindOS Session Ended ===")
        engine.save_pomo_state()
        if engine.work_mode:
            summary = engine.session.to_summary()
            if summary["productive_sec"] + summary["idle_sec"] + summary["unproductive_sec"] >= 5:
                db.complete_session(summary)
        engine.stop()
        widget.stop()
        pet.stop()
        popup.stop()
        tray.stop()
        win = window_ref.get("window")
        if win:
            try:
                win.destroy()
            except Exception:
                os._exit(0)

    def toggle_widget_from_tray():
        cur = bool(db.get_settings().get("widget_enabled", False))
        nxt = not cur
        db.update_settings({"widget_enabled": nxt})
        widget.set_visible(nxt)

    tray = SystemTray(
        icon_path=str(icon_path) if icon_path.exists() else "",
        on_open=restore_main,
        on_toggle_widget=toggle_widget_from_tray,
        on_toggle_mode=lambda: engine.toggle_work_mode(None),
        on_quit=full_quit,
        get_status=lambda: {
            "work_mode": engine.work_mode,
            "widget_enabled": bool(db.get_settings().get("widget_enabled", False)),
        },
    )

    api = GrindAPI(db, engine, tracker, window_ref, widget=widget, popup=popup, tray=tray, pet=pet, quit_cb=full_quit)

    def _hotkey_toggle():
        res = engine.toggle_work_mode(None)
        wm = bool(res.get("work_mode"))
        logger.log("HOTKEY", f"Ctrl+Shift+P toggled mode -> {'LOCK' if wm else 'CHILL'}")
        engine._fire_popup("HOTKEY (CTRL+SHIFT+P)", "LOCKED IN" if wm else "CHILL MODE", "", "boost" if wm else "private", "compact")

    _start_hotkey_thread(_hotkey_toggle)
    widget.start()
    pet.start()
    popup.start()
    tray.start()
    engine.start()

    ui_path = BUNDLE_DIR / "ui" / "index.html"
    window = webview.create_window(
        title="GrindOS — Cozy Retro Productivity Tracker",
        url=ui_path.as_uri(),
        js_api=api,
        width=1480,
        height=900,
        min_size=(1000, 680),
        background_color="#fff5eb",
        text_select=False,
    )
    window_ref["window"] = window

    def on_closing():
        if lifecycle["force_quit"]:
            return True
        # Spotify-style close-to-tray!
        if bool(db.get_settings().get("close_to_tray", True)):
            try:
                window.hide()
                if not lifecycle["tray_tip_shown"]:
                    lifecycle["tray_tip_shown"] = True
                    tray.notify("GrindOS is still tracking!", "Running in your system tray. Right-click the icon to Quit.")
            except Exception:
                pass
            return False
        full_quit()
        return True

    window.events.closing += on_closing

    try:
        webview.start(
            debug=False,
            icon=str(icon_path) if icon_path.exists() else None,
            gui="edgechromium",
        )
    except Exception as exc:
        import ctypes, traceback
        err_txt = traceback.format_exc()
        try:
            log_path = EXPORT_DIR / "grindos.log"
            log_path.parent.mkdir(parents=True, exist_ok=True)
            with open(log_path, "a", encoding="utf-8") as lf:
                lf.write(f"\n[{dt.datetime.now().isoformat()}] WEBVIEW STARTUP ERROR:\n{err_txt}")
        except Exception:
            pass
        try:
            ctypes.windll.user32.MessageBoxW(
                None,
                f"GrindOS could not start Microsoft Edge WebView2 UI.\n\n"
                f"Please install Microsoft Edge WebView2 Runtime:\n"
                f"https://go.microsoft.com/fwlink/p/?LinkId=2124703\n\n"
                f"Error: {exc}\nLog: {EXPORT_DIR / 'grindos.log'}",
                "GrindOS Startup Error",
                0x10,
            )
        except Exception:
            pass


if __name__ == "__main__":
    main()
