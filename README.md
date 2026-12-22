# 🎮 GrindOS — Solid 16-Bit Retro Productivity Tracker

A chunky, zero-blur, zero-glass Windows productivity tracker inspired by real 16-bit consoles (`SNES`, `PICO-8`, `Famicom`, `GameBoy DMG`). Locks onto your **main monitor (Monitor 1)**, catches inactivity automatically, floats an optional **in-game corner HUD widget**, pops **top-of-screen Achievement / Level-Up banners**, and keeps tracking cleanly in the **system tray** like Spotify.

## 🚀 Install & Run (Windows 10/11)

1. Go to the **[Releases](../../releases/latest)** page.
2. Download **`GrindOS-Setup-v2.2.1.exe`**.
3. Run the installer — it installs cleanly into `Program Files\GrindOS`, adds Start Menu & Desktop shortcuts, includes a proper uninstaller, and runs with **Administrator privileges** so it can track elevated/Admin apps too.
4. Click **HUD** in the top bar anytime to toggle the floating in-game widget.
5. Hit **`X`** to keep tracking in the background system tray, or **`OFF`** (or tray → Quit) to save and exit completely.

> Local data stays 100% on your PC at `%APPDATA%\GrindOS\data\grindos.db`.
> *Note: Windows SmartScreen may show an "Unknown publisher" prompt on first launch because the installer is unsigned — click **More info → Run anyway**.*

## ✨ Features

- **Full-Screen Seamless Auto-Updater** — checks GitHub releases on launch & every 30 min; one click downloads, closes, silently installs, and relaunches automatically.
- **Authentic Solid 16-Bit Game UI** — **zero transparency, zero blur, zero liquid glass**. 5 opaque console palettes: `ARCADE 16`, `FAMICOM CRT`, `PICO-8`, `GAMEBOY DMG`, `AMBER TERM`.
- **Toggleable Always-On-Top Mini HUD Widget** — pure Win32 GDI overlay (drag anywhere, auto-saves position, never steals focus, ~0 MB extra browser overhead) with an **optional rotating quote bar**.
- **Top-of-Screen Trophy Popups** — Xbox/Steam-style slide-in banner over any app on Achievement Unlocked or Level Up (click to dismiss, never steals focus).
- **Real-Life & Retro Quotes** — rotating quotes from Marcus Aurelius, Seneca, Bruce Lee, Kobe Bryant, Miyamoto Musashi, Einstein, Muhammad Ali, Churchill, Feynman, Lao Tzu, Naval, and more — on both the main screen and optionally inside the Mini HUD Widget.
- **Spotify-Style Background System Tray** — clicking `X` hides to tray and keeps tracking cleanly.
- **Multi-Monitor Priority (`MON 1` Locked)** — keeps Premiere Pro / main monitor apps tracked even when you click a browser on Monitor 2.
- **Customizable Inactivity Timer** — default **10 seconds**, editable (`3–600s`) in **OPTIONS**, counts inactivity as **Unproductive (AFK)**.
- **Gamification** — RPG power-curve leveling (`90 × level^1.42`), combo multipliers (`1.0x`–`3.0x`), 4 daily quests, 18 achievements, reward shop with custom rewards, 7-day record chart, and CSV export.

## 🛠 Build Installer From Source

```powershell
# Requires Python 3.11+ (pywebview, pillow, pyinstaller) + Inno Setup 6
.\build_installer.ps1
```

## License

MIT
