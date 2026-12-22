# 🎮 GrindOS — Solid 16-Bit Retro Productivity Tracker

A chunky, zero-blur, zero-glass Windows productivity tracker inspired by real 16-bit consoles (`SNES`, `PICO-8`, `Famicom`, `GameBoy DMG`). Locks onto your **main monitor (Monitor 1)**, catches inactivity automatically, floats an optional **in-game corner HUD widget**, pops **top-of-screen Achievement / Level-Up banners**, and keeps tracking cleanly in the **system tray** like Spotify.

## ✨ Features

- **Authentic Solid 16-Bit Game UI**
  - **Zero transparency, zero blur, zero liquid glass** — opaque indexed palettes, hard bevel borders, drop shadows, segmented pixel bars, and tactile arcade buttons.
  - 5 switchable solid palettes: `ARCADE 16`, `FAMICOM CRT`, `PICO-8`, `GAMEBOY DMG`, `AMBER TERM`.
- **Toggleable Always-On-Top Mini HUD Widget**
  - Pure Win32 GDI overlay (no extra Chromium RAM overhead, never steals focus).
  - Drag anywhere on any monitor (position auto-saves). Shows status (`LOCK` / `AFK!` / `CHILL`), level, combo multiplier, tracked app, timer, segmented XP bar, AFK bar, and an **optional rotating motivational quote strip**.
- **Top-of-Screen Trophy Popups**
  - Xbox/Steam-style slide-down banner over any app when you unlock an achievement or level up (never steals keyboard focus).
- **Spotify-Style Background System Tray**
  - Closing the window with `X` hides it to the system tray and keeps tracking cleanly.
  - Right-click the tray icon to Open GrindOS, toggle the Mini HUD Widget, switch Work/Chill Mode, or **Quit** completely.
- **Motivational RPG Dialog Box**
  - Rotating builder/editor/gamer quotes with typewriter animation on the main screen (great on Monitor 2!) and optionally inside the Mini HUD Widget.
- **Multi-Monitor Priority (`MON 1` Locked)**
  - Tracks Premiere Pro / main monitor apps even when you click a browser, Discord, or Spotify on your secondary monitor.
  - Live **Multi-Monitor Radar** + optional ephemeral **PEEK** snapshot.
- **Customizable Inactivity Timer**
  - Default **10 seconds**, editable (`3–600s`) in **OPTIONS**. Stops active tracking and counts inactivity as **Unproductive (AFK)**.
- **Optimized Low-Overhead Engine**
  - Lightweight 2-query background HUD stats lookup, dirty-checked GDI repaints, throttled achievement checks (every 5s), and automatic UI poll pause when hidden in the tray.
- **Gamification**
  - RPG power-curve leveling (`90 × level^1.42`), combo multipliers (`1.0x`–`3.0x`), 4 daily quests, 18 achievements, reward shop with custom rewards, 7-day record chart, and CSV export.

## 🚀 Download & Run (Windows 10/11)

1. Go to the **[Releases](../../releases/latest)** page.
2. Download **`GrindOS.exe`** (standalone — no installer or Python needed).
3. Double-click **`GrindOS.exe`** when you start working.
4. Click **HUD** in the top bar anytime to toggle the floating in-game widget.
5. Hit **`X`** to keep tracking in the background tray, or **`OFF`** (or tray → Quit) to save and exit completely.

> Local data stays 100% on your PC at `%APPDATA%\GrindOS\data\grindos.db`.
> *Note: Windows SmartScreen may show an "Unknown publisher" prompt on first launch because the `.exe` is unsigned — click **More info → Run anyway**.*

## 🛠 Build From Source

```powershell
# Requires Python 3.11+ with pywebview, pillow, pyinstaller
.\build_exe.ps1
```

## License

MIT
