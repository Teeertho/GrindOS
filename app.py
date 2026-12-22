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

BASE_DIR = Path(__file__).parent
BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", BASE_DIR))
EXPORT_DIR = (
    Path(os.environ.get("APPDATA") or Path.home()) / "GrindOS" / "data"
    if getattr(sys, "frozen", False)
    else BASE_DIR / "data"
)
sys.path.insert(0, str(BASE_DIR))

from database import GrindDatabase, combo_info, level_progress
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

    def __init__(self, db: GrindDatabase, tracker: Win32Tracker, widget: Optional[MiniHudWidget] = None, popup: Optional[TrophyPopup] = None, quotes: Optional[QuoteManager] = None, pet: Optional[PetOverlay] = None):
        self.db = db
        self.tracker = tracker
        self.widget = widget
        self.popup = popup
        self.pet = pet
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
        self.session = SessionStats()

        self._live_state: Dict[str, Any] = {}
        self._events: List[Dict[str, Any]] = []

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
        retro_idle = bool(settings.get("retroactive_idle", True))

        snap = self.tracker.snapshot(
            primary_monitor_device=primary_dev,
            monitor_mode=monitor_mode,
            track_self=track_self,
            blacklisted_apps=blacklisted_apps,
        )
        idle_sec = float(snap["idle_seconds"])
        incognito_paused = bool(snap.get("incognito_active"))
        tracked_win = snap["tracked_window"]

        # Classify tracked app on Monitor 1 (never store anything for Incognito!)
        if incognito_paused:
            app_key = "__private__"
            app_name = "Private Window (Paused)"
            proc_name = ""
            site_label = ""
            mon_label = snap["target_monitor"]["label"]
            cat = "neutral"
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
                # Privacy pause: stop productivity timer completely while an Incognito/Private window is open!
                # Zero time, zero XP, zero gold, and zero tab info stored in DB.
                state = "paused"
                self.is_idle = False
                self._idle_retro_applied = False
                self._active_buffer.clear()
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

            cinfo_now = combo_info(self.focus_streak_sec)
            quote_now = self._current_quote_locked()
            self._live_state = {
                "work_mode": self.work_mode,
                "state": state,  # 'active' | 'idle' | 'chill'
                "idle_seconds": round(idle_sec, 1),
                "idle_limit": int(idle_limit),
                "idle_pct": round(min(100.0, (idle_sec / idle_limit) * 100.0), 1) if self.work_mode else 0.0,
                "is_idle": self.is_idle,
                "incognito_paused": incognito_paused,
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
                    "mode": "work" if (self.work_mode and not incognito_paused) else "chill",
                    "app_name": "PRIVATE · PAUSED" if incognito_paused else app_name,
                    "category": cat,
                    "productive_sec": qs["productive_sec"],
                    "idle_seconds": idle_sec,
                    "idle_limit": int(idle_limit),
                    "is_idle": self.is_idle,
                    "level": qs["level"],
                    "xp_progress": qs["progress"],
                    "combo_mult": cinfo_now["multiplier"],
                    "monitor_label": mon_label,
                    "show_quote": bool(settings.get("widget_quotes", True)),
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
                    "pet_volume": int(settings.get("pet_volume", 75)),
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
        if self.widget and "widget_enabled" in (updates or {}):
            self.widget.set_visible(bool(new_settings.get("widget_enabled")))
        if self.widget and self.widget.is_visible() and any(k in (updates or {}) for k in ("widget_quotes", "widget_cat", "widget_spotify", "active_theme", "idle_threshold_sec", "pet_enabled")):
            self.widget.update({
                "show_quote": bool(new_settings.get("widget_quotes", True)),
                "show_cat": bool(new_settings.get("widget_cat", True)) and not bool(new_settings.get("pet_enabled", True)),
                "show_spotify": bool(new_settings.get("widget_spotify", True)),
                "theme": new_settings.get("active_theme", "pastel_pop"),
                "idle_limit": int(new_settings.get("idle_threshold_sec", 10)),
            })
        if self.popup and "active_theme" in (updates or {}):
            self.popup.set_theme(str(new_settings.get("active_theme", "pastel_pop")))
        if self.pet and any(k in (updates or {}) for k in ("pet_enabled", "pet_species", "pet_equipped_cloth", "pet_equipped_toy", "pet_roam_pct", "active_theme", "pet_sound_enabled", "pet_volume")):
            ps = self.db.get_pet_state()
            self.pet.update({
                "species": ps["species"],
                "cloth": ps["equipped_cloth"],
                "toy": ps["equipped_toy"],
                "roam_pct": int(new_settings.get("pet_roam_pct", 20)),
                "pet_sound_enabled": bool(new_settings.get("pet_sound_enabled", True)),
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
                self.widget.update({
                    "theme": s.get("active_theme", "arcade_16"),
                    "mode": "work" if self.engine.work_mode else "chill",
                    "app_name": live.get("tracked", {}).get("app_name", "SCANNING..."),
                    "category": live.get("tracked", {}).get("category", "neutral"),
                    "productive_sec": qs["productive_sec"],
                    "idle_seconds": live.get("idle_seconds", 0.0),
                    "idle_limit": s.get("idle_threshold_sec", 10),
                    "is_idle": live.get("is_idle", False),
                    "level": qs["level"],
                    "xp_progress": qs["progress"],
                    "combo_mult": live.get("combo", {}).get("multiplier", 1.0),
                    "monitor_label": live.get("tracked", {}).get("monitor_label", "MON 1"),
                    "show_quote": bool(s.get("widget_quotes", True)),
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
        return self.db.redeem_reward(reward_id)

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


def main():
    icon_path = BUNDLE_DIR / "assets" / "grindos.ico"
    if not icon_path.exists() and not getattr(sys, "frozen", False):
        try:
            import make_icon
            make_icon.main()
        except Exception:
            pass

    db = GrindDatabase()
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
    widget.set_visible(bool(settings.get("widget_enabled", False)))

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

    engine = GrindEngine(db, tracker, widget=widget, popup=popup, quotes=quotes_mgr, pet=pet)

    def full_quit():
        lifecycle["force_quit"] = True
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
