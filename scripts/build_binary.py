#!/usr/bin/env python3
"""Build a zero-runtime-dependency standalone single-file executable via PyInstaller.

Usage:
    pip install pyinstaller
    python scripts/build_binary.py
Produces `dist/ai-team-hub(.exe)` bundling the UI, skills and optional constitution template.
Colleagues with no Python installed can run `ai-team-hub install --all`, `ai-team-hub mcp`,
`ai-team-hub serve`, and `ai-team-hub demo --serve` directly from the single file.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SEP = ";" if os.name == "nt" else ":"


def main() -> int:
    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--onefile",
        "--clean",
        "--noconfirm",
        "--name",
        "ai-team-hub",
        "--paths",
        str(ROOT),
        "--add-data",
        f"{ROOT / 'ai_team_hub' / 'ui'}{SEP}ai_team_hub/ui",
        "--add-data",
        f"{ROOT / 'ai_team_hub' / 'skills'}{SEP}ai_team_hub/skills",
        "--add-data",
        f"{ROOT / 'ai_team_hub' / 'global-constitution.md'}{SEP}ai_team_hub",
        "--hidden-import",
        "ai_team_hub.mcp_server",
        "--hidden-import",
        "ai_team_hub.server",
        "--hidden-import",
        "ai_team_hub.install",
        str(ROOT / "cli.py"),
    ]
    print("Running:", " ".join(cmd))
    cp = subprocess.run(cmd, cwd=str(ROOT))
    return cp.returncode


if __name__ == "__main__":
    raise SystemExit(main())
