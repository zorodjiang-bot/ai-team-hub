#!/usr/bin/env python3
"""Cross-platform zero-dependency installer for AI Team Hub (Team OS).

Safely installs:
1. Bundled `team-os` and missing `ship-clean` / `text-debt` skills into all detected Coding Agents.
2. Non-destructive marker-bounded trigger block in global rule files.
3. Optional (`--with-hooks` / `--all`): Claude Code (`~/.claude/settings.json`) & Codex (`~/.codex/hooks.json`) compaction recovery hooks (deep-merged without clobbering existing hooks).
4. Optional (`--with-mcp` / `--all`): Codex (`~/.codex/config.toml`) & OpenCode (`~/.config/opencode/opencode.json`) MCP Server registration (non-destructive marker block / JSON key merge).
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from pathlib import Path
from typing import Any

from ai_team_hub import core, hooks

PKG_DIR = Path(__file__).resolve().parent
REPO_ROOT = Path(sys.executable).resolve().parent if core.is_frozen() else (PKG_DIR.parent if (PKG_DIR.parent / "cli.py").is_file() else PKG_DIR)
BUNDLED_SKILL = core.resource_path("skills", "team-os")
REVIEW_SKILLS = ("ship-clean", "text-debt")

MARKER_START = "<!-- team-os-trigger:start -->"
MARKER_END = "<!-- team-os-trigger:end -->"
CONSTITUTION_MARKER = "<!-- global-coding-constitution:start -->"

TOML_START = "# <!-- ai-team-hub-mcp:start -->"
TOML_END = "# <!-- ai-team-hub-mcp:end -->"


def render_rule_block(hub_dir: Path) -> str:
    return (
        f"{MARKER_START}\n"
        "## 跨项目 AI 团队协作与前台自动分诊（Team OS）\n"
        "- 若当前工作区根目录（或 Git 主仓库根目录）存在 `.ai-team/team.json`，须按 `~/.agents/skills/team-os/SKILL.md` 执行：\n"
        "  - **先认身份与定时作业豁免**：核对当前会话是否为 `~/.ai-team-hub/runtime/<project_key>/state.json` 中登记的在岗角色本人（含 `automation` 值班岗）；若是本人，或属于 T3 `scheduled_task`/Cron/Webhook 自动触发的定时作业，**严禁调用 `team_route` 转派或归档**，直接原地执行。\n"
        "  - **前台自动分诊（A 模式 · 人类新对话首轮必查，严禁抢活）**：若当前为人类新开/未登记岗位的临时会话且用户未说“别转/原地聊”，**首轮必须先调用 `team_route`**，严禁以“需求太模糊/还没说完”为由主观跳过，也严禁自称“我来帮你做”。已含具体诉求则在 T3 自动转发给对应负责人（运行中用 `mode:\"queue\"`）并归档本临时会话（CLI 写入 `inbox/<role_id>.md`）；若仅是开场白无细节，直接贴出目标岗位与总监直达链接引导过去继续聊。\n"
        "  - **四维科学换班**：结合自动压缩次数、实测日志体积、交互密度 `itemCount`（按模型窗口分档）与里程碑边界自查换班，旧代一律归档折叠而非删除。\n"
        f"  - **本机 CLI / MCP 入口**：优先调用 `ai-team-hub` MCP 工具，或运行 `python {hub_dir.as_posix()}/cli.py`\n"
        f"{MARKER_END}\n"
    )


def discover_agent_targets(home: Path) -> tuple[list[tuple[str, Path]], list[tuple[str, Path]]]:
    candidates = [
        ("agents-canonical", home / ".agents", None, home / ".agents" / "skills"),
        ("codex", home / ".codex", home / ".codex" / "AGENTS.md", home / ".codex" / "skills"),
        ("opencode", home / ".config" / "opencode", home / ".config" / "opencode" / "AGENTS.md", home / ".config" / "opencode" / "skills"),
        ("claude", home / ".claude", home / ".claude" / "CLAUDE.md", home / ".claude" / "skills"),
        ("antigravity-global", home / ".gemini", home / ".gemini" / "GEMINI.md", home / ".gemini" / "config" / "skills"),
    ]
    rule_targets: list[tuple[str, Path]] = []
    skill_targets: list[tuple[str, Path]] = []

    for label, root, rule_p, skill_p in candidates:
        if label == "agents-canonical" or root.exists():
            if rule_p is not None:
                rule_targets.append((label, rule_p))
            skill_targets.append((label, skill_p))

    t3_agy = home / ".t3" / "userdata" / "providers" / "antigravity"
    if t3_agy.is_dir():
        for child in sorted(t3_agy.iterdir()):
            if child.is_dir() and (child / "config").is_dir():
                label = f"t3-antigravity:{child.name[:8]}"
                rule_targets.append((label, child / "GEMINI.md"))
                skill_targets.append((label, child / "config" / "skills"))

    return rule_targets, skill_targets


def upsert_marker_block(path: Path, block: str, *, start: str = MARKER_START, end: str = MARKER_END, skip_if_constitution: bool = True, dry_run: bool = False) -> str:
    existing = path.read_text(encoding="utf-8") if path.is_file() else ""
    if skip_if_constitution and CONSTITUTION_MARKER in existing and "Team OS" in existing and start not in existing:
        return "skipped (managed by global-coding-constitution)"

    pattern = re.compile(rf"{re.escape(start)}.*?{re.escape(end)}\n?", re.DOTALL)
    if pattern.search(existing):
        updated = pattern.sub(block, existing, count=1)
        action = "updated"
    else:
        sep = "\n\n" if existing.strip() else ""
        updated = existing.rstrip() + sep + block
        action = "appended"

    if updated == existing:
        return "unchanged"
    if not dry_run:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(updated, encoding="utf-8")
    return f"{action} (dry-run)" if dry_run else action


def _merge_hooks_json(path: Path, incoming_hooks: dict[str, list[dict[str, Any]]], *, dry_run: bool = False) -> str:
    """Safely merge hook matcher groups into a settings/hooks JSON file without duplicating or overwriting user hooks."""
    data: dict[str, Any] = {}
    if path.is_file():
        raw = path.read_text(encoding="utf-8").strip()
        if raw:
            data = json.loads(raw)
    hooks_root = data.setdefault("hooks", {})
    changed = False
    for event_name, groups in incoming_hooks.items():
        existing_groups = hooks_root.setdefault(event_name, [])
        for grp in groups:
            cmd = grp["hooks"][0]["command"]
            # Check if an ai-team-hub hook command is already mounted under this event
            already = False
            for eg in existing_groups:
                for eh in eg.get("hooks", []):
                    c = str(eh.get("command", ""))
                    if "hook pre-compact" in c or "hook session-start" in c:
                        if c == cmd and eg.get("matcher") == grp.get("matcher"):
                            already = True
                        else:
                            eh["command"] = cmd
                            if "matcher" in grp:
                                eg["matcher"] = grp["matcher"]
                            changed = True
                            already = True
            if not already:
                existing_groups.append(grp)
                changed = True

    if not changed and path.is_file():
        return "unchanged"
    if not dry_run:
        core.atomic_write_json(path, data)
    return "merged (dry-run)" if dry_run else "merged"


def mount_hooks(user_home: Path, cfgs: dict[str, Any], *, dry_run: bool = False) -> list[tuple[str, Path, str]]:
    results: list[tuple[str, Path, str]] = []
    claude_dir = user_home / ".claude"
    if claude_dir.is_dir():
        st_path = claude_dir / "settings.json"
        res = _merge_hooks_json(st_path, cfgs["claude_hooks_obj"]["hooks"], dry_run=dry_run)
        results.append(("claude-hooks", st_path, res))

    codex_dir = user_home / ".codex"
    if codex_dir.is_dir():
        hk_path = codex_dir / "hooks.json"
        res = _merge_hooks_json(hk_path, cfgs["codex_hooks_obj"]["hooks"], dry_run=dry_run)
        results.append(("codex-hooks", hk_path, res))
    return results


def mount_mcp_configs(user_home: Path, cfgs: dict[str, Any], *, dry_run: bool = False) -> list[tuple[str, Path, str]]:
    results: list[tuple[str, Path, str]] = []
    codex_cfg = user_home / ".codex" / "config.toml"
    if (user_home / ".codex").is_dir():
        block = f"{TOML_START}\n{cfgs['codex_toml'].rstrip()}\n{TOML_END}\n"
        res = upsert_marker_block(codex_cfg, block, start=TOML_START, end=TOML_END, skip_if_constitution=False, dry_run=dry_run)
        results.append(("codex-mcp", codex_cfg, res))

    oc_dir = user_home / ".config" / "opencode"
    if oc_dir.is_dir():
        oc_cfg = oc_dir / "opencode.json"
        data: dict[str, Any] = {}
        if oc_cfg.is_file():
            raw = oc_cfg.read_text(encoding="utf-8").strip()
            if raw:
                data = json.loads(raw)
        mcp_sec = data.setdefault("mcp", {})
        desired = cfgs["opencode_obj"]["mcp"]["ai-team-hub"]
        if mcp_sec.get("ai-team-hub") == desired and oc_cfg.is_file():
            res = "unchanged"
        else:
            mcp_sec["ai-team-hub"] = desired
            if not dry_run:
                core.atomic_write_json(oc_cfg, data)
            res = "merged (dry-run)" if dry_run else "merged"
        results.append(("opencode-mcp", oc_cfg, res))
    return results


def _install_review_skill(source: Path, targets: list[tuple[str, Path]], *, dry_run: bool) -> None:
    # Check every client first so a personal copy never leads to a mixed rollout.
    bundled = (source / "SKILL.md").read_bytes()
    destinations = [(label, root / source.name) for label, root in targets]
    conflicts = []
    for _, dest in destinations:
        entry = dest / "SKILL.md"
        if dest.exists() or dest.is_symlink():
            if not entry.is_file() or entry.read_bytes() != bundled:
                conflicts.append(str(dest))
    if conflicts:
        print(f"WARNING: skipping {source.name} on all targets. Existing skill conflicts: "
              f"{', '.join(conflicts)}", file=sys.stderr)
        return

    for label, dest in destinations:
        exists = dest.exists()
        print(f"  [SKILL] {label:24s} -> {dest} ({'unchanged' if exists else 'new'})")
        if not dry_run and not exists:
            dest.mkdir(parents=True)
            with (dest / "SKILL.md").open("xb") as f:
                f.write(bundled)


def install(
    *,
    home: Path | None = None,
    with_rules: bool = True,
    with_hooks: bool = False,
    with_mcp: bool = False,
    dry_run: bool = False,
) -> int:
    review_sources = [BUNDLED_SKILL.with_name(name) for name in REVIEW_SKILLS]
    for source in [BUNDLED_SKILL, *review_sources]:
        if not (source / "SKILL.md").is_file():
            print(f"ERROR: bundled skill missing at {source}", file=sys.stderr)
            return 1

    user_home = (home or Path.home()).expanduser().resolve()
    rule_targets, skill_targets = discover_agent_targets(user_home)
    cfgs = hooks.render_client_configs(REPO_ROOT)

    print(f"AI Team Hub dir : {REPO_ROOT}")
    print(f"Target home     : {user_home}")
    print(f"Dry run         : {dry_run}\n")

    print("=== 1. Installing `team-os` skill ===")
    for label, skill_root in skill_targets:
        dest = skill_root / "team-os"
        print(f"  [SKILL] {label:24s} -> {dest}")
        if not dry_run:
            dest.parent.mkdir(parents=True, exist_ok=True)
            if dest.exists():
                shutil.rmtree(dest)
            shutil.copytree(BUNDLED_SKILL, dest, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))

    print("\n=== Installing missing review skills ===")
    for source in review_sources:
        _install_review_skill(source, skill_targets, dry_run=dry_run)

    if with_rules:
        print("\n=== 2. Upserting non-destructive Team OS trigger in global rules ===")
        block = render_rule_block(REPO_ROOT)
        for label, rule_path in rule_targets:
            res = upsert_marker_block(rule_path, block, dry_run=dry_run)
            print(f"  [RULE]  {label:24s} -> {rule_path} ({res})")

    if with_hooks:
        print("\n=== 3. Mounting Compaction & Recovery Hooks (non-destructive) ===")
        for label, p, res in mount_hooks(user_home, cfgs, dry_run=dry_run):
            print(f"  [HOOK]  {label:24s} -> {p} ({res})")

    if with_mcp:
        print("\n=== 4. Mounting Standard MCP Server in detected CLI clients ===")
        for label, p, res in mount_mcp_configs(user_home, cfgs, dry_run=dry_run):
            print(f"  [MCP]   {label:24s} -> {p} ({res})")

    if not dry_run:
        orig = (core.HUB_DATA_ROOT, core.HUB_REGISTRY_PATH, core.RUNTIME_ROOT)
        try:
            core.HUB_DATA_ROOT = user_home / ".ai-team-hub"
            core.HUB_REGISTRY_PATH = core.HUB_DATA_ROOT / "hub.json"
            core.RUNTIME_ROOT = core.HUB_DATA_ROOT / "runtime"
            reg = core.load_registry()
            core.save_registry(reg)
        finally:
            core.HUB_DATA_ROOT, core.HUB_REGISTRY_PATH, core.RUNTIME_ROOT = orig
        print(f"\n=== Registered hub path in {user_home / '.ai-team-hub' / 'hub.json'} ===")

    print("\nOK: AI Team Hub installation complete.")
    print("Next steps:")
    print("  1) Open Web Cockpit: ai-team-hub serve (or start-team-hub.cmd / start-team-hub.sh) -> http://127.0.0.1:8765")
    print("  2) Try Demo Sandbox: ai-team-hub demo")
    print("  3) View MCP & Hooks configs: ai-team-hub configs")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Install AI Team Hub (Team OS) skill, global rules, compaction hooks & MCP configs safely.")
    parser.add_argument("--home", default=None, help="Override home directory (useful for testing)")
    parser.add_argument("--no-rules", action="store_true", help="Install skills without touching global rule files")
    parser.add_argument("--with-hooks", action="store_true", help="Safely mount PreCompact & SessionStart hooks into Claude Code / Codex")
    parser.add_argument("--with-mcp", action="store_true", help="Safely mount ai-team-hub MCP server into Codex / OpenCode")
    parser.add_argument("--all", action="store_true", help="Install skills, rules, compaction hooks, and MCP configs together")
    parser.add_argument("--dry-run", action="store_true", help="Preview changes without writing files")
    args = parser.parse_args(argv)
    return install(
        home=Path(args.home) if args.home else None,
        with_rules=not args.no_rules,
        with_hooks=args.with_hooks or args.all,
        with_mcp=args.with_mcp or args.all,
        dry_run=args.dry_run,
    )


if __name__ == "__main__":
    raise SystemExit(main())
