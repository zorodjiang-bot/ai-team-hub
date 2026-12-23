#!/usr/bin/env python3
"""Sync global coding constitution and shared skills across Antigravity, Codex, OpenCode, and Claude."""

from __future__ import annotations

import argparse
import hashlib
import shutil
import sys
from pathlib import Path

HOME = Path.home()
SOURCE_ROOT = HOME / ".agents"
CONSTITUTION_SRC = SOURCE_ROOT / "global-constitution.md"
SKILLS_SRC = SOURCE_ROOT / "skills"

SKIP_SKILL_DIRS = {"_backup", ".system", "__pycache__"}
PRESERVE_DEST_DIRS = {".system"}


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _dir_digest(root: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    if not root.exists():
        return out
    for p in sorted(root.rglob("*")):
        if p.is_file() and "__pycache__" not in p.parts:
            rel = p.relative_to(root).as_posix()
            out[rel] = _sha256_bytes(p.read_bytes())
    return out


def discover_targets() -> tuple[list[tuple[str, Path]], list[tuple[str, Path]]]:
    rule_targets: list[tuple[str, Path]] = [
        ("codex", HOME / ".codex" / "AGENTS.md"),
        ("opencode", HOME / ".config" / "opencode" / "AGENTS.md"),
        ("claude", HOME / ".claude" / "CLAUDE.md"),
        ("antigravity-global", HOME / ".gemini" / "GEMINI.md"),
    ]
    skill_targets: list[tuple[str, Path]] = [
        ("codex", HOME / ".codex" / "skills"),
        ("opencode", HOME / ".config" / "opencode" / "skills"),
        ("claude", HOME / ".claude" / "skills"),
        ("antigravity-global", HOME / ".gemini" / "config" / "skills"),
    ]

    t3_agy_root = HOME / ".t3" / "userdata" / "providers" / "antigravity"
    if t3_agy_root.is_dir():
        for child in sorted(t3_agy_root.iterdir()):
            if child.is_dir() and (child / "config").is_dir():
                label = f"t3-antigravity:{child.name[:8]}"
                rule_targets.append((label, child / "GEMINI.md"))
                skill_targets.append((label, child / "config" / "skills"))

    return rule_targets, skill_targets


def list_source_skills() -> list[Path]:
    if not SKILLS_SRC.is_dir():
        raise FileNotFoundError(f"Missing skills source dir: {SKILLS_SRC}")
    skills: list[Path] = []
    for child in sorted(SKILLS_SRC.iterdir()):
        if child.is_dir() and child.name not in SKIP_SKILL_DIRS and (child / "SKILL.md").is_file():
            skills.append(child)
    return skills


def sync_all(*, check_only: bool = False) -> int:
    if not CONSTITUTION_SRC.is_file():
        print(f"FAIL: missing source constitution: {CONSTITUTION_SRC}", file=sys.stderr)
        return 1

    const_bytes = CONSTITUTION_SRC.read_bytes()
    const_hash = _sha256_bytes(const_bytes)
    source_skills = list_source_skills()
    source_skill_names = {p.name for p in source_skills}
    source_digests = {p.name: _dir_digest(p) for p in source_skills}

    rule_targets, skill_targets = discover_targets()
    drift = 0

    print(f"Source constitution: {CONSTITUTION_SRC} ({len(const_bytes)} B, sha256={const_hash[:12]})")
    print(f"Source skills ({len(source_skills)}): {', '.join(sorted(source_skill_names))}")
    print()

    print("=== Global Rule Files ===")
    for label, path in rule_targets:
        current_hash = _sha256_bytes(path.read_bytes()) if path.is_file() else None
        if current_hash == const_hash:
            print(f"  [OK]   {label:24s} -> {path}")
            continue
        if check_only:
            print(f"  [DRIFT]{label:24s} -> {path}")
            drift += 1
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(const_bytes)
            print(f"  [SYNC] {label:24s} -> {path}")

    print()
    print("=== Shared Skills Directories ===")
    for label, dest_root in skill_targets:
        if check_only:
            target_drift = []
            for name in sorted(source_skill_names):
                dest_dir = dest_root / name
                if _dir_digest(dest_dir) != source_digests[name]:
                    target_drift.append(name)
            if target_drift:
                print(f"  [DRIFT]{label:24s} -> {dest_root} (diff: {', '.join(target_drift)})")
                drift += len(target_drift)
            else:
                print(f"  [OK]   {label:24s} -> {dest_root} ({len(source_skill_names)} skills)")
            continue

        dest_root.mkdir(parents=True, exist_ok=True)
        updated = 0
        for src_dir in source_skills:
            dest_dir = dest_root / src_dir.name
            if _dir_digest(dest_dir) == source_digests[src_dir.name]:
                continue
            if dest_dir.exists():
                shutil.rmtree(dest_dir)
            shutil.copytree(
                src_dir,
                dest_dir,
                ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
            )
            updated += 1
        # Keep non-managed system dirs (like .system) untouched; remove stale managed copies? No, avoid deleting unknown user skills.
        print(f"  [SYNC] {label:24s} -> {dest_root} (total={len(source_skills)}, updated={updated})")

    if check_only and drift:
        print(f"\nFAIL: {drift} drift(s) detected across Coding Agents.", file=sys.stderr)
        return 2

    print("\nOK: All Coding Agent rule files and shared skills are synchronized.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Sync global AI rules and skills across Coding Agents.")
    parser.add_argument("--check", action="store_true", help="Only verify parity without modifying files.")
    args = parser.parse_args()
    return sync_all(check_only=args.check)


if __name__ == "__main__":
    raise SystemExit(main())
