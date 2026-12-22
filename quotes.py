"""
Real-life & curated motivational quotes for GrindOS.

- Ships with 42 timeless built-in quotes from real people + gamer/creator lines.
- Optionally fetches fresh real-life quotes asynchronously from public JSON APIs
  (zenquotes.io with dummyjson.com fallback) and caches them locally in
  `quotes_cache.json` so offline mode always works.
"""

from __future__ import annotations

import json
import random
import threading
import urllib.request
from pathlib import Path
from typing import List, Optional, Tuple

WORK_QUOTES: List[Tuple[str, str]] = [
    ("MARCUS AURELIUS", "Waste no more time arguing what a good person should be. Be one."),
    ("SENECA", "We suffer more often in imagination than in reality."),
    ("BRUCE LEE", "Long-term consistency trumps short-term intensity."),
    ("MIYAMOTO MUSASHI", "Do nothing that is of no use."),
    ("EPICTETUS", "First say to yourself what you would be; and then do what you have to do."),
    ("KOBE BRYANT", "Rest at the end, not in the middle."),
    ("MUHAMMAD ALI", "Don't count the days, make the days count."),
    ("LAO TZU", "The journey of a thousand miles begins with one step."),
    ("ALBERT EINSTEIN", "A person who never made a mistake never tried anything new."),
    ("THEODORE ROOSEVELT", "Do what you can, with what you have, where you are."),
    ("MICHAEL JORDAN", "I can accept failure. I can't accept not trying."),
    ("WALT DISNEY", "The way to get started is to quit talking and begin doing."),
    ("LEONARDO DA VINCI", "Simplicity is the ultimate sophistication."),
    ("MARCUS AURELIUS", "What stands in the way becomes the way."),
    ("BRUCE LEE", "Be water, my friend."),
    ("HERACLITUS", "No man ever steps in the same river twice."),
    ("SUN TZU", "Opportunities multiply as they are seized."),
    ("MAYA ANGELOU", "Do the best you can until you know better. Then do better."),
    ("STEVE JOBS", "Stay hungry. Stay foolish."),
    ("WINSTON CHURCHILL", "If you are going through hell, keep going."),
    ("NELSON MANDELA", "It always seems impossible until it's done."),
    ("SENECA", "Luck is what happens when preparation meets opportunity."),
    ("ERNEST HEMINGWAY", "True nobility is being superior to your former self."),
    ("NIETZSCHE", "He who has a why to live can bear almost any how."),
    ("CONFUCIUS", "It does not matter how slowly you go as long as you do not stop."),
    ("PABLO PICASSO", "Action is the foundational key to all success."),
    ("BENJAMIN FRANKLIN", "Energy and persistence conquer all things."),
    ("NIKOLA TESLA", "The present is theirs; the future, for which I worked, is mine."),
    ("KOBE BRYANT", "Great things come from hard work and perseverance. No excuses."),
    ("NAVAL RAVIKANT", "Play long-term games with long-term people."),
    ("ARNOLD S.", "Strength does not come from winning. Struggles develop strengths."),
    ("PLATO", "The beginning is the most important part of the work."),
    ("MARK TWAIN", "The secret of getting ahead is getting started."),
    ("SOCRATES", "The unexamined life is not worth living."),
    ("JOCKO WILLINK", "Discipline equals freedom."),
    ("RICHARD FEYNMAN", "You must not fool yourself — and you are the easiest person to fool."),
    ("GOETHE", "Knowing is not enough; we must apply. Willing is not enough; we must do."),
    ("RUMI", "What you seek is seeking you."),
    ("COACH", "Alt+Tab is the final boss. Keep your blade on Monitor 1."),
    ("SYSTEM", "Every masterpiece started as an ugly timeline at 2 AM."),
    ("COACH", "Discipline is pressing Ctrl+S before the crash happens."),
    ("QUEST", "Small daily combos beat one heroic Sunday binge."),
]

IDLE_QUOTES: List[Tuple[str, str]] = [
    ("SENECA", "While we are postponing, life speeds by."),
    ("ALERT", "AFK detected! Move the mouse to keep your streak alive."),
    ("BRUCE LEE", "If you love life, don't waste time — time is what life is made of."),
    ("COACH", "Quick stretch or rabbit hole? Monitor 1 is waiting."),
]

CHILL_QUOTES: List[Tuple[str, str]] = [
    ("JOHN LENNON", "Time you enjoy wasting is not wasted time."),
    ("SENECA", "The mind must be given relaxation; it rises sharper after rest."),
    ("SAVE PT", "Chill Mode active. Rest your eyes, zero AFK penalty."),
    ("EPICURUS", "Do not spoil what you have by desiring what you have not."),
]


class QuoteManager:
    """Combines curated built-in quotes with cached online real-life quotes."""

    def __init__(self, cache_path: Path):
        self.cache_path = cache_path
        self._lock = threading.RLock()
        self._pool: List[Tuple[str, str]] = list(WORK_QUOTES)
        self._fetching = False
        self.online_count = 0
        self._load_cache()

    def _load_cache(self):
        if not self.cache_path.exists():
            return
        try:
            data = json.loads(self.cache_path.read_text(encoding="utf-8"))
            cleaned = [
                (str(item["author"]).upper()[:26], str(item["text"]).strip())
                for item in data
                if item.get("text") and 12 <= len(str(item["text"]).strip()) <= 135
            ]
            if cleaned:
                self._merge_quotes(cleaned)
        except Exception:
            pass

    def _merge_quotes(self, items: List[Tuple[str, str]]):
        with self._lock:
            seen = {t.lower() for _, t in self._pool}
            added = []
            for author, text in items:
                if text.lower() in seen:
                    continue
                seen.add(text.lower())
                added.append((author.upper()[:26] or "QUOTE", text))
            if added:
                self._pool.extend(added)
                random.shuffle(self._pool)
                self.online_count += len(added)

    def get_quote(self, idx: int, mode: str = "work", is_idle: bool = False) -> dict:
        if mode == "chill":
            pool = CHILL_QUOTES
        elif is_idle:
            pool = IDLE_QUOTES
        else:
            with self._lock:
                pool = self._pool
        speaker, text = pool[idx % len(pool)]
        return {"speaker": speaker, "text": text}

    def fetch_online_async(self, on_done: Optional[callable] = None):
        if self._fetching:
            return
        self._fetching = True

        def worker():
            fetched: List[Tuple[str, str]] = []
            # 1. ZenQuotes (50 crisp famous quotes)
            try:
                req = urllib.request.Request(
                    "https://zenquotes.io/api/quotes",
                    headers={"User-Agent": "GrindOS/1.3"},
                )
                with urllib.request.urlopen(req, timeout=7) as resp:
                    rows = json.loads(resp.read().decode("utf-8"))
                for r in rows:
                    q = str(r.get("q", "")).strip()
                    a = str(r.get("a", "UNKNOWN")).strip()
                    if q and 12 <= len(q) <= 135 and a.lower() != "unknown":
                        fetched.append((a, q))
            except Exception:
                pass

            # 2. Fallback: DummyJSON quotes
            if len(fetched) < 10:
                try:
                    req = urllib.request.Request(
                        "https://dummyjson.com/quotes?limit=80",
                        headers={"User-Agent": "GrindOS/1.3"},
                    )
                    with urllib.request.urlopen(req, timeout=7) as resp:
                        data = json.loads(resp.read().decode("utf-8"))
                    for r in data.get("quotes", []):
                        q = str(r.get("quote", "")).strip()
                        a = str(r.get("author", "UNKNOWN")).strip()
                        if q and 12 <= len(q) <= 135 and "bay of bengal" not in q.lower():
                            fetched.append((a, q))
                except Exception:
                    pass

            if fetched:
                self._merge_quotes(fetched)
                try:
                    self.cache_path.parent.mkdir(parents=True, exist_ok=True)
                    payload = [{"author": a, "text": t} for a, t in fetched[:120]]
                    self.cache_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
                except Exception:
                    pass
            self._fetching = False
            if on_done:
                try:
                    on_done(len(fetched))
                except Exception:
                    pass

        threading.Thread(target=worker, daemon=True, name="GrindQuoteFetch").start()
