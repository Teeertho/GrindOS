"""
48-Hour Auto-Rotating Debug Log Collector for GrindOS v1.7.0.

Stores structured session logs in `%APPDATA%/GrindOS/data/grindos_logs.jsonl`
(or `data/grindos_logs.jsonl` when running from source). Automatically purges
entries older than 48 hours so disk usage stays tiny forever.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import sys
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

RETENTION_SECONDS = 48 * 3600  # 48 hours


def default_log_path() -> Path:
    if getattr(sys, "frozen", False):
        base = Path(os.environ.get("APPDATA") or Path.home()) / "GrindOS" / "data"
    else:
        base = Path(__file__).parent / "data"
    return base / "grindos_logs.jsonl"


class GrindLogger:
    """Thread-safe JSONL session log collector with automatic 48-hour cleanup."""

    def __init__(self, path: Optional[Path] = None, retention_sec: float = RETENTION_SECONDS):
        self.path = Path(path) if path is not None else default_log_path()
        self.retention_sec = float(retention_sec)
        self._lock = threading.RLock()
        self._writes_since_prune = 0
        self._last_prune_ts = 0.0
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
        except Exception:
            pass
        self.prune()

    def log(self, tag: str, message: str, level: str = "INFO") -> None:
        now_ts = time.time()
        entry = {
            "ts": round(now_ts, 2),
            "time": dt.datetime.fromtimestamp(now_ts).strftime("%Y-%m-%d %H:%M:%S"),
            "level": str(level).upper(),
            "tag": str(tag).upper(),
            "msg": str(message),
        }
        line = json.dumps(entry, ensure_ascii=False) + "\n"
        with self._lock:
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                with open(self.path, "a", encoding="utf-8") as fh:
                    fh.write(line)
                self._writes_since_prune += 1
                if self._writes_since_prune >= 120 or (now_ts - self._last_prune_ts) >= 600.0:
                    self.prune()
            except Exception:
                pass

    def prune(self) -> int:
        """Delete all log entries older than retention_sec (48h). Returns number removed."""
        cutoff = time.time() - self.retention_sec
        with self._lock:
            self._writes_since_prune = 0
            self._last_prune_ts = time.time()
            if not self.path.exists():
                return 0
            kept: List[str] = []
            removed = 0
            try:
                with open(self.path, "r", encoding="utf-8", errors="replace") as fh:
                    for raw in fh:
                        s = raw.strip()
                        if not s:
                            continue
                        try:
                            obj = json.loads(s)
                            if float(obj.get("ts", 0)) >= cutoff:
                                kept.append(s)
                            else:
                                removed += 1
                        except Exception:
                            removed += 1
                tmp = self.path.with_suffix(".tmp")
                with open(tmp, "w", encoding="utf-8") as fh:
                    for k in kept:
                        fh.write(k + "\n")
                os.replace(tmp, self.path)
            except Exception:
                pass
            return removed

    def get_logs(self, limit: int = 500) -> List[Dict[str, Any]]:
        self.prune()
        out: List[Dict[str, Any]] = []
        with self._lock:
            if not self.path.exists():
                return out
            try:
                with open(self.path, "r", encoding="utf-8", errors="replace") as fh:
                    lines = [ln.strip() for ln in fh if ln.strip()]
                for s in lines[-max(1, int(limit)):]:
                    try:
                        out.append(json.loads(s))
                    except Exception:
                        pass
            except Exception:
                pass
        return out

    def get_text(self, limit: int = 500) -> str:
        logs = self.get_logs(limit=limit)
        if not logs:
            return "(No logs recorded in the last 48 hours.)"
        return "\n".join(
            f"[{e.get('time', '')}] [{e.get('level', 'INFO')}] [{e.get('tag', 'SYS')}] {e.get('msg', '')}"
            for e in logs
        )

    def count(self) -> int:
        with self._lock:
            if not self.path.exists():
                return 0
            try:
                with open(self.path, "r", encoding="utf-8", errors="replace") as fh:
                    return sum(1 for ln in fh if ln.strip())
            except Exception:
                return 0

    def clear(self) -> None:
        with self._lock:
            try:
                if self.path.exists():
                    self.path.write_text("", encoding="utf-8")
                self._writes_since_prune = 0
                self._last_prune_ts = time.time()
            except Exception:
                pass

    def export_txt(self, out_dir: Optional[Path] = None, limit: int = 2000) -> Path:
        folder = Path(out_dir) if out_dir is not None else self.path.parent
        folder.mkdir(parents=True, exist_ok=True)
        stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
        dest = folder / f"grindos_logs_{stamp}.txt"
        dest.write_text(self.get_text(limit=limit), encoding="utf-8")
        return dest
