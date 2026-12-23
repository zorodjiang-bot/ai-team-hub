#!/usr/bin/env python3
"""Cross-platform zero-dependency installer for AI Team Hub (Team OS).

Installs the portable `team-os` skill and (optionally) appends a non-destructive
Team OS auto-triage block to local Coding Agent global rule files without
overwriting existing personal instructions.
"""

from __future__ import annotations

import argparse
import re
import shutil
import sys
from pathlib import Path

HUB_DIR = Path(__file__).resolve().parent
BUNDLED_SKILL = HUB_DIR / "skills" / "team-os"

MARKER_START = "<!-- team-os-trigger:start -->"
MARKER_END = "<!-- team-os-trigger:end -->"
CONSTITUTION_MARKER = "<!-- global-coding-constitution:start -->"


def render_rule_block(hub_dir: Path) -> str:
    return (
        f"{MARKER_START}\n"
        "## 跨项目 AI 团队协作与前台自动分诊（Team OS）\n"
        "- 若当前工作区根目录（或 Git 主仓库根目录）存在 `.ai-team/team.json`，须按 `~/.agents/skills/team-os/SKILL.md` 执行：\n"
        "  - **先认身份**：核对当前会话是否为 `~/.ai-team-hub/runtime/<project_key>/state.json` 中登记的在岗角色本人；若是本人，严禁二次转派。\n"
        "  - **前台自动分诊（A 模式）**：若当前为新入口会话且需求命中某岗位或需总监跨模块统筹（且用户未说“别转/原地聊”），在 T3 环境自动转发给对应负责人（运行中用 `mode:\"queue\"`）并归档本临时会话；在独立 CLI 环境写入对应 `inbox/<role_id>.md`。\n"
        "  - **四维科学换班**：结合自动压缩次数、实测日志体积、交互密度 `itemCount`（按模型窗口分档）与里程碑边界自查换班，旧代一律归档折叠而非删除。\n"
        f"  - **本机 CLI 入口**：`python {hub_dir.as_posix()}/cli.py`\n"
        f"{MARKER_END}\n"
    )


def discover_agent_targets(home: Path) -> tuple[list[tuple[str, Path]], list[tuple[str, Path]]]:
    """Discover installed Coding Agent rule files and skill directories."""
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


def upsert_marker_block(path: Path, block: str, *, dry_run: bool = False) -> str:
    existing = path.read_text(encoding="utf-8") if path.is_file() else ""
    if CONSTITUTION_MARKER in existing and "Team OS" in existing and MARKER_START not in existing:
        return "skipped (managed by global-coding-constitution)"

    pattern = re.compile(rf"{re.escape(MARKER_START)}.*?{re.escape(MARKER_END)}\n?", re.DOTALL)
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


def install(*, home: Path | None = None, with_rules: bool = True, dry_run: bool = False) -> int:
    if not (BUNDLED_SKILL / "SKILL.md").is_file():
        print(f"ERROR: bundled skill missing at {BUNDLED_SKILL}", file=sys.stderr)
        return 1

    user_home = (home or Path.home()).expanduser().resolve()
    rule_targets, skill_targets = discover_agent_targets(user_home)

    print(f"AI Team Hub dir : {HUB_DIR}")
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

    if with_rules:
        print("\n=== 2. Upserting non-destructive Team OS trigger in global rules ===")
        block = render_rule_block(HUB_DIR)
        for label, rule_path in rule_targets:
            res = upsert_marker_block(rule_path, block, dry_run=dry_run)
            print(f"  [RULE]  {label:24s} -> {rule_path} ({res})")

    if not dry_run:
        sys.path.insert(0, str(HUB_DIR))
        import core  # noqa: E402

        orig = (core.HUB_DATA_ROOT, core.HUB_REGISTRY_PATH, core.RUNTIME_ROOT)
        try:
            core.HUB_DATA_ROOT = user_home / ".ai-team-hub"
            core.HUB_REGISTRY_PATH = core.HUB_DATA_ROOT / "hub.json"
            core.RUNTIME_ROOT = core.HUB_DATA_ROOT / "runtime"
            reg = core.load_registry()
            core.save_registry(reg)
        finally:
            core.HUB_DATA_ROOT, core.HUB_REGISTRY_PATH, core.RUNTIME_ROOT = orig
        print(f"\n=== 3. Registered hub path in {user_home / '.ai-team-hub' / 'hub.json'} ===")

    print("\nOK: AI Team Hub installation complete.")
    print("Next steps:")
    print("  1) Open Web Cockpit: python cli.py serve (or start-team-hub.cmd / start-team-hub.sh) -> http://127.0.0.1:8765")
    print("  2) Print MCP & Compaction Hooks configs for Claude Code / Codex / OpenCode: python cli.py configs")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Install AI Team Hub (Team OS) skill & global rules safely.")
    parser.add_argument("--home", default=None, help="Override home directory (useful for testing)")
    parser.add_argument("--no-rules", action="store_true", help="Install only the team-os skill without touching global rule files")
    parser.add_argument("--dry-run", action="store_true", help="Preview changes without writing files")
    args = parser.parse_args(argv)
    return install(
        home=Path(args.home) if args.home else None,
        with_rules=not args.no_rules,
        dry_run=args.dry_run,
    )


if __name__ == "__main__":
    raise SystemExit(main())
