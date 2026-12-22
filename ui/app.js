/* =====================================================================
 * GrindOS v1.3 — Punchy 1920x1080 Solid 16-Bit Retro Frontend
 * ===================================================================== */

const state = {
  data: null,
  activeTab: "hud",
  soundEnabled: true,
  polling: false,
  lastQuoteText: "",
  typeTimer: null,
  expandedBrowsers: new Set(),
  updateDismissed: false,
};

const BROWSER_NAMES = {
  "chrome.exe": "Google Chrome",
  "msedge.exe": "Microsoft Edge",
  "brave.exe": "Brave Browser",
  "firefox.exe": "Firefox",
  "opera.exe": "Opera",
  "opera_gx.exe": "Opera GX",
  "vivaldi.exe": "Vivaldi",
  "arc.exe": "Arc Browser",
  "zen.exe": "Zen Browser",
  "chromium.exe": "Chromium",
};

function groupAppsWithBrowsers(rows) {
  const totalSec = (rows || []).reduce((acc, r) => acc + (r.seconds || 0), 0) || 1;
  const groups = [];
  const browserMap = new Map();
  for (const a of (rows || [])) {
    const lowProc = (a.process_name || "").toLowerCase();
    const isBrowser = Boolean(BROWSER_NAMES[lowProc]) && a.app_key !== "__idle__";
    if (!isBrowser) {
      groups.push({ ...a, isBrowserGroup: false, sites: [] });
      continue;
    }
    let g = browserMap.get(lowProc);
    if (!g) {
      g = {
        isBrowserGroup: true,
        app_key: lowProc,
        process_name: a.process_name,
        app_name: BROWSER_NAMES[lowProc],
        monitor_label: a.monitor_label || "MON 1",
        seconds: 0,
        catTotals: { productive: 0, neutral: 0, unproductive: 0 },
        sites: [],
      };
      browserMap.set(lowProc, g);
      groups.push(g);
    }
    g.seconds += Number(a.seconds || 0);
    if (g.catTotals[a.category] !== undefined) g.catTotals[a.category] += Number(a.seconds || 0);
    g.sites.push({
      ...a,
      site_display: a.site_label || a.app_name || "Browser Tab",
    });
  }
  for (const g of browserMap.values()) {
    g.pct = Math.round((g.seconds / totalSec) * 100);
    g.category = Object.entries(g.catTotals).sort((x, y) => y[1] - x[1])[0][0] || "productive";
    g.sites.sort((x, y) => (y.seconds || 0) - (x.seconds || 0));
    g.sites.forEach((s) => { s.site_pct = Math.round(((s.seconds || 0) / Math.max(1, g.seconds)) * 100); });
  }
  groups.sort((x, y) => (y.seconds || 0) - (x.seconds || 0));
  return groups;
}

const SFX = {
  ctx: null,
  ensure() {
    if (!this.ctx) {
      const AC = window.AudioContext || window.webkitAudioContext;
      if (AC) this.ctx = new AC();
    }
    if (this.ctx && this.ctx.state === "suspended") this.ctx.resume().catch(() => {});
  },
  tone(freq, dur = 0.08, type = "square", gain = 0.04, delay = 0) {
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
      osc.connect(g); g.connect(this.ctx.destination);
      osc.start(t); osc.stop(t + dur + 0.02);
    } catch {}
  },
  click() { this.tone(620, 0.04, "square", 0.025); },
  toggleOn() { [440, 660, 880].forEach((f, i) => this.tone(f, 0.07, "square", 0.035, i * 0.055)); },
  toggleOff() { [600, 420, 260].forEach((f, i) => this.tone(f, 0.09, "square", 0.035, i * 0.065)); },
  coin() { this.tone(988, 0.06, "square", 0.035, 0); this.tone(1319, 0.14, "square", 0.04, 0.06); },
  combo() { [523, 659, 784, 1046].forEach((f, i) => this.tone(f, 0.08, "square", 0.038, i * 0.06)); },
  idle() { this.tone(300, 0.12, "sawtooth", 0.038, 0); this.tone(210, 0.2, "sawtooth", 0.04, 0.13); },
  achievement() { [523, 659, 784, 1047, 1319].forEach((f, i) => this.tone(f, i === 4 ? 0.26 : 0.07, "square", 0.04, i * 0.07)); },
  levelUp() { [392, 523, 659, 784, 1047, 784, 1047].forEach((f, i) => this.tone(f, i === 6 ? 0.34 : 0.07, "square", 0.045, i * 0.075)); },
};

const FX = {
  canvas: null, ctx: null, particles: [], running: false,
  init() {
    this.canvas = document.getElementById("fx-canvas");
    this.ctx = this.canvas.getContext("2d");
    const resize = () => { this.canvas.width = window.innerWidth; this.canvas.height = window.innerHeight; };
    resize(); window.addEventListener("resize", resize);
  },
  burst(x, y, count = 28, colors = ["#ffd43b", "#00e5ff", "#38f274", "#ff4757"]) {
    for (let i = 0; i < count; i++) {
      const ang = Math.random() * Math.PI * 2;
      const spd = 2.5 + Math.random() * 5.8;
      this.particles.push({ x: Math.round(x), y: Math.round(y), vx: Math.cos(ang) * spd, vy: Math.sin(ang) * spd - 2, size: i % 2 === 0 ? 7 : 5, color: colors[i % colors.length], life: 32 + Math.floor(Math.random() * 18) });
    }
    if (!this.running) {
      this.running = true;
      const loop = () => {
        const ctx = this.ctx;
        ctx.clearRect(0, 0, this.canvas.width, this.canvas.height);
        this.particles = this.particles.filter((p) => {
          p.x += p.vx; p.y += p.vy; p.vy += 0.2; p.life -= 1;
          if (p.life <= 0) return false;
          ctx.fillStyle = p.color;
          ctx.fillRect(Math.round(p.x), Math.round(p.y), p.size, p.size);
          return true;
        });
        if (this.particles.length) requestAnimationFrame(loop);
        else this.running = false;
      };
      requestAnimationFrame(loop);
    }
  },
};

function fmtClock(sec) {
  sec = Math.max(0, Math.floor(sec || 0));
  return [Math.floor(sec / 3600), Math.floor((sec % 3600) / 60), sec % 60].map((n) => String(n).padStart(2, "0")).join(":");
}
function fmtShort(sec) {
  sec = Math.max(0, Math.floor(sec || 0));
  if (sec < 60) return `${sec}s`;
  const h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = sec % 60;
  if (h > 0) return `${h}h ${m}m`;
  return s > 0 && m < 10 ? `${m}m ${s}s` : `${m}m`;
}
function fmtMMSS(sec) {
  sec = Math.max(0, Math.floor(sec || 0));
  return `${String(Math.floor(sec / 60)).padStart(2, "0")}:${String(sec % 60).padStart(2, "0")}`;
}
function esc(str) {
  return String(str ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
}
function appCode(appName, processName) {
  const s = `${appName} ${processName}`.toLowerCase();
  if (s.includes("premiere")) return "PR";
  if (s.includes("after effects") || s.includes("afterfx")) return "AE";
  if (s.includes("photoshop")) return "PS";
  if (s.includes("illustrator")) return "AI";
  if (s.includes("resolve")) return "DR";
  if (s.includes("blender")) return "BL";
  if (s.includes("antigravity")) return "AG";
  if (s.includes("code") || s.includes("cursor")) return "</>";
  if (s.includes("terminal") || s.includes("powershell") || s.includes("cmd")) return ">_";
  if (s.includes("chrome") || s.includes("edge") || s.includes("brave") || s.includes("firefox")) return "WEB";
  if (s.includes("discord")) return "DC";
  if (s.includes("spotify")) return "SP";
  if (s.includes("notion")) return "NT";
  if (s.includes("figma")) return "FG";
  if (s.includes("explorer")) return "DIR";
  if (s.includes("idle") || s.includes("afk")) return "ZZZ";
  return (appName || "?").slice(0, 2).toUpperCase();
}

function showToast({ kicker, title, desc, kind = "info", duration = 3600 }) {
  const wrap = document.getElementById("toast-stack");
  const el = document.createElement("div");
  el.className = `toast ${kind}`;
  el.innerHTML = `<div class="toast-kicker pixel">${esc(kicker)}</div><div class="toast-title">${esc(title)}</div>${desc ? `<div class="toast-desc">${esc(desc)}</div>` : ""}`;
  wrap.appendChild(el);
  setTimeout(() => { el.classList.add("out"); setTimeout(() => el.remove(), 220); }, duration);
}

function typeQuote(speaker, text) {
  const spEl = document.getElementById("quote-speaker");
  const txtEl = document.getElementById("quote-text");
  if (!spEl || !txtEl || text === state.lastQuoteText) return;
  state.lastQuoteText = text;
  spEl.textContent = speaker || "QUOTE";
  if (state.typeTimer) clearInterval(state.typeTimer);
  let i = 0;
  txtEl.innerHTML = '<span class="blink-tri"> ▼</span>';
  state.typeTimer = setInterval(() => {
    i += 3;
    if (i >= text.length) {
      txtEl.innerHTML = `${esc(text)}<span class="blink-tri"> ▼</span>`;
      clearInterval(state.typeTimer);
      state.typeTimer = null;
    } else {
      txtEl.innerHTML = `${esc(text.slice(0, i))}<span class="blink-tri"> _</span>`;
    }
  }, 16);
}

let lastEngineErr = "";
let bridgeWarned = false;
async function callApi(method, ...args) {
  if (!window.pywebview || !window.pywebview.api) return null;
  try {
    return await window.pywebview.api[method](...args);
  } catch (err) {
    console.error("API error:", method, err);
    showToast({ kicker: "API ERROR", title: `${method} failed`, desc: String(err).slice(0, 80), kind: "idle" });
    return null;
  }
}

function applyPanelVisibility(settings) {
  const showQ = settings.show_quotes_panel !== false;
  const showCat = settings.show_mascot !== false;
  const showSp = settings.show_spotify !== false;
  const showRadar = settings.show_radar !== false;
  const showTop = settings.show_top_apps !== false;

  document.getElementById("panel-quotes").classList.toggle("hidden", !showQ);
  document.getElementById("panel-mascot").classList.toggle("hidden", !showCat);
  document.getElementById("panel-spotify").classList.toggle("hidden", !showSp);
  document.getElementById("panel-radar").classList.toggle("hidden", !showRadar);
  document.getElementById("panel-top-apps").classList.toggle("hidden", !showTop);

  document.querySelectorAll(".chip-tgl[data-panel]").forEach((b) => {
    b.classList.toggle("active", settings[b.dataset.panel] !== false);
  });
  document.getElementById("panel-toggles").classList.toggle("hidden", state.activeTab !== "hud");
}

function applyCustomColors(settings) {
  const root = document.documentElement;
  const keys = ["bg", "bg2", "panel", "header", "accent", "text", "good", "gold"];
  if (settings.active_theme === "custom" && settings.custom_colors && Object.keys(settings.custom_colors).length) {
    for (const k of keys) {
      if (settings.custom_colors[k]) root.style.setProperty(`--${k}`, settings.custom_colors[k]);
    }
    if (settings.custom_colors.accent) root.style.setProperty("--border", settings.custom_colors.accent);
  } else {
    for (const k of [...keys, "border"]) root.style.removeProperty(`--${k}`);
  }
}

function syncUpdateModal(upd, updState) {
  const modal = document.getElementById("update-modal");
  if (!modal) return;
  const st = updState || { status: "idle", progress: 0, downloaded_mb: 0, total_mb: 0, error: "" };
  const busy = st.status === "downloading" || st.status === "installing";
  const hasUpdate = Boolean(upd && upd.available && upd.version);
  if (!hasUpdate && !busy) {
    modal.classList.add("hidden");
    return;
  }
  if (!busy && state.updateDismissed) {
    modal.classList.add("hidden");
    return;
  }
  modal.classList.remove("hidden");
  const curEl = document.getElementById("upd-cur-ver");
  const newEl = document.getElementById("upd-new-ver");
  const szEl = document.getElementById("upd-asset-size");
  const notesEl = document.getElementById("upd-notes");
  const barEl = document.getElementById("upd-progress-bar");
  const txtEl = document.getElementById("upd-status-text");
  const btnNow = document.getElementById("btn-upd-now");
  const btnLater = document.getElementById("btn-upd-later");
  if (curEl) curEl.textContent = `v${(upd && upd.current_version) || "2.2.0"}`;
  if (newEl) newEl.textContent = `v${(upd && upd.version) || "latest"}`;
  const mb = upd && upd.asset_size ? (Number(upd.asset_size) / 1048576).toFixed(1) : "";
  if (szEl) szEl.textContent = mb ? `${mb} MB INSTALLER` : "";
  if (notesEl) notesEl.textContent = (upd && upd.notes) ? upd.notes : "Bug fixes, tracking improvements, and polish.";
  const pct = Math.max(0, Math.min(100, Number(st.progress || 0)));
  if (barEl) barEl.style.width = `${pct}%`;
  if (txtEl) {
    txtEl.className = "upd-status-text mono";
    if (st.status === "downloading") {
      const tot = st.total_mb ? `${Number(st.total_mb).toFixed(2)} MB` : "? MB";
      txtEl.textContent = `Downloading update... ${pct}% (${Number(st.downloaded_mb || 0).toFixed(2)} / ${tot})`;
    } else if (st.status === "installing") {
      txtEl.classList.add("ok");
      txtEl.textContent = "Closing GrindOS, installing update & restarting automatically...";
    } else if (st.status === "error") {
      txtEl.classList.add("err");
      txtEl.textContent = `Update failed: ${st.error || "Unknown error"} — try again or use GITHUB.`;
    } else {
      txtEl.textContent = "One click downloads, closes, installs & relaunches GrindOS.";
    }
  }
  if (btnNow) {
    btnNow.disabled = busy;
    const lbl = btnNow.querySelector("span") || btnNow;
    lbl.textContent = st.status === "downloading" ? `DOWNLOADING ${pct}%` : st.status === "installing" ? "INSTALLING..." : st.status === "error" ? "RETRY UPDATE" : "UPDATE NOW";
  }
  if (btnLater) btnLater.disabled = busy;
}

function renderAll(d) {
  if (!d) return;
  state.data = d;
  const { settings, profile, live } = d;

  document.documentElement.setAttribute("data-theme", settings.active_theme || "pastel_pop");
  document.documentElement.setAttribute("data-texture", settings.texture_pack || "polka");
  applyCustomColors(settings);
  state.soundEnabled = Boolean(settings.sound_enabled);
  document.getElementById("sound-icon").textContent = state.soundEnabled ? "SFX" : "MUTE";
  document.getElementById("scanlines").classList.toggle("off", !settings.scanlines_enabled);

  if (live && live.error && live.error !== lastEngineErr) {
    lastEngineErr = live.error;
    showToast({ kicker: "TRACKER ERROR", title: "Background tick error", desc: String(live.error).slice(0, 90), kind: "idle", duration: 6000 });
  } else if (live && !live.error) {
    lastEngineErr = "";
  }

  applyPanelVisibility(settings);

  if (Array.isArray(d.events)) {
    for (const ev of d.events) {
      if (ev.type === "idle_triggered") {
        SFX.idle();
        if (settings.notifications_enabled) showToast({ kicker: "AFK ALERT", title: `Idle > ${ev.idle_limit}s — Paused`, desc: "Counting inactivity as unproductive.", kind: "idle" });
      } else if (ev.type === "pet_interact") {
        // Sound already played by native PetSoundBank!
        const spNow = (d.pet && d.pet.species) || "cat";
        const label = spNow === "kuromi"
          ? (ev.action === "snack" ? "Kuromi idol dance! ♪" : ev.action === "rub" ? "Cheeky Kuromi wink! ✨" : "Kuromi smiles & waves! ♥")
          : (ev.action === "snack" ? "Yum! Snack fed!" : ev.action === "rub" ? "Upside-down belly rub!" : "Purrr! Petted!");
        if (settings.notifications_enabled) showToast({ kicker: spNow === "kuromi" ? "KUROMI" : "PET", title: label, kind: "combo", duration: 1800 });
      } else if (ev.type === "combo_up") {
        SFX.combo();
        FX.burst(window.innerWidth * 0.65, 50, 18);
        if (settings.notifications_enabled) showToast({ kicker: "COMBO UP", title: `${ev.multiplier}x · ${ev.label}`, kind: "combo" });
      } else if (ev.type === "achievement" && ev.achievement) {
        const a = ev.achievement;
        SFX.achievement();
        FX.burst(window.innerWidth * 0.5, 140, 42);
        showToast({ kicker: `ACHIEVEMENT // ${a.rarity}`, title: a.name, desc: `+${a.xp} XP · +${a.coins} G`, kind: "achievement", duration: 4800 });
      } else if (ev.type === "level_up") {
        SFX.levelUp();
        FX.burst(window.innerWidth * 0.5, window.innerHeight * 0.4, 56);
        const ov = document.getElementById("levelup-overlay");
        document.getElementById("lvlup-num").textContent = `LV.${String(ev.level).padStart(2, "0")}`;
        document.getElementById("lvlup-rank").textContent = profile.rank;
        ov.classList.remove("hidden");
        setTimeout(() => ov.classList.add("hidden"), 2200);
      }
    }
  }

  document.getElementById("hud-level").textContent = `LV.${String(profile.level).padStart(2, "0")}`;
  document.getElementById("hud-rank").textContent = profile.rank;
  document.getElementById("hud-xp-text").textContent = `${profile.current_xp}/${profile.needed_xp}`;
  document.getElementById("hud-xp-bar").style.width = `${Math.min(100, profile.progress * 100)}%`;
  document.getElementById("hud-coins").textContent = profile.coins;
  document.getElementById("shop-coins").textContent = profile.coins;
  document.getElementById("hud-streak").textContent = `${profile.current_streak_days}d`;

  const combo = (live && live.combo) || { multiplier: 1.0, label: "WARMING UP", progress: 0 };
  document.getElementById("hud-combo-mult").textContent = `${combo.multiplier.toFixed(combo.multiplier % 1 ? 2 : 1)}x`;
  document.getElementById("hud-combo-pill").classList.toggle("hot", combo.multiplier >= 1.5);
  document.getElementById("btn-widget-toggle").classList.toggle("on", Boolean(settings.widget_enabled));
  document.getElementById("btn-pet-toggle").classList.toggle("on", Boolean(settings.pet_enabled !== false));

  // Full-screen seamless auto-updater & topbar pill from GitHub releases/latest
  const upd = live && live.update_info;
  const updState = (live && live.update_state) || { status: "idle", progress: 0, downloaded_mb: 0, total_mb: 0, error: "" };
  const updBtn = document.getElementById("btn-update-pill");
  if (updBtn) {
    if (upd && upd.available && upd.version) {
      updBtn.classList.remove("hidden");
      updBtn.textContent = updState.status === "downloading" ? `↓ ${updState.progress || 0}%` : `★ v${upd.version}`;
      updBtn.dataset.url = upd.url || "https://github.com/Teeertho/GrindOS/releases/latest";
    } else {
      updBtn.classList.add("hidden");
    }
  }
  syncUpdateModal(upd, updState);
  // Quick Command Bar active states
  document.querySelectorAll(".q-pomo").forEach((b) => b.classList.toggle("active", Number(b.dataset.qp) === Number(settings.pomo_work_min || 50)));
  document.querySelectorAll(".q-brk").forEach((b) => b.classList.toggle("active", Number(b.dataset.qb) === Number(settings.pomo_break_min || 10)));
  document.querySelectorAll(".q-idle").forEach((b) => b.classList.toggle("active", Number(b.dataset.qi) === Number(settings.idle_threshold_sec || 10)));
  const qCt = document.getElementById("q-btn-ct");
  if (qCt) { const on = Boolean(settings.widget_click_through); qCt.textContent = on ? "CT: ON" : "CT: OFF"; qCt.classList.toggle("active", on); }
  const qAmb = document.getElementById("q-btn-amb");
  if (qAmb) { const on = settings.pet_ambient_sound !== false; qAmb.textContent = on ? "AMBIENT ON" : "AMBIENT OFF"; qAmb.classList.toggle("active", on); }
  // First-run onboarding modal
  const obModal = document.getElementById("onboarding-modal");
  if (obModal && settings.onboarding_done === false) obModal.classList.remove("hidden");

  const workMode = live ? Boolean(live.work_mode) : true;
  const isPrivate = Boolean(live && live.incognito_paused);
  const isBlocked = Boolean(live && live.blacklist_paused);
  const modeBtn = document.getElementById("btn-mode-toggle");
  modeBtn.classList.toggle("mode-work", workMode);
  modeBtn.classList.toggle("mode-chill", !workMode);
  document.getElementById("power-label").textContent = workMode ? "LOCK" : "CHILL";
  document.getElementById("status-led").className = "status-led" + ((!workMode || isPrivate) ? " chill" : (isBlocked || (live && live.is_idle)) ? " idle" : "");

  const readyQ = (d.quests || []).filter((q) => q.completed && !q.claimed).length;
  const qBadge = document.getElementById("quest-badge");
  qBadge.textContent = readyQ;
  qBadge.classList.toggle("hidden", readyQ === 0);

  const targetLbl = (live && live.target_monitor && live.target_monitor.label) || "MON 1";
  document.getElementById("nav-mon-chip").textContent = settings.monitor_mode === "primary_only" ? `${targetLbl} LOCK` : "ALL MONS";

  if (state.activeTab === "hud") renderHudTab(d);
  if (state.activeTab === "apps") renderAppsTab(d);
  if (state.activeTab === "quests") renderQuestsTab(d);
  if (state.activeTab === "shop") renderShopTab(d);
  if (state.activeTab === "history") renderHistoryTab(d);
  syncConfigForm(d);
}

function renderDonutSvg(svgEl, slices, trackColor = "var(--bg)") {
  if (!svgEl) return;
  const r = 36, cx = 50, cy = 50, circ = 2 * Math.PI * r;
  const total = slices.reduce((a, s) => a + Math.max(0, Number(s.val || 0)), 0);
  if (total <= 0) {
    svgEl.innerHTML = `<circle cx="${cx}" cy="${cy}" r="${r}" fill="none" stroke="${trackColor}" stroke-width="18" />`;
    return;
  }
  let offset = 0;
  let html = `<circle cx="${cx}" cy="${cy}" r="${r}" fill="none" stroke="${trackColor}" stroke-width="18" />`;
  for (const s of slices) {
    const v = Math.max(0, Number(s.val || 0));
    if (v <= 0) continue;
    const len = (v / total) * circ;
    html += `<circle cx="${cx}" cy="${cy}" r="${r}" fill="none" stroke="${s.color}" stroke-width="18" stroke-dasharray="${len.toFixed(2)} ${circ.toFixed(2)}" stroke-dashoffset="${(-offset).toFixed(2)}" transform="rotate(-90 ${cx} ${cy})" />`;
    offset += len;
  }
  svgEl.innerHTML = html;
}

function renderXpSparkline(svgEl, hist) {
  if (!svgEl) return;
  const vals = (hist || []).map((x) => Number(x.xp_earned || 0));
  if (!vals.length) { svgEl.innerHTML = ""; return; }
  const W = 220, H = 68, pad = 8;
  const maxV = Math.max(10, ...vals);
  const step = vals.length > 1 ? (W - pad * 2) / (vals.length - 1) : 0;
  const pts = vals.map((v, i) => [Math.round(pad + i * step), Math.round(H - pad - (v / maxV) * (H - pad * 2))]);
  const poly = pts.map((p) => p.join(",")).join(" ");
  const area = `${pad},${H - pad} ${poly} ${pts[pts.length - 1][0]},${H - pad}`;
  const dots = pts.map((p, i) => `<rect x="${p[0] - 3}" y="${p[1] - 3}" width="6" height="6" fill="var(--gold)" stroke="var(--border)" stroke-width="1"><title>${(hist[i] && hist[i].label) || ""}: ${Math.round(vals[i])} XP</title></rect>`).join("");
  svgEl.innerHTML = `<polygon points="${area}" fill="var(--bg2)" stroke="none" /><polyline points="${poly}" fill="none" stroke="var(--accent)" stroke-width="3" />${dots}`;
}

function renderHudTab(d) {
  const { today, live, settings } = d;
  const workMode = live ? Boolean(live.work_mode) : true;
  const isIdle = Boolean(live && live.is_idle);
  const isPrivate = Boolean(live && live.incognito_paused);
  const isBlocked = Boolean(live && live.blacklist_paused);
  const tracked = (live && live.tracked) || {};
  const combo = (live && live.combo) || { multiplier: 1.0, label: "WARMING UP", progress: 0 };

  const poolSz = (live && live.quote_pool_size) || 42;
  document.getElementById("quote-pool-info").innerHTML = `${poolSz} QUOTES · EVERY <span id="quote-int-label">${settings.quote_interval_sec || 25}</span>S`;
  if (live && live.quote) typeQuote(live.quote.speaker, live.quote.text);

  const compCard = document.getElementById("companion-card");
  const badge = document.getElementById("hero-state-badge");
  const dlg = document.getElementById("pet-dialogue");
  let mood = "active";
  if (!workMode) { mood = "chill"; badge.textContent = "CHILL"; badge.className = "state-tag chill"; dlg.textContent = "Tracking paused. Zero AFK penalty."; }
  else if (isPrivate) { mood = "chill"; badge.textContent = "PRIVATE"; badge.className = "state-tag chill"; dlg.textContent = "Incognito / Private window open — timer paused!"; }
  else if (isBlocked) { mood = "unprod"; badge.textContent = "BLOCKED"; badge.className = "state-tag unprod"; dlg.textContent = `${live.blacklisted_app_name || "Blacklisted app"} is on screen — timer stopped!`; }
  else if (isIdle) { mood = "idle"; badge.textContent = "AFK!"; badge.className = "state-tag idle"; dlg.textContent = `Idle > ${settings.idle_threshold_sec}s — move your mouse to resume!`; }
  else if (tracked.category === "unproductive") { mood = "unprod"; badge.textContent = "UNPROD"; badge.className = "state-tag unprod"; dlg.textContent = `Distraction: ${tracked.app_name}. Lock back in!`; }
  else if (combo.multiplier >= 1.5) { mood = "combo"; badge.textContent = `${combo.multiplier}x HOT`; badge.className = "state-tag"; dlg.textContent = "Multiplier rolling! Protect the streak."; }
  else { mood = "active"; badge.textContent = "LOCKED IN"; badge.className = "state-tag"; dlg.textContent = tracked.app_name ? `Clocking ${tracked.app_name} on ${tracked.monitor_label || "MON 1"}.` : "Monitor 1 locked."; }
  compCard.setAttribute("data-state", mood);

  document.getElementById("hero-productive-clock").textContent = fmtClock(today.productive_sec);
  const wasteEl = document.getElementById("hero-wasted-clock");
  if (wasteEl) wasteEl.textContent = fmtClock(today.unproductive_total_sec || ((today.unproductive_sec || 0) + (today.idle_sec || 0)));
  const activeTotEl = document.getElementById("hero-active-total");
  if (activeTotEl) {
    const actTot = (today.productive_sec || 0) + (today.neutral_sec || 0) + (today.unproductive_sec || 0);
    activeTotEl.textContent = `ACTIVE: ${fmtClock(actTot)}${today.productive_sec < 1 && actTot >= 3 ? " · Tag app PROD in LOG" : ""}`;
  }
  const pomo = (live && live.pomodoro) || d.pomodoro;
  if (pomo) {
    const pRem = Number(pomo.remaining_sec ?? (pomo.work_min || 50) * 60);
    const pTot = Math.max(1, Number(pomo.total_sec ?? (pomo.work_min || 50) * 60));
    const frac = Math.max(0, Math.min(1, 1 - pRem / pTot));
    const circ = 2 * Math.PI * 48; // 301.59
    const arc = document.getElementById("pomo-dial-arc");
    if (arc) {
      arc.setAttribute("stroke-dashoffset", String((circ * (1 - frac)).toFixed(2)));
      arc.classList.toggle("is-break", pomo.phase === "break");
      arc.classList.toggle("is-warn", isBlocked || isPrivate || isIdle);
    }
    const phEl = document.getElementById("pomo-dial-phase");
    if (phEl) phEl.textContent = pomo.phase === "break" ? "BREAK" : (pomo.running ? "SPRINT" : "PAUSED");
    document.getElementById("pomo-phase-lbl").textContent = fmtMMSS(pRem);
    document.getElementById("pomo-done-lbl").textContent = `DONE: ${pomo.completed_today || 0}`;
    const penCount = Number(pomo.penalties_today || 0);
    const penEl = document.getElementById("pomo-pen-lbl");
    if (penEl) {
      penEl.textContent = `PENALTIES: ${penCount}`;
      penEl.classList.toggle("zero", penCount === 0);
    }
    const nextEl = document.getElementById("pomo-next-lbl");
    if (nextEl) nextEl.textContent = `NEXT: +${pomo.next_xp || 0} XP`;
    document.getElementById("btn-pomo-toggle").textContent = pomo.running ? "PAUSE" : "START";
    document.getElementById("btn-pomo-skip").classList.toggle("hidden", pomo.phase !== "break");
  }
  // Today Time Breakdown Donut / Pie Chart!
  const pSec = Number(today.productive_sec || 0);
  const nSec = Number(today.neutral_sec || 0);
  const uSec = Number(today.unproductive_sec || 0);
  const iSec = Number(today.idle_sec || 0);
  renderDonutSvg(document.getElementById("today-pie-svg"), [
    { val: pSec, color: "var(--good)" },
    { val: nSec, color: "var(--accent)" },
    { val: uSec, color: "var(--danger)" },
    { val: iSec, color: "var(--gold)" },
  ]);
  const pctEl = document.getElementById("today-pie-pct");
  if (pctEl) pctEl.textContent = `${today.focus_score ?? 100}%`;
  const legEl = document.getElementById("today-pie-legend");
  if (legEl) {
    const totalAll = Math.max(1, pSec + nSec + uSec + iSec);
    const pctOf = (v) => (pSec + nSec + uSec + iSec > 0 ? Math.round((v / totalAll) * 100) : 0);
    legEl.innerHTML = [
      ["var(--good)", "PRODUCTIVE", pSec],
      ["var(--accent)", "NEUTRAL", nSec],
      ["var(--danger)", "WASTED", uSec],
      ["var(--gold)", "AFK", iSec],
    ].map(([c, l, v]) => `
      <div class="pie-stat-tile" style="border-left-color:${c}">
        <div class="pie-tile-top"><span>${l}</span><span class="pie-tile-pct" style="color:${c}">${pctOf(v)}%</span></div>
        <div class="pie-tile-val">${fmtShort(v)}</div>
      </div>`).join("");
  }
  document.getElementById("tracked-mon-label").textContent = tracked.monitor_label || "MON 1";
  document.getElementById("tracked-glyph").textContent = appCode(isPrivate ? "PRIVATE" : isBlocked ? "BLK" : isIdle ? "IDLE" : tracked.app_name || "", tracked.process_name || "");
  document.getElementById("tracked-app-name").textContent = !workMode ? "CHILL MODE" : isPrivate ? "PRIVATE WINDOW" : isBlocked ? `${live.blacklisted_app_name || "BLACKLISTED"}` : isIdle ? "IDLE / AFK" : (tracked.app_name || "Desktop / Empty");
  document.getElementById("tracked-window-title").textContent = !workMode ? "Click LOCK in top bar when ready." : isPrivate ? "Productivity timer paused (not tracked)." : isBlocked ? "Blacklisted app on main screen — timer stopped." : isIdle ? `${live.idle_seconds}s without input` : (tracked.title || "");

  const effCat = (!workMode || isPrivate) ? "neutral" : (isBlocked || isIdle) ? "unproductive" : (tracked.category || "neutral");
  const catChip = document.getElementById("tracked-cat-chip");
  catChip.className = `cat-badge cat-${effCat}`;
  catChip.textContent = (!workMode || isPrivate) ? "PAUSED" : isBlocked ? "BLOCKED" : isIdle ? "AFK" : effCat.toUpperCase();

  const sec = live && live.secondary;
  document.getElementById("secondary-app-text").textContent = sec ? `${sec.app_name}${sec.is_foreground ? " (focused)" : ""}` : "No secondary window";
  document.getElementById("secondary-ignored-tag").classList.toggle("hidden", !sec || settings.monitor_mode !== "primary_only");

  document.getElementById("combo-label").textContent = `COMBO · ${combo.label} (${fmtShort(combo.streak_sec || 0)})`;
  document.getElementById("combo-mult-text").textContent = `${combo.multiplier}x XP`;
  document.getElementById("combo-bar").style.width = `${Math.round((combo.progress || 0) * 100)}%`;

  const idleLimit = settings.idle_threshold_sec || 10;
  const idleSec = live ? Number(live.idle_seconds || 0) : 0;
  const idlePct = workMode ? Math.min(100, (idleSec / Math.max(1, idleLimit)) * 100) : 0;
  const idleBlock = document.getElementById("idle-block");
  const idleFill = document.getElementById("idle-bar");
  idleBlock.classList.toggle("warn", workMode && !isIdle && idlePct >= 55);
  idleBlock.classList.toggle("danger", workMode && isIdle);
  idleFill.className = "meter-fill fill-idle" + (isIdle ? " danger" : idlePct >= 55 ? " warn" : "");
  idleFill.style.width = `${idlePct}%`;
  document.getElementById("idle-status-text").textContent = !workMode ? "AFK · STANDBY" : isIdle ? "AFK · TRIGGERED!" : "AFK SENSOR";
  document.getElementById("idle-limit-badge").textContent = `${idleLimit}s`;
  document.getElementById("idle-elapsed-text").textContent = `${idleSec.toFixed(1)}s inactive`;
  document.getElementById("idle-today-text").textContent = `AFK: ${fmtMMSS(today.idle_sec)}`;

  document.getElementById("kpi-focus-score").textContent = `${today.focus_score}%`;
  document.getElementById("kpi-focus-bar").style.width = `${today.focus_score}%`;
  document.getElementById("kpi-unprod").textContent = fmtMMSS(today.unproductive_total_sec);
  document.getElementById("kpi-unprod-sub").textContent = `${fmtShort(today.idle_sec)} idle · ${fmtShort(today.unproductive_sec)} unprod`;
  const goalPct = Math.min(100, Math.round((today.productive_sec / Math.max(1, today.goal_sec)) * 100));
  document.getElementById("kpi-goal").textContent = `${goalPct}%`;
  document.getElementById("kpi-goal-sub").textContent = `${Math.floor(today.productive_sec / 60)}m / ${Math.round(today.goal_sec / 60)}m target`;
  document.getElementById("kpi-xp").textContent = `+${Math.round(today.xp_earned)}`;
  document.getElementById("kpi-coins-sub").textContent = `+${Math.round(today.coins_earned)} Gold earned`;

  // Spotify / SpotiFast Now Playing
  const sp = (live && live.spotify) || { running: false, playing: false, source: "", artist: "", title: "" };
  const spBar = document.getElementById("panel-spotify");
  spBar.classList.toggle("playing", Boolean(sp.playing));
  const spBadge = spBar.querySelector(".sp-badge");
  if (spBadge) spBadge.textContent = `♪ ${(sp.source || "SPOTIFY").toUpperCase()}`;
  if (sp.playing) {
    document.getElementById("sp-title").textContent = sp.title || sp.display;
    document.getElementById("sp-artist").textContent = sp.artist || sp.source || "Spotify";
  } else if (sp.running) {
    document.getElementById("sp-title").textContent = `${sp.source || "Spotify"} paused`;
    document.getElementById("sp-artist").textContent = "Hit play to vibe while locking in";
  } else {
    document.getElementById("sp-title").textContent = "Spotify / SpotiFast not running";
    document.getElementById("sp-artist").textContent = "Open Spotify or SpotiFast to show your live track here";
  }

  document.getElementById("radar-mode-tag").textContent = settings.monitor_mode === "primary_only" ? "MON 1 LOCK" : "ALL MONS";
  if (settings.show_radar !== false) renderRadar(live);

  if (settings.show_top_apps !== false) {
    const topWrap = document.getElementById("hud-top-apps");
    const topApps = groupAppsWithBrowsers(d.apps || []).slice(0, 6);
    topWrap.innerHTML = topApps.length
      ? topApps.map((a) => `
        <div class="app-bar-item">
          <div class="app-bar-top">
            <span class="app-bar-name"><span class="cat-dot ${a.category}"></span>${esc(a.app_name)}${a.isBrowserGroup && a.sites.length ? ` <span class="c-muted" style="font-size:11px">(${a.sites.length} site${a.sites.length === 1 ? "" : "s"})</span>` : ""}</span>
            <span class="app-bar-time mono">${fmtShort(a.seconds)} (${a.pct}%)</span>
          </div>
          <div class="meter-frame sm"><div class="meter-fill ${a.category === "productive" ? "fill-prod" : a.category === "unproductive" ? "fill-unprod" : "fill-neut"}" style="width:${Math.max(3, a.pct)}%"></div></div>
        </div>`).join("")
      : `<div class="empty-state">Clock time on Monitor 1 to populate apps.</div>`;
  }
}

function renderRadar(live) {
  const wrap = document.getElementById("radar-wrap");
  if (!live || !live.monitors || !live.monitors.length) return;
  const mons = live.monitors;
  const targetDev = live.target_monitor ? live.target_monitor.device : mons[0].device;
  const wins = live.radar_windows || [];
  const minX = Math.min(...mons.map((m) => m.left)), minY = Math.min(...mons.map((m) => m.top));
  const maxX = Math.max(...mons.map((m) => m.right)), maxY = Math.max(...mons.map((m) => m.bottom));
  const totalW = Math.max(1, maxX - minX), totalH = Math.max(1, maxY - minY);
  const cw = wrap.clientWidth || 620, ch = wrap.clientHeight || 240, pad = 14;
  const scale = Math.min((cw - pad * 2) / totalW, (ch - pad * 2) / totalH);
  const offX = (cw - totalW * scale) / 2, offY = (ch - totalH * scale) / 2;

  wrap.innerHTML = mons.map((m) => {
    const isTarget = m.device === targetDev;
    const x = Math.round(offX + (m.left - minX) * scale), y = Math.round(offY + (m.top - minY) * scale);
    const w = Math.round(m.width * scale), h = Math.round(m.height * scale);
    const winsHtml = wins.filter((wn) => wn.monitor_device === m.device && !wn.is_self).reverse().map((wn) => {
      const wl = Math.max(0, Math.round((Math.max(wn.left, m.left) - m.left) * scale));
      const wt = Math.max(0, Math.round((Math.max(wn.top, m.top) - m.top) * scale));
      const wr = Math.min(w, Math.round((Math.min(wn.right, m.right) - m.left) * scale));
      const wb = Math.min(h, Math.round((Math.min(wn.bottom, m.bottom) - m.top) * scale));
      return `<div class="radar-win ${wn.is_tracked ? "tracked" : wn.is_ignored ? "ignored" : ""}" data-radar-proc="${esc(wn.process_name || "")}" style="left:${wl}px;top:${wt}px;width:${Math.max(12, wr - wl)}px;height:${Math.max(12, wb - wt)}px" title="${esc(wn.display_name)} — Click to toggle Blacklist!"><span class="radar-win-lbl mono">${esc(wn.app_name)}${wn.is_blacklisted ? " [BLK]" : ""}</span></div>`;
    }).join("");
    return `<div class="radar-monitor ${isTarget ? "primary" : "secondary"}" style="left:${x}px;top:${y}px;width:${w}px;height:${h}px"><span class="radar-mon-label mono">${m.label} ${isTarget ? "LOCK" : "IGN"}</span>${winsHtml}</div>`;
  }).join("");
}

function renderAppsTab(d) {
  const ribbon = document.getElementById("timeline-ribbon");
  const blocks = d.timeline || [];
  if (!blocks.length) ribbon.innerHTML = `<div style="padding:5px 10px;font-size:12px;color:var(--muted)">Timeline paints live as you work.</div>`;
  else {
    const total = blocks.reduce((acc, b) => acc + Math.max(1, b.end_ts - b.start_ts), 0);
    ribbon.innerHTML = blocks.map((b) => {
      const dur = Math.max(1, b.end_ts - b.start_ts);
      const cls = b.state === "idle" ? "idle" : b.state === "chill" ? "chill" : b.category;
      return `<div class="tl-seg ${cls}" style="flex:${Math.max(0.5, (dur / total) * 100)}" title="${esc(b.app_name)} (${fmtShort(dur)})"></div>`;
    }).join("");
  }
  const query = (document.getElementById("apps-search").value || "").toLowerCase();
  const filt = document.getElementById("apps-filter").value;
  const rows = (d.apps || []).filter((a) => (filt === "all" || a.category === filt) && (!query || `${a.app_name} ${a.process_name} ${a.site_label}`.toLowerCase().includes(query)));
  const grouped = groupAppsWithBrowsers(rows);
  const catBtns = (a, siteOverride) => ["productive", "neutral", "unproductive"]
    .map((c) => `<button class="cat-btn ${c} ${a.category === c ? "active" : ""}" data-key="${esc(a.app_key)}" data-proc="${esc(a.process_name)}" data-site="${esc(siteOverride)}" data-name="${esc(a.app_name)}" data-cat="${c}">${c === "productive" ? "PROD" : c === "neutral" ? "NEUT" : "UNPR"}</button>`)
    .join("");
  document.getElementById("apps-full-list").innerHTML = grouped.length
    ? grouped.map((a) => {
        if (a.isBrowserGroup) {
          const procKey = a.process_name.toLowerCase();
          const isOpen = state.expandedBrowsers.has(procKey) || Boolean(query);
          const sitesHtml = a.sites.map((s) => `
            <div class="site-row">
              <div><div class="site-row-name">${esc(s.site_display)}</div><div class="app-row-proc mono">${esc(s.process_name)} · ${s.site_pct}% of browser time</div></div>
              <div class="mono c-muted">${esc(s.monitor_label)}</div>
              <div class="meter-frame sm"><div class="meter-fill ${s.category === "productive" ? "fill-prod" : s.category === "unproductive" ? "fill-unprod" : "fill-neut"}" style="width:${Math.max(3, s.site_pct)}%"></div></div>
              <div class="mono" style="text-align:right;font-weight:800">${fmtShort(s.seconds)}</div>
              <div class="cat-switcher">${catBtns(s, s.site_label || "")}</div>
            </div>`).join("");
          return `<div class="browser-group ${isOpen ? "open" : ""}">
            <div class="app-row browser-row" data-toggle-browser="${esc(procKey)}" title="Click to expand/collapse visited websites">
              <div>
                <div class="app-row-name"><span class="drop-arrow">${isOpen ? "▾" : "▸"}</span> [WEB] ${esc(a.app_name)} <span class="site-count-pill mono">${a.sites.length} site${a.sites.length === 1 ? "" : "s"}</span></div>
                <div class="app-row-proc mono">${esc(a.process_name)} · Click to view websites (Incognito ignored)</div>
              </div>
              <div class="mono c-muted">${esc(a.monitor_label)}</div>
              <div class="meter-frame sm"><div class="meter-fill ${a.category === "productive" ? "fill-prod" : a.category === "unproductive" ? "fill-unprod" : "fill-neut"}" style="width:${Math.max(3, a.pct)}%"></div></div>
              <div class="mono" style="text-align:right;font-weight:800">${fmtShort(a.seconds)}</div>
              <div class="cat-switcher">${catBtns(a, "")}</div>
            </div>
            <div class="site-dropdown ${isOpen ? "" : "hidden"}">${sitesHtml}</div>
          </div>`;
        }
        const isIdle = a.app_key === "__idle__";
        return `<div class="app-row">
          <div><div class="app-row-name">[${esc(appCode(a.app_name, a.process_name))}] ${esc(a.app_name)}</div><div class="app-row-proc mono">${esc(isIdle ? "Inactivity > limit" : a.process_name || "System")}</div></div>
          <div class="mono c-muted">${esc(a.monitor_label)}</div>
          <div class="meter-frame sm"><div class="meter-fill ${a.category === "productive" ? "fill-prod" : a.category === "unproductive" ? "fill-unprod" : "fill-neut"}" style="width:${Math.max(3, a.pct)}%"></div></div>
          <div class="mono" style="text-align:right;font-weight:800">${fmtShort(a.seconds)}</div>
          <div class="cat-switcher">${isIdle ? `<span class="cat-badge cat-unproductive">AUTO AFK</span>` : catBtns(a, a.site_label || "")}</div>
        </div>`;
      }).join("")
    : `<div class="empty-state">No matching apps logged today.</div>`;
}

function renderQuestsTab(d) {
  document.getElementById("quests-grid").innerHTML = (d.quests || []).map((q) => `
    <div class="quest-card ${q.completed && !q.claimed ? "ready" : ""} ${q.claimed ? "claimed" : ""}">
      <div class="quest-top">
        <div><div class="quest-title">${esc(q.title)}</div><div class="quest-desc">${esc(q.desc)}</div></div>
        <div class="quest-reward mono">+${q.xp}XP · +${q.coins}G</div>
      </div>
      <div class="meter-frame"><div class="meter-fill fill-xp" style="width:${q.pct}%"></div></div>
      <div class="quest-foot">
        <span class="mono c-muted">${q.pct}%</span>
        ${q.claimed ? `<span class="c-good" style="font-weight:800">CLAIMED</span>` : `<button class="arc-btn btn-primary btn-mini btn-claim-quest" data-qid="${q.quest_id}" ${q.completed ? "" : "disabled"}>${q.completed ? "CLAIM" : "ACTIVE"}</button>`}
      </div>
    </div>`).join("");
  const achs = d.achievements || [];
  document.getElementById("ach-counter").textContent = `${achs.filter((a) => a.unlocked).length}/${achs.length}`;
  document.getElementById("achievements-grid").innerHTML = achs.map((a) => `
    <div class="ach-card ${a.unlocked ? "unlocked" : "locked"} ${a.rarity}">
      <div class="ach-top"><span class="ach-name pixel">${a.unlocked ? "★ " : ""}${esc(a.name)}</span><span class="rarity-tag ${a.rarity}">${a.rarity}</span></div>
      <div class="ach-desc">${esc(a.desc)}</div>
      <div class="meter-frame sm"><div class="meter-fill ${a.unlocked ? "fill-prod" : "fill-accent"}" style="width:${a.pct}%"></div></div>
      <div class="ach-meta mono"><span>+${a.xp}XP · +${a.coins}G</span><span>${a.unlocked ? "DONE" : `${Math.round(a.pct)}%`}</span></div>
    </div>`).join("");
}

function renderShopTab(d) {
  const coins = d.profile.coins || 0;
  const pet = d.pet || { happiness: 80, owned_items: [], unlocked_species: ["cat"], equipped_cloth: "", equipped_toy: "", species: "cat" };
  const nameMap = { cat: "MOCHI THE KITTEN", shiro: "SHIRO THE PUP", kuro: "KURO THE KITTEN", kuromi: "KUROMI ★ EXCLUSIVE" };
  const pName = nameMap[pet.species] || "MOCHI THE KITTEN";
  const isKuromi = pet.species === "kuromi";
  document.getElementById("pet-shop-title").textContent = `${pName} // MOOD: ${pet.happiness}% · ${pet.pets_count || 0} INTERACTIONS`;
  const btnPet = document.querySelector('[data-pet-act="pet"]');
  const btnSnack = document.querySelector('[data-pet-act="snack"]');
  const btnRub = document.querySelector('[data-pet-act="rub"]');
  if (btnPet) btnPet.textContent = isKuromi ? "♥ SMILE & WAVE" : "♥ PET";
  if (btnSnack) btnSnack.textContent = isKuromi ? "♪ CUTE DANCE" : "🍪 SNACK";
  if (btnRub) btnRub.textContent = isKuromi ? "😉 WINK" : "✨ BELLY RUB";

  // Unlockable Pet Species Grid
  const unlockedSp = pet.unlocked_species || ["cat"];
  document.getElementById("pet-species-grid").innerHTML = (d.pet_species_catalog || []).map((sp) => {
    const isOwned = unlockedSp.includes(sp.id);
    const isAct = pet.species === sp.id;
    return `<div class="pet-item-card ${isAct ? "equipped" : ""}">
      <div class="pet-swatch" style="background:${sp.swatch}"></div>
      <strong style="font-size:15px">${esc(sp.name)}</strong>
      <div class="c-muted" style="font-size:12px;flex:1">${esc(sp.desc)}</div>
      <div class="reward-foot">
        <span class="reward-cost mono">${isOwned ? "UNLOCKED" : `${sp.cost} G / LV.${sp.unlock_level}`}</span>
        <button class="arc-btn btn-primary btn-mini btn-pet-species" data-sp="${sp.id}" ${(!isOwned && coins < sp.cost) ? "disabled" : ""}>${isAct ? "ACTIVE" : isOwned ? "USE" : "UNLOCK"}</button>
      </div>
    </div>`;
  }).join("");

  // Texture packs in Shop
  const texHtml = (d.textures || []).map((tx) => `<button class="arc-btn btn-mini tex-btn ${d.settings.texture_pack === tx.id ? "active" : ""}" data-tex="${tx.id}">${tx.name}</button>`).join("");
  document.getElementById("texture-pills-shop").innerHTML = texHtml;

  const owned = pet.owned_items || [];
  document.getElementById("pet-shop-grid").innerHTML = (d.pet_shop || []).map((item) => {
    const isOwned = owned.includes(item.id);
    const isEq = pet.equipped_cloth === item.id || pet.equipped_toy === item.id;
    return `<div class="pet-item-card ${isEq ? "equipped" : ""}">
      <div class="pet-swatch" style="background:${item.preview}"></div>
      <div style="display:flex;justify-content:space-between;align-items:center">
        <strong style="font-size:14px">${esc(item.name)}</strong>
        <span class="rarity-tag">${item.slot.toUpperCase()}</span>
      </div>
      <div class="c-muted" style="font-size:12px;flex:1">${esc(item.desc)}</div>
      <div class="reward-foot">
        <span class="reward-cost mono">${isOwned ? "OWNED" : `${item.cost} G`}</span>
        <button class="arc-btn btn-primary btn-mini btn-pet-item" data-pid="${item.id}" ${(!isOwned && coins < item.cost) ? "disabled" : ""}>${isEq ? "UNEQUIP" : isOwned ? "EQUIP" : "BUY"}</button>
      </div>
    </div>`;
  }).join("");

  document.getElementById("rewards-grid").innerHTML = (d.rewards || []).map((r) => `
    <div class="reward-card">
      <div class="reward-name">${esc(r.name)}</div>
      <div class="reward-desc">${esc(r.description)}</div>
      <div class="reward-foot">
        <span class="reward-cost mono">${r.cost} G</span>
        <div style="display:flex;gap:6px">${!r.builtin ? `<button class="arc-btn btn-mini btn-del-reward" data-rid="${esc(r.id)}">X</button>` : ""}<button class="arc-btn btn-primary btn-mini btn-redeem" data-rid="${esc(r.id)}" ${coins < r.cost ? "disabled" : ""}>BUY</button></div>
      </div>
    </div>`).join("");
  const unlocked = d.profile.unlocked_themes || [], active = d.settings.active_theme;
  document.getElementById("themes-grid").innerHTML = (d.themes || []).map((t) => {
    const owned = unlocked.includes(t.id), isAct = active === t.id;
    return `<div class="theme-card ${isAct ? "active" : ""}" data-tid="${t.id}"><div class="theme-swatches">${t.preview.map((c) => `<span style="background:${c}"></span>`).join("")}</div><div class="theme-name">${esc(t.name)}</div><div class="theme-btn-lbl">${isAct ? "EQUIPPED" : owned ? "USE" : `${t.cost} G`}</div></div>`;
  }).join("");
  const reds = d.redemptions || [];
  document.getElementById("redemptions-list").innerHTML = reds.length
    ? reds.map((r) => `<div class="redemption-row"><span>${esc(r.reward_name)}</span><span class="c-gold">-${r.cost}G</span><span class="c-muted">${esc(r.redeemed_at.replace("T", " ").slice(0, 16))}</span></div>`).join("")
    : `<div class="c-muted">No purchases yet.</div>`;
}

function renderHistoryTab(d) {
  const hist = d.history || [];
  const maxTot = Math.max(60, ...hist.map((x) => x.productive_sec + x.neutral_sec + x.unproductive_sec + x.idle_sec));
  document.getElementById("chart-7d").innerHTML = hist.map((day) => {
    const tot = day.productive_sec + day.neutral_sec + day.unproductive_sec + day.idle_sec;
    const p = (v) => `${(v / maxTot) * 100}%`;
    return `<div class="chart-col"><div class="chart-val mono">${fmtShort(tot)}</div><div class="chart-stack"><div class="stack-seg idle" style="height:${p(day.idle_sec)}"></div><div class="stack-seg unprod" style="height:${p(day.unproductive_sec)}"></div><div class="stack-seg neut" style="height:${p(day.neutral_sec)}"></div><div class="stack-seg prod" style="height:${p(day.productive_sec)}"></div></div><div class="chart-day">${day.label}</div></div>`;
  }).join("");
  const phist = d.pomodoro_history || [];
  const pChart = document.getElementById("chart-pomo-7d");
  if (pChart) {
    const maxP = Math.max(1, ...phist.map((x) => x.completed || 0));
    const totP = phist.reduce((acc, x) => acc + (x.completed || 0), 0);
    const sumEl = document.getElementById("pomo-week-summary");
    if (sumEl) sumEl.textContent = `${totP} sprint${totP === 1 ? "" : "s"}`;
    pChart.innerHTML = phist.map((day) => {
      const h = `${((day.completed || 0) / maxP) * 100}%`;
      return `<div class="chart-col" title="${day.completed} completed (${day.minutes}m, +${Math.round(day.xp)} XP)"><div class="chart-val mono">${day.completed || 0}</div><div class="chart-stack"><div class="stack-seg prod" style="height:${h}"></div></div><div class="chart-day">${day.label}</div></div>`;
    }).join("");
  }
  const pomoToday = d.pomodoro || { completed_today: 0, penalties_today: 0 };
  const pDone = Number(pomoToday.completed_today || 0);
  const pPen = Number(pomoToday.penalties_today || 0);
  renderDonutSvg(document.getElementById("pomo-pie-svg"), [
    { val: pDone, color: "var(--good)" },
    { val: pPen, color: "var(--danger)" },
  ]);
  const pCenter = document.getElementById("pomo-pie-center");
  if (pCenter) pCenter.textContent = `${pDone}/${pDone + pPen}`;
  const pLeg = document.getElementById("pomo-pie-legend");
  if (pLeg) {
    pLeg.innerHTML = `<span class="pie-leg-item"><i class="pie-swatch" style="background:var(--good)"></i>DONE: ${pDone}</span><span class="pie-leg-item"><i class="pie-swatch" style="background:var(--danger)"></i>PENALTIES: ${pPen}</span>`;
  }
  renderXpSparkline(document.getElementById("xp-spark-svg"), hist);
  const p = d.profile;
  document.getElementById("lifetime-stats").innerHTML = `
    <div class="life-box"><div class="life-lbl">TOTAL FOCUS</div><div class="life-val">${fmtShort(p.total_productive_sec)}</div></div>
    <div class="life-box"><div class="life-lbl">TOTAL AFK</div><div class="life-val c-danger">${fmtShort(p.total_idle_sec)}</div></div>
    <div class="life-box"><div class="life-lbl">BEST COMBO</div><div class="life-val c-gold">${fmtShort(p.best_focus_streak_sec)}</div></div>
    <div class="life-box"><div class="life-lbl">BEST STREAK</div><div class="life-val c-good">${p.best_streak_days}d</div></div>
    <div class="life-box"><div class="life-lbl">TOTAL XP</div><div class="life-val">${Math.round(p.total_xp)}</div></div>
    <div class="life-box"><div class="life-lbl">RUNS</div><div class="life-val">${p.sessions_completed}</div></div>`;
  const sessions = d.sessions || [];
  document.getElementById("sessions-list").innerHTML = sessions.length
    ? sessions.map((s) => `<div class="session-row"><span>${esc((s.ended_at || "").replace("T", " ").slice(5, 16))}</span><span class="c-good">${fmtShort(s.productive_sec)}</span><span class="c-danger">${fmtShort(s.idle_sec)} AFK</span><span class="c-gold">+${Math.round(s.xp_earned)}XP</span></div>`).join("")
    : `<div class="empty-state">Toggle CHILL mode to log your first run summary.</div>`;
}

let configInit = false;
function syncConfigForm(d) {
  const s = d.settings;
  const idleVal = Number(s.idle_threshold_sec || 10);
  document.getElementById("cfg-idle-readout").textContent = `${idleVal} sec`;
  document.querySelectorAll(".preset-btn").forEach((b) => b.classList.toggle("active", Number(b.dataset.sec) === idleVal));
  document.getElementById("cfg-widget").checked = Boolean(s.widget_enabled);
  document.getElementById("cfg-pet-enabled").checked = Boolean(s.pet_enabled !== false);
  const petSndEl = document.getElementById("cfg-pet-sound");
  if (petSndEl) petSndEl.checked = Boolean(s.pet_sound_enabled !== false);
  const petAmbEl = document.getElementById("cfg-pet-ambient");
  if (petAmbEl) petAmbEl.checked = Boolean(s.pet_ambient_sound !== false);
  const ctEl = document.getElementById("cfg-widget-ct");
  if (ctEl) ctEl.checked = Boolean(s.widget_click_through);
  const popPosEl = document.getElementById("cfg-popup-pos");
  if (popPosEl) popPosEl.value = s.popup_position || "top_center";
  const pnEl = document.getElementById("cfg-pomo-neutral");
  if (pnEl) pnEl.checked = Boolean(s.pomo_count_neutral);
  const incEl = document.getElementById("cfg-pause-incognito");
  if (incEl) incEl.checked = s.pause_on_incognito !== false;
  const petVol = Number(s.pet_volume ?? 75);
  const petVolReadout = document.getElementById("cfg-pet-vol-readout");
  if (petVolReadout) petVolReadout.textContent = `${petVol}%`;
  document.getElementById("cfg-pet-species").value = (d.pet && d.pet.species) || s.pet_species || "cat";
  document.getElementById("cfg-roam-readout").textContent = `${s.pet_roam_pct ?? 20}%`;
  const qScale = Number(s.widget_quote_scale ?? 100);
  const qScaleOut = document.getElementById("cfg-qscale-readout");
  if (qScaleOut) qScaleOut.textContent = `${qScale}%`;
  const pW = Number(s.pomo_work_min ?? 50);
  const pB = Number(s.pomo_break_min ?? 10);
  const pWOut = document.getElementById("cfg-pomo-work-readout");
  if (pWOut) pWOut.textContent = `${pW} min`;
  const pBOut = document.getElementById("cfg-pomo-brk-readout");
  if (pBOut) pBOut.textContent = `${pB} min`;
  const pPenMin = Number(s.pomo_afk_penalty_min ?? 1);
  const pPenOut = document.getElementById("cfg-pomo-pen-readout");
  if (pPenOut) pPenOut.textContent = `${pPenMin} min`;
  const pPrev = document.getElementById("cfg-pomo-preview");
  if (pPrev) {
    const xpEst = Math.round(90 * Math.pow(pW / 25, 1.68));
    pPrev.textContent = `${pW}m → +${xpEst} XP`;
  }
  document.querySelectorAll(".pomo-preset").forEach((b) => b.classList.toggle("active", Number(b.dataset.pmin) === pW));
  renderBlacklistUI(s.blacklisted_apps || []);
  const texCfg = document.getElementById("texture-pills-cfg");
  if (texCfg) texCfg.innerHTML = (d.textures || []).map((tx) => `<button class="arc-btn btn-mini tex-btn ${s.texture_pack === tx.id ? "active" : ""}" data-tex="${tx.id}">${tx.name}</button>`).join("");

  // Developer Mode UI state
  const isDev = Boolean(s.dev_mode);
  document.getElementById("dev-status-badge").textContent = isDev ? `DEV: ${(s.dev_user || "ON").toUpperCase()}` : "LOCKED";
  document.getElementById("dev-locked-view").classList.toggle("hidden", isDev);
  document.getElementById("dev-unlocked-view").classList.toggle("hidden", !isDev);

  // Sync mascot dropdown dynamically so Kuromi ONLY shows for Tirtho & Adrija!
  const spSel = document.getElementById("cfg-pet-species");
  const spCat = d.pet_species_catalog || [];
  if (spCat.length && spSel.options.length !== spCat.length) {
    spSel.innerHTML = spCat.map((p) => `<option value="${esc(p.id)}">${esc(p.name)}</option>`).join("");
  }
  spSel.value = (d.pet && d.pet.species) || s.pet_species || "cat";

  const monSel = document.getElementById("cfg-primary-monitor");
  const mons = (d.live && d.live.monitors) || [];
  if (mons.length && monSel.options.length !== mons.length + 1) {
    monSel.innerHTML = `<option value="">Auto-detect Windows Primary Monitor</option>` + mons.map((m) => `<option value="${esc(m.device)}">${m.label} (${m.width}×${m.height})${m.is_primary ? " — Primary" : ""}</option>`).join("");
  }
  if (configInit) return;
  configInit = true;
  document.getElementById("cfg-idle-slider").value = Math.min(300, idleVal);
  document.getElementById("cfg-idle-input").value = idleVal;
  document.getElementById("cfg-retro-idle").checked = Boolean(s.retroactive_idle);
  document.getElementById("cfg-widget-cat").checked = Boolean(s.widget_cat !== false);
  document.getElementById("cfg-widget-quotes").checked = Boolean(s.widget_quotes !== false);
  const qScSlider = document.getElementById("cfg-qscale-slider");
  if (qScSlider) qScSlider.value = s.widget_quote_scale ?? 100;
  const pWSlider = document.getElementById("cfg-pomo-work-slider");
  if (pWSlider) pWSlider.value = s.pomo_work_min ?? 50;
  const pBSlider = document.getElementById("cfg-pomo-brk-slider");
  if (pBSlider) pBSlider.value = s.pomo_break_min ?? 10;
  const pPenSlider = document.getElementById("cfg-pomo-pen-slider");
  if (pPenSlider) pPenSlider.value = s.pomo_afk_penalty_min ?? 1;
  document.getElementById("cfg-widget-spotify").checked = Boolean(s.widget_spotify !== false);
  document.getElementById("cfg-desktop-popups").checked = Boolean(s.desktop_popups !== false);
  document.getElementById("cfg-close-tray").checked = Boolean(s.close_to_tray !== false);
  document.getElementById("cfg-online-quotes").checked = Boolean(s.fetch_online_quotes !== false);
  document.getElementById("cfg-quote-int").value = Number(s.quote_interval_sec || 25);
  document.getElementById("cfg-monitor-mode").value = s.monitor_mode || "primary_only";
  monSel.value = s.primary_monitor_device || "";
  document.getElementById("cfg-ignore-self").checked = !s.track_self;
  document.getElementById("cfg-goal-slider").value = s.daily_goal_minutes || 180;
  document.getElementById("cfg-goal-input").value = s.daily_goal_minutes || 180;
  document.getElementById("cfg-sound").checked = Boolean(s.sound_enabled);
  const petVolSlider = document.getElementById("cfg-pet-vol-slider");
  if (petVolSlider) petVolSlider.value = s.pet_volume ?? 75;
  document.getElementById("cfg-scanlines").checked = Boolean(s.scanlines_enabled);
  document.getElementById("cfg-start-work").checked = Boolean(s.start_in_work_mode);
  document.getElementById("cfg-notifs").checked = Boolean(s.notifications_enabled);
  document.getElementById("cfg-roam-slider").value = s.pet_roam_pct ?? 20;
  const cc = s.custom_colors || {};
  ["bg", "bg2", "panel", "header", "accent", "text", "good", "gold"].forEach((k) => {
    const el = document.getElementById(`clr-${k}`);
    if (el && cc[k]) el.value = cc[k];
  });
}

function renderBlacklistUI(list) {
  const arr = Array.isArray(list) ? list.map((x) => String(x).toLowerCase()) : [];
  const chips = document.getElementById("blacklist-chips");
  if (chips) {
    chips.innerHTML = arr.length
      ? arr.map((app) => `<span class="bl-chip mono">${esc(app)}<button type="button" data-bl-rm="${esc(app)}" title="Remove">×</button></span>`).join("")
      : `<span class="c-muted" style="font-size:11px">No blacklisted apps yet.</span>`;
  }
  document.querySelectorAll(".bl-quick").forEach((b) => {
    b.classList.toggle("active", arr.includes(String(b.dataset.bl).toLowerCase()));
  });
}

async function saveSetting(patch, msg) {
  const res = await callApi("update_settings", patch);
  if (res && res.ok && state.data) {
    state.data.settings = res.settings;
    applyPanelVisibility(res.settings);
    syncConfigForm(state.data);
    if (msg) showToast({ kicker: "SAVED", title: msg, duration: 1800 });
  }
}

function switchTab(tab) {
  state.activeTab = tab;
  SFX.click();
  document.querySelectorAll(".nav-tab").forEach((t) => t.classList.toggle("active", t.dataset.tab === tab));
  document.querySelectorAll(".tab-panel").forEach((p) => p.classList.toggle("active", p.id === `tab-${tab}`));
  if (state.data) renderAll(state.data);
}

async function poll() {
  if (state.polling) return;
  state.polling = true;
  try {
    const data = await callApi("get_state");
    if (data) renderAll(data);
  } catch (e) { console.error(e); } finally { state.polling = false; }
}

function bindEvents() {
  document.querySelectorAll(".nav-tab").forEach((b) => b.addEventListener("click", () => switchTab(b.dataset.tab)));
  document.querySelectorAll("[data-nav-jump]").forEach((b) => b.addEventListener("click", () => switchTab(b.dataset.navJump)));

  // Hideable panel chips & close X buttons
  document.querySelectorAll(".chip-tgl[data-panel]").forEach((btn) => {
    btn.addEventListener("click", () => {
      SFX.click();
      const key = btn.dataset.panel;
      const cur = state.data && state.data.settings ? state.data.settings[key] !== false : true;
      saveSetting({ [key]: !cur });
    });
  });
  document.getElementById("btn-reset-layout").addEventListener("click", () => {
    localStorage.removeItem("grindos_board_order");
    localStorage.removeItem("grindos_board_sizes");
    localStorage.removeItem("grindos_tab_size");
    location.reload();
  });
  document.querySelectorAll("[data-hide-panel]").forEach((btn) => {
    btn.addEventListener("click", () => { SFX.click(); saveSetting({ [btn.dataset.hidePanel]: false }); });
  });

  // Spotify media buttons
  document.querySelectorAll("[data-media]").forEach((btn) => {
    btn.addEventListener("click", () => { SFX.click(); callApi("media_control", btn.dataset.media); });
  });

  // Quotes
  document.getElementById("btn-next-quote").addEventListener("click", async () => {
    SFX.click();
    const q = await callApi("next_quote");
    if (q) typeQuote(q.speaker, q.text);
  });
  const doFetchQuotes = async () => {
    SFX.coin();
    await callApi("fetch_quotes");
    showToast({ kicker: "QUOTES", title: "Fetching fresh quotes from the web!", desc: "Will auto-merge & cache offline." });
  };
  document.getElementById("btn-fetch-quotes").addEventListener("click", doFetchQuotes);
  document.getElementById("btn-fetch-quotes-cfg").addEventListener("click", doFetchQuotes);

  // Header controls
  document.getElementById("btn-pet-toggle").addEventListener("click", async () => {
    SFX.click();
    const res = await callApi("toggle_pet", null);
    if (res && res.ok) { showToast({ kicker: "PET", title: res.pet_enabled ? "Desktop pet active!" : "Desktop pet hidden" }); poll(); }
  });
  document.getElementById("btn-widget-toggle").addEventListener("click", async () => {
    SFX.click();
    const res = await callApi("toggle_widget", null);
    if (res && res.ok) { showToast({ kicker: "MINI HUD", title: res.widget_enabled ? "Overlay ON — Drag & resize corner!" : "Overlay Hidden" }); poll(); }
  });
  document.getElementById("btn-sound").addEventListener("click", async () => {
    const next = !state.soundEnabled; state.soundEnabled = next;
    if (next) SFX.click();
    await saveSetting({ sound_enabled: next });
    document.getElementById("cfg-sound").checked = next;
    document.getElementById("sound-icon").textContent = next ? "SFX" : "MUTE";
  });
  document.getElementById("btn-mode-toggle").addEventListener("click", async () => {
    const res = await callApi("toggle_work_mode", null);
    if (!res) return;
    if (res.work_mode) { SFX.toggleOn(); showToast({ kicker: "LOCKED", title: "Tracking Started" }); }
    else {
      SFX.toggleOff();
      if (res.summary && res.summary.productive_sec + res.summary.idle_sec >= 5) {
        document.getElementById("sum-grade").textContent = res.summary.grade || "C";
        document.getElementById("sum-prod").textContent = fmtMMSS(res.summary.productive_sec);
        document.getElementById("sum-idle").textContent = fmtMMSS(res.summary.idle_sec);
        document.getElementById("sum-xp").textContent = `+${Math.round(res.summary.xp_earned)}`;
        document.getElementById("sum-coins").textContent = `+${Math.round(res.summary.coins_earned)}`;
        document.getElementById("sum-focus").textContent = `${res.summary.focus_pct}%`;
        document.getElementById("sum-app").textContent = res.summary.top_app || "—";
        document.getElementById("summary-modal").classList.remove("hidden");
        FX.burst(window.innerWidth * 0.5, window.innerHeight * 0.35, 32);
      } else showToast({ kicker: "CHILL MODE", title: "Tracking Paused" });
    }
    poll();
  });

  const closeModal = () => document.getElementById("summary-modal").classList.add("hidden");
  document.getElementById("sum-btn-chill").addEventListener("click", () => { SFX.click(); closeModal(); });
  document.getElementById("sum-btn-resume").addEventListener("click", async () => { SFX.toggleOn(); closeModal(); await callApi("toggle_work_mode", true); poll(); });
  document.getElementById("sum-btn-quit").addEventListener("click", () => callApi("quit_app"));
  document.getElementById("btn-quit").addEventListener("click", () => callApi("quit_app"));
  document.getElementById("btn-quit-cfg").addEventListener("click", () => callApi("quit_app"));

  document.getElementById("btn-peek-mon1").addEventListener("click", async () => {
    SFX.click();
    const res = await callApi("peek_monitor");
    if (res && res.ok && res.image) { document.getElementById("peek-img").src = res.image; document.getElementById("peek-drawer").classList.remove("hidden"); }
    else showToast({ kicker: "ERROR", title: "Could not capture Monitor 1", kind: "idle" });
  });
  document.getElementById("btn-close-peek").addEventListener("click", () => document.getElementById("peek-drawer").classList.add("hidden"));

  document.getElementById("apps-search").addEventListener("input", () => state.data && renderAppsTab(state.data));
  document.getElementById("apps-filter").addEventListener("change", () => state.data && renderAppsTab(state.data));
  document.getElementById("apps-full-list").addEventListener("click", async (e) => {
    const btn = e.target.closest(".cat-btn");
    if (btn) {
      e.stopPropagation();
      SFX.click();
      await callApi("set_app_category", btn.dataset.key, btn.dataset.proc, btn.dataset.site, btn.dataset.name, btn.dataset.cat);
      poll();
      return;
    }
    const row = e.target.closest("[data-toggle-browser]");
    if (row) {
      const k = row.dataset.toggleBrowser;
      if (state.expandedBrowsers.has(k)) state.expandedBrowsers.delete(k);
      else state.expandedBrowsers.add(k);
      SFX.click();
      if (state.data) renderAppsTab(state.data);
    }
  });

  document.getElementById("quests-grid").addEventListener("click", async (e) => {
    const btn = e.target.closest(".btn-claim-quest"); if (!btn || btn.disabled) return;
    const res = await callApi("claim_quest", btn.dataset.qid);
    if (res && res.ok) { SFX.coin(); showToast({ kicker: "QUEST CLEAR", title: `+${res.xp} XP · +${res.coins} G`, kind: "achievement" }); poll(); }
  });

  document.getElementById("rewards-grid").addEventListener("click", async (e) => {
    const del = e.target.closest(".btn-del-reward");
    if (del) { await callApi("delete_custom_reward", del.dataset.rid); poll(); return; }
    const btn = e.target.closest(".btn-redeem"); if (!btn || btn.disabled) return;
    const res = await callApi("redeem_reward", btn.dataset.rid);
    if (res && res.ok) { SFX.coin(); showToast({ kicker: "PURCHASED", title: res.name, desc: `-${res.cost} G`, kind: "combo" }); poll(); }
  });

  document.getElementById("custom-reward-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const res = await callApi("add_custom_reward", document.getElementById("rw-name").value, document.getElementById("rw-desc").value, Number(document.getElementById("rw-cost").value || 50), "gift");
    if (res && res.ok) { SFX.click(); e.target.reset(); document.getElementById("rw-cost").value = 50; poll(); }
  });

  document.getElementById("pet-species-grid").addEventListener("click", async (e) => {
    const btn = e.target.closest(".btn-pet-species"); if (!btn || btn.disabled) return;
    const res = await callApi("unlock_or_equip_pet_species", btn.dataset.sp);
    if (res && res.ok) {
      SFX.coin();
      showToast({ kicker: "PET", title: `${res.action === "unlocked" ? "Unlocked" : "Equipped"} ${res.pet.name}!`, kind: "achievement" });
      poll();
    } else if (res) { SFX.idle(); showToast({ kicker: "LOCKED", title: res.error, kind: "idle" }); }
  });

  // Texture packs (delegated for both Shop and Options!)
  document.body.addEventListener("click", async (e) => {
    const btn = e.target.closest(".tex-btn");
    if (!btn) return;
    SFX.click();
    document.documentElement.setAttribute("data-texture", btn.dataset.tex);
    await saveSetting({ texture_pack: btn.dataset.tex }, `Texture: ${btn.textContent}`);
    poll();
  });

  document.getElementById("pet-shop-grid").addEventListener("click", async (e) => {
    const btn = e.target.closest(".btn-pet-item"); if (!btn || btn.disabled) return;
    const res = await callApi("buy_or_equip_pet_item", btn.dataset.pid);
    if (res && res.ok) {
      SFX.coin();
      const verb = res.action === "bought" ? "Bought & equipped" : res.action === "equipped" ? "Equipped" : "Unequipped";
      showToast({ kicker: "PET SHOP", title: `${verb} ${res.item.name}!`, kind: "combo" });
      poll();
    } else if (res) { SFX.idle(); showToast({ kicker: "GOLD", title: res.error, kind: "idle" }); }
  });
  document.querySelectorAll("[data-pet-act]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      SFX.coin();
      await callApi("interact_pet", btn.dataset.petAct);
      poll();
    });
  });

  document.getElementById("themes-grid").addEventListener("click", async (e) => {
    const card = e.target.closest(".theme-card"); if (!card) return;
    const res = await callApi("select_theme", card.dataset.tid);
    if (res && res.ok) { SFX.coin(); document.documentElement.setAttribute("data-theme", res.theme_id); poll(); }
    else if (res) { SFX.idle(); showToast({ kicker: "LOCKED", title: res.error, kind: "idle" }); }
  });

  document.getElementById("btn-export-csv").addEventListener("click", async () => {
    const res = await callApi("export_csv");
    if (res && res.ok) { SFX.coin(); showToast({ kicker: "EXPORTED", title: "Saved CSV", desc: res.path }); }
  });

  const applyIdle = async (val) => {
    const v = Math.max(3, Math.min(600, Math.round(Number(val) || 10)));
    document.getElementById("cfg-idle-slider").value = Math.min(300, v);
    document.getElementById("cfg-idle-input").value = v;
    document.getElementById("cfg-idle-readout").textContent = `${v} sec`;
    await saveSetting({ idle_threshold_sec: v }, `Idle timeout: ${v}s`);
  };
  document.getElementById("idle-presets").addEventListener("click", (e) => { const b = e.target.closest(".preset-btn"); if (b) { SFX.click(); applyIdle(b.dataset.sec); } });
  document.getElementById("cfg-idle-slider").addEventListener("input", (e) => { document.getElementById("cfg-idle-input").value = e.target.value; document.getElementById("cfg-idle-readout").textContent = `${e.target.value} sec`; });
  document.getElementById("cfg-idle-slider").addEventListener("change", (e) => applyIdle(e.target.value));
  document.getElementById("cfg-idle-input").addEventListener("change", (e) => applyIdle(e.target.value));

  document.getElementById("cfg-retro-idle").addEventListener("change", (e) => saveSetting({ retroactive_idle: e.target.checked }));
  document.getElementById("cfg-pet-enabled").addEventListener("change", (e) => callApi("toggle_pet", e.target.checked).then(poll));
  document.getElementById("cfg-pet-sound").addEventListener("change", (e) => saveSetting({ pet_sound_enabled: e.target.checked }, e.target.checked ? "Pet sounds ON" : "Pet sounds MUTED"));
  const petAmbIn = document.getElementById("cfg-pet-ambient");
  if (petAmbIn) petAmbIn.addEventListener("change", (e) => saveSetting({ pet_ambient_sound: e.target.checked }, e.target.checked ? "Ambient chatter ON" : "Ambient chatter OFF"));
  const ctIn = document.getElementById("cfg-widget-ct");
  if (ctIn) ctIn.addEventListener("change", (e) => saveSetting({ widget_click_through: e.target.checked }, e.target.checked ? "Widget click-through ON" : "Widget click-through OFF"));
  const popPosIn = document.getElementById("cfg-popup-pos");
  if (popPosIn) popPosIn.addEventListener("change", (e) => saveSetting({ popup_position: e.target.value }, "Popup corner updated"));
  const pnIn = document.getElementById("cfg-pomo-neutral");
  if (pnIn) pnIn.addEventListener("change", (e) => saveSetting({ pomo_count_neutral: e.target.checked }, e.target.checked ? "Chill sprint rule ON" : "Strict sprint rule ON"));

  // Update pill re-opens full-screen seamless updater modal + modal & manual check buttons
  const updBtn = document.getElementById("btn-update-pill");
  if (updBtn) updBtn.addEventListener("click", () => {
    SFX.click();
    state.updateDismissed = false;
    if (state.data && state.data.live) syncUpdateModal(state.data.live.update_info, state.data.live.update_state);
  });
  const updNow = document.getElementById("btn-upd-now");
  if (updNow) updNow.addEventListener("click", async () => {
    SFX.toggleOn();
    state.updateDismissed = false;
    updNow.disabled = true;
    const res = await callApi("start_update");
    if (res && !res.ok) {
      updNow.disabled = false;
      showToast({ kicker: "UPDATE ERROR", title: res.error || "Could not start update", kind: "idle", duration: 6000 });
    }
    poll();
  });
  const updLater = document.getElementById("btn-upd-later");
  if (updLater) updLater.addEventListener("click", () => {
    SFX.click();
    state.updateDismissed = true;
    const m = document.getElementById("update-modal");
    if (m) m.classList.add("hidden");
  });
  const updGh = document.getElementById("btn-upd-github");
  if (updGh) updGh.addEventListener("click", () => {
    const url = (state.data && state.data.live && state.data.live.update_info && state.data.live.update_info.url) || "https://github.com/Teeertho/GrindOS/releases/latest";
    callApi("open_url", url);
  });
  const checkUpdBtn = document.getElementById("btn-check-updates");
  if (checkUpdBtn) checkUpdBtn.addEventListener("click", async () => {
    SFX.click();
    checkUpdBtn.disabled = true;
    const oldTxt = checkUpdBtn.textContent;
    checkUpdBtn.textContent = "CHECKING...";
    const res = await callApi("check_update_now");
    checkUpdBtn.disabled = false;
    checkUpdBtn.textContent = oldTxt;
    const info = res && res.update_info;
    if (info && info.available) {
      SFX.achievement();
      state.updateDismissed = false;
      syncUpdateModal(info, { status: "idle", progress: 0, downloaded_mb: 0, total_mb: 0, error: "" });
    } else if (res && res.ok) {
      showToast({ kicker: "UP TO DATE", title: `GrindOS v${(info && info.current_version) || "2.2.0"} is the latest!`, kind: "combo" });
    } else {
      showToast({ kicker: "UPDATE CHECK", title: "Could not reach GitHub", kind: "idle" });
    }
    poll();
  });

  const qCmd = document.getElementById("quick-cmd-bar");
  if (qCmd) {
    qCmd.addEventListener("click", async (e) => {
      const pm = e.target.closest(".q-pomo");
      if (pm) { SFX.click(); await saveSetting({ pomo_work_min: Number(pm.dataset.qp) }, `Sprint: ${pm.dataset.qp}m`); poll(); return; }
      const brk = e.target.closest(".q-brk");
      if (brk) { SFX.click(); await saveSetting({ pomo_break_min: Number(brk.dataset.qb) }, `Break: ${brk.dataset.qb}m`); poll(); return; }
      const idl = e.target.closest(".q-idle");
      if (idl) { SFX.click(); await saveSetting({ idle_threshold_sec: Number(idl.dataset.qi) }, `AFK limit: ${idl.dataset.qi}s`); poll(); return; }
    });
  }
  const pPenIn = document.getElementById("cfg-pomo-pen-slider");
  if (pPenIn) {
    pPenIn.addEventListener("input", (e) => { document.getElementById("cfg-pomo-pen-readout").textContent = `${e.target.value} min`; });
    pPenIn.addEventListener("change", (e) => saveSetting({ pomo_afk_penalty_min: Number(e.target.value) }, `Pomodoro AFK penalty: ${e.target.value} min`));
  }
  const qBtnCt = document.getElementById("q-btn-ct");
  if (qBtnCt) qBtnCt.addEventListener("click", async () => {
    const cur = Boolean(state.data && state.data.settings && state.data.settings.widget_click_through);
    await saveSetting({ widget_click_through: !cur }, !cur ? "Widget click-through ON" : "Widget click-through OFF");
    poll();
  });
  const qBtnAmb = document.getElementById("q-btn-amb");
  if (qBtnAmb) qBtnAmb.addEventListener("click", async () => {
    const cur = state.data && state.data.settings ? state.data.settings.pet_ambient_sound !== false : true;
    await saveSetting({ pet_ambient_sound: !cur }, !cur ? "Ambient chatter ON" : "Ambient chatter OFF");
    poll();
  });

  // One-click Blacklist directly from Monitor Radar!
  const radarWrap = document.getElementById("radar-wrap");
  if (radarWrap) {
    radarWrap.addEventListener("click", async (e) => {
      const win = e.target.closest("[data-radar-proc]");
      if (!win || !win.dataset.radarProc) return;
      SFX.click();
      const res = await callApi("toggle_blacklist_app", win.dataset.radarProc);
      if (res && res.ok) {
        showToast({ kicker: "BLACKLIST", title: `${res.action === "added" ? "Blocked" : "Unblocked"} ${res.target}`, kind: res.action === "added" ? "idle" : "combo" });
        poll();
      }
    });
  }

  // Categorized Options Sub-tabs
  const applyOptCat = (cat) => {
    document.querySelectorAll("#opt-subtabs [data-ocat]").forEach((b) => b.classList.toggle("active", b.dataset.ocat === cat));
    document.querySelectorAll("#config-grid [data-opt-cat]").forEach((card) => {
      card.classList.toggle("hidden", card.dataset.optCat !== cat);
    });
  };
  const optTabs = document.getElementById("opt-subtabs");
  if (optTabs) {
    optTabs.addEventListener("click", (e) => {
      const b = e.target.closest("[data-ocat]");
      if (b) { SFX.click(); applyOptCat(b.dataset.ocat); }
    });
    applyOptCat("tracking");
  }

  // First-run 15-second onboarding modal
  let obPomo = 50, obIdle = 10;
  document.querySelectorAll(".ob-pomo").forEach((b) => b.addEventListener("click", () => {
    obPomo = Number(b.dataset.val);
    document.querySelectorAll(".ob-pomo").forEach((x) => x.classList.toggle("active", x === b));
  }));
  document.querySelectorAll(".ob-idle").forEach((b) => b.addEventListener("click", () => {
    obIdle = Number(b.dataset.val);
    document.querySelectorAll(".ob-idle").forEach((x) => x.classList.toggle("active", x === b));
  }));
  const obFinish = document.getElementById("btn-ob-finish");
  if (obFinish) obFinish.addEventListener("click", async () => {
    SFX.achievement();
    const monMode = document.getElementById("ob-mon-mode").value;
    await saveSetting({ pomo_work_min: obPomo, idle_threshold_sec: obIdle, monitor_mode: monMode, onboarding_done: true }, "Setup complete!");
    document.getElementById("onboarding-modal").classList.add("hidden");
    poll();
  });
  document.getElementById("cfg-pet-vol-slider").addEventListener("input", (e) => {
    document.getElementById("cfg-pet-vol-readout").textContent = `${e.target.value}%`;
  });
  document.getElementById("cfg-pet-vol-slider").addEventListener("change", (e) => {
    const v = Number(e.target.value);
    saveSetting({ pet_volume: v }, `Pet volume: ${v}%`);
  });
  document.getElementById("btn-test-pet-sfx").addEventListener("click", () => callApi("test_pet_sound", "pet"));
  document.getElementById("cfg-roam-slider").addEventListener("input", (e) => {
    document.getElementById("cfg-roam-readout").textContent = `${e.target.value}%`;
  });
  document.getElementById("cfg-roam-slider").addEventListener("change", (e) => saveSetting({ pet_roam_pct: Number(e.target.value) }, `Pet play radius: ${e.target.value}%`));
  document.getElementById("cfg-pet-species").addEventListener("change", async (e) => {
    const res = await callApi("unlock_or_equip_pet_species", e.target.value);
    if (res && !res.ok) {
      SFX.idle();
      showToast({ kicker: "LOCKED PET", title: res.error, kind: "idle" });
    } else { SFX.click(); }
    poll();
  });

  // Password-protected Developer Mode
  const tryUnlockDev = async () => {
    const pw = document.getElementById("dev-password-input").value;
    const res = await callApi("unlock_dev_mode", pw);
    if (res && res.ok) {
      SFX.achievement();
      document.getElementById("dev-password-input").value = "";
      showToast({ kicker: res.user === "adrija" ? "EASTER EGG!" : "DEV MODE", title: res.msg || "Unlocked!", kind: "achievement", duration: 5000 });
      poll();
    } else {
      SFX.idle();
      showToast({ kicker: "ACCESS DENIED", title: (res && res.error) || "Wrong password", kind: "idle" });
    }
  };
  document.getElementById("btn-dev-unlock").addEventListener("click", tryUnlockDev);
  document.getElementById("dev-password-input").addEventListener("keydown", (e) => { if (e.key === "Enter") tryUnlockDev(); });
  document.getElementById("dev-unlocked-view").addEventListener("click", async (e) => {
    const btn = e.target.closest("[data-dev]"); if (!btn) return;
    const res = await callApi("dev_action", btn.dataset.dev);
    if (res && res.ok) {
      SFX.coin();
      showToast({ kicker: "DEV MODE", title: res.msg || "Done!", kind: "combo" });
      poll();
    }
  });
  document.getElementById("btn-apply-colors").addEventListener("click", async () => {
    const colors = {};
    ["bg", "bg2", "panel", "header", "accent", "text", "good", "gold"].forEach((k) => { colors[k] = document.getElementById(`clr-${k}`).value; });
    await callApi("save_custom_colors", colors);
    SFX.coin();
    showToast({ kicker: "PALETTE", title: "Custom colors applied!" });
    poll();
  });
  document.getElementById("btn-reset-colors").addEventListener("click", async () => {
    await saveSetting({ active_theme: "pastel_pop", custom_colors: {} }, "Reset to Pastel Pop!");
    poll();
  });
  document.getElementById("cfg-widget").addEventListener("change", (e) => callApi("toggle_widget", e.target.checked).then(poll));
  document.getElementById("cfg-widget-cat").addEventListener("change", (e) => saveSetting({ widget_cat: e.target.checked }, e.target.checked ? "Widget cat ON" : "Widget cat OFF"));
  document.getElementById("cfg-widget-quotes").addEventListener("change", (e) => saveSetting({ widget_quotes: e.target.checked }, e.target.checked ? "Overlay quotes ON" : "Overlay quotes OFF"));
  document.getElementById("cfg-qscale-slider").addEventListener("input", (e) => {
    document.getElementById("cfg-qscale-readout").textContent = `${e.target.value}%`;
  });
  document.getElementById("cfg-qscale-slider").addEventListener("change", (e) => {
    saveSetting({ widget_quote_scale: Number(e.target.value) }, `Widget quote scale: ${e.target.value}%`);
  });
  const setPomoWork = (v) => {
    const m = Math.max(25, Math.min(120, Math.round(Number(v) || 50)));
    document.getElementById("cfg-pomo-work-slider").value = m;
    document.getElementById("cfg-pomo-work-readout").textContent = `${m} min`;
    document.getElementById("cfg-pomo-preview").textContent = `${m}m → +${Math.round(90 * Math.pow(m / 25, 1.68))} XP`;
    saveSetting({ pomo_work_min: m }, `Pomodoro sprint: ${m} min`);
  };
  document.getElementById("cfg-pomo-work-slider").addEventListener("input", (e) => {
    const m = Number(e.target.value);
    document.getElementById("cfg-pomo-work-readout").textContent = `${m} min`;
    document.getElementById("cfg-pomo-preview").textContent = `${m}m → +${Math.round(90 * Math.pow(m / 25, 1.68))} XP`;
  });
  document.getElementById("cfg-pomo-work-slider").addEventListener("change", (e) => setPomoWork(e.target.value));
  document.getElementById("pomo-work-presets").addEventListener("click", (e) => {
    const b = e.target.closest(".pomo-preset"); if (b) { SFX.click(); setPomoWork(b.dataset.pmin); }
  });
  document.getElementById("cfg-pomo-brk-slider").addEventListener("input", (e) => {
    document.getElementById("cfg-pomo-brk-readout").textContent = `${e.target.value} min`;
  });
  document.getElementById("cfg-pomo-brk-slider").addEventListener("change", (e) => {
    saveSetting({ pomo_break_min: Number(e.target.value) }, `Pomodoro break: ${e.target.value} min`);
  });
  document.getElementById("btn-pomo-toggle").addEventListener("click", async () => { SFX.click(); await callApi("pomo_control", "toggle"); poll(); });
  document.getElementById("btn-pomo-reset").addEventListener("click", async () => { SFX.click(); await callApi("pomo_control", "reset"); poll(); });
  document.getElementById("btn-pomo-skip").addEventListener("click", async () => { SFX.click(); await callApi("pomo_control", "skip_break"); poll(); });
  // Debug Log Collector (48h auto-clean)
  const refreshLogs = async () => {
    const res = await callApi("get_logs");
    if (res && res.ok) {
      const pre = document.getElementById("debug-log-viewer");
      pre.classList.remove("hidden");
      pre.textContent = res.text || "(No logs)";
      pre.scrollTop = pre.scrollHeight;
      document.getElementById("logs-count-badge").textContent = `${res.count} LOGS`;
    }
  };
  document.getElementById("btn-view-logs").addEventListener("click", refreshLogs);
  document.getElementById("btn-copy-logs").addEventListener("click", async () => {
    const res = await callApi("get_logs");
    if (res && res.ok && navigator.clipboard) {
      await navigator.clipboard.writeText(res.text || "");
      showToast({ kicker: "LOGS COPIED", title: `Copied ${res.count} log entries!` });
    }
  });
  document.getElementById("btn-export-logs").addEventListener("click", async () => {
    const res = await callApi("export_logs");
    if (res && res.ok) showToast({ kicker: "EXPORTED", title: "Saved logs .txt", desc: res.path });
  });
  document.getElementById("btn-clear-logs").addEventListener("click", async () => {
    await callApi("clear_logs");
    refreshLogs();
    showToast({ kicker: "LOGS", title: "Cleared session logs" });
  });
  document.getElementById("cfg-widget-spotify").addEventListener("change", (e) => saveSetting({ widget_spotify: e.target.checked }));
  document.getElementById("cfg-desktop-popups").addEventListener("change", (e) => saveSetting({ desktop_popups: e.target.checked }));
  document.getElementById("cfg-close-tray").addEventListener("change", (e) => saveSetting({ close_to_tray: e.target.checked }));
  document.getElementById("cfg-online-quotes").addEventListener("change", (e) => saveSetting({ fetch_online_quotes: e.target.checked }));
  document.getElementById("cfg-quote-int").addEventListener("change", (e) => saveSetting({ quote_interval_sec: Number(e.target.value) || 25 }, "Quote speed updated"));
  document.getElementById("cfg-monitor-mode").addEventListener("change", (e) => saveSetting({ monitor_mode: e.target.value }, "Monitor mode updated"));
  document.getElementById("cfg-primary-monitor").addEventListener("change", (e) => saveSetting({ primary_monitor_device: e.target.value }, "Main monitor updated"));
  document.getElementById("cfg-ignore-self").addEventListener("change", (e) => saveSetting({ track_self: !e.target.checked }));
  const incIn = document.getElementById("cfg-pause-incognito");
  if (incIn) incIn.addEventListener("change", (e) => saveSetting({ pause_on_incognito: e.target.checked }, e.target.checked ? "Incognito pause ON" : "Incognito tracked normally"));
  const addBlacklistEntries = async (raw) => {
    const parts = String(raw || "").split(/[,;\n]+/).map((x) => x.trim().toLowerCase()).filter(Boolean);
    if (!parts.length) return;
    const cur = [...((state.data && state.data.settings && state.data.settings.blacklisted_apps) || [])];
    const next = [...new Set([...cur, ...parts])];
    await saveSetting({ blacklisted_apps: next }, `Blacklisted: ${parts.join(", ")}`);
  };
  document.getElementById("btn-blacklist-add").addEventListener("click", () => {
    const inp = document.getElementById("cfg-blacklist-input");
    addBlacklistEntries(inp.value);
    inp.value = "";
  });
  document.getElementById("cfg-blacklist-input").addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      addBlacklistEntries(e.target.value);
      e.target.value = "";
    }
  });
  document.getElementById("blacklist-quick").addEventListener("click", async (e) => {
    const btn = e.target.closest(".bl-quick"); if (!btn) return;
    const target = btn.dataset.bl.toLowerCase();
    const cur = [...((state.data && state.data.settings && state.data.settings.blacklisted_apps) || [])];
    const has = cur.includes(target);
    const next = has ? cur.filter((x) => x !== target) : [...cur, target];
    await saveSetting({ blacklisted_apps: next }, has ? `Un-blacklisted ${target}` : `Blacklisted ${target}`);
  });
  document.getElementById("blacklist-chips").addEventListener("click", async (e) => {
    const btn = e.target.closest("[data-bl-rm]"); if (!btn) return;
    const rm = btn.dataset.blRm.toLowerCase();
    const cur = [...((state.data && state.data.settings && state.data.settings.blacklisted_apps) || [])];
    await saveSetting({ blacklisted_apps: cur.filter((x) => x !== rm) }, `Removed ${rm} from blacklist`);
  });
  document.getElementById("cfg-goal-slider").addEventListener("change", (e) => { document.getElementById("cfg-goal-input").value = e.target.value; saveSetting({ daily_goal_minutes: Number(e.target.value) }); });
  document.getElementById("cfg-goal-input").addEventListener("change", (e) => { const v = Math.max(15, Math.min(720, Number(e.target.value) || 180)); document.getElementById("cfg-goal-slider").value = Math.min(600, v); saveSetting({ daily_goal_minutes: v }); });
  document.getElementById("cfg-sound").addEventListener("change", (e) => { state.soundEnabled = e.target.checked; saveSetting({ sound_enabled: e.target.checked }); if (e.target.checked) SFX.click(); });
  document.getElementById("cfg-scanlines").addEventListener("change", (e) => { document.getElementById("scanlines").classList.toggle("off", !e.target.checked); saveSetting({ scanlines_enabled: e.target.checked }); });
  document.getElementById("cfg-start-work").addEventListener("change", (e) => saveSetting({ start_in_work_mode: e.target.checked }));
  document.getElementById("cfg-notifs").addEventListener("change", (e) => saveSetting({ notifications_enabled: e.target.checked }));

  document.getElementById("btn-test-popup").addEventListener("click", () => { SFX.achievement(); callApi("test_popup"); });
  document.getElementById("btn-test-sfx").addEventListener("click", () => { const prev = state.soundEnabled; state.soundEnabled = true; SFX.achievement(); state.soundEnabled = prev; });
  document.getElementById("btn-refresh-mons").addEventListener("click", async () => {
    const res = await callApi("refresh_monitors");
    if (res && res.monitors) {
      document.getElementById("cfg-primary-monitor").innerHTML = `<option value="">Auto-detect Windows Primary Monitor</option>` + res.monitors.map((m) => `<option value="${esc(m.device)}">${m.label} (${m.width}×${m.height})${m.is_primary ? " — Primary" : ""}</option>`).join("");
      showToast({ kicker: "MONITORS", title: `Found ${res.monitors.length} screen(s)` });
    }
  });
  document.getElementById("btn-reset-today").addEventListener("click", async () => {
    if (!confirm("Reset today's stats and timeline?")) return;
    await callApi("reset_today"); poll();
  });

  // Freeform Drag-to-Reorder & 2D Resize persistence for ALL HUD panels
  const board = document.getElementById("hud-board");
  if (board) {
    // Restore saved order
    try {
      const order = JSON.parse(localStorage.getItem("grindos_board_order") || "[]");
      order.forEach((wid) => {
        const el = board.querySelector(`[data-wid="${wid}"]`);
        if (el) board.appendChild(el);
      });
    } catch {}
    // Restore saved 2D sizes
    try {
      const sizes = JSON.parse(localStorage.getItem("grindos_board_sizes") || "{}");
      Object.entries(sizes).forEach(([wid, sz]) => {
        const el = board.querySelector(`[data-wid="${wid}"]`);
        if (el && sz.w) { el.style.flex = `0 0 ${sz.w}px`; el.style.width = `${sz.w}px`; }
        if (el && sz.h) { el.style.height = `${sz.h}px`; }
      });
    } catch {}

    let dragEl = null;
    board.querySelectorAll(".hud-widget").forEach((card) => {
      card.addEventListener("dragstart", (e) => {
        dragEl = card;
        card.classList.add("dragging");
        e.dataTransfer.effectAllowed = "move";
      });
      card.addEventListener("dragend", () => {
        if (dragEl) dragEl.classList.remove("dragging");
        board.querySelectorAll(".drag-over").forEach((x) => x.classList.remove("drag-over"));
        const order = [...board.querySelectorAll(".hud-widget")].map((x) => x.dataset.wid);
        localStorage.setItem("grindos_board_order", JSON.stringify(order));
        dragEl = null;
      });
      card.addEventListener("dragover", (e) => {
        if (!dragEl || dragEl === card) return;
        e.preventDefault();
        card.classList.add("drag-over");
      });
      card.addEventListener("dragleave", () => card.classList.remove("drag-over"));
      card.addEventListener("drop", (e) => {
        e.preventDefault();
        card.classList.remove("drag-over");
        if (dragEl && dragEl !== card) {
          const all = [...board.querySelectorAll(".hud-widget")];
          if (all.indexOf(dragEl) < all.indexOf(card)) card.after(dragEl);
          else card.before(dragEl);
        }
      });
    });

    // Save 2D panel resize automatically
    if (window.ResizeObserver) {
      const saveSizes = () => {
        const sizes = {};
        board.querySelectorAll(".hud-widget").forEach((c) => {
          if (c.style.width || c.style.height) {
            sizes[c.dataset.wid] = { w: parseInt(c.style.width) || null, h: parseInt(c.style.height) || null };
          }
        });
        localStorage.setItem("grindos_board_sizes", JSON.stringify(sizes));
      };
      const ro = new ResizeObserver(() => saveSizes());
      board.querySelectorAll(".hud-widget").forEach((c) => ro.observe(c));
    }
  }

  // Resizable Nav Tab Bar height & font size!
  const navBar = document.getElementById("nav-resize-bar");
  if (navBar) {
    const applyTabScale = (padY) => {
      padY = Math.max(4, Math.min(22, Math.round(padY)));
      const fontPx = Math.max(9, Math.min(16, Math.round(8 + padY * 0.32)));
      document.documentElement.style.setProperty("--tab-pad-y", `${padY}px`);
      document.documentElement.style.setProperty("--tab-btn-pad", `${padY}px ${padY + 6}px`);
      document.documentElement.style.setProperty("--tab-font", `${fontPx}px`);
      localStorage.setItem("grindos_tab_size", String(padY));
    };
    const savedTab = Number(localStorage.getItem("grindos_tab_size"));
    if (savedTab) applyTabScale(savedTab);
    let draggingTab = false, startY = 0, startPad = 8;
    navBar.addEventListener("mousedown", (e) => { draggingTab = true; startY = e.clientY; startPad = Number(localStorage.getItem("grindos_tab_size") || 8); e.preventDefault(); });
    window.addEventListener("mousemove", (e) => { if (draggingTab) applyTabScale(startPad + (e.clientY - startY) * 0.35); });
    window.addEventListener("mouseup", () => { draggingTab = false; });
  }

  document.addEventListener("visibilitychange", () => { if (!document.hidden) poll(); });
}

function boot() {
  FX.init();
  bindEvents();
  poll();
  setInterval(poll, 1000);
  setTimeout(() => {
    if ((!window.pywebview || !window.pywebview.api) && !bridgeWarned) {
      bridgeWarned = true;
      showToast({
        kicker: "WEBVIEW2 BRIDGE ERROR",
        title: "Desktop backend not connected",
        desc: "Install/repair Microsoft Edge WebView2 Runtime and restart GrindOS.",
        kind: "idle",
        duration: 12000,
      });
    }
  }, 2500);
}
if (window.pywebview) boot();
else { window.addEventListener("pywebviewready", boot); setTimeout(() => { if (!window.pywebview) boot(); }, 1500); }
