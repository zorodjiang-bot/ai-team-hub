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

const urlTab = new URLSearchParams(window.location.search).get("tab");
const state = {
  hub: null,
  currentKey: null,
  bundle: null,
  activeTab: (urlTab && VIEW_META[urlTab]) ? urlTab : (localStorage.getItem("ath_tab") || "roles"),
  editingRoleId: null,
  docRoleId: null,
  completingTaskId: null,
  replyingTicketId: null,
  activeCfgTab: "claude_cli_cmd",
  taskRoleFilter: "",
};

const $ = (id) => document.getElementById(id);

function initTheme() {
  const saved = localStorage.getItem("ath_theme");
  if (saved === "light" || saved === "dark") {
    document.documentElement.dataset.theme = saved;
  }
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
  $("permanentGrid").innerHTML = `<div class="empty">点击左侧「+ 接入 / 新建项目」，30 秒初始化你的第一支 AI 团队。</div>`;
  $("ephemeralGrid").innerHTML = "";
}

function renderAll() {
  if (!state.bundle) return;
  renderKpis();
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

function renderRoleCard(r) {
  const cat = state.bundle.categories[r.category] || { label: r.category, color: "#5e6ad2" };
  const rt = r.runtime;
  const h = r.health;
  const eff = h.effective_budget || r.handoff_budget;
  const url = extractThreadUrl(rt.thread_link);
  const kws = (r.routing_keywords || []).slice(0, 5).join(" · ");
  const reasons = (h.trigger_reasons || []).join("；");

  return `
    <article class="role-card ${rt.status === "retired" ? "retired" : ""}">
      <div class="role-top">
        <div style="min-width:0">
          <div class="role-title-row">
            <span class="dot dot-${h.level}"></span>
            <span class="role-title">${escapeHtml(rt.live_title)}</span>
            ${r.pinned ? `<span class="pin-icon" title="置顶核心入口">★</span>` : ""}
          </div>
          <div class="meta-tags mt-sm">
            <span class="pill" style="border-color:${cat.color}44;color:${cat.color}">${escapeHtml(cat.label)}</span>
            <span class="pill">${escapeHtml(h.label)} · ${escapeHtml(h.tier_label || "1M")}</span>
            ${rt.compaction_count > 0 ? `<span class="pill pill-warn">压缩 ×${rt.compaction_count}</span>` : ""}
            ${rt.transcript_kb > 0 ? `<span class="pill mono">${rt.transcript_kb}KB</span>` : ""}
          </div>
        </div>
        <span class="meta-chip mono">${escapeHtml(r.role_id)}</span>
      </div>

      <p class="role-mission" title="${escapeHtml(r.mission)}">${escapeHtml(r.mission)}</p>
      ${renderWorktreeChip(r.worktree_status)}
      ${reasons ? `<div class="reason-strip reason-${h.level}"><strong>换班信号：</strong>${escapeHtml(reasons)}</div>` : ""}
      ${r.deliverable_goal ? `<div class="role-summary"><strong>交付目标：</strong>${escapeHtml(r.deliverable_goal)}</div>` : ""}
      ${rt.summary ? `<div class="role-summary"><strong>当前进展：</strong>${escapeHtml(rt.summary)}</div>` : ""}

      <div class="meters">
        <div>
          <div class="meter-label"><span>交互密度</span><span>${rt.item_count} / ${eff.max_items}</span></div>
          <div class="bar"><div class="bar-fill fill-${h.level}" style="width:${h.item_pct}%"></div></div>
        </div>
        <div>
          <div class="meter-label"><span>对话轮数</span><span>${rt.run_count} / ${eff.max_runs}</span></div>
          <div class="bar"><div class="bar-fill fill-${h.level}" style="width:${h.run_pct}%"></div></div>
        </div>
      </div>

      <div class="meta-tags">
        <span class="meta-chip mono">${escapeHtml(r.model_binding.provider)}/${escapeHtml(r.model_binding.model)}</span>
        <span class="meta-chip">${escapeHtml(r.workspace_mode)}</span>
      </div>
      ${kws ? `<div class="muted" style="font-size:11.5px">分诊词：${escapeHtml(kws)}</div>` : ""}

      <div class="role-actions">
        <button class="btn btn-secondary btn-xs" data-act="edit" data-id="${escapeHtml(r.role_id)}">编辑</button>
        <button class="btn btn-ghost btn-xs" data-act="doc" data-id="${escapeHtml(r.role_id)}">交接记忆</button>
        ${
          r.tenure === "permanent"
            ? `<button class="btn btn-ghost btn-xs" data-act="handoff" data-id="${escapeHtml(r.role_id)}">触发换班</button>`
            : `<button class="btn btn-ghost btn-xs" data-act="retire" data-id="${escapeHtml(r.role_id)}">完工退场</button>`
        }
        ${url ? `<a class="btn btn-ghost btn-xs" href="${escapeHtml(url)}">打开对话</a>` : `<button class="btn btn-ghost btn-xs" data-act="launch" data-id="${escapeHtml(r.role_id)}">拉起上岗</button>`}
      </div>
    </article>
  `;
}

function renderRoleGrids() {
  const roles = state.bundle.roles || [];
  const perm = roles.filter((r) => r.tenure === "permanent");
  const eph = roles.filter((r) => r.tenure === "ephemeral");
  $("permCount").textContent = `(${perm.length})`;
  $("ephCount").textContent = `(${eph.length})`;
  $("permanentGrid").innerHTML = perm.length
    ? perm.map(renderRoleCard).join("")
    : `<div class="empty">暂无固定岗位，点击右上角新增。</div>`;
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
  const allTasks = (state.bundle.tasks || []).filter((t) => !curVal || t.owner_role === curVal);
  const cols = [
    { key: "in_progress", title: "进行中", dot: "dot-yellow" },
    { key: "ready", title: "就绪可认领", dot: "dot-green" },
    { key: "blocked", title: "等待上游", dot: "dot-red" },
    { key: "done", title: "已完工", dot: "dot-idle" },
  ];

  $("dagBoard").innerHTML = cols
    .map((c) => {
      const items = allTasks.filter((t) => t.effective_status === c.key);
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
                        .map((b) => `<span class="dep-chip">等 ${escapeHtml(b.id)} (${escapeHtml(roleMap[b.owner_role] || b.owner_role)})</span>`)
                        .join("");
                      const unlocks = (t.blocks || []).length
                        ? `<div class="muted" style="font-size:11.5px">完工解锁：${escapeHtml(t.blocks.join(", "))}</div>`
                        : "";
                      return `
                        <div class="task-card">
                          <div class="task-top">
                            <span class="mono task-id">${escapeHtml(t.id)}</span>
                            <span class="prio prio-${escapeHtml(t.priority)}">${escapeHtml(t.priority)}</span>
                            <span class="meta-chip">${escapeHtml(roleMap[t.owner_role] || t.owner_role)}</span>
                          </div>
                          <div class="task-title">${escapeHtml(t.title)}</div>
                          ${t.description ? `<div class="task-desc">${escapeHtml(t.description)}</div>` : ""}
                          ${blockers ? `<div class="dep-row">${blockers}</div>` : ""}
                          ${unlocks}
                          ${t.evidence ? `<div class="muted mono" style="font-size:11px">证据：${escapeHtml(t.evidence)}</div>` : ""}
                          <div class="task-actions">
                            ${c.key === "ready" ? `<button class="btn btn-secondary btn-xs" data-tact="claim" data-tid="${escapeHtml(t.id)}">认领开工</button>` : ""}
                            ${c.key === "in_progress" || c.key === "ready" ? `<button class="btn btn-primary btn-xs" data-tact="complete" data-tid="${escapeHtml(t.id)}">标记完工</button>` : ""}
                            ${c.key === "done" ? `<button class="btn btn-ghost btn-xs" data-tact="reopen" data-tid="${escapeHtml(t.id)}">重开</button>` : ""}
                            <button class="btn btn-ghost btn-xs" data-tact="delete" data-tid="${escapeHtml(t.id)}">删除</button>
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
      <div class="task-desc">${escapeHtml(c.summary)}</div>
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

function renderActivityPanel() {
  const pending = state.bundle.pending_actions || [];
  const open = pending.filter((a) => a.status === "pending");
  const pl = $("pendingList");
  if (!open.length) {
    pl.innerHTML = `<div class="empty-sm">当前无待同步线程动作。所有配置均已就绪。</div>`;
  } else {
    pl.innerHTML = open
      .map(
        (a) => `
      <div class="list-item">
        <div>
          <div class="list-item-title">${escapeHtml(a.type)} · <span class="mono">${escapeHtml(a.role_id)}</span></div>
          <div class="list-item-meta">${escapeHtml(a.note || "")} · <span class="mono">${escapeHtml(a.created_at)}</span></div>
        </div>
        <div style="display:flex;gap:6px;flex-shrink:0">
          <button class="btn btn-ghost btn-xs" data-pa="done" data-aid="${escapeHtml(a.id)}">已完成</button>
          <button class="btn btn-ghost btn-xs" data-pa="cancelled" data-aid="${escapeHtml(a.id)}">取消</button>
        </div>
      </div>
    `
      )
      .join("");
  }

  const msgs = state.bundle.inboxes || [];
  const il = $("inboxList");
  if (!msgs.length) {
    il.innerHTML = `<div class="empty-sm">暂无跨岗位信箱消息。上游任务完工、CLI 协查或跨同事工单会自动投递到这里。</div>`;
  } else {
    il.innerHTML = msgs
      .map(
        (m) => `
      <div class="list-item ${m.acked ? "muted" : ""}">
        <div>
          <div class="list-item-title">
            ${m.acked ? "[已读]" : "<span class='dot dot-yellow'></span>"} ${escapeHtml(m.subject || m.kind)}
            <span class="mono muted">(${escapeHtml(m.from_role)} → ${escapeHtml(m.to_role)})</span>
          </div>
          <div class="list-item-meta">${escapeHtml(m.body)}</div>
          <div class="list-item-meta mono">${escapeHtml(m.id)} · ${escapeHtml(m.at)}${m.evidence ? ` · 证据: ${escapeHtml(m.evidence)}` : ""}</div>
        </div>
        ${
          !m.acked
            ? `<button class="btn btn-ghost btn-xs" style="flex-shrink:0" data-ack-role="${escapeHtml(m.to_role)}" data-ack-id="${escapeHtml(m.id)}">标已读</button>`
            : ""
        }
      </div>
    `
      )
      .join("");
  }

  const evs = state.bundle.events || [];
  const el = $("eventsList");
  if (!evs.length) {
    el.innerHTML = `<div class="empty-sm">暂无协作事件记录。</div>`;
  } else {
    el.innerHTML = evs
      .map(
        (e) => `
      <div class="list-item">
        <div>
          <div class="list-item-title"><span class="mono muted">[${escapeHtml(e.kind)}]</span> ${escapeHtml(e.summary)}</div>
          <div class="list-item-meta mono">${escapeHtml(e.source)} → ${escapeHtml(e.target)} · ${escapeHtml(e.at)}</div>
        </div>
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

  const mSel = $("fModelPreset");
  mSel.innerHTML = "";
  state.bundle.default_models.forEach((m) => {
    const opt = document.createElement("option");
    opt.value = JSON.stringify({ provider: m.provider, model: m.model, effort: m.effort });
    opt.textContent = m.label;
    mSel.appendChild(opt);
  });
}

function applyTierDefaults() {
  const tiers = state.bundle?.context_tiers || {};
  let tierKey = $("fContextTier").value;
  if (tierKey === "auto") {
    try {
      const mb = JSON.parse($("fModelPreset").value);
      const low = `${mb.provider || ""} ${mb.model || ""}`.toLowerCase();
      tierKey = /gemini|astra|1m|400k/.test(low) ? "large_1m" : "standard_200k";
    } catch {
      tierKey = "large_1m";
    }
  }
  const t = tiers[tierKey];
  if (!t) return;
  $("fWarnItems").value = t.warn_items;
  $("fMaxItems").value = t.max_items;
  $("fWarnRuns").value = t.warn_runs;
  $("fMaxRuns").value = t.max_runs;
}

function openRoleModal(role = null, defaultTenure = "permanent") {
  populateFormSelects();
  state.editingRoleId = role ? role.role_id : null;
  $("roleModalTitle").textContent = role ? `编辑岗位 · ${role.display_name}` : defaultTenure === "ephemeral" ? "新增流动岗位" : "新增固定岗位";
  $("fRoleId").value = role ? role.role_id : "";
  $("fRoleId").disabled = !!role;
  $("fTenure").value = role ? role.tenure : defaultTenure;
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
  $("fWarnRuns").value = role ? role.handoff_budget.warn_runs : 35;
  $("fMaxRuns").value = role ? role.handoff_budget.max_runs : 50;
  $("fWarnItems").value = role ? role.handoff_budget.warn_items : 1500;
  $("fMaxItems").value = role ? role.handoff_budget.max_items : 2400;
  $("fHandoffMode").value = role ? role.handoff_mode : defaultTenure === "ephemeral" ? "never" : "ask";
  $("fRetireAction").value = role ? role.retire_action : "archive";
  $("fPinned").checked = role ? !!role.pinned : false;
  $("fCanMerge").checked = role ? !!role.can_merge_main : !!catMeta.default_can_merge;
  $("fAutoTriage").checked = role ? role.auto_triage_target !== false : true;
  $("queueLaunchWrap").classList.toggle("hidden", !!role);
  $("btnDeleteRole").classList.toggle("hidden", !role);

  if (role?.model_binding) {
    const val = JSON.stringify({
      provider: role.model_binding.provider,
      model: role.model_binding.model,
      effort: role.model_binding.effort || "xhigh",
    });
    const mSel = $("fModelPreset");
    if (![...mSel.options].some((o) => o.value === val)) {
      const opt = document.createElement("option");
      opt.value = val;
      opt.textContent = `${role.model_binding.provider} · ${role.model_binding.model}`;
      mSel.appendChild(opt);
    }
    mSel.value = val;
  } else {
    applyTierDefaults();
  }

  toggleDeliverableField();
  $("roleModal").classList.remove("hidden");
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
  $("fContextTier").addEventListener("change", applyTierDefaults);
  $("fModelPreset").addEventListener("change", () => {
    if ($("fContextTier").value === "auto") applyTierDefaults();
  });

  $("taskRoleFilter").addEventListener("change", (e) => {
    state.taskRoleFilter = e.target.value;
    renderDagBoard();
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
    }

    const tbtn = e.target.closest("[data-tact]");
    if (tbtn) {
      const tact = tbtn.dataset.tact;
      const tid = tbtn.dataset.tid;
      try {
        if (tact === "delete") {
          if (!confirm(`确定删除任务 ${tid}？`)) return;
          await api(`/api/projects/${encodeURIComponent(state.currentKey)}/tasks/${encodeURIComponent(tid)}`, { method: "DELETE" });
          showToast(`已删除任务 ${tid}`);
          await loadProject(state.currentKey);
        } else if (tact === "complete") {
          openTaskCompleteModal(tid);
        } else {
          await api(
            `/api/projects/${encodeURIComponent(state.currentKey)}/tasks/${encodeURIComponent(tid)}/transition`,
            { method: "POST", body: JSON.stringify({ action: tact }) }
          );
          showToast(`任务 ${tid} 状态已更新 (${tact})`);
          await loadProject(state.currentKey);
        }
      } catch (err) {
        showToast(`操作失败：${err.message}`);
      }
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
    const rolePayload = {
      role_id: $("fRoleId").value.trim(),
      short_tag: $("fShortTag").value.trim(),
      display_name: $("fDisplayName").value.trim(),
      tenure: $("fTenure").value,
      category: $("fCategory").value,
      workspace_mode: $("fWorkspace").value,
      branch_hint: $("fBranchHint").value.trim(),
      model_binding: JSON.parse($("fModelPreset").value),
      mission: $("fMission").value.trim(),
      deliverable_goal: $("fDeliverable").value.trim(),
      owned_paths: $("fOwnedPaths").value,
      routing_keywords: $("fKeywords").value,
      handoff_budget: {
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
        await api(
          `/api/projects/${encodeURIComponent(state.currentKey)}/roles/${encodeURIComponent(state.editingRoleId)}`,
          { method: "PUT", body: JSON.stringify({ role: rolePayload }) }
        );
        showToast("岗位配置已保存并立即生效");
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

  const syncCmd = () => {
    if (!state.bundle) return;
    copyText(
      `同步团队变更（项目：${state.bundle.project_name}，路径：${state.bundle.project_root}）`,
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
