const state = {
  sport: "basketball",
  sportSwitchSeq: 0,
  teams: [],
  meta: null,
  lastPrediction: null,
  secondsRemaining: 1800,
};

const FACTOR_LABELS = {
  base_rating: "基礎實力 (MOV Elo / Poisson)",
  venue: "場館與環境因子",
  schedule_fatigue: "賽程疲勞與背靠背 (B2B)",
  home_away_split: "主客場分拆勝率",
  matchup_graph: "球員互剋與協同圖論",
  injury_set: "傷兵集合折損 (VORP)",
  markov_form: "近期戰術馬可夫鏈",
};

function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

async function api(url, options = {}) {
  const adminToken = sessionStorage.getItem("sw_admin_token") || "";
  const headers = { "Content-Type": "application/json", ...(options.headers || {}) };
  if (adminToken) headers["X-Admin-Token"] = adminToken;
  const res = await fetch(url, { ...options, headers });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail || "API Error");
  }
  return res.json();
}

function formatTimer(sec) {
  const m = Math.floor(sec / 60);
  const s = sec % 60;
  return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}

function updateSchedulerUI(sched) {
  if (!sched) return;
  state.secondsRemaining = sched.seconds_remaining ?? 1800;
  document.getElementById("countdown-timer").textContent = formatTimer(state.secondsRemaining);
  document.getElementById("scheduler-briefing").textContent =
    sched.latest_briefing?.summary || "排程監控中...";

  const banner = document.getElementById("alert-banner");
  const bannerText = document.getElementById("alert-banner-text");
  if (sched.significant_alerts && sched.significant_alerts.length > 0) {
    const items = sched.significant_alerts
      .map(
        (a) =>
          `<strong>${a.matchup}</strong> 主勝率 ${a.prev_home_prob}% → ${a.new_home_prob}% (<strong>${a.delta_home_pct > 0 ? "+" : ""}${a.delta_home_pct}%</strong>)｜原因：${a.reason}`
      )
      .join("　•　");
    bannerText.innerHTML = items;
    banner.classList.remove("hidden");
  } else {
    banner.classList.add("hidden");
  }
}

async function loadMeta() {
  state.meta = await api("/api/meta");
  updateSchedulerUI(state.meta.scheduler);
  updateAIStatusBadge(state.meta.ai_status);
}

function updateAIStatusBadge(aiStatus) {
  if (!aiStatus) return;
  const el = document.getElementById("top-ai-status");
  if (!el) return;
  if (aiStatus.active_provider === "gemini") {
    el.textContent = "🟢 GEMINI 已連線";
  } else if (aiStatus.active_provider === "openai") {
    el.textContent = "🟢 OPENAI 已連線";
  } else {
    el.textContent = "🟡 規則模式";
  }
}

async function openAIConfigModal() {
  const cfg = await api("/api/ai/config");
  const tokenEl = document.getElementById("cfg-admin-token");
  if (tokenEl) tokenEl.value = sessionStorage.getItem("sw_admin_token") || "";
  document.getElementById("cfg-provider").value = cfg.configured_mode || "auto";
  document.getElementById("cfg-gemini-model").value = cfg.gemini_model || "gemini-2.0-flash";
  document.getElementById("cfg-openai-model").value = cfg.openai_model || "gpt-4o-mini";
  document.getElementById("cfg-gemini-key").value = "";
  document.getElementById("cfg-openai-key").value = "";
  document.getElementById("cfg-gemini-mask").textContent = cfg.gemini_key_masked ? `(已存：${cfg.gemini_key_masked})` : "";
  document.getElementById("cfg-openai-mask").textContent = cfg.openai_key_masked ? `(已存：${cfg.openai_key_masked})` : "";
  document.getElementById("ai-config-test-result").classList.add("hidden");
  document.getElementById("ai-config-modal").classList.remove("hidden");
}

async function saveAIConfig() {
  const btn = document.getElementById("btn-save-ai-config");
  const resBox = document.getElementById("ai-config-test-result");
  const tokenVal = (document.getElementById("cfg-admin-token")?.value || "").trim();
  if (tokenVal) {
    sessionStorage.setItem("sw_admin_token", tokenVal);
  }
  btn.disabled = true;
  btn.textContent = "⏳ 測試連線中...";
  try {
    const payload = {
      provider_mode: document.getElementById("cfg-provider").value,
      gemini_api_key: document.getElementById("cfg-gemini-key").value || null,
      gemini_model: document.getElementById("cfg-gemini-model").value,
      openai_api_key: document.getElementById("cfg-openai-key").value || null,
      openai_model: document.getElementById("cfg-openai-model").value,
      test_connection: true,
    };
    const res = await api("/api/ai/config", { method: "POST", body: JSON.stringify(payload) });
    updateAIStatusBadge(res.status);
    resBox.classList.remove("hidden", "test-ok", "test-err");
    resBox.classList.add(res.test?.ok ? "test-ok" : "test-err");
    resBox.textContent = res.test?.message || "設定已儲存。";
    document.getElementById("cfg-gemini-mask").textContent = res.status.gemini_key_masked ? `(已存：${res.status.gemini_key_masked})` : "";
    document.getElementById("cfg-openai-mask").textContent = res.status.openai_key_masked ? `(已存：${res.status.openai_key_masked})` : "";
  } catch (err) {
    resBox.classList.remove("hidden", "test-ok", "test-err");
    resBox.classList.add("test-err");
    resBox.textContent = err.message || "儲存失敗";
  } finally {
    btn.disabled = false;
    btn.textContent = "⚡ 儲存並測試連線";
  }
}

async function clearAIKeys() {
  const res = await api("/api/ai/config/clear", { method: "POST" });
  updateAIStatusBadge(res.status);
  document.getElementById("cfg-gemini-mask").textContent = "";
  document.getElementById("cfg-openai-mask").textContent = "";
  const resBox = document.getElementById("ai-config-test-result");
  resBox.classList.remove("hidden", "test-ok", "test-err");
  resBox.textContent = "已清除所有 API Key，切回內建規則引擎模式。";
}

function applyLayoutMode(mode) {
  const isMobile = mode === "mobile";
  document.body.classList.toggle("mobile-mode", isMobile);
  document.body.classList.toggle("desktop-mode", !isMobile);

  // Dynamically adjust viewport meta on narrow mobile screens so desktop mode zooms out cleanly
  const vp = document.getElementById("viewport-meta") || document.querySelector('meta[name="viewport"]');
  if (vp) {
    const isSmallScreen = window.screen && window.screen.width <= 820;
    if (!isMobile && isSmallScreen) {
      vp.setAttribute("content", "width=1180");
    } else {
      vp.setAttribute("content", "width=device-width, initial-scale=1.0");
    }
  }

  const btn = document.getElementById("btn-toggle-layout");
  if (btn) {
    btn.textContent = isMobile ? "🖥️ 切換電腦排版" : "📱 切換手機排版";
    btn.title = isMobile ? "目前為手機排版，點擊切換為電腦排版" : "目前為電腦排版，點擊切換為手機排版";
  }
}

function initLayoutMode() {
  const saved = localStorage.getItem("sw_layout_mode");
  const initialMode = saved || (window.innerWidth <= 820 ? "mobile" : "desktop");
  applyLayoutMode(initialMode);

  const btn = document.getElementById("btn-toggle-layout");
  if (btn) {
    btn.addEventListener("click", () => {
      const next = document.body.classList.contains("mobile-mode") ? "desktop" : "mobile";
      localStorage.setItem("sw_layout_mode", next);
      applyLayoutMode(next);
    });
  }
}

function init3DTiltEffect() {
  document.addEventListener("mousemove", (e) => {
    if (document.body.classList.contains("mobile-mode")) return;
    const card = e.target.closest(".card");
    if (!card || card.closest(".modal-backdrop")) return;
    const rect = card.getBoundingClientRect();
    const rx = e.clientX - rect.left;
    const ry = e.clientY - rect.top;
    const x = rx / rect.width - 0.5;
    const y = ry / rect.height - 0.5;
    card.style.setProperty("--mx", `${rx}px`);
    card.style.setProperty("--my", `${ry}px`);
    card.style.transform = `perspective(1100px) rotateX(${(-y * 3.6).toFixed(2)}deg) rotateY(${(x * 3.6).toFixed(2)}deg) translateZ(5px)`;
  });
  document.addEventListener(
    "mouseleave",
    (e) => {
      if (e.target && e.target.classList && e.target.classList.contains("card")) {
        e.target.style.transform = "";
      }
    },
    true
  );
  initCyberParticleCanvas();
}

function initCyberParticleCanvas() {
  const canvas = document.getElementById("cyber-canvas");
  if (!canvas) return;
  const ctx = canvas.getContext("2d");
  const colors = ["#00f5ff", "#ff00aa", "#9d4edd", "#00ff9d", "#ffcf00"];
  let w = 0, h = 0;
  const mouse = { x: -9999, y: -9999 };
  const particles = [];

  function resize() {
    w = canvas.width = window.innerWidth;
    h = canvas.height = window.innerHeight;
  }
  resize();
  window.addEventListener("resize", resize);
  window.addEventListener("mousemove", (e) => {
    mouse.x = e.clientX;
    mouse.y = e.clientY;
  });

  const count = Math.min(72, Math.max(36, Math.floor(window.innerWidth / 22)));
  for (let i = 0; i < count; i++) {
    particles.push({
      x: Math.random() * w,
      y: Math.random() * h,
      vx: (Math.random() - 0.5) * 0.65,
      vy: (Math.random() - 0.5) * 0.65,
      r: 1.4 + Math.random() * 2.2,
      color: colors[i % colors.length],
    });
  }

  function tick() {
    ctx.clearRect(0, 0, w, h);
    for (let i = 0; i < particles.length; i++) {
      const p = particles[i];
      p.x += p.vx;
      p.y += p.vy;
      if (p.x < 0 || p.x > w) p.vx *= -1;
      if (p.y < 0 || p.y > h) p.vy *= -1;

      // Draw glowing node
      ctx.beginPath();
      ctx.arc(p.x, p.y, p.r, 0, Math.PI * 2);
      ctx.fillStyle = p.color;
      ctx.shadowBlur = 12;
      ctx.shadowColor = p.color;
      ctx.fill();
      ctx.shadowBlur = 0;

      // Connect nearby particles with prismatic neon laser lines
      for (let j = i + 1; j < particles.length; j++) {
        const q = particles[j];
        const dx = p.x - q.x;
        const dy = p.y - q.y;
        const dist = Math.hypot(dx, dy);
        if (dist < 135) {
          ctx.beginPath();
          ctx.moveTo(p.x, p.y);
          ctx.lineTo(q.x, q.y);
          ctx.strokeStyle = p.color;
          ctx.globalAlpha = (1 - dist / 135) * 0.28;
          ctx.lineWidth = 0.9;
          ctx.stroke();
          ctx.globalAlpha = 1;
        }
      }

      // Connect to mouse cursor for interactive cyber-web
      const md = Math.hypot(p.x - mouse.x, p.y - mouse.y);
      if (md < 170) {
        ctx.beginPath();
        ctx.moveTo(p.x, p.y);
        ctx.lineTo(mouse.x, mouse.y);
        ctx.strokeStyle = "#00f5ff";
        ctx.globalAlpha = (1 - md / 170) * 0.45;
        ctx.lineWidth = 1.1;
        ctx.stroke();
        ctx.globalAlpha = 1;
      }
    }
    requestAnimationFrame(tick);
  }
  tick();
}

async function loadTeamsForSport(sport, seq = null) {
  const [data, schedData] = await Promise.all([
    api(`/api/teams?sport=${sport}`),
    api(`/api/schedule?sport=${sport}`),
  ]);
  // Prevent cross-sport race condition if user switches Basketball <-> Baseball rapidly
  if (seq !== null && seq !== state.sportSwitchSeq) return false;
  if (sport !== state.sport) return false;

  state.teams = data.teams;
  const homeSel = document.getElementById("home-select");
  const awaySel = document.getElementById("away-select");

  const opts = state.teams
    .map((t) => `<option value="${escapeHtml(t.id)}">${escapeHtml(t.zh_name)} (${escapeHtml(t.name)}) · ${escapeHtml(t.record)}</option>`)
    .join("");
  homeSel.innerHTML = opts;
  awaySel.innerHTML = opts;

  renderLiveSchedule(schedData);

  // Default to the first live scheduled game if available
  if (schedData.games && schedData.games.length > 0) {
    homeSel.value = schedData.games[0].home_id;
    awaySel.value = schedData.games[0].away_id;
  } else if (state.teams.length >= 2) {
    homeSel.selectedIndex = 0;
    awaySel.selectedIndex = 1;
  }

  const sportInfo = state.meta?.sports?.[sport];
  if (sportInfo) {
    document.getElementById("sport-meta-line").textContent =
      `基礎模型：${sportInfo.base_model} ｜ 核心場館參數：${sportInfo.key_venue_factors.join("、")} ｜ 球員指標：${sportInfo.impact_metric}`;
  }
  return true;
}

function renderLiveSchedule(schedData) {
  const badge = document.getElementById("schedule-source-badge");
  const strip = document.getElementById("live-schedule-strip");
  const isLive = schedData.source === "live_api";
  badge.textContent = isLive
    ? `🟢 每日自動同步隔日賽程 · 共 ${schedData.games.length} 場`
    : "🟡 離線備援模式";

  if (!schedData.games || schedData.games.length === 0) {
    strip.innerHTML = `<div class="muted-sm">目前無即時排定賽程，請直接從下方下拉選單任選隊伍對戰分析。</div>`;
    return;
  }

  strip.innerHTML = schedData.games
    .slice(0, 14)
    .map(
      (g, idx) => `
      <button class="schedule-item ${idx === 0 ? "active" : ""}" data-home="${escapeHtml(g.home_id)}" data-away="${escapeHtml(g.away_id)}">
        <div class="schedule-time"><strong>[${escapeHtml(g.day_tag || "即將")}]</strong> ${escapeHtml(g.start_time_tw)}</div>
        <div class="schedule-teams">
          主：${escapeHtml(g.home_zh)} <span class="schedule-rec">(${escapeHtml(g.home_record)})</span><br/>
          客：${escapeHtml(g.away_zh)} <span class="schedule-rec">(${escapeHtml(g.away_record)})</span>
        </div>
        ${g.market_line ? `<div class="muted-sm" style="font-size:0.72rem;color:#00ff9d;margin-top:3px">盤口：${escapeHtml(g.market_line)}</div>` : ""}
      </button>`
    )
    .join("");

  strip.querySelectorAll(".schedule-item").forEach((btn) => {
    btn.addEventListener("click", async () => {
      strip.querySelectorAll(".schedule-item").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      document.getElementById("home-select").value = btn.dataset.home;
      document.getElementById("away-select").value = btn.dataset.away;
      await runPrediction();
    });
  });
}

async function runPrediction() {
  const homeId = document.getElementById("home-select").value;
  const awayId = document.getElementById("away-select").value;
  if (!homeId || !awayId || homeId === awayId) return;

  const pred = await api("/api/predict", {
    method: "POST",
    body: JSON.stringify({ sport: state.sport, home_id: homeId, away_id: awayId }),
  });
  state.lastPrediction = pred;
  renderPrediction(pred);
  document.getElementById("ai-panel").classList.add("hidden");
  document.getElementById("outcome-feedback-msg").textContent = "";
}

function renderPrediction(p) {
  const probs = p.probabilities;
  const hasDraw = probs.draw > 0;
  const headline = hasDraw
    ? `${p.home_team.zh_name} ${probs.home_win}%  ·  和局 ${probs.draw}%  ·  ${p.away_team.zh_name} ${probs.away_win}%`
    : `${p.home_team.zh_name} ${probs.home_win}%  vs  ${p.away_team.zh_name} ${probs.away_win}%`;

  document.getElementById("hero-headline").textContent = headline;
  document.getElementById("confidence-val").textContent = `${p.confidence_index} / 100`;
  document.getElementById("vault-adaptive-val").textContent = p.vault_adaptive_active
    ? "已套用動態微調"
    : "預設基準";

  const tierEl = document.getElementById("signal-tier-bar");
  if (p.signal_tier) {
    tierEl.className = `signal-tier-bar tier-${p.signal_tier.grade}`;
    tierEl.textContent = `${p.signal_tier.label} ｜ ${p.signal_tier.summary}`;
  }

  // Probability Bar
  document.getElementById("bar-home").style.width = `${probs.home_win}%`;
  document.getElementById("bar-away").style.width = `${probs.away_win}%`;
  const barDraw = document.getElementById("bar-draw");
  const lblDraw = document.getElementById("lbl-draw");
  if (hasDraw) {
    barDraw.classList.remove("hidden");
    lblDraw.classList.remove("hidden");
    barDraw.style.width = `${probs.draw}%`;
    lblDraw.textContent = `和局 ${probs.draw}%`;
  } else {
    barDraw.classList.add("hidden");
    lblDraw.classList.add("hidden");
  }
  document.getElementById("lbl-home").textContent = `主隊 ${p.home_team.zh_name} ${probs.home_win}%`;
  document.getElementById("lbl-away").textContent = `客隊 ${p.away_team.zh_name} ${probs.away_win}%`;

  // Factor Breakdown Bars
  const factorBars = document.getElementById("factor-bars");
  factorBars.innerHTML = Object.entries(p.factor_contributions)
    .map(([key, val]) => {
      const widthPct = Math.min(50, Math.abs(val) * 3.2);
      const cls = val >= 0 ? "factor-pos" : "factor-neg";
      const sign = val >= 0 ? "+" : "";
      return `
        <div class="factor-row">
          <div class="factor-label-line">
            <span>${FACTOR_LABELS[key] || key}</span>
            <strong>${sign}${val.toFixed(2)}%</strong>
          </div>
          <div class="factor-track">
            <div class="factor-center-line"></div>
            <div class="factor-fill ${cls}" style="width:${widthPct}%"></div>
          </div>
        </div>
      `;
    })
    .join("");

  document.getElementById("weights-strip").innerHTML = Object.entries(p.weights_used)
    .map(([k, w]) => `<span>${FACTOR_LABELS[k]}: <strong>${(w * 100).toFixed(1)}%</strong></span>`)
    .join("");

  // Matchup Graph
  const g = p.factors.matchup_graph;
  document.getElementById("graph-meta").textContent = `鄰接矩陣 ${g.matrix_size} · 有效邊 ${g.non_zero_edges}`;
  document.getElementById("graph-summary").innerHTML = `
    <div class="mini-stat"><span>主隊協同加成</span><strong>+${g.home_synergy}</strong></div>
    <div class="mini-stat"><span>客隊協同加成</span><strong>+${g.away_synergy}</strong></div>
    <div class="mini-stat"><span>對位互剋淨值</span><strong>${g.h2h_net >= 0 ? "+" : ""}${g.h2h_net}</strong></div>
  `;
  renderMatchupGraphSVG(g.graph_nodes || [], g.graph_edges || [], p.home_team.zh_name, p.away_team.zh_name);
  const h2hEl = document.getElementById("h2h-list");
  if (g.key_matchups && g.key_matchups.length > 0) {
    h2hEl.innerHTML = g.key_matchups
      .map(
        (e) => `
        <div class="h2h-item">
          <strong>${e.from} → ${e.to}</strong> (${e.direction} · 權重 ${e.weight})<br/>
          <span class="muted-sm">${e.note}</span>
        </div>`
      )
      .join("");
  } else {
    h2hEl.innerHTML = `<div class="muted-sm">此對戰組合無極端單點互剋邊，主要由雙核協同效率與基礎陣容強度主導。</div>`;
  }

  // Roster & Injury Set
  const inj = p.factors.injury_set;
  document.getElementById("inj-home-title").textContent =
    `${p.home_team.zh_name}（可用 ${inj.home_injury.available_core} · 折損 ${(inj.home_injury.total_loss * 100).toFixed(1)}%）`;
  document.getElementById("inj-away-title").textContent =
    `${p.away_team.zh_name}（可用 ${inj.away_injury.available_core} · 折損 ${(inj.away_injury.total_loss * 100).toFixed(1)}%）`;

  const renderRoster = (roster) =>
    roster
      .map(
        (pl) => `
      <div class="roster-item" title="${escapeHtml(pl.injury_note || "")}">
        <span>
          <strong>${escapeHtml(pl.name)}</strong>
          <small class="muted-sm">${escapeHtml(pl.pos)} · VORP ${escapeHtml(pl.vorp)}${pl.from_espn_injury ? " · ESPN即時傷兵" : ""}</small>
          ${pl.injury_note ? `<div class="muted-sm" style="font-size:0.74rem;color:#ff9ec4">${escapeHtml(pl.injury_note)}</div>` : ""}
        </span>
        <span class="status-tag st-${escapeHtml(pl.status)}">${escapeHtml(pl.status)}</span>
      </div>`
      )
      .join("");
  document.getElementById("inj-home-list").innerHTML = renderRoster(p.home_team.roster);
  document.getElementById("inj-away-list").innerHTML = renderRoster(p.away_team.roster);

  // Venue & Markov
  const v = p.factors.venue;
  document.getElementById("venue-name-badge").textContent = v.venue_name;
  document.getElementById("venue-notes").innerHTML = v.notes.map((n) => `• ${n}`).join("<br/>");

  const mc = p.factors.markov_form;
  const renderMarkov = (title, tactics, m) => `
    <h4>${title}</h4>
    <div class="muted-sm" style="margin-bottom:6px">${tactics}</div>
    <div>當前狀態：<strong>${m.current_state}</strong></div>
    <div>近 10 場勝率：<strong>${(m.recent_win_rate * 100).toFixed(0)}%</strong></div>
    <div style="margin-top:6px">下場轉移預測：Hot ${(m.next_state_probs.Hot * 100).toFixed(0)}% / Steady ${(m.next_state_probs.Steady * 100).toFixed(0)}% / Cold ${(m.next_state_probs.Cold * 100).toFixed(0)}%</div>
  `;
  document.getElementById("markov-home-box").innerHTML = renderMarkov(
    p.home_team.zh_name,
    mc.home_tactics,
    mc.home_markov
  );
  document.getElementById("markov-away-box").innerHTML = renderMarkov(
    p.away_team.zh_name,
    mc.away_tactics,
    mc.away_markov
  );
}

async function runAIAnalysis() {
  const btn = document.getElementById("btn-ai");
  const panel = document.getElementById("ai-panel");
  const content = document.getElementById("ai-content");
  const notice = document.getElementById("ai-notice");
  const badge = document.getElementById("ai-provider-badge");

  btn.disabled = true;
  btn.textContent = "⏳ 分析生成中...";
  try {
    const homeId = document.getElementById("home-select").value;
    const awayId = document.getElementById("away-select").value;
    const res = await api("/api/ai-analyze", {
      method: "POST",
      body: JSON.stringify({ sport: state.sport, home_id: homeId, away_id: awayId }),
    });
    panel.classList.remove("hidden");
    badge.textContent = `引擎：${res.provider}`;
    if (res.notice) {
      notice.textContent = res.notice;
      notice.classList.remove("hidden");
    } else {
      notice.classList.add("hidden");
    }
    content.textContent = res.briefing;
  } finally {
    btn.disabled = false;
    btn.textContent = "✨ 一鍵 AI 數據分析";
  }
}

async function recordManualOutcome(actualHomeWin) {
  const homeId = document.getElementById("home-select").value;
  const awayId = document.getElementById("away-select").value;
  const res = await api("/api/vault/record", {
    method: "POST",
    body: JSON.stringify({
      sport: state.sport,
      home_id: homeId,
      away_id: awayId,
      actual_home_win: actualHomeWin,
    }),
  });
  const catLabel =
    res.recorded.category === "verified_hit"
      ? "🏆 黃金命中盤"
      : res.recorded.category === "error_postmortem"
      ? `🔍 失準復盤（${res.recorded.root_cause}）`
      : "✓ 常規紀錄";
  document.getElementById("outcome-feedback-msg").textContent =
    `已寫入知識寶庫：${catLabel}（Brier ${res.recorded.brier_error}）`;
}

// ---------------------------------------------------------------------------
// Tomorrow Predictions & Auto 3-Leg Parlay Tab
// ---------------------------------------------------------------------------
async function loadTomorrowBoard() {
  const reqSport = state.sport;
  const data = await api(`/api/daily/tomorrow?sport=${reqSport}`);
  if (reqSport !== state.sport) return;
  const parlay = data.parlay_3leg;

  document.getElementById("parlay-strategy-note").textContent = parlay.strategy_note;
  document.getElementById("parlay-joint-prob").textContent = `${parlay.joint_prob_pct}%`;
  document.getElementById("parlay-avg-conf").textContent = `${parlay.avg_confidence} / 100`;
  document.getElementById("tomorrow-meta").textContent =
    `共掃描 ${data.total_games} 場即將開打賽事（其中最高等級 S 級 ${data.s_tier_count} 場），已自動存檔等待明日對答案`;

  const legsEl = document.getElementById("parlay-legs-grid");
  if (!parlay.legs || parlay.legs.length === 0) {
    legsEl.innerHTML = `<div class="muted-sm">目前尚無可組成串關的即將開打賽程。</div>`;
  } else {
    legsEl.innerHTML = parlay.legs
      .map(
        (l, idx) => `
        <div class="parlay-leg leg-${l.tier}">
          <div class="leg-head">
            <span>第 ${idx + 1} 關 · [${l.day_tag}] ${l.start_time_tw}</span>
            <span class="status-tag ${l.tier === "S" ? "st-Active" : l.tier === "A" ? "st-Questionable" : "st-Out"}">${l.tier} 級</span>
          </div>
          <div class="leg-pick">推薦勝方：${escapeHtml(l.pick_team_zh)} (${l.pick_prob}%)${l.clv_pct !== null && l.clv_pct !== undefined ? ` · <small style="color:${l.clv_pct >= 0 ? "var(--success)" : "var(--warning)"}">CLV ${l.clv_pct >= 0 ? "+" : ""}${l.clv_pct}%</small>` : ""}</div>
          <div class="leg-match">主：${escapeHtml(l.home_zh)} (${escapeHtml(l.home_record)}) vs 客：${escapeHtml(l.away_zh)} (${escapeHtml(l.away_record)})${l.market_line ? ` · <span style="color:var(--success)">${escapeHtml(l.market_line)}</span>` : ""}</div>
          <div class="leg-reason">${l.key_reason}</div>
        </div>`
      )
      .join("");
  }

  const tbody = document.getElementById("tomorrow-board-body");
  tbody.innerHTML =
    data.games
      .map(
        (g) => `
      <tr>
        <td><strong>[${g.day_tag}]</strong> ${g.start_time_tw}</td>
        <td>主：${g.home_zh} (${g.home_record}) vs 客：${g.away_zh} (${g.away_record})</td>
        <td><span class="status-tag ${g.tier === "S" ? "st-Active" : g.tier === "A" ? "st-Questionable" : "st-Out"}">${g.tier} 級</span></td>
        <td><strong>${g.pick_team_zh}</strong></td>
        <td>${g.pick_prob}%</td>
        <td>${g.confidence}</td>
        <td><button class="btn btn-xs btn-outline btn-jump-match" data-home="${g.home_id}" data-away="${g.away_id}">深度拆解 →</button></td>
      </tr>`
      )
      .join("") || `<tr><td colspan="7" class="muted-sm">目前無即將開打賽程。</td></tr>`;

  tbody.querySelectorAll(".btn-jump-match").forEach((btn) => {
    btn.addEventListener("click", async () => {
      document.getElementById("home-select").value = btn.dataset.home;
      document.getElementById("away-select").value = btn.dataset.away;
      document.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
      document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
      document.querySelector('.tab-btn[data-tab="predict"]').classList.add("active");
      document.getElementById("tab-predict").classList.add("active");
      await runPrediction();
    });
  });
}

// ---------------------------------------------------------------------------
// Daily Auto-Grading Tab (Yesterday's Results & History)
// ---------------------------------------------------------------------------
async function loadDailyGrading(forceSync = false) {
  const reqSport = state.sport;
  const url = forceSync
    ? `/api/daily/sync-grade?sport=${reqSport}`
    : `/api/daily/grading?sport=${reqSport}`;
  const data = await api(url, forceSync ? { method: "POST" } : {});
  if (reqSport !== state.sport) return;
  const s = data.summary;

  document.getElementById("grading-meta").textContent =
    `最新完賽對答案日期：${data.latest_graded_date || "尚無"} ｜ 資料來源：${data.data_source === "live_espn_history" ? "🟢 ESPN 真實最終比分" : "🟡 備援模式"}`;

  document.getElementById("grading-kpis").innerHTML = `
    <div class="kpi-box"><span>昨日/最新日命中率</span><strong style="color:var(--success)">${s.yesterday_hit_rate}% (${s.yesterday_hits}/${s.yesterday_total})</strong></div>
    <div class="kpi-box" style="border-color:rgba(16,185,129,0.5)"><span>累計 S 級命中率</span><strong style="color:var(--success)">${s.s_tier_hit_rate}% (${s.s_tier_hits}/${s.s_tier_total})</strong></div>
    <div class="kpi-box"><span>昨日 3 關串關結果</span><strong style="color:${s.yesterday_parlay_swept ? "var(--success)" : "var(--warning)"}">${s.yesterday_parlay_hits}/${s.yesterday_parlay_legs} ${s.yesterday_parlay_swept ? "🔥 全過！" : ""}</strong></div>
    <div class="kpi-box"><span>累計總對答案場數</span><strong>${s.total_graded} 場 (總命中 ${s.overall_hit_rate}%)</strong></div>
  `;

  const pBadge = document.getElementById("yesterday-parlay-status");
  pBadge.textContent = s.yesterday_parlay_swept
    ? `🏆 昨日 3 關串關全數過關 (${s.yesterday_parlay_hits}/${s.yesterday_parlay_legs})`
    : `昨日 3 關過 ${s.yesterday_parlay_hits} / ${s.yesterday_parlay_legs} 關`;

  const pGrid = document.getElementById("yesterday-parlay-grid");
  pGrid.innerHTML =
    (data.yesterday_parlay || [])
      .map((r, idx) => {
        const isGraded = r.status === "graded" && r.is_hit !== null && r.is_hit !== undefined;
        const badgeCls = !isGraded ? "st-Questionable" : r.is_hit ? "st-Active" : "st-Out";
        const badgeTxt = !isGraded ? "⏳ 等待完賽" : r.is_hit ? "✅ 過關" : "❌ 倒關";
        const scoreTxt = isGraded
          ? `ESPN 真實比分：<strong>${escapeHtml(r.final_score || "-")}</strong>（實際勝方：${escapeHtml(r.actual_winner_zh || "-")}）`
          : `賽前已鎖定此關（開賽時間：${escapeHtml(r.start_time_tw || r.game_date)}，絕不遞補更換）`;
        return `
      <div class="parlay-leg leg-${r.tier}">
        <div class="leg-head">
          <span>第 ${idx + 1} 關 · ${escapeHtml(r.game_date)}</span>
          <span class="status-tag ${badgeCls}">${badgeTxt}</span>
        </div>
        <div class="leg-pick">賽前預測：${escapeHtml(r.pick_team_zh)} (${r.pick_prob}% · ${r.tier} 級)</div>
        <div class="leg-match">主：${escapeHtml(r.home_zh)} vs 客：${escapeHtml(r.away_zh)}</div>
        <div class="leg-reason">${scoreTxt}</div>
      </div>`;
      })
      .join("") || `<div class="muted-sm">尚無昨日串關紀錄。</div>`;

  document.getElementById("grading-records-body").innerHTML =
    data.records
      .map(
        (r) => `
      <tr>
        <td>${r.game_date}</td>
        <td>主：${r.home_zh} vs 客：${r.away_zh}</td>
        <td><span class="status-tag ${r.tier === "S" ? "st-Active" : r.tier === "A" ? "st-Questionable" : "st-Out"}">${r.tier} 級</span></td>
        <td><strong>${r.pick_team_zh}</strong></td>
        <td>${r.pick_prob}%</td>
        <td><strong>${r.final_score || "-"}</strong></td>
        <td>${r.actual_winner_zh || "-"}</td>
        <td>${r.is_hit ? '<span class="status-tag st-Active">✅ 命中</span>' : '<span class="status-tag st-Out">❌ 失準</span>'}</td>
      </tr>`
      )
      .join("") || `<tr><td colspan="8" class="muted-sm">尚無對答案紀錄。</td></tr>`;
}

// ---------------------------------------------------------------------------
// Backtest Tab
// ---------------------------------------------------------------------------
async function loadBacktest() {
  const reqSport = state.sport;
  const days = document.getElementById("backtest-days").value;
  const data = await api(`/api/backtest?sport=${reqSport}&days=${days}`);
  if (reqSport !== state.sport) return;
  const m = data.metrics;

  const srcBadge = document.getElementById("backtest-source-badge");
  if (srcBadge) {
    srcBadge.textContent =
      data.data_source === "live_espn_history"
        ? `🟢 ESPN 真實歷史完賽數據 (Walk-Forward 零未來洩漏 · 暖機 ${data.warmup_matches} 場)`
        : "🟡 休賽季/離線模擬備援資料";
  }

  const sTierText =
    m.s_tier_total > 0 ? `${m.s_tier_accuracy}% (${m.s_tier_hits}/${m.s_tier_total})` : "本區間無 S 級盤";

  document.getElementById("backtest-kpis").innerHTML = `
    <div class="kpi-box" style="border-color:rgba(0,255,157,0.55)"><span>🔥 S 級黃金精選盤準確率</span><strong style="color:var(--success)">${sTierText}</strong></div>
    <div class="kpi-box"><span>市場基準線準確率 (去水)</span><strong>${m.market_baseline_accuracy ?? "--"}% (Brier ${m.market_baseline_brier ?? "--"})</strong></div>
    <div class="kpi-box"><span>平均 CLV (對收盤線優勢)</span><strong style="color:${(m.avg_clv_pct ?? 0) >= 0 ? "var(--success)" : "var(--warning)"}">${(m.avg_clv_pct ?? 0) >= 0 ? "+" : ""}${m.avg_clv_pct ?? 0}%</strong></div>
    <div class="kpi-box"><span>S 級平均 CLV</span><strong style="color:var(--primary)">${(m.s_tier_avg_clv_pct ?? 0) >= 0 ? "+" : ""}${m.s_tier_avg_clv_pct ?? 0}%</strong></div>
    <div class="kpi-box"><span>全場次準確率 / Brier</span><strong>${m.accuracy}% · ${m.brier_score}</strong></div>
    <div class="kpi-box"><span>高信心盤 ROI</span><strong style="color:${m.roi_pct >= 0 ? "var(--success)" : "var(--danger)"}">${m.roi_pct >= 0 ? "+" : ""}${m.roi_pct}%</strong></div>
  `;

  // Confusion Matrix
  const cm = data.confusion_matrix;
  document.getElementById("confusion-matrix").innerHTML = `
    <div class="cm-cell cm-good"><span>預測主勝 / 實際主勝 (TP)</span><strong>${cm.tp}</strong></div>
    <div class="cm-cell cm-bad"><span>預測主勝 / 實際客勝 (FP)</span><strong>${cm.fp}</strong></div>
    <div class="cm-cell cm-bad"><span>預測客勝 / 實際主勝 (FN)</span><strong>${cm.fn}</strong></div>
    <div class="cm-cell cm-good"><span>預測客勝 / 實際客勝 (TN)</span><strong>${cm.tn}</strong></div>
  `;

  // SVG Calibration Curve
  renderCalibrationSVG(data.calibration_curve);

  // Academic Ablation Study Table (includes Market Baseline!)
  const ablBody = document.getElementById("ablation-study-body");
  if (ablBody && data.ablation_study) {
    const lastIdx = data.ablation_study.length - 1;
    ablBody.innerHTML = data.ablation_study
      .map(
        (row, idx) => `
      <tr style="${idx === lastIdx ? "background:rgba(0,255,157,0.10)" : idx === 1 ? "background:rgba(0,245,255,0.06)" : ""}">
        <td><strong>${escapeHtml(row.stage)}</strong></td>
        <td>${row.samples} 場</td>
        <td><strong style="color:${idx === lastIdx ? "var(--success)" : idx === 1 ? "var(--primary)" : "#fff"}">${row.accuracy}%</strong></td>
        <td>${row.brier_score}</td>
        <td><strong>${escapeHtml(row.delta_vs_base)}</strong></td>
      </tr>`
      )
      .join("");
  }

  // Sample Table
  document.getElementById("backtest-samples-body").innerHTML = data.recent_samples
    .map(
      (s) => `
      <tr>
        <td>${s.date}</td>
        <td>${s.matchup}</td>
        <td><strong>${s.score || "-"}</strong></td>
        <td><span class="status-tag ${s.tier === "S" ? "st-Active" : s.tier === "A" ? "st-Questionable" : "st-Out"}">${s.tier} 級</span></td>
        <td>${s.model_home_prob}%</td>
        <td>${s.actual_winner}</td>
        <td>${s.correct ? '<span class="status-tag st-Active">命中</span>' : '<span class="status-tag st-Out">失準</span>'}</td>
      </tr>`
    )
    .join("");
}

function renderMatchupGraphSVG(nodes, edges, homeName, awayName) {
  const wrap = document.getElementById("matchup-graph-svg");
  if (!wrap) return;
  if (!nodes || nodes.length === 0) {
    wrap.innerHTML = "";
    return;
  }

  const W = 580, H = 228;
  const homeNodes = nodes.filter((n) => n.team === "home");
  const awayNodes = nodes.filter((n) => n.team === "away");
  const pos = {};

  homeNodes.forEach((n, i) => {
    const y = 38 + i * ((H - 60) / Math.max(1, homeNodes.length - 1));
    pos[n.id] = { x: 162, y, ...n };
  });
  awayNodes.forEach((n, i) => {
    const y = 38 + i * ((H - 60) / Math.max(1, awayNodes.length - 1));
    pos[n.id] = { x: W - 162, y, ...n };
  });

  const edgeSvg = edges
    .map((e) => {
      const a = pos[e.from_id];
      const b = pos[e.to_id];
      if (!a || !b) return "";
      if (e.type === "synergy") {
        const ctrlX = a.team === "home" ? a.x - 42 : a.x + 42;
        const color = a.team === "home" ? "rgba(0,245,255,0.45)" : "rgba(255,0,170,0.45)";
        return `<path d="M ${a.x} ${a.y} Q ${ctrlX} ${(a.y + b.y) / 2} ${b.x} ${b.y}" fill="none" stroke="${color}" stroke-width="1.6"><title>${e.note} (權重 ${e.weight})</title></path>`;
      }
      const isHome = e.direction === "home";
      const color = isHome ? "#00f5ff" : "#ff00aa";
      const marker = isHome ? "url(#arrow-cyan)" : "url(#arrow-mag)";
      const strokeW = Math.max(1.8, Math.min(4.2, e.weight * 8));
      return `<line class="edge-flow" x1="${a.x}" y1="${a.y}" x2="${b.x}" y2="${b.y}" stroke="${color}" stroke-width="${strokeW}" marker-end="${marker}"><title>${a.name} → ${b.name} (${e.note}, 權重 ${e.weight})</title></line>`;
    })
    .join("");

  const nodeSvg = Object.values(pos)
    .map((n) => {
      const isOut = n.status === "Out";
      const fill = isOut ? "#ff2a6d" : n.team === "home" ? "#00f5ff" : "#ff00aa";
      const labelX = n.team === "home" ? n.x - 14 : n.x + 14;
      const anchor = n.team === "home" ? "end" : "start";
      const shortName = n.name.length > 18 ? n.name.slice(0, 17) + "…" : n.name;
      return `
        <g>
          <circle cx="${n.x}" cy="${n.y}" r="${isOut ? 6 : 8}" fill="${fill}" fill-opacity="0.28" stroke="${fill}" stroke-width="2" ${isOut ? 'stroke-dasharray="3,2"' : ""}>
            <title>${escapeHtml(n.name)} (${escapeHtml(n.pos)}) · VORP ${n.vorp} · ${escapeHtml(n.status)}</title>
          </circle>
          <text x="${labelX}" y="${n.y + 4}" fill="#eef7ff" font-size="10.2" text-anchor="${anchor}">${escapeHtml(shortName)}</text>
        </g>`;
    })
    .join("");

  wrap.innerHTML = `
    <svg viewBox="0 0 ${W} ${H}" width="100%" height="225">
      <defs>
        <marker id="arrow-cyan" viewBox="0 0 10 10" refX="14" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
          <path d="M 0 1 L 10 5 L 0 9 z" fill="#00f5ff" />
        </marker>
        <marker id="arrow-mag" viewBox="0 0 10 10" refX="14" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
          <path d="M 0 1 L 10 5 L 0 9 z" fill="#ff00aa" />
        </marker>
      </defs>
      <text x="162" y="16" fill="#00f5ff" font-size="11" font-weight="700" text-anchor="middle">主：${escapeHtml(homeName)}</text>
      <text x="${W - 162}" y="16" fill="#ff00aa" font-size="11" font-weight="700" text-anchor="middle">客：${escapeHtml(awayName)}</text>
      ${edgeSvg}
      ${nodeSvg}
    </svg>
  `;
}

function renderCalibrationSVG(bins) {
  const W = 440, H = 240, pad = 36;
  const pts = bins
    .filter((b) => b.count > 0 && b.predicted_avg !== null)
    .map((b) => {
      const x = pad + (b.predicted_avg / 100) * (W - pad * 2);
      const y = H - pad - (b.actual_rate / 100) * (H - pad * 2);
      return { x, y, ...b };
    });

  const polyline = pts.map((p) => `${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(" ");
  const circles = pts
    .map(
      (p) =>
        `<circle cx="${p.x}" cy="${p.y}" r="5" fill="#38bdf8" stroke="#0b1120" stroke-width="2">
          <title>${p.bin}: 預測 ${p.predicted_avg}% vs 實際 ${p.actual_rate}% (n=${p.count})</title>
        </circle>`
    )
    .join("");

  document.getElementById("calibration-chart").innerHTML = `
    <svg viewBox="0 0 ${W} ${H}" width="100%" height="240">
      <line x1="${pad}" y1="${H - pad}" x2="${W - pad}" y2="${H - pad}" stroke="#475569" />
      <line x1="${pad}" y1="${pad}" x2="${pad}" y2="${H - pad}" stroke="#475569" />
      <line x1="${pad}" y1="${H - pad}" x2="${W - pad}" y2="${pad}" stroke="#64748b" stroke-dasharray="5,5" />
      <polyline fill="none" stroke="#38bdf8" stroke-width="2.5" points="${polyline}" />
      ${circles}
      <text x="${W / 2}" y="${H - 8}" fill="#94a3b8" font-size="11" text-anchor="middle">模型預測勝率 (%)</text>
      <text x="12" y="${H / 2}" fill="#94a3b8" font-size="11" transform="rotate(-90 12 ${H / 2})" text-anchor="middle">實際勝率 (%)</text>
    </svg>
  `;
}

// ---------------------------------------------------------------------------
// Knowledge Vault Tab
// ---------------------------------------------------------------------------
async function loadVault() {
  // Strictly filter Knowledge Vault by currently selected sport so baseball teams NEVER appear under basketball!
  const reqSport = state.sport;
  const v = await api(`/api/vault?sport=${reqSport}`);
  if (reqSport !== state.sport) return;
  const dbEl = document.getElementById("vault-db-backend");
  if (dbEl && v.db_backend) {
    dbEl.textContent = `目前篩選運動：${reqSport.toUpperCase()} ｜ 儲存引擎：${v.db_backend.label}`;
  }

  document.getElementById("vault-kpis").innerHTML = `
    <div class="kpi-box"><span>累計預測紀錄</span><strong>${v.total_predictions}</strong></div>
    <div class="kpi-box"><span>歷史命中率</span><strong style="color:var(--success)">${v.hit_rate}%</strong></div>
    <div class="kpi-box"><span>黃金命中盤</span><strong>${v.verified_hits_count}</strong></div>
    <div class="kpi-box"><span>失準復盤數</span><strong style="color:var(--danger)">${v.post_mortem_count}</strong></div>
    <div class="kpi-box"><span>平均 Brier Score</span><strong>${v.avg_brier_score}</strong></div>
    <div class="kpi-box"><span>資料庫狀態</span><strong>${v.db_backend?.persistent_cloud ? "Turso 雲端" : `${v.db_size_kb} KB`}</strong></div>
  `;

  // Render Statistical Brake & Shadow Mode Governance Panel
  const gov = v.governance;
  if (gov) {
    const metaEl = document.getElementById("governance-meta");
    if (metaEl) {
      metaEl.textContent = `防過度擬合保護：單一運動須滿 ${gov.min_samples_for_adaptation} 場始可提案微調 ｜ 單次幅度上限 ±${gov.max_single_step_pct}% ｜ 總偏移上限 ±${gov.max_total_drift_pct}% ｜ 影子測試期 ${gov.shadow_eval_window} 場`;
    }
    const brakeBox = document.getElementById("vault-brake-box");
    if (brakeBox) {
      brakeBox.innerHTML =
        `<h4 style="margin:0 0 8px;color:var(--primary)">📊 各運動統計煞車進度（樣本門檻）</h4>` +
        gov.brake_by_sport
          .map((b) => {
            const pct = Math.min(100, Math.round((b.samples / Math.max(1, b.min_required)) * 100));
            return `
              <div class="cause-row">
                <div style="display:flex;justify-content:space-between">
                  <span><strong>${escapeHtml(b.sport)}</strong> · 學習率衰減 η=${b.lr_decay}</span>
                  <span>${b.samples}/${b.min_required} 場 (${b.unlocked ? '<strong style="color:var(--success)">🔓 已達門檻</strong>' : '<strong style="color:var(--warning)">🛑 煞車鎖定中</strong>'})</span>
                </div>
                <div class="cause-bar-bg"><div class="cause-bar-fill" style="width:${pct}%"></div></div>
              </div>`;
          })
          .join("");
    }
    const shadowBox = document.getElementById("vault-shadow-box");
    if (shadowBox) {
      const exps = gov.shadow_experiments || [];
      shadowBox.innerHTML =
        `<h4 style="margin:0 0 8px;color:var(--magenta)">🧪 影子測試實驗室 (Shadow Mode A/B)</h4>` +
        (exps.length
          ? exps
              .map(
                (e) => `
              <div class="vault-item ${e.status === "promoted" ? "hit" : ""}">
                <strong>${escapeHtml(e.sport)}</strong> · 狀態：<span class="status-tag ${e.status === "promoted" ? "st-Active" : e.status === "observing" ? "st-Questionable" : "st-Out"}">${escapeHtml(e.status)}</span> (${e.eval_samples}/${e.eval_target} 場)<br/>
                <span class="muted-sm">${escapeHtml(e.rationale)}</span><br/>
                <span class="muted-sm">線上 Brier: <strong>${e.prod_avg_brier ?? "-"}</strong> vs 影子 Brier: <strong>${e.shadow_avg_brier ?? "-"}</strong></span>
              </div>`
              )
              .join("")
          : `<div class="muted-sm">目前各運動尚在累積統計煞車樣本（滿 ${gov.min_samples_for_adaptation} 場自動啟動影子對照測試），保護線上模型不受短期爆冷過度擬合。</div>`);
    }
  }

  const maxCause = Math.max(1, ...(v.cause_breakdown.map((c) => c.count) || [1]));
  document.getElementById("vault-causes").innerHTML =
    v.cause_breakdown
      .map(
        (c) => `
      <div class="cause-row">
        <div style="display:flex;justify-content:space-between">
          <span>${c.cause}</span><strong>${c.count} 筆</strong>
        </div>
        <div class="cause-bar-bg">
          <div class="cause-bar-fill" style="width:${(c.count / maxCause) * 100}%"></div>
        </div>
      </div>`
      )
      .join("") || `<div class="muted-sm">尚無失準復盤紀錄。</div>`;

  document.getElementById("vault-rules-body").innerHTML =
    v.adaptive_rules
      .map(
        (r) => `
      <tr>
        <td>${r.sport}</td>
        <td>${FACTOR_LABELS[r.factor_name] || r.factor_name}</td>
        <td><strong>${r.weight_delta >= 0 ? "+" : ""}${r.weight_delta}</strong></td>
        <td>${r.rationale}</td>
      </tr>`
      )
      .join("") || `<tr><td colspan="4" class="muted-sm">冷啟動階段：目前採用預設基準權重。</td></tr>`;

  document.getElementById("vault-hits-list").innerHTML =
    v.verified_hits
      .map(
        (h) => `
      <div class="vault-item hit">
        <strong>${h.matchup}</strong> (${h.sport}) · 預測主勝 ${h.predicted_home_prob}% · 信心 ${h.confidence}<br/>
        <span class="muted-sm">${h.lesson}</span>
      </div>`
      )
      .join("") || `<div class="muted-sm">尚無黃金命中盤。</div>`;

  document.getElementById("vault-errors-list").innerHTML =
    v.error_postmortems
      .map(
        (e) => `
      <div class="vault-item err">
        <strong>${e.matchup}</strong> (${e.sport}) · 預測主勝 ${e.predicted_home_prob}% · Brier ${e.brier_error}<br/>
        <span style="color:#fda4af">主因：${e.root_cause}</span><br/>
        <span class="muted-sm">修正心法：${e.lesson}</span>
      </div>`
      )
      .join("") || `<div class="muted-sm">尚無失準復盤紀錄。</div>`;
}

async function runVaultDistill() {
  const btn = document.getElementById("btn-distill-vault");
  const reportBox = document.getElementById("vault-distill-report");
  btn.disabled = true;
  btn.textContent = "⏳ AI 復盤瘦身中...";
  try {
    const res = await api("/api/vault/distill", { method: "POST" });
    reportBox.textContent = `【復盤瘦身完成｜清理 ${res.pruned_records} 筆低訊號常規紀錄｜引擎：${res.provider}】\n${res.report}`;
    reportBox.classList.remove("hidden");
    await loadVault();
  } finally {
    btn.disabled = false;
    btn.textContent = "✨ 一鍵執行 AI 復盤瘦身";
  }
}

// ---------------------------------------------------------------------------
// Events & Initialization
// ---------------------------------------------------------------------------
function bindEvents() {
  // Sport switcher (with race-condition guard so slow responses never overwrite new sport)
  document.querySelectorAll(".sport-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      document.querySelectorAll(".sport-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.sport = btn.dataset.sport;
      const seq = ++state.sportSwitchSeq;
      const ok = await loadTeamsForSport(state.sport, seq);
      if (!ok || seq !== state.sportSwitchSeq) return;
      await runPrediction();
      if (seq !== state.sportSwitchSeq) return;
      if (document.getElementById("tab-tomorrow").classList.contains("active")) {
        await loadTomorrowBoard();
      }
      if (document.getElementById("tab-grading").classList.contains("active")) {
        await loadDailyGrading(false);
      }
      if (document.getElementById("tab-backtest").classList.contains("active")) {
        await loadBacktest();
      }
      if (document.getElementById("tab-vault").classList.contains("active")) {
        await loadVault();
      }
    });
  });

  // Main tabs
  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      document.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
      document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
      btn.classList.add("active");
      const target = btn.dataset.tab;
      document.getElementById(`tab-${target}`).classList.add("active");
      if (target === "tomorrow") await loadTomorrowBoard();
      if (target === "grading") await loadDailyGrading(false);
      if (target === "backtest") await loadBacktest();
      if (target === "vault") await loadVault();
    });
  });

  document.getElementById("home-select").addEventListener("change", runPrediction);
  document.getElementById("away-select").addEventListener("change", runPrediction);
  document.getElementById("btn-predict").addEventListener("click", runPrediction);
  document.getElementById("btn-ai").addEventListener("click", runAIAnalysis);

  document.getElementById("btn-swap").addEventListener("click", () => {
    const h = document.getElementById("home-select");
    const a = document.getElementById("away-select");
    const tmp = h.value;
    h.value = a.value;
    a.value = tmp;
    runPrediction();
  });

  document.getElementById("btn-log-home-win").addEventListener("click", () => recordManualOutcome(1));
  document.getElementById("btn-log-away-win").addEventListener("click", () => recordManualOutcome(0));
  document.getElementById("btn-refresh-tomorrow").addEventListener("click", loadTomorrowBoard);
  document.getElementById("btn-sync-grade").addEventListener("click", () => loadDailyGrading(true));
  document.getElementById("btn-run-backtest").addEventListener("click", loadBacktest);
  document.getElementById("btn-distill-vault").addEventListener("click", runVaultDistill);

  // AI API Config Modal events
  document.getElementById("btn-open-ai-modal").addEventListener("click", openAIConfigModal);
  document.getElementById("btn-close-ai-modal").addEventListener("click", () => {
    document.getElementById("ai-config-modal").classList.add("hidden");
  });
  document.getElementById("ai-config-modal").addEventListener("click", (e) => {
    if (e.target.id === "ai-config-modal") {
      document.getElementById("ai-config-modal").classList.add("hidden");
    }
  });
  document.getElementById("btn-save-ai-config").addEventListener("click", saveAIConfig);
  document.getElementById("btn-clear-ai-keys").addEventListener("click", clearAIKeys);

  initLayoutMode();
  init3DTiltEffect();

  document.getElementById("btn-force-sync").addEventListener("click", async () => {
    const btn = document.getElementById("btn-force-sync");
    btn.disabled = true;
    btn.textContent = "同步中...";
    try {
      const sched = await api("/api/scheduler/trigger", { method: "POST" });
      updateSchedulerUI(sched);
      await loadTeamsForSport(state.sport);
      await runPrediction();
    } finally {
      btn.disabled = false;
      btn.textContent = "↻ 立即同步";
    }
  });

  // Live 1-second countdown tick
  setInterval(() => {
    if (state.secondsRemaining > 0) {
      state.secondsRemaining -= 1;
      document.getElementById("countdown-timer").textContent = formatTimer(state.secondsRemaining);
    } else {
      api("/api/scheduler/status").then(updateSchedulerUI).catch(() => {});
    }
  }, 1000);
}

(async function init() {
  bindEvents();
  await loadMeta();
  await loadTeamsForSport(state.sport);
  await runPrediction();
})();
