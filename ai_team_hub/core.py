#!/usr/bin/env python3
"""Core data model, worktree-safe runtime storage, templates, and routing for AI Team Hub."""

from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import subprocess
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ai_team_hub import model_dispatch, model_health, model_policy, model_watch

HUB_DATA_ROOT = Path(os.environ.get("AI_TEAM_HUB_HOME", Path.home() / ".ai-team-hub"))
HUB_REGISTRY_PATH = HUB_DATA_ROOT / "hub.json"
RUNTIME_ROOT = HUB_DATA_ROOT / "runtime"


def is_frozen() -> bool:
    """Return True when running inside a PyInstaller standalone executable."""
    return bool(getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"))


def resource_path(*parts: str) -> Path:
    """Resolve bundled static assets (`ui`, `skills/team-os`) in both source/wheel and PyInstaller single-binary builds."""
    if is_frozen():
        base = Path(getattr(sys, "_MEIPASS")) / "ai_team_hub"
    else:
        base = Path(__file__).resolve().parent
    return base.joinpath(*parts)

ROLE_CATEGORIES: dict[str, dict[str, Any]] = {
    "lead": {
        "label": "总控 / 架构",
        "short": "总监",
        "color": "#6366f1",
        "default_workspace": "main_readonly",
        "default_can_merge": True,
        "persona": "站在全局视角把控架构一致性与跨模块接口契约，主动排查模块割裂，协调合入 main 的先后顺序，替老板汇总进展并做跨组裁决。",
    },
    "data": {
        "label": "数据 / 基建",
        "short": "数据",
        "color": "#0ea5e9",
        "default_workspace": "worktree",
        "default_can_merge": False,
        "persona": "唯一负责数据底座、采集、回填、历史库契约、质量门禁与定时调度；严守 fail-closed 原则，不静默补零或覆盖冻结快照。",
    },
    "dev": {
        "label": "研发 / 工程",
        "short": "研发",
        "color": "#10b981",
        "default_workspace": "worktree",
        "default_can_merge": False,
        "persona": "负责核心业务模块实现、重构与单元测试；改动克制、先跑测试再宣称完成，主动检查对上下游接口和展示层的影响。",
    },
    "research": {
        "label": "策略 / 算法",
        "short": "研究",
        "color": "#f59e0b",
        "default_workspace": "worktree",
        "default_can_merge": False,
        "persona": "负责独立算法突破与实证实验；不自我设限、不造假升级，汇报结论必带业务核心指标与大白话对比。",
    },
    "qa": {
        "label": "测试 / 验收",
        "short": "测试",
        "color": "#ef4444",
        "default_workspace": "worktree",
        "default_can_merge": False,
        "persona": "担任最严苛的独立复现与工程验收官；坚持反迎合挑刺，用真实数据和反例验真，守住主线质量门槛。",
    },
    "ops": {
        "label": "运维 / 巡检",
        "short": "运维",
        "color": "#8b5cf6",
        "default_workspace": "main_readonly",
        "default_can_merge": False,
        "persona": "负责自动化调度、只读健康巡检、日志告警与故障定位；发现异常按路由通知责任岗位，不越权改业务代码。",
    },
    "explore": {
        "label": "调研 / 创意",
        "short": "调研",
        "color": "#ec4899",
        "default_workspace": "main_readonly",
        "default_can_merge": False,
        "persona": "负责前期技术选型、竞品调研、可视化/交互原型与玩法创意；先给对比表与明确推荐项，结论沉淀后即可归档退场。",
    },
}

CONTEXT_TIERS: dict[str, dict[str, Any]] = {
    "standard_200k": {
        "label": "200K 级窗口 (标准)",
        "short": "200K 档",
        "description": "适用于常规 200K 上下文模型（如 Claude / 标准 Codex），有效甜点区约 100K tokens。",
        "warn_items": 800,
        "max_items": 1400,
        "warn_runs": 20,
        "max_runs": 30,
        "warn_transcript_kb": 400,
        "max_transcript_kb": 650,
        "warn_compactions": 1,
        "max_compactions": 2,
    },
    "large_1m": {
        "label": "400K–1M 级窗口 (大窗口)",
        "short": "1M 档",
        "description": "适用于 Gemini Neon/Carbon / GPT-6.3 Astra 等大窗口模型，防注意力腐烂与日志污染。",
        "warn_items": 1500,
        "max_items": 2400,
        "warn_runs": 35,
        "max_runs": 50,
        "warn_transcript_kb": 800,
        "max_transcript_kb": 1200,
        "warn_compactions": 1,
        "max_compactions": 2,
    },
}

DEFAULT_MODELS = [
    {"provider": "antigravity", "model": "gemini-4-neon", "effort": "xhigh", "context_tier": "large_1m", "label": "Antigravity · Gemini Neon (XHigh · 1M)"},
    {"provider": "antigravity", "model": "gemini-4-carbon", "effort": "high", "context_tier": "large_1m", "label": "Antigravity · Gemini Carbon (High · 1M)"},
    {"provider": "antigravity", "model": "gemini-4-hydrogen", "effort": "high", "context_tier": "large_1m", "label": "Antigravity · Gemini Hydrogen (High · 1M)"},
    {"provider": "codex", "model": "gpt-6.3-astra", "effort": "high", "context_tier": "large_1m", "label": "Codex · GPT-6.3 Astra (400K+)"},
    {"provider": "codex", "model": "gpt-6.1-sol", "effort": "high", "context_tier": "standard_200k", "label": "Codex · GPT-6.1 Sol (200K)"},
    {"provider": "claude", "model": "claude-opus-4", "effort": "high", "context_tier": "standard_200k", "label": "Claude Code · Opus (200K)"},
    {"provider": "claude", "model": "claude-sonnet-4", "effort": "high", "context_tier": "standard_200k", "label": "Claude Code · Sonnet (200K)"},
    {"provider": "opencode-gdp", "model": "google/gemini-4-neon", "effort": "high", "context_tier": "large_1m", "label": "OpenCode GDP · Gemini Neon (1M)"},
]


def infer_context_tier(provider: str, model: str) -> str:
    """Infer context window tier from provider/model name."""
    low = f"{provider} {model}".lower()
    if any(tok in low for tok in ("gemini", "astra", "1m", "400k")):
        return "large_1m"
    return "standard_200k"


def resolve_effective_budget(role: dict[str, Any]) -> tuple[str, dict[str, int]]:
    """Resolve effective 4-dimension handoff thresholds based on context tier + overrides."""
    model_raw = role.get("model_binding") or {}
    budget_raw = role.get("handoff_budget") or {}
    requested_tier = str(budget_raw.get("context_tier") or "auto").strip().lower()
    if requested_tier in CONTEXT_TIERS:
        tier_key = requested_tier
    else:
        tier_key = infer_context_tier(str(model_raw.get("provider", "")), str(model_raw.get("model", "")))
    defaults = CONTEXT_TIERS[tier_key]

    def _pick(key: str, minimum: int) -> int:
        val = budget_raw.get(key)
        if val is None or val == "":
            return defaults[key]
        return max(minimum, int(val))

    warn_items = _pick("warn_items", 200)
    max_items = max(warn_items + 200, _pick("max_items", 400))
    warn_runs = _pick("warn_runs", 5)
    max_runs = max(warn_runs + 5, _pick("max_runs", 10))
    warn_kb = _pick("warn_transcript_kb", 100)
    max_kb = max(warn_kb + 100, _pick("max_transcript_kb", 200))
    warn_comp = _pick("warn_compactions", 1)
    max_comp = max(warn_comp + 1, _pick("max_compactions", 2))
    return tier_key, {
        "warn_items": warn_items,
        "max_items": max_items,
        "warn_runs": warn_runs,
        "max_runs": max_runs,
        "warn_transcript_kb": warn_kb,
        "max_transcript_kb": max_kb,
        "warn_compactions": warn_comp,
        "max_compactions": max_comp,
    }


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def atomic_write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / f".{path.name}.{os.getpid()}.{uuid.uuid4().hex[:6]}.tmp"
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / f".{path.name}.{os.getpid()}.{uuid.uuid4().hex[:6]}.tmp"
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def resolve_canonical_root(path_like: str | Path) -> Path:
    """Resolve any git worktree or subdirectory back to its primary canonical repo root."""
    p = Path(path_like).expanduser().resolve()
    if p.is_file():
        p = p.parent
    try:
        common = subprocess.run(
            ["git", "-C", str(p), "rev-parse", "--path-format=absolute", "--git-common-dir"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if common.returncode == 0:
            git_dir = Path(common.stdout.strip()).resolve()
            if git_dir.name == ".git":
                return git_dir.parent
    except Exception:
        pass
    try:
        top = subprocess.run(
            ["git", "-C", str(p), "rev-parse", "--show-toplevel"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if top.returncode == 0 and top.stdout.strip():
            return Path(top.stdout.strip()).resolve()
    except Exception:
        pass
    return p


def make_project_key(root: Path) -> str:
    canonical = resolve_canonical_root(root)
    norm = canonical.as_posix().lower()
    slug = re.sub(r"[^a-z0-9]+", "-", canonical.name.lower()).strip("-") or "project"
    digest = hashlib.sha1(norm.encode("utf-8")).hexdigest()[:8]
    return f"{slug}-{digest}"


def team_dir(project_root: Path) -> Path:
    return resolve_canonical_root(project_root) / ".ai-team"


def team_config_path(project_root: Path) -> Path:
    return team_dir(project_root) / "team.json"


def role_doc_path(project_root: Path, role_id: str) -> Path:
    return team_dir(project_root) / "roles" / f"{role_id}.md"


def runtime_dir(project_key: str) -> Path:
    return RUNTIME_ROOT / project_key


def state_path(project_key: str) -> Path:
    return runtime_dir(project_key) / "state.json"


def events_path(project_key: str) -> Path:
    return runtime_dir(project_key) / "events.jsonl"


def pending_actions_path(project_key: str) -> Path:
    return runtime_dir(project_key) / "pending_actions.json"


def tasks_path(project_key: str) -> Path:
    return runtime_dir(project_key) / "tasks.json"


def inbox_dir(project_key: str) -> Path:
    return runtime_dir(project_key) / "inbox"


def checkpoints_dir(project_key: str) -> Path:
    return runtime_dir(project_key) / "checkpoints"


def load_registry() -> dict[str, Any]:
    if not HUB_REGISTRY_PATH.is_file():
        return {"version": 1, "projects": {}}
    return json.loads(HUB_REGISTRY_PATH.read_text(encoding="utf-8"))


def save_registry(reg: dict[str, Any]) -> None:
    pkg_dir = Path(__file__).resolve().parent
    code_root = pkg_dir.parent if (pkg_dir.parent / "cli.py").is_file() else pkg_dir
    reg["hub_code_dir"] = code_root.as_posix()
    reg["updated_at"] = utc_now()
    atomic_write_json(HUB_REGISTRY_PATH, reg)


def register_project(project_root: str | Path, name: str | None = None) -> dict[str, Any]:
    canonical = resolve_canonical_root(project_root)
    pkey = make_project_key(canonical)
    reg = load_registry()
    existing = reg["projects"].get(pkey, {})
    entry = {
        "project_key": pkey,
        "name": name or existing.get("name") or canonical.name,
        "root": canonical.as_posix(),
        "registered_at": existing.get("registered_at") or utc_now(),
        "updated_at": utc_now(),
    }
    reg["projects"][pkey] = entry
    save_registry(reg)
    return entry


def normalize_role(role: dict[str, Any]) -> dict[str, Any]:
    rid = re.sub(r"[^a-z0-9_-]+", "-", str(role.get("role_id", "")).strip().lower()).strip("-")
    if not rid:
        raise ValueError("role_id is required and must contain letters/digits.")
    category = str(role.get("category", "dev")).strip().lower()
    if category not in ROLE_CATEGORIES:
        category = "dev"
    cat_meta = ROLE_CATEGORIES[category]
    tenure = str(role.get("tenure", "permanent")).strip().lower()
    if tenure not in ("permanent", "ephemeral", "automation"):
        tenure = "permanent"
    short_tag = str(role.get("short_tag") or cat_meta["short"]).strip()
    display_name = str(role.get("display_name") or f"[{short_tag}] {rid}").strip()
    if not display_name.startswith("["):
        display_name = f"[{short_tag}] {display_name}"

    def _to_list(v: Any) -> list[str]:
        if isinstance(v, list):
            return [str(x).strip() for x in v if str(x).strip()]
        if isinstance(v, str):
            return [x.strip() for x in re.split(r"[,，\n]+", v) if x.strip()]
        return []

    model_binding, *model_fallbacks = model_policy.normalize_chain(role)
    budget_raw = role.get("handoff_budget") or {}
    context_tier = str(budget_raw.get("context_tier") or "auto").strip().lower()
    if context_tier not in ("auto", *CONTEXT_TIERS.keys()):
        context_tier = "auto"
    _, eff_budget = resolve_effective_budget(
        {"model_binding": model_binding, "handoff_budget": {**budget_raw, "context_tier": context_tier}}
    )

    handoff_mode = str(role.get("handoff_mode") or ("never" if tenure in ("ephemeral", "automation") else "ask")).strip()
    if handoff_mode not in ("ask", "auto_milestone", "never"):
        handoff_mode = "never" if tenure in ("ephemeral", "automation") else "ask"
    retire_action = str(role.get("retire_action") or "archive").strip()
    if retire_action not in ("archive", "settle"):
        retire_action = "archive"

    return {
        "role_id": rid,
        "short_tag": short_tag,
        "display_name": display_name,
        "tenure": tenure,
        "category": category,
        "pinned": bool(role.get("pinned", category == "lead")),
        "mission": str(role.get("mission") or cat_meta["persona"]).strip(),
        "persona_prompt": str(role.get("persona_prompt") or cat_meta["persona"]).strip(),
        "workspace_mode": str(role.get("workspace_mode") or cat_meta["default_workspace"]).strip(),
        "branch_hint": str(role.get("branch_hint") or "").strip(),
        "owned_paths": _to_list(role.get("owned_paths")),
        "routing_keywords": _to_list(role.get("routing_keywords")),
        "can_merge_main": bool(role.get("can_merge_main", cat_meta["default_can_merge"])),
        "auto_triage_target": bool(role.get("auto_triage_target", tenure != "automation")),
        "model_binding": model_binding,
        "model_fallbacks": model_fallbacks,
        "handoff_budget": {
            "context_tier": context_tier,
            **eff_budget,
        },
        "handoff_mode": handoff_mode,
        "retire_action": retire_action,
        "deliverable_goal": str(role.get("deliverable_goal") or "").strip(),
        "enabled": bool(role.get("enabled", True)),
    }


def preset_templates() -> dict[str, dict[str, Any]]:
    return {
        "quant-research": {
            "label": "量化研究与交易团队",
            "description": "总控 + 数据调度 + 策略研究 + 独立验收（适合量化/数据驱动项目）",
            "roles": [
                {
                    "role_id": "tech-director",
                    "short_tag": "总监",
                    "display_name": "[总监] 全局总控",
                    "tenure": "permanent",
                    "category": "lead",
                    "pinned": True,
                    "mission": "统筹跨模块接口契约、防系统割裂、排定合入 main 顺序、巡检团队换班与待办队列。",
                    "workspace_mode": "main_readonly",
                    "branch_hint": "main",
                    "owned_paths": [".ai-team/", "docs/", "instructions/"],
                    "routing_keywords": ["全局", "架构", "割裂", "排期", "跨模块", "同步团队", "统筹", "合入顺序", "团队状态"],
                    "can_merge_main": True,
                },
                {
                    "role_id": "data-lead",
                    "short_tag": "数据",
                    "display_name": "[数据] 数据与调度",
                    "tenure": "permanent",
                    "category": "data",
                    "mission": "负责全市场行情、历史回填、5m/日线/龙虎榜数据底座、数据质量门禁与定时采集调度。",
                    "workspace_mode": "worktree",
                    "branch_hint": "data/",
                    "owned_paths": ["data/", "scripts/", "config/history_plan.yaml"],
                    "routing_keywords": ["数据", "补数", "回填", "5分钟", "五分钟", "日线", "行情", "定时任务", "采集", "入库", "巡检"],
                },
                {
                    "role_id": "strategy-lead",
                    "short_tag": "策略",
                    "display_name": "[策略] 核心模型研究",
                    "tenure": "permanent",
                    "category": "research",
                    "mission": "负责核心选股与排序算法研发、特征工程与消融验证，汇报必带核心实盘指标。",
                    "workspace_mode": "worktree",
                    "branch_hint": "exp/",
                    "owned_paths": ["research/"],
                    "routing_keywords": ["策略", "模型", "特征", "回测", "胜率", "因子", "训练"],
                },
                {
                    "role_id": "qa-verifier",
                    "short_tag": "测试",
                    "display_name": "[测试] 复现与验收",
                    "tenure": "permanent",
                    "category": "qa",
                    "mission": "独立复现全链路、排查数据泄露与工程隐患、执行合入前验收回归。",
                    "workspace_mode": "worktree",
                    "branch_hint": "verify/",
                    "owned_paths": ["tests/"],
                    "routing_keywords": ["验收", "复现", "测试", "回归", "对账", "回放", "查bug", "防泄露"],
                },
            ],
        },
        "indie-game": {
            "label": "独立游戏研发团队",
            "description": "总监 + 玩法数值 + 客户端表现 + 平衡测试（适合肉鸽/策略独立游戏）",
            "roles": [
                {
                    "role_id": "tech-director",
                    "short_tag": "总监",
                    "display_name": "[总监] 制作人总控",
                    "tenure": "permanent",
                    "category": "lead",
                    "pinned": True,
                    "mission": "把控游戏核心循环、版本里程碑、模块接口与发布打包。",
                    "routing_keywords": ["全局", "里程碑", "版本", "发版", "架构", "同步团队"],
                },
                {
                    "role_id": "gameplay-lead",
                    "short_tag": "玩法",
                    "display_name": "[玩法] 机制与数值",
                    "tenure": "permanent",
                    "category": "dev",
                    "mission": "负责卡牌/回合规则引擎、构筑流派、敌人设计与数值平衡模型。",
                    "routing_keywords": ["玩法", "卡牌", "数值", "技能", "流派", "敌人", "结算", "规则"],
                },
                {
                    "role_id": "client-ui",
                    "short_tag": "表现",
                    "display_name": "[表现] 界面与动效",
                    "tenure": "permanent",
                    "category": "dev",
                    "mission": "负责游戏 UI、操作手感、动效反馈、多端适配（含苹果设备）。",
                    "routing_keywords": ["界面", "UI", "动画", "特效", "音效", "手感", "iPad", "适配"],
                },
                {
                    "role_id": "qa-balance",
                    "short_tag": "测试",
                    "display_name": "[测试] 模拟与验收",
                    "tenure": "permanent",
                    "category": "qa",
                    "mission": "编写自动化对局模拟器检查坏死局、数值膨胀与边界 Bug。",
                    "routing_keywords": ["测试", "平衡", "模拟", "死循环", "Bug", "验收"],
                },
            ],
        },
        "fullstack-app": {
            "label": "通用软件研发团队",
            "description": "总监 + 后端研发 + 前端交互 + 质量验收",
            "roles": [
                {
                    "role_id": "tech-director",
                    "short_tag": "总监",
                    "display_name": "[总监] 技术总监",
                    "tenure": "permanent",
                    "category": "lead",
                    "pinned": True,
                    "mission": "把控整体架构、接口契约、代码质量与发布顺序。",
                    "routing_keywords": ["全局", "架构", "接口", "方案", "统筹", "合入"],
                },
                {
                    "role_id": "backend-dev",
                    "short_tag": "后端",
                    "display_name": "[后端] 服务与存储",
                    "tenure": "permanent",
                    "category": "dev",
                    "mission": "负责服务端逻辑、数据库模型、API 契约与性能安全。",
                    "routing_keywords": ["后端", "接口", "API", "数据库", "服务", "鉴权"],
                },
                {
                    "role_id": "frontend-dev",
                    "short_tag": "前端",
                    "display_name": "[前端] 界面与交互",
                    "tenure": "permanent",
                    "category": "dev",
                    "mission": "负责前端页面、组件库、状态管理与响应式体验。",
                    "routing_keywords": ["前端", "页面", "样式", "UI", "交互", "按钮", "移动端"],
                },
                {
                    "role_id": "qa-verifier",
                    "short_tag": "测试",
                    "display_name": "[测试] 质量与回归",
                    "tenure": "permanent",
                    "category": "qa",
                    "mission": "负责端到端测试、边界用例验证与上线前把关。",
                    "routing_keywords": ["测试", "回归", "验收", "Bug", "复现"],
                },
            ],
        },
        "blank": {
            "label": "空白自定义团队",
            "description": "仅预置一个全局总控岗位，其余固定/流动岗位由你自由添加",
            "roles": [
                {
                    "role_id": "tech-director",
                    "short_tag": "总监",
                    "display_name": "[总监] 全局总控",
                    "tenure": "permanent",
                    "category": "lead",
                    "pinned": True,
                    "mission": "统筹当前项目全局方向、协调子岗位与把关主线质量。",
                    "routing_keywords": ["全局", "架构", "统筹", "同步团队"],
                }
            ],
        },
    }


def render_default_role_doc(project_name: str, role: dict[str, Any]) -> str:
    if role["tenure"] == "permanent":
        tenure_cn = "固定岗（长期常驻，满阈值自动换代）"
    elif role["tenure"] == "automation":
        tenure_cn = "自动值班岗（定时作业专用，freshSession 零上下文膨胀，免换班、免前台分诊）"
    else:
        tenure_cn = "流动岗（专题交付，完工即归档退场）"
    cat_cn = ROLE_CATEGORIES.get(role["category"], {}).get("label", role["category"])
    paths = ", ".join(role["owned_paths"]) or "按当前任务约定"
    goal_line = f"\n- **阶段交付目标**：{role['deliverable_goal']}" if role.get("deliverable_goal") else ""
    return (
        f"# {role['display_name']} · 交接与上下文记忆档案\n\n"
        f"> 所属项目：`{project_name}` ｜ 岗位 ID：`{role['role_id']}` ｜ 编制：{tenure_cn} ｜ 类型：{cat_cn}\n"
        f"> 本文档硬限 200 行以内，换班时仅保留最新真相，不搬运旧对话废话。\n\n"
        f"## 1. 职责与权限边界\n"
        f"- **核心定位**：{role['mission']}\n"
        f"- **负责目录**：{paths}\n"
        f"- **工作区策略**：`{role['workspace_mode']}`（分支提示：`{role['branch_hint'] or 'main'}`）{goal_line}\n\n"
        f"## 2. 当前代码基线与在途事项\n"
        f"- **最新基线 Commit**：待接岗核实\n"
        f"- **正在推进**：暂无\n"
        f"- **阻塞 / 待确认**：暂无\n\n"
        f"## 3. 已定案规则与用户硬偏好\n"
        f"- 汇报先给大白话结论与明确推荐项（带编号方便手机拍板）。\n"
        f"- 严禁未验证先宣称完成；不越权改动其他岗位目录。\n\n"
        f"## 4. 一键复验命令\n"
        f"```powershell\n"
        f"git status --short\n"
        f"```\n\n"
        f"## 5. 历代归档对话（只读底账）\n"
        f"- （尚无已归档前任对话）\n"
    )


def init_project_team(
    project_root: str | Path,
    *,
    name: str | None = None,
    template: str = "fullstack-app",
    custom_roles: list[dict[str, Any]] | None = None,
    overwrite: bool = False,
) -> dict[str, Any]:
    canonical = resolve_canonical_root(project_root)
    if not canonical.is_dir():
        raise FileNotFoundError(f"Project folder does not exist: {canonical}")
    pkey = make_project_key(canonical)
    cfg_path = team_config_path(canonical)
    if cfg_path.is_file() and not overwrite:
        register_project(canonical, name=name)
        return load_project_bundle(canonical)

    presets = preset_templates()
    tpl = presets.get(template, presets["fullstack-app"])
    raw_roles = custom_roles if custom_roles is not None else tpl["roles"]
    roles = [normalize_role(r) for r in raw_roles]

    team_cfg = {
        "version": 1,
        "project_key": pkey,
        "project_name": name or canonical.name,
        "triage": {
            "mode": "auto_forward",  # A: auto_forward | B: confirm_before_forward
            "archive_triage_thread": True,
            "fallback_role_id": "tech-director",
            "escape_phrases": ["别转", "原地聊", "就在这聊", "不要转"],
        },
        "communication": {
            "l1_read_only_auto": True,
            "l2_max_ping_pong_rounds": 2,
            "l3_requires_user_approval": True,
        },
        "roles": roles,
        "created_at": utc_now(),
        "updated_at": utc_now(),
    }
    atomic_write_json(cfg_path, team_cfg)

    for role in roles:
        doc_p = role_doc_path(canonical, role["role_id"])
        if not doc_p.is_file() or overwrite:
            atomic_write_text(doc_p, render_default_role_doc(team_cfg["project_name"], role))

    # Initialize shared runtime state if absent
    st_p = state_path(pkey)
    if not st_p.is_file():
        atomic_write_json(
            st_p,
            {
                "version": 1,
                "project_key": pkey,
                "project_root": canonical.as_posix(),
                "roles": {},
                "updated_at": utc_now(),
            },
        )
    pa_p = pending_actions_path(pkey)
    if not pa_p.is_file():
        atomic_write_json(pa_p, {"version": 1, "actions": []})

    register_project(canonical, name=team_cfg["project_name"])
    return load_project_bundle(canonical)


def load_team_config(project_root: str | Path) -> dict[str, Any]:
    canonical = resolve_canonical_root(project_root)
    cfg_p = team_config_path(canonical)
    if not cfg_p.is_file():
        raise FileNotFoundError(f"Team config not found: {cfg_p}")
    cfg = json.loads(cfg_p.read_text(encoding="utf-8"))
    if not cfg.get("project_key"):
        cfg["project_key"] = make_project_key(canonical)
    return cfg


def save_team_config(project_root: str | Path, cfg: dict[str, Any]) -> None:
    cfg["updated_at"] = utc_now()
    atomic_write_json(team_config_path(Path(project_root)), cfg)


def load_runtime_state(project_key: str) -> dict[str, Any]:
    st_p = state_path(project_key)
    if not st_p.is_file():
        return {"version": 1, "project_key": project_key, "roles": {}, "updated_at": utc_now()}
    return json.loads(st_p.read_text(encoding="utf-8"))


def save_runtime_state(project_key: str, st: dict[str, Any]) -> None:
    st["updated_at"] = utc_now()
    atomic_write_json(state_path(project_key), st)


def compute_health(role: dict[str, Any], rt: dict[str, Any]) -> dict[str, Any]:
    if role.get("model_scope") == "local":
        project_binding = role["project_model_binding"] or model_policy.normalize_chain({})[0]
        active = rt.get("active_model") or role["model_binding"]
        role = {**role, "model_binding": project_binding}
    else:
        active = rt.get("active_model")
    if active and role.get("handoff_budget", {}).get("context_tier", "auto") == "auto":
        # Legacy configs materialize tier defaults. Carry over only non-default overrides.
        old_tier, _ = resolve_effective_budget(role)
        budget = {k: v for k, v in role.get("handoff_budget", {}).items()
                  if v != CONTEXT_TIERS[old_tier].get(k)}
        role = {**role, "model_binding": active, "handoff_budget": budget}
    tier_key, eff = resolve_effective_budget(role)
    tier_meta = CONTEXT_TIERS[tier_key]
    status = rt.get("status", "unassigned")
    if status in ("retired", "unassigned"):
        return {
            "level": "idle" if status == "unassigned" else "retired",
            "label": "待上岗" if status == "unassigned" else "已退场归档",
            "resolved_tier": tier_key,
            "tier_label": tier_meta["short"],
            "item_pct": 0,
            "run_pct": 0,
            "transcript_pct": 0,
            "compaction_count": 0,
            "transcript_kb": 0,
            "trigger_reasons": [],
            "effective_budget": eff,
            "needs_handoff": False,
        }

    runs = int(rt.get("run_count", 0) or 0)
    items = int(rt.get("item_count", 0) or 0)
    compactions = int(rt.get("compaction_count", 0) or 0)
    transcript_kb = int(rt.get("transcript_kb", 0) or 0)
    milestone_ready = bool(rt.get("milestone_ready", False))

    item_pct = min(100, round(items * 100 / max(1, eff["max_items"])))
    run_pct = min(100, round(runs * 100 / max(1, eff["max_runs"])))
    transcript_pct = min(100, round(transcript_kb * 100 / max(1, eff["max_transcript_kb"]))) if transcript_kb > 0 else 0

    red_reasons: list[str] = []
    yellow_reasons: list[str] = []

    # 1. Hard signal: automatic context compaction (lossy summary already happened)
    if compactions >= eff["max_compactions"]:
        red_reasons.append(f"已自动压缩 {compactions} 次（原始细节明显衰减）")
    elif compactions >= eff["warn_compactions"]:
        if milestone_ready:
            red_reasons.append(f"已自动压缩 {compactions} 次且阶段收尾（最佳换班点）")
        else:
            yellow_reasons.append(f"已触发自动压缩 {compactions} 次（本步收尾建议换班）")

    # 2. Measured transcript size (when available, e.g., Antigravity transcript_full.jsonl)
    if transcript_kb >= eff["max_transcript_kb"]:
        red_reasons.append(f"实测日志 {transcript_kb} KB ≥ {eff['max_transcript_kb']} KB")
    elif transcript_kb >= eff["warn_transcript_kb"]:
        yellow_reasons.append(f"实测日志 {transcript_kb} KB ≥ {eff['warn_transcript_kb']} KB")

    # 3. Primary proxy: tool + message density (itemCount) scaled by model context tier
    if items >= eff["max_items"]:
        red_reasons.append(f"交互密度 {items} 条 ≥ {eff['max_items']}（{tier_meta['short']}红灯）")
    elif items >= eff["warn_items"]:
        yellow_reasons.append(f"交互密度 {items} 条 ≥ {eff['warn_items']}（{tier_meta['short']}预警）")

    # 4. Secondary fallback: run count + natural milestone boundary
    if runs >= eff["max_runs"]:
        red_reasons.append(f"对话轮数 {runs} ≥ {eff['max_runs']}（兜底上限）")
    elif runs >= eff["warn_runs"]:
        yellow_reasons.append(f"对话轮数 {runs} ≥ {eff['warn_runs']}（偏长）")

    if milestone_ready and not red_reasons and (items >= eff["warn_items"] // 2 or runs >= eff["warn_runs"] // 2):
        yellow_reasons.append("阶段里程碑收尾（零损耗自然换班点）")

    if red_reasons:
        level, label, needs = "red", "建议立即换班", True
        reasons = red_reasons + yellow_reasons
    elif yellow_reasons:
        level, label, needs = "yellow", "上下文偏重 · 准备换班", False
        reasons = yellow_reasons
    else:
        level, label, needs = "green", "上下文健康", False
        reasons = []

    return {
        "level": level,
        "label": label,
        "resolved_tier": tier_key,
        "tier_label": tier_meta["short"],
        "item_pct": item_pct,
        "run_pct": run_pct,
        "transcript_pct": transcript_pct,
        "compaction_count": compactions,
        "transcript_kb": transcript_kb,
        "trigger_reasons": reasons,
        "effective_budget": eff,
        "needs_handoff": needs,
    }


def load_events(project_key: str, limit: int = 50) -> list[dict[str, Any]]:
    ep = events_path(project_key)
    if not ep.is_file():
        return []
    lines = [ln.strip() for ln in ep.read_text(encoding="utf-8").splitlines() if ln.strip()]
    out = []
    for ln in lines[-limit:]:
        try:
            out.append(json.loads(ln))
        except Exception:
            continue
    return list(reversed(out))


def append_event(
    project_key: str,
    *,
    kind: str,
    source: str,
    target: str,
    summary: str,
    meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    ev = {
        "id": uuid.uuid4().hex[:10],
        "at": utc_now(),
        "kind": kind,
        "source": source,
        "target": target,
        "summary": summary,
        "meta": meta or {},
    }
    ep = events_path(project_key)
    ep.parent.mkdir(parents=True, exist_ok=True)
    with ep.open("a", encoding="utf-8") as f:
        f.write(json.dumps(ev, ensure_ascii=False) + "\n")
    return ev


def load_pending_actions(project_key: str) -> list[dict[str, Any]]:
    pa = pending_actions_path(project_key)
    if not pa.is_file():
        return []
    data = json.loads(pa.read_text(encoding="utf-8"))
    return list(data.get("actions", []))


def save_pending_actions(project_key: str, actions: list[dict[str, Any]]) -> None:
    atomic_write_json(pending_actions_path(project_key), {"version": 1, "actions": actions, "updated_at": utc_now()})


def enqueue_action(
    project_key: str,
    *,
    action_type: str,
    role_id: str,
    payload: dict[str, Any] | None = None,
    note: str = "",
    config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if action_type == "recover_role":
        raise ValueError("在岗模型恢复必须通过 model_failure 提供故障线程和运行记录。")
    if action_type in model_dispatch.MODEL_ACTIONS:
        if config is None:
            config = load_team_config(load_registry()["projects"][project_key]["root"])
        role = model_dispatch.role_config(config, role_id)
        binding, *fallbacks = model_policy.normalize_chain(role)
        payload = {"display_name": role["display_name"], "model_binding": binding, "model_fallbacks": fallbacks}
    item = {
        "id": uuid.uuid4().hex[:10],
        "type": action_type,
        "role_id": role_id,
        "payload": payload or {},
        "note": note,
        "status": "pending",
        "created_at": utc_now(),
    }
    with model_dispatch.runtime_lock(project_key):
        actions = load_pending_actions(project_key)
        actions.append(item)
        save_pending_actions(project_key, actions)
    return item


def complete_action(project_key: str, action_id: str, *, status: str = "done", note: str = "") -> dict[str, Any]:
    with model_dispatch.runtime_lock(project_key):
        actions = load_pending_actions(project_key)
        found = None
        for item in actions:
            if item.get("id") == action_id:
                item["status"] = status
                item["completed_at"] = utc_now()
                if note:
                    item["result_note"] = note
                found = item
                break
        if found is None:
            raise KeyError(f"Action not found: {action_id}")
        save_pending_actions(project_key, actions)
        return found


def update_heartbeat(
    project_root: str | Path,
    *,
    role_id: str,
    thread_id: str = "",
    thread_link: str = "",
    generation: int | None = None,
    run_count: int | None = None,
    item_count: int | None = None,
    compaction_count: int | None = None,
    transcript_kb: int | None = None,
    transcript_file: str = "",
    milestone_ready: bool | None = None,
    status: str = "active",
    summary: str = "",
    branch: str = "",
    worktree: str = "",
    archive_previous: bool = False,
    active_model: dict[str, str] | None = None,
    executed_model: str = "",
    action_id: str = "",
    attempt_id: str = "",
) -> dict[str, Any]:
    cfg = load_team_config(project_root)
    pkey = cfg["project_key"]
    with model_dispatch.runtime_lock(pkey):
        st = load_runtime_state(pkey)
        cur = copy.deepcopy(st["roles"].get(role_id, {}))
        archived = list(cur.get("archived_threads", []))

        prev_tid = cur.get("thread_id", "")
        if active_model is not None:
            active_model = model_policy.normalize_chain({"model_binding": active_model})[0]
            if not thread_id or status != "active":
                raise ValueError("实际模型回执需要现役 thread_id。")
        if executed_model and not active_model:
            raise ValueError("executed_model 需要同时指定 active_model。")
        if action_id or attempt_id:
            actions, job = model_dispatch.check_receipt(cfg, role_id, cur, action_id, attempt_id, thread_id, active_model)
            if job["type"] == "recover_role":
                if generation is not None and generation != cur.get("generation", 1):
                    raise ValueError("现役线程切换模型不能改变代次。")
            elif prev_tid:
                archive_previous = True
                expected = int(cur.get("generation", 1)) + 1
                if generation is not None and generation != expected:
                    raise ValueError("换班代次不连续。")
                generation = expected
        elif active_model and prev_tid and prev_tid != thread_id:
            raise ValueError("现役线程已变化，切换线程需要绑定上岗或换班动作。")
        prev_link = cur.get("thread_link", "")
        if (thread_id and thread_id != prev_tid) or status in ("retired", "unassigned"):
            cur.pop("active_model", None)
            cur.pop("executed_model", None)
        if thread_id and prev_tid and thread_id != prev_tid:
            for field in ("item_count", "run_count", "compaction_count", "transcript_kb", "milestone_ready",
                          "thread_link", "summary"):
                cur.pop(field, None)
        if active_model:
            cur.update(active_model=active_model, executed_model=executed_model)
        if archive_previous and thread_id and prev_tid and prev_tid != thread_id:
            archived.append(
                {
                    "generation": cur.get("generation", 1),
                    "thread_id": prev_tid,
                    "thread_link": prev_link,
                    "archived_at": utc_now(),
                }
            )

        if thread_id:
            cur["thread_id"] = thread_id
        if thread_link:
            cur["thread_link"] = thread_link
        if generation is not None:
            cur["generation"] = int(generation)
        elif "generation" not in cur:
            cur["generation"] = 1
        if run_count is not None:
            cur["run_count"] = int(run_count)
        if item_count is not None:
            cur["item_count"] = int(item_count)
        if compaction_count is not None:
            cur["compaction_count"] = max(0, int(compaction_count))
        if transcript_file:
            tf = Path(transcript_file).expanduser()
            if tf.is_file():
                cur["transcript_kb"] = max(1, round(tf.stat().st_size / 1024))
        if transcript_kb is not None:
            cur["transcript_kb"] = max(0, int(transcript_kb))
        if milestone_ready is not None:
            cur["milestone_ready"] = bool(milestone_ready)
        if status:
            cur["status"] = status
        if summary:
            cur["summary"] = summary
        if branch:
            cur["branch"] = branch
        if worktree:
            cur["worktree"] = worktree
        cur["archived_threads"] = archived
        cur["updated_at"] = utc_now()

        st["roles"][role_id] = cur
        save_runtime_state(pkey, st)
        if action_id:
            model_dispatch.finish_receipt(cfg, actions, job, thread_id)
            if executed_model:
                model_health.record_success(pkey, active_model)
        return cur


AUTOMATED_JOB_PATTERN = re.compile(
    r"(?:由\s*T3\s*触发|T3\s*触发的|scheduled[_\s-]?task|--trigger\s+(?:t3|cron|schedule|windows)"
    r"|例行.{0,12}维护任务|定时(?:自动)?(?:运行|采集|分析|对账|巡检|维护)任务"
    r"|cron\s+job|automated\s+scheduled\s+run)",
    re.IGNORECASE,
)


def is_automated_scheduled_prompt(text: str) -> bool:
    return bool(AUTOMATED_JOB_PATTERN.search(text or ""))


def route_request(project_root: str | Path, text: str) -> dict[str, Any]:
    cfg = load_team_config(project_root)
    overrides = model_dispatch.local_models(cfg["project_key"])
    cfg["roles"] = [model_dispatch.effective_role(r, overrides) for r in cfg["roles"]]
    st = load_runtime_state(cfg["project_key"])
    triage = cfg.get("triage", {})
    low = (text or "").lower()
    fallback_id = triage.get("fallback_role_id", "tech-director")
    fb = next((r for r in cfg["roles"] if r["role_id"] == fallback_id), None)
    fb_rt = st.get("roles", {}).get(fallback_id, {})
    fallback_meta = {
        "fallback_role_id": fb["role_id"] if fb else fallback_id,
        "fallback_display_name": fb["display_name"] if fb else fallback_id,
        "fallback_thread_id": fb_rt.get("thread_id", ""),
        "fallback_thread_link": fb_rt.get("thread_link", ""),
    }

    for esc in triage.get("escape_phrases", []):
        if esc and esc.lower() in low:
            return {
                "decision": "stay_local",
                "reason": f"命中逃生口令「{esc}」，按要求在当前对话直接回复。",
                "target_role_id": None,
                **fallback_meta,
                "matches": [],
            }

    if is_automated_scheduled_prompt(text):
        return {
            "decision": "stay_local",
            "automated_job": True,
            "reason": "检测到自动定时/例行作业触发：免前台分诊，直接在当前作业会话原地执行，严禁转派研发岗位或归档。",
            "target_role_id": None,
            **fallback_meta,
            "matches": [],
        }

    scored: list[dict[str, Any]] = []
    for role in cfg.get("roles", []):
        if not role.get("enabled", True) or not role.get("auto_triage_target", True):
            continue
        rt = st.get("roles", {}).get(role["role_id"], {})
        if rt.get("status") == "retired":
            continue
        hits = []
        for kw in role.get("routing_keywords", []):
            if kw and kw.lower() in low:
                hits.append(kw)
        if role["short_tag"].lower() in low:
            hits.append(role["short_tag"])
        if hits:
            scored.append(
                {
                    "role_id": role["role_id"],
                    "display_name": role["display_name"],
                    "category": role["category"],
                    "score": len(set(hits)),
                    "hits": sorted(set(hits)),
                    "thread_id": rt.get("thread_id", ""),
                    "thread_link": rt.get("thread_link", ""),
                }
            )

    scored.sort(key=lambda x: (-x["score"], x["category"] == "lead"))
    non_lead = [m for m in scored if m["category"] != "lead"]

    if len(non_lead) >= 2 and non_lead[0]["score"] == non_lead[1]["score"]:
        fb_health = compute_health(fb, fb_rt)["level"] if fb else "green"
        return {
            "decision": "route_to_role",
            "mode": triage.get("mode", "auto_forward"),
            "reason": f"同时命中多个专业岗位（{', '.join(m['display_name'] for m in non_lead[:3])}），交由总控岗位统筹拆解。",
            "target_role_id": fb["role_id"] if fb else non_lead[0]["role_id"],
            "target_display_name": fb["display_name"] if fb else non_lead[0]["display_name"],
            "target_thread_id": fb_rt.get("thread_id", ""),
            "target_thread_link": fb_rt.get("thread_link", ""),
            "target_health": fb_health,
            **fallback_meta,
            "matches": scored,
        }

    if scored:
        top = scored[0]
        top_role = next((r for r in cfg["roles"] if r["role_id"] == top["role_id"]), None)
        top_rt = st.get("roles", {}).get(top["role_id"], {})
        top_health = compute_health(top_role, top_rt)["level"] if top_role else "green"
        return {
            "decision": "route_to_role",
            "mode": triage.get("mode", "auto_forward"),
            "reason": f"命中关键词：{', '.join(top['hits'])}",
            "target_role_id": top["role_id"],
            "target_display_name": top["display_name"],
            "target_thread_id": top["thread_id"],
            "target_thread_link": top["thread_link"],
            "target_health": top_health,
            **fallback_meta,
            "matches": scored,
        }

    return {
        "decision": "stay_local_or_director",
        "mode": triage.get("mode", "auto_forward"),
        "reason": "未命中特定岗位关键词：纯咨询/一次性小活原地回答；若为工程需求或开场白，请直接引导至总控岗位。",
        "target_role_id": None,
        **fallback_meta,
        "matches": [],
    }


def load_project_bundle(project_root: str | Path) -> dict[str, Any]:
    canonical = resolve_canonical_root(project_root)
    cfg = load_team_config(canonical)
    pkey = cfg["project_key"]
    st = load_runtime_state(pkey)
    events = load_events(pkey, limit=60)
    pending = load_pending_actions(pkey)

    enriched_roles = []
    overrides = model_dispatch.local_models(pkey)
    for role in cfg.get("roles", []):
        role = model_dispatch.effective_role(role, overrides)
        rt = st.get("roles", {}).get(role["role_id"], {})
        health = compute_health(role, rt)
        gen = int(rt.get("generation", 1) or 1)
        doc_p = role_doc_path(canonical, role["role_id"])
        enriched = copy.deepcopy(role)
        enriched["model_binding"], *enriched["model_fallbacks"] = model_policy.normalize_chain(role)
        enriched["runtime"] = {
            "status": rt.get("status", "unassigned"),
            "generation": gen,
            "live_title": f"{role['display_name']} · G{gen}",
            "thread_id": rt.get("thread_id", ""),
            "active_model": rt.get("active_model"),
            "executed_model": rt.get("executed_model", ""),
            "model_event": model_dispatch.last_event(pending, role["role_id"], rt.get("thread_id", "")),
            "thread_link": rt.get("thread_link", ""),
            "run_count": int(rt.get("run_count", 0) or 0),
            "item_count": int(rt.get("item_count", 0) or 0),
            "compaction_count": int(rt.get("compaction_count", 0) or 0),
            "transcript_kb": int(rt.get("transcript_kb", 0) or 0),
            "milestone_ready": bool(rt.get("milestone_ready", False)),
            "summary": rt.get("summary", ""),
            "branch": rt.get("branch", role.get("branch_hint", "")),
            "worktree": rt.get("worktree", ""),
            "archived_threads": rt.get("archived_threads", []),
            "starred": bool(rt.get("starred", False)),
            "updated_at": rt.get("updated_at", ""),
        }
        enriched["health"] = health
        enriched["doc_path"] = doc_p.as_posix()
        enriched["doc_exists"] = doc_p.is_file()
        enriched_roles.append(enriched)

    pending_open = [a for a in pending if a.get("status") == "pending"]
    summary = {
        "total_roles": len(enriched_roles),
        "permanent_count": sum(1 for r in enriched_roles if r["tenure"] == "permanent"),
        "ephemeral_count": sum(1 for r in enriched_roles if r["tenure"] == "ephemeral"),
        "automation_count": sum(1 for r in enriched_roles if r["tenure"] == "automation"),
        "active_count": sum(1 for r in enriched_roles if r["runtime"]["status"] == "active"),
        "starred_count": sum(1 for r in enriched_roles if r["runtime"]["starred"]),
        "handoff_alert_count": sum(1 for r in enriched_roles if r["health"]["level"] in ("yellow", "red")),
        "pending_action_count": len(pending_open),
    }

    return {
        "project_key": pkey,
        "project_name": cfg.get("project_name", canonical.name),
        "project_root": canonical.as_posix(),
        "config": cfg,
        "roles": enriched_roles,
        "summary": summary,
        "events": events,
        "pending_actions": pending,
        "categories": ROLE_CATEGORIES,
        "context_tiers": CONTEXT_TIERS,
        "default_models": DEFAULT_MODELS,
        "model_catalog": model_dispatch.load_catalog(pkey),
        "model_health": model_health.summary(pkey),
        "model_watch": model_watch.summary(pkey),
    }


def upsert_role(project_root: str | Path, role_data: dict[str, Any], *, is_new: bool = False) -> dict[str, Any]:
    canonical = resolve_canonical_root(project_root)
    cfg = load_team_config(canonical)
    norm = normalize_role(role_data)
    roles = cfg.get("roles", [])
    idx = next((i for i, r in enumerate(roles) if r["role_id"] == norm["role_id"]), None)
    if is_new and idx is not None:
        raise ValueError(f"Role already exists: {norm['role_id']}")
    if idx is None:
        roles.append(norm)
    else:
        roles[idx] = {**roles[idx], **norm}
    cfg["roles"] = roles
    save_team_config(canonical, cfg)

    doc_p = role_doc_path(canonical, norm["role_id"])
    if not doc_p.is_file():
        atomic_write_text(doc_p, render_default_role_doc(cfg["project_name"], norm))
    return norm


def delete_role(project_root: str | Path, role_id: str) -> bool:
    canonical = resolve_canonical_root(project_root)
    cfg = load_team_config(canonical)
    before = len(cfg.get("roles", []))
    cfg["roles"] = [r for r in cfg.get("roles", []) if r["role_id"] != role_id]
    if len(cfg["roles"]) == before:
        return False
    if role_id in model_dispatch.local_models(cfg["project_key"]):
        model_dispatch.set_local_models(canonical, {role_id: None})
    save_team_config(canonical, cfg)
    return True


def _render_inbox_markdown(role_id: str, messages: list[dict[str, Any]]) -> str:
    unread = [m for m in messages if not m.get("acked")]
    lines = [
        f"# Team OS Inbox · `{role_id}`",
        "",
        f"> 未读：{len(unread)} 条 ｜ 历史总计：{len(messages)} 条（自动生成，请勿手改 JSON 结构）",
        "",
    ]
    if not messages:
        lines.append("- 暂无消息。")
        return "\n".join(lines) + "\n"
    for m in reversed(messages[-30:]):
        flag = "已确认" if m.get("acked") else "未读"
        lines.append(f"## [{flag}] `{m['id']}` · {m.get('kind', 'note')} · {m.get('at', '')}")
        lines.append(f"- **来自**：`{m.get('from_role', 'system')}`")
        if m.get("subject"):
            lines.append(f"- **主题**：{m['subject']}")
        if m.get("evidence"):
            lines.append(f"- **证据/路径**：`{m['evidence']}`")
        lines.append(f"- **内容**：{m.get('body', '')}")
        lines.append("")
    return "\n".join(lines) + "\n"


def load_inbox(project_key: str, role_id: str, *, unread_only: bool = False) -> list[dict[str, Any]]:
    p = inbox_dir(project_key) / f"{role_id}.json"
    if not p.is_file():
        return []
    data = json.loads(p.read_text(encoding="utf-8"))
    msgs = list(data.get("messages", []))
    if unread_only:
        msgs = [m for m in msgs if not m.get("acked")]
    return msgs


def send_inbox_message(
    project_root: str | Path,
    *,
    to_role: str,
    from_role: str = "system",
    subject: str = "",
    body: str = "",
    kind: str = "consult",
    evidence: str = "",
) -> dict[str, Any]:
    cfg = load_team_config(project_root)
    pkey = cfg["project_key"]
    rid = str(to_role).strip()
    if not rid:
        raise ValueError("to_role is required.")
    msgs = load_inbox(pkey, rid, unread_only=False)
    msg = {
        "id": f"M-{uuid.uuid4().hex[:8]}",
        "at": utc_now(),
        "from_role": str(from_role or "system").strip(),
        "to_role": rid,
        "kind": str(kind or "consult").strip(),
        "subject": str(subject or "").strip(),
        "body": str(body or "").strip(),
        "evidence": str(evidence or "").strip(),
        "acked": False,
        "acked_at": "",
    }
    msgs.append(msg)
    p_json = inbox_dir(pkey) / f"{rid}.json"
    p_md = inbox_dir(pkey) / f"{rid}.md"
    atomic_write_json(p_json, {"version": 1, "role_id": rid, "messages": msgs, "updated_at": utc_now()})
    atomic_write_text(p_md, _render_inbox_markdown(rid, msgs))
    append_event(
        pkey,
        kind="inbox",
        source=msg["from_role"],
        target=rid,
        summary=f"信箱通知：{msg['subject'] or msg['body'][:60]}",
    )
    return msg


def ack_inbox_message(project_root: str | Path, *, role_id: str, message_id: str) -> dict[str, Any]:
    cfg = load_team_config(project_root)
    pkey = cfg["project_key"]
    msgs = load_inbox(pkey, role_id, unread_only=False)
    found = None
    for m in msgs:
        if m.get("id") == message_id:
            m["acked"] = True
            m["acked_at"] = utc_now()
            found = m
            break
    if found is None:
        raise KeyError(f"Inbox message not found: {message_id}")
    p_json = inbox_dir(pkey) / f"{role_id}.json"
    p_md = inbox_dir(pkey) / f"{role_id}.md"
    atomic_write_json(p_json, {"version": 1, "role_id": role_id, "messages": msgs, "updated_at": utc_now()})
    atomic_write_text(p_md, _render_inbox_markdown(role_id, msgs))
    return found


def set_role_starred(project_root: str | Path, *, role_id: str, starred: bool) -> dict[str, Any]:
    """Toggle local runtime watchlist star for a role without touching Git-tracked .ai-team/team.json."""
    cfg = load_team_config(project_root)
    if not any(r["role_id"] == role_id for r in cfg.get("roles", [])):
        raise KeyError(f"Unknown role_id: {role_id}")
    pkey = cfg["project_key"]
    with model_dispatch.runtime_lock(pkey):
        st = load_runtime_state(pkey)
        rt = dict(st.get("roles", {}).get(role_id, {}))
        rt["starred"] = bool(starred)
        st.setdefault("roles", {})[role_id] = rt
        save_runtime_state(pkey, st)
        return {"role_id": role_id, "starred": bool(starred)}


def ack_all_inbox_messages(project_root: str | Path, *, role_id: str | None = None) -> int:
    """Mark all unread inbox messages (optionally for one role) as read; returns newly acked count."""
    if role_id and ("/" in role_id or "\\" in role_id or ".." in role_id):
        raise ValueError(f"Invalid role_id: {role_id}")
    cfg = load_team_config(project_root)
    pkey = cfg["project_key"]
    idir = inbox_dir(pkey)
    if not idir.is_dir():
        return 0
    targets = [idir / f"{role_id}.json"] if role_id else sorted(idir.glob("*.json"))
    now = utc_now()
    count = 0
    for f in targets:
        if not f.is_file():
            continue
        rid = f.stem
        msgs = load_inbox(pkey, rid, unread_only=False)
        changed = False
        for m in msgs:
            if not m.get("acked"):
                m["acked"] = True
                m["acked_at"] = now
                count += 1
                changed = True
        if changed:
            atomic_write_json(f, {"version": 1, "role_id": rid, "messages": msgs, "updated_at": now})
            atomic_write_text(idir / f"{rid}.md", _render_inbox_markdown(rid, msgs))
    return count


def list_all_inboxes(project_key: str, *, unread_only: bool = False) -> list[dict[str, Any]]:
    idir = inbox_dir(project_key)
    if not idir.is_dir():
        return []
    out: list[dict[str, Any]] = []
    for f in sorted(idir.glob("*.json")):
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
            for m in data.get("messages", []):
                if unread_only and m.get("acked"):
                    continue
                out.append(m)
        except Exception:
            continue
    out.sort(key=lambda x: x.get("at", ""), reverse=True)
    return out


def export_team_template(project_root: str | Path) -> dict[str, Any]:
    """Export a portable, zero-machine-path team blueprint for sharing with colleagues."""
    cfg = load_team_config(project_root)
    return {
        "schema": "ai-team-hub.template.v1",
        "exported_at": utc_now(),
        "name": cfg.get("project_name", "Custom Team"),
        "triage": copy.deepcopy(cfg.get("triage", {})),
        "communication": copy.deepcopy(cfg.get("communication", {})),
        "roles": [normalize_role(r) for r in cfg.get("roles", [])],
    }


def import_team_template(
    project_root: str | Path,
    template_data: dict[str, Any],
    *,
    mode: str = "merge",
) -> dict[str, Any]:
    """Import a portable team blueprint into a project (`merge` or `replace`)."""
    if mode not in ("merge", "replace"):
        raise ValueError("mode must be 'merge' or 'replace'.")
    raw_roles = template_data.get("roles")
    if not isinstance(raw_roles, list) or not raw_roles:
        raise ValueError("Template must include a non-empty 'roles' list.")
    canonical = resolve_canonical_root(project_root)
    cfg = load_team_config(canonical)
    incoming = [normalize_role(r) for r in raw_roles]

    if mode == "replace":
        cfg["roles"] = incoming
    else:
        existing_map = {r["role_id"]: i for i, r in enumerate(cfg.get("roles", []))}
        roles = list(cfg.get("roles", []))
        for r in incoming:
            if r["role_id"] in existing_map:
                roles[existing_map[r["role_id"]]] = r
            else:
                roles.append(r)
        cfg["roles"] = roles

    if isinstance(template_data.get("triage"), dict):
        cfg.setdefault("triage", {}).update(template_data["triage"])
    if isinstance(template_data.get("communication"), dict):
        cfg.setdefault("communication", {}).update(template_data["communication"])

    save_team_config(canonical, cfg)
    for role in cfg["roles"]:
        doc_p = role_doc_path(canonical, role["role_id"])
        if not doc_p.is_file():
            atomic_write_text(doc_p, render_default_role_doc(cfg["project_name"], role))
    append_event(
        cfg["project_key"],
        kind="config",
        source="template",
        target="team",
        summary=f"导入团队模板（模式：{mode}，岗位数：{len(incoming)}）",
    )
    return load_project_bundle(canonical)
