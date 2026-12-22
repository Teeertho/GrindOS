"""
Real Custom Pet Sound Engine for GrindOS v1.6.3.

Plays the user's exact uploaded sound clips (22.05 kHz mono 16-bit PCM WAV)
bundled in `assets/sfx/`:
  - Cats (Mochi & Kuro) & Dogs (Shiro):
      * pet / rub (belly rub)  -> wiwiwi.wav
      * snack (eating)         -> meow1.wav
      * ambient (random)       -> wiwiwi.wav / meow1.wav
  - Kuromi:
      * pet (single click)     -> hello.wav
      * snack (double click)   -> bleeh.wav  (tongue out!)
      * rub (mouse wheel)      -> tuturu.wav (360° ballet spin!)
      * ambient (random)       -> hello.wav

Supports independent Mute (`enabled`) AND real-time Volume (`0..100%`)
via fast cached PCM scaling (stdlib `audioop.mul` with pure-Python fallback)
and reliable async Windows playback (`SND_FILENAME | SND_ASYNC | SND_NODEFAULT`).
"""

from __future__ import annotations

import os
import random
import struct
import sys
import tempfile
import threading
import wave
from pathlib import Path
from typing import Dict, List, Optional, Tuple

try:
    import audioop
except Exception:
    audioop = None

try:
    import winsound
except Exception:
    winsound = None


def _resolve_sfx_dir() -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return base / "assets" / "sfx"


SFX_DIR = _resolve_sfx_dir()
VOL_CACHE_DIR = Path(tempfile.gettempdir()) / "grindos_pet_sfx_v163"

# Exact user-requested mappings
SOUND_POOLS: Dict[str, Dict[str, List[str]]] = {
    "cat": {
        "pet": ["wiwiwi.wav"],
        "rub": ["wiwiwi.wav"],
        "snack": ["meow1.wav"],
        "ambient": ["wiwiwi.wav", "meow1.wav"],
        "snore": [],
    },
    "shiro": {
        "pet": ["wiwiwi.wav"],
        "rub": ["wiwiwi.wav"],
        "snack": ["meow1.wav"],
        "ambient": ["wiwiwi.wav", "meow1.wav"],
        "snore": [],
    },
    "kuromi": {
        "pet": ["hello.wav"],
        "snack": ["bleeh.wav"],
        "rub": ["tuturu.wav"],
        "ambient": ["hello.wav"],
        "snore": [],
    },
}

# Direct key lookup (for tests/backwards compatibility)
DIRECT_KEYS: Dict[str, List[str]] = {
    "wiwiwi": ["wiwiwi.wav"],
    "meow1": ["meow1.wav"],
    "hello": ["hello.wav"],
    "bleeh": ["bleeh.wav"],
    "tuturu": ["tuturu.wav"],
    "cat_meow": ["meow1.wav"],
    "cat_purr": ["wiwiwi.wav"],
    "cat_trill": ["wiwiwi.wav"],
    "cat_nom": ["meow1.wav"],
    "shiro_arf": ["wiwiwi.wav", "meow1.wav"],
    "shiro_pet": ["wiwiwi.wav"],
    "shiro_rub": ["wiwiwi.wav"],
    "shiro_nom": ["meow1.wav"],
    "kuromi_smile": ["hello.wav"],
    "kuromi_dance": ["bleeh.wav"],
    "kuromi_wink": ["tuturu.wav"],
}


def _scale_pcm16(frames: bytes, factor: float) -> bytes:
    factor = max(0.0, min(1.0, float(factor)))
    if factor >= 0.995:
        return frames
    if factor <= 0.001:
        return b"\x00" * len(frames)
    if audioop is not None:
        return audioop.mul(frames, 2, factor)
    # Pure-Python fallback
    count = len(frames) // 2
    samples = struct.unpack(f"<{count}h", frames)
    scaled = [max(-32767, min(32767, int(s * factor))) for s in samples]
    return struct.pack(f"<{count}h", *scaled)


class PetSoundBank:
    """Bundled custom WAV sound library with independent mute and 0-100% volume scaling."""

    def __init__(self, sfx_dir: Optional[Path] = None):
        self.sfx_dir = Path(sfx_dir) if sfx_dir is not None else SFX_DIR
        self._lock = threading.Lock()
        self._last_played: Dict[str, str] = {}
        self._raw_cache: Dict[str, Tuple[wave._wave_params, bytes]] = {}
        self._vol_file_cache: Dict[Tuple[str, int], str] = {}
        self.enabled: bool = True
        self._volume: int = 75
        try:
            VOL_CACHE_DIR.mkdir(parents=True, exist_ok=True)
        except Exception:
            pass

    @property
    def volume(self) -> int:
        return self._volume

    @volume.setter
    def volume(self, val: int) -> None:
        try:
            self._volume = max(0, min(100, int(round(float(val)))))
        except Exception:
            self._volume = 75

    def _existing_paths(self, filenames: List[str]) -> List[Path]:
        return [self.sfx_dir / f for f in filenames if (self.sfx_dir / f).is_file()]

    def has_sound(self, species: str, event: str) -> bool:
        return bool(self.list_files_for(species, event))

    def list_files_for(self, species: str, event: str) -> List[Path]:
        group = species if species in SOUND_POOLS else "cat"
        return self._existing_paths(SOUND_POOLS[group].get(event, []))

    def _pick_path(self, pool_key: str, filenames: List[str]) -> Optional[Path]:
        paths = self._existing_paths(filenames)
        if not paths:
            return None
        if len(paths) == 1:
            return paths[0]
        with self._lock:
            last = self._last_played.get(pool_key, "")
            choices = [p for p in paths if str(p) != last] or paths
            chosen = random.choice(choices)
            self._last_played[pool_key] = str(chosen)
            return chosen

    def _scaled_wav_path(self, source: Path, vol_pct: int) -> str:
        """Return a file path to a WAV scaled to `vol_pct` (quantized to steps of 2% for tiny cache)."""
        q_vol = max(0, min(100, int(round(vol_pct / 2.0) * 2)))
        if q_vol >= 100:
            return str(source)
        cache_key = (source.name, q_vol)
        with self._lock:
            cached = self._vol_file_cache.get(cache_key)
            if cached and os.path.exists(cached):
                return cached
            raw = self._raw_cache.get(source.name)
            if raw is None:
                with wave.open(str(source), "rb") as wf:
                    raw = (wf.getparams(), wf.readframes(wf.getnframes()))
                self._raw_cache[source.name] = raw
            params, frames = raw
            # Gentle perceptual curve so 25% feels softly quiet, 50% comfy, 100% full punch
            gain = (q_vol / 100.0) ** 1.35
            scaled_frames = _scale_pcm16(frames, gain)
            VOL_CACHE_DIR.mkdir(parents=True, exist_ok=True)
            out_path = VOL_CACHE_DIR / f"{source.stem}_v{q_vol}.wav"
            with wave.open(str(out_path), "wb") as wf:
                wf.setparams(params)
                wf.writeframes(scaled_frames)
            self._vol_file_cache[cache_key] = str(out_path)
            return str(out_path)

    def _play_file(self, path: Path) -> None:
        if not self.enabled or self._volume <= 0 or not winsound:
            return
        try:
            target = self._scaled_wav_path(path, self._volume)
            winsound.PlaySound(
                target,
                winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT,
            )
        except Exception:
            pass

    def play(self, key: str) -> None:
        if not self.enabled or self._volume <= 0 or not winsound:
            return
        filenames = DIRECT_KEYS.get(key)
        if not filenames:
            p = self.sfx_dir / (key if key.endswith(".wav") else f"{key}.wav")
            if p.is_file():
                self._play_file(p)
            return
        chosen = self._pick_path(f"key:{key}", filenames)
        if chosen is not None:
            self._play_file(chosen)

    def play_for(self, species: str, event: str) -> None:
        if not self.enabled or self._volume <= 0 or not winsound:
            return
        group = species if species in SOUND_POOLS else "cat"
        filenames = SOUND_POOLS[group].get(event)
        if not filenames:
            return
        chosen = self._pick_path(f"{group}:{event}", filenames)
        if chosen is not None:
            self._play_file(chosen)
