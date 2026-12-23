#!/usr/bin/env python3
"""Root launcher shim for `python cli.py` (delegates to namespaced `ai_team_hub.cli`)."""

from ai_team_hub.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
