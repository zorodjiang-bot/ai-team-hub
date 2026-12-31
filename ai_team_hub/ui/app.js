const VIEW_META = {
  roles: "岗位", tasks: "任务与契约", models: "模型分配",
  sync: "协同", triage: "分诊与模板", ops: "信箱与动态",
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
  roleFilter: "active",
  selectedRole: null,
  requestSerial: 0,
  taskRoleFilter: "",
  taskStatusFilter: "all",
  taskSearch: "",
  taskViewMode: urlTaskView === "list" ? "list" : (urlTaskView === "board" || urlTaskView === "kanban") ? "board" : (localStorage.getItem("ath_task_view") || "list"),
  taskCollapsedGroups: { done: true },
  activeOpsSubTab: ["inbox", "events", "setup", "queue"].includes(urlOpsSubTab) ? urlOpsSubTab : (localStorage.getItem("ath_ops_subtab") || "inbox"),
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
    if (b.dataset.tab === key) b.setAttribute("aria-current", "page");
    else b.removeAttribute("aria-current");
  });
  document.querySelectorAll(".tab-panel").forEach((p) => {
    p.classList.toggle("active", p.id === `panel-${key}`);
  });
  $("topbarTitle").textContent = VIEW_META[key];
  if (key === "ops" && state.bundle && typeof loadInboxHistory === "function") loadInboxHistory();
  window.scrollTo(0, 0);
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
    $("mainContent").classList.add("hidden");
    $("emptyProject").classList.remove("hidden");
    return;
  }
  initialized.forEach((p) => {
    const opt = document.createElement("option");
    opt.value = p.project_key;
    opt.textContent = `${p.project_name || p.name} (${p.summary?.total_roles ?? 0}岗)`;
    sel.appendChild(opt);
  });
  const target = selectKey || state.currentKey || initialized[0].project_key;
  const key = initialized.some((p) => p.project_key === target) ? target : initialized[0].project_key;
  sel.value = key;
  await loadProject(key);
}

async function loadProject(pkey) {
  const serial = ++state.requestSerial;
  let bundle;
  try {
    bundle = await api(`/api/projects/${encodeURIComponent(pkey)}`);
  } catch (error) {
    if (serial !== state.requestSerial) return;
    $("projectSelect").value = state.currentKey || "";
    throw error;
  }
  if (serial !== state.requestSerial) return;
  if (state.currentKey !== pkey) {
    state.selectedRole = null;
    state.roleFilter = (bundle.roles || []).some(r => r.runtime?.status === "active") ? "active" : "all";
    state.selectedInboxId = null;
    state.inboxRoleFilter = "";
    state.taskRoleFilter = "";
    state.taskSearch = "";
    $("taskSearchInput").value = "";
    state.taskStatusFilter = "all";
  }
  state.currentKey = pkey;
  state.bundle = bundle;
  $("mainContent").classList.remove("hidden");
  $("emptyProject").classList.add("hidden");
  renderAll();
}

function renderAll() {
  if (!state.bundle) return;
  renderNavigation();
  renderModelMatrix();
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

function renderNavigation() {
  const s = state.bundle.summary || {};
  setBadge("pendingBadge", s.pending_action_count);
  setBadge("readyTaskBadge", state.bundle.task_summary?.ready);
  setBadge("unreadInboxBadge", s.unread_inbox_count);
  setBadge("peerAlertBadge", (state.bundle.sync_ticket_summary?.open_for_me || 0) + (s.file_collision_count || 0));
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
  const alerts = (watch?.alerts || []).length + Number(!!watch?.error)
    + (health || []).filter(row => ["exhausted", "cooldown", "low"].includes(row.status)).length;
  setBadge("modelAlertBadge", alerts);
  panel.classList.toggle("hidden", !alerts);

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
    const name = row.models.length > 2
      ? `<details><summary>${escapeHtml(row.provider)} · ${row.models.length} 个模型</summary>${escapeHtml(row.models.join("、"))}</details>`
      : `<span>${escapeHtml([row.provider, row.models.join("、")].filter(Boolean).join(" / "))}</span>`;
    const label = labels[row.status] || "用量未知";
    const remaining = row.remaining_percent;
    const percent = remaining > 0 && remaining < 0.01 ? "<0.01" : remaining?.toLocaleString("zh-CN", { maximumFractionDigits: 2 });
    const quota = remaining == null ? "" : `剩余 ${percent}%`;
    const time = row.until && formatShortTime(row.until * 1000);
    const expiry = time && (row.status === "cooldown" ? `冷却至 ${time}` : `${time} 重置`);
    const warning = ["low", "cooldown", "exhausted"].includes(row.status);
    return `<li>
      ${name}
      <span class="${warning ? "model-warning" : ""}">${escapeHtml([label, quota].filter(Boolean).join(" · "))}</span>
      <span>${escapeHtml([row.reason, expiry].filter(Boolean).join(" · "))}</span>
    </li>`;
  });
  $("channelBoard").innerHTML = panel.innerHTML = `
    <div class="model-heading">
      <h3>模型渠道与监听</h3>
      <span class="${["error", "stale"].includes(watch?.status) ? "model-warning" : ""}">
        ${escapeHtml(watchText.filter(Boolean).join(" · "))}
      </span>
    </div>
    ${issues.map((message) => `<div class="model-warning">${escapeHtml(message)}</div>`).join("")}
    ${channels.length ? `<ul>${channels.join("")}</ul>` : '<div class="sub">暂无渠道用量或冷却记录</div>'}`;
}

function roleName(r) {
  const title = r.display_name || r.role_id;
  return title.replace(/^\[[^\]]+\]\s*/, "") || title;
}

function modelLabel(m) {
  if (!m) return "未指定";
  const name = ({ "gemini-4-neon": "Neon", "gpt-6.3-astra": "Astra" })[m.model] || m.model;
  const effort = ({ ultra: "Ultra", xhigh: "XHigh", default: "" })[m.effort] ?? m.effort;
  return [name, effort].filter(Boolean).join(" ");
}

function modelFull(m) {
  return m ? [m.provider, m.model, m.effort === "default" ? "默认" : m.effort].filter(Boolean).join(" / ") : "";
}

function modelEvidence(rt) {
  const event = rt.model_event;
  const status = { ready: "待启动", blocked: "受阻", exhausted: "无可用候选", active: "已上岗" }[event?.status];
  const planned = event?.status === "ready" && modelFull(event.binding);
  const reported = rt.executed_model
    ? "实际执行　" + [rt.active_model?.provider, rt.executed_model].filter(Boolean).join(" / ")
    : rt.active_model ? "已核对绑定　" + modelFull(rt.active_model) : "尚无运行回报";
  const message = status && [status, planned, event.reason, event.at && formatShortTime(event.at)].filter(Boolean).join("　");
  return `<div class="evidence">${escapeHtml(reported)}</div>${message
    ? `<div class="${["blocked","exhausted"].includes(event.status) ? "model-warning" : "muted"}">${escapeHtml(message)}</div>` : ""}`;
}

function renderModelMatrix() {
  const b = state.bundle;
  const catalog = b.model_catalog;
  const expired = catalog?.updated_at && Date.now() - Date.parse(catalog.updated_at) > 900000;
  const status = !catalog?.updated_at ? "目录未同步" : `目录${expired ? "已过期" : "已同步"}　${formatShortTime(catalog.updated_at)}`;
  $("catalogStatus").textContent = `${status}。保存偏好不会更改现役对话或定时作业。`;
  const entry = m => `<strong title="${escapeHtml(modelFull(m))}">${escapeHtml(modelLabel(m))}</strong>
    <span class="muted">${escapeHtml(m?.provider)}</span>`;
  const lines = (b.roles || []).map(r => {
    const backups = r.model_fallbacks || [];
    const note = r.runtime?.status === "retired" ? "已退役" : r.tenure === "automation" ? "定时作业独立配置" : "";
    return `<tr>
      <td>${escapeHtml(roleName(r))}${note ? `<span class="muted">${note}</span>` : ""}</td>
      <td>${entry(r.model_binding)}</td>
      <td>${backups.length ? backups.map(entry).join("") : "未设置"}</td>
      <td>${modelEvidence(r.runtime || {})}</td>
      <td>${r.model_scope === "local" ? "仅本机" : "项目"}</td>
      <td><button class="btn btn-secondary btn-sm" data-act="edit-model" data-id="${escapeHtml(r.role_id)}">编辑主备</button></td>
    </tr>`;
  });
  $("modelMatrix").innerHTML = lines.length ? `<table class="wt-table model-matrix">
    <thead><tr><th>岗位</th><th>主模型</th><th>按序备选</th><th>最近回执</th><th>范围</th><th>操作</th></tr></thead>
    <tbody>${lines.join("")}</tbody></table>` : '<div class="empty">新增岗位后可以在这里分配模型。</div>';
}

const rosterIcons = {
  star: '<path d="m12 3 2.9 6 6.6.9-4.8 4.6 1.2 6.5-5.9-3.1L6.1 21l1.2-6.5-4.8-4.6L9.1 9Z"/>',
  flag: '<path d="M5 21V4c5-4 9 4 15 0v10c-6 4-10-4-15 0"/>',
  wait: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  live: '<circle cx="12" cy="12" r="9"/><path d="M12 6a6 6 0 0 1 0 12z" fill="currentColor" stroke="none"/>',
  check: '<path d="M4 13l5 5L20 6"/>',
  go: '<path d="M9 5l7 7-7 7"/>',
};
function glyph(key) {
  return `<svg class="glyph" aria-hidden="true" viewBox="0 0 24 24">${rosterIcons[key]}</svg>`;
}

function pendingFor(r) {
  return state.bundle.pending_actions?.find(a => a.role_id === r.role_id && a.status === "pending"
    && ["handoff_role", "recover_role", "launch_role", "retire_role"].includes(a.type));
}

function needsAttention(r) {
  return ["red", "yellow"].includes(r.health?.level) && r.runtime.status !== "retired";
}

function unresolvedIds(task) {
  if (task.unmet_blockers) return task.unmet_blockers.map(b => b.id);
  const tasks = state.bundle.tasks || [];
  return (task.blocked_by || []).filter(id => tasks.find(t => t.id === id)?.effective_status !== "done");
}

function taskCell(rid) {
  const own = (state.bundle.tasks || []).filter(t => t.owner_role === rid);
  const doing = own.filter(t => t.effective_status === "in_progress");
  const blocked = own.filter(t => t.effective_status === "blocked");
  if (doing.length) return `<span class="working">${glyph("live")} 进行中 ${doing.length}${blocked.length ? "，受阻 " + blocked.length : ""}</span>`;
  if (blocked.length) {
    const upstream = new Set(blocked.flatMap(unresolvedIds));
    const label = upstream.size === 1 ? "等待 " + [...upstream][0] : "受阻 " + blocked.length;
    return `<span>${glyph("wait")} ${escapeHtml(label)}</span>`;
  }
  const ready = own.filter(t => t.effective_status === "ready").length;
  return ready ? `待领 ${ready}` : "待命";
}

function rosterRow(r) {
  const rt = r.runtime;
  const health = r.health || {};
  const active = rt.status === "active";
  const selected = r.role_id === state.selectedRole;
  const status = pendingFor(r) ? "等待处理" : r.enabled === false ? "停用" :
    rt.status === "retired" ? "已退役" : !active ? "未上岗" :
    ({ red: "建议换班", yellow: "接近阈值", green: "正常" })[health.level] || health.label || "未回报";
  const binding = rt.active_model || r.model_binding;
  const alert = needsAttention(r);
  return `<button type="button" class="roster-row" data-role-select="${escapeHtml(r.role_id)}" aria-pressed="${selected}">
    <span class="roster-name">${CATEGORY_SVGS[r.category] || CATEGORY_SVGS.dev}
      <strong title="${escapeHtml(r.display_name)}">${escapeHtml(roleName(r))}</strong>
      ${rt.generation ? `<small>G${escapeHtml(rt.generation)}</small>` : ""}
      ${rt.starred ? glyph("star") : ""}</span>
    <span class="bound" title="${escapeHtml(modelFull(binding))}">${escapeHtml(modelLabel(binding))}${rt.active_model ? "" : " · 偏好"}</span>
    <span class="roster-task">${active ? taskCell(r.role_id) : "—"}</span>
    <span class="roster-condition ${alert ? "model-warning" : ""}">${alert ? glyph("flag") : status === "正常" ? glyph("check") : ""}${escapeHtml(status)}</span>
    ${glyph("go")}
  </button>`;
}

function renderInspector(r) {
  const pane = $("roleInspector");
  if (!r) {
    pane.innerHTML = '<p class="muted">选中岗位后查看模型和交接信息。</p>';
    return;
  }
  const rt = r.runtime;
  const h = r.health || {};
  const budget = h.effective_budget || r.handoff_budget || {};
  const rid = escapeHtml(r.role_id);
  const id = `data-id="${rid}"`;
  const href = extractThreadUrl(rt.thread_link);
  const summary = normalizeDisplayText(rt.summary || r.deliverable_goal || r.mission);
  const workload = getRoleWorkload(r.role_id);
  const work = (state.bundle.tasks || []).filter(t => t.owner_role === r.role_id && ["in_progress","blocked","ready"].includes(t.effective_status));
  const action = r.enabled === false || r.tenure === "automation" ? "" :
    rt.status !== "active" || !rt.thread_id ? "launch" : r.tenure === "ephemeral" ? "retire" : "handoff";
  const pending = pendingFor(r);
  const chain = [r.model_binding, ...(r.model_fallbacks || [])].filter(Boolean);
  const status = r.tenure === "automation" ? "自动值班" : r.tenure === "ephemeral" ? "流动岗" : "固定岗";
  pane.innerHTML = `<div class="inspector-title">
    <h2>${escapeHtml(roleName(r))}</h2>
    <button class="btn btn-icon favorite" data-star-role="${rid}" data-star-next="${rt.starred ? 0 : 1}"
      aria-label="特别关注" aria-pressed="${!!rt.starred}" title="${rt.starred ? "取消关注" : "特别关注"}">${glyph("star")}</button>
    </div>
    <div class="inspector-meta">${status}　${rid}${rt.generation ? `　第 ${escapeHtml(rt.generation)} 代` : ""}</div>
    <div class="role-controls">
      ${href && rt.status !== "retired" ? `<a class="btn btn-primary" href="${escapeHtml(href)}">打开对话</a>` : ""}
      <button class="btn btn-secondary" data-act="doc" ${id}>交接记录</button>
      <button class="btn btn-ghost" data-act="edit" ${id}>编辑</button>
    </div>
    <section>
      <div class="inspect-heading"><h3>当前任务</h3><span>${workload.unread ? `未读 ${workload.unread}` : ""}</span></div>
      ${work.length ? work.map(t => `<button class="role-task-link" data-topen="${escapeHtml(t.id)}">
        <span>${escapeHtml(t.id)}</span>${escapeHtml(t.title)}${glyph("go")}</button>`).join("") :
        `<p class="muted">${rt.status === "active" ? "暂无进行中或待领的任务" : "当前未在岗"}</p>`}
      ${summary ? `<details class="role-summary"><summary>${rt.summary ? "最近进展" : "职责与目标"}
        <span>${rt.summary && rt.updated_at ? escapeHtml(formatShortTime(rt.updated_at)) : ""}</span></summary>
        <p>${escapeHtml(summary)}</p>${rt.summary && r.mission ? `<p class="muted">${escapeHtml(r.mission)}</p>` : ""}</details>` : ""}
    </section>
    <section>
      <div class="inspect-heading"><h3>模型顺序</h3>
        <button class="text-button" data-act="edit-model" ${id}>${r.model_scope === "local" ? "本机覆盖" : "项目配置"}　编辑</button>
      </div>
      <ol class="route-list">${chain.map((m,i) => `<li title="${escapeHtml(modelFull(m))}">
        <div><strong>${escapeHtml(modelLabel(m))}</strong><span>${escapeHtml(m.provider)}</span></div>
        <span>${i ? "备选 " + i : "主模型"}</span></li>`).join("")}</ol>
      ${modelEvidence(rt)}
    </section>
    <section>
      <div class="inspect-heading"><h3>上下文</h3><span>${escapeHtml(h.tier_label)}</span></div>
      ${h.trigger_reasons?.length ? `<p class="model-warning">${escapeHtml(h.trigger_reasons.join("，"))}</p>` : ""}
      <dl class="context-facts">${[
        ["对话轮数", rt.run_count, budget.max_runs], ["自动压缩", rt.compaction_count, budget.max_compactions],
        ["交互条数", rt.item_count, budget.max_items], ["日志 KB", rt.transcript_kb, budget.max_transcript_kb],
      ].map(([label,value,max]) => `<div><dt>${label}</dt><dd>${escapeHtml(value ?? "—")} / ${escapeHtml(max ?? "—")}</dd></div>`).join("")}</dl>
      ${pending ? '<p class="pending-role" role="status">已提交，等待总监处理</p>' :
        action ? `<button class="btn ${needsAttention(r) ? "btn-primary" : "btn-secondary"}" data-act="${action}" ${id}>${roleActionLabel[action]}</button>` : ""}
    </section>
    ${renderWorktreeChip(r.worktree_status)}`;
}

const roleActionLabel = { launch: "申请上岗", handoff: "申请换班", retire: "申请退场" };

// The same upstream task can block multiple roles. Keep every edge, including external IDs.
function renderDependencies() {
  const tasks = state.bundle.tasks || [];
  const owners = new Map(state.bundle.roles.map(r => [r.role_id, r]));
  const byId = new Map(tasks.map(t => [t.id, t]));
  const groups = new Map();
  for (const task of tasks) {
    if (task.effective_status !== "blocked") continue;
    for (const id of new Set(unresolvedIds(task))) {
      if (!groups.has(id)) groups.set(id, []);
      groups.get(id).push(task);
    }
  }
  const roots = [...groups].sort((a, b) => b[1].length - a[1].length);
  const wrap = $("dependencies");
  if (!roots.length) {
    wrap.innerHTML = "";
    return;
  }
  const node = (task, root) => {
    const owner = owners.get(task.owner_role);
    const caption = owner ? roleName(owner) : task.owner_role || "负责人未知";
    const label = ({in_progress:"进行中", ready:"待领", blocked:"等待上游"})[task.effective_status];
    const inner = `<span class="flow-id">${escapeHtml(task.id)}${root && label ? "　" + label : ""}</span>
      <span class="flow-title">${escapeHtml(task.title)}</span><span class="flow-owner">${escapeHtml(caption)}</span>`;
    return owner ? `<button data-dependency-role="${escapeHtml(owner.role_id)}" class="flow-node"
      aria-pressed="${owner.role_id === state.selectedRole}" title="${escapeHtml(task.title)}">${inner}</button>` :
      `<div class="flow-node">${inner}</div>`;
  };
  wrap.innerHTML = `<div class="linehead"><h3>任务依赖</h3>
    <button class="text-button" data-to-tasks>查看全部任务 ${glyph("go")}</button></div>` +
    roots.map(([id,children]) => `<div class="flow-group">
      <div class="upstream">${node(byId.get(id) || { id, title:"未找到上游任务" }, true)}</div>
      <div class="downstream">${children.map(t => node(t, false)).join("")}</div>
    </div>`).join("");
}

function renderRoleGrids() {
  const roles = state.bundle.roles || [];
  const filters = [
    ["active", "在岗", r => r.runtime.status === "active"],
    ["all", "全部", () => true],
    ["starred", "关注", r => r.runtime.starred],
    ["alerts", "换班提醒", needsAttention],
    ["healthy", "正常", r => r.health.level === "green"],
  ];
  if (!roles.some(r => r.runtime.status === "active") && state.roleFilter === "active") state.roleFilter = "all";
  const bar = $("roleFilterBar");
  bar.innerHTML = filters.map(([key,label,test]) => {
    const n = roles.filter(test).length;
    return `<button class="role-filter ${key === "alerts" && n ? "model-warning" : ""}"
      aria-pressed="${key === state.roleFilter}" data-rfilter="${key}">${label} <span>${n}</span></button>`;
  }).join("");
  const include = filters.find(([key]) => key === state.roleFilter)[2];
  const rank = r => needsAttention(r) ? (r.health.level === "red" ? 0 : 1) : r.runtime.status === "retired" ? 6
    : isDirectorRole(r) ? 2 : r.runtime.starred ? 3 : r.runtime.status === "active" ? 4 : 5;
  const visible = roles.filter(include).sort((a,b) => rank(a) - rank(b));
  const sel = visible.find(r => r.role_id === state.selectedRole) || visible[0];
  state.selectedRole = sel?.role_id;
  $("roleList").innerHTML = visible.length ? `<div class="roster-row roster-cols">
    <span>岗位</span><span>绑定模型</span><span class="roster-task">当前任务</span><span>上下文</span></div>` +
    visible.map(rosterRow).join("") : '<div class="empty">没有符合筛选条件的岗位</div>';
  renderInspector(sel);
  renderDependencies();
}

function selectRole(rid) {
  const role = state.bundle.roles.find(r => r.role_id === rid);
  if (!role) return;
  if (![...document.querySelectorAll("[data-role-select]")].some(b => b.dataset.roleSelect === rid)) {
    state.roleFilter = role.runtime.status === "active" ? "active" : "all";
  }
  state.selectedRole = rid;
  renderRoleGrids();
  const selected = document.querySelector('[data-role-select][aria-pressed="true"]');
  selected?.focus({ preventScroll: true });
  selected?.scrollIntoView({ block: "nearest" });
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
                  <div class="muted mono wt-path" title="${escapeHtml(w.path)}">${escapeHtml(w.path)}</div>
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
                  ${t.last_run_error ? `<div class="muted sched-err" title="${escapeHtml(t.last_run_error)}">${escapeHtml(t.last_run_error.slice(0, 120))}</div>` : ""}
                </td>
                <td>
                  <div class="mono">${escapeHtml(t.schedule_label)}</div>
                  <div class="muted sched-sub">${escapeHtml(modeTxt)}</div>
                </td>
                <td>${escapeHtml(t.owner_display_name || "总监兜底")}</td>
                <td>${stBadge}</td>
                <td class="muted mono sched-thread">${threadTxt}</td>
              </tr>
            `;
          })
          .join("")}
      </tbody>
    </table>
  `;
}

const taskPhaseNames = {
  in_progress: "进行中", ready: "可认领", blocked: "等待上游", done: "已完成", cancelled: "已取消",
};

function taskPhase(task) {
  return task.effective_status || (task.status === "open" ? "ready" : task.status);
}

function taskRoleNames() {
  return new Map((state.bundle.roles || []).map((r) => [r.role_id, roleName(r)]));
}

function taskCommands(t, detail = false) {
  const phase = taskPhase(t);
  const action = (key, label) => `<button type="button" data-tact="${key}" data-tid="${escapeHtml(t.id)}"
    class="btn ${detail && key === "complete" ? "btn-primary" : "btn-ghost"} ${detail ? "btn-sm" : "btn-xs"}">${label}</button>`;
  return [
    phase === "ready" && action("claim", "认领"),
    (phase === "ready" || phase === "in_progress") && action("complete", detail ? "标记完工" : "完工"),
    phase === "done" && action("reopen", "重开"),
  ].filter(Boolean).join("");
}

function openTaskDetailModal(tid) {
  const tasks = new Map((state.bundle?.tasks || []).map((t) => [t.id, t]));
  const t = tasks.get(tid);
  if (!t) return;
  const roles = taskRoleNames();
  const owner = (item) => escapeHtml(roles.get(item.owner_role) || item.owner_role || "未分配");
  const phase = taskPhase(t);
  $("taskDetailTitle").textContent = `${t.id}　${t.title}`;
  $("taskDetailMeta").innerHTML = `
    <span>${escapeHtml(t.priority)}</span>
    <span>${escapeHtml(taskPhaseNames[phase] || phase)}</span>
    <span>负责岗位　${owner(t)}</span>
    ${t.updated_at ? `<span>更新于 ${escapeHtml(formatShortTime(t.updated_at))}</span>` : ""}
  `;

  // A dependency can be complete or one of several blockers. Present its actual state.
  function relations(label, ids) {
    if (!ids?.length) return "";
    const rows = ids.map((id) => {
      const other = tasks.get(id);
      if (!other) return `<p>${escapeHtml(id)}　任务不在当前项目中</p>`;
      const status = taskPhase(other);
      return `<button type="button" data-topen="${escapeHtml(id)}" class="task-neighbor">
        <span>${escapeHtml(id)}</span><strong>${escapeHtml(other.title)}</strong>
        <span>${owner(other)}</span><span>${escapeHtml(taskPhaseNames[status] || status)}</span>
      </button>`;
    });
    return `<section><h4>${label}</h4>${rows.join("")}</section>`;
  }

  $("taskDetailBody").innerHTML = `
    <section><h4>任务说明</h4><p>${escapeHtml(normalizeDisplayText(t.description || "尚未填写说明"))}</p></section>
    ${relations("上游任务", t.blocked_by || t.unmet_blockers?.map((b) => b.id))}
    ${relations("下游任务", t.blocks)}
    ${t.evidence ? `<section><h4>交付证据</h4><p>${escapeHtml(normalizeDisplayText(t.evidence))}</p></section>` : ""}
  `;
  $("taskDetailFooter").innerHTML = `
    <button type="button" class="btn btn-danger btn-sm" data-tact="delete" data-tid="${escapeHtml(t.id)}">删除任务</button>
    <div class="spacer"></div>
    ${taskCommands(t, true)}
  `;
  $("taskDetailModal").classList.remove("hidden");
  $("taskDetailTitle").tabIndex = -1;
  $("taskDetailTitle").focus();
}

function renderDagBoard() {
  const roles = taskRoleNames();
  const filter = $("taskRoleFilter");
  if (!roles.has(state.taskRoleFilter)) state.taskRoleFilter = "";
  filter.replaceChildren(new Option("全部岗位", ""));
  roles.forEach((label, id) => filter.add(new Option(label, id)));
  filter.value = state.taskRoleFilter;

  const query = state.taskSearch.trim().toLowerCase();
  const tasks = (state.bundle.tasks || []).filter((t) =>
    (!state.taskRoleFilter || t.owner_role === state.taskRoleFilter) &&
    (!query || [t.id, t.title, t.description, t.evidence].join(" ").toLowerCase().includes(query))
  );
  const groupByPhase = new Map(Object.keys(taskPhaseNames).map((k) => [k, []]));
  for (const task of tasks) groupByPhase.get(taskPhase(task))?.push(task);
  if (!(state.bundle.tasks || []).some((t) => taskPhase(t) === "cancelled")) groupByPhase.delete("cancelled");
  if (!groupByPhase.has(state.taskStatusFilter)) state.taskStatusFilter = "all";
  const current = state.taskStatusFilter;
  const board = state.taskViewMode === "board";
  $("taskStatusPills").innerHTML = [["all", tasks], ...groupByPhase].map(([key, items]) =>
    `<button type="button" aria-pressed="${key === current}" data-tstatus="${key}">
      ${taskPhaseNames[key] || "全部"} <span>${items.length}</span>
    </button>`
  ).join("");
  $("taskViewSwitch").querySelectorAll("[data-tview]").forEach((b) => {
    const selected = b.dataset.tview === state.taskViewMode;
    b.classList.toggle("active", selected);
    b.setAttribute("aria-pressed", selected);
  });

  function row(t) {
    const parents = unresolvedIds(t);
    const summary = [
      parents.length ? `等待 ${parents.join("、")}` : "",
      t.blocks?.length ? `下游 ${t.blocks.length} 项` : "",
      t.evidence ? "含证据" : "",
    ].filter(Boolean).join("　");
    const preview = normalizeDisplayText(t.description || t.evidence || "").replace(/\s+/g, " ");
    const name = roles.get(t.owner_role) || t.owner_role || "未分配";
    return `<div class="task-entry">
      <button type="button" class="task-open" data-topen="${escapeHtml(t.id)}">
        <span class="task-ref"><span data-priority="${escapeHtml(t.priority)}">${escapeHtml(t.priority)}</span>${escapeHtml(t.id)}</span>
        <span class="task-copy">
          <strong title="${escapeHtml(t.title)}">${escapeHtml(t.title)}</strong>
          ${preview ? `<span title="${escapeHtml(preview)}">${escapeHtml(preview)}</span>` : ""}
        </span>
        <span class="task-owner" title="${escapeHtml(name)}">${escapeHtml(name)}</span>
        <span class="task-deps" title="${escapeHtml(summary)}">${escapeHtml(summary || "—")}</span>
      </button>
      <div class="task-commands">${taskCommands(t)}</div>
    </div>`;
  }

  const groups = [...groupByPhase].filter(([key, items]) =>
    current === "all" ? board || items.length : key === current
  );
  const host = $("dagBoard");
  host.className = board ? "task-board" : "task-ledger";
  const headers = `<div class="task-columns">
    <span>优先级 / 编号</span><span>任务</span><span>负责岗位</span><span>依赖与证据</span>
  </div>`;
  if (!groups.some(([, items]) => items.length)) {
    host.innerHTML = `<p class="team-empty">${state.bundle.tasks?.length ? "没有匹配的任务。试试清空搜索或切换岗位。" : "暂无任务。新建任务后可指定负责岗位和上游依赖。"}</p>`;
    return;
  }
  const panels = groups.map(([key, items]) => {
    const canFold = !board && current === "all" && !query;
    const collapsed = canFold && !!state.taskCollapsedGroups[key];
    const title = `${taskPhaseNames[key]} <span>${items.length}</span>`;
    const heading = canFold
      ? `<button class="task-group-title" type="button" data-tgroup-toggle="${key}" aria-expanded="${!collapsed}">${title}</button>`
      : `<h3 class="task-group-title">${title}</h3>`;
    return `<section class="task-group">
      ${heading}
      ${collapsed ? "" : items.map(row).join("") || `<p class="team-empty">暂无任务</p>`}
    </section>`;
  }).join("");
  host.innerHTML = (board ? "" : headers) + panels;
}

function renderContracts() {
  const contracts = state.bundle.contracts || [];
  const roles = taskRoleNames();
  const labels = { agreed: "已定案", draft: "草案", deprecated: "已废弃" };
  $("contractTotal").textContent = contracts.length;
  $("contractsList").innerHTML = contracts.map((c) => {
    const consumers = (c.consumers || []).map((id) => roles.get(id) || id);
    return `<details>
      <summary>
        <span>${escapeHtml(c.id)}</span>
        <strong>${escapeHtml(c.name)}</strong>
        <span>${escapeHtml(c.version)}</span>
        <span>${escapeHtml(roles.get(c.owner_role) || c.owner_role)}</span>
        <span>${escapeHtml(labels[c.status] || c.status)}</span>
      </summary>
      <div class="contract-detail">
        <div>
          <p>${escapeHtml(normalizeDisplayText(c.summary))}</p>
          ${consumers.length ? `<p>使用岗位　${escapeHtml(consumers.join("、"))}</p>` : ""}
          ${c.schema_or_path ? `<code>${escapeHtml(c.schema_or_path)}</code>` : ""}
        </div>
        <button type="button" class="btn btn-ghost btn-sm" data-cdel="${escapeHtml(c.id)}">删除契约</button>
      </div>
    </details>`;
  }).join("") || `<p class="team-empty">暂无接口契约。发布后，团队可以查阅版本、负责人和使用岗位。</p>`;
}

function renderSyncPanel() {
  const sync = state.bundle.sync_status || {};
  const profile = state.bundle.peer_profile || sync.profile || {};
  const channel = sync.local_ref || sync.ref;
  const snapshot = sync.has_local_ref ? `快照 ${sync.ref_commit || "已创建"}` : "暂无本地快照";
  $("syncStatusLine").innerHTML = `<strong>${escapeHtml(profile.owner_name || "本机")}</strong>
    <span>${escapeHtml(channel || "尚未配置通道")}</span>
    <span>${escapeHtml(snapshot)}</span>`;

  const banner = $("collisionBanner");
  const conflicts = sync.file_collisions || [];
  banner.classList.toggle("hidden", !conflicts.length);
  banner.innerHTML = conflicts.map((c) => {
    const where = [c.owner_name, c.branch].filter(Boolean).join(" / ");
    return `<div>与 ${escapeHtml(where)} 同时修改了 <code>${escapeHtml(c.files.join("、"))}</code></div>`;
  }).join("");

  const digest = $("digestDiffBox");
  if (digest.dataset.project !== state.currentKey) {
    digest.classList.add("hidden");
    digest.replaceChildren();
    digest.dataset.project = state.currentKey;
    $("peerUrlInput").value = "";
  }
  $("profOwnerName").value = profile.owner_name || "";
  $("profPeerSlug").value = profile.peer_slug || "";
  $("profAutoFetch").checked = profile.auto_fetch_on_session_start !== false;
  const director = $("profDirectorRole");
  director.replaceChildren();
  (state.bundle.roles || []).forEach((r) => {
    director.add(new Option(`${roleName(r)} (${r.role_id})`, r.role_id));
  });
  if (profile.director_role_id) director.value = profile.director_role_id;

  const peers = sync.peers || [];
  $("peerTotal").textContent = peers.length;
  $("peersList").innerHTML = peers.map((p) => {
    const slug = p.peer_slug || p.peer_id;
    const self = slug === profile.peer_slug;
    const info = p.digest || {};
    const files = info.tracked_modified_files || [];
    const branch = [info.branch, info.head_short].filter(Boolean).join(" @ ");
    return `<article class="peer-entry">
      <div class="peer-heading">
        <strong>${escapeHtml(p.owner_name || p.author || slug)}</strong>
        <span>@${escapeHtml(slug)}${self ? "　本人" : ""}</span>
        <time title="${escapeHtml(p.updated_at)}">${escapeHtml(formatShortTime(p.updated_at))}</time>
      </div>
      ${p.director_display_name ? `<p>总监　${escapeHtml(p.director_display_name)}</p>` : ""}
      ${branch ? `<p>分支　${escapeHtml(branch)}</p>` : ""}
      ${files.length ? `<details><summary>正在修改 ${files.length} 个文件</summary>
        <code>${escapeHtml(files.join("\n"))}</code></details>` : ""}
      ${info.ai_note ? `<p>${escapeHtml(info.ai_note)}</p>` : ""}
      ${self ? "" : `<div class="peer-actions">
        <button class="btn btn-ghost btn-sm" data-pdiff="${escapeHtml(slug)}">查看变化</button>
        <button class="btn btn-secondary btn-sm" data-pask="${escapeHtml(slug)}">向总监提问</button>
      </div>`}
    </article>`;
  }).join("") || `<p class="team-empty">还没有同事进展。拉取全队，或在同步设置中连接同事的局域网地址。</p>`;

  const tickets = state.bundle.sync_tickets || [];
  const labels = { open: "待回复", answered: "已回复", escalated_to_humans: "待人工处理", closed: "已结案" };
  $("ticketTotal").textContent = tickets.length;
  $("peerTicketsList").innerHTML = tickets.map((q) => {
    const messages = q.messages || [];
    const rounds = q.round_count && q.max_rounds ? `第 ${q.round_count} / ${q.max_rounds} 轮` : "";
    const canReply = !["closed", "escalated_to_humans"].includes(q.status);
    return `<article class="peer-entry">
      <div class="peer-heading">
        <strong>${escapeHtml(q.subject)}</strong>
        <span data-ticket-state="${escapeHtml(q.status)}">${escapeHtml(labels[q.status] || q.status)}</span>
      </div>
      <p>${escapeHtml(q.from_owner || q.from_peer)} 至 ${escapeHtml(q.to_owner || q.to_peer)}　${escapeHtml(q.id)}　${escapeHtml(rounds)}</p>
      ${messages.length ? `<details class="peer-history">
        <summary>对话记录（${messages.length}）</summary>
        <ol>${messages.map((msg) => `<li>
          <strong>${escapeHtml(msg.author_name || msg.author_peer || "未署名")}</strong>
          <time>${escapeHtml(formatShortTime(msg.at))}</time>
          <p>${escapeHtml(msg.body)}</p>
          ${msg.evidence ? `<code>${escapeHtml(msg.evidence)}</code>` : ""}
        </li>`).join("")}</ol>
      </details>
      <p class="peer-latest">${escapeHtml(messages[messages.length - 1].body)}</p>` : ""}
      <div class="peer-actions">
        ${canReply ? `<button class="btn btn-secondary btn-sm" data-qreply="${escapeHtml(q.id)}" data-qsubj="${escapeHtml(q.subject)}">回复</button>` : ""}
        ${q.status !== "closed" ? `<button class="btn btn-ghost btn-sm" data-qclose="${escapeHtml(q.id)}">结案</button>` : ""}
      </div>
    </article>`;
  }).join("") || `<p class="team-empty">暂无未结工单。需要确认接口或进度时，可以向同事提问。</p>`;
}

async function checkDigest(peer = "") {
  const key = state.currentKey;
  const query = peer ? `peer=${encodeURIComponent(peer)}&` : "";
  try {
    const res = await api(`/api/projects/${encodeURIComponent(key)}/sync/digest?${query}fetch=1&mark_seen=1`);
    if (state.currentKey !== key) return;
    renderDigestDiffBox(res);
    showToast(`已对比 ${peer || "全部同事"} 相对上次的增量进展`);
    if (!peer) await loadProject(key);
  } catch (err) {
    if (state.currentKey === key) showToast(`对比失败：${err.message}`);
  }
}

function renderDigestDiffBox(data) {
  const box = $("digestDiffBox");
  box.classList.remove("hidden");
  // A valid comparison may be based on an older local snapshot after a failed fetch.
  const cached = data.fetch?.ok === false || data.fetch?.fetched_remote === false;
  const note = cached ? '<div class="sync-stale">未获取远端更新，以下内容来自本机快照。</div>' : "";
  if (!data.ok) {
    box.innerHTML = note + escapeHtml(data.error || "暂时无法查询同事进展。");
    return;
  }
  const peers = data.peers || [];
  if (!peers.length) {
    box.innerHTML = note + "还没有可比对的同事快照。";
    return;
  }
  box.innerHTML = note + peers.map((p) => {
    const baseline = p.since === "first-check" ? "首次查看" : formatShortTime(p.since);
    const items = [
      ["新增提交", (p.new_commits || []).map((c) => `${c.sha} ${c.subject}`)],
      ["新完成", (p.newly_completed_tasks || []).map((t) => `${t.id} ${t.title}`)],
      ["进行中", (p.in_progress_tasks || []).map((t) => `${t.id} ${t.title}`)],
      ["受阻", (p.blocked_tasks || []).map((t) => `${t.id} ${t.title}`)],
      ["契约变化", (p.changed_contracts || []).map((c) => `${c.name} ${c.version} (${c.change})`)],
      ["共同修改", p.file_collisions || []],
    ].filter(([, rows]) => rows.length);
    return `<article>
      <strong>${escapeHtml(p.owner_name)}　@${escapeHtml(p.peer_slug)}</strong>
      <p>总监　${escapeHtml(p.director_display_name || "未设置")}　对比基准　${escapeHtml(baseline)}</p>
      ${p.ai_note ? `<p>${escapeHtml(p.ai_note)}</p>` : ""}
      ${items.length ? `<dl>${items.map(([name, rows]) =>
        `<dt>${name}</dt><dd>${escapeHtml(rows.join("\n"))}</dd>`).join("")}</dl>` : "<p>没有新的变化。</p>"}
    </article>`;
  }).join("");
}

function renderTriagePanel() {
  const cfg = state.bundle.config;
  const triage = cfg.triage || {};
  const comm = cfg.communication || {};
  const rules = $("routingRules");
  if (rules.dataset.project !== state.currentKey) {
    rules.dataset.project = state.currentKey;
    $("simInput").value = "";
  }
  $("simResult").classList.add("hidden");
  $("triageDirty").classList.add("hidden");
  for (const input of rules.querySelectorAll('[name="triageMode"]')) {
    input.checked = input.value === (triage.mode || "auto_forward");
    input.closest(".mode-card").classList.toggle("selected", input.checked);
  }
  const fbSel = $("fallbackRoleSelect");
  fbSel.replaceChildren(...state.bundle.roles.map(r => new Option(roleName(r), r.role_id)));
  fbSel.value = triage.fallback_role_id || (state.bundle.roles[0]?.role_id ?? "");
  $("l2MaxRounds").value = comm.l2_max_ping_pong_rounds ?? 2;
  $("escapePhrases").value = (triage.escape_phrases || []).join(", ");
  $("archiveTriageThread").checked = triage.archive_triage_thread !== false;
  $("archiveTriageThread").disabled = triage.mode === "confirm_before_forward";
  $("l3Approval").checked = comm.l3_requires_user_approval !== false;

  rules.oninput = () => {
    $("triageDirty").classList.remove("hidden");
    $("archiveTriageThread").disabled = rules.querySelector('[value="confirm_before_forward"]').checked;
  };
  $("simInput").oninput = () => $("simResult").classList.add("hidden");
}

function renderConfigSnippet() {
  const cfgs = state.bundle?.client_configs || state.hub?.client_configs || {};
  const value = cfgs[state.activeCfgTab];
  $("cfgCodeBox").textContent = value || "当前环境没有提供这份配置。";
  $("cfgCodeBox").scrollLeft = 0;
  $("btnCopyConfig").disabled = !value;
  for (const button of $("cfgTabs").querySelectorAll("[data-cfg]")) {
    button.setAttribute("aria-pressed", button.dataset.cfg === state.activeCfgTab);
  }
}

function setOpsSubTab(key) {
  const tabs = $("opsSubTabs").querySelectorAll("[data-opstab]");
  const valid = [...tabs].some(tab => tab.dataset.opstab === key) ? key : "inbox";
  state.activeOpsSubTab = valid;
  localStorage.setItem("ath_ops_subtab", valid);
  for (const tab of tabs) {
    const active = tab.dataset.opstab === valid;
    tab.classList.toggle("active", active);
    tab.setAttribute("aria-pressed", active);
    $(tab.getAttribute("aria-controls")).classList.toggle("active", active);
  }
  loadInboxHistory();
}

// The project summary includes only the newest 40 messages. Fetch the rest on
// demand and discard stale replies when the project is refreshed or changed.
const INBOX_PREVIEW_LIMIT = 40;
let inboxHistory = {};
async function loadInboxHistory() {
  const bundle = state.bundle;
  if (!bundle || state.activeTab !== "ops" || state.activeOpsSubTab !== "inbox"
      || (bundle.inboxes?.length || 0) < INBOX_PREVIEW_LIMIT || inboxHistory.bundle === bundle) return;
  inboxHistory = { bundle, status: "loading" };
  const box = $("inboxStatus");
  $("btnAckAllInbox").disabled = true;
  box.classList.remove("hidden");
  box.textContent = "正在读取更早的消息…";
  try {
    const result = await api(`/api/projects/${encodeURIComponent(state.currentKey)}/inbox`);
    if (state.bundle !== bundle) return;
    if (!Array.isArray(result.messages)) throw new Error("消息格式无效");
    bundle.inboxes = result.messages;
    inboxHistory.status = "ready";
    box.classList.add("hidden");
    renderActivityPanel();
  } catch (error) {
    if (state.bundle !== bundle) return;
    inboxHistory.status = "error";
    box.textContent = `目前只显示最近 ${INBOX_PREVIEW_LIMIT} 条。读取完整信箱失败，${error.message} `;
    const retry = document.createElement("button");
    retry.className = "btn btn-secondary btn-sm";
    retry.textContent = "重试";
    retry.onclick = () => {
      inboxHistory = {};
      loadInboxHistory();
    };
    box.append(retry);
  }
}

function renderInbox(fmtRole) {
  const messages = state.bundle.inboxes || [];
  const partial = messages.length >= INBOX_PREVIEW_LIMIT &&
    (inboxHistory.bundle !== state.bundle || inboxHistory.status !== "ready");
  const unread = messages.filter(m => !m.acked).length;
  setBadge("opsInboxBadge", partial ? state.bundle.summary?.unread_inbox_count ?? unread : unread);
  const filter = $("inboxRoleFilter");
  const recipients = new Set(state.bundle.roles.map(r => r.role_id));
  for (const message of messages) recipients.add(message.to_role);
  if (!recipients.has(state.inboxRoleFilter)) state.inboxRoleFilter = "";
  filter.replaceChildren(new Option("全部收件岗位", ""),
    ...Array.from(recipients, id => new Option(fmtRole(id), id)));
  filter.value = state.inboxRoleFilter;

  for (const button of $("inboxFilterTabs").querySelectorAll("[data-infilter]")) {
    const active = button.dataset.infilter === state.inboxFilter;
    button.classList.toggle("active", active);
    button.setAttribute("aria-pressed", active);
  }
  const scoped = messages.filter(m => !state.inboxRoleFilter || m.to_role === state.inboxRoleFilter);
  const toRead = scoped.filter(m => !m.acked);
  const ackAll = $("btnAckAllInbox");
  ackAll.disabled = partial || !toRead.length;
  const scope = state.inboxRoleFilter ? "本岗" : "全部";
  ackAll.textContent = scope + "标为已读" + (!partial && toRead.length ? `（${toRead.length}）` : "");
  const rows = state.inboxFilter === "unread" ? toRead : scoped;
  const cur = rows.find(m => m.id === state.selectedInboxId) || rows[0];
  const list = $("inboxList");
  const reader = $("inboxDetailPane");
  const wasFocused = list.contains(document.activeElement);
  state.selectedInboxId = cur?.id || null;
  if (!cur) {
    const empty = partial ? "当前列表没有匹配的消息。" : state.inboxFilter === "unread" ? "没有未读消息" : "还没有消息";
    list.innerHTML = `<p class="ops-empty">${empty}</p>`;
    reader.innerHTML = `<p class="ops-empty">${scoped.length ? "切到「全部」查看已读消息。" : "可在这里阅读消息和查看交付证据。"}</p>`;
    return;
  }

  list.innerHTML = rows.map(m => {
    const selected = cur.id === m.id;
    const snippet = normalizeDisplayText(m.body).replace(/\s+/g, " ").slice(0, 150);
    const route = `${fmtRole(m.from_role)} → ${fmtRole(m.to_role)}`;
    return `<button type="button" class="inbox-row" data-inselect="${escapeHtml(m.id)}"
        tabindex="${selected ? 0 : -1}" aria-pressed="${selected}" aria-controls="inboxDetailPane">
      <span class="inbox-row-top">
        ${m.acked ? "" : '<span class="inbox-unread" role="img" aria-label="未读"></span>'}
        <span class="inbox-route" title="${escapeHtml(route)}">${escapeHtml(route)}</span>
        <time>${escapeHtml(formatShortTime(m.at))}</time>
      </span>
      <span class="inbox-subject" title="${escapeHtml(m.subject || m.kind)}">${escapeHtml(m.subject || m.kind)}</span>
      <span class="inbox-snippet" title="${escapeHtml(snippet)}">${escapeHtml(snippet)}</span>
    </button>`;
  }).join("");
  const current = list.querySelector('[aria-pressed="true"]');
  if (wasFocused) current.focus({ preventScroll: true });
  if (state.activeTab === "ops" && state.activeOpsSubTab === "inbox") {
    current.scrollIntoView({ block: "nearest" });
  }

  if (reader.dataset.message !== cur.id) reader.scrollTop = 0;
  reader.dataset.message = cur.id;
  reader.innerHTML = `
    <div class="inbox-reader-head">
      <h2>${escapeHtml(cur.subject || cur.kind)}</h2>
      ${cur.acked ? '<span class="inbox-read">已读</span>' :
        `<button class="btn btn-secondary btn-sm" data-ack-role="${escapeHtml(cur.to_role)}"
                 data-ack-id="${escapeHtml(cur.id)}">标为已读</button>`}
    </div>
    <div class="inbox-meta">
      <span>${escapeHtml(fmtRole(cur.from_role))} → ${escapeHtml(fmtRole(cur.to_role))}</span>
      <time>${escapeHtml(formatShortTime(cur.at))}</time>
      <span>${escapeHtml(cur.id)}</span>
    </div>
    <div class="inbox-body">${escapeHtml(normalizeDisplayText(cur.body))}</div>
    ${cur.evidence ? `<div class="inbox-evidence"><h3>关联证据</h3><pre>${escapeHtml(cur.evidence)}</pre></div>` : ""}`;
  list.onkeydown = event => {
    if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
    const byKey = {
      ArrowDown: current.nextElementSibling, ArrowUp: current.previousElementSibling,
      Home: list.firstElementChild, End: list.lastElementChild,
    };
    if (!Object.hasOwn(byKey, event.key)) return;
    event.preventDefault();
    byKey[event.key]?.click();
  };
}

function renderActivityPanel() {
  const { pending_actions: pending = [], events = [], roles } = state.bundle;
  const names = new Map(roles.map(r => [r.role_id, roleName(r)]));
  const fmtRole = id => names.get(id) || id || "—";
  if (inboxHistory.bundle !== state.bundle) $("inboxStatus").classList.add("hidden");
  setOpsSubTab(state.activeOpsSubTab);
  renderInbox(fmtRole);

  const open = pending.filter(a => a.status === "pending");
  setBadge("opsPendingBadge", open.length);
  const actions = new Map(Object.entries({
    launch_role: "上岗", handoff_role: "申请换班", retire_role: "退场", recover_role: "模型恢复",
    rename_role: "重命名岗位", archive_thread: "归档对话", rename_thread: "重命名对话",
  }));
  $("pendingList").innerHTML = open.map(a => `
    <div class="queue-row">
      <time>${escapeHtml(formatShortTime(a.created_at))}</time>
      <div>
        <strong>${escapeHtml(fmtRole(a.role_id))}　${escapeHtml(actions.get(a.type) || a.type)}</strong>
        ${[a.note, a.model_plan?.reason].filter(Boolean).map(text => `<p>${escapeHtml(text)}</p>`).join("")}
      </div>
      <div class="queue-actions">
        <button class="btn btn-secondary btn-sm" data-pa="done" data-aid="${escapeHtml(a.id)}">标记完成</button>
        <button class="btn btn-ghost btn-sm" data-pa="cancelled" data-aid="${escapeHtml(a.id)}">取消</button>
      </div>
    </div>`).join("") || '<p class="ops-empty">没有待处理的请求。</p>';

  const counts = new Map([["all", events.length]]);
  const labels = new Map(Object.entries({
    all: "全部", inbox: "信箱", task: "任务", doc: "交接", handoff: "换班", sync: "同步",
    queue: "队列", model: "模型", config: "设置", contract: "契约", checkpoint: "检查点",
  }));
  for (const event of events) {
    const kind = event.kind || "other";
    if (kind !== "all") counts.set(kind, (counts.get(kind) || 0) + 1);
  }
  if (!counts.has(state.eventKindFilter)) state.eventKindFilter = "all";
  const kindTabs = $("eventKindTabs");
  const restoreFocus = kindTabs.contains(document.activeElement);
  kindTabs.innerHTML = Array.from(counts, ([kind, n]) => `
    <button type="button" aria-pressed="${state.eventKindFilter === kind}" data-evkind="${escapeHtml(kind)}">
      ${escapeHtml(labels.get(kind) || kind)} <span>${n}</span>
    </button>`).join("");
  if (restoreFocus) kindTabs.querySelector('[aria-pressed="true"]').focus({ preventScroll: true });
  const shown = events.filter(e => state.eventKindFilter === "all" || (e.kind || "other") === state.eventKindFilter);
  $("eventsList").innerHTML = shown.map(e => `
    <div class="timeline-row">
      <time>${escapeHtml(formatShortTime(e.at))}</time>
      <span>${escapeHtml(labels.get(e.kind) || e.kind || "其他")}</span>
      <div>${escapeHtml(e.summary)}</div>
      <span>${escapeHtml(fmtRole(e.source))} → ${escapeHtml(fmtRole(e.target))}</span>
    </div>`).join("") || '<p class="ops-empty">暂无协作动态。</p>';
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

function bindRoster() {
  $("permanentGrid").addEventListener("click", e => {
    const b = e.target.closest("[data-role-select], [data-dependency-role]");
    if (b) selectRole(b.dataset.roleSelect || b.dataset.dependencyRole);
    if (e.target.closest("[data-to-tasks]")) setActiveTab("tasks");
  });
  $("roleList").addEventListener("keydown", e => {
    if (!["ArrowUp", "ArrowDown", "Home", "End"].includes(e.key) || e.altKey || e.ctrlKey || e.metaKey) return;
    const rows = [...$("roleList").querySelectorAll("[data-role-select]")];
    const index = rows.indexOf(e.target);
    if (index === -1) return;
    e.preventDefault();
    const next = e.key === "Home" ? 0 : e.key === "End" ? rows.length - 1 : index + (e.key === "ArrowUp" ? -1 : 1);
    if (rows[next]) selectRole(rows[next].dataset.roleSelect);
  });
}

async function requestRoleAction(btn, role, act) {
  if (pendingFor(role) || btn.disabled) return;
  const type = { launch: "launch_role", handoff: "handoff_role", retire: "retire_role" }[act];
  const key = state.currentKey;
  const question = $("roleAction");
  $("actionQuestion").textContent = `${roleName(role)} · ${roleActionLabel[act]}`;
  $("actionExplanation").textContent = "请求会加入总监的待办队列。提交后仍需总监执行，当前对话保持不变。";
  question.returnValue = "";
  question.showModal();
  await new Promise(resolve => question.addEventListener("close", resolve, { once: true }));
  if (question.returnValue !== "submit" || key !== state.currentKey || !btn.isConnected) return;
  btn.disabled = true;
  const job = { type, role_id: role.role_id, note: `${role.display_name} ${roleActionLabel[act]}` };
  try {
    await api(`/api/projects/${encodeURIComponent(key)}/actions`, { method: "POST", body: JSON.stringify(job) });
  } catch (err) {
    showToast(`未确认提交结果，请先刷新队列：${err.message}`);
    return;
  }
  if (key !== state.currentKey) return;
  // Disable resubmission even when refreshing a large project fails.
  (state.bundle.pending_actions ||= []).push({ ...job, status: "pending" });
  renderRoleGrids();
  try {
    await loadProject(key);
    showToast("已加入总监待办队列");
  } catch (err) {
    showToast(`已提交，刷新失败：${err.message}`);
  }
}

function bindEvents() {
  bindRoster();
  document.querySelectorAll(".nav-item[data-tab]").forEach((btn) => {
    btn.addEventListener("click", () => setActiveTab(btn.dataset.tab));
  });

  $("btnFirstProject").addEventListener("click", () => $("btnNewProject").click());
  document.addEventListener("click", event => {
    if (!event.target.closest("#hubMenu summary")) $("hubMenu").open = false;
  });
  $("projectSelect").addEventListener("change", async (e) => {
    if (!e.target.value) return;
    try {
      await loadProject(e.target.value);
    } catch (error) {
      showToast(`项目载入失败：${error.message}`);
    }
  });

  $("btnRefresh").addEventListener("click", async () => {
    $("btnRefresh").disabled = true;
    try {
      await loadHub(state.currentKey);
      showToast("数据已刷新");
    } catch (error) {
      showToast(`刷新失败：${error.message}`);
    } finally {
      $("btnRefresh").disabled = false;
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
      showToast(`已推送我的通道 ${res.ref}`);
      await loadProject(state.currentKey);
    } catch (err) {
      showToast(`推送失败：${err.message}`);
    }
  });

  $("btnCheckDigest").addEventListener("click", () => checkDigest());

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
    $("cfgTabs").querySelectorAll(".seg-btn").forEach((b) => b.classList.remove("active"));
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
      $("hubMenu").open = false;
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
        showToast(nextStar ? "已关注该岗位" : "已取消关注");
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
      if (!role) return;
      if (act === "edit" || act === "edit-model") {
        openRoleModal(role);
        if (act === "edit-model") {
          $("modelChain").scrollIntoView({ block: "center" });
          $("modelChain").querySelector("input,select")?.focus({ preventScroll: true });
        }
        return;
      }
      if (act === "doc") return openDocModal(rid);
      if (roleActionLabel[act]) await requestRoleAction(btn, role, act);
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
      const key = state.currentKey;
      ackBtn.disabled = true;
      try {
        await api(
          `/api/projects/${encodeURIComponent(key)}/inbox/${encodeURIComponent(ackBtn.dataset.ackRole)}/${encodeURIComponent(ackBtn.dataset.ackId)}/ack`,
          { method: "POST", body: "{}" }
        );
        if (state.currentKey !== key) return;
        showToast("消息已标为已读");
        await loadProject(key);
      } catch (error) {
        showToast(`更新信箱失败，${error.message}`);
      } finally {
        ackBtn.disabled = false;
      }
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
    if (pdiffBtn) await checkDigest(pdiffBtn.dataset.pdiff);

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
    if (!$("l2MaxRounds").reportValidity()) return;
    const mode = document.querySelector('input[name="triageMode"]:checked')?.value || "auto_forward";
    const escapes = $("escapePhrases").value.split(/[,，\n]+/).map(s => s.trim()).filter(Boolean);
    const key = state.currentKey;
    $("btnSaveRules").disabled = true;
    try {
      await api(`/api/projects/${encodeURIComponent(key)}/settings`, {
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
      if (state.currentKey !== key) return;
      showToast("分诊规则已保存");
      await loadProject(key);
    } catch (error) {
      showToast(`更新分诊规则失败，${error.message}`);
    } finally {
      $("btnSaveRules").disabled = false;
    }
  });

  $("btnSimulate").addEventListener("click", async () => {
    const txt = $("simInput").value.trim();
    const box = $("simResult");
    box.classList.remove("hidden");
    if (!txt) {
      box.textContent = "先输入一条需求。";
      $("simInput").focus();
      return;
    }
    const bundle = state.bundle;
    $("btnSimulate").disabled = true;
    box.textContent = "正在匹配岗位…";
    try {
      const res = await api(`/api/projects/${encodeURIComponent(state.currentKey)}/route?text=${encodeURIComponent(txt)}`);
      if (state.bundle !== bundle || $("simInput").value.trim() !== txt) return;
      let target = res.target_display_name || "留在当前对话";
      if (res.decision === "stay_local_or_director") target = `留在当前对话或交给${res.fallback_display_name || "总监"}`;
      if (res.decision === "route_to_role" && res.mode === "confirm_before_forward") target = `确认后转给${target}`;
      box.innerHTML = `<strong>${escapeHtml(target)}</strong><p>${escapeHtml(res.reason)}</p>`;
    } catch (error) {
      if (state.bundle === bundle) box.textContent = `预览失败，${error.message}`;
    } finally {
      $("btnSimulate").disabled = false;
    }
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
  $("btnCatalog").addEventListener("click", () => $("copyModelCatalog").click());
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
    if (!confirm("将本机共享的规则和技能同步到已安装的客户端，继续吗？")) return;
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
