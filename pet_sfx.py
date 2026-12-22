"""
Pure-Python Synthesized Cute Pet Sound Engine (zero external files/deps!).

Generates tiny PCM WAV buffers in memory and plays them asynchronously via
Windows `winsound.PlaySound(..., SND_MEMORY | SND_ASYNC | SND_NODEFAULT)`.
"""

from __future__ import annotations

import io
import math
import struct
import threading
import wave
from typing import Dict, List, Tuple

try:
    import winsound
except Exception:
    winsound = None

SR = 22050


def _render_notes(segments: List[Tuple[float, float, float, str, float]]) -> bytes:
    """
    Each segment: (f_start_hz, f_end_hz, duration_sec, wave_type, volume)
    wave_type: 'sine' | 'tri' | 'soft_sq' | 'purr' | 'snore'
    """
    frames = bytearray()
    for f0, f1, dur, wtype, vol in segments:
        n = max(1, int(SR * dur))
        phase = 0.0
        for i in range(n):
            t = i / n
            freq = f0 + (f1 - f0) * t
            phase += (2.0 * math.pi * freq) / SR
            # Soft cute envelope (no harsh clicks!)
            env = min(1.0, i / max(1, int(SR * 0.015))) * (1.0 - t) ** 0.7
            if wtype == "sine":
                s = math.sin(phase)
            elif wtype == "tri":
                s = (2.0 / math.pi) * math.asin(math.sin(phase))
            elif wtype == "soft_sq":
                s = 0.6 * math.sin(phase) + 0.22 * math.sin(3 * phase)
            elif wtype == "purr":
                # Cozy vibrating cat purr modulation
                am = 0.55 + 0.45 * math.sin(2.0 * math.pi * 26.0 * (i / SR))
                s = (0.7 * math.sin(phase) + 0.3 * math.sin(2 * phase)) * am
                env = min(1.0, t * 5) * min(1.0, (1.0 - t) * 4)
            elif wtype == "snore":
                # Soft gentle rising/falling sleepy snore hum
                am = 0.65 + 0.35 * math.sin(2.0 * math.pi * 16.0 * (i / SR))
                s = math.sin(phase) * am
                env = math.sin(math.pi * t) ** 1.3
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
    """Lazy-cached cute sound library for Mochi/Kuro (cat), Shiro (dog), and Kuromi."""

    def __init__(self):
        self._cache: Dict[str, bytes] = {}
        self._lock = threading.Lock()
        self.enabled = True

    def _build(self, key: str) -> bytes:
        # Cat sounds (Mochi & Kuro)
        if key == "cat_meow":
            return _render_notes([
                (520, 860, 0.14, "tri", 0.22),
                (860, 560, 0.22, "sine", 0.20),
            ])
        if key == "cat_purr":
            return _render_notes([
                (110, 96, 0.42, "purr", 0.22),
                (660, 780, 0.08, "sine", 0.14),
            ])
        if key == "cat_trill":
            return _render_notes([
                (540, 920, 0.11, "sine", 0.22),
                (700, 1180, 0.13, "tri", 0.20),
            ])
        if key == "cat_nom":
            return _render_notes([
                (440, 620, 0.07, "soft_sq", 0.16),
                (0, 0, 0.05, "sine", 0.0),
                (520, 740, 0.08, "soft_sq", 0.16),
            ])
        if key == "cat_snore":
            return _render_notes([
                (165, 225, 0.38, "snore", 0.11),
                (0, 0, 0.12, "sine", 0.0),
                (210, 150, 0.30, "snore", 0.09),
            ])

        # Dog sounds (Shiro)
        if key == "shiro_arf":
            return _render_notes([
                (360, 640, 0.08, "soft_sq", 0.22),
                (560, 290, 0.09, "tri", 0.20),
            ])
        if key == "shiro_pet":
            return _render_notes([
                (460, 720, 0.09, "tri", 0.20),
                (0, 0, 0.04, "sine", 0.0),
                (520, 820, 0.10, "sine", 0.18),
            ])
        if key == "shiro_rub":
            return _render_notes([
                (420, 760, 0.09, "soft_sq", 0.20),
                (0, 0, 0.04, "sine", 0.0),
                (560, 960, 0.11, "tri", 0.20),
            ])
        if key == "shiro_nom":
            return _render_notes([
                (340, 500, 0.07, "soft_sq", 0.18),
                (0, 0, 0.05, "sine", 0.0),
                (390, 620, 0.08, "soft_sq", 0.18),
            ])
        if key == "shiro_snore":
            return _render_notes([
                (140, 200, 0.36, "snore", 0.12),
                (0, 0, 0.14, "sine", 0.0),
                (180, 130, 0.30, "snore", 0.09),
            ])

        # Kuromi sounds (cute playful gothic-idol chimes!)
        if key == "kuromi_smile":
            return _render_notes([
                (659, 784, 0.08, "tri", 0.18),
                (988, 1175, 0.12, "sine", 0.20),
            ])
        if key == "kuromi_dance":
            return _render_notes([
                (587, 587, 0.07, "soft_sq", 0.16),
                (784, 784, 0.07, "soft_sq", 0.16),
                (880, 988, 0.10, "tri", 0.18),
                (1175, 1319, 0.14, "sine", 0.18),
            ])
        if key == "kuromi_wink":
            return _render_notes([
                (880, 1397, 0.09, "sine", 0.20),
                (1175, 1568, 0.11, "tri", 0.16),
            ])
        if key == "kuromi_snore":
            return _render_notes([
                (260, 310, 0.35, "snore", 0.08),
                (0, 0, 0.12, "sine", 0.0),
                (290, 220, 0.30, "snore", 0.07),
            ])
        return b""

    def play(self, key: str):
        if not self.enabled or not winsound:
            return
        with self._lock:
            wav = self._cache.get(key)
            if wav is None:
                wav = self._build(key)
                self._cache[key] = wav
        if not wav:
            return
        try:
            winsound.PlaySound(wav, winsound.SND_MEMORY | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
        except Exception:
            pass

    def play_for(self, species: str, event: str):
        if species == "shiro":
            mapping = {"ambient": "shiro_arf", "pet": "shiro_pet", "snack": "shiro_nom", "rub": "shiro_rub", "snore": "shiro_snore"}
        elif species == "kuromi":
            mapping = {"ambient": "kuromi_smile", "pet": "kuromi_smile", "snack": "kuromi_dance", "rub": "kuromi_wink", "snore": "kuromi_snore"}
        else:
            mapping = {"ambient": "cat_meow", "pet": "cat_purr", "snack": "cat_nom", "rub": "cat_trill", "snore": "cat_snore"}
        key = mapping.get(event)
        if key:
            self.play(key)
