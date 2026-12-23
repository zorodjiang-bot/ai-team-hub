const state = {
  hub: null,
  currentKey: null,
  bundle: null,
  editingRoleId: null,
  docRoleId: null,
};

const $ = (id) => document.getElementById(id);

function showToast(msg) {
  const el = $("toast");
  el.textContent = msg;
  el.classList.remove("hidden");
  clearTimeout(showToast._t);
  showToast._t = setTimeout(() => el.classList.add("hidden"), 2600);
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

async function loadHub(selectKey = null) {
  state.hub = await api("/api/hub");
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
  $("permanentGrid").innerHTML = `<div class="empty">点击顶部「+ 接入项目」，30 秒初始化你的第一支 AI 团队。</div>`;
  $("ephemeralGrid").innerHTML = "";
}

function renderAll() {
  if (!state.bundle) return;
  renderKpis();
  renderRoleGrids();
  renderTriagePanel();
  renderActivityPanel();
}

function renderKpis() {
  const s = state.bundle.summary;
  const modeLabel = state.bundle.config.triage?.mode === "auto_forward" ? "A · 自动转发" : "B · 确认后转";
  const badge = $("pendingBadge");
  if (s.pending_action_count > 0) {
    badge.textContent = s.pending_action_count;
    badge.classList.remove("hidden");
  } else {
    badge.classList.add("hidden");
  }
  $("kpiStrip").innerHTML = `
    <div class="kpi-card">
      <div class="kpi-label">在岗 / 总编制</div>
      <div class="kpi-val">${s.active_count} <span class="muted">/ ${s.total_roles}</span></div>
      <div class="kpi-sub">固定 ${s.permanent_count} · 流动 ${s.ephemeral_count}</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">上下文换班提醒</div>
      <div class="kpi-val" style="color:${s.handoff_alert_count ? "var(--amber)" : "var(--green)"}">${s.handoff_alert_count}</div>
      <div class="kpi-sub">${s.handoff_alert_count ? "有岗位触达黄/红灯阈值" : "全员上下文健康"}</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">前台分诊模式</div>
      <div class="kpi-val" style="font-size:18px;margin-top:9px">${modeLabel}</div>
      <div class="kpi-sub">${state.bundle.config.triage?.archive_triage_thread ? "转发后自动归档前台" : "保留前台对话"}</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">待总监同步动作</div>
      <div class="kpi-val" style="color:${s.pending_action_count ? "var(--amber)" : "var(--text)"}">${s.pending_action_count}</div>
      <div class="kpi-sub">配置修改实时生效，线程动作入队同步</div>
    </div>
  `;
}

function renderRoleCard(r) {
  const cat = state.bundle.categories[r.category] || { label: r.category, color: "#6366f1" };
  const rt = r.runtime;
  const h = r.health;
  const eff = h.effective_budget || r.handoff_budget;
  const url = extractThreadUrl(rt.thread_link);
  const kws = (r.routing_keywords || []).slice(0, 6).join(" · ");
  const reasons = (h.trigger_reasons || []).join("；");

  return `
    <article class="role-card ${rt.status === "retired" ? "retired" : ""}">
      <div class="role-top">
        <div>
          <div class="role-title-row">
            <span class="role-title">${escapeHtml(rt.live_title)}</span>
            ${r.pinned ? `<span class="pin-icon" title="置顶核心入口">★</span>` : ""}
          </div>
          <div class="meta-tags mt-sm">
            <span class="pill" style="border-color:${cat.color}55;color:${cat.color}">${escapeHtml(cat.label)}</span>
            <span class="pill"><span class="dot dot-${h.level}"></span>${escapeHtml(h.label)}</span>
            <span class="pill">${escapeHtml(h.tier_label || "1M 档")}</span>
            ${rt.compaction_count > 0 ? `<span class="pill pill-warn">压缩 ×${rt.compaction_count}</span>` : ""}
            ${rt.transcript_kb > 0 ? `<span class="pill">${rt.transcript_kb} KB</span>` : ""}
          </div>
        </div>
        <span class="meta-chip mono">${escapeHtml(r.role_id)}</span>
      </div>

      <p class="role-mission">${escapeHtml(r.mission)}</p>
      ${reasons ? `<div class="reason-strip reason-${h.level}"><strong>换班信号：</strong>${escapeHtml(reasons)}</div>` : ""}
      ${r.deliverable_goal ? `<div class="role-summary"><strong>阶段目标：</strong>${escapeHtml(r.deliverable_goal)}</div>` : ""}
      ${rt.summary ? `<div class="role-summary"><strong>当前状态：</strong>${escapeHtml(rt.summary)}</div>` : ""}

      <div class="meters">
        <div>
          <div class="meter-label"><span>交互密度（主）</span><span>${rt.item_count} / ${eff.max_items}</span></div>
          <div class="bar"><div class="bar-fill fill-${h.level}" style="width:${h.item_pct}%"></div></div>
        </div>
        <div>
          <div class="meter-label"><span>对话轮数（辅）</span><span>${rt.run_count} / ${eff.max_runs}</span></div>
          <div class="bar"><div class="bar-fill fill-${h.level}" style="width:${h.run_pct}%"></div></div>
        </div>
      </div>

      <div class="meta-tags">
        <span class="meta-chip">${escapeHtml(r.model_binding.provider)} · ${escapeHtml(r.model_binding.model)}</span>
        <span class="meta-chip">${escapeHtml(r.workspace_mode)}</span>
        ${rt.branch ? `<span class="meta-chip mono">${escapeHtml(rt.branch)}</span>` : ""}
      </div>
      ${kws ? `<div class="sub">分诊词：${escapeHtml(kws)}</div>` : ""}

      <div class="role-actions">
        <button class="btn btn-secondary btn-xs" data-act="edit" data-id="${escapeHtml(r.role_id)}">编辑岗位</button>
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
    : `<div class="empty">当前没有进行中的流动岗位。遇到临时专题（如前端改版、专项调研）时随时拉起，做完一键退场归档。</div>`;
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

function renderActivityPanel() {
  const pending = state.bundle.pending_actions || [];
  const open = pending.filter((a) => a.status === "pending");
  const pl = $("pendingList");
  if (!open.length) {
    pl.innerHTML = `<div class="empty">当前无待同步线程动作。所有配置均已就绪。</div>`;
  } else {
    pl.innerHTML = open
      .map(
        (a) => `
      <div class="list-item">
        <div>
          <div class="list-item-title">${escapeHtml(a.type)} · <span class="mono">${escapeHtml(a.role_id)}</span></div>
          <div class="list-item-meta">${escapeHtml(a.note || "")} · ${escapeHtml(a.created_at)}</div>
        </div>
        <div style="display:flex;gap:6px">
          <button class="btn btn-ghost btn-xs" data-pa="done" data-aid="${escapeHtml(a.id)}">标已完成</button>
          <button class="btn btn-ghost btn-xs" data-pa="cancelled" data-aid="${escapeHtml(a.id)}">取消</button>
        </div>
      </div>
    `
      )
      .join("");
  }

  const evs = state.bundle.events || [];
  const el = $("eventsList");
  if (!evs.length) {
    el.innerHTML = `<div class="empty">暂无协作事件记录。</div>`;
  } else {
    el.innerHTML = evs
      .map(
        (e) => `
      <div class="list-item">
        <div>
          <div class="list-item-title">[${escapeHtml(e.kind)}] ${escapeHtml(e.summary)}</div>
          <div class="list-item-meta">${escapeHtml(e.source)} → ${escapeHtml(e.target)} · ${escapeHtml(e.at)}</div>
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

async function copySyncCommand() {
  if (!state.bundle) return;
  const cmd = `同步团队变更（项目：${state.bundle.project_name}，路径：${state.bundle.project_root}）`;
  try {
    await navigator.clipboard.writeText(cmd);
    showToast("已复制同步口令，直接发给置顶的 [总监] 对话即可执行队列");
  } catch {
    prompt("复制下面这句发给 [总监] 对话：", cmd);
  }
}

function bindEvents() {
  document.querySelectorAll(".tab").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".tab").forEach((b) => b.classList.remove("active"));
      document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
      btn.classList.add("active");
      $(`panel-${btn.dataset.tab}`).classList.add("active");
    });
  });

  $("projectSelect").addEventListener("change", (e) => {
    if (e.target.value) loadProject(e.target.value);
  });

  $("btnTheme").addEventListener("click", () => {
    const html = document.documentElement;
    html.dataset.theme = html.dataset.theme === "dark" ? "light" : "dark";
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

  document.querySelectorAll("[data-close]").forEach((btn) => {
    btn.addEventListener("click", () => $(btn.dataset.close).classList.add("hidden"));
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
        showToast("已加入总监待执行队列，点顶部「复制同步口令」即可让总监执行");
        await loadProject(state.currentKey);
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

  $("btnCopySyncCmd").addEventListener("click", copySyncCommand);
  $("btnCopySyncCmd2").addEventListener("click", copySyncCommand);

  $("btnSyncAgents").addEventListener("click", async () => {
    try {
      const res = await api("/api/sync-agents", { method: "POST", body: JSON.stringify({ check: false }) });
      showToast(res.ok ? "四端全局规则与 13 项共享 Skill 同步完成" : "同步返回非零退出码");
    } catch (err) {
      showToast(`同步失败：${err.message}`);
    }
  });
}

bindEvents();
loadHub().catch((err) => showToast(`加载失败：${err.message}`));
