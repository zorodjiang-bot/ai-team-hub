const VIEW_META = {
  roles: {
    title: "总览与岗位",
    subtitle: "固定/流动岗位编制、四维上下文健康度与 Git Worktree 实时雷达",
  },
  tasks: {
    title: "任务 DAG 与契约",
    subtitle: "跨岗位前置依赖看板（完工自动解锁）与共享接口契约",
  },
  sync: {
    title: "跨同事协同",
    subtitle: "每人独占 Git 隐藏通道（零污染 main）、总监增量简报与 L2 熔断工单",
  },
  triage: {
    title: "前台分诊与模板",
    subtitle: "Mode A/B 新对话自动派单规则、实时路由模拟与便携团队模板",
  },
  ops: {
    title: "动态、信箱与接入",
    subtitle: "T3 待执行队列、跨岗位信箱、审计时间轴与 MCP / Hooks 配置中心",
  },
};

const urlParams = new URLSearchParams(window.location.search);
const urlTab = urlParams.get("tab");
const urlTaskView = urlParams.get("task_view");
const urlOpsSubTab = urlParams.get("ops_subtab");
const state = {
  hub: null,
  currentKey: null,
  bundle: null,
  activeTab: (urlTab && VIEW_META[urlTab]) ? urlTab : (localStorage.getItem("ath_tab") || "roles"),
  editingRoleId: null,
  readModelChain: null,
  docRoleId: null,
  completingTaskId: null,
  replyingTicketId: null,
  activeCfgTab: "claude_cli_cmd",
  roleFilter: "all",
  taskRoleFilter: "",
  taskStatusFilter: "all",
  taskSearch: "",
  taskViewMode: urlTaskView === "list" ? "list" : (urlTaskView === "board" || urlTaskView === "kanban") ? "board" : (localStorage.getItem("ath_task_view") || "list"),
  taskCollapsedGroups: { done: true },
  activeOpsSubTab: ["inbox", "events", "setup"].includes(urlOpsSubTab) ? urlOpsSubTab : (localStorage.getItem("ath_ops_subtab") || "inbox"),
  inboxFilter: "unread",
  inboxRoleFilter: "",
  selectedInboxId: null,
  eventKindFilter: "all",
};

const CATEGORY_SVGS = {
  lead: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><polygon points="12 2 19 6 19 14 12 18 5 14 5 6 12 2"/><circle cx="12" cy="10" r="2.2"/><path d="M5 20h14"/></svg>`,
  data: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v6c0 1.66 3.58 3 8 3s8-1.34 8-3V5"/><path d="M4 11v6c0 1.66 3.58 3 8 3s8-1.34 8-3v-6"/></svg>`,
  dev: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><polyline points="16 18 22 12 16 6"/><polyline points="8 6 2 12 8 18"/><line x1="14" y1="4" x2="10" y2="20"/></svg>`,
  research: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><polyline points="22 12 18 12 15 21 9 3 6 12 2 12"/></svg>`,
  qa: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/><polyline points="9 12 11 14 15 10"/></svg>`,
  ops: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="M12 3v4"/><path d="M12 12l4-4"/><circle cx="12" cy="12" r="2"/></svg>`,
  explore: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><polygon points="12 2 15 9 22 12 15 15 12 22 9 15 2 12 9 9 12 2"/></svg>`,
};

const $ = (id) => document.getElementById(id);

function initTheme() {
  const urlTheme = urlParams.get("theme");
  if (urlTheme === "light" || urlTheme === "dark") {
    document.documentElement.dataset.theme = urlTheme;
    return;
  }
  const saved = localStorage.getItem("ath_theme");
  if (saved === "light" || saved === "dark") {
    document.documentElement.dataset.theme = saved;
  }
}

function normalizeDisplayText(raw) {
  return String(raw ?? "").replace(/\\n/g, "\n").trim();
}

function formatShortTime(isoStr) {
  if (!isoStr) return "-";
  const d = new Date(isoStr);
  if (Number.isNaN(d.getTime())) return String(isoStr).slice(0, 16);
  const pad = (n) => String(n).padStart(2, "0");
  return `${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function showToast(msg) {
  const el = $("toast");
  el.textContent = msg;
  el.classList.remove("hidden");
  clearTimeout(showToast._t);
  showToast._t = setTimeout(() => el.classList.add("hidden"), 3200);
}

async function api(url, opts = {}) {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json" },
    ...opts,
  });
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
  return data;
}

function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function extractThreadUrl(linkMd) {
  const m = String(linkMd || "").match(/\((t3-thread:\/\/[^)]+)\)/);
  return m ? m[1] : "";
}

function setActiveTab(tabKey) {
  const key = VIEW_META[tabKey] ? tabKey : "roles";
  state.activeTab = key;
  localStorage.setItem("ath_tab", key);
  document.querySelectorAll(".nav-item[data-tab]").forEach((b) => {
    b.classList.toggle("active", b.dataset.tab === key);
  });
  document.querySelectorAll(".tab-panel").forEach((p) => {
    p.classList.toggle("active", p.id === `panel-${key}`);
  });
  $("topbarTitle").textContent = VIEW_META[key].title;
  $("topbarSubtitle").textContent = VIEW_META[key].subtitle;
  closeMobileSidebar();
}

function closeMobileSidebar() {
  $("sidebar")?.classList.remove("open");
  $("sidebarScrim")?.classList.remove("open");
}

async function loadHub(selectKey = null) {
  state.hub = await api("/api/hub");
  if (state.hub?.version && $("brandVer")) {
    $("brandVer").textContent = `v${state.hub.version}`;
  }
  const sel = $("projectSelect");
  sel.innerHTML = "";
  const initialized = state.hub.projects.filter((p) => p.initialized);
  if (!initialized.length) {
    sel.innerHTML = `<option value="">尚未接入项目</option>`;
    state.currentKey = null;
    state.bundle = null;
    renderEmptyHub();
    return;
  }
  initialized.forEach((p) => {
    const opt = document.createElement("option");
    opt.value = p.project_key;
    opt.textContent = `${p.project_name || p.name} (${p.summary?.total_roles ?? 0}岗)`;
    sel.appendChild(opt);
  });
  const target = selectKey || state.currentKey || initialized[0].project_key;
  state.currentKey = initialized.some((p) => p.project_key === target)
    ? target
    : initialized[0].project_key;
  sel.value = state.currentKey;
  await loadProject(state.currentKey);
}

async function loadProject(pkey) {
  state.currentKey = pkey;
  state.bundle = await api(`/api/projects/${encodeURIComponent(pkey)}`);
  renderAll();
}

function renderEmptyHub() {
  $("kpiStrip").innerHTML = "";
  $("modelHealth").classList.add("hidden");
  $("automationSection").classList.add("hidden");
  $("permanentGrid").innerHTML = `<div class="empty">点击左侧「+ 接入 / 新建项目」，30 秒初始化你的第一支 AI 团队。</div>`;
  $("ephemeralGrid").innerHTML = "";
}

function renderAll() {
  if (!state.bundle) return;
  renderKpis();
  renderModelHealth();
  renderRoleGrids();
  renderWorktreeRadar();
  renderScheduleRadar();
  renderDagBoard();
  renderContracts();
  renderSyncPanel();
  renderTriagePanel();
  renderConfigSnippet();
  renderActivityPanel();
}

function setBadge(id, count) {
  const el = $(id);
  if (!el) return;
  if (count > 0) {
    el.textContent = count;
    el.classList.remove("hidden");
  } else {
    el.classList.add("hidden");
  }
}

function renderKpis() {
  const s = state.bundle.summary || {};
  const ts = state.bundle.task_summary || {};
  const tks = state.bundle.sync_ticket_summary || {};
  const peerAlerts = (tks.open_for_me || 0) + (s.file_collision_count || 0);

  if ($("navRoleCount")) $("navRoleCount").textContent = s.total_roles || 0;
  setBadge("pendingBadge", s.pending_action_count || 0);
  setBadge("readyTaskBadge", ts.ready || 0);
  setBadge("unreadInboxBadge", s.unread_inbox_count || 0);
  setBadge("peerAlertBadge", peerAlerts);

  $("kpiStrip").innerHTML = `
    <div class="kpi-card">
      <div class="kpi-label"><span>在岗 / 总编制</span><span class="dot ${s.active_count ? "dot-green" : "dot-idle"}"></span></div>
      <div class="kpi-val">${s.active_count || 0} <span class="muted">/ ${s.total_roles || 0}</span></div>
      <div class="kpi-sub">固定 ${s.permanent_count || 0} · 流动 ${s.ephemeral_count || 0}</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label"><span>上下文换班预警</span><span class="dot ${s.handoff_alert_count ? "dot-yellow" : "dot-green"}"></span></div>
      <div class="kpi-val" style="color:${s.handoff_alert_count ? "var(--amber)" : "var(--text)"}">${s.handoff_alert_count || 0}</div>
      <div class="kpi-sub">${s.handoff_alert_count ? "四维指标有岗位触达阈值" : "全员上下文窗口健康"}</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label"><span>DAG 任务进度</span><span class="dot ${(ts.blocked || 0) ? "dot-yellow" : "dot-green"}"></span></div>
      <div class="kpi-val">${ts.ready || 0} <span class="muted">就绪 / ${ts.blocked || 0} 阻塞</span></div>
      <div class="kpi-sub">进行中 ${ts.in_progress || 0} · 已完工 ${ts.done || 0} · 契约 ${s.contract_count || 0}</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label"><span>Worktree 与协同</span><span class="dot ${peerAlerts ? "dot-red" : (s.dirty_worktree_count ? "dot-yellow" : "dot-green")}"></span></div>
      <div class="kpi-val">${s.worktree_count || 0} <span class="muted">工作树</span></div>
      <div class="kpi-sub">${s.file_collision_count ? `⚠ ${s.file_collision_count} 处文件撞车预警` : (s.dirty_worktree_count ? `${s.dirty_worktree_count} 个含未提交改动` : "全部工作区干净")}</div>
    </div>
  `;
}

function renderWorktreeChip(wt) {
  if (!wt) return "";
  const dirtyTag = wt.dirty_count > 0
    ? `<span class="wt-badge wt-dirty">● ${wt.dirty_count} 脏文件</span>`
    : `<span class="wt-badge wt-clean">✓ 干净</span>`;
  const divTag = (wt.ahead_main > 0 || wt.behind_main > 0)
    ? `<span class="wt-badge ${wt.behind_main > 0 ? "wt-behind" : "wt-ahead"}">↑${wt.ahead_main} ↓${wt.behind_main}</span>`
    : (wt.is_main ? `<span class="wt-badge wt-main">主仓</span>` : `<span class="wt-badge wt-clean">对齐 main</span>`);
  return `
    <div class="wt-strip">
      <span class="mono wt-branch" title="${escapeHtml(wt.branch)}">${escapeHtml(wt.branch)} <span class="muted">@${escapeHtml(wt.head_short)}</span></span>
      <div class="wt-badges">${dirtyTag}${divTag}</div>
    </div>
  `;
}

function getRoleWorkload(roleId) {
  const tasks = state.bundle?.tasks || [];
  const inboxes = state.bundle?.inboxes || [];
  let inProg = 0;
  let ready = 0;
  let blocked = 0;
  for (const t of tasks) {
    if (t.owner_role !== roleId) continue;
    if (t.effective_status === "in_progress") inProg += 1;
    else if (t.effective_status === "ready") ready += 1;
    else if (t.effective_status === "blocked") blocked += 1;
  }
  const unread = inboxes.filter((m) => m.to_role === roleId && !m.acked).length;
  return { inProg, ready, blocked, unread };
}

function isDirectorRole(r) {
  const fb = state.bundle?.config?.triage?.fallback_role_id || "";
  return r.category === "lead" || (fb && r.role_id === fb);
}

function renderModelHealth() {
  const panel = $("modelHealth");
  const { model_health: health, model_watch: watch } = state.bundle;
  panel.classList.toggle("hidden", !health && !watch);
  if (!health && !watch) return;

  const watchLabel = { ok: "监听正常", error: "监听异常", off: "监听未开启", stale: "监听记录已过期" };
  const watchText = [watchLabel[watch?.status] || "暂无监听记录",
    watch?.tracked != null && `跟踪 ${watch.tracked} 项`, watch?.updated_at && formatShortTime(watch.updated_at)];
  const issues = [watch?.error, ...(watch?.alerts || []).map((a) => `${a.role_id} · ${a.reason}`)].filter(Boolean);
  const labels = { cooldown: "冷却中", exhausted: "已耗尽", low: "余额偏低", available: "有余额", unknown: "用量未知" };
  const grouped = new Map();
  for (const row of health || []) {
    const key = JSON.stringify([row.provider, !!row.model, row.status, row.remaining_percent, row.reason, row.until]);
    if (!grouped.has(key)) grouped.set(key, { ...row, models: [] });
    if (row.model) grouped.get(key).models.push(row.model);
  }
  const channels = [...grouped.values()].map((row) => {
    const name = [row.provider, row.models.join("、")].filter(Boolean).join(" / ");
    const label = labels[row.status] || "用量未知";
    const remaining = row.remaining_percent;
    const percent = remaining > 0 && remaining < 0.01 ? "<0.01" : remaining?.toLocaleString("zh-CN", { maximumFractionDigits: 2 });
    const quota = remaining == null ? "" : `剩余 ${percent}%`;
    const time = row.until && formatShortTime(row.until * 1000);
    const expiry = time && (row.status === "cooldown" ? `冷却至 ${time}` : `${time} 重置`);
    const warning = ["low", "cooldown", "exhausted"].includes(row.status);
    return `<li>
      <span class="mono">${escapeHtml(name)}</span>
      <span class="${warning ? "model-warning" : ""}">${escapeHtml([label, quota].filter(Boolean).join(" · "))}</span>
      <span>${escapeHtml([row.reason, expiry].filter(Boolean).join(" · "))}</span>
    </li>`;
  });
  panel.innerHTML = `
    <div class="model-heading">
      <h4>模型渠道与监听</h4>
      <span class="${["error", "stale"].includes(watch?.status) ? "model-warning" : ""}">
        ${escapeHtml(watchText.filter(Boolean).join(" · "))}
      </span>
    </div>
    ${issues.map((message) => `<div class="model-warning">${escapeHtml(message)}</div>`).join("")}
    ${channels.length ? `<ul>${channels.join("")}</ul>` : '<div class="sub">暂无渠道用量或冷却记录</div>'}`;
}

function renderRoleModels(role) {
  const { active_model: active, executed_model: executed, model_event: event } = role.runtime;
  const describe = (entry) => [entry.provider, entry.model, entry.effort === "default" ? "默认" : entry.effort].filter(Boolean).join(" / ");
  const primary = role.model_binding ? describe(role.model_binding) : "尚未指定";
  const backups = role.model_fallbacks || [];
  const reported = executed ? [active?.provider, executed].filter(Boolean).join(" / ") : active && describe(active);
  const status = { ready: "待启动", blocked: "受阻", exhausted: "无可用候选", active: "已上岗" }[event?.status];
  const rank = Number.isInteger(event?.index) ? (event.index ? `备选 ${event.index}` : "主模型") : "";
  const planned = event?.status === "ready" && event.binding && describe(event.binding);
  const detail = status && [status, planned, event.reason || rank, event.at && formatShortTime(event.at)].filter(Boolean).join(" · ");
  const warning = event?.status === "blocked" || event?.status === "exhausted";
  return `
    <div class="role-models">
      <div>主模型 <span class="mono">${escapeHtml(primary)}</span>
        <span class="model-count" title="${escapeHtml(backups.map(describe).join("\n"))}">备选 ${backups.length}</span>
        ${role.model_scope === "local" ? '<span class="model-count local-scope">本机覆盖</span>' : ""}
      </div>
      <div>${reported ? `${executed ? "实际执行" : "已核对绑定"} <span class="mono">${escapeHtml(reported)}</span>` : "尚无运行回报"}</div>
      ${detail ? `<div class="${warning ? "model-warning" : ""}">${escapeHtml(detail)}</div>` : ""}
    </div>`;
}

function renderRoleCard(r) {
  const catKey = state.bundle.categories[r.category] ? r.category : "dev";
  const cat = state.bundle.categories[catKey] || { label: r.category };
  const rt = r.runtime;
  const h = r.health;
  const eff = h.effective_budget || r.handoff_budget;
  const url = extractThreadUrl(rt.thread_link);
  const reasons = (h.trigger_reasons || []).join("；");
  const isDirector = isDirectorRole(r) && r.tenure === "permanent";
  const isStarred = !!rt.starred;
  const needsHandoff = h.level === "red" || h.level === "yellow";
  const glyph = CATEGORY_SVGS[catKey] || CATEGORY_SVGS.dev;
  const wl = getRoleWorkload(r.role_id);

  // Unified concise status pill (zero duplicate redundant alert banners)
  let statusText = `${h.label}`;
  if (h.level === "red") {
    statusText = rt.compaction_count > 0 ? `建议换班 · 压缩×${rt.compaction_count}` : "建议换班";
  } else if (h.level === "yellow") {
    statusText = rt.compaction_count > 0 ? `接近阈值 · 压缩×${rt.compaction_count}` : "接近阈值";
  } else if (h.level === "green") {
    statusText = `健康 · ${h.tier_label || "1M"}`;
  }

  const workloadChips = [
    wl.inProg ? `<span class="work-chip work-chip-accent">进行中 ${wl.inProg}</span>` : "",
    wl.ready ? `<span class="work-chip">待领 ${wl.ready}</span>` : "",
    wl.blocked ? `<span class="work-chip">阻塞 ${wl.blocked}</span>` : "",
    wl.unread ? `<span class="work-chip work-chip-hot">未读信箱 ${wl.unread}</span>` : "",
  ].filter(Boolean).join("");

  const focusContent = rt.summary
    ? normalizeDisplayText(rt.summary)
    : (r.deliverable_goal ? normalizeDisplayText(r.deliverable_goal) : normalizeDisplayText(r.mission));
  const focusLabel = rt.summary ? "当前进展" : (r.deliverable_goal ? "交付目标" : "岗位职责");

  const metersHtml = `
    <div class="meters">
      <div>
        <div class="meter-label"><span>交互密度</span><span>${rt.item_count} / ${eff.max_items}</span></div>
        <div class="bar"><div class="bar-fill fill-${h.level}" style="width:${Math.min(100, h.item_pct)}%"></div></div>
      </div>
      <div>
        <div class="meter-label"><span>对话轮数</span><span>${rt.run_count} / ${eff.max_runs}</span></div>
        <div class="bar"><div class="bar-fill fill-${h.level}" style="width:${Math.min(100, h.run_pct)}%"></div></div>
      </div>
    </div>
  `;

  const actionsHtml = `
    <div class="role-actions">
      <div class="role-actions-secondary">
        <button class="btn btn-secondary btn-xs" data-act="doc" data-id="${escapeHtml(r.role_id)}">交接记忆</button>
        <button class="btn btn-ghost btn-xs" data-act="edit" data-id="${escapeHtml(r.role_id)}">编辑</button>
      </div>
      <div class="role-actions-primary${r.tenure === "automation" ? " hidden" : ""}">
        ${
          r.tenure === "permanent"
            ? `<button class="btn ${needsHandoff ? "btn-handoff-urgent" : "btn-secondary"} btn-xs" data-act="handoff" data-id="${escapeHtml(r.role_id)}">${needsHandoff ? "⚡ 立即换班" : "触发换班"}</button>`
            : `<button class="btn btn-secondary btn-xs" data-act="retire" data-id="${escapeHtml(r.role_id)}">完工退场</button>`
        }
        ${
          url
            ? `<a class="btn btn-primary btn-xs" href="${escapeHtml(url)}">↗ 打开对话</a>`
            : `<button class="btn btn-primary btn-xs" data-act="launch" data-id="${escapeHtml(r.role_id)}">▶ 拉起上岗</button>`
        }
      </div>
    </div>
  `;

  const headerHtml = `
    <div class="role-top">
      <div class="role-ident">
        <div class="role-glyph" title="${escapeHtml(cat.label)}">${glyph}</div>
        <div class="role-title-block">
          <div class="role-title-row">
            <span class="role-title">${escapeHtml(rt.live_title)}</span>
            ${isDirector ? `<span class="director-crest">总控中枢</span>` : ""}
            ${isStarred ? `<span class="star-pill-badge">★ 特别关注</span>` : ""}
          </div>
          <div class="role-submeta">
            <span class="role-cat-tag">${escapeHtml(cat.label)}</span>
            <span>·</span>
            <span class="mono">${escapeHtml(r.role_id)}</span>
          </div>
        </div>
      </div>
      <div class="role-top-right">
        <span class="health-badge health-${h.level}" title="${escapeHtml(reasons || h.label)}">
          <span class="dot dot-${h.level}"></span>${escapeHtml(statusText)}
        </span>
        <button
          type="button"
          class="btn-star ${isStarred ? "is-starred" : ""}"
          data-star-role="${escapeHtml(r.role_id)}"
          data-star-next="${isStarred ? "0" : "1"}"
          title="${isStarred ? "取消特别关注" : "设为特别关注（置顶高亮并展开实时动态）"}"
        >${isStarred ? "★ 已关注" : "☆ 关注"}</button>
      </div>
    </div>
    ${renderRoleModels(r)}
  `;

  const cardClasses = [
    "role-card",
    `role-cat-${catKey}`,
    isDirector ? "role-director" : "",
    isStarred ? "role-starred" : "",
    rt.status === "retired" ? "retired" : "",
  ].filter(Boolean).join(" ");

  if (isDirector) {
    return `
      <article class="${cardClasses}">
        ${headerHtml}
        <div class="director-body">
          <div class="director-col">
            <div class="role-focus-box">
              <div class="role-focus-label">
                <span>${escapeHtml(focusLabel)}</span>
                ${rt.updated_at ? `<span class="mono">${escapeHtml(formatShortTime(rt.updated_at))}</span>` : ""}
              </div>
              <div class="role-focus-text">${escapeHtml(focusContent)}</div>
            </div>
            <p class="role-mission-line" title="${escapeHtml(r.mission)}">职责：${escapeHtml(r.mission)}</p>
          </div>
          <div class="director-col">
            ${renderWorktreeChip(r.worktree_status)}
            ${metersHtml}
            ${reasons ? `<div class="reason-strip reason-${h.level}"><strong>预警：</strong>${escapeHtml(reasons)}</div>` : ""}
            ${workloadChips ? `<div class="role-workload">${workloadChips}</div>` : ""}
          </div>
        </div>
        ${actionsHtml}
      </article>
    `;
  }

  return `
    <article class="${cardClasses}">
      ${headerHtml}
      <div class="role-focus-box">
        <div class="role-focus-label">
          <span>${escapeHtml(focusLabel)}</span>
          ${rt.updated_at ? `<span class="mono">${escapeHtml(formatShortTime(rt.updated_at))}</span>` : ""}
        </div>
        <div class="role-focus-text" title="${escapeHtml(focusContent)}">${escapeHtml(focusContent)}</div>
      </div>
      ${reasons ? `<div class="reason-strip reason-${h.level}"><strong>预警：</strong>${escapeHtml(reasons)}</div>` : ""}
      ${renderWorktreeChip(r.worktree_status)}
      ${metersHtml}
      ${workloadChips ? `<div class="role-workload">${workloadChips}</div>` : ""}
      <p class="role-mission-line" title="${escapeHtml(r.mission)}">职责：${escapeHtml(r.mission)}</p>
      ${actionsHtml}
    </article>
  `;
}

function renderRoleGrids() {
  const roles = state.bundle.roles || [];
  const allPerm = roles.filter((r) => r.tenure === "permanent");
  const eph = roles.filter((r) => r.tenure === "ephemeral");
  const automation = roles.filter((r) => r.tenure === "automation");
  $("automationSection").classList.toggle("hidden", !automation.length);
  $("automationGrid").innerHTML = automation.map(renderRoleCard).join("");

  // Sort permanent roles: Director first -> Starred watchlist -> Red/Yellow alerts -> Healthy
  const sortedPerm = [...allPerm].sort((a, b) => {
    const da = isDirectorRole(a) ? 0 : 1;
    const db = isDirectorRole(b) ? 0 : 1;
    if (da !== db) return da - db;
    const sa = a.runtime?.starred ? 0 : 1;
    const sb = b.runtime?.starred ? 0 : 1;
    if (sa !== sb) return sa - sb;
    const rank = { red: 0, yellow: 1, green: 2, idle: 3, retired: 4 };
    return (rank[a.health?.level] ?? 9) - (rank[b.health?.level] ?? 9);
  });

  const starCount = allPerm.filter((r) => r.runtime?.starred).length;
  const alertCount = allPerm.filter((r) => r.health?.level === "red" || r.health?.level === "yellow").length;
  const healthyCount = allPerm.filter((r) => r.health?.level === "green").length;

  const filterBar = $("roleFilterBar");
  if (filterBar) {
    const filters = [
      { key: "all", label: "全部岗位", count: allPerm.length, cls: "" },
      { key: "starred", label: "★ 特别关注", count: starCount, cls: "pill-star-filter" },
      { key: "alerts", label: "红黄灯预警", count: alertCount, cls: "" },
      { key: "healthy", label: "窗口健康", count: healthyCount, cls: "" },
    ];
    filterBar.innerHTML = filters
      .map(
        (f) => `
      <button type="button" class="filter-pill ${f.cls} ${state.roleFilter === f.key ? "active" : ""}" data-rfilter="${f.key}">
        <span>${f.label}</span>
        <span class="filter-pill-count">${f.count}</span>
      </button>
    `
      )
      .join("");
  }

  const visiblePerm = sortedPerm.filter((r) => {
    if (state.roleFilter === "starred") return !!r.runtime?.starred;
    if (state.roleFilter === "alerts") return r.health?.level === "red" || r.health?.level === "yellow";
    if (state.roleFilter === "healthy") return r.health?.level === "green";
    return true;
  });

  $("permCount").textContent = `(${allPerm.length})`;
  $("ephCount").textContent = `(${eph.length})`;
  $("permanentGrid").innerHTML = visiblePerm.length
    ? visiblePerm.map(renderRoleCard).join("")
    : `<div class="empty">${state.roleFilter === "starred" ? "暂未设置特别关注岗位。点击任意岗位卡片右上角「☆ 关注」即可置顶高亮盯盘。" : "当前筛选条件下暂无岗位。"}</div>`;
  $("ephemeralGrid").innerHTML = eph.length
    ? eph.map(renderRoleCard).join("")
    : `<div class="empty">当前没有进行中的流动岗位。遇到临时专题时随时拉起，做完一键归档退场。</div>`;
}

function renderWorktreeRadar() {
  const radar = state.bundle.worktree_radar;
  const wrap = $("worktreeList");
  if (!radar || !radar.is_git) {
    $("wtSummaryLine").textContent = "当前项目不是 Git 仓库，未启用 Worktree 雷达。";
    wrap.innerHTML = `<div class="empty">非 Git 仓库</div>`;
    return;
  }
  const wts = radar.worktrees || [];
  $("wtSummaryLine").textContent = `默认主线：${radar.default_branch || "HEAD"} · 共 ${wts.length} 个工作树（${radar.summary.dirty_worktrees} 个含未提交改动，${radar.summary.behind_main_worktrees} 个落后主线）`;
  wrap.innerHTML = `
    <table class="wt-table">
      <thead>
        <tr>
          <th>分支 / HEAD</th>
          <th>关联岗位</th>
          <th>工作区状态</th>
          <th>主线偏移</th>
          <th>最新提交</th>
        </tr>
      </thead>
      <tbody>
        ${wts
          .map((w) => {
            const rolesTxt = (w.matched_roles || []).map((m) => m.display_name).join("、") || "未绑定（独立实验）";
            const dirtyHtml = w.dirty_count > 0
              ? `<span class="wt-badge wt-dirty">● ${w.dirty_count}（暂存${w.staged_count}/改${w.unstaged_count}/新${w.untracked_count}）</span>`
              : `<span class="wt-badge wt-clean">✓ 干净</span>`;
            const divHtml = w.is_main
              ? `<span class="wt-badge wt-main">主工作树</span>`
              : `<span class="wt-badge ${w.behind_main > 0 ? "wt-behind" : "wt-ahead"}">↑${w.ahead_main} / ↓${w.behind_main}</span>`;
            return `
              <tr>
                <td>
                  <div class="mono"><strong>${escapeHtml(w.branch || "(detached)")}</strong> <span class="muted">${escapeHtml(w.head_short)}</span></div>
                  <div class="muted mono" style="font-size:11px;word-break:break-all">${escapeHtml(w.path)}</div>
                </td>
                <td>${escapeHtml(rolesTxt)}</td>
                <td>${dirtyHtml}</td>
                <td>${divHtml}</td>
                <td class="muted">${escapeHtml(w.last_commit_subject || w.error || "-")}</td>
              </tr>
            `;
          })
          .join("")}
      </tbody>
    </table>
  `;
}

function renderScheduleRadar() {
  const radar = state.bundle.schedule_radar;
  const wrap = $("scheduleList");
  const line = $("schedSummaryLine");
  if (!wrap || !line) return;
  if (!radar || !radar.available) {
    line.textContent = "本机未检测到 T3 定时任务数据库（非 T3 环境静默跳过）。";
    wrap.innerHTML = `<div class="empty">暂无可纳管的 T3 定时作业</div>`;
    return;
  }
  const tasks = radar.tasks || [];
  const s = radar.summary || {};
  line.textContent = `共发现 ${s.total || 0} 项定时作业（启用 ${s.enabled || 0} · 已暂停 ${s.disabled || 0}${s.failed ? ` · 异常 ${s.failed}` : ""}）· 定时会话自动豁免前台分诊，不打扰研发岗位`;
  if (!tasks.length) {
    wrap.innerHTML = `<div class="empty">当前项目暂未配置 T3 定时作业。</div>`;
    return;
  }
  wrap.innerHTML = `
    <table class="wt-table">
      <thead>
        <tr>
          <th>定时作业</th>
          <th>排程与模式</th>
          <th>归口岗位</th>
          <th>上次状态</th>
          <th>绑定线程</th>
        </tr>
      </thead>
      <tbody>
        ${tasks
          .map((t) => {
            const stBadge = !t.enabled
              ? `<span class="wt-badge wt-behind">已暂停</span>`
              : t.last_run_status === "succeeded"
                ? `<span class="wt-badge wt-clean">✓ 正常</span>`
                : t.last_run_status === "running"
                  ? `<span class="wt-badge wt-main">● 运行中</span>`
                  : t.last_run_status === "failed" || t.last_run_status === "error"
                    ? `<span class="wt-badge wt-dirty">✕ 失败</span>`
                    : `<span class="wt-badge wt-ahead">待首次触发</span>`;
            const modeTxt = t.fresh_session ? "固定复用 · freshSession" : t.thread_mode || "独立会话";
            const threadTxt = t.thread_id
              ? `${escapeHtml(t.thread_title || t.thread_id.slice(-12))} (${t.run_count || 0}次)`
              : "待首次绑定";
            return `
              <tr>
                <td>
                  <div><strong>${escapeHtml(t.title)}</strong></div>
                  ${t.last_run_error ? `<div class="muted" style="font-size:11px;color:var(--danger)">${escapeHtml(t.last_run_error.slice(0, 120))}</div>` : ""}
                </td>
                <td>
                  <div class="mono">${escapeHtml(t.schedule_label)}</div>
                  <div class="muted" style="font-size:11px">${escapeHtml(modeTxt)}</div>
                </td>
                <td>${escapeHtml(t.owner_display_name || "总监兜底")}</td>
                <td>${stBadge}</td>
                <td class="muted mono" style="font-size:11.5px">${threadTxt}</td>
              </tr>
            `;
          })
          .join("")}
      </tbody>
    </table>
  `;
}

function openTaskDetailModal(tid) {
  const t = (state.bundle?.tasks || []).find((x) => x.id === tid);
  if (!t) return;
  const roleMap = Object.fromEntries((state.bundle.roles || []).map((r) => [r.role_id, r.display_name]));
  const statusLabels = {
    in_progress: "进行中",
    ready: "就绪可认领",
    blocked: "等待上游",
    done: "已完工",
    cancelled: "已取消",
  };
  const st = t.effective_status || t.status;
  $("taskDetailTitle").textContent = `${t.id} · ${t.title}`;
  const blockers = (t.unmet_blockers || [])
    .map((b) => `<span class="dep-chip">等 ${escapeHtml(b.id)} (${escapeHtml(roleMap[b.owner_role] || b.owner_role)})</span>`)
    .join("");
  const unlocks = (t.blocks || []).length
    ? `<span class="unlock-chip">完工解锁：${escapeHtml(t.blocks.join(", "))}</span>`
    : "";

  $("taskDetailMeta").innerHTML = `
    <span class="prio prio-${escapeHtml(t.priority)}">${escapeHtml(t.priority)}</span>
    <span class="pill">${escapeHtml(statusLabels[st] || st)}</span>
    <span class="meta-chip">负责：${escapeHtml(roleMap[t.owner_role] || t.owner_role)}</span>
    ${t.updated_at ? `<span class="meta-chip mono">更新：${escapeHtml(formatShortTime(t.updated_at))}</span>` : ""}
    ${blockers}
    ${unlocks}
  `;

  const desc = normalizeDisplayText(t.description || "暂无详细说明。");
  $("taskDetailBody").innerHTML = `
    <div>
      <div class="muted" style="font-size:11.5px;margin-bottom:6px">任务说明</div>
      <div class="detail-text">${escapeHtml(desc)}</div>
    </div>
    ${
      t.evidence
        ? `<div>
            <div class="muted" style="font-size:11.5px;margin-bottom:6px">交付证据</div>
            <div class="detail-evidence">${escapeHtml(normalizeDisplayText(t.evidence))}</div>
          </div>`
        : ""
    }
  `;

  $("taskDetailFooter").innerHTML = `
    <button type="button" class="btn btn-danger btn-sm" data-tact="delete" data-tid="${escapeHtml(t.id)}">删除</button>
    <div class="spacer"></div>
    ${st === "ready" ? `<button type="button" class="btn btn-secondary btn-sm" data-tact="claim" data-tid="${escapeHtml(t.id)}">认领开工</button>` : ""}
    ${st === "in_progress" || st === "ready" ? `<button type="button" class="btn btn-primary btn-sm" data-tact="complete" data-tid="${escapeHtml(t.id)}">标记完工</button>` : ""}
    ${st === "done" ? `<button type="button" class="btn btn-secondary btn-sm" data-tact="reopen" data-tid="${escapeHtml(t.id)}">重开任务</button>` : ""}
    <button type="button" class="btn btn-ghost btn-sm" data-close="taskDetailModal">关闭</button>
  `;
  $("taskDetailModal").classList.remove("hidden");
}

function renderDagBoard() {
  const filterSel = $("taskRoleFilter");
  const curVal = state.taskRoleFilter;
  filterSel.innerHTML = `<option value="">全部岗位</option>`;
  (state.bundle.roles || []).forEach((r) => {
    const opt = document.createElement("option");
    opt.value = r.role_id;
    opt.textContent = r.display_name;
    filterSel.appendChild(opt);
  });
  filterSel.value = curVal;

  const roleMap = Object.fromEntries((state.bundle.roles || []).map((r) => [r.role_id, r.display_name]));
  const q = (state.taskSearch || "").trim().toLowerCase();
  const baseTasks = (state.bundle.tasks || []).filter((t) => {
    if (curVal && t.owner_role !== curVal) return false;
    if (q) {
      const hay = `${t.id} ${t.title} ${t.description || ""} ${t.evidence || ""}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });

  const cols = [
    { key: "in_progress", title: "进行中", dot: "dot-yellow" },
    { key: "ready", title: "就绪可认领", dot: "dot-green" },
    { key: "blocked", title: "等待上游", dot: "dot-red" },
    { key: "done", title: "已完工", dot: "dot-idle" },
  ];

  const pillsEl = $("taskStatusPills");
  if (pillsEl) {
    const counts = Object.fromEntries(cols.map((c) => [c.key, baseTasks.filter((t) => t.effective_status === c.key).length]));
    const pillDefs = [
      { key: "all", label: "全部", count: baseTasks.length, dot: "" },
      ...cols.map((c) => ({ key: c.key, label: c.title, count: counts[c.key], dot: c.dot })),
    ];
    pillsEl.innerHTML = pillDefs
      .map(
        (p) => `
      <button type="button" class="filter-pill ${state.taskStatusFilter === p.key ? "active" : ""}" data-tstatus="${p.key}">
        ${p.dot ? `<span class="dot ${p.dot}"></span>` : ""}
        <span>${p.label}</span>
        <span class="filter-pill-count">${p.count}</span>
      </button>
    `
      )
      .join("");
  }

  document.querySelectorAll("#taskViewSwitch [data-tview]").forEach((b) => {
    b.classList.toggle("active", b.dataset.tview === state.taskViewMode);
  });

  const activeCols = state.taskStatusFilter === "all"
    ? cols
    : cols.filter((c) => c.key === state.taskStatusFilter);

  const host = $("dagBoard");
  if (state.taskViewMode === "board") {
    host.className = "dag-board";
    host.innerHTML = activeCols
      .map((c) => {
        const items = baseTasks.filter((t) => t.effective_status === c.key);
        return `
          <div class="dag-col">
            <div class="dag-col-head">
              <span class="dag-col-title"><span class="dot ${c.dot}"></span>${c.title}</span>
              <span class="badge badge-muted">${items.length}</span>
            </div>
            <div class="dag-col-body">
              ${
                items.length
                  ? items
                      .map((t) => {
                        const blockers = (t.unmet_blockers || [])
                          .map((b) => `<span class="dep-chip">等 ${escapeHtml(b.id)}</span>`)
                          .join("");
                        const unlocks = (t.blocks || []).length
                          ? `<span class="unlock-chip">解锁 ${t.blocks.length} 项</span>`
                          : "";
                        const cleanDesc = normalizeDisplayText(t.description || "").replace(/\s+/g, " ");
                        return `
                          <div class="task-card" data-topen="${escapeHtml(t.id)}">
                            <div class="task-top">
                              <span class="prio prio-${escapeHtml(t.priority)}">${escapeHtml(t.priority)}</span>
                              <span class="mono task-id">${escapeHtml(t.id)}</span>
                              <span class="meta-chip">${escapeHtml(roleMap[t.owner_role] || t.owner_role)}</span>
                            </div>
                            <div class="task-title">${escapeHtml(t.title)}</div>
                            ${cleanDesc ? `<div class="task-desc">${escapeHtml(cleanDesc)}</div>` : ""}
                            ${blockers || unlocks ? `<div class="dep-row">${blockers}${unlocks}</div>` : ""}
                            <div class="task-actions">
                              ${c.key === "ready" ? `<button class="btn btn-secondary btn-xs" data-tact="claim" data-tid="${escapeHtml(t.id)}">认领</button>` : ""}
                              ${c.key === "in_progress" || c.key === "ready" ? `<button class="btn btn-primary btn-xs" data-tact="complete" data-tid="${escapeHtml(t.id)}">完工</button>` : ""}
                              ${c.key === "done" ? `<button class="btn btn-ghost btn-xs" data-tact="reopen" data-tid="${escapeHtml(t.id)}">重开</button>` : ""}
                              <button class="btn btn-ghost btn-xs" data-topen="${escapeHtml(t.id)}">详情</button>
                            </div>
                          </div>
                        `;
                      })
                      .join("")
                  : `<div class="empty-sm">暂无任务</div>`
              }
            </div>
          </div>
        `;
      })
      .join("");
    return;
  }

  // Default: Linear-style balanced collapsible grouped list (zero empty column chasms!)
  host.className = "dag-groups";
  const renderedGroups = activeCols
    .map((c) => {
      const items = baseTasks.filter((t) => t.effective_status === c.key);
      if (!items.length && state.taskStatusFilter === "all") return "";
      const isCollapsed = state.taskStatusFilter === "all" && !!state.taskCollapsedGroups[c.key];
      return `
        <div class="dag-group ${isCollapsed ? "is-collapsed" : ""}">
          <button type="button" class="dag-group-head" data-tgroup-toggle="${c.key}">
            <span class="dag-group-left">
              <span class="dag-chevron">▾</span>
              <span class="dot ${c.dot}"></span>
              <span>${c.title}</span>
              <span class="badge badge-muted">${items.length}</span>
            </span>
            <span class="muted" style="font-size:11.5px">${isCollapsed ? "点击展开" : "点击收起"}</span>
          </button>
          <div class="dag-group-body">
            ${
              items.length
                ? items
                    .map((t) => {
                      const blockers = (t.unmet_blockers || [])
                        .map((b) => `<span class="dep-chip">等 ${escapeHtml(b.id)} (${escapeHtml(roleMap[b.owner_role] || b.owner_role)})</span>`)
                        .join("");
                      const unlocks = (t.blocks || []).length
                        ? `<span class="unlock-chip">完工解锁：${escapeHtml(t.blocks.join(", "))}</span>`
                        : "";
                      const preview = normalizeDisplayText(t.description || t.evidence || "").replace(/\s+/g, " ");
                      return `
                        <div class="task-row" data-topen="${escapeHtml(t.id)}">
                          <div class="task-row-main">
                            <div class="task-row-head">
                              <span class="prio prio-${escapeHtml(t.priority)}">${escapeHtml(t.priority)}</span>
                              <span class="mono task-id">${escapeHtml(t.id)}</span>
                              <span class="task-row-title">${escapeHtml(t.title)}</span>
                            </div>
                            ${preview ? `<div class="task-row-preview">${escapeHtml(preview)}</div>` : ""}
                            <div class="task-row-meta">
                              <span class="meta-chip">${escapeHtml(roleMap[t.owner_role] || t.owner_role)}</span>
                              ${blockers}
                              ${unlocks}
                              ${t.evidence ? `<span class="meta-chip mono">含证据</span>` : ""}
                            </div>
                          </div>
                          <div class="task-row-actions">
                            ${c.key === "ready" ? `<button class="btn btn-secondary btn-xs" data-tact="claim" data-tid="${escapeHtml(t.id)}">认领开工</button>` : ""}
                            ${c.key === "in_progress" || c.key === "ready" ? `<button class="btn btn-primary btn-xs" data-tact="complete" data-tid="${escapeHtml(t.id)}">标记完工</button>` : ""}
                            ${c.key === "done" ? `<button class="btn btn-ghost btn-xs" data-tact="reopen" data-tid="${escapeHtml(t.id)}">重开</button>` : ""}
                            <button class="btn btn-ghost btn-xs" data-topen="${escapeHtml(t.id)}">详情</button>
                          </div>
                        </div>
                      `;
                    })
                    .join("")
                : `<div class="empty-sm" style="margin:12px">当前状态暂无任务</div>`
            }
          </div>
        </div>
      `;
    })
    .filter(Boolean)
    .join("");

  host.innerHTML = renderedGroups || `<div class="empty">没有匹配当前筛选条件的 DAG 任务。</div>`;
}

function renderContracts() {
  const list = state.bundle.contracts || [];
  const el = $("contractsList");
  if (!list.length) {
    el.innerHTML = `<div class="empty">暂无共享接口契约。点击右上角「+ 发布接口契约」固化上下游口径。</div>`;
    return;
  }
  const roleMap = Object.fromEntries((state.bundle.roles || []).map((r) => [r.role_id, r.display_name]));
  el.innerHTML = list
    .map(
      (c) => `
    <div class="contract-card">
      <div class="task-top">
        <span class="mono task-id">${escapeHtml(c.id)}</span>
        <span class="pill mono">${escapeHtml(c.version)}</span>
        <span class="wt-badge ${c.status === "agreed" ? "wt-clean" : c.status === "draft" ? "wt-dirty" : "wt-behind"}">${escapeHtml(c.status)}</span>
      </div>
      <div class="task-title">${escapeHtml(c.name)}</div>
      <div class="contract-summary">${escapeHtml(c.summary)}</div>
      <div class="meta-tags">
        <span class="meta-chip">负责：${escapeHtml(roleMap[c.owner_role] || c.owner_role)}</span>
        ${(c.consumers || []).length ? `<span class="meta-chip">消费：${escapeHtml(c.consumers.join(", "))}</span>` : ""}
        ${c.schema_or_path ? `<span class="meta-chip mono">${escapeHtml(c.schema_or_path)}</span>` : ""}
      </div>
      <div class="task-actions">
        <button class="btn btn-ghost btn-xs" data-cdel="${escapeHtml(c.id)}">删除</button>
      </div>
    </div>
  `
    )
    .join("");
}

function renderSyncPanel() {
  const ss = state.bundle.sync_status || {};
  const prof = state.bundle.peer_profile || ss.profile || {};
  const line = $("syncStatusLine");
  line.innerHTML = ss.has_local_ref
    ? `当前独占通道 <code>${escapeHtml(ss.local_ref || ss.ref)}</code> 已就绪（<code class="mono">${escapeHtml(ss.ref_commit)}</code> · 零冲突、绝不碰 <code>main</code>）。`
    : `尚无本地 <code>${escapeHtml(ss.local_ref || "refs/ai-team/peers/me")}</code> 快照；点右上角「本地快照」或「推送我的通道」即可生成。`;

  const banner = $("collisionBanner");
  const colls = ss.file_collisions || [];
  if (colls.length) {
    banner.classList.remove("hidden");
    banner.innerHTML =
      `<strong>⚠ 已跟踪文件修改撞车预警：</strong>` +
      colls.map((c) => `${escapeHtml(c.owner_name)}（${escapeHtml(c.branch || "feature")}）正在同步修改 <code>${escapeHtml(c.files.join(", "))}</code>`).join("；");
  } else {
    banner.classList.add("hidden");
  }

  $("profOwnerName").value = prof.owner_name || "";
  $("profPeerSlug").value = prof.peer_slug || "";
  $("profAutoFetch").checked = prof.auto_fetch_on_session_start !== false;
  const dSel = $("profDirectorRole");
  dSel.innerHTML = "";
  (state.bundle.roles || []).forEach((r) => {
    const opt = document.createElement("option");
    opt.value = r.role_id;
    opt.textContent = `${r.display_name} (${r.role_id})`;
    dSel.appendChild(opt);
  });
  if (prof.director_role_id) dSel.value = prof.director_role_id;

  const peers = ss.peers || [];
  const pl = $("peersList");
  if (!peers.length) {
    pl.innerHTML = `<div class="empty-sm">暂无已同步的队友记录。执行一次拉取、快照或局域网互同步后显示。</div>`;
  } else {
    pl.innerHTML = peers
      .map((p) => {
        const pslug = p.peer_slug || p.peer_id;
        const isMe = pslug === prof.peer_slug;
        const digest = p.digest || {};
        const dirTxt = p.director_display_name ? `对外总监：${p.director_display_name}` : "";
        const brTxt = digest.branch ? `分支：${digest.branch}@${digest.head_short || ""}` : "";
        const filesCnt = (digest.tracked_modified_files || []).length;
        const noteTxt = digest.ai_note ? `备注：${digest.ai_note}` : "";
        return `
          <div class="list-item">
            <div>
              <div class="list-item-title">
                ${escapeHtml(p.owner_name || p.author || pslug)}
                <span class="mono muted">@${escapeHtml(pslug)}</span>
                ${isMe ? `<span class="pill">本机</span>` : ""}
              </div>
              <div class="list-item-meta">${escapeHtml([dirTxt, brTxt, filesCnt ? `在改已跟踪文件 ${filesCnt} 个` : ""].filter(Boolean).join(" · "))}</div>
              ${noteTxt ? `<div class="list-item-meta">${escapeHtml(noteTxt)}</div>` : ""}
              <div class="list-item-meta mono">更新：${escapeHtml(p.updated_at || "-")}</div>
            </div>
            ${
              !isMe
                ? `<div style="display:flex;gap:6px;flex-wrap:wrap;flex-shrink:0">
                    <button class="btn btn-ghost btn-xs" data-pdiff="${escapeHtml(pslug)}">相对上次变化</button>
                    <button class="btn btn-secondary btn-xs" data-pask="${escapeHtml(pslug)}" data-pname="${escapeHtml(p.owner_name || pslug)}">向总监提问</button>
                  </div>`
                : ""
            }
          </div>
        `;
      })
      .join("");
  }

  const tks = state.bundle.sync_tickets || [];
  const tl = $("peerTicketsList");
  if (!tks.length) {
    tl.innerHTML = `<div class="empty-sm">暂无跨同事问答工单。点击右上角「+ 向同事总监提问」即可发起。</div>`;
  } else {
    tl.innerHTML = tks
      .map((q) => {
        const latest = (q.messages || [])[q.messages.length - 1] || {};
        const stClass = q.status === "escalated_to_humans" ? "wt-behind" : q.status === "answered" ? "wt-clean" : "wt-dirty";
        return `
          <div class="list-item">
            <div>
              <div class="list-item-title">
                <span class="mono">${escapeHtml(q.id)}</span>
                <span class="wt-badge ${stClass}">${escapeHtml(q.status)} · ${q.round_count}/${q.max_rounds}轮</span>
                ${escapeHtml(q.subject)}
              </div>
              <div class="list-item-meta">${escapeHtml(q.from_owner || q.from_peer)} → ${escapeHtml(q.to_owner || q.to_peer)}</div>
              <div class="list-item-meta">最新：${escapeHtml(latest.body || "")}</div>
            </div>
            <div style="display:flex;gap:6px;flex-wrap:wrap;flex-shrink:0">
              ${q.status !== "closed" && q.status !== "escalated_to_humans" ? `<button class="btn btn-secondary btn-xs" data-qreply="${escapeHtml(q.id)}" data-qsubj="${escapeHtml(q.subject)}">回复</button>` : ""}
              ${q.status !== "closed" ? `<button class="btn btn-ghost btn-xs" data-qclose="${escapeHtml(q.id)}">结案</button>` : ""}
            </div>
          </div>
        `;
      })
      .join("");
  }
}

function renderDigestDiffBox(data) {
  const box = $("digestDiffBox");
  box.classList.remove("hidden");
  if (!data.ok) {
    box.innerHTML = `<div><strong>查询提示：</strong>${escapeHtml(data.error || "未知错误")}</div>`;
    return;
  }
  const peers = data.peers || [];
  if (!peers.length) {
    box.innerHTML = `<div>暂无其他同事的同步摘要。请同事先推送一次 <code>refs/ai-team/peers/&lt;slug&gt;</code> 或局域网互同步。</div>`;
    return;
  }
  box.innerHTML = peers
    .map((p) => {
      const colHtml = (p.file_collisions || []).length
        ? `<div style="color:var(--amber);margin-top:4px"><strong>⚠ 文件修改撞车：</strong><code>${escapeHtml(p.file_collisions.join(", "))}</code></div>`
        : "";
      const commits = (p.new_commits || []).map((c) => `${c.sha} ${c.subject}`).slice(0, 4).join("；");
      const done = (p.newly_completed_tasks || []).map((t) => `${t.id} ${t.title}`).join("；");
      const prog = (p.in_progress_tasks || []).map((t) => `${t.id} ${t.title}`).join("；");
      const cts = (p.changed_contracts || []).map((c) => `${c.name} ${c.version}(${c.change})`).join("；");
      return `
        <div style="padding:6px 0;border-bottom:1px solid var(--border-subtle)">
          <div><strong>${escapeHtml(p.owner_name)}</strong> <span class="mono muted">@${escapeHtml(p.peer_slug)}</span> · 对外总监：${escapeHtml(p.director_display_name || "未设置")} · 对比基线：<code class="mono">${escapeHtml(p.since)}</code></div>
          ${p.ai_note ? `<div class="mt-sm">总监备注：${escapeHtml(p.ai_note)}</div>` : ""}
          <div class="muted mt-sm">新增提交：${escapeHtml(commits || "无")} | 新完工任务：${escapeHtml(done || "无")} | 进行中：${escapeHtml(prog || "无")} | 契约变化：${escapeHtml(cts || "无")}</div>
          ${colHtml}
        </div>
      `;
    })
    .join("");
}

function renderTriagePanel() {
  const cfg = state.bundle.config;
  const triage = cfg.triage || {};
  const comm = cfg.communication || {};

  document.querySelectorAll('input[name="triageMode"]').forEach((inp) => {
    const checked = inp.value === (triage.mode || "auto_forward");
    inp.checked = checked;
    inp.closest(".mode-card").classList.toggle("selected", checked);
  });

  const fbSel = $("fallbackRoleSelect");
  fbSel.innerHTML = "";
  state.bundle.roles.forEach((r) => {
    const opt = document.createElement("option");
    opt.value = r.role_id;
    opt.textContent = r.display_name;
    fbSel.appendChild(opt);
  });
  fbSel.value = triage.fallback_role_id || (state.bundle.roles[0]?.role_id ?? "");

  $("l2MaxRounds").value = comm.l2_max_ping_pong_rounds ?? 2;
  $("escapePhrases").value = (triage.escape_phrases || []).join(", ");
  $("archiveTriageThread").checked = triage.archive_triage_thread !== false;
  $("l3Approval").checked = comm.l3_requires_user_approval !== false;
}

function renderConfigSnippet() {
  const cfgs = state.bundle?.client_configs || state.hub?.client_configs || {};
  $("cfgCodeBox").textContent = cfgs[state.activeCfgTab] || "";
}

function setOpsSubTab(key) {
  const valid = ["inbox", "events", "setup"].includes(key) ? key : "inbox";
  state.activeOpsSubTab = valid;
  localStorage.setItem("ath_ops_subtab", valid);
  document.querySelectorAll("#opsSubTabs [data-opstab]").forEach((b) => {
    b.classList.toggle("active", b.dataset.opstab === valid);
  });
  const paneMap = { inbox: "opsPaneInbox", events: "opsPaneEvents", setup: "opsPaneSetup" };
  Object.entries(paneMap).forEach(([k, id]) => {
    $(id)?.classList.toggle("active", k === valid);
  });
}

function renderActivityPanel() {
  const pending = state.bundle.pending_actions || [];
  const open = pending.filter((a) => a.status === "pending");
  const pCard = $("pendingCard");
  const pl = $("pendingList");
  if (!open.length) {
    pCard?.classList.add("is-empty");
    pl.innerHTML = `<div class="pending-ok-inline"><span class="dot dot-green"></span><span>当前无待同步线程动作 · 所有配置均已就绪</span></div>`;
  } else {
    pCard?.classList.remove("is-empty");
    pl.innerHTML = open
      .map(
        (a) => `
      <div class="list-item">
        <div>
          <div class="list-item-title">${escapeHtml(a.type)} · <span class="mono">${escapeHtml(a.role_id)}</span></div>
          <div class="list-item-meta">${escapeHtml(a.note || "")} · <span class="mono">${escapeHtml(formatShortTime(a.created_at))}</span></div>
        </div>
        <div style="display:flex;gap:6px;flex-shrink:0">
          <button class="btn btn-primary btn-xs" data-pa="done" data-aid="${escapeHtml(a.id)}">已完成</button>
          <button class="btn btn-ghost btn-xs" data-pa="cancelled" data-aid="${escapeHtml(a.id)}">取消</button>
        </div>
      </div>
    `
      )
      .join("");
  }

  // Sync sub-tab visibility + unread inbox badge
  setOpsSubTab(state.activeOpsSubTab);
  const allMsgs = state.bundle.inboxes || [];
  const unreadTotal = allMsgs.filter((m) => !m.acked).length;
  setBadge("opsInboxBadge", unreadTotal);

  // Populate inbox role filter
  const rSel = $("inboxRoleFilter");
  if (rSel) {
    const prevR = state.inboxRoleFilter;
    rSel.innerHTML = `<option value="">全部收件岗位</option>`;
    (state.bundle.roles || []).forEach((r) => {
      const opt = document.createElement("option");
      opt.value = r.role_id;
      opt.textContent = r.display_name;
      rSel.appendChild(opt);
    });
    rSel.value = prevR;
  }

  document.querySelectorAll("#inboxFilterTabs [data-infilter]").forEach((b) => {
    b.classList.toggle("active", b.dataset.infilter === state.inboxFilter);
  });

  // If user is on "unread" filter and 0 unread left, smoothly show "all" only if user didn't filter empty role
  const filteredMsgs = allMsgs.filter((m) => {
    if (state.inboxFilter === "unread" && m.acked) return false;
    if (state.inboxRoleFilter && m.to_role !== state.inboxRoleFilter) return false;
    return true;
  });

  if (!filteredMsgs.some((m) => m.id === state.selectedInboxId)) {
    state.selectedInboxId = filteredMsgs[0]?.id || null;
  }

  const roleLabelMap = Object.fromEntries(
    (state.bundle.roles || []).map((r) => [r.role_id, r.display_name || r.role_id])
  );
  const fmtRole = (id) => roleLabelMap[id] || id || "-";

  const il = $("inboxList");
  const reader = $("inboxDetailPane");
  if (!filteredMsgs.length) {
    il.innerHTML = `<div class="empty-sm" style="margin:14px">${state.inboxFilter === "unread" ? "🎉 当前没有未读消息（可切换到「全部」翻看历史记录）。" : "暂无符合条件的信箱消息。"}</div>`;
    reader.innerHTML = `<div class="empty" style="margin:auto">选择左侧任意消息即可在此阅读完整正文与交付证据</div>`;
  } else {
    il.innerHTML = filteredMsgs
      .map((m) => {
        const selected = m.id === state.selectedInboxId;
        const snippet = normalizeDisplayText(m.body || "").replace(/\s+/g, " ");
        return `
          <div class="inbox-row ${selected ? "is-selected" : ""} ${m.acked ? "is-read" : ""}" data-inselect="${escapeHtml(m.id)}">
            <div class="inbox-row-top">
              <span class="inbox-row-route" title="${escapeHtml(`${m.from_role} -> ${m.to_role}`)}">
                ${m.acked ? "" : `<span class="dot dot-yellow"></span>`}
                <span>${escapeHtml(fmtRole(m.from_role))} → ${escapeHtml(fmtRole(m.to_role))}</span>
              </span>
              <span class="inbox-row-time">${escapeHtml(formatShortTime(m.at))}</span>
            </div>
            <div class="inbox-row-subject">${escapeHtml(m.subject || m.kind)}</div>
            <div class="inbox-row-snippet">${escapeHtml(snippet)}</div>
          </div>
        `;
      })
      .join("");

    const cur = filteredMsgs.find((m) => m.id === state.selectedInboxId) || filteredMsgs[0];
    reader.innerHTML = `
      <div class="inbox-reader-head">
        <div style="min-width:0;flex:1">
          <h3 class="inbox-reader-title">${escapeHtml(cur.subject || cur.kind)}</h3>
          <div class="inbox-reader-meta">
            <span class="meta-chip">${escapeHtml(fmtRole(cur.from_role))} → ${escapeHtml(fmtRole(cur.to_role))}</span>
            <span class="meta-chip mono">${escapeHtml(cur.id)}</span>
            <span class="mono muted">${escapeHtml(formatShortTime(cur.at))}</span>
            <span class="wt-badge ${cur.acked ? "wt-clean" : "wt-dirty"}">${cur.acked ? "✓ 已读" : "● 未读"}</span>
          </div>
        </div>
        ${
          !cur.acked
            ? `<button class="btn btn-primary btn-sm" style="flex-shrink:0" data-ack-role="${escapeHtml(cur.to_role)}" data-ack-id="${escapeHtml(cur.id)}">✓ 标记已读</button>`
            : ""
        }
      </div>
      <div class="inbox-reader-body">${escapeHtml(normalizeDisplayText(cur.body || ""))}</div>
      ${
        cur.evidence
          ? `<div>
              <div class="muted" style="font-size:11.5px;margin-bottom:6px">关联证据</div>
              <div class="detail-evidence">${escapeHtml(cur.evidence)}</div>
            </div>`
          : ""
      }
    `;
  }

  // Chronological Event Timeline with Kind Filters
  const evs = state.bundle.events || [];
  const kindCounts = {};
  evs.forEach((e) => {
    const k = e.kind || "other";
    kindCounts[k] = (kindCounts[k] || 0) + 1;
  });
  const kindLabels = {
    all: "全部",
    inbox: "信箱",
    task: "任务",
    doc: "档案",
    handoff: "换班",
    sync: "同步",
    queue: "队列",
  };
  const kindTabs = $("eventKindTabs");
  if (kindTabs) {
    const keys = ["all", ...Object.keys(kindCounts)];
    kindTabs.innerHTML = keys
      .map(
        (k) => `
      <button type="button" class="filter-pill ${state.eventKindFilter === k ? "active" : ""}" data-evkind="${escapeHtml(k)}">
        <span>${escapeHtml(kindLabels[k] || k)}</span>
        <span class="filter-pill-count">${k === "all" ? evs.length : kindCounts[k]}</span>
      </button>
    `
      )
      .join("");
  }

  const visEvs = state.eventKindFilter === "all" ? evs : evs.filter((e) => (e.kind || "other") === state.eventKindFilter);
  const el = $("eventsList");
  if (!visEvs.length) {
    el.innerHTML = `<div class="empty-sm">暂无协作事件记录。</div>`;
  } else {
    el.innerHTML = visEvs
      .map(
        (e) => `
      <div class="timeline-row">
        <span class="timeline-kind">${escapeHtml(kindLabels[e.kind] || e.kind || "event")}</span>
        <div style="min-width:0">
          <div class="timeline-summary">${escapeHtml(e.summary)}</div>
          <div class="timeline-route">${escapeHtml(fmtRole(e.source))} → ${escapeHtml(fmtRole(e.target))}</div>
        </div>
        <span class="mono muted" style="font-size:11.5px;flex-shrink:0">${escapeHtml(formatShortTime(e.at))}</span>
      </div>
    `
      )
      .join("");
  }
}

function populateFormSelects() {
  const catSel = $("fCategory");
  catSel.innerHTML = "";
  Object.entries(state.bundle.categories).forEach(([k, v]) => {
    const opt = document.createElement("option");
    opt.value = k;
    opt.textContent = v.label;
    catSel.appendChild(opt);
  });
}

function setupModelEditor(role) {
  const list = $("modelChain");
  const catalog = state.bundle.model_catalog;
  const synced = !!catalog?.models?.length;
  const models = synced ? catalog.models : state.bundle.default_models;
  const providers = [...new Set(models.map((m) => m.provider))];
  const same = (a, b) => a.provider === b.provider && a.model === b.model;
  const match = (entry) => models.find((model) => same(model, entry));
  const binding = ({ provider, model, effort = "default" }) => ({ provider, model, effort });
  const primary = role ? role.model_binding || state.bundle.default_models[0] : models[0];
  const entries = [primary, ...(role?.model_fallbacks || [])].map(binding);
  const manual = new Set(entries.filter((entry) => !match(entry)));

  const expired = catalog?.updated_at && Date.now() - Date.parse(catalog.updated_at) > 15 * 60 * 1000;
  const notices = synced
    ? [`T3 目录 · ${providers.length} 个实例，${models.length} 个模型 · ${formatShortTime(catalog.updated_at)} 同步`]
    : [catalog?.updated_at ? "T3 目录为空" : "T3 目录未同步", "内置预设未经验证"];
  if (expired) notices.push("目录已过期");
  if (catalog?.partial?.length) notices.push(`${catalog.partial.join("、")} 的目录不完整`);
  if (expired || !synced) notices.push("请将目录同步口令发给总监，同步后刷新并重新打开编辑窗口");
  $("modelCatalogInfo").textContent = notices.join("。");
  $("modelPolicyHint").textContent = role?.tenure === "automation"
    ? "保存只更新编制，不会改动 T3 定时任务。"
    : "上岗或换班时按顺序检查候选。保存不会切换现役对话。";

  const local = $("localModels");
  const wasLocal = role?.model_scope === "local";
  const projectRole = state.bundle.config?.roles?.find((r) => r.role_id === role?.role_id);
  $("modelScope").classList.toggle("hidden", !role);
  local.checked = wasLocal;
  function showScopeHint() {
    $("scopeHint").textContent = local.checked
      ? "主备模型只保存在这台机器。换班阈值和其他岗位设置仍写入项目。"
      : wasLocal ? "保存将把当前主备模型写入项目，并移除本机覆盖。" : "主备模型将随岗位编制写入项目。";
    $("scopeHint").classList.toggle("scope-warning", wasLocal && !local.checked);
  }
  showScopeHint();
  local.onchange = () => {
    showScopeHint();
    applyTierDefaults();
  };

  // Keep explicit thresholds when switching the primary. Only untouched defaults follow its tier.
  const fields = { warn_items: "fWarnItems", max_items: "fMaxItems", warn_runs: "fWarnRuns", max_runs: "fMaxRuns" };
  const custom = new Set();
  const hiddenOverrides = {};
  function applyTierDefaults(initial = false) {
    const main = local.checked ? projectRole?.model_binding || state.bundle.default_models[0] : entries[0];
    const inferred = /gemini|astra|1m|400k/i.test(`${main.provider} ${main.model}`) ? "large_1m" : "standard_200k";
    const tier = $("fContextTier").value;
    const defaults = state.bundle.context_tiers[tier === "auto" ? match(main)?.context_tier || inferred : tier];
    if (initial) {
      for (const key of ["warn_compactions", "max_compactions", "warn_transcript_kb", "max_transcript_kb"]) {
        const saved = role?.handoff_budget?.[key];
        if (saved != null && saved !== defaults[key]) hiddenOverrides[key] = saved;
      }
    }
    for (const [key, id] of Object.entries(fields)) {
      if (initial) {
        const saved = role?.handoff_budget?.[key];
        if (saved != null && saved !== defaults[key]) {
          custom.add(key);
          $(id).value = saved;
        }
        $(id).oninput = () => custom.add(key);
      }
      if (!custom.has(key)) $(id).value = defaults[key];
    }
  }
  $("fContextTier").onchange = () => applyTierDefaults();
  applyTierDefaults(true);

  function validate() {
    const seen = new Set();
    for (const [i, entry] of entries.entries()) {
      const key = JSON.stringify([entry.provider, entry.model]);
      const error = Object.values(entry).some((value) => !value)
        ? "请填写实例、模型和推理强度。"
        : seen.has(key) ? "实例与模型重复，请更换模型或移除备选。" : "";
      if (error) {
        $("modelError").textContent = `${i ? "备选 " + i : "主模型"} · ${error}`;
        return false;
      }
      seen.add(key);
    }
    $("modelError").textContent = "";
    return true;
  }

  function move(from, to) {
    if (from === to) return;
    entries.splice(to, 0, entries.splice(from, 1)[0]);
    render(to);
  }

  let dragging = null;
  function render(focusIndex, focusField = "provider") {
    list.replaceChildren();
    entries.forEach((entry, i) => {
      const row = document.createElement("li");
      const typed = manual.has(entry);
      const current = match(entry);
      const efforts = new Set(["default", ...(current?.efforts || []), current?.effort || "default"]);
      const known = !typed && current && efforts.has(entry.effort);
      const source = !known ? "未验证" : synced ? "T3 目录" : "内置预设";
      const rank = i ? `备选 ${i}` : "主模型";
      row.innerHTML = `
        <div class="model-rank" draggable="true" title="拖动调整顺序">
          <strong>⠿ ${rank}</strong>
          <small class="${known && synced ? "" : "model-warning"}">${source}</small>
        </div>
        <div class="model-actions">
          <button type="button" class="btn btn-ghost btn-xs" data-switch>${typed ? "选单" : "手填"}</button>
          <button type="button" class="btn btn-secondary btn-xs" data-up aria-label="上移${rank}" ${i ? "" : "disabled"}>↑</button>
          <button type="button" class="btn btn-secondary btn-xs" data-down aria-label="下移${rank}" ${i === entries.length - 1 ? "disabled" : ""}>↓</button>
          <button type="button" class="btn btn-ghost btn-xs" data-remove aria-label="移除${rank}" ${i ? "" : "disabled"}>×</button>
        </div>`;
      const labels = { provider: "实例", model: "模型", effort: "推理强度" };
      const choices = {
        provider: providers,
        model: models.filter((m) => m.provider === entry.provider).map((m) => m.model),
        effort: [...new Set([...efforts, entry.effort])],
      };
      for (const [key, name] of Object.entries(labels)) {
        const label = document.createElement("label");
        label.className = `field model-${key}`;
        label.textContent = name;
        const input = document.createElement(typed ? "input" : "select");
        input.setAttribute("aria-label", name);
        input.required = true;
        if (typed) {
          input.type = "text";
          input.placeholder = key === "effort" ? "default" : name + " ID";
          input.oninput = () => {
            entry[key] = input.value.trim();
            validate();
            if (!i) applyTierDefaults();
          };
        } else {
          for (const value of choices[key]) {
            const text = key === "effort" && value === "default" ? "服务商默认" : value;
            input.add(new Option(text, value));
          }
          input.onchange = () => {
            if (key === "effort") entry.effort = input.value;
            else {
              const selected = models.find((m) => key === "provider"
                ? m.provider === input.value : m.provider === entry.provider && m.model === input.value);
              entries[i] = binding(selected);
            }
            render(i, key);
          };
        }
        input.value = entry[key];
        input.title = key === "model" ? current?.label || entry.model : entry[key];
        label.append(input);
        row.append(label);
      }
      row.querySelector("[data-switch]").onclick = () => {
        if (typed) {
          manual.delete(entry);
          if (!match(entry)) entries[i] = binding(models.find((m) => !entries.some((other) => same(m, other))) || models[0]);
        } else manual.add(entry);
        render(i);
      };
      row.querySelector("[data-up]").onclick = () => move(i, i - 1);
      row.querySelector("[data-down]").onclick = () => move(i, i + 1);
      row.querySelector("[data-remove]").onclick = () => {
        manual.delete(entry);
        entries.splice(i, 1);
        render(Math.min(i, entries.length - 1));
      };
      row.ondragstart = (event) => {
        dragging = i;
        event.dataTransfer.setData("text/plain", rank);
      };
      row.ondragover = (event) => {
        if (dragging == null || dragging === i) return;
        event.preventDefault();
        row.classList.add("drop-target");
      };
      row.ondragleave = () => row.classList.remove("drop-target");
      row.ondragend = () => { dragging = null; };
      row.ondrop = (event) => {
        if (dragging == null) return;
        event.preventDefault();
        move(dragging, i);
        dragging = null;
      };
      list.append(row);
    });
    validate();
    applyTierDefaults();
    list.children[focusIndex]?.querySelector(`.model-${focusField} > :is(input,select)`).focus();
  }

  $("addFallback").onclick = () => {
    const next = models.find((m) => !entries.some((entry) => same(m, entry)));
    const entry = next ? binding(next) : { provider: "", model: "", effort: "default" };
    if (!next) manual.add(entry);
    entries.push(entry);
    render(entries.length - 1);
  };
  render();
  return () => validate() ? { entries, hiddenOverrides } : null;
}

function openRoleModal(role = null, defaultTenure = "permanent") {
  populateFormSelects();
  state.editingRoleId = role ? role.role_id : null;
  $("roleModalTitle").textContent = role ? `编辑岗位 · ${role.display_name}` : defaultTenure === "ephemeral" ? "新增流动岗位" : "新增固定岗位";
  $("fRoleId").value = role ? role.role_id : "";
  $("fRoleId").disabled = !!role;
  $("fTenure").value = role ? role.tenure : defaultTenure;
  $("fTenure").disabled = role?.tenure === "automation";
  $("fCategory").value = role ? role.category : defaultTenure === "ephemeral" ? "explore" : "dev";
  const catMeta = state.bundle.categories[$("fCategory").value];
  $("fShortTag").value = role ? role.short_tag : catMeta.short;
  $("fDisplayName").value = role ? role.display_name : `[${catMeta.short}] `;
  $("fWorkspace").value = role ? role.workspace_mode : catMeta.default_workspace;
  $("fBranchHint").value = role ? role.branch_hint || "" : "";
  $("fMission").value = role ? role.mission : catMeta.persona;
  $("fDeliverable").value = role ? role.deliverable_goal || "" : "";
  $("fOwnedPaths").value = role ? (role.owned_paths || []).join(", ") : "";
  $("fKeywords").value = role ? (role.routing_keywords || []).join(", ") : "";
  $("fContextTier").value = role ? role.handoff_budget?.context_tier || "auto" : "auto";
  state.readModelChain = setupModelEditor(role);
  $("fHandoffMode").value = role ? role.handoff_mode : defaultTenure === "ephemeral" ? "never" : "ask";
  $("fRetireAction").value = role ? role.retire_action : "archive";
  $("fPinned").checked = role ? !!role.pinned : false;
  $("fCanMerge").checked = role ? !!role.can_merge_main : !!catMeta.default_can_merge;
  $("fAutoTriage").checked = role ? role.auto_triage_target !== false : true;
  $("queueLaunchWrap").classList.toggle("hidden", !!role);
  $("btnDeleteRole").classList.toggle("hidden", !role);

  toggleDeliverableField();
  $("roleModal").classList.remove("hidden");
  $("roleModal").querySelector(".modal").scrollTop = 0;
}

function toggleDeliverableField() {
  const isEph = $("fTenure").value === "ephemeral";
  $("deliverableWrap").classList.toggle("hidden", !isEph);
}

function populateRoleSelect(selectId) {
  const sel = $(selectId);
  sel.innerHTML = "";
  (state.bundle?.roles || []).forEach((r) => {
    const opt = document.createElement("option");
    opt.value = r.role_id;
    opt.textContent = `${r.display_name} (${r.role_id})`;
    sel.appendChild(opt);
  });
}

async function openDocModal(roleId) {
  state.docRoleId = roleId;
  const role = state.bundle.roles.find((r) => r.role_id === roleId);
  const data = await api(`/api/projects/${encodeURIComponent(state.currentKey)}/roles/${encodeURIComponent(roleId)}/doc`);
  $("docModalTitle").textContent = `${role?.display_name || roleId} · 交接记忆档案`;
  $("docModalPath").textContent = data.path;
  $("docEditor").value = data.content;

  const archived = role?.runtime?.archived_threads || [];
  const wrap = $("archiveHistoryWrap");
  if (archived.length) {
    wrap.classList.remove("hidden");
    $("archiveHistoryList").innerHTML = archived
      .map((a) => {
        const u = extractThreadUrl(a.thread_link);
        return `<div class="list-item-meta">G${a.generation} · ${escapeHtml(a.archived_at)} · ${
          u ? `<a href="${escapeHtml(u)}">打开归档对话</a>` : escapeHtml(a.thread_id)
        }</div>`;
      })
      .join("");
  } else {
    wrap.classList.add("hidden");
  }
  $("docModal").classList.remove("hidden");
}

function openPeerAskModal(defaultPeer = "") {
  $("paToPeer").value = defaultPeer;
  $("paSubject").value = "";
  $("paBody").value = "";
  $("paEvidence").value = "";
  $("peerAskModal").classList.remove("hidden");
}

function openTicketReplyModal(ticketId, subject = "") {
  state.replyingTicketId = ticketId;
  $("ticketReplyTitle").textContent = `回复工单 ${ticketId}${subject ? ` · ${subject}` : ""}`;
  $("trBody").value = "";
  $("trEvidence").value = "";
  $("ticketReplyModal").classList.remove("hidden");
}

function openTaskCompleteModal(taskId) {
  state.completingTaskId = taskId;
  $("taskCompleteTitle").textContent = `标记任务 ${taskId} 完工`;
  $("tcEvidence").value = "";
  $("taskCompleteModal").classList.remove("hidden");
}

async function copyText(txt, toastMsg) {
  try {
    await navigator.clipboard.writeText(txt);
    showToast(toastMsg);
  } catch {
    showToast("浏览器禁止剪贴板写入，请手动选中复制");
  }
}

function bindEvents() {
  document.querySelectorAll(".nav-item[data-tab]").forEach((btn) => {
    btn.addEventListener("click", () => setActiveTab(btn.dataset.tab));
  });

  $("btnMobileMenu").addEventListener("click", () => {
    $("sidebar").classList.toggle("open");
    $("sidebarScrim").classList.toggle("open");
  });
  $("sidebarScrim").addEventListener("click", closeMobileSidebar);

  $("projectSelect").addEventListener("change", (e) => {
    if (e.target.value) loadProject(e.target.value);
  });

  $("btnRefresh").addEventListener("click", async () => {
    if (state.currentKey) {
      await loadProject(state.currentKey);
      showToast("已刷新最新状态、任务图与 Git Worktree 雷达");
    }
  });

  $("btnTheme").addEventListener("click", () => {
    const html = document.documentElement;
    const next = html.dataset.theme === "dark" ? "light" : "dark";
    html.dataset.theme = next;
    localStorage.setItem("ath_theme", next);
  });

  $("btnAddPermanent").addEventListener("click", () => openRoleModal(null, "permanent"));
  $("btnAddEphemeral").addEventListener("click", () => openRoleModal(null, "ephemeral"));
  $("fTenure").addEventListener("change", () => {
    toggleDeliverableField();
    if (!state.editingRoleId) {
      $("fHandoffMode").value = $("fTenure").value === "ephemeral" ? "never" : "ask";
    }
  });
  $("fCategory").addEventListener("change", () => {
    if (state.editingRoleId) return;
    const cat = state.bundle.categories[$("fCategory").value];
    if (!cat) return;
    $("fShortTag").value = cat.short;
    $("fDisplayName").value = `[${cat.short}] `;
    $("fWorkspace").value = cat.default_workspace;
    $("fMission").value = cat.persona;
    $("fCanMerge").checked = !!cat.default_can_merge;
  });

  $("taskRoleFilter").addEventListener("change", (e) => {
    state.taskRoleFilter = e.target.value;
    renderDagBoard();
  });

  $("taskSearchInput").addEventListener("input", (e) => {
    state.taskSearch = e.target.value;
    renderDagBoard();
  });

  $("taskViewSwitch").addEventListener("click", (e) => {
    const b = e.target.closest("[data-tview]");
    if (!b) return;
    state.taskViewMode = b.dataset.tview;
    localStorage.setItem("ath_task_view", state.taskViewMode);
    renderDagBoard();
  });

  $("opsSubTabs").addEventListener("click", (e) => {
    const b = e.target.closest("[data-opstab]");
    if (!b) return;
    setOpsSubTab(b.dataset.opstab);
  });

  $("inboxFilterTabs").addEventListener("click", (e) => {
    const b = e.target.closest("[data-infilter]");
    if (!b) return;
    state.inboxFilter = b.dataset.infilter;
    renderActivityPanel();
  });

  $("inboxRoleFilter").addEventListener("change", (e) => {
    state.inboxRoleFilter = e.target.value;
    renderActivityPanel();
  });

  $("btnAckAllInbox").addEventListener("click", async () => {
    try {
      const res = await api(`/api/projects/${encodeURIComponent(state.currentKey)}/inbox/ack-all`, {
        method: "POST",
        body: JSON.stringify({ role_id: state.inboxRoleFilter || "" }),
      });
      showToast(res.acked_count ? `已将 ${res.acked_count} 条未读消息全部标为已读` : "当前没有未读消息");
      await loadProject(state.currentKey);
    } catch (err) {
      showToast(`操作失败：${err.message}`);
    }
  });

  $("btnAddTask").addEventListener("click", () => {
    populateRoleSelect("tOwner");
    $("tTitle").value = "";
    $("tBlockedBy").value = "";
    $("tDesc").value = "";
    $("taskModal").classList.remove("hidden");
  });

  $("taskForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await api(`/api/projects/${encodeURIComponent(state.currentKey)}/tasks`, {
        method: "POST",
        body: JSON.stringify({
          title: $("tTitle").value.trim(),
          owner_role: $("tOwner").value,
          priority: $("tPriority").value,
          blocked_by: $("tBlockedBy").value.trim(),
          description: $("tDesc").value.trim(),
        }),
      });
      $("taskModal").classList.add("hidden");
      showToast("跨岗位依赖任务已创建");
      await loadProject(state.currentKey);
    } catch (err) {
      showToast(`创建失败：${err.message}`);
    }
  });

  $("taskCompleteForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const tid = state.completingTaskId;
    if (!tid) return;
    try {
      const res = await api(
        `/api/projects/${encodeURIComponent(state.currentKey)}/tasks/${encodeURIComponent(tid)}/transition`,
        { method: "POST", body: JSON.stringify({ action: "complete", evidence: $("tcEvidence").value.trim() }) }
      );
      $("taskCompleteModal").classList.add("hidden");
      const unlocked = res.newly_unblocked || [];
      showToast(
        unlocked.length
          ? `已完工！自动解锁下游任务：${unlocked.map((u) => u.id).join(", ")}`
          : `任务 ${tid} 已标记完工`
      );
      await loadProject(state.currentKey);
    } catch (err) {
      showToast(`操作失败：${err.message}`);
    }
  });

  $("btnOpenPeerAsk").addEventListener("click", () => openPeerAskModal(""));

  $("peerAskForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await api(`/api/projects/${encodeURIComponent(state.currentKey)}/sync/tickets`, {
        method: "POST",
        body: JSON.stringify({
          to_peer: $("paToPeer").value.trim(),
          subject: $("paSubject").value.trim(),
          body: $("paBody").value.trim(),
          evidence: $("paEvidence").value.trim(),
        }),
      });
      $("peerAskModal").classList.add("hidden");
      showToast("已创建跨同事工单（点击「推送我的通道」同步至远端）");
      await loadProject(state.currentKey);
    } catch (err) {
      showToast(`发起工单失败：${err.message}`);
    }
  });

  $("ticketReplyForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const qid = state.replyingTicketId;
    if (!qid) return;
    try {
      const res = await api(
        `/api/projects/${encodeURIComponent(state.currentKey)}/sync/tickets/${encodeURIComponent(qid)}/reply`,
        {
          method: "POST",
          body: JSON.stringify({ body: $("trBody").value.trim(), evidence: $("trEvidence").value.trim() }),
        }
      );
      $("ticketReplyModal").classList.add("hidden");
      showToast(res.fused ? `已达 L2 轮数上限，工单 ${qid} 已升级由双方本人拍板` : `工单 ${qid} 已提交回复`);
      await loadProject(state.currentKey);
    } catch (err) {
      showToast(`回复失败：${err.message}`);
    }
  });

  $("btnSendInbox").addEventListener("click", () => {
    populateRoleSelect("inToRole");
    $("inSubject").value = "";
    $("inBody").value = "";
    $("inEvidence").value = "";
    $("inboxModal").classList.remove("hidden");
  });

  $("inboxForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await api(`/api/projects/${encodeURIComponent(state.currentKey)}/inbox`, {
        method: "POST",
        body: JSON.stringify({
          to_role: $("inToRole").value,
          from_role: $("inFromRole").value.trim() || "boss",
          subject: $("inSubject").value.trim(),
          body: $("inBody").value.trim(),
          evidence: $("inEvidence").value.trim(),
        }),
      });
      $("inboxModal").classList.add("hidden");
      showToast("已投递到目标岗位信箱");
      await loadProject(state.currentKey);
    } catch (err) {
      showToast(`投递失败：${err.message}`);
    }
  });

  $("btnAddContract").addEventListener("click", () => {
    populateRoleSelect("cOwner");
    $("cName").value = "";
    $("cVersion").value = "v1.0";
    $("cConsumers").value = "";
    $("cSchema").value = "";
    $("cSummary").value = "";
    $("contractModal").classList.remove("hidden");
  });

  $("contractForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await api(`/api/projects/${encodeURIComponent(state.currentKey)}/contracts`, {
        method: "POST",
        body: JSON.stringify({
          name: $("cName").value.trim(),
          version: $("cVersion").value.trim() || "v1.0",
          owner_role: $("cOwner").value,
          status: $("cStatus").value,
          consumers: $("cConsumers").value.trim(),
          schema_or_path: $("cSchema").value.trim(),
          summary: $("cSummary").value.trim(),
        }),
      });
      $("contractModal").classList.add("hidden");
      showToast("接口契约已发布，可随团队同步共享");
      await loadProject(state.currentKey);
    } catch (err) {
      showToast(`保存失败：${err.message}`);
    }
  });

  $("btnSavePeerProfile").addEventListener("click", async () => {
    try {
      const res = await api(`/api/projects/${encodeURIComponent(state.currentKey)}/sync/profile`, {
        method: "PUT",
        body: JSON.stringify({
          owner_name: $("profOwnerName").value.trim(),
          peer_slug: $("profPeerSlug").value.trim(),
          director_role_id: $("profDirectorRole").value,
          auto_fetch_on_session_start: $("profAutoFetch").checked,
        }),
      });
      showToast(`对外名片已保存：${res.profile.owner_name} (@${res.profile.peer_slug})`);
      await loadProject(state.currentKey);
    } catch (err) {
      showToast(`保存失败：${err.message}`);
    }
  });

  $("btnGitPull").addEventListener("click", async () => {
    try {
      const res = await api(`/api/projects/${encodeURIComponent(state.currentKey)}/sync/pull`, {
        method: "POST",
        body: "{}",
      });
      showToast(`已拉取 ${(res.fetched_peers || []).length} 位队友通道（任务 +${res.merge?.tasks_added || 0}、工单 +${res.merge?.tickets_added || 0}）`);
      await loadProject(state.currentKey);
    } catch (err) {
      showToast(`拉取失败：${err.message}`);
    }
  });

  $("btnGitPush").addEventListener("click", async () => {
    try {
      const res = await api(`/api/projects/${encodeURIComponent(state.currentKey)}/sync/push`, {
        method: "POST",
        body: "{}",
      });
      showToast(`已推送独占通道 ${res.ref}（零冲突、不碰 main）`);
      await loadProject(state.currentKey);
    } catch (err) {
      showToast(`推送失败：${err.message}`);
    }
  });

  $("btnCheckDigest").addEventListener("click", async () => {
    try {
      const res = await api(`/api/projects/${encodeURIComponent(state.currentKey)}/sync/digest?fetch=1&mark_seen=1`);
      renderDigestDiffBox(res);
      showToast("已对比全部同事相对上次的增量进展");
      await loadProject(state.currentKey);
    } catch (err) {
      showToast(`查询失败：${err.message}`);
    }
  });

  $("btnGitSnapshot").addEventListener("click", async () => {
    try {
      const res = await api(`/api/projects/${encodeURIComponent(state.currentKey)}/sync/snapshot`, {
        method: "POST",
        body: "{}",
      });
      showToast(`已写入专属通道 ${res.ref} (${res.commit.slice(0, 8)})`);
      await loadProject(state.currentKey);
    } catch (err) {
      showToast(`快照失败：${err.message}`);
    }
  });

  $("btnSyncPeer").addEventListener("click", async () => {
    const url = $("peerUrlInput").value.trim();
    if (!url) return showToast("请先输入同事的局域网驾驶舱地址");
    try {
      const res = await api(`/api/projects/${encodeURIComponent(state.currentKey)}/sync/peer`, {
        method: "POST",
        body: JSON.stringify({ peer_url: url }),
      });
      const lm = res.local_merge || {};
      showToast(`双向互同步完成：本机新增任务 ${lm.tasks_added || 0}、契约 ${lm.contracts_merged || 0}`);
      await loadProject(state.currentKey);
    } catch (err) {
      showToast(`互同步失败：${err.message}`);
    }
  });

  $("btnInitDemo").addEventListener("click", async () => {
    try {
      const res = await api("/api/demo/init", { method: "POST", body: "{}" });
      $("projectModal").classList.add("hidden");
      showToast(`演示沙箱 ${res.project_name} 已就绪！`);
      await loadHub(res.project_key);
    } catch (err) {
      showToast(`创建演示失败：${err.message}`);
    }
  });

  $("btnExportTpl").addEventListener("click", async () => {
    const tpl = await api(`/api/projects/${encodeURIComponent(state.currentKey)}/template/export`);
    const blob = new Blob([JSON.stringify(tpl, null, 2)], { type: "application/json" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `${state.bundle.project_name || "team"}-template.json`;
    a.click();
    showToast("已导出纯静态团队模板（不含本机路径）");
  });

  $("btnOpenImportTpl").addEventListener("click", () => {
    $("tplJsonInput").value = "";
    $("importTplModal").classList.remove("hidden");
  });

  $("importTplForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const parsed = JSON.parse($("tplJsonInput").value);
      await api(`/api/projects/${encodeURIComponent(state.currentKey)}/template/import`, {
        method: "POST",
        body: JSON.stringify({ template: parsed, mode: $("tplMode").value }),
      });
      $("importTplModal").classList.add("hidden");
      showToast("团队模板导入成功");
      await loadHub(state.currentKey);
    } catch (err) {
      showToast(`导入失败：${err.message}`);
    }
  });

  $("cfgTabs").addEventListener("click", (e) => {
    const btn = e.target.closest("[data-cfg]");
    if (!btn) return;
    document.querySelectorAll(".seg-btn").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    state.activeCfgTab = btn.dataset.cfg;
    renderConfigSnippet();
  });

  $("btnCopyConfig").addEventListener("click", () => {
    copyText($("cfgCodeBox").textContent, "已复制接入配置片段");
  });

  document.querySelectorAll("[data-close]").forEach((btn) => {
    btn.addEventListener("click", () => $(btn.dataset.close).classList.add("hidden"));
  });

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      document.querySelectorAll(".modal-backdrop:not(.hidden)").forEach((m) => m.classList.add("hidden"));
      closeMobileSidebar();
    }
  });

  document.addEventListener("click", async (e) => {
    const rfilterBtn = e.target.closest("[data-rfilter]");
    if (rfilterBtn) {
      state.roleFilter = rfilterBtn.dataset.rfilter;
      renderRoleGrids();
      return;
    }

    const starBtn = e.target.closest("[data-star-role]");
    if (starBtn) {
      const rid = starBtn.dataset.starRole;
      const nextStar = starBtn.dataset.starNext === "1";
      try {
        await api(`/api/projects/${encodeURIComponent(state.currentKey)}/roles/${encodeURIComponent(rid)}/star`, {
          method: "POST",
          body: JSON.stringify({ starred: nextStar }),
        });
        showToast(nextStar ? `已将 ${rid} 加入「★ 特别关注」并置顶盯盘` : `已取消 ${rid} 的特别关注`);
        await loadProject(state.currentKey);
      } catch (err) {
        showToast(`更新关注失败：${err.message}`);
      }
      return;
    }

    const tstatusBtn = e.target.closest("[data-tstatus]");
    if (tstatusBtn) {
      state.taskStatusFilter = tstatusBtn.dataset.tstatus;
      renderDagBoard();
      return;
    }

    const tgBtn = e.target.closest("[data-tgroup-toggle]");
    if (tgBtn) {
      const k = tgBtn.dataset.tgroupToggle;
      state.taskCollapsedGroups[k] = !state.taskCollapsedGroups[k];
      renderDagBoard();
      return;
    }

    const inSel = e.target.closest("[data-inselect]");
    if (inSel) {
      state.selectedInboxId = inSel.dataset.inselect;
      renderActivityPanel();
      return;
    }

    const evKindBtn = e.target.closest("[data-evkind]");
    if (evKindBtn) {
      state.eventKindFilter = evKindBtn.dataset.evkind;
      renderActivityPanel();
      return;
    }

    const btn = e.target.closest("[data-act]");
    if (btn) {
      const act = btn.dataset.act;
      const rid = btn.dataset.id;
      const role = state.bundle.roles.find((r) => r.role_id === rid);
      if (act === "edit") return openRoleModal(role);
      if (act === "doc") return openDocModal(rid);
      if (act === "handoff" || act === "retire" || act === "launch") {
        const map = {
          handoff: { type: "handoff_role", note: `UI 请求触发 ${role.display_name} 上下文换班` },
          retire: { type: "retire_role", note: `UI 请求流动岗 ${role.display_name} 完工归档退场` },
          launch: { type: "launch_role", note: `UI 请求拉起 ${role.display_name} 上岗` },
        }[act];
        await api(`/api/projects/${encodeURIComponent(state.currentKey)}/actions`, {
          method: "POST",
          body: JSON.stringify({ ...map, role_id: rid }),
        });
        showToast("已加入总监待执行队列");
        await loadProject(state.currentKey);
      }
      return;
    }

    const tbtn = e.target.closest("[data-tact]");
    if (tbtn) {
      e.stopPropagation();
      const tact = tbtn.dataset.tact;
      const tid = tbtn.dataset.tid;
      try {
        if (tact === "delete") {
          if (!confirm(`确定删除任务 ${tid}？`)) return;
          await api(`/api/projects/${encodeURIComponent(state.currentKey)}/tasks/${encodeURIComponent(tid)}`, { method: "DELETE" });
          $("taskDetailModal").classList.add("hidden");
          showToast(`已删除任务 ${tid}`);
          await loadProject(state.currentKey);
        } else if (tact === "complete") {
          $("taskDetailModal").classList.add("hidden");
          openTaskCompleteModal(tid);
        } else {
          await api(
            `/api/projects/${encodeURIComponent(state.currentKey)}/tasks/${encodeURIComponent(tid)}/transition`,
            { method: "POST", body: JSON.stringify({ action: tact }) }
          );
          $("taskDetailModal").classList.add("hidden");
          showToast(`任务 ${tid} 状态已更新 (${tact})`);
          await loadProject(state.currentKey);
        }
      } catch (err) {
        showToast(`操作失败：${err.message}`);
      }
      return;
    }

    const topen = e.target.closest("[data-topen]");
    if (topen) {
      openTaskDetailModal(topen.dataset.topen);
      return;
    }

    const cdelBtn = e.target.closest("[data-cdel]");
    if (cdelBtn) {
      if (!confirm(`确定删除接口契约 ${cdelBtn.dataset.cdel}？`)) return;
      await api(
        `/api/projects/${encodeURIComponent(state.currentKey)}/contracts/${encodeURIComponent(cdelBtn.dataset.cdel)}`,
        { method: "DELETE" }
      );
      showToast("接口契约已删除");
      await loadProject(state.currentKey);
    }

    const ackBtn = e.target.closest("[data-ack-id]");
    if (ackBtn) {
      await api(
        `/api/projects/${encodeURIComponent(state.currentKey)}/inbox/${encodeURIComponent(ackBtn.dataset.ackRole)}/${encodeURIComponent(ackBtn.dataset.ackId)}/ack`,
        { method: "POST", body: "{}" }
      );
      showToast("已标记信箱消息为已读");
      await loadProject(state.currentKey);
    }

    const paBtn = e.target.closest("[data-pa]");
    if (paBtn) {
      await api(
        `/api/projects/${encodeURIComponent(state.currentKey)}/actions/${encodeURIComponent(paBtn.dataset.aid)}/done`,
        { method: "POST", body: JSON.stringify({ status: paBtn.dataset.pa }) }
      );
      showToast("队列状态已更新");
      await loadProject(state.currentKey);
    }

    const pdiffBtn = e.target.closest("[data-pdiff]");
    if (pdiffBtn) {
      try {
        const res = await api(
          `/api/projects/${encodeURIComponent(state.currentKey)}/sync/digest?peer=${encodeURIComponent(pdiffBtn.dataset.pdiff)}&fetch=1&mark_seen=1`
        );
        renderDigestDiffBox(res);
        showToast(`已对比 ${pdiffBtn.dataset.pdiff} 相对上次的增量进展`);
      } catch (err) {
        showToast(`对比失败：${err.message}`);
      }
    }

    const paskBtn = e.target.closest("[data-pask]");
    if (paskBtn) {
      openPeerAskModal(paskBtn.dataset.pask || "");
    }

    const qrepBtn = e.target.closest("[data-qreply]");
    if (qrepBtn) {
      openTicketReplyModal(qrepBtn.dataset.qreply, qrepBtn.dataset.qsubj || "");
    }

    const qclsBtn = e.target.closest("[data-qclose]");
    if (qclsBtn) {
      const qid = qclsBtn.dataset.qclose;
      try {
        await api(
          `/api/projects/${encodeURIComponent(state.currentKey)}/sync/tickets/${encodeURIComponent(qid)}/close`,
          { method: "POST", body: "{}" }
        );
        showToast(`工单 ${qid} 已结案`);
        await loadProject(state.currentKey);
      } catch (err) {
        showToast(`结案失败：${err.message}`);
      }
    }
  });

  $("roleForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const selection = state.readModelChain();
    if (!selection) {
      $("modelError").scrollIntoView({ block: "center" });
      return;
    }
    const original = state.bundle.roles.find((role) => role.role_id === state.editingRoleId);
    const rolePayload = {
      role_id: $("fRoleId").value.trim(),
      short_tag: $("fShortTag").value.trim(),
      display_name: $("fDisplayName").value.trim(),
      tenure: $("fTenure").value,
      category: $("fCategory").value,
      workspace_mode: $("fWorkspace").value,
      branch_hint: $("fBranchHint").value.trim(),
      enabled: original?.enabled,
      persona_prompt: original?.persona_prompt,
      model_binding: selection.entries[0],
      model_fallbacks: selection.entries.slice(1),
      mission: $("fMission").value.trim(),
      deliverable_goal: $("fDeliverable").value.trim(),
      owned_paths: $("fOwnedPaths").value,
      routing_keywords: $("fKeywords").value,
      handoff_budget: {
        ...selection.hiddenOverrides,
        context_tier: $("fContextTier").value,
        warn_runs: Number($("fWarnRuns").value),
        max_runs: Number($("fMaxRuns").value),
        warn_items: Number($("fWarnItems").value),
        max_items: Number($("fMaxItems").value),
      },
      handoff_mode: $("fHandoffMode").value,
      retire_action: $("fRetireAction").value,
      pinned: $("fPinned").checked,
      can_merge_main: $("fCanMerge").checked,
      auto_triage_target: $("fAutoTriage").checked,
    };

    try {
      if (state.editingRoleId) {
        const scope = $("localModels").checked ? "local" : "project";
        await api(
          `/api/projects/${encodeURIComponent(state.currentKey)}/roles/${encodeURIComponent(state.editingRoleId)}`,
          { method: "PUT", body: JSON.stringify({ role: rolePayload, model_scope: scope }) }
        );
        const saved = scope === "local" ? "主备模型已在本机保存" : "编制已写入项目";
        showToast(saved + (rolePayload.tenure === "automation" ? "，T3 定时任务未变更" : "，现役对话的模型保持不变"));
      } else {
        await api(`/api/projects/${encodeURIComponent(state.currentKey)}/roles`, {
          method: "POST",
          body: JSON.stringify({ role: rolePayload, queue_launch: $("fQueueLaunch").checked }),
        });
        showToast("新岗位已创建");
      }
      $("roleModal").classList.add("hidden");
      await loadHub(state.currentKey);
    } catch (err) {
      showToast(`保存失败：${err.message}`);
    }
  });

  $("btnDeleteRole").addEventListener("click", async () => {
    if (!state.editingRoleId) return;
    if (!confirm(`确定删除岗位 ${state.editingRoleId}？（如该岗位有在岗对话，将自动入队归档而不强删历史）`)) return;
    await api(
      `/api/projects/${encodeURIComponent(state.currentKey)}/roles/${encodeURIComponent(state.editingRoleId)}`,
      { method: "DELETE" }
    );
    $("roleModal").classList.add("hidden");
    showToast("岗位已删除");
    await loadHub(state.currentKey);
  });

  $("btnSaveDoc").addEventListener("click", async () => {
    await api(
      `/api/projects/${encodeURIComponent(state.currentKey)}/roles/${encodeURIComponent(state.docRoleId)}/doc`,
      { method: "PUT", body: JSON.stringify({ content: $("docEditor").value }) }
    );
    $("docModal").classList.add("hidden");
    showToast("交接记忆已保存");
    await loadProject(state.currentKey);
  });

  document.querySelectorAll('input[name="triageMode"]').forEach((inp) => {
    inp.addEventListener("change", () => {
      document.querySelectorAll(".mode-card").forEach((c) => c.classList.remove("selected"));
      inp.closest(".mode-card").classList.add("selected");
    });
  });

  $("btnSaveRules").addEventListener("click", async () => {
    const mode = document.querySelector('input[name="triageMode"]:checked')?.value || "auto_forward";
    const escapes = $("escapePhrases")
      .value.split(/[,，\n]+/)
      .map((s) => s.trim())
      .filter(Boolean);
    await api(`/api/projects/${encodeURIComponent(state.currentKey)}/settings`, {
      method: "PUT",
      body: JSON.stringify({
        triage: {
          mode,
          fallback_role_id: $("fallbackRoleSelect").value,
          escape_phrases: escapes,
          archive_triage_thread: $("archiveTriageThread").checked,
        },
        communication: {
          l2_max_ping_pong_rounds: Number($("l2MaxRounds").value),
          l3_requires_user_approval: $("l3Approval").checked,
        },
      }),
    });
    showToast("前台分诊与协作规则已保存");
    await loadProject(state.currentKey);
  });

  $("btnSimulate").addEventListener("click", async () => {
    const txt = $("simInput").value.trim();
    if (!txt) return;
    const res = await api(
      `/api/projects/${encodeURIComponent(state.currentKey)}/route?text=${encodeURIComponent(txt)}`
    );
    const box = $("simResult");
    box.classList.remove("hidden");
    box.innerHTML = `
      <div><strong>分诊结果：</strong>${escapeHtml(res.target_display_name || "当前对话原地处理")}</div>
      <div class="mt-sm muted">${escapeHtml(res.reason)}</div>
    `;
  });

  $("btnNewProject").addEventListener("click", () => {
    const tSel = $("pTemplate");
    tSel.innerHTML = "";
    Object.entries(state.hub.templates).forEach(([k, v]) => {
      const opt = document.createElement("option");
      opt.value = k;
      opt.textContent = `${v.label}`;
      tSel.appendChild(opt);
    });
    $("pRoot").value = "";
    $("pName").value = "";
    $("projectModal").classList.remove("hidden");
  });

  $("projectForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const bundle = await api("/api/projects/init", {
        method: "POST",
        body: JSON.stringify({
          root: $("pRoot").value.trim(),
          name: $("pName").value.trim() || null,
          template: $("pTemplate").value,
        }),
      });
      $("projectModal").classList.add("hidden");
      showToast(`已接入项目 ${bundle.project_name}`);
      await loadHub(bundle.project_key);
    } catch (err) {
      showToast(`接入失败：${err.message}`);
    }
  });

  const catalogCmd = () => `目标项目 ${JSON.stringify(state.bundle.project_root)}。先核对 Hub 工具清单。若旧连接缺少所需动作或字段，使用同一本机环境的 ai-team-hub mcp 新建标准输入输出连接，用 tools/list 核验，再用 tools/call 调用同名工具，每次显式传 project。仍不支持或先前投递结果不明时停止并说明，禁止重发。\n` +
    `读取 T3 orchestrator_capabilities 的 providers。目录有截断且缺少岗位候选时按模型补查，合并后通过 team_handoff(action="sync_models", providers=完整合并结果) 更新本机目录。仅传实例、模型、选项与可用性字段，不传凭据。`;
  $("copyModelCatalog").addEventListener("click", () => {
    copyText(`只同步模型目录，不执行待办、不改编制或线程。\n${catalogCmd()}`, "已复制目录同步口令，请发给总监");
  });
  const syncCmd = () => {
    if (!state.bundle) return;
    copyText(
      `同步团队变更，只执行已授权的动作。\n${catalogCmd()}\n用 team_status 核对本项目待办与本机主备。\n` +
      `上岗、换班及恢复按 Team OS 协议调用 team_handoff(action="model_plan", role_id, action_id)。仅 ready 可执行，使用返回的 modelSelection。launch 复用 clientRequestId，configure 只操作经核实的原空闲线程。失败用 model_failure 回报，仅明确尚未执行的模型拒绝可顺延，状态不明停止，禁止重放。核验 T3 运行后用 team_heartbeat 携 action_id、attempt_id、active_model 和线程信息确认，成功后再归档旧代。`,
      "已复制同步口令，直接发给置顶的 [总监] 对话即可执行队列"
    );
  };
  $("btnCopySyncCmd").addEventListener("click", syncCmd);
  $("btnCopySyncCmd2").addEventListener("click", syncCmd);

  $("btnSyncAgents").addEventListener("click", async () => {
    try {
      const res = await api("/api/sync-agents", { method: "POST", body: JSON.stringify({ check: false }) });
      showToast(res.ok ? "四端全局规则与共享 Skill 同步完成" : "同步返回非零退出码");
    } catch (err) {
      showToast(`同步失败：${err.message}`);
    }
  });
}

initTheme();
bindEvents();
setActiveTab(state.activeTab);
loadHub().catch((err) => showToast(`加载失败：${err.message}`));
