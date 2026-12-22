"""
Pure-Python Synthesized Cute Pet Sound Engine for GrindOS.

FIX in v1.6.1:
Python's `winsound.PlaySound` throws `RuntimeError('Cannot play asynchronously from memory')`
when combining `SND_MEMORY | SND_ASYNC`. We now write cached WAV files to `%TEMP%/grindos_sfx/`
and play them cleanly with `SND_FILENAME | SND_ASYNC` (with a daemon-thread `SND_MEMORY` fallback).
"""

from __future__ import annotations

import io
import math
import os
import struct
import tempfile
import threading
import wave
from pathlib import Path
from typing import Dict, List, Tuple

try:
    import winsound
except Exception:
    winsound = None

SR = 22050
SFX_DIR = Path(tempfile.gettempdir()) / "grindos_sfx_v161"


def _render_notes(segments: List[Tuple[float, float, float, str, float]]) -> bytes:
    frames = bytearray()
    for f0, f1, dur, wtype, vol in segments:
        n = max(1, int(SR * dur))
        phase = 0.0
        for i in range(n):
            t = i / n
            freq = f0 + (f1 - f0) * t
            phase += (2.0 * math.pi * freq) / SR
            env = min(1.0, i / max(1, int(SR * 0.012))) * (1.0 - t) ** 0.55
            if freq <= 1.0 or vol <= 0.0:
                s = 0.0
            elif wtype == "sine":
                s = math.sin(phase)
            elif wtype == "tri":
                s = (2.0 / math.pi) * math.asin(math.sin(phase))
            elif wtype == "soft_sq":
                s = 0.62 * math.sin(phase) + 0.24 * math.sin(3 * phase)
            elif wtype == "purr":
                am = 0.48 + 0.52 * math.sin(2.0 * math.pi * 25.0 * (i / SR))
                s = (0.72 * math.sin(phase) + 0.28 * math.sin(2 * phase)) * am
                env = min(1.0, t * 5.0) * min(1.0, (1.0 - t) * 4.0)
            elif wtype == "snore":
                am = 0.58 + 0.42 * math.sin(2.0 * math.pi * 15.0 * (i / SR))
                s = (0.8 * math.sin(phase) + 0.2 * math.sin(2 * phase)) * am
                env = math.sin(math.pi * t) ** 1.1
            else:
                s = math.sin(phase)
            sample = int(max(-32767, min(32767, s * env * vol * 32767)))
            frames.extend(struct.pack("<h", sample))

    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(bytes(frames))
    return buf.getvalue()


class PetSoundBank:
    """Cached WAV sound library for Mochi/Kuro (cat), Shiro (dog), and Kuromi."""

    def __init__(self):
        self._wav_cache: Dict[str, bytes] = {}
        self._file_cache: Dict[str, str] = {}
        self._lock = threading.Lock()
        self.enabled = True
        try:
            SFX_DIR.mkdir(parents=True, exist_ok=True)
        except Exception:
            pass

    def _build(self, key: str) -> bytes:
        # Cat sounds (Mochi & Kuro)
        if key == "cat_meow":
            return _render_notes([
                (520, 880, 0.14, "tri", 0.42),
                (880, 560, 0.24, "sine", 0.38),
            ])
        if key == "cat_purr":
            return _render_notes([
                (118, 98, 0.46, "purr", 0.44),
                (660, 820, 0.09, "sine", 0.26),
            ])
        if key == "cat_trill":
            return _render_notes([
                (560, 940, 0.12, "sine", 0.40),
                (720, 1220, 0.15, "tri", 0.36),
            ])
        if key == "cat_nom":
            return _render_notes([
                (440, 660, 0.075, "soft_sq", 0.34),
                (0, 0, 0.05, "sine", 0.0),
                (540, 790, 0.085, "soft_sq", 0.34),
            ])
        if key == "cat_snore":
            return _render_notes([
                (165, 235, 0.40, "snore", 0.30),
                (0, 0, 0.14, "sine", 0.0),
                (215, 150, 0.34, "snore", 0.24),
            ])

        # Dog sounds (Shiro)
        if key == "shiro_arf":
            return _render_notes([
                (380, 680, 0.085, "soft_sq", 0.42),
                (580, 300, 0.095, "tri", 0.38),
            ])
        if key == "shiro_pet":
            return _render_notes([
                (480, 740, 0.09, "tri", 0.38),
                (0, 0, 0.04, "sine", 0.0),
                (540, 840, 0.11, "sine", 0.36),
            ])
        if key == "shiro_rub":
            return _render_notes([
                (440, 780, 0.09, "soft_sq", 0.40),
                (0, 0, 0.04, "sine", 0.0),
                (580, 990, 0.12, "tri", 0.38),
            ])
        if key == "shiro_nom":
            return _render_notes([
                (350, 520, 0.075, "soft_sq", 0.34),
                (0, 0, 0.05, "sine", 0.0),
                (410, 660, 0.09, "soft_sq", 0.34),
            ])
        if key == "shiro_snore":
            return _render_notes([
                (140, 210, 0.38, "snore", 0.32),
                (0, 0, 0.14, "sine", 0.0),
                (185, 130, 0.32, "snore", 0.26),
            ])

        # Kuromi sounds (cute playful gothic-idol chimes!)
        if key == "kuromi_smile":
            return _render_notes([
                (659, 784, 0.08, "tri", 0.36),
                (988, 1175, 0.13, "sine", 0.38),
            ])
        if key == "kuromi_dance":
            return _render_notes([
                (587, 587, 0.07, "soft_sq", 0.34),
                (784, 784, 0.07, "soft_sq", 0.34),
                (880, 988, 0.10, "tri", 0.36),
                (1175, 1319, 0.16, "sine", 0.38),
            ])
        if key == "kuromi_wink":
            return _render_notes([
                (880, 1397, 0.09, "sine", 0.38),
                (1175, 1568, 0.12, "tri", 0.34),
            ])
        if key == "kuromi_snore":
            return _render_notes([
                (260, 320, 0.36, "snore", 0.24),
                (0, 0, 0.12, "sine", 0.0),
                (290, 220, 0.32, "snore", 0.20),
            ])
        return b""

    def _ensure_file(self, key: str) -> Tuple[bytes, str]:
        with self._lock:
            wav = self._wav_cache.get(key)
            if wav is None:
                wav = self._build(key)
                self._wav_cache[key] = wav
            fpath = self._file_cache.get(key, "")
            if wav and (not fpath or not os.path.exists(fpath)):
                try:
                    p = SFX_DIR / f"{key}.wav"
                    p.write_bytes(wav)
                    fpath = str(p)
                    self._file_cache[key] = fpath
                except Exception:
                    fpath = ""
            return wav, fpath

    def play(self, key: str):
        if not self.enabled or not winsound:
            return
        wav, fpath = self._ensure_file(key)
        if not wav:
            return
        # Reliable async playback from cached temp WAV file
        if fpath:
            try:
                winsound.PlaySound(fpath, winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
                return
            except Exception:
                pass
        # Fallback: synchronous SND_MEMORY on a background daemon thread
        def _sync_play():
            try:
                winsound.PlaySound(wav, winsound.SND_MEMORY | winsound.SND_NODEFAULT)
            except Exception:
                pass
        threading.Thread(target=_sync_play, daemon=True, name="PetSfxPlay").start()

    def play_for(self, species: str, event: str):
        if species == "shiro":
            mapping = {
                "ambient": "shiro_arf", "pet": "shiro_pet", "snack": "shiro_nom",
                "rub": "shiro_rub", "snore": "shiro_snore",
            }
        elif species == "kuromi":
            mapping = {
                "ambient": "kuromi_smile", "pet": "kuromi_smile", "snack": "kuromi_dance",
                "rub": "kuromi_wink", "snore": "kuromi_snore",
            }
        else:
            mapping = {
                "ambient": "cat_meow", "pet": "cat_purr", "snack": "cat_nom",
                "rub": "cat_trill", "snore": "cat_snore",
            }
        key = mapping.get(event)
        if key:
            self.play(key)
