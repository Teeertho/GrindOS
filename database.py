"""
SQLite Persistence & Gamification Engine for GrindOS.

Handles:
- Settings (including customizable inactivity timer `idle_threshold_sec`)
- App & browser-site category rules (`productive`, `neutral`, `unproductive`)
- Daily usage aggregates & activity timeline blocks
- Profile progression (XP, Level, Rank, Coins, Streaks, Unlocked Themes)
- Combo Multiplier tiers based on uninterrupted active work
- 18+ handcrafted Achievements (common / rare / epic / legendary)
- Daily Quests with claimable XP & Coin rewards
- Rewards Shop (Chill breaks, treats, custom user rewards, cosmetic UI themes)
- Work session history + CSV/JSON export
"""

from __future__ import annotations

import csv
import datetime as dt
import io
import json
import math
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import hashlib
import os
import sys

# Map SHA-256 passphrases -> developer identity + exclusive signature theme!
DEV_USERS = {
    hashlib.sha256(b"grindos@tirtho").hexdigest(): {
        "name": "tirtho",
        "theme": "tirtho_edition",
        "allow_kuromi": True,
        "auto_pet": None,
        "welcome": "Welcome Tirtho! Tirtho Edition + secret Kuromi unlocked!",
    },
    hashlib.sha256(b"grindos@souryo").hexdigest(): {
        "name": "souryo",
        "theme": "souryo_edition",
        "allow_kuromi": False,
        "auto_pet": None,
        "welcome": "Welcome Souryo! Souryo Edition theme activated!",
    },
    hashlib.sha256(b"grindos@shounak").hexdigest(): {
        "name": "shounak",
        "theme": "shounak_edition",
        "allow_kuromi": False,
        "auto_pet": None,
        "welcome": "Welcome Shounak! Shounak Edition theme activated!",
    },
    hashlib.sha256(b"grindos@adrija").hexdigest(): {
        "name": "adrija",
        "theme": "kuromi_night",
        "allow_kuromi": True,
        "auto_pet": "kuromi",
        "welcome": "EASTER EGG UNLOCKED: Kuromi Night + Kuromi Mascot!",
    },
}

def _default_data_dir() -> Path:
    if getattr(sys, "frozen", False):
        base = Path(os.environ.get("APPDATA") or Path.home()) / "GrindOS"
        return base / "data"
    return Path(__file__).parent / "data"

DATA_DIR = _default_data_dir()
DB_PATH = DATA_DIR / "grindos.db"

DEFAULT_SETTINGS: Dict[str, Any] = {
    "idle_threshold_sec": 10,          # User-configurable inactivity timeout (seconds)
    "monitor_mode": "primary_only",    # 'primary_only' | 'active_foreground'
    "primary_monitor_device": "",      # Empty = auto-detect Windows Primary Monitor (Monitor 1)
    "retroactive_idle": True,          # Reclassify the N idle seconds as unproductive when idle triggers
    "sound_enabled": True,             # Retro Web Audio SFX
    "pet_sound_enabled": True,         # Independent mute toggle for roaming pet audio
    "pet_ambient_sound": True,         # Toggle random idle chatter separately from click sounds
    "pet_volume": 75,                  # Pet audio volume (0..100%)
    "popup_position": "top_center",    # 'top_center' | 'top_right' | 'bottom_right'
    "widget_click_through": False,     # Let mouse clicks pass through Mini HUD widget
    "pomo_count_neutral": False,       # Optional: count neutral apps toward Pomodoro countdown
    "onboarding_done": False,          # First-run 15-second setup wizard
    "pomo_saved_phase": "work",
    "pomo_saved_remaining": None,
    "pomo_saved_total": None,
    "pomo_saved_running": True,
    "scanlines_enabled": False,        # Optional subtle CRT scanline lines (off by default for crisp pixels)
    "active_theme": "pastel_pop",      # Active solid retro palette ID
    "texture_pack": "polka",           # 'none' | 'polka' | 'checker' | 'stripes' | 'grid' | 'scanline'
    "custom_colors": {},               # User-customized UI colors ({bg, panel, header, accent, text, good, gold, danger})
    "pet_enabled": True,               # Separate roaming desktop mascot overlay
    "pet_species": "cat",              # 'cat' | 'shiro' | 'kuro'
    "pet_roam_pct": 20,                # Play radius % of screen width around drop anchor (0..100)
    "pet_anchor_x": None,              # Saved play center X
    "pet_anchor_y": None,              # Saved play center Y
    "pet_equipped_cloth": "",          # Equipped pet accessory/clothing ID
    "pet_equipped_toy": "",            # Equipped pet toy ID
    "dev_mode": False,                 # Unlocked via password in OPTIONS
    "dev_user": "",                    # Active dev user ('tirtho'|'souryo'|'shounak'|'adrija')
    "track_self": False,               # Don't count GrindOS itself over Monitor 1 apps
    "pause_on_incognito": True,        # Optional: pause timer when an Incognito/Private window title is detected
    "blacklisted_apps": [],            # Apps excluded from tracking (e.g. ['chrome.exe'] when studying PDFs)
    "daily_goal_minutes": 180,         # Daily productive target
    "start_in_work_mode": True,        # Start clocking immediately when launched
    "notifications_enabled": True,     # In-app notification banners
    "desktop_popups": True,            # Always-on-top top-of-screen Achievement / Level Up popup
    "widget_enabled": False,           # Toggleable always-on-top Mini HUD overlay
    "widget_quotes": True,             # Show rotating motivational quote bar inside Mini HUD overlay
    "widget_quote_scale": 100,         # Quote text scale inside Mini HUD widget (60..220%)
    "pomo_work_min": 50,               # Customizable Pomodoro work duration (25..120 min)
    "pomo_break_min": 10,              # Customizable Pomodoro break duration (5..30 min)
    "pomo_afk_penalty_min": 1,         # AFK penalty threshold inside active Pomodoro (default 1 min!)
    "widget_cat": False,               # Legacy mini-cat inside HUD (now separate roaming pet!)
    "widget_spotify": True,            # Show live Spotify / SpotiFast track inside Mini HUD overlay
    "widget_x": None,                  # Saved Mini HUD X position
    "widget_y": None,                  # Saved Mini HUD Y position
    "widget_w": 390,                   # Saved Mini HUD width (resizable!)
    "widget_h": 212,                   # Saved Mini HUD height (resizable!)
    "show_radar": True,                # Show/hide Monitor Radar panel on STATUS
    "show_top_apps": True,             # Show/hide Top Apps panel on STATUS
    "show_spotify": True,              # Show/hide Spotify Now Playing bar on STATUS
    "show_quotes_panel": True,         # Show/hide large Quote panel on STATUS
    "show_mascot": True,               # Show/hide companion pet card on STATUS
    "fetch_online_quotes": True,       # Pull fresh famous quotes from the internet & cache locally
    "close_to_tray": True,             # Spotify-style: close button hides to tray instead of quitting
    "quote_interval_sec": 25,          # Motivational quote rotation interval
    "reduced_motion": False,           # Accessibility toggle
}

LEGACY_THEME_MAP = {
    "arcade_neon": "arcade_16",
    "cyber_amber": "amber_term",
    "synthwave": "pico8",
    "matrix_crt": "gameboy_dmg",
}

PET_SHOP_CATALOG = [
    # Clothes & Accessories
    {"id": "bell_collar", "slot": "cloth", "name": "Gold Bell Collar", "desc": "Classic red collar with a shiny jingling bell!", "cost": 20, "preview": "#e63946"},
    {"id": "strawberry_bow", "slot": "cloth", "name": "Strawberry Bow", "desc": "Cute pastel pink ribbon bow for extra charm.", "cost": 30, "preview": "#ff85a2"},
    {"id": "cozy_scarf", "slot": "cloth", "name": "Cozy Stripe Scarf", "desc": "Warm coral knit scarf for late-night edits.", "cost": 45, "preview": "#ff7f50"},
    {"id": "cool_shades", "slot": "cloth", "name": "Pixel Shades", "desc": "Too cool for distractions sunglasses.", "cost": 55, "preview": "#2b2d42"},
    {"id": "wizard_hat", "slot": "cloth", "name": "Star Wizard Hat", "desc": "Pastel lavender witch/wizard hat with gold star.", "cost": 75, "preview": "#9b72cf"},
    {"id": "action_mask", "slot": "cloth", "name": "Action Bastion Mask", "desc": "Shinchan-inspired green hero eye mask!", "cost": 80, "preview": "#52b788"},
    {"id": "mini_crown", "slot": "cloth", "name": "Tiny Royal Crown", "desc": "Solid gold crown for true focus royalty.", "cost": 110, "preview": "#ffd43b"},
    {"id": "angel_halo", "slot": "cloth", "name": "Golden Halo", "desc": "Floating pixel halo for spotless streaks.", "cost": 150, "preview": "#ffe066"},
    # Toys
    {"id": "wool_ball", "slot": "toy", "name": "Wool Yarn Ball", "desc": "Bouncing pink yarn ball your pet bats around!", "cost": 25, "preview": "#ff70a6"},
    {"id": "windup_mouse", "slot": "toy", "name": "Squeaky Mouse", "desc": "Classic cute grey mouse toy to chase.", "cost": 40, "preview": "#adb5bd"},
    {"id": "fish_plush", "slot": "toy", "name": "Blue Fish Plushie", "desc": "Squishy pastel fish pillow companion.", "cost": 55, "preview": "#72efdd"},
    {"id": "mini_bone", "slot": "toy", "name": "Doggy Bone Chew", "desc": "Shiro's favorite crunchy cream bone!", "cost": 45, "preview": "#fff3d6"},
    {"id": "star_ball", "slot": "toy", "name": "Arcade Star Orb", "desc": "Glowing golden pixel star that hops beside you.", "cost": 90, "preview": "#ffd43b"},
]

COMBO_TIERS = [
    (0, 1.0, "WARMING UP", "#8c96b8"),
    (120, 1.25, "FOCUSED", "#00f0ff"),
    (300, 1.5, "LOCKED IN", "#39ff14"),
    (900, 2.0, "IN THE ZONE", "#ffd000"),
    (1800, 2.5, "FLOW STATE", "#ff7a18"),
    (3600, 3.0, "GOD MODE", "#ff2a85"),
]

RANK_TITLES = [
    (1, "ROOKIE PIXEL"),
    (3, "BUTTON MASHER"),
    (5, "DAILY GRINDER"),
    (8, "TIMELINE SCOUT"),
    (12, "LOCK-IN KNIGHT"),
    (16, "FOCUS MAGE"),
    (20, "DEEP WORK PRO"),
    (25, "NEON RONIN"),
    (30, "OVERCLOCKED"),
    (40, "FLOW ARCHITECT"),
    (50, "ARCADE LEGEND"),
]

PET_SPECIES_CATALOG = [
    {"id": "cat", "name": "Mochi (Kitten)", "desc": "Chubby peach-cream kitten with huge sparkly eyes.", "cost": 0, "unlock_level": 1, "swatch": "#ffc38b"},
    {"id": "shiro", "name": "Shiro (Fluffy Pup)", "desc": "Shinchan's adorable cloud-white pup! Use with any theme.", "cost": 120, "unlock_level": 5, "swatch": "#f5f7ff"},
    {"id": "kuro", "name": "Kuro (Void Kitten)", "desc": "Tiny midnight kitten with bright golden starlight eyes.", "cost": 180, "unlock_level": 8, "swatch": "#2a2738"},
    {"id": "kuromi", "name": "Kuromi (Exclusive)", "desc": "Secret mischievous jester bunny! Dances, smiles & winks.", "cost": 0, "unlock_level": 999, "swatch": "#c77dff", "exclusive": True},
]

THEME_CATALOG = [
    {"id": "pastel_pop", "name": "PASTEL POP", "description": "Strawberry cream, mint & buttercup retro UI.", "cost": 0, "preview": ["#fff5eb", "#ff7597", "#52d1a0", "#ffd166"]},
    {"id": "shinchan", "name": "SHINCHAN & SHIRO", "description": "Kasukabe red, yellow & sky blue.", "cost": 0, "preview": ["#fff8dc", "#ef3e36", "#ffd23f", "#45b7e8"]},
    {"id": "lofi_berry", "name": "LOFI BERRY", "description": "Dark berry plum, peach blossom & lavender.", "cost": 0, "preview": ["#1d1429", "#ff9ebb", "#8ce99a", "#ffe08a"]},
    {"id": "midnight_matcha", "name": "MIDNIGHT MATCHA", "description": "Dark forest tea, soft matcha mint & warm cream.", "cost": 50, "preview": ["#141c18", "#95d5b2", "#f6bd60", "#f7ede2"]},
    {"id": "sakura_night", "name": "SAKURA NIGHT", "description": "Deep dusk indigo, cherry pink & soft pearl.", "cost": 55, "preview": ["#181426", "#ffacc5", "#72efdd", "#ffd6a5"]},
    {"id": "taro_milk", "name": "TARO MILK", "description": "Cozy dark taro purple, milky lilac & cream.", "cost": 60, "preview": ["#1d1729", "#c8b6ff", "#ffd6ff", "#b8f2e6"]},
    {"id": "peach_noir", "name": "PEACH NOIR", "description": "Warm espresso cocoa, coral peach & soft sage.", "cost": 60, "preview": ["#1f1716", "#ffb5a7", "#a8dadc", "#ffe5d9"]},
    {"id": "doraemon", "name": "DORAEMON", "description": "Future gadget sky blue, pocket white & bell gold.", "cost": 65, "preview": ["#f0f9ff", "#00a0e9", "#e60033", "#ffd93b"]},
    {"id": "pokemon_gb", "name": "POKEMON GB", "description": "Handheld sage cream & Pokéball crimson.", "cost": 70, "preview": ["#eef4d4", "#e53935", "#3b82f6", "#7cb342"]},
    {"id": "arcade_16", "name": "ARCADE 16", "description": "Classic vibrant cobalt cabinet dark mode.", "cost": 0, "preview": ["#182240", "#00e5ff", "#ffd43b", "#38f274"]},
    {"id": "custom", "name": "CUSTOM", "description": "Your own custom picked color palette!", "cost": 0, "preview": ["#ff8fab", "#a2d2ff", "#bde0fe", "#ffc8dd"]},
    # Exclusive Developer / Easter Egg Themes (hidden until unlocked via password!)
    {"id": "tirtho_edition", "name": "TIRTHO EDITION", "description": "Exclusive obsidian, neon crimson & electric cyan.", "cost": 0, "preview": ["#0e0f1c", "#ff4d6d", "#00e5ff", "#ffd43b"], "exclusive": "tirtho"},
    {"id": "souryo_edition", "name": "SOURYO EDITION", "description": "Exclusive emerald void, hyper mint & lime.", "cost": 0, "preview": ["#0f1b17", "#38f29e", "#a3e635", "#fef08a"], "exclusive": "souryo"},
    {"id": "shounak_edition", "name": "SHOUNAK EDITION", "description": "Exclusive espresso iron, ember orange & amber.", "cost": 0, "preview": ["#1a120b", "#ff8c42", "#ffd166", "#fff1e6"], "exclusive": "shounak"},
    {"id": "kuromi_night", "name": "KUROMI NIGHT", "description": "Exclusive velvet gothic lilac, pink & pearl!", "cost": 0, "preview": ["#16111f", "#e0aaff", "#ff85c0", "#ffffff"], "exclusive": "kuromi"},
]

TEXTURE_CATALOG = [
    {"id": "none", "name": "CLEAN"},
    {"id": "polka", "name": "DOTS"},
    {"id": "checker", "name": "GINGHAM"},
    {"id": "stripes", "name": "CANDY"},
    {"id": "grid", "name": "NOTEBOOK"},
    {"id": "scanline", "name": "CRT"},
]

# Default app & site categorization rules
DEFAULT_APP_RULES = [
    # Creative & Video Editing (Productive)
    ("adobe premiere pro.exe", "", "productive", "Premiere Pro"),
    ("afterfx.exe", "", "productive", "After Effects"),
    ("photoshop.exe", "", "productive", "Photoshop"),
    ("illustrator.exe", "", "productive", "Illustrator"),
    ("adobe audition.exe", "", "productive", "Audition"),
    ("adobe media encoder.exe", "", "productive", "Media Encoder"),
    ("resolve.exe", "", "productive", "DaVinci Resolve"),
    ("blender.exe", "", "productive", "Blender"),
    ("capcut.exe", "", "productive", "CapCut"),
    ("figma.exe", "", "productive", "Figma"),
    ("affinityphoto2.exe", "", "productive", "Affinity Photo"),
    ("affinitydesigner2.exe", "", "productive", "Affinity Designer"),
    # Coding & Dev (Productive)
    ("code.exe", "", "productive", "VS Code"),
    ("cursor.exe", "", "productive", "Cursor IDE"),
    ("antigravity.exe", "", "productive", "Antigravity"),
    ("antigravity ide.exe", "", "productive", "Antigravity IDE"),
    ("claude.exe", "", "productive", "Claude"),
    ("chatgpt.exe", "", "productive", "ChatGPT"),
    ("codex.exe", "", "productive", "Codex"),
    ("windsurf.exe", "", "productive", "Windsurf"),
    ("zed.exe", "", "productive", "Zed Editor"),
    ("warp.exe", "", "productive", "Warp Terminal"),
    ("nvim.exe", "", "productive", "Neovim"),
    ("postman.exe", "", "productive", "Postman"),
    ("docker desktop.exe", "", "productive", "Docker Desktop"),
    ("pycharm64.exe", "", "productive", "PyCharm"),
    ("idea64.exe", "", "productive", "IntelliJ IDEA"),
    ("webstorm64.exe", "", "productive", "WebStorm"),
    ("rider64.exe", "", "productive", "Rider"),
    ("devenv.exe", "", "productive", "Visual Studio"),
    ("windowsterminal.exe", "", "productive", "Windows Terminal"),
    ("powershell.exe", "", "productive", "PowerShell"),
    ("pwsh.exe", "", "productive", "PowerShell"),
    ("cmd.exe", "", "productive", "Command Prompt"),
    ("sublime_text.exe", "", "productive", "Sublime Text"),
    ("notepad++.exe", "", "productive", "Notepad++"),
    ("obs64.exe", "", "productive", "OBS Studio"),
    # Docs & Knowledge (Productive)
    ("notion.exe", "", "productive", "Notion"),
    ("obsidian.exe", "", "productive", "Obsidian"),
    ("winword.exe", "", "productive", "Microsoft Word"),
    ("excel.exe", "", "productive", "Microsoft Excel"),
    ("powerpnt.exe", "", "productive", "PowerPoint"),
    ("onenote.exe", "", "productive", "OneNote"),
    # Productive browsers (A-roll/B-roll research, downloads, web work; specific distraction sites still override!)
    ("chrome.exe", "", "productive", "Google Chrome"),
    ("msedge.exe", "", "productive", "Microsoft Edge"),
    ("brave.exe", "", "productive", "Brave Browser"),
    ("firefox.exe", "", "productive", "Firefox"),
    ("opera.exe", "", "productive", "Opera"),
    ("opera_gx.exe", "", "productive", "Opera GX"),
    ("vivaldi.exe", "", "productive", "Vivaldi"),
    ("arc.exe", "", "productive", "Arc Browser"),
    ("zen.exe", "", "productive", "Zen Browser"),
    ("chromium.exe", "", "productive", "Chromium"),
    # Productive browser sites (matched via site_label / title)
    ("", "github", "productive", "GitHub"),
    ("", "gitlab", "productive", "GitLab"),
    ("", "stack overflow", "productive", "Stack Overflow"),
    ("", "chatgpt", "productive", "ChatGPT"),
    ("", "claude", "productive", "Claude"),
    ("", "gemini", "productive", "Gemini"),
    ("", "figma", "productive", "Figma"),
    ("", "notion", "productive", "Notion"),
    ("", "google docs", "productive", "Google Docs"),
    ("", "google sheets", "productive", "Google Sheets"),
    ("", "google slides", "productive", "Google Slides"),
    ("", "google drive", "productive", "Google Drive"),
    ("", "canva", "productive", "Canva"),
    ("", "localhost", "productive", "Localhost"),
    ("", "mdn docs", "productive", "MDN Docs"),
    ("", "docs", "productive", "Docs"),
    ("", "frame.io", "productive", "Frame.io"),
    ("", "stock media", "productive", "Stock Media"),
    ("", "design inspo", "productive", "Design Inspo"),
    # Neutral tools
    ("explorer.exe", "", "neutral", "File Explorer"),
    ("taskmgr.exe", "", "neutral", "Task Manager"),
    ("notepad.exe", "", "neutral", "Notepad"),
    ("calculatorapp.exe", "", "neutral", "Calculator"),
    ("calc.exe", "", "neutral", "Calculator"),
    ("slack.exe", "", "neutral", "Slack"),
    ("teams.exe", "", "neutral", "Microsoft Teams"),
    ("ms-teams.exe", "", "neutral", "Microsoft Teams"),
    ("zoom.exe", "", "neutral", "Zoom"),
    ("gmail", "gmail", "neutral", "Gmail"),
    ("", "gmail", "neutral", "Gmail"),
    ("", "new tab", "neutral", "New Tab"),
    # Note: No websites are hardcoded as unproductive (e.g. YouTube is essential for editors!).
    # Users can tag any individual website inside the browser dropdown in the LOG tab.
    ("steam.exe", "", "unproductive", "Steam"),
    ("steamwebhelper.exe", "", "unproductive", "Steam"),
    ("epicgameslauncher.exe", "", "unproductive", "Epic Games"),
    ("discord.exe", "", "neutral", "Discord"),
    ("spotify.exe", "", "neutral", "Spotify"),
    ("vlc.exe", "", "neutral", "VLC Player"),
    ("whatsapp.exe", "", "neutral", "WhatsApp"),
    ("telegram.exe", "", "neutral", "Telegram"),
]

BUILTIN_REWARDS = [
    ("coffee_run", "Coffee / Drink Refill", "Grab a fresh brew or cold drink guilt-free.", 25, "coffee", "break"),
    ("scroll_10", "10m Chill Scroll", "Ten minutes of memes, reels, or YouTube.", 35, "phone", "break"),
    ("yt_20", "20m YouTube Pass", "Watch one full video without breaking conscience.", 60, "play", "break"),
    ("snack_quest", "Snack Quest", "Step away and grab your favorite snack.", 40, "cookie", "treat"),
    ("game_30", "30m Gaming Token", "Fire up a quick match after locking in.", 100, "gamepad", "break"),
    ("movie_night", "Movie / Episode Night", "Full guilt-free episode or movie pass.", 180, "film", "treat"),
]

ACHIEVEMENTS_CATALOG = [
    {"id": "first_blood", "name": "FIRST BLOOD", "desc": "Log your first 1 minute of productive time.", "rarity": "common", "xp": 50, "coins": 15, "icon": "zap", "metric": "total_productive_sec", "target": 60},
    {"id": "warm_start", "name": "WARMUP COMPLETE", "desc": "Log 15 minutes of productive time.", "rarity": "common", "xp": 100, "coins": 25, "icon": "flame", "metric": "total_productive_sec", "target": 900},
    {"id": "hour_hero", "name": "HOUR HERO", "desc": "Accumulate 1 hour of focused work.", "rarity": "common", "xp": 200, "coins": 45, "icon": "clock", "metric": "total_productive_sec", "target": 3600},
    {"id": "five_hours", "name": "IRON FOCUS", "desc": "Accumulate 5 hours of focused work.", "rarity": "rare", "xp": 500, "coins": 100, "icon": "shield", "metric": "total_productive_sec", "target": 18000},
    {"id": "twenty_hours", "name": "WORKHORSE", "desc": "Accumulate 20 hours of focused work.", "rarity": "epic", "xp": 1200, "coins": 250, "icon": "trophy", "metric": "total_productive_sec", "target": 72000},
    {"id": "hundred_hours", "name": "CENTURY CLUB", "desc": "Accumulate 100 hours of focused work.", "rarity": "legendary", "xp": 3500, "coins": 750, "icon": "crown", "metric": "total_productive_sec", "target": 360000},
    {"id": "combo_15", "name": "LOCKED IN", "desc": "Reach a 5-minute uninterrupted focus combo (1.5x).", "rarity": "common", "xp": 100, "coins": 25, "icon": "target", "metric": "best_focus_streak_sec", "target": 300},
    {"id": "combo_zone", "name": "IN THE ZONE", "desc": "Reach a 15-minute uninterrupted focus combo (2.0x).", "rarity": "rare", "xp": 300, "coins": 75, "icon": "bolt", "metric": "best_focus_streak_sec", "target": 900},
    {"id": "combo_flow", "name": "FLOW ARCHITECT", "desc": "Hold a 30-minute uninterrupted combo (2.5x).", "rarity": "epic", "xp": 700, "coins": 160, "icon": "sparkles", "metric": "best_focus_streak_sec", "target": 1800},
    {"id": "combo_god", "name": "GOD MODE", "desc": "Hold a 60-minute uninterrupted combo (3.0x).", "rarity": "legendary", "xp": 1800, "coins": 400, "icon": "star", "metric": "best_focus_streak_sec", "target": 3600},
    {"id": "timeline_titan", "name": "TIMELINE TITAN", "desc": "Log 30 minutes in Premiere Pro, AE, or Resolve.", "rarity": "rare", "xp": 250, "coins": 65, "icon": "film", "metric": "editor_sec", "target": 1800},
    {"id": "code_wizard", "name": "CODE WIZARD", "desc": "Log 30 minutes in an IDE or terminal.", "rarity": "rare", "xp": 250, "coins": 65, "icon": "code", "metric": "code_sec", "target": 1800},
    {"id": "daily_goal", "name": "QUOTA CRUSHED", "desc": "Complete your daily productive goal.", "rarity": "rare", "xp": 350, "coins": 90, "icon": "check", "metric": "today_goal_pct", "target": 100},
    {"id": "level_5", "name": "GRINDER RANK", "desc": "Reach Level 5.", "rarity": "common", "xp": 150, "coins": 40, "icon": "award", "metric": "level", "target": 5},
    {"id": "level_10", "name": "DOUBLE DIGITS", "desc": "Reach Level 10.", "rarity": "rare", "xp": 400, "coins": 120, "icon": "medal", "metric": "level", "target": 10},
    {"id": "quest_hunter", "name": "QUEST HUNTER", "desc": "Claim 3 daily quest rewards.", "rarity": "rare", "xp": 200, "coins": 60, "icon": "gift", "metric": "total_claims", "target": 3},
    {"id": "streak_3", "name": "HOT STREAK", "desc": "Stay productive 3 days in a row.", "rarity": "rare", "xp": 300, "coins": 80, "icon": "flame", "metric": "best_streak_days", "target": 3},
    {"id": "session_closer", "name": "CLEAN SIGN-OFF", "desc": "Finish a work session into Chill Mode cleanly.", "rarity": "common", "xp": 75, "coins": 20, "icon": "moon", "metric": "sessions_completed", "target": 1},
]

DAILY_QUEST_TEMPLATES = [
    {"quest_id": "q_focus_25", "title": "Deep Sprint", "desc": "Log 25 minutes of productive time today.", "target": 1500, "xp": 140, "coins": 35, "metric": "today_productive_sec"},
    {"quest_id": "q_focus_90", "title": "Main Character Arc", "desc": "Log 90 minutes of productive time today.", "target": 5400, "xp": 380, "coins": 90, "metric": "today_productive_sec"},
    {"quest_id": "q_combo_10", "title": "Zero Distraction", "desc": "Hit a 10-minute uninterrupted focus combo.", "target": 600, "xp": 180, "coins": 45, "metric": "today_best_combo_sec"},
    {"quest_id": "q_no_afk", "title": "Active Pilot", "desc": "Earn 600 XP today while staying locked in.", "target": 600, "xp": 160, "coins": 40, "metric": "today_xp"},
]


def today_str() -> str:
    return dt.date.today().isoformat()


def xp_for_level(level: int) -> int:
    # Slow, rewarding real-RPG progression curve
    return max(240, int(round(240 * (level ** 1.62))))


def rank_for_level(level: int) -> str:
    title = RANK_TITLES[0][1]
    for min_lvl, name in RANK_TITLES:
        if level >= min_lvl:
            title = name
    return title


def combo_info(streak_sec: float) -> Dict[str, Any]:
    mult, label, color, start_s = 1.0, "WARMING UP", "#8c96b8", 0
    next_s: Optional[int] = COMBO_TIERS[1][0]
    for i, (threshold, m, lbl, col) in enumerate(COMBO_TIERS):
        if streak_sec >= threshold:
            mult, label, color, start_s = m, lbl, col, threshold
            next_s = COMBO_TIERS[i + 1][0] if i + 1 < len(COMBO_TIERS) else None
    if next_s is not None:
        progress = max(0.0, min(1.0, (streak_sec - start_s) / max(1, next_s - start_s)))
    else:
        progress = 1.0
    return {
        "multiplier": mult,
        "label": label,
        "color": color,
        "streak_sec": int(streak_sec),
        "next_threshold_sec": next_s,
        "progress": round(progress, 3),
    }


def level_progress(total_xp: int) -> Dict[str, Any]:
    lvl = 1
    rem = max(0, int(total_xp))
    while True:
        needed = xp_for_level(lvl)
        if rem < needed:
            return {
                "level": lvl,
                "rank": rank_for_level(lvl),
                "total_xp": int(total_xp),
                "current_xp": rem,
                "needed_xp": needed,
                "progress": round(rem / max(1, needed), 4),
            }
        rem -= needed
        lvl += 1


class GrindDatabase:
    def __init__(self, db_path: Path = DB_PATH):
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self.conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self._init_schema()
        self._seed_defaults()

    def _init_schema(self):
        with self._lock:
            cur = self.conn.cursor()
            cur.executescript(
                """
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS app_rules (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    process_pattern TEXT NOT NULL DEFAULT '',
                    title_pattern TEXT NOT NULL DEFAULT '',
                    category TEXT NOT NULL CHECK(category IN ('productive','neutral','unproductive')),
                    display_name TEXT NOT NULL DEFAULT '',
                    UNIQUE(process_pattern, title_pattern)
                );
                CREATE TABLE IF NOT EXISTS usage_daily (
                    date TEXT NOT NULL,
                    app_key TEXT NOT NULL,
                    app_name TEXT NOT NULL,
                    process_name TEXT NOT NULL DEFAULT '',
                    site_label TEXT NOT NULL DEFAULT '',
                    category TEXT NOT NULL,
                    monitor_label TEXT NOT NULL DEFAULT 'MON 1',
                    seconds REAL NOT NULL DEFAULT 0,
                    PRIMARY KEY (date, app_key)
                );
                CREATE TABLE IF NOT EXISTS timeline_blocks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    date TEXT NOT NULL,
                    start_ts REAL NOT NULL,
                    end_ts REAL NOT NULL,
                    app_name TEXT NOT NULL,
                    category TEXT NOT NULL,
                    state TEXT NOT NULL,
                    monitor_label TEXT NOT NULL DEFAULT 'MON 1'
                );
                CREATE TABLE IF NOT EXISTS profile (
                    id INTEGER PRIMARY KEY CHECK(id = 1),
                    xp REAL NOT NULL DEFAULT 0,
                    coins REAL NOT NULL DEFAULT 0,
                    total_productive_sec REAL NOT NULL DEFAULT 0,
                    total_idle_sec REAL NOT NULL DEFAULT 0,
                    total_chill_sec REAL NOT NULL DEFAULT 0,
                    total_unproductive_sec REAL NOT NULL DEFAULT 0,
                    current_streak_days INTEGER NOT NULL DEFAULT 0,
                    best_streak_days INTEGER NOT NULL DEFAULT 0,
                    last_active_date TEXT NOT NULL DEFAULT '',
                    best_focus_streak_sec REAL NOT NULL DEFAULT 0,
                    unlocked_themes TEXT NOT NULL DEFAULT '["arcade_16","famicom"]',
                    sessions_completed INTEGER NOT NULL DEFAULT 0,
                    total_claims INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS daily_stats (
                    date TEXT PRIMARY KEY,
                    productive_sec REAL NOT NULL DEFAULT 0,
                    neutral_sec REAL NOT NULL DEFAULT 0,
                    unproductive_sec REAL NOT NULL DEFAULT 0,
                    idle_sec REAL NOT NULL DEFAULT 0,
                    chill_sec REAL NOT NULL DEFAULT 0,
                    xp_earned REAL NOT NULL DEFAULT 0,
                    coins_earned REAL NOT NULL DEFAULT 0,
                    best_combo_sec REAL NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS achievements (
                    id TEXT PRIMARY KEY,
                    unlocked_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS daily_quests (
                    date TEXT NOT NULL,
                    quest_id TEXT NOT NULL,
                    progress REAL NOT NULL DEFAULT 0,
                    claimed INTEGER NOT NULL DEFAULT 0,
                    PRIMARY KEY (date, quest_id)
                );
                CREATE TABLE IF NOT EXISTS rewards (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    description TEXT NOT NULL DEFAULT '',
                    cost INTEGER NOT NULL DEFAULT 25,
                    icon TEXT NOT NULL DEFAULT 'gift',
                    category TEXT NOT NULL DEFAULT 'break',
                    builtin INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS redemptions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    reward_id TEXT NOT NULL,
                    reward_name TEXT NOT NULL,
                    cost INTEGER NOT NULL,
                    redeemed_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS pet_inventory (
                    item_id TEXT PRIMARY KEY,
                    bought_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS unlocked_pets (
                    species_id TEXT PRIMARY KEY,
                    unlocked_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS pet_stats (
                    id INTEGER PRIMARY KEY CHECK(id = 1),
                    happiness REAL NOT NULL DEFAULT 80,
                    pets_count INTEGER NOT NULL DEFAULT 0,
                    snacks_count INTEGER NOT NULL DEFAULT 0,
                    rubs_count INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS pomodoros (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    date TEXT NOT NULL,
                    work_min INTEGER NOT NULL,
                    break_min INTEGER NOT NULL,
                    xp_awarded REAL NOT NULL DEFAULT 0,
                    coins_awarded REAL NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'completed',
                    ended_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS sessions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    started_at TEXT NOT NULL,
                    ended_at TEXT NOT NULL,
                    productive_sec REAL NOT NULL DEFAULT 0,
                    neutral_sec REAL NOT NULL DEFAULT 0,
                    unproductive_sec REAL NOT NULL DEFAULT 0,
                    idle_sec REAL NOT NULL DEFAULT 0,
                    xp_earned REAL NOT NULL DEFAULT 0,
                    coins_earned REAL NOT NULL DEFAULT 0,
                    best_combo_sec REAL NOT NULL DEFAULT 0,
                    top_app TEXT NOT NULL DEFAULT ''
                );
                """
            )
            self.conn.commit()

    def _seed_defaults(self):
        with self._lock:
            cur = self.conn.cursor()
            # Settings
            for k, v in DEFAULT_SETTINGS.items():
                cur.execute(
                    "INSERT OR IGNORE INTO settings(key, value) VALUES(?, ?)",
                    (k, json.dumps(v)),
                )
            # Profile & Pet stats row
            cur.execute("INSERT OR IGNORE INTO profile(id) VALUES(1)")
            cur.execute("INSERT OR IGNORE INTO pet_stats(id) VALUES(1)")
            cur.execute(
                "INSERT OR IGNORE INTO unlocked_pets(species_id, unlocked_at) VALUES('cat', ?)",
                (dt.datetime.now().isoformat(timespec="seconds"),),
            )
            # App rules (only seed if empty so user overrides stick)
            count = cur.execute("SELECT COUNT(*) FROM app_rules").fetchone()[0]
            if count == 0:
                cur.executemany(
                    "INSERT OR IGNORE INTO app_rules(process_pattern, title_pattern, category, display_name) VALUES(?,?,?,?)",
                    DEFAULT_APP_RULES,
                )
            # Ensure newer default productive rules (Antigravity, browsers, etc.) exist for existing users too
            for proc_pat, title_pat, cat, disp in [
                ("antigravity.exe", "", "productive", "Antigravity"),
                ("antigravity ide.exe", "", "productive", "Antigravity IDE"),
                ("claude.exe", "", "productive", "Claude"),
                ("chatgpt.exe", "", "productive", "ChatGPT"),
                ("codex.exe", "", "productive", "Codex"),
                ("zed.exe", "", "productive", "Zed Editor"),
                ("warp.exe", "", "productive", "Warp Terminal"),
                ("chrome.exe", "", "productive", "Google Chrome"),
                ("msedge.exe", "", "productive", "Microsoft Edge"),
                ("brave.exe", "", "productive", "Brave Browser"),
                ("firefox.exe", "", "productive", "Firefox"),
                ("opera.exe", "", "productive", "Opera"),
                ("opera_gx.exe", "", "productive", "Opera GX"),
                ("vivaldi.exe", "", "productive", "Vivaldi"),
                ("arc.exe", "", "productive", "Arc Browser"),
                ("zen.exe", "", "productive", "Zen Browser"),
                ("chromium.exe", "", "productive", "Chromium"),
            ]:
                cur.execute(
                    "INSERT OR IGNORE INTO app_rules(process_pattern, title_pattern, category, display_name) VALUES(?,?,?,?)",
                    (proc_pat, title_pat, cat, disp),
                )
            # Upgrade today's neutral Antigravity & generic browser rows so users see them productive right away
            t_now = today_str()
            cur.execute(
                "UPDATE usage_daily SET category='productive' WHERE date=? AND LOWER(process_name) IN ('antigravity.exe','antigravity ide.exe') AND category='neutral'",
                (t_now,),
            )
            cur.execute(
                "UPDATE usage_daily SET category='productive' WHERE date=? AND LOWER(process_name) IN ('chrome.exe','msedge.exe','brave.exe','firefox.exe','opera.exe','opera_gx.exe','vivaldi.exe','arc.exe','zen.exe','chromium.exe') AND category='neutral' AND LOWER(site_label) NOT IN ('new tab','gmail')",
                (t_now,),
            )
            # One-time v1.6.5 migration: clear old hardcoded unproductive website defaults
            # so editors' sites (like YouTube) inherit their browser's Productive status!
            mig_row = cur.execute("SELECT value FROM settings WHERE key='v165_cleared_site_defaults'").fetchone()
            if not mig_row:
                legacy_sites = (
                    "youtube", "netflix", "twitch", "reddit", "instagram",
                    "tiktok", "facebook", "x / twitter", "prime video", "crunchyroll",
                )
                placeholders = ",".join("?" for _ in legacy_sites)
                cur.execute(
                    f"DELETE FROM app_rules WHERE process_pattern='' AND category='unproductive' AND LOWER(title_pattern) IN ({placeholders})",
                    legacy_sites,
                )
                cur.execute(
                    f"UPDATE usage_daily SET category='productive' WHERE date=? AND category='unproductive' AND LOWER(site_label) IN ({placeholders})",
                    (t_now, *legacy_sites),
                )
                cur.execute(
                    "INSERT OR REPLACE INTO settings(key, value) VALUES('v165_cleared_site_defaults', 'true')"
                )
            # One-time v2.1.0 migration: default Pomodoro AFK penalty to 1 minute
            mig210 = cur.execute("SELECT value FROM settings WHERE key='v210_pomo_afk_1m'").fetchone()
            if not mig210:
                cur.execute(
                    "INSERT OR REPLACE INTO settings(key, value) VALUES('pomo_afk_penalty_min', '1')"
                )
                cur.execute(
                    "INSERT OR REPLACE INTO settings(key, value) VALUES('v210_pomo_afk_1m', 'true')"
                )
            self._recompute_today_totals(t_now)
            # Rewards
            rcount = cur.execute("SELECT COUNT(*) FROM rewards").fetchone()[0]
            if rcount == 0:
                cur.executemany(
                    "INSERT OR IGNORE INTO rewards(id, name, description, cost, icon, category, builtin) VALUES(?,?,?,?,?,?,1)",
                    BUILTIN_REWARDS,
                )
            self.conn.commit()

    # ---------------- Settings ----------------

    def get_settings(self) -> Dict[str, Any]:
        with self._lock:
            rows = self.conn.execute("SELECT key, value FROM settings").fetchall()
            out = dict(DEFAULT_SETTINGS)
            for r in rows:
                try:
                    out[r["key"]] = json.loads(r["value"])
                except Exception:
                    out[r["key"]] = r["value"]
            if out.get("active_theme") in LEGACY_THEME_MAP:
                out["active_theme"] = LEGACY_THEME_MAP[out["active_theme"]]
            return out

    def update_settings(self, updates: Dict[str, Any]) -> Dict[str, Any]:
        with self._lock:
            current = self.get_settings()
            for k, v in updates.items():
                if k not in DEFAULT_SETTINGS:
                    continue
                if k == "idle_threshold_sec":
                    try:
                        v = max(3, min(600, int(round(float(v)))))
                    except Exception:
                        v = 10
                elif k == "daily_goal_minutes":
                    try:
                        v = max(15, min(720, int(round(float(v)))))
                    except Exception:
                        v = 180
                elif k in ("widget_x", "widget_y"):
                    v = int(v) if v is not None else None
                elif k == "pet_roam_pct":
                    v = max(0, min(100, int(round(float(v or 20)))))
                elif k == "pet_volume":
                    try:
                        v = max(0, min(100, int(round(float(v)))))
                    except Exception:
                        v = 75
                elif k in ("pet_anchor_x", "pet_anchor_y"):
                    v = int(v) if v is not None else None
                elif k == "widget_w":
                    v = max(280, min(720, int(v or 390)))
                elif k == "widget_h":
                    v = max(145, min(560, int(v or 230)))
                elif k == "widget_quote_scale":
                    try:
                        v = max(60, min(220, int(round(float(v)))))
                    except Exception:
                        v = 100
                elif k == "pomo_work_min":
                    try:
                        v = max(25, min(120, int(round(float(v)))))
                    except Exception:
                        v = 50
                elif k == "pomo_break_min":
                    try:
                        v = max(5, min(30, int(round(float(v)))))
                    except Exception:
                        v = 10
                elif k == "pomo_afk_penalty_min":
                    try:
                        v = max(1, min(30, int(round(float(v)))))
                    except Exception:
                        v = 5
                elif k == "blacklisted_apps":
                    if isinstance(v, str):
                        parts = [x.strip().lower() for x in v.replace(";", ",").split(",")]
                    elif isinstance(v, list):
                        parts = [str(x).strip().lower() for x in v]
                    else:
                        parts = []
                    v = list(dict.fromkeys([x for x in parts if x]))
                elif k == "popup_position":
                    v = v if v in ("top_center", "top_right", "bottom_right") else "top_center"
                elif k == "monitor_mode":
                    v = "primary_only" if v not in ("primary_only", "active_foreground") else v
                elif k == "quote_interval_sec":
                    try:
                        v = max(8, min(300, int(round(float(v)))))
                    except Exception:
                        v = 25
                elif k == "active_theme":
                    v = LEGACY_THEME_MAP.get(v, v)
                current[k] = v
                self.conn.execute(
                    "INSERT INTO settings(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                    (k, json.dumps(v)),
                )
            self.conn.commit()
            return current

    # ---------------- App categorization ----------------

    def classify(self, process_name: str, site_label: str = "", title: str = "") -> str:
        low_proc = (process_name or "").lower().strip()
        low_site = (site_label or "").lower().strip()
        low_title = (title or "").lower().strip()

        with self._lock:
            rules = self.conn.execute(
                "SELECT process_pattern, title_pattern, category FROM app_rules"
            ).fetchall()

        # 1. Exact process + site/title override
        if low_site:
            for r in rules:
                pp, tp = r["process_pattern"].lower(), r["title_pattern"].lower()
                if pp == low_proc and tp and (tp == low_site or tp in low_site):
                    return r["category"]
        # 2. Exact site/title rule (for browser sites like YouTube, GitHub)
        if low_site:
            for r in rules:
                pp, tp = r["process_pattern"].lower(), r["title_pattern"].lower()
                if not pp and tp and (tp == low_site or tp in low_site or tp in low_title):
                    return r["category"]
        # 3. Exact process rule
        for r in rules:
            pp, tp = r["process_pattern"].lower(), r["title_pattern"].lower()
            if pp and not tp and pp == low_proc:
                return r["category"]
        # 4. Partial title fallback for browsers
        if low_title:
            for r in rules:
                pp, tp = r["process_pattern"].lower(), r["title_pattern"].lower()
                if not pp and tp and len(tp) >= 4 and tp in low_title:
                    return r["category"]

        # Default: browsers unknown sites are neutral, unknown desktop apps are neutral
        return "neutral"

    def set_app_category(
        self, app_key: str, process_name: str, site_label: str, app_name: str, category: str
    ) -> None:
        if category not in ("productive", "neutral", "unproductive"):
            return
        low_proc = (process_name or "").lower().strip()
        low_site = (site_label or "").lower().strip()
        with self._lock:
            if low_site:
                pp, tp = "", low_site
            else:
                pp, tp = low_proc, ""
            self.conn.execute(
                """
                INSERT INTO app_rules(process_pattern, title_pattern, category, display_name)
                VALUES(?, ?, ?, ?)
                ON CONFLICT(process_pattern, title_pattern)
                DO UPDATE SET category=excluded.category, display_name=excluded.display_name
                """,
                (pp, tp, category, app_name),
            )
            # Also retroactively update today's usage row(s) for instant visual feedback
            t = today_str()
            if low_site:
                self.conn.execute(
                    "UPDATE usage_daily SET category=? WHERE date=? AND (app_key=? OR LOWER(site_label)=?)",
                    (category, t, app_key, low_site),
                )
            else:
                self.conn.execute(
                    """
                    UPDATE usage_daily SET category=?
                    WHERE date=? AND (
                        app_key=?
                        OR (
                            LOWER(process_name)=?
                            AND (
                                site_label=''
                                OR LOWER(site_label) NOT IN (
                                    SELECT LOWER(title_pattern) FROM app_rules
                                    WHERE process_pattern='' AND title_pattern!=''
                                )
                            )
                        )
                    )
                    """,
                    (category, t, app_key, low_proc),
                )
            self.conn.commit()
            self._recompute_today_totals(t)

    def _recompute_today_totals(self, date_s: str):
        rows = self.conn.execute(
            "SELECT category, SUM(seconds) AS total FROM usage_daily WHERE date=? AND app_key != '__idle__' GROUP BY category",
            (date_s,),
        ).fetchall()
        sums = {"productive": 0.0, "neutral": 0.0, "unproductive": 0.0}
        for r in rows:
            if r["category"] in sums:
                sums[r["category"]] = float(r["total"] or 0.0)
        idle_row = self.conn.execute(
            "SELECT seconds FROM usage_daily WHERE date=? AND app_key='__idle__'", (date_s,)
        ).fetchone()
        idle_s = float(idle_row["seconds"] if idle_row else 0.0)
        self.conn.execute(
            """
            INSERT INTO daily_stats(date, productive_sec, neutral_sec, unproductive_sec, idle_sec)
            VALUES(?, ?, ?, ?, ?)
            ON CONFLICT(date) DO UPDATE SET
                productive_sec=excluded.productive_sec,
                neutral_sec=excluded.neutral_sec,
                unproductive_sec=excluded.unproductive_sec,
                idle_sec=excluded.idle_sec
            """,
            (date_s, sums["productive"], sums["neutral"], sums["unproductive"], idle_s),
        )
        self.conn.commit()

    # ---------------- Tracking writes ----------------

    def _ensure_daily_row(self, date_s: str):
        self.conn.execute(
            "INSERT OR IGNORE INTO daily_stats(date) VALUES(?)", (date_s,)
        )

    def _update_streak(self, date_s: str):
        prof = self.conn.execute("SELECT current_streak_days, best_streak_days, last_active_date FROM profile WHERE id=1").fetchone()
        last_d = prof["last_active_date"]
        if last_d == date_s:
            return
        cur_streak = int(prof["current_streak_days"])
        best_streak = int(prof["best_streak_days"])
        if last_d:
            try:
                delta_days = (dt.date.fromisoformat(date_s) - dt.date.fromisoformat(last_d)).days
                cur_streak = cur_streak + 1 if delta_days == 1 else 1
            except Exception:
                cur_streak = 1
        else:
            cur_streak = 1
        best_streak = max(best_streak, cur_streak)
        self.conn.execute(
            "UPDATE profile SET current_streak_days=?, best_streak_days=?, last_active_date=? WHERE id=1",
            (cur_streak, best_streak, date_s),
        )

    def record_tick(
        self,
        dt_sec: float,
        state: str,  # 'active' | 'idle' | 'chill'
        app_key: str,
        app_name: str,
        process_name: str,
        site_label: str,
        category: str,
        monitor_label: str,
        combo_mult: float,
        focus_streak_sec: float,
        now_ts: float,
        check_achievements: bool = True,
    ) -> Dict[str, Any]:
        """Persist a single tracking tick and return earned xp/coins & any newly unlocked achievements."""
        t = today_str()
        xp_gain = 0.0
        coin_gain = 0.0

        with self._lock:
            self._ensure_daily_row(t)

            if state == "chill":
                self.conn.execute(
                    "UPDATE daily_stats SET chill_sec = chill_sec + ? WHERE date=?", (dt_sec, t)
                )
                self.conn.execute(
                    "UPDATE profile SET total_chill_sec = total_chill_sec + ? WHERE id=1", (dt_sec,)
                )
            elif state == "idle":
                self.conn.execute(
                    """
                    INSERT INTO usage_daily(date, app_key, app_name, process_name, site_label, category, monitor_label, seconds)
                    VALUES(?, '__idle__', 'Idle / AFK', '', '', 'unproductive', ?, ?)
                    ON CONFLICT(date, app_key) DO UPDATE SET seconds = seconds + excluded.seconds
                    """,
                    (t, monitor_label, dt_sec),
                )
                self.conn.execute(
                    "UPDATE daily_stats SET idle_sec = idle_sec + ? WHERE date=?", (dt_sec, t)
                )
                self.conn.execute(
                    "UPDATE profile SET total_idle_sec = total_idle_sec + ? WHERE id=1", (dt_sec,)
                )
            else:
                self.conn.execute(
                    """
                    INSERT INTO usage_daily(date, app_key, app_name, process_name, site_label, category, monitor_label, seconds)
                    VALUES(?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(date, app_key) DO UPDATE SET
                        seconds = seconds + excluded.seconds,
                        app_name = excluded.app_name,
                        monitor_label = excluded.monitor_label
                    """,
                    (t, app_key, app_name, process_name, site_label, category, monitor_label, dt_sec),
                )

                if category == "productive":
                    # Gentle passive tick; main XP comes from completing customizable Pomodoros!
                    xp_gain = dt_sec * 0.04 * combo_mult
                    coin_gain = xp_gain / 20.0
                    self.conn.execute(
                        "UPDATE daily_stats SET productive_sec = productive_sec + ?, xp_earned = xp_earned + ?, coins_earned = coins_earned + ?, best_combo_sec = MAX(best_combo_sec, ?) WHERE date=?",
                        (dt_sec, xp_gain, coin_gain, focus_streak_sec, t),
                    )
                    self.conn.execute(
                        "UPDATE profile SET xp = xp + ?, coins = coins + ?, total_productive_sec = total_productive_sec + ?, best_focus_streak_sec = MAX(best_focus_streak_sec, ?) WHERE id=1",
                        (xp_gain, coin_gain, dt_sec, focus_streak_sec),
                    )
                    self._update_streak(t)
                elif category == "neutral":
                    xp_gain = dt_sec * 0.08
                    coin_gain = xp_gain / 35.0
                    self.conn.execute(
                        "UPDATE daily_stats SET neutral_sec = neutral_sec + ?, xp_earned = xp_earned + ?, coins_earned = coins_earned + ? WHERE date=?",
                        (dt_sec, xp_gain, coin_gain, t),
                    )
                    self.conn.execute(
                        "UPDATE profile SET xp = xp + ?, coins = coins + ? WHERE id=1",
                        (xp_gain, coin_gain),
                    )
                else:
                    self.conn.execute(
                        "UPDATE daily_stats SET unproductive_sec = unproductive_sec + ? WHERE date=?",
                        (dt_sec, t),
                    )
                    self.conn.execute(
                        "UPDATE profile SET total_unproductive_sec = total_unproductive_sec + ? WHERE id=1",
                        (dt_sec,),
                    )

            # Merge into timeline_blocks for smooth timeline ribbon
            last_blk = self.conn.execute(
                "SELECT id, app_name, state, end_ts FROM timeline_blocks WHERE date=? ORDER BY id DESC LIMIT 1",
                (t,),
            ).fetchone()
            blk_name = "Chill Mode" if state == "chill" else ("Idle / AFK" if state == "idle" else app_name)
            blk_cat = "chill" if state == "chill" else ("idle" if state == "idle" else category)
            if (
                last_blk
                and last_blk["state"] == state
                and last_blk["app_name"] == blk_name
                and (now_ts - float(last_blk["end_ts"])) <= 6.0
            ):
                self.conn.execute(
                    "UPDATE timeline_blocks SET end_ts=? WHERE id=?", (now_ts, last_blk["id"])
                )
            else:
                self.conn.execute(
                    "INSERT INTO timeline_blocks(date, start_ts, end_ts, app_name, category, state, monitor_label) VALUES(?,?,?,?,?,?,?)",
                    (t, max(0.0, now_ts - dt_sec), now_ts, blk_name, blk_cat, state, monitor_label),
                )

            newly_unlocked = self._check_achievements_locked() if check_achievements else []
            self.conn.commit()

        return {
            "xp_gain": xp_gain,
            "coin_gain": coin_gain,
            "new_achievements": newly_unlocked,
        }

    # ---------------- Pomodoro XP Engine ----------------

    @staticmethod
    def calc_pomo_reward(work_min: int, completed_today: int = 0) -> Tuple[int, int, float]:
        """Non-linear difficulty-scaled Pomodoro reward.
        2×120m (2h) yields far more XP than 5×25m because sustained deep work is exponentially harder!
        """
        m = max(25, min(120, int(work_min)))
        base_xp = 90.0 * ((m / 25.0) ** 1.68)
        base_gold = 18.0 * ((m / 25.0) ** 1.55)
        chain_mult = 1.0 + min(0.90, max(0, int(completed_today)) * 0.15)
        return int(round(base_xp * chain_mult)), int(round(base_gold * chain_mult)), round(chain_mult, 2)

    def get_pomodoro_stats_today(self) -> Dict[str, Any]:
        t = today_str()
        with self._lock:
            s = self.get_settings()
            work_min = int(s.get("pomo_work_min", 50))
            break_min = int(s.get("pomo_break_min", 10))
            rows = self.conn.execute(
                "SELECT status, xp_awarded, coins_awarded FROM pomodoros WHERE date=?",
                (t,),
            ).fetchall()
            completed = sum(1 for r in rows if r["status"] == "completed")
            penalties = sum(1 for r in rows if r["status"] == "penalty")
            pomo_xp = sum(float(r["xp_awarded"]) for r in rows)
            next_xp, next_gold, chain_mult = self.calc_pomo_reward(work_min, completed)
            return {
                "completed_today": completed,
                "penalties_today": penalties,
                "xp_today": round(pomo_xp, 1),
                "work_min": work_min,
                "break_min": break_min,
                "afk_penalty_min": int(s.get("pomo_afk_penalty_min", 5)),
                "next_xp": next_xp,
                "next_gold": next_gold,
                "chain_mult": chain_mult,
            }

    def complete_pomodoro(self, work_min: int, break_min: int) -> Dict[str, Any]:
        t = today_str()
        now_iso = dt.datetime.now().isoformat(timespec="seconds")
        with self._lock:
            self._ensure_daily_row(t)
            done = self.conn.execute(
                "SELECT COUNT(*) FROM pomodoros WHERE date=? AND status='completed'", (t,)
            ).fetchone()[0]
            xp_add, gold_add, chain_mult = self.calc_pomo_reward(work_min, int(done))
            self.conn.execute(
                "INSERT INTO pomodoros(date, work_min, break_min, xp_awarded, coins_awarded, status, ended_at) VALUES(?,?,?,?,?,?,?)",
                (t, int(work_min), int(break_min), xp_add, gold_add, "completed", now_iso),
            )
            self.conn.execute(
                "UPDATE profile SET xp = xp + ?, coins = coins + ? WHERE id=1",
                (xp_add, gold_add),
            )
            self.conn.execute(
                "UPDATE daily_stats SET xp_earned = xp_earned + ?, coins_earned = coins_earned + ? WHERE date=?",
                (xp_add, gold_add, t),
            )
            newly = self._check_achievements_locked()
            self.conn.commit()
            return {
                "xp": xp_add,
                "coins": gold_add,
                "chain_mult": chain_mult,
                "completed_today": int(done) + 1,
                "work_min": int(work_min),
                "new_achievements": newly,
            }

    def apply_pomodoro_afk_penalty(self, work_min: int, afk_sec: float) -> Dict[str, Any]:
        t = today_str()
        now_iso = dt.datetime.now().isoformat(timespec="seconds")
        with self._lock:
            self._ensure_daily_row(t)
            base_xp, _, _ = self.calc_pomo_reward(work_min, 0)
            prof = self.conn.execute("SELECT xp, coins FROM profile WHERE id=1").fetchone()
            xp_pen = min(int(prof["xp"] or 0), max(15, int(round(base_xp * 0.25))))
            gold_pen = min(int(prof["coins"] or 0), 10)
            self.conn.execute(
                "UPDATE profile SET xp = MAX(0, xp - ?), coins = MAX(0, coins - ?) WHERE id=1",
                (xp_pen, gold_pen),
            )
            self.conn.execute(
                "UPDATE daily_stats SET xp_earned = MAX(0, xp_earned - ?), coins_earned = MAX(0, coins_earned - ?) WHERE date=?",
                (xp_pen, gold_pen, t),
            )
            self.conn.execute(
                "INSERT INTO pomodoros(date, work_min, break_min, xp_awarded, coins_awarded, status, ended_at) VALUES(?,?,?,?,?,?,?)",
                (t, int(work_min), 0, -xp_pen, -gold_pen, "penalty", now_iso),
            )
            self.conn.commit()
            return {"xp_penalty": xp_pen, "gold_penalty": gold_pen, "afk_sec": int(afk_sec)}

    def get_pomodoro_history(self, days: int = 7) -> List[Dict[str, Any]]:
        today_d = dt.date.today()
        out: List[Dict[str, Any]] = []
        with self._lock:
            for i in range(days - 1, -1, -1):
                d = (today_d - dt.timedelta(days=i)).isoformat()
                rows = self.conn.execute(
                    "SELECT status, work_min, xp_awarded FROM pomodoros WHERE date=?", (d,)
                ).fetchall()
                done = sum(1 for r in rows if r["status"] == "completed")
                mins = sum(int(r["work_min"]) for r in rows if r["status"] == "completed")
                xp = sum(float(r["xp_awarded"]) for r in rows)
                out.append({
                    "date": d,
                    "label": (today_d - dt.timedelta(days=i)).strftime("%a").upper(),
                    "completed": done,
                    "minutes": mins,
                    "xp": round(xp, 1),
                })
        return out

    def reclassify_retroactive_idle(
        self, app_key: str, category: str, seconds: float, monitor_label: str
    ) -> None:
        """
        When inactivity hits the N-second threshold, pull those N idle seconds
        back out of the last active app and assign them to Idle / AFK (unproductive).
        """
        if seconds <= 0.1 or not app_key:
            return
        t = today_str()
        with self._lock:
            row = self.conn.execute(
                "SELECT seconds FROM usage_daily WHERE date=? AND app_key=?", (t, app_key)
            ).fetchone()
            if not row:
                return
            deduct = min(float(row["seconds"]), seconds)
            if deduct <= 0:
                return
            self.conn.execute(
                "UPDATE usage_daily SET seconds = MAX(0, seconds - ?) WHERE date=? AND app_key=?",
                (deduct, t, app_key),
            )
            self.conn.execute(
                """
                INSERT INTO usage_daily(date, app_key, app_name, process_name, site_label, category, monitor_label, seconds)
                VALUES(?, '__idle__', 'Idle / AFK', '', '', 'unproductive', ?, ?)
                ON CONFLICT(date, app_key) DO UPDATE SET seconds = seconds + excluded.seconds
                """,
                (t, monitor_label, deduct),
            )
            if category == "productive":
                self.conn.execute(
                    "UPDATE daily_stats SET productive_sec = MAX(0, productive_sec - ?), idle_sec = idle_sec + ? WHERE date=?",
                    (deduct, deduct, t),
                )
                self.conn.execute(
                    "UPDATE profile SET total_productive_sec = MAX(0, total_productive_sec - ?), total_idle_sec = total_idle_sec + ? WHERE id=1",
                    (deduct, deduct),
                )
            elif category == "neutral":
                self.conn.execute(
                    "UPDATE daily_stats SET neutral_sec = MAX(0, neutral_sec - ?), idle_sec = idle_sec + ? WHERE date=?",
                    (deduct, deduct, t),
                )
                self.conn.execute(
                    "UPDATE profile SET total_idle_sec = total_idle_sec + ? WHERE id=1", (deduct,)
                )
            else:
                self.conn.execute(
                    "UPDATE daily_stats SET unproductive_sec = MAX(0, unproductive_sec - ?), idle_sec = idle_sec + ? WHERE date=?",
                    (deduct, deduct, t),
                )
                self.conn.execute(
                    "UPDATE profile SET total_unproductive_sec = MAX(0, total_unproductive_sec - ?), total_idle_sec = total_idle_sec + ? WHERE id=1",
                    (deduct, deduct),
                )
            self.conn.commit()

    # ---------------- Gamification ----------------

    def _compute_metrics_locked(self) -> Dict[str, float]:
        t = today_str()
        prof = self.conn.execute("SELECT * FROM profile WHERE id=1").fetchone()
        day = self.conn.execute("SELECT * FROM daily_stats WHERE date=?", (t,)).fetchone()
        settings = self.get_settings()
        lvl = level_progress(int(prof["xp"]))["level"]

        editor_sec = float(
            self.conn.execute(
                """
                SELECT COALESCE(SUM(seconds), 0) FROM usage_daily
                WHERE LOWER(process_name) IN ('adobe premiere pro.exe','afterfx.exe','resolve.exe','capcut.exe','photoshop.exe','illustrator.exe','blender.exe')
                """
            ).fetchone()[0]
        )
        code_sec = float(
            self.conn.execute(
                """
                SELECT COALESCE(SUM(seconds), 0) FROM usage_daily
                WHERE LOWER(process_name) IN ('code.exe','cursor.exe','windsurf.exe','pycharm64.exe','idea64.exe','webstorm64.exe','devenv.exe','windowsterminal.exe','powershell.exe','pwsh.exe','cmd.exe')
                """
            ).fetchone()[0]
        )
        today_prod = float(day["productive_sec"] if day else 0.0)
        goal_sec = max(60.0, float(settings.get("daily_goal_minutes", 180)) * 60.0)
        return {
            "total_productive_sec": float(prof["total_productive_sec"]),
            "best_focus_streak_sec": float(prof["best_focus_streak_sec"]),
            "best_streak_days": float(prof["best_streak_days"]),
            "sessions_completed": float(prof["sessions_completed"]),
            "total_claims": float(prof["total_claims"]),
            "level": float(lvl),
            "editor_sec": editor_sec,
            "code_sec": code_sec,
            "today_productive_sec": today_prod,
            "today_best_combo_sec": float(day["best_combo_sec"] if day else 0.0),
            "today_xp": float(day["xp_earned"] if day else 0.0),
            "today_goal_pct": (today_prod / goal_sec) * 100.0,
        }

    def _check_achievements_locked(self) -> List[Dict[str, Any]]:
        metrics = self._compute_metrics_locked()
        unlocked_rows = self.conn.execute("SELECT id FROM achievements").fetchall()
        unlocked = {r["id"] for r in unlocked_rows}
        newly: List[Dict[str, Any]] = []
        now_iso = dt.datetime.now().isoformat(timespec="seconds")

        for ach in ACHIEVEMENTS_CATALOG:
            if ach["id"] in unlocked:
                continue
            val = metrics.get(ach["metric"], 0.0)
            if val >= ach["target"]:
                self.conn.execute(
                    "INSERT OR IGNORE INTO achievements(id, unlocked_at) VALUES(?, ?)",
                    (ach["id"], now_iso),
                )
                self.conn.execute(
                    "UPDATE profile SET xp = xp + ?, coins = coins + ? WHERE id=1",
                    (ach["xp"], ach["coins"]),
                )
                newly.append(dict(ach))
        return newly

    def get_quests(self) -> List[Dict[str, Any]]:
        t = today_str()
        with self._lock:
            metrics = self._compute_metrics_locked()
            claimed_rows = self.conn.execute(
                "SELECT quest_id, claimed FROM daily_quests WHERE date=?", (t,)
            ).fetchall()
            claimed_map = {r["quest_id"]: bool(r["claimed"]) for r in claimed_rows}
            out = []
            for q in DAILY_QUEST_TEMPLATES:
                prog = min(float(q["target"]), float(metrics.get(q["metric"], 0.0)))
                completed = prog >= q["target"]
                out.append(
                    {
                        **q,
                        "progress": round(prog, 1),
                        "pct": round((prog / max(1, q["target"])) * 100.0, 1),
                        "completed": completed,
                        "claimed": claimed_map.get(q["quest_id"], False),
                    }
                )
            return out

    def claim_quest(self, quest_id: str) -> Dict[str, Any]:
        t = today_str()
        qdef = next((q for q in DAILY_QUEST_TEMPLATES if q["quest_id"] == quest_id), None)
        if not qdef:
            return {"ok": False, "error": "Quest not found."}
        with self._lock:
            metrics = self._compute_metrics_locked()
            prog = float(metrics.get(qdef["metric"], 0.0))
            if prog < qdef["target"]:
                return {"ok": False, "error": "Quest not completed yet."}
            row = self.conn.execute(
                "SELECT claimed FROM daily_quests WHERE date=? AND quest_id=?", (t, quest_id)
            ).fetchone()
            if row and row["claimed"]:
                return {"ok": False, "error": "Already claimed."}
            self.conn.execute(
                "INSERT INTO daily_quests(date, quest_id, progress, claimed) VALUES(?, ?, ?, 1) ON CONFLICT(date, quest_id) DO UPDATE SET claimed=1, progress=excluded.progress",
                (t, quest_id, prog),
            )
            self.conn.execute(
                "UPDATE profile SET xp = xp + ?, coins = coins + ?, total_claims = total_claims + 1 WHERE id=1",
                (qdef["xp"], qdef["coins"]),
            )
            self._ensure_daily_row(t)
            self.conn.execute(
                "UPDATE daily_stats SET xp_earned = xp_earned + ?, coins_earned = coins_earned + ? WHERE date=?",
                (qdef["xp"], qdef["coins"], t),
            )
            newly = self._check_achievements_locked()
            self.conn.commit()
            return {"ok": True, "xp": qdef["xp"], "coins": qdef["coins"], "new_achievements": newly}

    def redeem_reward(self, reward_id: str) -> Dict[str, Any]:
        with self._lock:
            rw = self.conn.execute("SELECT * FROM rewards WHERE id=?", (reward_id,)).fetchone()
            if not rw:
                return {"ok": False, "error": "Reward not found."}
            prof = self.conn.execute("SELECT coins FROM profile WHERE id=1").fetchone()
            cost = int(rw["cost"])
            if float(prof["coins"]) < cost:
                return {"ok": False, "error": f"Need {cost} coins (you have {int(prof['coins'])})."}
            self.conn.execute("UPDATE profile SET coins = coins - ? WHERE id=1", (cost,))
            self.conn.execute(
                "INSERT INTO redemptions(reward_id, reward_name, cost, redeemed_at) VALUES(?,?,?,?)",
                (rw["id"], rw["name"], cost, dt.datetime.now().isoformat(timespec="seconds")),
            )
            self.conn.commit()
            return {"ok": True, "name": rw["name"], "cost": cost}

    def add_custom_reward(self, name: str, description: str, cost: int, icon: str = "gift") -> Dict[str, Any]:
        name = (name or "").strip()[:40]
        if not name:
            return {"ok": False, "error": "Name is required."}
        cost = max(5, min(10000, int(cost or 25)))
        rid = f"custom_{int(time.time() * 1000)}"
        with self._lock:
            self.conn.execute(
                "INSERT INTO rewards(id, name, description, cost, icon, category, builtin) VALUES(?,?,?,?,?,'custom',0)",
                (rid, name, (description or "Custom reward").strip()[:100], cost, icon or "gift"),
            )
            self.conn.commit()
        return {"ok": True, "id": rid}

    def delete_custom_reward(self, reward_id: str) -> bool:
        with self._lock:
            cur = self.conn.execute("DELETE FROM rewards WHERE id=? AND builtin=0", (reward_id,))
            self.conn.commit()
            return cur.rowcount > 0

    def get_pet_state(self) -> Dict[str, Any]:
        with self._lock:
            row = self.conn.execute("SELECT * FROM pet_stats WHERE id=1").fetchone()
            owned = [r["item_id"] for r in self.conn.execute("SELECT item_id FROM pet_inventory").fetchall()]
            unlocked_sp = [r["species_id"] for r in self.conn.execute("SELECT species_id FROM unlocked_pets").fetchall()]
            if "cat" not in unlocked_sp:
                unlocked_sp.append("cat")
            # Auto-unlock pets if player has reached their required level
            prof = self.conn.execute("SELECT xp FROM profile WHERE id=1").fetchone()
            cur_lvl = level_progress(int(prof["xp"]) if prof else 0)["level"]
            for pdef in PET_SPECIES_CATALOG:
                if pdef["id"] not in unlocked_sp and cur_lvl >= pdef["unlock_level"]:
                    self.conn.execute(
                        "INSERT OR IGNORE INTO unlocked_pets(species_id, unlocked_at) VALUES(?, ?)",
                        (pdef["id"], dt.datetime.now().isoformat(timespec="seconds")),
                    )
                    unlocked_sp.append(pdef["id"])
                    self.conn.commit()
            s = self.get_settings()
            sp_pref = s.get("pet_species", "cat")
            if sp_pref == "auto":
                sp_pref = "shiro" if (s.get("active_theme") == "shinchan" and "shiro" in unlocked_sp) else "cat"
            species = sp_pref if sp_pref in unlocked_sp else "cat"
            return {
                "happiness": int(round(float(row["happiness"]) if row else 80)),
                "pets_count": int(row["pets_count"]) if row else 0,
                "snacks_count": int(row["snacks_count"]) if row else 0,
                "rubs_count": int(row["rubs_count"]) if row else 0,
                "owned_items": owned,
                "unlocked_species": unlocked_sp,
                "equipped_cloth": s.get("pet_equipped_cloth", ""),
                "equipped_toy": s.get("pet_equipped_toy", ""),
                "species": species,
                "species_pref": species,
            }

    def unlock_or_equip_pet_species(self, species_id: str) -> Dict[str, Any]:
        pdef = next((p for p in PET_SPECIES_CATALOG if p["id"] == species_id), None)
        if not pdef:
            return {"ok": False, "error": "Pet not found."}
        with self._lock:
            st = self.get_pet_state()
            if species_id not in st["unlocked_species"]:
                prof = self.conn.execute("SELECT coins FROM profile WHERE id=1").fetchone()
                if float(prof["coins"]) < pdef["cost"]:
                    return {"ok": False, "error": f"Need {pdef['cost']} Gold (or reach LVL {pdef['unlock_level']})!"}
                self.conn.execute("UPDATE profile SET coins = coins - ? WHERE id=1", (pdef["cost"],))
                self.conn.execute(
                    "INSERT OR IGNORE INTO unlocked_pets(species_id, unlocked_at) VALUES(?, ?)",
                    (species_id, dt.datetime.now().isoformat(timespec="seconds")),
                )
                self.update_settings({"pet_species": species_id})
                self.conn.commit()
                return {"ok": True, "action": "unlocked", "pet": pdef}
            self.update_settings({"pet_species": species_id})
            self.conn.commit()
            return {"ok": True, "action": "equipped", "pet": pdef}

    def verify_dev_password(self, password: str) -> Dict[str, Any]:
        h = hashlib.sha256((password or "").strip().encode("utf-8")).hexdigest()
        info = DEV_USERS.get(h)
        if not info:
            return {"ok": False, "error": "Wrong developer password."}
        now_iso = dt.datetime.now().isoformat(timespec="seconds")
        with self._lock:
            prof = self.conn.execute("SELECT unlocked_themes FROM profile WHERE id=1").fetchone()
            raw = json.loads(prof["unlocked_themes"] or '["pastel_pop","shinchan","arcade_16","custom"]')
            # Add this dev user's signature theme
            if info["theme"] not in raw:
                raw.append(info["theme"])
            if info["allow_kuromi"] and "kuromi_night" not in raw:
                raw.append("kuromi_night")
            self.conn.execute("UPDATE profile SET unlocked_themes=? WHERE id=1", (json.dumps(raw),))
            # Unlock Kuromi ONLY for adrija & tirtho!
            if info["allow_kuromi"]:
                self.conn.execute(
                    "INSERT OR IGNORE INTO unlocked_pets(species_id, unlocked_at) VALUES('kuromi', ?)",
                    (now_iso,),
                )
            updates = {
                "dev_mode": True,
                "dev_user": info["name"],
                "active_theme": info["theme"],
            }
            if info["auto_pet"]:
                updates["pet_species"] = info["auto_pet"]
            self.update_settings(updates)
            self.conn.commit()
            return {"ok": True, "user": info["name"], "theme": info["theme"], "msg": info["welcome"]}

    def dev_action(self, action: str) -> Dict[str, Any]:
        settings = self.get_settings()
        if not settings.get("dev_mode"):
            return {"ok": False, "error": "Dev mode is locked."}
        dev_user = settings.get("dev_user", "")
        allow_kuromi = dev_user in ("tirtho", "adrija")
        now_iso = dt.datetime.now().isoformat(timespec="seconds")
        with self._lock:
            if action == "lock":
                self.update_settings({"dev_mode": False})
                return {"ok": True, "msg": "Developer Mode locked."}
            if action == "add_gold":
                self.conn.execute("UPDATE profile SET coins = coins + 5000 WHERE id=1")
                self.conn.commit()
                return {"ok": True, "msg": "+5,000 Gold added!"}
            if action == "add_xp":
                self.conn.execute("UPDATE profile SET xp = xp + 5000 WHERE id=1")
                self.conn.commit()
                return {"ok": True, "msg": "+5,000 XP added!"}
            if action == "unlock_themes":
                all_ids = [
                    t["id"] for t in THEME_CATALOG
                    if not t.get("exclusive")
                    or t["exclusive"] == dev_user
                    or (t["exclusive"] == "kuromi" and allow_kuromi)
                ]
                self.conn.execute("UPDATE profile SET unlocked_themes=? WHERE id=1", (json.dumps(all_ids),))
                self.conn.commit()
                return {"ok": True, "msg": "All available themes unlocked!"}
            if action == "unlock_pets":
                for p in PET_SPECIES_CATALOG:
                    if p.get("exclusive") and not allow_kuromi:
                        continue
                    self.conn.execute("INSERT OR IGNORE INTO unlocked_pets(species_id, unlocked_at) VALUES(?, ?)", (p["id"], now_iso))
                self.conn.commit()
                return {"ok": True, "msg": "All available pets unlocked!"}
            if action == "unlock_items":
                for i in PET_SHOP_CATALOG:
                    self.conn.execute("INSERT OR IGNORE INTO pet_inventory(item_id, bought_at) VALUES(?, ?)", (i["id"], now_iso))
                self.conn.commit()
                return {"ok": True, "msg": "All clothes & toys unlocked!"}
            if action == "unlock_achievements":
                for a in ACHIEVEMENTS_CATALOG:
                    self.conn.execute("INSERT OR IGNORE INTO achievements(id, unlocked_at) VALUES(?, ?)", (a["id"], now_iso))
                self.conn.commit()
                return {"ok": True, "msg": "All 18 achievements unlocked!"}
            if action == "unlock_all":
                self.dev_action("unlock_themes")
                self.dev_action("unlock_pets")
                self.dev_action("unlock_items")
                self.dev_action("unlock_achievements")
                self.dev_action("add_gold")
                return {"ok": True, "msg": "EVERYTHING unlocked + 5,000 Gold!"}
        return {"ok": False, "error": "Unknown dev action."}

    def interact_pet(self, action: str) -> Dict[str, Any]:
        """action: 'pet' | 'snack' | 'rub'"""
        deltas = {
            "pet": ("pets_count", 6.0),
            "snack": ("snacks_count", 14.0),
            "rub": ("rubs_count", 9.0),
        }
        if action not in deltas:
            return {"ok": False}
        col, boost = deltas[action]
        with self._lock:
            self.conn.execute(
                f"UPDATE pet_stats SET {col} = {col} + 1, happiness = MIN(100, happiness + ?) WHERE id=1",
                (boost,),
            )
            self.conn.commit()
            return {"ok": True, **self.get_pet_state()}

    def buy_or_equip_pet_item(self, item_id: str) -> Dict[str, Any]:
        item = next((i for i in PET_SHOP_CATALOG if i["id"] == item_id), None)
        if not item:
            return {"ok": False, "error": "Item not found."}
        setting_key = "pet_equipped_cloth" if item["slot"] == "cloth" else "pet_equipped_toy"
        with self._lock:
            owned = self.conn.execute("SELECT 1 FROM pet_inventory WHERE item_id=?", (item_id,)).fetchone()
            s = self.get_settings()
            if not owned:
                prof = self.conn.execute("SELECT coins FROM profile WHERE id=1").fetchone()
                if float(prof["coins"]) < item["cost"]:
                    return {"ok": False, "error": f"Need {item['cost']} Gold!"}
                self.conn.execute("UPDATE profile SET coins = coins - ? WHERE id=1", (item["cost"],))
                self.conn.execute(
                    "INSERT INTO pet_inventory(item_id, bought_at) VALUES(?, ?)",
                    (item_id, dt.datetime.now().isoformat(timespec="seconds")),
                )
                self.update_settings({setting_key: item_id})
                self.conn.commit()
                return {"ok": True, "action": "bought", "item": item}
            # Already owned -> toggle equip/unequip!
            new_val = "" if s.get(setting_key) == item_id else item_id
            self.update_settings({setting_key: new_val})
            self.conn.commit()
            return {"ok": True, "action": "equipped" if new_val else "unequipped", "item": item}

    def unlock_or_equip_theme(self, theme_id: str) -> Dict[str, Any]:
        theme = next((t for t in THEME_CATALOG if t["id"] == theme_id), None)
        if not theme:
            return {"ok": False, "error": "Theme not found."}
        with self._lock:
            prof = self.conn.execute("SELECT coins, unlocked_themes FROM profile WHERE id=1").fetchone()
            raw_themes = json.loads(prof["unlocked_themes"] or '["pastel_pop","shinchan","arcade_16","custom"]')
            unlocked = list(dict.fromkeys([LEGACY_THEME_MAP.get(t, t) for t in raw_themes] + ["pastel_pop", "shinchan", "arcade_16", "custom"]))
            if theme_id not in unlocked:
                cost = int(theme["cost"])
                if float(prof["coins"]) < cost:
                    return {"ok": False, "error": f"Need {cost} coins to unlock {theme['name']}."}
                self.conn.execute("UPDATE profile SET coins = coins - ? WHERE id=1", (cost,))
                unlocked.append(theme_id)
                self.conn.execute(
                    "UPDATE profile SET unlocked_themes=? WHERE id=1", (json.dumps(unlocked),)
                )
            self.update_settings({"active_theme": theme_id})
            self.conn.commit()
            return {"ok": True, "theme_id": theme_id, "unlocked_themes": unlocked}

    def complete_session(self, summary: Dict[str, Any]) -> List[Dict[str, Any]]:
        with self._lock:
            self.conn.execute(
                """
                INSERT INTO sessions(started_at, ended_at, productive_sec, neutral_sec, unproductive_sec, idle_sec, xp_earned, coins_earned, best_combo_sec, top_app)
                VALUES(?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    summary["started_at"],
                    summary["ended_at"],
                    summary["productive_sec"],
                    summary["neutral_sec"],
                    summary["unproductive_sec"],
                    summary["idle_sec"],
                    summary["xp_earned"],
                    summary["coins_earned"],
                    summary["best_combo_sec"],
                    summary.get("top_app", ""),
                ),
            )
            if summary["productive_sec"] >= 30:
                self.conn.execute("UPDATE profile SET sessions_completed = sessions_completed + 1 WHERE id=1")
            newly = self._check_achievements_locked()
            self.conn.commit()
            return newly

    def get_level(self) -> int:
        with self._lock:
            row = self.conn.execute("SELECT xp FROM profile WHERE id=1").fetchone()
            xp = int(row["xp"]) if row else 0
        return level_progress(xp)["level"]

    def get_hud_quick_stats(self) -> Dict[str, Any]:
        """Ultra-lightweight lookup for the background loop & Mini HUD Widget."""
        t = today_str()
        with self._lock:
            prof = self.conn.execute("SELECT xp, coins FROM profile WHERE id=1").fetchone()
            day = self.conn.execute("SELECT productive_sec, unproductive_sec, idle_sec FROM daily_stats WHERE date=?", (t,)).fetchone()
            u_prod = self.conn.execute(
                "SELECT COALESCE(SUM(seconds), 0) FROM usage_daily WHERE date=? AND app_key != '__idle__' AND category='productive'",
                (t,),
            ).fetchone()
            u_unprod = self.conn.execute(
                "SELECT COALESCE(SUM(seconds), 0) FROM usage_daily WHERE date=? AND app_key != '__idle__' AND category='unproductive'",
                (t,),
            ).fetchone()
        lvl = level_progress(int(prof["xp"]) if prof else 0)
        prod_s = max(float(day["productive_sec"]) if day else 0.0, float(u_prod[0] or 0.0))
        unprod_s = max(float(day["unproductive_sec"]) if day else 0.0, float(u_unprod[0] or 0.0))
        idle_s = float(day["idle_sec"]) if day else 0.0
        return {
            "level": lvl["level"],
            "rank": lvl["rank"],
            "progress": lvl["progress"],
            "coins": int(prof["coins"]) if prof else 0,
            "productive_sec": prod_s,
            "unproductive_sec": unprod_s,
            "idle_sec": idle_s,
            "wasted_sec": unprod_s + idle_s,
        }

    def check_achievements_now(self) -> List[Dict[str, Any]]:
        with self._lock:
            newly = self._check_achievements_locked()
            if newly:
                self.conn.commit()
            return newly

    def reset_today(self) -> None:
        t = today_str()
        with self._lock:
            self.conn.execute("DELETE FROM usage_daily WHERE date=?", (t,))
            self.conn.execute("DELETE FROM timeline_blocks WHERE date=?", (t,))
            self.conn.execute("DELETE FROM daily_stats WHERE date=?", (t,))
            self.conn.execute("DELETE FROM daily_quests WHERE date=?", (t,))
            self.conn.commit()

    def export_csv(self) -> str:
        with self._lock:
            rows = self.conn.execute(
                "SELECT date, app_name, process_name, site_label, category, monitor_label, ROUND(seconds,1) AS seconds FROM usage_daily ORDER BY date DESC, seconds DESC"
            ).fetchall()
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["Date", "App", "Process", "Site", "Category", "Monitor", "Seconds", "Minutes"])
        for r in rows:
            writer.writerow([r["date"], r["app_name"], r["process_name"], r["site_label"], r["category"], r["monitor_label"], r["seconds"], round(float(r["seconds"]) / 60.0, 2)])
        return buf.getvalue()

    # ---------------- Read full UI payload ----------------

    def get_dashboard_data(self) -> Dict[str, Any]:
        t = today_str()
        with self._lock:
            prof = self.conn.execute("SELECT * FROM profile WHERE id=1").fetchone()
            settings = self.get_settings()
            lvl_info = level_progress(int(prof["xp"]))
            raw_themes = json.loads(prof["unlocked_themes"] or '["pastel_pop","shinchan","arcade_16","custom"]')
            unlocked_themes = list(dict.fromkeys([LEGACY_THEME_MAP.get(t, t) for t in raw_themes] + ["pastel_pop", "shinchan", "arcade_16", "custom"]))

            self._ensure_daily_row(t)
            day = self.conn.execute("SELECT * FROM daily_stats WHERE date=?", (t,)).fetchone()
            u_prod_row = self.conn.execute(
                "SELECT COALESCE(SUM(seconds), 0) FROM usage_daily WHERE date=? AND app_key != '__idle__' AND category='productive'",
                (t,),
            ).fetchone()
            prod_s = max(float(day["productive_sec"] if day else 0.0), float(u_prod_row[0] or 0.0))
            neut_s = float(day["neutral_sec"] if day else 0.0)
            unprod_s = float(day["unproductive_sec"] if day else 0.0)
            idle_s = float(day["idle_sec"] if day else 0.0)
            chill_s = float(day["chill_sec"] if day else 0.0)

            total_tracked = prod_s + neut_s + unprod_s + idle_s
            total_unproductive_combined = unprod_s + idle_s
            focus_score = round((prod_s / total_tracked) * 100) if total_tracked > 0 else 100

            usage_rows = self.conn.execute(
                "SELECT * FROM usage_daily WHERE date=? AND seconds >= 0.5 ORDER BY seconds DESC",
                (t,),
            ).fetchall()
            apps = [
                {
                    "app_key": r["app_key"],
                    "app_name": r["app_name"],
                    "process_name": r["process_name"],
                    "site_label": r["site_label"],
                    "category": r["category"],
                    "monitor_label": r["monitor_label"],
                    "seconds": round(float(r["seconds"]), 1),
                    "pct": round((float(r["seconds"]) / max(1.0, total_tracked)) * 100.0, 1),
                }
                for r in usage_rows
            ]

            timeline_rows = self.conn.execute(
                "SELECT start_ts, end_ts, app_name, category, state, monitor_label FROM timeline_blocks WHERE date=? ORDER BY id ASC LIMIT 240",
                (t,),
            ).fetchall()
            timeline = [dict(r) for r in timeline_rows]

            # Achievements with progress
            metrics = self._compute_metrics_locked()
            ach_unlocked_map = {
                r["id"]: r["unlocked_at"]
                for r in self.conn.execute("SELECT id, unlocked_at FROM achievements").fetchall()
            }
            achievements = []
            for a in ACHIEVEMENTS_CATALOG:
                val = min(float(a["target"]), float(metrics.get(a["metric"], 0.0)))
                achievements.append(
                    {
                        **a,
                        "unlocked": a["id"] in ach_unlocked_map,
                        "unlocked_at": ach_unlocked_map.get(a["id"], ""),
                        "progress": round(val, 1),
                        "pct": round((val / max(1, a["target"])) * 100.0, 1),
                    }
                )

            # 7-day history
            history = []
            today_d = dt.date.today()
            for i in range(6, -1, -1):
                d = (today_d - dt.timedelta(days=i)).isoformat()
                dr = self.conn.execute("SELECT * FROM daily_stats WHERE date=?", (d,)).fetchone()
                history.append(
                    {
                        "date": d,
                        "label": (today_d - dt.timedelta(days=i)).strftime("%a").upper(),
                        "productive_sec": round(float(dr["productive_sec"]) if dr else 0.0, 1),
                        "neutral_sec": round(float(dr["neutral_sec"]) if dr else 0.0, 1),
                        "unproductive_sec": round(float(dr["unproductive_sec"]) if dr else 0.0, 1),
                        "idle_sec": round(float(dr["idle_sec"]) if dr else 0.0, 1),
                        "xp_earned": round(float(dr["xp_earned"]) if dr else 0.0, 1),
                    }
                )

            rewards = [
                dict(r)
                for r in self.conn.execute("SELECT * FROM rewards ORDER BY builtin DESC, cost ASC").fetchall()
            ]
            redemptions = [
                dict(r)
                for r in self.conn.execute(
                    "SELECT reward_name, cost, redeemed_at FROM redemptions ORDER BY id DESC LIMIT 12"
                ).fetchall()
            ]
            recent_sessions = [
                dict(r)
                for r in self.conn.execute(
                    "SELECT * FROM sessions ORDER BY id DESC LIMIT 8"
                ).fetchall()
            ]

            dev_user = settings.get("dev_user", "")
            allow_kuromi = dev_user in ("tirtho", "adrija")
            visible_themes = [
                t for t in THEME_CATALOG
                if not t.get("exclusive")
                or t["exclusive"] == dev_user
                or (t["exclusive"] == "kuromi" and allow_kuromi)
            ]
            visible_pets = [
                p for p in PET_SPECIES_CATALOG
                if not p.get("exclusive") or allow_kuromi
            ]
            return {
                "settings": settings,
                "profile": {
                    **lvl_info,
                    "coins": int(prof["coins"]),
                    "total_productive_sec": round(float(prof["total_productive_sec"]), 1),
                    "total_idle_sec": round(float(prof["total_idle_sec"]), 1),
                    "total_chill_sec": round(float(prof["total_chill_sec"]), 1),
                    "current_streak_days": int(prof["current_streak_days"]),
                    "best_streak_days": int(prof["best_streak_days"]),
                    "best_focus_streak_sec": round(float(prof["best_focus_streak_sec"]), 1),
                    "unlocked_themes": unlocked_themes,
                    "sessions_completed": int(prof["sessions_completed"]),
                },
                "today": {
                    "date": t,
                    "productive_sec": round(prod_s, 1),
                    "neutral_sec": round(neut_s, 1),
                    "unproductive_sec": round(unprod_s, 1),
                    "idle_sec": round(idle_s, 1),
                    "unproductive_total_sec": round(total_unproductive_combined, 1),
                    "chill_sec": round(chill_s, 1),
                    "total_tracked_sec": round(total_tracked, 1),
                    "xp_earned": round(float(day["xp_earned"] if day else 0.0), 1),
                    "coins_earned": round(float(day["coins_earned"] if day else 0.0), 1),
                    "best_combo_sec": round(float(day["best_combo_sec"] if day else 0.0), 1),
                    "focus_score": focus_score,
                    "goal_sec": int(settings.get("daily_goal_minutes", 180)) * 60,
                },
                "apps": apps,
                "timeline": timeline,
                "quests": self.get_quests(),
                "achievements": achievements,
                "themes": visible_themes,
                "textures": TEXTURE_CATALOG,
                "pet_species_catalog": visible_pets,
                "pet_shop": PET_SHOP_CATALOG,
                "pet": self.get_pet_state(),
                "pomodoro": self.get_pomodoro_stats_today(),
                "pomodoro_history": self.get_pomodoro_history(7),
                "rewards": rewards,
                "redemptions": redemptions,
                "history": history,
                "sessions": recent_sessions,
            }
