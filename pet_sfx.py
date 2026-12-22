"""
Real Recorded Cute Pet & Baby Sound Engine for GrindOS v1.6.2.

Plays bundled 22.05 kHz mono 16-bit PCM WAV recordings from `assets/sfx/`
sourced from Wikimedia Commons (CC / Public Domain) — zero harsh synthesized beeps!

Supports both source execution (`python app.py`) and PyInstaller `--onedir`
frozen builds (`sys._MEIPASS/assets/sfx`).

Note on Windows audio:
Python's `winsound.PlaySound` throws `RuntimeError('Cannot play asynchronously from memory')`
with `SND_MEMORY | SND_ASYNC`, so we always pass real file paths with
`SND_FILENAME | SND_ASYNC | SND_NODEFAULT`.
"""

from __future__ import annotations

import random
import sys
import threading
from pathlib import Path
from typing import Dict, List

try:
    import winsound
except Exception:
    winsound = None


def _resolve_sfx_dir() -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return base / "assets" / "sfx"


SFX_DIR = _resolve_sfx_dir()

# Mapping of (species_group, event) -> candidate real WAV filenames in assets/sfx/
SOUND_POOLS: Dict[str, Dict[str, List[str]]] = {
    "cat": {
        "ambient": ["cat_meow.wav", "cat_meow2.wav", "cat_trill.wav"],
        "pet": ["cat_purr.wav", "cat_purr2.wav"],
        "snack": ["cat_meow.wav", "cat_trill.wav", "cat_meow2.wav"],
        "rub": ["cat_trill.wav", "cat_purr.wav", "cat_meow.wav"],
        "snore": ["snore.wav", "cat_purr2.wav"],
    },
    "shiro": {
        "ambient": ["puppy_yip.wav", "dog_bark.wav", "dog_bark2.wav"],
        "pet": ["puppy_yip.wav", "dog_bark2.wav"],
        "snack": ["puppy_yip.wav", "dog_bark.wav"],
        "rub": ["puppy_yip.wav", "dog_bark.wav", "dog_bark2.wav"],
        "snore": ["snore.wav"],
    },
    "kuromi": {
        "ambient": ["baby_laugh.wav", "baby_giggle.wav"],
        "pet": ["baby_giggle.wav", "baby_laugh.wav"],
        "snack": ["baby_laugh.wav", "baby_giggle.wav"],
        "rub": ["baby_giggle.wav", "baby_laugh.wav"],
        "snore": ["snore.wav"],
    },
}

# Backwards-compatible direct key mapping (if anything calls play(key) directly)
DIRECT_KEYS: Dict[str, List[str]] = {
    "cat_meow": ["cat_meow.wav", "cat_meow2.wav"],
    "cat_purr": ["cat_purr.wav", "cat_purr2.wav"],
    "cat_trill": ["cat_trill.wav", "cat_meow.wav"],
    "cat_nom": ["cat_meow.wav", "cat_trill.wav"],
    "cat_snore": ["snore.wav", "cat_purr2.wav"],
    "shiro_arf": ["puppy_yip.wav", "dog_bark.wav", "dog_bark2.wav"],
    "shiro_pet": ["puppy_yip.wav", "dog_bark2.wav"],
    "shiro_rub": ["puppy_yip.wav", "dog_bark.wav"],
    "shiro_nom": ["puppy_yip.wav", "dog_bark.wav"],
    "shiro_snore": ["snore.wav"],
    "kuromi_smile": ["baby_laugh.wav", "baby_giggle.wav"],
    "kuromi_dance": ["baby_giggle.wav", "baby_laugh.wav"],
    "kuromi_wink": ["baby_laugh.wav", "baby_giggle.wav"],
    "kuromi_snore": ["snore.wav"],
}


class PetSoundBank:
    """Bundled real WAV sound library for Mochi/Kuro (cat), Shiro (dog/puppy), and Kuromi (baby laughs)."""

    def __init__(self, sfx_dir: Path | None = None):
        self.sfx_dir = Path(sfx_dir) if sfx_dir is not None else SFX_DIR
        self._lock = threading.Lock()
        self._last_played: Dict[str, str] = {}
        self.enabled = True

    def _existing_paths(self, filenames: List[str]) -> List[Path]:
        paths: List[Path] = []
        for fname in filenames:
            p = self.sfx_dir / fname
            if p.is_file():
                paths.append(p)
        return paths

    def _pick_path(self, pool_key: str, filenames: List[str]) -> Path | None:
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

    def list_files_for(self, species: str, event: str) -> List[Path]:
        group = species if species in SOUND_POOLS else "cat"
        filenames = SOUND_POOLS[group].get(event, [])
        return self._existing_paths(filenames)

    def _play_file(self, path: Path) -> None:
        if not self.enabled or not winsound:
            return
        try:
            winsound.PlaySound(
                str(path),
                winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT,
            )
        except Exception:
            pass

    def play(self, key: str) -> None:
        if not self.enabled or not winsound:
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
        if not self.enabled or not winsound:
            return
        group = species if species in SOUND_POOLS else "cat"
        filenames = SOUND_POOLS[group].get(event)
        if not filenames:
            return
        chosen = self._pick_path(f"{group}:{event}", filenames)
        if chosen is not None:
            self._play_file(chosen)
