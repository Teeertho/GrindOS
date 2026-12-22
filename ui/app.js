/* ============================================================
 * GrindOS — Retro-Modern Gamified Productivity Tracker Frontend
 * ============================================================ */

const state = {
  data: null,
  activeTab: "hud",
  soundEnabled: true,
  polling: false,
  lastXpTickAt: 0,
};

// -------------------- Retro 8-Bit Web Audio SFX --------------------
const SFX = {
  ctx: null,
  ensure() {
    if (!this.ctx) {
      const AC = window.AudioContext || window.webkitAudioContext;
      if (AC) this.ctx = new AC();
    }
    if (this.ctx && this.ctx.state === "suspended") this.ctx.resume().catch(() => {});
  },
  tone(freq, dur = 0.08, type = "square", gain = 0.045, delay = 0) {
    if (!state.soundEnabled) return;
    try {
      this.ensure();
      if (!this.ctx) return;
      const t = this.ctx.currentTime + delay;
      const osc = this.ctx.createOscillator();
      const g = this.ctx.createGain();
      osc.type = type;
      osc.frequency.setValueAtTime(freq, t);
      g.gain.setValueAtTime(gain, t);
      g.gain.exponentialRampToValueAtTime(0.0001, t + dur);
      osc.connect(g);
      g.connect(this.ctx.destination);
      osc.start(t);
      osc.stop(t + dur + 0.02);
    } catch {}
  },
  click() { this.tone(660, 0.045, "square", 0.028); },
  toggleOn() {
    this.tone(440, 0.07, "square", 0.04, 0);
    this.tone(660, 0.07, "square", 0.04, 0.06);
    this.tone(880, 0.12, "triangle", 0.05, 0.12);
  },
  toggleOff() {
    this.tone(620, 0.08, "triangle", 0.04, 0);
    this.tone(420, 0.12, "triangle", 0.04, 0.07);
    this.tone(280, 0.16, "sine", 0.04, 0.15);
  },
  coin() {
    this.tone(988, 0.07, "square", 0.04, 0);
    this.tone(1319, 0.16, "square", 0.045, 0.07);
  },
  combo() {
    this.tone(523, 0.06, "square", 0.04, 0);
    this.tone(659, 0.06, "square", 0.04, 0.06);
    this.tone(784, 0.09, "square", 0.045, 0.12);
    this.tone(1046, 0.14, "square", 0.045, 0.18);
  },
  idle() {
    this.tone(310, 0.14, "sawtooth", 0.04, 0);
    this.tone(220, 0.22, "sawtooth", 0.045, 0.14);
  },
  achievement() {
    [523, 659, 784, 1047, 1319].forEach((f, i) =>
      this.tone(f, i === 4 ? 0.28 : 0.08, "square", 0.045, i * 0.075)
    );
  },
  levelUp() {
    [392, 523, 659, 784, 1047, 784, 1047].forEach((f, i) =>
      this.tone(f, i === 6 ? 0.36 : 0.075, "square", 0.05, i * 0.08)
    );
  },
};

// -------------------- Particle FX Canvas --------------------
const FX = {
  canvas: null,
  ctx: null,
  particles: [],
  floats: [],
  running: false,
  init() {
    this.canvas = document.getElementById("fx-canvas");
    this.ctx = this.canvas.getContext("2d");
    const resize = () => {
      this.canvas.width = window.innerWidth;
      this.canvas.height = window.innerHeight;
    };
    resize();
    window.addEventListener("resize", resize);
  },
  burst(x, y, count = 34, colors = ["#00f0ff", "#ffd000", "#39ff14", "#ff2a85"]) {
    for (let i = 0; i < count; i++) {
      const ang = Math.random() * Math.PI * 2;
      const spd = 2.2 + Math.random() * 6.5;
      this.particles.push({
        x, y,
        vx: Math.cos(ang) * spd,
        vy: Math.sin(ang) * spd - 2.2,
        size: 4 + Math.random() * 5,
        color: colors[i % colors.length],
        life: 1.0,
        decay: 0.014 + Math.random() * 0.014,
      });
    }
    this.start();
  },
  floatText(x, y, text, color = "#39ff14") {
    this.floats.push({ x, y, vy: -0.9, text, color, life: 1.0 });
    this.start();
  },
  start() {
    if (this.running) return;
    this.running = true;
    const loop = () => {
      const ctx = this.ctx;
      ctx.clearRect(0, 0, this.canvas.width, this.canvas.height);

      this.particles = this.particles.filter((p) => {
        p.x += p.vx;
        p.y += p.vy;
        p.vy += 0.16;
        p.life -= p.decay;
        if (p.life <= 0) return false;
        ctx.globalAlpha = p.life;
        ctx.fillStyle = p.color;
        ctx.fillRect(p.x, p.y, p.size, p.size);
        return true;
      });

      ctx.font = 'bold 12px "JetBrains Mono", monospace';
      this.floats = this.floats.filter((f) => {
        f.y += f.vy;
        f.life -= 0.022;
        if (f.life <= 0) return false;
        ctx.globalAlpha = f.life;
        ctx.fillStyle = f.color;
        ctx.fillText(f.text, f.x, f.y);
        return true;
      });
      ctx.globalAlpha = 1;

      if (this.particles.length || this.floats.length) {
        requestAnimationFrame(loop);
      } else {
        this.running = false;
      }
    };
    requestAnimationFrame(loop);
  },
};

// -------------------- Formatting Helpers --------------------
function fmtClock(sec) {
  sec = Math.max(0, Math.floor(sec || 0));
  const h = Math.floor(sec / 3600);
  const m = Math.floor((sec % 3600) / 60);
  const s = sec % 60;
  return [h, m, s].map((n) => String(n).padStart(2, "0")).join(":");
}

function fmtShort(sec) {
  sec = Math.max(0, Math.floor(sec || 0));
  if (sec < 60) return `${sec}s`;
  const h = Math.floor(sec / 3600);
  const m = Math.floor((sec % 3600) / 60);
  if (h > 0) return `${h}h ${m}m`;
  const s = sec % 60;
  return s > 0 && m < 10 ? `${m}m ${s}s` : `${m}m`;
}

function fmtMMSS(sec) {
  sec = Math.max(0, Math.floor(sec || 0));
  const m = Math.floor(sec / 60);
  const s = sec % 60;
  return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}

function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function appGlyph(appName, processName) {
  const s = `${appName} ${processName}`.toLowerCase();
  if (s.includes("premiere") || s.includes("resolve") || s.includes("capcut")) return "🎬";
  if (s.includes("after effects") || s.includes("afterfx")) return "✨";
  if (s.includes("photoshop") || s.includes("affinity") || s.includes("illustrator")) return "🎨";
  if (s.includes("code") || s.includes("cursor") || s.includes("pycharm") || s.includes("intellij")) return "⌨";
  if (s.includes("terminal") || s.includes("powershell") || s.includes("cmd")) return "❯_";
  if (s.includes("chrome") || s.includes("edge") || s.includes("brave") || s.includes("firefox") || s.includes("arc")) return "🌐";
  if (s.includes("figma")) return "◈";
  if (s.includes("discord")) return "💬";
  if (s.includes("spotify")) return "♪";
  if (s.includes("notion") || s.includes("obsidian")) return "▤";
  if (s.includes("blender")) return "▲";
  if (s.includes("youtube")) return "▶";
  if (s.includes("explorer")) return "📁";
  return "◆";
}

// -------------------- Toasts --------------------
function showToast({ kicker, title, desc, kind = "info", duration = 4200 }) {
  const wrap = document.getElementById("toast-stack");
  const el = document.createElement("div");
  el.className = `toast ${kind}`;
  el.innerHTML = `
    <div class="toast-kicker pixel-font">${esc(kicker)}</div>
    <div class="toast-title">${esc(title)}</div>
    ${desc ? `<div class="toast-desc">${esc(desc)}</div>` : ""}
  `;
  wrap.appendChild(el);
  setTimeout(() => {
    el.classList.add("out");
    setTimeout(() => el.remove(), 260);
  }, duration);
}

function triggerLevelUp(level, rank) {
  SFX.levelUp();
  FX.burst(window.innerWidth * 0.5, window.innerHeight * 0.42, 70, ["#ffd000", "#00f0ff", "#39ff14", "#ff2a85"]);
  const ov = document.getElementById("levelup-overlay");
  document.getElementById("lvlup-num").textContent = `LVL ${level}`;
  document.getElementById("lvlup-rank").textContent = rank || "LEVEL UP!";
  ov.classList.remove("hidden");
  setTimeout(() => ov.classList.add("hidden"), 2200);
}

// -------------------- Backend API helper --------------------
async function callApi(method, ...args) {
  if (!window.pywebview || !window.pywebview.api) return null;
  return await window.pywebview.api[method](...args);
}

// -------------------- Rendering --------------------
function renderAll(d) {
  if (!d) return;
  state.data = d;
  const { settings, profile, today, live } = d;

  // Apply theme & CRT scanlines
  document.documentElement.setAttribute("data-theme", settings.active_theme || "arcade_neon");
  state.soundEnabled = Boolean(settings.sound_enabled);
  document.getElementById("sound-icon").textContent = state.soundEnabled ? "🔊" : "🔇";
  document.getElementById("scanlines").classList.toggle("off", !settings.scanlines_enabled);

  // Process events
  if (Array.isArray(d.events)) {
    for (const ev of d.events) {
      if (ev.type === "idle_triggered") {
        SFX.idle();
        if (settings.notifications_enabled) {
          showToast({
            kicker: "IDLE DETECTED",
            title: `Inactive > ${ev.idle_limit}s — Timer Paused`,
            desc: ev.lost_streak_sec >= 20 ? `Combo broken (${fmtShort(ev.lost_streak_sec)} streak). Counting as AFK.` : "Counting inactivity as unproductive.",
            kind: "idle",
          });
        }
      } else if (ev.type === "combo_up") {
        SFX.combo();
        FX.burst(window.innerWidth * 0.65, 65, 22, ["#ffd000", "#39ff14", "#00f0ff"]);
        if (settings.notifications_enabled) {
          showToast({
            kicker: "COMBO UP",
            title: `${ev.multiplier}x Multiplier · ${ev.label}`,
            desc: "Keep going without going idle!",
            kind: "combo",
          });
        }
      } else if (ev.type === "achievement" && ev.achievement) {
        const a = ev.achievement;
        SFX.achievement();
        FX.burst(window.innerWidth * 0.5, 160, 52, ["#ffd000", "#ff2a85", "#00f0ff", "#39ff14"]);
        showToast({
          kicker: `ACHIEVEMENT · ${a.rarity.toUpperCase()}`,
          title: a.name,
          desc: `${a.desc} (+${a.xp} XP · +${a.coins} ◆)`,
          kind: "achievement",
          duration: 5200,
        });
      } else if (ev.type === "level_up") {
        triggerLevelUp(ev.level, profile.rank);
      }
    }
  }

  // Top HUD bar
  document.getElementById("hud-level").textContent = `LVL ${profile.level}`;
  document.getElementById("hud-rank").textContent = profile.rank;
  document.getElementById("hud-xp-text").textContent = `${profile.current_xp} / ${profile.needed_xp} XP`;
  document.getElementById("hud-xp-bar").style.width = `${Math.min(100, profile.progress * 100)}%`;
  document.getElementById("hud-coins").textContent = profile.coins;
  document.getElementById("shop-coins").textContent = profile.coins;
  document.getElementById("hud-streak").textContent = `${profile.current_streak_days}d`;

  const combo = (live && live.combo) || { multiplier: 1.0, label: "WARMING UP", progress: 0 };
  document.getElementById("hud-combo-mult").textContent = `${combo.multiplier.toFixed(combo.multiplier % 1 ? 2 : 1)}x`;
  document.getElementById("hud-combo-pill").classList.toggle("hot", combo.multiplier >= 1.5);

  // Mode toggle
  const workMode = live ? Boolean(live.work_mode) : true;
  const modeBtn = document.getElementById("btn-mode-toggle");
  modeBtn.classList.toggle("mode-work", workMode);
  modeBtn.classList.toggle("mode-chill", !workMode);
  document.getElementById("power-label").textContent = workMode ? "TRACKING" : "CHILL MODE";

  const led = document.getElementById("status-led");
  led.className = "brand-dot" + (!workMode ? " chill" : live && live.is_idle ? " idle" : "");

  // Nav quest badge
  const readyQuests = (d.quests || []).filter((q) => q.completed && !q.claimed).length;
  const qBadge = document.getElementById("quest-badge");
  qBadge.textContent = readyQuests;
  qBadge.classList.toggle("hidden", readyQuests === 0);

  // Monitor chip
  const monMode = settings.monitor_mode === "primary_only";
  const targetLbl = (live && live.target_monitor && live.target_monitor.label) || "MON 1";
  document.getElementById("nav-mon-chip").textContent = monMode ? `${targetLbl} LOCKED` : "ALL MONITORS";

  renderHudTab(d);
  if (state.activeTab === "apps") renderAppsTab(d);
  if (state.activeTab === "quests") renderQuestsTab(d);
  if (state.activeTab === "shop") renderShopTab(d);
  if (state.activeTab === "history") renderHistoryTab(d);
  syncConfigForm(d);
}

function renderHudTab(d) {
  const { today, live, settings } = d;
  const workMode = live ? Boolean(live.work_mode) : true;
  const isIdle = Boolean(live && live.is_idle);
  const tracked = (live && live.tracked) || {};
  const combo = (live && live.combo) || { multiplier: 1.0, label: "WARMING UP", progress: 0 };

  // Floating +XP feedback inside companion card occasionally
  if (live && live.xp_tick > 0 && Date.now() - state.lastXpTickAt > 2600 && state.activeTab === "hud") {
    state.lastXpTickAt = Date.now();
    const card = document.getElementById("companion-card");
    const r = card.getBoundingClientRect();
    FX.floatText(r.left + 115 + Math.random() * 25, r.top + 48, `+${live.xp_tick.toFixed(1)} XP`, combo.multiplier >= 1.5 ? "#ffd000" : "#39ff14");
  }

  // Companion mood & dialogue
  const compCard = document.getElementById("companion-card");
  const badge = document.getElementById("hero-state-badge");
  const dlg = document.getElementById("pet-dialogue");
  let mood = "active";
  if (!workMode) {
    mood = "chill";
    badge.textContent = "☕ CHILL MODE · PAUSED";
    badge.className = "state-badge chill mono";
    dlg.textContent = "Timer off. Enjoy your break — zero AFK penalty!";
  } else if (isIdle) {
    mood = "idle";
    badge.textContent = `⚠ IDLE > ${settings.idle_threshold_sec}s · AFK`;
    badge.className = "state-badge idle mono";
    dlg.textContent = "Hey! Move your mouse or press a key to resume XP!";
  } else if (tracked.category === "unproductive") {
    mood = "unprod";
    badge.textContent = "● DISTRACTION DETECTED";
    badge.className = "state-badge unprod mono";
    dlg.textContent = `Caught on ${tracked.app_name}. Lock back in!`;
  } else if (combo.multiplier >= 1.5) {
    mood = "combo";
    badge.textContent = `⚡ ${combo.label} · ${combo.multiplier}x`;
    badge.className = "state-badge mono";
    dlg.textContent = "UNSTOPPABLE! XP multiplier is cooking right now!";
  } else {
    mood = "active";
    badge.textContent = "● TRACKING ACTIVE";
    badge.className = "state-badge mono";
    dlg.textContent = tracked.app_name ? `Tracking ${tracked.app_name} on ${tracked.monitor_label || "MON 1"}.` : "Locked onto Monitor 1. Let's cook!";
  }
  compCard.setAttribute("data-state", mood);

  document.getElementById("hero-productive-clock").textContent = fmtClock(today.productive_sec);

  // Tracked Main Task Card
  document.getElementById("tracked-mon-label").textContent = tracked.monitor_label || "MON 1";
  document.getElementById("tracked-glyph").textContent = appGlyph(tracked.app_name || "", tracked.process_name || "");
  document.getElementById("tracked-app-name").textContent = !workMode ? "Chill Mode (Paused)" : isIdle ? "Idle / AFK" : (tracked.app_name || "Desktop / Empty");
  document.getElementById("tracked-window-title").textContent = !workMode
    ? "Click TRACKING in top right when you're ready to work."
    : isIdle
      ? `No mouse/keyboard input for ${live.idle_seconds}s`
      : (tracked.title || "");

  const catChip = document.getElementById("tracked-cat-chip");
  const effCat = !workMode ? "neutral" : isIdle ? "unproductive" : (tracked.category || "neutral");
  catChip.className = `cat-chip mono cat-${effCat}`;
  catChip.textContent = !workMode ? "PAUSED" : isIdle ? "UNPROD · AFK" : effCat.toUpperCase();

  // Secondary monitor status
  const sec = live && live.secondary;
  const secText = document.getElementById("secondary-app-text");
  const secTag = document.getElementById("secondary-ignored-tag");
  if (sec) {
    secText.textContent = `${sec.app_name}${sec.is_foreground ? " (focused)" : ""}`;
    secTag.classList.toggle("hidden", settings.monitor_mode !== "primary_only");
  } else {
    secText.textContent = "No secondary monitor window";
    secTag.classList.add("hidden");
  }

  // Combo bar
  document.getElementById("combo-label").textContent = `COMBO · ${combo.label} (${fmtShort(combo.streak_sec || 0)})`;
  document.getElementById("combo-mult-text").textContent = `${combo.multiplier}x XP`;
  document.getElementById("combo-bar").style.width = `${Math.round((combo.progress || 0) * 100)}%`;

  // Idle danger meter
  const idleLimit = settings.idle_threshold_sec || 10;
  const idleSec = live ? Number(live.idle_seconds || 0) : 0;
  const idlePct = workMode ? Math.min(100, (idleSec / Math.max(1, idleLimit)) * 100) : 0;
  const idleBlock = document.getElementById("idle-block");
  const idleFill = document.getElementById("idle-bar");
  const idleStatus = document.getElementById("idle-status-text");
  idleBlock.classList.toggle("warn", workMode && !isIdle && idlePct >= 55);
  idleBlock.classList.toggle("danger", workMode && isIdle);
  idleFill.className = "bar-fill idle-fill" + (isIdle ? " danger" : idlePct >= 55 ? " warn" : "");
  idleFill.style.width = `${idlePct}%`;
  idleStatus.textContent = !workMode ? "IDLE SENSOR · STANDBY" : isIdle ? "IDLE SENSOR · TRIGGERED (AFK)" : "IDLE SENSOR · ACTIVE";
  document.getElementById("idle-limit-badge").textContent = `${idleLimit}s`;
  document.getElementById("idle-elapsed-text").textContent = `${idleSec.toFixed(1)}s inactive`;
  document.getElementById("idle-today-text").textContent = `AFK today: ${fmtMMSS(today.idle_sec)}`;

  // KPI strip
  document.getElementById("kpi-focus-score").textContent = `${today.focus_score}%`;
  document.getElementById("kpi-focus-bar").style.width = `${today.focus_score}%`;
  document.getElementById("kpi-unprod").textContent = fmtMMSS(today.unproductive_total_sec);
  document.getElementById("kpi-unprod-sub").textContent = `${fmtShort(today.idle_sec)} idle · ${fmtShort(today.unproductive_sec)} distracting`;
  const goalPct = Math.min(100, Math.round((today.productive_sec / Math.max(1, today.goal_sec)) * 100));
  document.getElementById("kpi-goal").textContent = `${goalPct}%`;
  document.getElementById("kpi-goal-sub").textContent = `${Math.floor(today.productive_sec / 60)}m / ${Math.round(today.goal_sec / 60)}m target`;
  document.getElementById("kpi-xp").textContent = `+${Math.round(today.xp_earned)}`;
  document.getElementById("kpi-coins-sub").textContent = `+${Math.round(today.coins_earned)} coins earned`;

  // Radar
  document.getElementById("radar-mode-tag").textContent = settings.monitor_mode === "primary_only" ? "MON 1 PRIORITY" : "ALL MONITORS";
  renderRadar(live);

  // Top Apps today
  const topWrap = document.getElementById("hud-top-apps");
  const topApps = (d.apps || []).slice(0, 5);
  if (!topApps.length) {
    topWrap.innerHTML = `<div class="empty-state mono">Start working on Monitor 1 — your apps &amp; browser sites will appear live!</div>`;
  } else {
    topWrap.innerHTML = topApps
      .map((a) => {
        const fillCls = a.category === "productive" ? "app-bar-fill-prod" : a.category === "unproductive" ? "app-bar-fill-unprod" : "app-bar-fill-neut";
        return `
          <div class="app-bar-item">
            <div class="app-bar-top">
              <span class="app-bar-name"><span class="cat-dot ${a.category}"></span>${esc(a.app_name)}</span>
              <span class="app-bar-time mono">${fmtShort(a.seconds)} (${a.pct}%)</span>
            </div>
            <div class="bar-track mini-track">
              <div class="bar-fill ${fillCls}" style="width: ${Math.max(2, a.pct)}%"></div>
            </div>
          </div>
        `;
      })
      .join("");
  }
}

function renderRadar(live) {
  const wrap = document.getElementById("radar-wrap");
  if (!live || !live.monitors || !live.monitors.length) return;
  const mons = live.monitors;
  const targetDev = live.target_monitor ? live.target_monitor.device : mons[0].device;
  const wins = live.radar_windows || [];

  // Compute virtual desktop bounding box across ALL monitors (handles negative coords like -1920..0!)
  const minX = Math.min(...mons.map((m) => m.left));
  const minY = Math.min(...mons.map((m) => m.top));
  const maxX = Math.max(...mons.map((m) => m.right));
  const maxY = Math.max(...mons.map((m) => m.bottom));
  const totalW = Math.max(1, maxX - minX);
  const totalH = Math.max(1, maxY - minY);

  const cw = wrap.clientWidth || 500;
  const ch = wrap.clientHeight || 205;
  const pad = 16;
  const scale = Math.min((cw - pad * 2) / totalW, (ch - pad * 2) / totalH);
  const offX = (cw - totalW * scale) / 2;
  const offY = (ch - totalH * scale) / 2;

  let html = "";
  for (const m of mons) {
    const isTarget = m.device === targetDev;
    const x = offX + (m.left - minX) * scale;
    const y = offY + (m.top - minY) * scale;
    const w = m.width * scale;
    const h = m.height * scale;

    const monWins = wins.filter((wn) => wn.monitor_device === m.device && !wn.is_self).reverse();
    const winsHtml = monWins
      .map((wn) => {
        const wl = Math.max(0, (Math.max(wn.left, m.left) - m.left) * scale);
        const wt = Math.max(0, (Math.max(wn.top, m.top) - m.top) * scale);
        const wr = Math.min(w, (Math.min(wn.right, m.right) - m.left) * scale);
        const wb = Math.min(h, (Math.min(wn.bottom, m.bottom) - m.top) * scale);
        const ww = Math.max(10, wr - wl);
        const wh = Math.max(10, wb - wt);
        const cls = wn.is_tracked ? "tracked" : wn.is_ignored ? "ignored" : "";
        return `<div class="radar-win ${cls}" style="left:${wl}px;top:${wt}px;width:${ww}px;height:${wh}px" title="${esc(wn.display_name)}">
          <span class="radar-win-lbl mono">${esc(wn.app_name)}</span>
        </div>`;
      })
      .join("");

    html += `
      <div class="radar-monitor ${isTarget ? "primary" : "secondary"}" style="left:${x}px;top:${y}px;width:${w}px;height:${h}px">
        <span class="radar-mon-label mono">${m.label} ${isTarget ? "· LOCKED" : "· IGNORED"}</span>
        ${winsHtml}
      </div>
    `;
  }
  wrap.innerHTML = html;
}

function renderAppsTab(d) {
  // Timeline Ribbon
  const ribbon = document.getElementById("timeline-ribbon");
  const blocks = d.timeline || [];
  if (!blocks.length) {
    ribbon.innerHTML = `<div style="padding:5px 10px;font-size:10px;color:var(--muted)" class="mono">Timeline will paint live as you work.</div>`;
  } else {
    const totalDur = blocks.reduce((acc, b) => acc + Math.max(1, b.end_ts - b.start_ts), 0);
    ribbon.innerHTML = blocks
      .map((b) => {
        const dur = Math.max(1, b.end_ts - b.start_ts);
        const pct = (dur / totalDur) * 100;
        const cls = b.state === "idle" ? "idle" : b.state === "chill" ? "chill" : b.category;
        return `<div class="tl-seg ${cls}" style="flex:${Math.max(0.5, pct)}" title="${esc(b.app_name)} (${fmtShort(dur)})"></div>`;
      })
      .join("");
  }

  // Filter apps
  const query = (document.getElementById("apps-search").value || "").toLowerCase();
  const filt = document.getElementById("apps-filter").value;
  const rows = (d.apps || []).filter((a) => {
    if (filt !== "all" && a.category !== filt) return false;
    if (query && !`${a.app_name} ${a.process_name} ${a.site_label}`.toLowerCase().includes(query)) return false;
    return true;
  });

  const wrap = document.getElementById("apps-full-list");
  if (!rows.length) {
    wrap.innerHTML = `<div class="empty-state mono">No matching apps logged today.</div>`;
    return;
  }

  wrap.innerHTML = rows
    .map((a) => {
      const isIdle = a.app_key === "__idle__";
      return `
        <div class="app-row">
          <div>
            <div class="app-row-name">${esc(appGlyph(a.app_name, a.process_name))} ${esc(a.app_name)}</div>
            <div class="app-row-proc mono">${esc(isIdle ? "Inactivity > threshold" : a.process_name || "System")}</div>
          </div>
          <div class="mono muted" style="font-size:11px">${esc(a.monitor_label)}</div>
          <div class="bar-track mini-track"><div class="bar-fill ${a.category === "productive" ? "app-bar-fill-prod" : a.category === "unproductive" ? "app-bar-fill-unprod" : "app-bar-fill-neut"}" style="width:${Math.max(2, a.pct)}%"></div></div>
          <div class="mono" style="font-size:12px;text-align:right">${fmtShort(a.seconds)}</div>
          <div class="cat-switcher">
            ${isIdle
              ? `<span class="cat-chip cat-unproductive mono">AUTO AFK</span>`
              : ["productive", "neutral", "unproductive"]
                  .map(
                    (c) => `<button class="cat-btn ${c} ${a.category === c ? "active" : ""}" data-key="${esc(a.app_key)}" data-proc="${esc(a.process_name)}" data-site="${esc(a.site_label)}" data-name="${esc(a.app_name)}" data-cat="${c}">${c === "productive" ? "PROD" : c === "neutral" ? "NEUT" : "UNPR"}</button>`
                  )
                  .join("")}
          </div>
        </div>
      `;
    })
    .join("");
}

function renderQuestsTab(d) {
  const qWrap = document.getElementById("quests-grid");
  qWrap.innerHTML = (d.quests || [])
    .map(
      (q) => `
      <div class="quest-card ${q.completed && !q.claimed ? "ready" : ""} ${q.claimed ? "claimed" : ""}">
        <div class="quest-top">
          <div>
            <div class="quest-title">${esc(q.title)}</div>
            <div class="quest-desc">${esc(q.desc)}</div>
          </div>
          <div class="quest-reward mono">+${q.xp} XP · +${q.coins} ◆</div>
        </div>
        <div class="bar-track"><div class="bar-fill xp-fill" style="width:${q.pct}%"></div></div>
        <div class="quest-foot">
          <span class="mono muted" style="font-size:11px">${q.pct}% complete</span>
          ${
            q.claimed
              ? `<span class="mono lime" style="font-size:11px;font-weight:700">✓ CLAIMED</span>`
              : `<button class="btn-primary mono btn-claim-quest" data-qid="${q.quest_id}" ${q.completed ? "" : "disabled"}>${q.completed ? "CLAIM REWARD" : "IN PROGRESS"}</button>`
          }
        </div>
      </div>`
    )
    .join("");

  const achs = d.achievements || [];
  const unlockedCount = achs.filter((a) => a.unlocked).length;
  document.getElementById("ach-counter").textContent = `${unlockedCount} / ${achs.length} UNLOCKED`;

  document.getElementById("achievements-grid").innerHTML = achs
    .map(
      (a) => `
      <div class="ach-card ${a.unlocked ? "unlocked" : "locked"} ${a.rarity}">
        <div class="ach-top">
          <span class="ach-name pixel-font">${a.unlocked ? "★ " : "◈ "}${esc(a.name)}</span>
          <span class="rarity-tag ${a.rarity} mono">${a.rarity}</span>
        </div>
        <div class="ach-desc">${esc(a.desc)}</div>
        <div class="bar-track mini-track"><div class="bar-fill ${a.unlocked ? "app-bar-fill-prod" : "accent-fill"}" style="width:${a.pct}%"></div></div>
        <div class="ach-meta mono">
          <span>+${a.xp} XP · +${a.coins} ◆</span>
          <span>${a.unlocked ? "UNLOCKED" : `${Math.round(a.pct)}%`}</span>
        </div>
      </div>`
    )
    .join("");
}

function renderShopTab(d) {
  const coins = d.profile.coins || 0;
  document.getElementById("rewards-grid").innerHTML = (d.rewards || [])
    .map(
      (r) => `
      <div class="reward-card">
        <div class="reward-name">${esc(r.name)}</div>
        <div class="reward-desc">${esc(r.description)}</div>
        <div class="reward-foot">
          <span class="reward-cost mono">◆ ${r.cost}</span>
          <div style="display:flex;gap:6px">
            ${!r.builtin ? `<button class="chip-btn btn-del-reward" data-rid="${esc(r.id)}" title="Delete">✕</button>` : ""}
            <button class="btn-primary mono btn-redeem" data-rid="${esc(r.id)}" ${coins < r.cost ? "disabled" : ""}>REDEEM</button>
          </div>
        </div>
      </div>`
    )
    .join("");

  const unlocked = d.profile.unlocked_themes || [];
  const active = d.settings.active_theme;
  document.getElementById("themes-grid").innerHTML = (d.themes || [])
    .map((t) => {
      const isOwned = unlocked.includes(t.id);
      const isActive = active === t.id;
      return `
        <div class="theme-card ${isActive ? "active" : ""}" data-tid="${t.id}">
          <div class="theme-swatches">${t.preview.map((c) => `<span style="background:${c}"></span>`).join("")}</div>
          <div class="theme-name mono">${esc(t.name)}</div>
          <div class="theme-btn-lbl mono">${isActive ? "✓ EQUIPPED" : isOwned ? "EQUIP" : `UNLOCK · ${t.cost} ◆`}</div>
        </div>`;
    })
    .join("");

  const reds = d.redemptions || [];
  document.getElementById("redemptions-list").innerHTML = reds.length
    ? reds.map((r) => `<div class="redemption-row"><span>${esc(r.reward_name)}</span><span class="gold">-◆${r.cost}</span><span class="muted">${esc(r.redeemed_at.replace("T", " ").slice(0, 16))}</span></div>`).join("")
    : `<div class="muted">No rewards redeemed yet. Earn coins by focusing!</div>`;
}

function renderHistoryTab(d) {
  const hist = d.history || [];
  const maxTotal = Math.max(60, ...hist.map((x) => x.productive_sec + x.neutral_sec + x.unproductive_sec + x.idle_sec));
  document.getElementById("chart-7d").innerHTML = hist
    .map((day) => {
      const tot = day.productive_sec + day.neutral_sec + day.unproductive_sec + day.idle_sec;
      const pct = (v) => `${(v / maxTotal) * 100}%`;
      return `
        <div class="chart-col" title="${day.date}: ${fmtShort(day.productive_sec)} prod / ${fmtShort(day.idle_sec)} idle">
          <div class="chart-val mono">${fmtShort(tot)}</div>
          <div class="chart-stack">
            <div class="stack-seg idle" style="height:${pct(day.idle_sec)}"></div>
            <div class="stack-seg unprod" style="height:${pct(day.unproductive_sec)}"></div>
            <div class="stack-seg neut" style="height:${pct(day.neutral_sec)}"></div>
            <div class="stack-seg prod" style="height:${pct(day.productive_sec)}"></div>
          </div>
          <div class="chart-day mono">${day.label}</div>
        </div>`;
    })
    .join("");

  const p = d.profile;
  document.getElementById("lifetime-stats").innerHTML = `
    <div class="life-box"><div class="life-lbl">TOTAL FOCUS</div><div class="life-val">${fmtShort(p.total_productive_sec)}</div></div>
    <div class="life-box"><div class="life-lbl">TOTAL AFK</div><div class="life-val danger">${fmtShort(p.total_idle_sec)}</div></div>
    <div class="life-box"><div class="life-lbl">BEST COMBO</div><div class="life-val gold">${fmtShort(p.best_focus_streak_sec)}</div></div>
    <div class="life-box"><div class="life-lbl">BEST STREAK</div><div class="life-val lime">${p.best_streak_days}d</div></div>
    <div class="life-box"><div class="life-lbl">TOTAL XP</div><div class="life-val">${Math.round(p.total_xp)}</div></div>
    <div class="life-box"><div class="life-lbl">SESSIONS</div><div class="life-val">${p.sessions_completed}</div></div>
  `;

  const sessions = d.sessions || [];
  document.getElementById("sessions-list").innerHTML = sessions.length
    ? sessions
        .map(
          (s) => `<div class="session-row">
            <span>${esc((s.ended_at || "").replace("T", " ").slice(5, 16))}</span>
            <span class="lime">${fmtShort(s.productive_sec)}</span>
            <span class="danger">${fmtShort(s.idle_sec)} AFK</span>
            <span class="gold">+${Math.round(s.xp_earned)} XP</span>
          </div>`
        )
        .join("")
    : `<div class="empty-state mono">Complete a work session (toggle Chill Mode) to log it here!</div>`;
}

let configInitialized = false;
function syncConfigForm(d) {
  const s = d.settings;
  const idleVal = Number(s.idle_threshold_sec || 10);
  document.getElementById("cfg-idle-readout").textContent = `${idleVal} sec`;

  document.querySelectorAll(".preset-btn").forEach((b) => {
    b.classList.toggle("active", Number(b.dataset.sec) === idleVal);
  });

  // Update monitor dropdown options cleanly
  const monSel = document.getElementById("cfg-primary-monitor");
  const mons = (d.live && d.live.monitors) || [];
  if (mons.length && monSel.options.length !== mons.length + 1) {
    monSel.innerHTML =
      `<option value="">Auto-detect Windows Primary Monitor</option>` +
      mons.map((m) => `<option value="${esc(m.device)}">${m.label} (${m.width}×${m.height})${m.is_primary ? " — Primary" : ""}</option>`).join("");
  }

  if (configInitialized) return;
  configInitialized = true;
  document.getElementById("cfg-idle-slider").value = Math.min(300, idleVal);
  document.getElementById("cfg-idle-input").value = idleVal;
  document.getElementById("cfg-retro-idle").checked = Boolean(s.retroactive_idle);
  document.getElementById("cfg-monitor-mode").value = s.monitor_mode || "primary_only";
  monSel.value = s.primary_monitor_device || "";
  document.getElementById("cfg-ignore-self").checked = !s.track_self;
  document.getElementById("cfg-goal-slider").value = s.daily_goal_minutes || 180;
  document.getElementById("cfg-goal-input").value = s.daily_goal_minutes || 180;
  document.getElementById("cfg-sound").checked = Boolean(s.sound_enabled);
  document.getElementById("cfg-scanlines").checked = Boolean(s.scanlines_enabled);
  document.getElementById("cfg-start-work").checked = Boolean(s.start_in_work_mode);
  document.getElementById("cfg-notifs").checked = Boolean(s.notifications_enabled);
}

// -------------------- Settings Updates --------------------
async function saveSetting(patch, toastText) {
  const res = await callApi("update_settings", patch);
  if (res && res.ok && state.data) {
    state.data.settings = res.settings;
    syncConfigForm(state.data);
    if (toastText) showToast({ kicker: "CONFIG SAVED", title: toastText, duration: 2000 });
  }
}

// -------------------- Tab Switching --------------------
function switchTab(tab) {
  state.activeTab = tab;
  SFX.click();
  document.querySelectorAll(".nav-tab").forEach((t) => t.classList.toggle("active", t.dataset.tab === tab));
  document.querySelectorAll(".tab-panel").forEach((p) => p.classList.toggle("active", p.id === `tab-${tab}`));
  if (state.data) renderAll(state.data);
}

// -------------------- Poll Loop --------------------
async function poll() {
  if (state.polling) return;
  state.polling = true;
  try {
    const data = await callApi("get_state");
    if (data) renderAll(data);
  } catch (e) {
    console.error("Poll error:", e);
  } finally {
    state.polling = false;
  }
}

// -------------------- Event Binding --------------------
function bindEvents() {
  document.querySelectorAll(".nav-tab").forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.dataset.tab));
  });

  document.querySelectorAll("[data-nav-jump]").forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.dataset.navJump));
  });

  document.getElementById("btn-jump-idle-cfg").addEventListener("click", () => {
    switchTab("config");
    document.getElementById("idle-config-card").scrollIntoView({ behavior: "smooth", block: "center" });
  });

  document.getElementById("btn-sound").addEventListener("click", async () => {
    const next = !state.soundEnabled;
    state.soundEnabled = next;
    if (next) SFX.click();
    await saveSetting({ sound_enabled: next });
    document.getElementById("cfg-sound").checked = next;
    document.getElementById("sound-icon").textContent = next ? "🔊" : "🔇";
  });

  // Work / Chill Mode toggle
  document.getElementById("btn-mode-toggle").addEventListener("click", async () => {
    const res = await callApi("toggle_work_mode", null);
    if (!res) return;
    if (res.work_mode) {
      SFX.toggleOn();
      showToast({ kicker: "WORK MODE", title: "Tracking Started!", desc: "Monitor 1 locked & ready for XP." });
    } else {
      SFX.toggleOff();
      if (res.summary && res.summary.productive_sec + res.summary.idle_sec >= 5) {
        openSummaryModal(res.summary);
      } else {
        showToast({ kicker: "CHILL MODE", title: "Tracking Paused", desc: "Zero idle penalty while chilling." });
      }
    }
    poll();
  });

  // Summary modal buttons
  const closeModal = () => document.getElementById("summary-modal").classList.add("hidden");
  document.getElementById("sum-btn-chill").addEventListener("click", () => { SFX.click(); closeModal(); });
  document.getElementById("sum-btn-resume").addEventListener("click", async () => {
    SFX.toggleOn();
    closeModal();
    await callApi("toggle_work_mode", true);
    poll();
  });
  document.getElementById("sum-btn-quit").addEventListener("click", () => callApi("quit_app"));

  // Quit buttons
  document.getElementById("btn-quit").addEventListener("click", () => callApi("quit_app"));
  document.getElementById("btn-quit-cfg").addEventListener("click", () => callApi("quit_app"));

  // Monitor 1 peek
  document.getElementById("btn-peek-mon1").addEventListener("click", async () => {
    SFX.click();
    const res = await callApi("peek_monitor");
    if (res && res.ok && res.image) {
      document.getElementById("peek-img").src = res.image;
      document.getElementById("peek-drawer").classList.remove("hidden");
    } else {
      showToast({ kicker: "PEEK UNAVAILABLE", title: "Could not capture Monitor 1", kind: "idle" });
    }
  });
  document.getElementById("btn-close-peek").addEventListener("click", () => {
    document.getElementById("peek-drawer").classList.add("hidden");
  });

  // Apps search / filter + category switching
  document.getElementById("apps-search").addEventListener("input", () => state.data && renderAppsTab(state.data));
  document.getElementById("apps-filter").addEventListener("change", () => state.data && renderAppsTab(state.data));
  document.getElementById("apps-full-list").addEventListener("click", async (e) => {
    const btn = e.target.closest(".cat-btn");
    if (!btn) return;
    SFX.click();
    await callApi("set_app_category", btn.dataset.key, btn.dataset.proc, btn.dataset.site, btn.dataset.name, btn.dataset.cat);
    poll();
  });

  // Quest claims
  document.getElementById("quests-grid").addEventListener("click", async (e) => {
    const btn = e.target.closest(".btn-claim-quest");
    if (!btn || btn.disabled) return;
    const res = await callApi("claim_quest", btn.dataset.qid);
    if (res && res.ok) {
      SFX.coin();
      const r = btn.getBoundingClientRect();
      FX.burst(r.left + r.width / 2, r.top, 28, ["#ffd000", "#39ff14", "#00f0ff"]);
      showToast({ kicker: "QUEST CLAIMED", title: `+${res.xp} XP · +${res.coins} Coins!`, kind: "achievement" });
      poll();
    }
  });

  // Shop rewards
  document.getElementById("rewards-grid").addEventListener("click", async (e) => {
    const del = e.target.closest(".btn-del-reward");
    if (del) {
      await callApi("delete_custom_reward", del.dataset.rid);
      poll();
      return;
    }
    const btn = e.target.closest(".btn-redeem");
    if (!btn || btn.disabled) return;
    const res = await callApi("redeem_reward", btn.dataset.rid);
    if (res && res.ok) {
      SFX.coin();
      const r = btn.getBoundingClientRect();
      FX.burst(r.left + r.width / 2, r.top, 28, ["#ffd000", "#ff2a85", "#00f0ff"]);
      showToast({ kicker: "REWARD REDEEMED", title: res.name, desc: `Spent ${res.cost} coins — enjoy it!`, kind: "combo" });
      poll();
    } else if (res) {
      showToast({ kicker: "NOT ENOUGH COINS", title: res.error, kind: "idle" });
    }
  });

  document.getElementById("custom-reward-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const name = document.getElementById("rw-name").value;
    const desc = document.getElementById("rw-desc").value;
    const cost = Number(document.getElementById("rw-cost").value || 50);
    const res = await callApi("add_custom_reward", name, desc, cost, "gift");
    if (res && res.ok) {
      SFX.click();
      e.target.reset();
      document.getElementById("rw-cost").value = 50;
      showToast({ kicker: "ADDED", title: `${name} added to Shop!` });
      poll();
    }
  });

  // Themes
  document.getElementById("themes-grid").addEventListener("click", async (e) => {
    const card = e.target.closest(".theme-card");
    if (!card) return;
    const res = await callApi("select_theme", card.dataset.tid);
    if (res && res.ok) {
      SFX.coin();
      document.documentElement.setAttribute("data-theme", res.theme_id);
      FX.burst(window.innerWidth * 0.5, window.innerHeight * 0.45, 24);
      poll();
    } else if (res) {
      SFX.idle();
      showToast({ kicker: "LOCKED THEME", title: res.error, kind: "idle" });
    }
  });

  // Export CSV
  document.getElementById("btn-export-csv").addEventListener("click", async () => {
    const res = await callApi("export_csv");
    if (res && res.ok) {
      SFX.coin();
      showToast({ kicker: "CSV EXPORTED", title: "Saved usage log!", desc: res.path });
    }
  });

  // Config: Inactivity Timer (presets + slider + numeric input)
  const applyIdleLimit = async (val) => {
    const v = Math.max(3, Math.min(600, Math.round(Number(val) || 10)));
    document.getElementById("cfg-idle-slider").value = Math.min(300, v);
    document.getElementById("cfg-idle-input").value = v;
    document.getElementById("cfg-idle-readout").textContent = `${v} sec`;
    await saveSetting({ idle_threshold_sec: v }, `Idle timeout set to ${v}s`);
  };

  document.getElementById("idle-presets").addEventListener("click", (e) => {
    const btn = e.target.closest(".preset-btn");
    if (!btn) return;
    SFX.click();
    applyIdleLimit(btn.dataset.sec);
  });
  document.getElementById("cfg-idle-slider").addEventListener("input", (e) => {
    const v = Number(e.target.value);
    document.getElementById("cfg-idle-input").value = v;
    document.getElementById("cfg-idle-readout").textContent = `${v} sec`;
  });
  document.getElementById("cfg-idle-slider").addEventListener("change", (e) => applyIdleLimit(e.target.value));
  document.getElementById("cfg-idle-input").addEventListener("change", (e) => applyIdleLimit(e.target.value));

  document.getElementById("cfg-retro-idle").addEventListener("change", (e) => saveSetting({ retroactive_idle: e.target.checked }));
  document.getElementById("cfg-monitor-mode").addEventListener("change", (e) => saveSetting({ monitor_mode: e.target.value }, "Monitor mode updated"));
  document.getElementById("cfg-primary-monitor").addEventListener("change", (e) => saveSetting({ primary_monitor_device: e.target.value }, "Main monitor updated"));
  document.getElementById("cfg-ignore-self").addEventListener("change", (e) => saveSetting({ track_self: !e.target.checked }));

  document.getElementById("cfg-goal-slider").addEventListener("change", (e) => {
    const v = Number(e.target.value);
    document.getElementById("cfg-goal-input").value = v;
    saveSetting({ daily_goal_minutes: v }, `Daily goal: ${v} min`);
  });
  document.getElementById("cfg-goal-input").addEventListener("change", (e) => {
    const v = Math.max(15, Math.min(720, Number(e.target.value) || 180));
    document.getElementById("cfg-goal-slider").value = Math.min(600, v);
    saveSetting({ daily_goal_minutes: v }, `Daily goal: ${v} min`);
  });

  document.getElementById("cfg-sound").addEventListener("change", (e) => {
    state.soundEnabled = e.target.checked;
    saveSetting({ sound_enabled: e.target.checked });
    if (e.target.checked) SFX.click();
  });
  document.getElementById("cfg-scanlines").addEventListener("change", (e) => {
    document.getElementById("scanlines").classList.toggle("off", !e.target.checked);
    saveSetting({ scanlines_enabled: e.target.checked });
  });
  document.getElementById("cfg-start-work").addEventListener("change", (e) => saveSetting({ start_in_work_mode: e.target.checked }));
  document.getElementById("cfg-notifs").addEventListener("change", (e) => saveSetting({ notifications_enabled: e.target.checked }));

  document.getElementById("btn-refresh-mons").addEventListener("click", async () => {
    SFX.click();
    const res = await callApi("refresh_monitors");
    if (res && res.monitors) {
      const sel = document.getElementById("cfg-primary-monitor");
      sel.innerHTML =
        `<option value="">Auto-detect Windows Primary Monitor</option>` +
        res.monitors.map((m) => `<option value="${esc(m.device)}">${m.label} (${m.width}×${m.height})${m.is_primary ? " — Primary" : ""}</option>`).join("");
      showToast({ kicker: "MONITORS REFRESHED", title: `Detected ${res.monitors.length} display(s)` });
    }
  });

  document.getElementById("btn-test-sfx").addEventListener("click", () => {
    const prev = state.soundEnabled;
    state.soundEnabled = true;
    SFX.achievement();
    state.soundEnabled = prev;
  });

  document.getElementById("btn-reset-today").addEventListener("click", async () => {
    if (!confirm("Reset all of today's tracked stats and timeline?")) return;
    await callApi("reset_today");
    SFX.toggleOff();
    showToast({ kicker: "RESET", title: "Today's stats cleared." });
    poll();
  });
}

function openSummaryModal(s) {
  document.getElementById("sum-grade").textContent = s.grade || "C";
  document.getElementById("sum-prod").textContent = fmtMMSS(s.productive_sec);
  document.getElementById("sum-idle").textContent = fmtMMSS(s.idle_sec);
  document.getElementById("sum-xp").textContent = `+${Math.round(s.xp_earned)}`;
  document.getElementById("sum-coins").textContent = `+${Math.round(s.coins_earned)}`;
  document.getElementById("sum-focus").textContent = `${s.focus_pct}%`;
  document.getElementById("sum-app").textContent = s.top_app || "—";
  document.getElementById("summary-modal").classList.remove("hidden");
  FX.burst(window.innerWidth * 0.5, window.innerHeight * 0.35, 36, ["#ffd000", "#00f0ff", "#39ff14"]);
}

// -------------------- Boot --------------------
function boot() {
  FX.init();
  bindEvents();
  poll();
  setInterval(poll, 1000);
}

if (window.pywebview) {
  boot();
} else {
  window.addEventListener("pywebviewready", boot);
  // Fallback if opened directly in a browser for quick inspection
  setTimeout(() => { if (!window.pywebview) boot(); }, 800);
}
