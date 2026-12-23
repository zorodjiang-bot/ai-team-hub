#!/usr/bin/env python3
"""Root launcher shim for `python install.py` (delegates to `ai_team_hub.install`)."""

from ai_team_hub.install import main

if __name__ == "__main__":
    raise SystemExit(main())
