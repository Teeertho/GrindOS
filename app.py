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
from tracker import Win32Tracker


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

    def __init__(self, db: GrindDatabase, tracker: Win32Tracker):
        self.db = db
        self.tracker = tracker
        self._lock = threading.RLock()
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None

        settings = self.db.get_settings()
        self.work_mode: bool = bool(settings.get("start_in_work_mode", True))
        self.is_idle: bool = False
        self.focus_streak_sec: float = 0.0
        self.last_combo_mult: float = 1.0
        self.last_level: int = level_progress(int(self.db.get_dashboard_data()["profile"]["total_xp"]))["level"]
        self.last_active_app: Optional[Dict[str, Any]] = None
        self._idle_retro_applied: bool = False
        self._active_buffer: List[Dict[str, Any]] = []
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
                # Keep tracking resilient no matter what Win32 throws
                with self._lock:
                    self._live_state["error"] = str(exc)

            self._stop_event.wait(0.85)

    def _tick(self, dt_sec: float, now_ts: float):
        settings = self.db.get_settings()
        idle_limit = max(3.0, float(settings.get("idle_threshold_sec", 10)))
        monitor_mode = str(settings.get("monitor_mode", "primary_only"))
        primary_dev = str(settings.get("primary_monitor_device", ""))
        track_self = bool(settings.get("track_self", False))
        retro_idle = bool(settings.get("retroactive_idle", True))

        snap = self.tracker.snapshot(
            primary_monitor_device=primary_dev,
            monitor_mode=monitor_mode,
            track_self=track_self,
        )
        idle_sec = float(snap["idle_seconds"])
        tracked_win = snap["tracked_window"]

        # Classify tracked app on Monitor 1
        if tracked_win:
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

                        cur_lvl = self.db.get_level()
                        if cur_lvl > self.last_level:
                            self.last_level = cur_lvl
                            self._push_event("level_up", {"level": cur_lvl})

                    self.last_active_app = {
                        "app_name": app_name,
                        "process_name": proc_name,
                        "category": cat,
                    }

            cinfo_now = combo_info(self.focus_streak_sec)
            self._live_state = {
                "work_mode": self.work_mode,
                "state": state,  # 'active' | 'idle' | 'chill'
                "idle_seconds": round(idle_sec, 1),
                "idle_limit": int(idle_limit),
                "idle_pct": round(min(100.0, (idle_sec / idle_limit) * 100.0), 1) if self.work_mode else 0.0,
                "is_idle": self.is_idle,
                "xp_tick": round(xp_gain, 2),
                "combo": cinfo_now,
                "tracked": {
                    "app_key": app_key,
                    "app_name": app_name,
                    "process_name": proc_name,
                    "site_label": site_label,
                    "category": cat,
                    "monitor_label": mon_label,
                    "title": tracked_win["title"] if tracked_win else "No active window on Monitor 1",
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

    def __init__(self, db: GrindDatabase, engine: GrindEngine, tracker: Win32Tracker, window_ref: Dict[str, Any]):
        self.db = db
        self.engine = engine
        self.tracker = tracker
        self.window_ref = window_ref

    def get_state(self) -> Dict[str, Any]:
        dash = self.db.get_dashboard_data()
        live = self.engine.get_live_state()
        events = self.engine.drain_events()
        return {**dash, "live": live, "events": events}

    def toggle_work_mode(self, target: Optional[bool] = None) -> Dict[str, Any]:
        return self.engine.toggle_work_mode(target)

    def update_settings(self, updates: Dict[str, Any]) -> Dict[str, Any]:
        new_settings = self.db.update_settings(updates or {})
        return {"ok": True, "settings": new_settings}

    def set_app_category(
        self, app_key: str, process_name: str, site_label: str, app_name: str, category: str
    ) -> Dict[str, Any]:
        self.db.set_app_category(app_key, process_name, site_label, app_name, category)
        return {"ok": True}

    def claim_quest(self, quest_id: str) -> Dict[str, Any]:
        res = self.db.claim_quest(quest_id)
        if res.get("ok"):
            for ach in res.get("new_achievements", []):
                self.engine._push_event("achievement", {"achievement": ach})
        return res

    def redeem_reward(self, reward_id: str) -> Dict[str, Any]:
        return self.db.redeem_reward(reward_id)

    def add_custom_reward(self, name: str, description: str, cost: int, icon: str = "gift") -> Dict[str, Any]:
        return self.db.add_custom_reward(name, description, cost, icon)

    def delete_custom_reward(self, reward_id: str) -> Dict[str, Any]:
        ok = self.db.delete_custom_reward(reward_id)
        return {"ok": ok}

    def select_theme(self, theme_id: str) -> Dict[str, Any]:
        return self.db.unlock_or_equip_theme(theme_id)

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
    tracker = Win32Tracker(self_title_marker="GrindOS")
    engine = GrindEngine(db, tracker)
    window_ref: Dict[str, Any] = {}
    api = GrindAPI(db, engine, tracker, window_ref)

    engine.start()

    ui_path = BUNDLE_DIR / "ui" / "index.html"
    window = webview.create_window(
        title="GrindOS — Arcade Productivity Tracker",
        url=ui_path.as_uri(),
        js_api=api,
        width=1280,
        height=820,
        min_size=(960, 640),
        background_color="#0d0f1a",
        text_select=False,
    )
    window_ref["window"] = window

    def on_closing():
        if engine.work_mode:
            summary = engine.session.to_summary()
            if summary["productive_sec"] + summary["idle_sec"] + summary["unproductive_sec"] >= 5:
                db.complete_session(summary)
        engine.stop()

    window.events.closing += on_closing

    webview.start(
        debug=False,
        icon=str(icon_path) if icon_path.exists() else None,
        gui="edgechromium",
    )


if __name__ == "__main__":
    main()
