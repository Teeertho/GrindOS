# 🎮 GrindOS — Retro-Modern Gamified PC Productivity Tracker

A slick, arcade-style Windows productivity tracker that locks onto your **main monitor (Monitor 1)**, catches inactivity automatically, and turns focused work into XP, levels, combos, quests, achievements, and real-life break rewards.

## ✨ Features

- **Multi-Monitor Priority (`MON 1` Locked)**
  - Tracks the topmost active app on your **primary monitor** even when you click a browser, Discord, or Spotify on your secondary monitor.
  - Includes a live **Multi-Monitor Radar** showing real display layouts and which windows are tracked vs ignored.
  - Optional on-demand ephemeral **PEEK** preview of Monitor 1 (never saved to disk).
- **Browser Site & App Tracking**
  - Breaks down time by app (`Premiere Pro`, `After Effects`, `VS Code`, `Photoshop`, etc.) and browser sites (`Chrome · YouTube`, `Edge · GitHub`, etc.).
  - Flip any app or site between **Productive**, **Neutral**, and **Unproductive** with one click inside the **APPS** tab.
- **Customizable Inactivity / Idle Timer**
  - Defaults to **10 seconds** — change it anytime in **CONFIG** (presets `5s`–`5m`, slider, or exact seconds).
  - Stops active tracking when your mouse & keyboard stay idle past your limit, breaks your combo, and counts inactivity as **Unproductive (AFK)** (with optional retroactive idle deduction).
- **Chill Mode & Clean Turn-Off**
  - No auto-start on boot — open it when you're ready to grind.
  - Big **TRACKING / CHILL MODE** toggle pauses tracking with zero AFK penalty and shows a retro RPG **Session Complete** grade card (`S+`–`D`).
  - Explicit **⏻** power button saves your session and exits cleanly.
- **Gamification & Retro-Modern UI**
  - Animated cyber-monitor pet reacting to your state (working, high combo aura, sleepy AFK, sunglasses & boba in Chill Mode).
  - XP, levels, rank titles, combo multipliers (`1.0x`–`3.0x`), coins, daily streaks.
  - **4 Daily Quests**, **18 Achievements**, **Rewards Shop** (with custom rewards + unlockable themes: `ARCADE NEON`, `CYBER AMBER`, `SYNTHWAVE 84`, `MATRIX CRT`, `GAMEBOY DMG`).
  - Particle bursts, floating `+XP` ticks, CRT scanlines toggle, and procedural 8-bit Web Audio SFX.
  - 7-day stacked stats chart, timeline ribbon, and CSV export.

## 🚀 Download & Run (Windows 10/11)

1. Go to the **[Releases](../../releases/latest)** page.
2. Download **`GrindOS.exe`** (standalone — no installer or Python needed!).
3. Double-click **`GrindOS.exe`** when you start working.
4. Click **TRACKING / CHILL MODE** when taking a break, or **⏻** to turn it off completely.

> Your stats, XP, settings, and achievements are saved locally at `%APPDATA%\GrindOS\data\grindos.db` — nothing ever leaves your PC.
>
> *Note: Windows SmartScreen may show an "Unknown publisher" prompt on the first launch because the `.exe` is not code-signed. Click **More info → Run anyway**.*

## 🛠 Build From Source

```powershell
# Requires Python 3.11+ with pywebview, pillow, pyinstaller
.\build_exe.ps1
```

Or run directly:

```powershell
python app.py
```

## License

MIT
